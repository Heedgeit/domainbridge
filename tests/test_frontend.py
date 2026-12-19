from fastapi.testclient import TestClient

from frontend.server import app


def test_standard_frontend_serves_and_runs_a_conversation():
    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200 and "Your learning path" in page.text
    assert client.get("/static/styles.css").status_code == 200

    opened = client.get("/api/session").json()
    assert opened["session_id"] and opened["messages"] and opened["choices"]
    response = client.post("/api/message", json={
        "session_id": opened["session_id"],
        "text": "I want to become a frontend developer, with 8 hours a week, free resources, and an old laptop.",
    })
    assert response.status_code == 200
    state = response.json()
    assert state["goal"] and state["goal"]["id"] == "frontend_developer"
    assert state["known"] and state["choices"]
    assert "GROQ_API_KEY" not in response.text


def test_frontend_rejects_expired_sessions_and_long_messages():
    client = TestClient(app)
    response = client.post("/api/message", json={"session_id": "not-a-session", "text": "hello"})
    assert response.status_code == 404
    opened = client.get("/api/session").json()
    response = client.post("/api/message", json={"session_id": opened["session_id"], "text": "x" * 4001})
    assert response.status_code == 422
