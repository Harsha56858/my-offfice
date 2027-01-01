import time

import pytest
from fastapi.testclient import TestClient

import app as web
from agents import gate


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "a long password")
    return TestClient(gate.Gate(web.app), base_url="http://localhost", follow_redirects=False)


def test_everything_is_closed_without_login(client):
    for path in ("/", "/api/status", "/api/outbox", "/api/accounts", "/static/office.js", "/media/x.jpg", "/library/a/video", "/oauth/youtube"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/runs", headers={"X-Agent-Team": "1"}, json={"task": "hello", "brain": "demo"}).status_code == 401
    assert client.get("/healthz").text == "ok" and "Password" in client.get("/").text


def test_login_and_logout(client, monkeypatch):
    assert client.post("/login", data={"password": "wrong"}).status_code == 401
    r = client.post("/login", data={"password": "a long password"}, headers={"X-Forwarded-Proto": "https"})
    made = r.headers["set-cookie"]
    assert r.status_code == 303 and "HttpOnly" in made and "Secure" in made and "a long password" not in made
    cookie = {"Cookie": made.split(";")[0]}
    assert client.get("/api/status", headers=cookie).json()["online"] is True
    assert client.post("/api/runs", headers=cookie, json={"task": "hello", "brain": "demo"}).status_code == 403  # still only from our own page
    assert client.post("/logout", headers=cookie).status_code == 303
    monkeypatch.setenv("APP_PASSWORD", "another password")
    assert client.get("/api/status", headers=cookie).status_code == 401


def test_false_cookies_are_refused(client):
    later, old = str(int(time.time()) + 999), str(int(time.time()) - 1)
    for value in (later + ".bad", old + "." + gate._sign(old), "x", later, "²." + gate._sign("²")):
        assert client.get("/api/status", headers={"Cookie": f"{gate.COOKIE}={value}".encode()}).status_code == 401


def test_guessing_is_stopped(client):
    for _ in range(gate.TRIES):
        assert client.post("/login", data={"password": "no"}).status_code == 401
    assert client.post("/login", data={"password": "a long password"}).status_code == 429
