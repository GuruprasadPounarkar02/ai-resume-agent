"""The Open-and-fill assistant against local copies of common application forms.

Runs a real (headless) Chromium through Playwright. Skipped when Playwright or its browser
isn't installed (see requirements-apply.txt).
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest.importorskip("playwright")

from app.config import Settings  # noqa: E402
from app.services.browser_assistant import BrowserAssistant  # noqa: E402
from app.services.form_filler import ApplyPack  # noqa: E402
from tests.tailoring_fixtures import replies  # noqa: E402

GREENHOUSE = """<!doctype html><html><body>
<h1>Graduate Python Developer</h1>
<!-- shaped like a Greenhouse hosted form -->
<form id="application_form" action="/submitted" method="post" onsubmit="window.submitted = true">
  <label for="first_name">First Name *</label><input id="first_name" name="job_application[first_name]" required>
  <label for="last_name">Last Name *</label><input id="last_name" name="job_application[last_name]" required>
  <label for="email">Email *</label><input id="email" type="email" name="job_application[email]" required>
  <label for="phone">Phone</label><input id="phone" type="tel" name="job_application[phone]">
  <label for="resume">Resume/CV *</label><input id="resume" type="file" name="resume" required>
  <label for="cover_letter">Cover Letter</label><input id="cover_letter" type="file" name="cover_letter">
  <label for="q0">LinkedIn Profile</label><input id="q0" name="job_application[answers_attributes][0][text_value]">
  <label for="q1">Are you legally authorized to work in the United Kingdom? *</label>
  <select id="q1" required><option value=""></option><option>Yes</option><option>No</option></select>
  <label for="q2">Will you require visa sponsorship? *</label><input id="q2" required>
  <label for="q3">Why do you want to work at Harbour Analytics? *</label><textarea id="q3" required></textarea>
  <label for="q4">Salary expectations</label><input id="q4">
  <label><input type="checkbox" id="consent" required> I agree to the privacy policy</label>
  <input type="hidden" name="token" value="abc">
  <button type="submit" id="submit">Submit Application</button>
</form></body></html>"""

LEVER = """<!doctype html><html><body>
<form action="/submitted" method="post" onsubmit="window.submitted = true">
  <label><div class="application-label">Resume/CV<span class="required">✱</span></div>
    <input type="file" name="resume"></label>
  <label><div class="application-label">Full name<span class="required">✱</span></div>
    <input name="name" required></label>
  <label><div class="application-label">Email<span class="required">✱</span></div><input name="email" required></label>
  <label><div class="application-label">Phone</div><input name="phone"></label>
  <label><div class="application-label">Current company</div><input name="org"></label>
  <label><div class="application-label">LinkedIn URL</div><input name="urls[LinkedIn]"></label>
  <label><div class="application-label">GitHub URL</div><input name="urls[GitHub]"></label>
  <label><div class="application-label">Additional information</div>
    <textarea name="comments" placeholder="Add a cover letter or anything else you want to share."></textarea></label>
  <label><div class="application-label">Gender</div>
    <select name="eeo[gender]"><option></option><option>Female</option><option>Male</option></select></label>
  <button type="submit">Submit application</button>
</form></body></html>"""

EMBEDDED = """<!doctype html><html><body><h1>Careers at Contoso</h1>
<iframe src="/greenhouse" width="900" height="1200"></iframe></body></html>"""

SIGN_IN = """<!doctype html><html><body><h1>Sign in to apply</h1>
<form><label>Username <input name="user"></label><label>Password <input type="password" name="pw"></label>
<button>Sign in</button></form></body></html>"""

PAGES = {"/greenhouse": GREENHOUSE, "/lever": LEVER, "/embedded": EMBEDDED, "/signin": SIGN_IN}


class Site:
    def __init__(self) -> None:
        self.posts: list[str] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                body = PAGES.get(self.path.split("?")[0])
                self.send_response(200 if body else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write((body or "not found").encode())

            def do_POST(self):  # noqa: N802
                site.posts.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()


@pytest.fixture
def site():
    s = Site()
    yield s
    s.close()


@pytest.fixture
def assistant(tmp_path):
    a = BrowserAssistant(Settings(_env_file=None, data_dir=tmp_path / "data", browser_headless=True))
    try:
        a._executor.submit(a._ensure_context).result(timeout=60)
    except Exception as exc:  # noqa: BLE001
        a.shutdown()
        pytest.skip(f"Chromium for Playwright isn't available: {exc}")
    yield a
    a.shutdown()


def page_values(assistant: BrowserAssistant, frame_index: int = 0) -> dict:
    def read():
        page = assistant._context.pages[-1]
        frame = page.frames[frame_index]
        return frame.evaluate(
            """() => {
              const out = {};
              for (const el of document.querySelectorAll('input, textarea, select')) {
                const key = el.id || el.name;
                if (!key) continue;
                out[key] = el.type === 'file' ? Array.from(el.files).map(f => f.name)
                  : (el.type === 'checkbox' ? el.checked : el.value);
              }
              out.__submitted = !!window.submitted;
              out.__note = (document.getElementById('careerpilot-note') || {}).textContent || '';
              return out;
            }"""
        )

    return assistant._executor.submit(read).result(timeout=30)


@pytest.fixture
def pack(tmp_path):
    resume = tmp_path / "Alex Morgan CV.pdf"
    resume.write_bytes(b"%PDF-1.4 fictional")
    letter = tmp_path / "Alex Morgan - Cover letter.docx"
    letter.write_bytes(b"PK fictional")
    return ApplyPack(
        first_name="Alex",
        last_name="Morgan",
        full_name="Alex Morgan",
        email="alex.morgan@example.com",
        phone="+44 7700 900123",
        linkedin="https://linkedin.com/in/alex-morgan-dev",
        current_company="Northwind Analytics",
        resume_path=resume,
        resume_filename=resume.name,
        letter_path=letter,
        letter_filename=letter.name,
        letter_text="Dear Hiring Manager,\n\nI am applying.\n\nKind regards,\nAlex Morgan",
    )


def test_fills_a_greenhouse_style_form_and_never_submits(assistant, site, pack):
    report = assistant.fill(f"{site.url}/greenhouse", pack)
    assert report.form_found
    assert {f.what for f in report.filled} == {"First name", "Last name", "Email", "Phone", "LinkedIn"}
    assert [u.what for u in report.uploaded] == [
        "Resume: Alex Morgan CV.pdf",
        "Cover letter: Alex Morgan - Cover letter.docx",
    ]
    needs = {n.label: n.reason for n in report.needs_you}
    assert "Are you legally authorized to work in the United Kingdom?" in needs
    assert "Will you require visa sponsorship?" in needs
    assert "Why do you want to work at Harbour Analytics?" in needs
    assert "I agree to the privacy policy" in needs
    assert "Salary expectations" in needs

    values = page_values(assistant)
    assert values["first_name"] == "Alex" and values["last_name"] == "Morgan"
    assert values["email"] == "alex.morgan@example.com"
    assert values["q0"] == "https://linkedin.com/in/alex-morgan-dev"
    assert values["resume"] == ["Alex Morgan CV.pdf"]
    assert values["cover_letter"] == ["Alex Morgan - Cover letter.docx"]
    # Questions it must never answer stay empty; consent stays unticked.
    assert values["q1"] == "" and values["q2"] == "" and values["q3"] == "" and values["q4"] == ""
    assert values["consent"] is False
    assert values["__submitted"] is False and site.posts == []
    assert "press Submit yourself" in values["__note"]


def test_fills_a_lever_style_form(assistant, site, pack):
    report = assistant.fill(f"{site.url}/lever", pack)
    assert report.form_found
    values = page_values(assistant)
    assert values["name"] == "Alex Morgan"
    assert values["email"] == "alex.morgan@example.com"
    assert values["org"] == "Northwind Analytics"
    assert values["urls[LinkedIn]"] == "https://linkedin.com/in/alex-morgan-dev"
    assert values["urls[GitHub]"] == ""  # not in the profile
    assert values["comments"].startswith("Dear Hiring Manager,")
    assert values["resume"] == ["Alex Morgan CV.pdf"]
    assert values["eeo[gender]"] == ""
    assert "Gender" in {n.label for n in report.needs_you}
    assert values["__submitted"] is False and site.posts == []


def test_fills_a_form_inside_an_iframe(assistant, site, pack):
    report = assistant.fill(f"{site.url}/embedded", pack)
    assert report.form_found
    assert "Email" in {f.what for f in report.filled}
    assert page_values(assistant, frame_index=1)["email"] == "alex.morgan@example.com"


def test_reports_when_there_is_no_form(assistant, site, pack):
    report = assistant.fill(f"{site.url}/signin", pack)
    assert report.form_found is False
    assert report.filled == [] and report.uploaded == []
    assert "sign in" in report.message
    assert page_values(assistant)["user"] == ""


def test_through_the_api(make_client, site, monkeypatch):
    monkeypatch.setenv("BROWSER_HEADLESS", "true")
    client = make_client(chat_replies=replies())
    settings = client.settings
    (settings.data_dir / "uploads" / "x.pdf").write_bytes(b"%PDF-1.4 fictional")
    app = client.post("/api/applications", json={"job_id": 1}).json()
    client.patch(f"/api/applications/{app['id']}", json={"apply_url": f"{site.url}/greenhouse"})

    pack = client.get(f"/api/applications/{app['id']}/apply-pack").json()
    assert pack["can_fill"] is True, pack["why_not"]
    assert pack["resume"] == {"kind": "original", "name": "cv.pdf", "ready": True}
    assert {"question": "Email", "answer": "alex.morgan@example.com"} in pack["answers"]
    assert any("visa" in a["question"].lower() for a in pack["ask_yourself"])

    response = client.post(f"/api/applications/{app['id']}/fill")
    if response.status_code == 503:
        pytest.skip(response.json()["error"]["message"])
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["form_found"] and report["uploaded"][0]["what"] == "Resume: cv.pdf"
    detail = client.get(f"/api/applications/{app['id']}").json()
    assert detail["events"][0]["message"].startswith("Opened the application form: filled")
    assert detail["status"] == "shortlisted"  # filling isn't applying
    assert site.posts == []
    # The temporary copies of your files are removed afterwards.
    assert not (settings.data_dir / "apply-tmp").exists()

    # A tailored resume must be approved before it can be sent.
    version = client.post("/api/jobs/1/optimise-resume", json={"use_ai": True}).json()
    client.patch(
        f"/api/applications/{app['id']}",
        json={"resume_choice": "tailored", "resume_version_id": version["id"]},
    )
    blocked = client.post(f"/api/applications/{app['id']}/fill")
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "not_ready_to_fill"
    assert "approve the tailored resume" in blocked.json()["error"]["hint"].lower()
    client.post(f"/api/resume-versions/{version['id']}/approve")
    again = client.post(f"/api/applications/{app['id']}/fill").json()
    assert (
        again["uploaded"][0]["what"]
        == "Resume: Alex Morgan - Graduate Python Developer - Harbour Analytics.docx"
    )
