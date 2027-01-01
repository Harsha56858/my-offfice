import json
import sys
from pathlib import Path

from agents import brains, config, media

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demo"))
import build  # noqa: E402


def test_public_demo_has_nothing_private(tmp_path, monkeypatch):
    for name in ("DATA", "MEDIA"):  # put back afterwards, because build changes them
        monkeypatch.setattr(config, name, getattr(config, name))
    monkeypatch.setattr(media, "paid", media.paid)
    monkeypatch.setattr(brains.DemoBrain, "delay", 0.01)
    monkeypatch.setenv("IG_ACCESS_TOKEN", "very-secret-token")
    build.main(tmp_path / "site")
    data = json.loads((tmp_path / "site/demo.json").read_text(encoding="utf-8"))
    assert data["frames"][-1]["snap"]["state"] == "done"
    posts = [i for f in data["frames"] for i in f["outbox"]]
    assert {i["kind"] for i in posts} == {"reply", "instagram", "youtube"} and all(i["demo"] and i["state"] == "waiting" for i in posts)
    assert all((tmp_path / "site/media" / i["media"]["file"]).exists() for i in posts if i["media"])
    page = (tmp_path / "site/index.html").read_text(encoding="utf-8")
    assert '"/static' not in page and '"/media' not in page and "./demo.js" in page
    assert not [p for p in (tmp_path / "site").rglob("*") if p.is_file() and b"very-secret-token" in p.read_bytes()]
