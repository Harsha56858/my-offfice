import asyncio
import json
import subprocess

import pytest
from fastapi.testclient import TestClient

import app as web
from agents import config, library, outbox, social

ME = {"X-Agent-Team": "1"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path / "a.mp4").write_bytes(b"0123456789")
    (tmp_path / "secret.txt").write_text("no")
    listing = tmp_path / "library.json"
    listing.write_text(json.dumps({"folder": str(tmp_path), "videos": [{"id": "a", "group": "Reels", "title": "T", "text": "D", "tags": ["x"], "file": "a.mp4", "play": None, "ai": True, "note": "Ask first."},
                                                                       {"id": "gone", "group": "Reels", "title": "G", "text": "D", "tags": [], "file": "gone.mp4", "play": None, "ai": False, "note": ""}]}))
    monkeypatch.setattr(library, "LIST", listing)
    monkeypatch.setattr(web, "outbox", outbox.Outbox(tmp_path / "outbox.json"))
    return TestClient(web.app, base_url="http://localhost")


def test_plays_listed_videos_only(client):
    r = client.get("/library/a/video", headers={"Range": "bytes=2-4"})
    assert r.status_code == 206 and r.content == b"234"
    assert client.get("/library/gone/video").status_code == 404
    assert client.get("/library/secret.txt/video").status_code == 404
    assert client.get("/library/..%2Fsecret.txt/video").status_code == 404


def test_prepare_waits_for_approval_then_posts_the_real_file(client, tmp_path, monkeypatch):
    sent = []

    async def fake(media, title, text, tags, privacy):
        sent.append((library.media_path(media), title, text, privacy, media["ai"]))
        return "ok"
    monkeypatch.setattr(social, "post_youtube", fake)
    assert client.post("/api/library/a/youtube").status_code == 403
    item = client.post("/api/library/a/youtube", headers=ME).json()
    assert item["state"] == "waiting" and not sent and not item["demo"]
    assert client.post("/api/library/a/youtube", headers=ME).status_code == 409
    assert client.post(f"/api/outbox/{item['id']}", headers=ME, json={"approve": True, "title": " "}).status_code == 409
    done = client.post(f"/api/outbox/{item['id']}", headers=ME, json={"approve": True, "text": "New", "title": "Mine"}).json()
    assert done["state"] == "sent" and sent == [(tmp_path / "a.mp4", "Mine", "New", "private", True)]


def test_prepare_for_instagram(client, monkeypatch):
    async def probe(path):
        return {"width": 1920, "height": 1080, "seconds": 9, "mbit": 5}
    monkeypatch.setattr(social, "probe", probe)
    for k in ("IG_USER_ID", "IG_ACCESS_TOKEN", "IG_HOST"):
        monkeypatch.delenv(k, raising=False)
    assert client.post("/api/library/a/instagram").status_code == 403
    assert client.post("/api/library/a/instagram", headers=ME).status_code == 409
    for k, v in (("IG_USER_ID", "7"), ("IG_ACCESS_TOKEN", "tok"), ("IG_HOST", "graph.facebook.com")):
        monkeypatch.setenv(k, v)
    item = client.post("/api/library/a/instagram", headers=ME).json()
    assert item["kind"] == "instagram" and item["state"] == "waiting" and "Ask first." in item["extra"]["warning"] and "wide" in item["extra"]["warning"]
    assert client.post("/api/library/a/instagram", headers=ME).status_code == 409
    assert client.post("/api/library/a/youtube", headers=ME).status_code == 200
    assert client.post("/api/library/a/facebook", headers=ME).status_code == 422


def clip(path, *args, size="320x568", seconds=4):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d={seconds}", "-f", "lavfi", "-i", f"sine=d={seconds}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", *args, str(path)], check=True)
    return path


def test_instagram_gets_a_file_it_accepts(tmp_path):
    good = clip(tmp_path / "good.mp4", "-movflags", "+faststart")
    late = clip(tmp_path / "late.mp4")
    heavy = clip(tmp_path / "heavy.mp4", "-b:v", "60M", "-minrate", "60M", "-maxrate", "60M", "-bufsize", "60M", "-x264-params", "nal-hrd=cbr", "-movflags", "+faststart")
    before = heavy.read_bytes()

    async def go():
        async with social._for_instagram(good) as f:
            assert f == good
        for bad in (late, heavy):
            async with social._for_instagram(bad) as f:
                assert f != bad and social._index_first(f) and (await social.probe(f))["mbit"] < 24
            assert not f.exists()
        with pytest.raises(social.SocialError, match="3 seconds"):
            async with social._for_instagram(clip(tmp_path / "short.mp4", seconds=1)):
                pass
    asyncio.run(go())
    assert heavy.read_bytes() == before


def test_reel_upload_steps(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MEDIA", tmp_path)
    file, calls = clip(tmp_path / "r.mp4", "-movflags", "+faststart"), []
    for k, v in (("IG_USER_ID", "7"), ("IG_ACCESS_TOKEN", "tok"), ("IG_HOST", "graph.facebook.com")):
        monkeypatch.setenv(k, v)

    async def call(http, method, url, **kw):
        calls.append((url.split("/", 3)[2], url.rsplit("/", 1)[1], kw))
        return {"id": "55", "status_code": "FINISHED"}
    monkeypatch.setattr(social, "_call", call)
    asyncio.run(social.post_instagram({"kind": "video", "file": "r.mp4", "ai": True, "public_url": None}, "cap", poll=0))
    assert [c[:2] for c in calls] == [("graph.facebook.com", "media"), ("rupload.facebook.com", "55"), ("graph.facebook.com", "55"), ("graph.facebook.com", "media_publish")]
    assert calls[0][2]["json"] == {"caption": "cap", "media_type": "REELS", "upload_type": "resumable", "is_ai_generated": True}
    assert calls[1][2]["headers"]["file_size"] == str(file.stat().st_size) and calls[3][2]["final"]
