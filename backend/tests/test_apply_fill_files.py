"""The temporary copies of your files made for Open and fill.

These tests replace the browser work with a stand-in, so they run without Playwright or Chromium.
They check that one fill can't delete or swap the files of another, and that the copies are removed
only once the browser has finished with them.
"""

from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas.apply import FillReport
from app.services.browser_assistant import BrowserAssistant

URL = "https://boards.greenhouse.io/acme/jobs/1"


class SlowBrowser:
    """Stands in for BrowserAssistant._fill: records what it was given and can be held mid-fill."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.entered = threading.Event()
        self.seen: list[dict] = []

    def __call__(self, url, pack):
        self.entered.set()
        self.release.wait(10)
        resume = pack.resume_path
        self.seen.append(
            {
                "resume_exists": bool(resume and resume.exists()),
                "resume_bytes": resume.read_bytes() if resume and resume.exists() else None,
            }
        )
        return FillReport(
            url=url, form_found=True, filled=[], uploaded=[], needs_you=[], optional_left=0, message="ok"
        )


@pytest.fixture
def browser(monkeypatch):
    slow = SlowBrowser()
    monkeypatch.setattr(BrowserAssistant, "available", lambda self: (True, "Ready."))
    monkeypatch.setattr(BrowserAssistant, "_fill", lambda self, url, pack: slow(url, pack))
    return slow


def two_applications(client) -> tuple[int, int]:
    (client.settings.data_dir / "uploads" / "x.pdf").write_bytes(b"%PDF-1.4 fictional resume")
    first = client.post("/api/applications", json={"job_id": 1}).json()
    client.patch(f"/api/applications/{first['id']}", json={"apply_url": URL})
    second = client.post(
        "/api/applications",
        json={"job_title": "Junior Backend Engineer", "company": "Contoso", "apply_url": URL},
    ).json()
    return first["id"], second["id"]


def test_a_second_fill_waits_its_turn_and_leaves_the_first_ones_files_alone(make_client, browser):
    client = make_client()
    first, second = two_applications(client)

    results: dict[str, object] = {}
    worker = threading.Thread(
        target=lambda: results.update(first=client.post(f"/api/applications/{first}/fill"))
    )
    worker.start()
    assert browser.entered.wait(10)

    # While the browser is busy with the first form, another fill is refused rather than queued.
    busy = client.post(f"/api/applications/{second}/fill")
    assert busy.status_code == 409, busy.text
    assert busy.json()["error"]["code"] == "assistant_busy"

    browser.release.set()
    worker.join(10)
    response = results["first"]
    assert response.status_code == 200, response.text  # type: ignore[union-attr]
    # The first form still got its resume: the refused request didn't delete it.
    assert browser.seen == [{"resume_exists": True, "resume_bytes": b"%PDF-1.4 fictional resume"}]
    # And the temporary copies are gone afterwards.
    assert list((client.settings.data_dir / "apply-tmp").glob("**/*.*")) == []

    # Once the browser is free, the second application can be filled.
    again = client.post(f"/api/applications/{second}/fill")
    assert again.status_code == 200, again.text


def test_files_stay_until_the_browser_is_done_even_after_a_timeout(make_client, browser):
    client = make_client()
    first, _ = two_applications(client)
    client.app.state.browser_assistant.fill_timeout = 0.2

    timed_out = client.post(f"/api/applications/{first}/fill")
    assert timed_out.status_code == 504
    assert timed_out.json()["error"]["code"] == "browser_timeout"
    tmp = client.settings.data_dir / "apply-tmp"
    # The page is still loading in the browser, so its files must still be there for the upload.
    assert [p.name for p in tmp.glob("**/*.*")] == ["cv.pdf"]

    browser.release.set()
    assert client.app.state.browser_assistant.wait_idle(10)
    assert browser.seen[0]["resume_exists"] is True
    assert list(tmp.glob("**/*.*")) == []


def test_leftover_copies_are_removed_at_startup(make_client):
    client = make_client()
    leftover = client.settings.data_dir / "apply-tmp" / "old"
    leftover.mkdir(parents=True)
    (leftover / "cv.pdf").write_bytes(b"%PDF-1.4 fictional")
    # Start CareerPilot again on the same data folder.
    with TestClient(create_app(client.settings, llm_service=client.app.state.llm_service)):
        assert not leftover.exists()
