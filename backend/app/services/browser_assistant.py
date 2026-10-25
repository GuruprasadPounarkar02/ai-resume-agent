"""The "Open and fill" browser assistant.

Opens an employer's application page in a browser window on your computer, types your details
into the fields it recognises, attaches your approved resume and cover letter, highlights what
is left for you, and stops. It never clicks a button, never presses Enter, never ticks a box and
never submits: you check the form and press Submit yourself.

It uses its own browser (Playwright's Chromium) with a separate profile in
``DATA_DIR/browser-profile``, so it can't see your everyday browser's logins, history or saved
passwords. The window stays open after filling; close it whenever you like.

Playwright is optional (``pip install -r requirements-apply.txt`` then
``python -m playwright install chromium``). Without it, everything else still works.

Playwright's synchronous API must stay on the thread that started it, so all browser work runs
on one dedicated worker thread. One form is filled at a time: a second request while the browser
is busy is refused rather than queued, so files are never cleaned up underneath a waiting fill.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any

from app.config import Settings
from app.errors import AppError
from app.schemas.apply import FilledField, FillReport, NeedsYou
from app.services.form_filler import ApplyPack, FormField, looks_like_application_form, plan_fill

logger = logging.getLogger("careerpilot.browser")

INSTALL_HINT = "Run: pip install -r requirements-apply.txt, then: python -m playwright install chromium"

# Runs inside the page: tags every visible field with a key and describes it. Reads only.
COLLECT_FIELDS_JS = r"""
(prefix) => {
  const out = [];
  let n = 0;
  // A label's own words, without the text of controls inside it (such as a list's options).
  const textOf = (node) => {
    if (!node) return "";
    const copy = node.cloneNode(true);
    copy.querySelectorAll("select, option, input, textarea, button, script, style")
      .forEach((n) => n.remove());
    return copy.textContent || "";
  };
  for (const el of document.querySelectorAll("input, textarea, select")) {
    const tag = el.tagName.toLowerCase();
    const type = tag === "input" ? (el.type || "text").toLowerCase() : tag;
    if (["hidden", "submit", "button", "reset", "image", "password"].includes(type)) continue;
    const style = window.getComputedStyle(el);
    const visible = !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)
      && style.visibility !== "hidden" && style.display !== "none";
    if (!visible && type !== "file") continue;
    if (el.disabled || el.readOnly) continue;
    const key = prefix + "-" + (n++);
    el.setAttribute("data-careerpilot", key);
    let label = "";
    if (el.labels && el.labels.length) label = Array.from(el.labels).map(textOf).join(" ");
    if (!label && el.getAttribute("aria-labelledby")) {
      label = el.getAttribute("aria-labelledby").split(/\s+/)
        .map((id) => textOf(document.getElementById(id))).join(" ");
    }
    if (!label) label = el.getAttribute("aria-label") || "";
    if (!label) {
      const wrap = el.closest("fieldset, .field, .application-question, li, div");
      const lab = wrap ? wrap.querySelector("label, legend, .application-label") : null;
      if (lab && !lab.contains(el)) label = textOf(lab);
    }
    label = label.replace(/\s+/g, " ").trim().slice(0, 200);
    out.push({
      key,
      tag,
      type,
      name: el.getAttribute("name") || "",
      id: el.id || "",
      label,
      placeholder: el.getAttribute("placeholder") || "",
      required: el.required || el.getAttribute("aria-required") === "true" || /[*✱]\s*$/.test(label),
      has_value: type === "file" ? el.files.length > 0
        : (["checkbox", "radio"].includes(type) ? el.checked : !!(el.value && el.value.trim())),
      accept: el.getAttribute("accept") || "",
    });
  }
  return out;
}
"""

# Runs inside the page after filling: outlines the fields left for you and adds a note.
MARK_JS = r"""
([keys, message]) => {
  for (const key of keys) {
    const el = document.querySelector(`[data-careerpilot="${key}"]`);
    if (el) { el.style.outline = "3px solid #d97706"; el.style.outlineOffset = "2px"; }
  }
  if (message && !document.getElementById("careerpilot-note")) {
    const note = document.createElement("div");
    note.id = "careerpilot-note";
    note.textContent = message;
    note.setAttribute("role", "status");
    note.style.cssText = "position:fixed;z-index:2147483647;left:12px;right:12px;bottom:12px;"
      + "padding:12px 16px;background:#1f4e79;color:#fff;font:14px/1.4 system-ui,sans-serif;"
      + "border-radius:8px;"
      + "box-shadow:0 4px 16px rgba(0,0,0,.25);pointer-events:none;";
    document.body.appendChild(note);
  }
}
"""


class BrowserAssistant:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="browser-assistant")
        self._playwright: Any = None
        self._context: Any = None
        # Held from the moment a fill is accepted until the browser has finished with it.
        self._busy = threading.Lock()
        # How long a request waits for the page; the browser may carry on after that.
        self.fill_timeout: float = 120

    # -- availability

    def available(self) -> tuple[bool, str]:
        try:
            import playwright  # noqa: F401
        except ImportError:
            return False, "The browser assistant isn't installed. " + INSTALL_HINT
        return True, "Ready. A browser window opens on this computer when you choose Open and fill."

    # -- public

    def fill(self, url: str, pack: ApplyPack, on_done: Callable[[], None] | None = None) -> FillReport:
        """Fill one form. ``on_done`` (e.g. removing the temporary file copies) runs exactly once,
        after the browser has finished with the form, even if this request has already timed out."""

        def done() -> None:
            if on_done is not None:
                with contextlib.suppress(Exception):
                    on_done()

        ok, message = self.available()
        if not ok:
            done()
            raise AppError(message, code="browser_assistant_unavailable", status_code=503)
        if not self._busy.acquire(blocking=False):
            done()
            raise AppError(
                "The assistant is still filling another form.",
                hint="Wait for it to finish, then try again.",
                code="assistant_busy",
                status_code=409,
            )
        try:
            future = self._executor.submit(self._work, url, pack, done)
        except Exception:
            self._busy.release()
            done()
            raise
        try:
            return future.result(timeout=self.fill_timeout)
        except FutureTimeout as exc:
            raise AppError(
                "The page took too long to load.",
                hint="Check the link opens in your browser, then try again.",
                code="browser_timeout",
                status_code=504,
            ) from exc

    def wait_idle(self, timeout: float = 30) -> bool:
        """Wait until no form is being filled. True if the browser is free."""
        if self._busy.acquire(timeout=timeout):
            self._busy.release()
            return True
        return False

    def shutdown(self) -> None:
        with contextlib.suppress(Exception):  # closing is best effort
            self._executor.submit(self._close).result(timeout=10)
        self._executor.shutdown(wait=False)

    # -- on the worker thread

    def _work(self, url: str, pack: ApplyPack, done: Callable[[], None]) -> FillReport:
        try:
            return self._fill(url, pack)
        finally:
            done()
            self._busy.release()

    def _close(self) -> None:
        if self._context is not None:
            with contextlib.suppress(Exception):
                self._context.close()
        if self._playwright is not None:
            with contextlib.suppress(Exception):
                self._playwright.stop()
        self._context = self._playwright = None

    def _ensure_context(self) -> Any:
        if self._context is not None:
            return self._context
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright

        if self._playwright is None:
            self._playwright = sync_playwright().start()
        profile = Path(self._settings.data_dir) / "browser-profile"
        profile.mkdir(parents=True, exist_ok=True)
        try:
            context = self._playwright.chromium.launch_persistent_context(
                str(profile),
                headless=self._settings.browser_headless,
                viewport=None if not self._settings.browser_headless else {"width": 1280, "height": 900},
                accept_downloads=False,
            )
        except PlaywrightError as exc:
            logger.warning("browser_launch_failed type=%s", type(exc).__name__)
            raise AppError(
                "The assistant's browser couldn't start.",
                hint="Run: python -m playwright install chromium",
                code="browser_not_installed",
                status_code=503,
            ) from exc

        def closed(*_args: Any) -> None:
            self._context = None

        context.on("close", closed)
        self._context = context
        return context

    def _collect(self, page: Any) -> tuple[list[tuple[Any, FormField]], int]:
        fields: list[tuple[Any, FormField]] = []
        frames = 0
        for index, frame in enumerate(page.frames):
            try:
                raw = frame.evaluate(COLLECT_FIELDS_JS, f"f{index}")
            except Exception:  # noqa: BLE001 - cross-origin or detached frames
                continue
            if raw:
                frames += 1
            for item in raw:
                fields.append((frame, FormField(**item)))
        return fields, frames

    def _fill(self, url: str, pack: ApplyPack) -> FillReport:
        from playwright.sync_api import Error as PlaywrightError

        context = self._ensure_context()
        try:
            page = context.new_page()
        except PlaywrightError:
            # The window was closed by hand; start again.
            self._context = None
            page = self._ensure_context().new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45_000)
        except PlaywrightError as exc:
            raise AppError(
                "The application page couldn't be opened.",
                hint="Check the link in the job details, or open it yourself.",
                code="page_unreachable",
                status_code=502,
            ) from exc
        with contextlib.suppress(PlaywrightError):
            page.wait_for_load_state("networkidle", timeout=8_000)

        collected, _ = self._collect(page)
        fields = [f for _, f in collected]
        frame_of = {f.key: frame for frame, f in collected}
        if not looks_like_application_form(fields):
            page.bring_to_front()
            return FillReport(
                url=page.url,
                form_found=False,
                filled=[],
                uploaded=[],
                needs_you=[],
                optional_left=0,
                message=(
                    "No application form was found on this page. It may need you to sign in, or to press "
                    "an Apply button first. The page is open: do that, then fill it in yourself or try again."
                ),
            )

        plan = plan_fill(fields, pack)
        filled: list[FilledField] = []
        uploaded: list[FilledField] = []
        needs: list[NeedsYou] = []
        for action in plan.actions:
            frame = frame_of[action.field.key]
            locator = frame.locator(f'[data-careerpilot="{action.field.key}"]')
            try:
                if action.action == "fill":
                    locator.fill(action.value, timeout=5_000)
                    filled.append(FilledField(label=action.field.display, what=action.what))
                elif action.action == "upload" and action.path:
                    locator.set_input_files(str(action.path), timeout=5_000)
                    uploaded.append(
                        FilledField(label=action.field.display, what=f"{action.what}: {action.value}")
                    )
                elif action.action == "flag":
                    needs.append(NeedsYou(label=action.field.display, reason=action.reason))
            except PlaywrightError:
                needs.append(NeedsYou(label=action.field.display, reason="Couldn't fill this automatically."))

        optional_left = sum(1 for a in plan.of("skip") if not a.reason)
        flagged = [a.field.key for a in plan.of("flag")]
        total = len(filled) + len(uploaded)
        message = (
            f"Filled {total} field{'s' if total != 1 else ''}. "
            + (
                f"{len(needs)} need{'s' if len(needs) == 1 else ''} you (outlined in orange). "
                if needs
                else ""
            )
            + "Check everything, then press Submit yourself."
        )
        by_frame: dict[Any, list[str]] = {}
        for key in flagged:
            by_frame.setdefault(frame_of[key], []).append(key)
        main = page.main_frame
        for frame in set(by_frame) | {main}:
            with contextlib.suppress(PlaywrightError):
                frame.evaluate(
                    MARK_JS, [by_frame.get(frame, []), "CareerPilot: " + message if frame is main else ""]
                )
        page.bring_to_front()
        logger.info("browser_filled fields=%d needs_you=%d", total, len(needs))
        return FillReport(
            url=page.url,
            form_found=True,
            filled=filled,
            uploaded=uploaded,
            needs_you=needs,
            optional_left=optional_left,
            message=message,
        )
