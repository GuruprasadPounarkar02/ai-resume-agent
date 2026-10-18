from __future__ import annotations

from tests.conftest import make_llm


def test_health_ok(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database_ok"] is True
    assert body["app"] == "CareerPilot AI"


def test_migrations_created_database_file(client, settings):
    assert (settings.data_dir / "careerpilot.db").exists()
    assert (settings.data_dir / "uploads").is_dir()


def test_ollama_status_ready(client):
    body = client.get("/api/health/ollama").json()
    assert body["reachable"] is True
    assert body["ready"] is True
    assert body["runs_locally"] is True
    assert body["configured_model"] == "test-model"


def test_ollama_status_down_is_200_with_explanation(client_factory):
    client = client_factory(make_llm(down=True))
    resp = client.get("/api/health/ollama")
    assert resp.status_code == 200
    body = resp.json()
    assert body["reachable"] is False
    assert body["ready"] is False
    assert body["hint"]


def test_ollama_test_prompt_success(client_factory):
    client = client_factory(make_llm(models=["test-model"], chat_replies=['{"reply": "Hello there"}']))
    resp = client.post("/api/health/ollama/test")
    assert resp.status_code == 200
    assert resp.json()["reply"] == "Hello there"
    assert resp.json()["model"] == "test-model"


def test_ollama_test_prompt_when_down_returns_clean_error(client_factory):
    client = client_factory(make_llm(down=True))
    resp = client.post("/api/health/ollama/test")
    assert resp.status_code == 503
    err = resp.json()["error"]
    assert err["code"] == "ollama_unavailable"
    assert "ollama serve" in err["hint"]
    assert "Traceback" not in resp.text


def test_ollama_test_prompt_malformed_output(client_factory):
    client = client_factory(make_llm(chat_replies=["garbage", "still garbage"]))
    resp = client.post("/api/health/ollama/test")
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "llm_bad_response"


def test_settings_defaults(client):
    body = client.get("/api/settings").json()
    assert body["ollama"]["model"] == "test-model"
    prefs = body["job_preferences"]
    assert "United Kingdom" in prefs["countries"]
    assert "graduate" in prefs["role_levels"]
    assert prefs["min_match_score"] == 50


def test_settings_update_persists(client):
    prefs = client.get("/api/settings").json()["job_preferences"]
    prefs.update(
        countries=["  India ", "india", "Germany"],
        role_levels=["junior", "junior", "internship"],
        keywords=["FastAPI", "LLM"],
        min_match_score=70,
    )
    resp = client.put("/api/settings", json={"job_preferences": prefs})
    assert resp.status_code == 200
    saved = client.get("/api/settings").json()["job_preferences"]
    assert saved["countries"] == ["India", "Germany"]  # trimmed and de-duplicated
    assert saved["role_levels"] == ["junior", "internship"]
    assert saved["min_match_score"] == 70


def test_settings_survive_restart(client_factory):
    first = client_factory()
    prefs = first.get("/api/settings").json()["job_preferences"]
    prefs["keywords"] = ["Python"]
    first.put("/api/settings", json={"job_preferences": prefs})
    second = client_factory()  # new app instance, same database file
    assert second.get("/api/settings").json()["job_preferences"]["keywords"] == ["Python"]


def test_settings_validation_error_shape(client):
    resp = client.put(
        "/api/settings", json={"job_preferences": {"role_levels": ["ceo"], "min_match_score": 150}}
    )
    assert resp.status_code == 422
    err = resp.json()["error"]
    assert err["code"] == "validation_error"
    fields = {d["field"] for d in err["details"]}
    assert "job_preferences.min_match_score" in fields
    assert "ceo" not in resp.text  # submitted values are not echoed back


def test_settings_options(client):
    body = client.get("/api/settings/options").json()
    assert "AI Engineer" in body["role_categories"]
    assert "entry_level" in body["role_levels"]


def test_unknown_route_uses_error_shape(client):
    resp = client.get("/api/nope")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "http_404"


def test_cors_allows_frontend_origin(client):
    resp = client.options(
        "/api/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
