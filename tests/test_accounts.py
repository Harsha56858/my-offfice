import asyncio
import sys
import time
from urllib.parse import parse_qs, urlparse

import pytest

from agents import accounts, config, social


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    for keys in accounts.KEYS.values():
        for k in keys + ["IG_HOST"]:
            monkeypatch.setenv(k, "x")  # so that monkeypatch puts the real value back afterwards
            monkeypatch.delenv(k)
    accounts._cache.clear()
    accounts._pending.clear()


def answers(monkeypatch, *pairs):
    calls = []
    async def call(http, method, url, **kw):
        calls.append((method, url, kw))
        for part, answer in pairs:
            if part in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(url)
    monkeypatch.setattr(social, "_call", call)
    return calls


def test_save_keeps_the_rest_of_env(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# note\nMAX_PARALLEL=3\nFAL_KEY=old\n", encoding="utf-8")
    config.save({"FAL_KEY": "newkey123"})
    assert env.read_text() == "# note\nMAX_PARALLEL=3\nFAL_KEY=newkey123\n" and config.has("FAL_KEY")
    accounts.disconnect("fal")
    assert env.read_text() == "# note\nMAX_PARALLEL=3\n" and not config.has("FAL_KEY")


@pytest.mark.parametrize("bad", ["", "short", "abc defgh", "goodkey1\nYT_CLIENT_ID=evil"])
def test_bad_keys_never_reach_env(tmp_path, bad):
    with pytest.raises(accounts.ConnectError):
        accounts.connect_fal(bad)
    assert not (tmp_path / ".env").exists()


def test_instagram_is_checked_before_saving(tmp_path, monkeypatch):
    answers(monkeypatch, ("/me", social.SocialError("expired")))
    with pytest.raises(accounts.ConnectError, match="expired"):
        asyncio.run(accounts.connect_instagram("token12345"))
    assert not (tmp_path / ".env").exists()
    answers(monkeypatch, ("assigned_instagram_accounts", social.SocialError("wrong kind")), ("/me", {"data": [{"user_id": "77", "username": "me"}]}))
    asyncio.run(accounts.connect_instagram("token12345"))
    assert config.get("IG_USER_ID") == "77" and config.instagram_ready()


def test_instagram_unified_login(tmp_path, monkeypatch):
    two = {"data": [{"id": "1", "username": "a"}, {"id": "2", "username": "b"}]}
    answers(monkeypatch, ("assigned_instagram_accounts", two))
    with pytest.raises(accounts.ConnectError, match="more than one"):
        asyncio.run(accounts.connect_instagram("token12345"))
    assert not (tmp_path / ".env").exists()
    calls = answers(monkeypatch, ("assigned_instagram_accounts", {"data": two["data"][:1]}), ("graph.facebook.com/v27.0/1", {"username": "a"}))
    asyncio.run(accounts.connect_instagram("token12345"))
    assert config.get("IG_USER_ID") == "1" and config.get("IG_HOST") == "graph.facebook.com"

    async def claude(): return accounts.OFF
    monkeypatch.setattr(accounts, "_claude", claude)
    assert asyncio.run(accounts.status())["instagram"] == {"state": "on", "note": "Connected as @a"}
    asyncio.run(accounts.keep_instagram_fresh())
    assert not any("refresh" in url or "graph.instagram.com" in url for _, url, _ in calls)


def test_instagram_token_is_renewed_weekly(monkeypatch):
    calls = answers(monkeypatch, ("refresh_access_token", {"access_token": "newtoken123"}))
    config.save({"IG_ACCESS_TOKEN": "oldtoken123", "IG_USER_ID": "7", "IG_TOKEN_DATE": str(int(time.time()))})
    asyncio.run(accounts.keep_instagram_fresh())
    assert not calls
    config.save({"IG_TOKEN_DATE": str(int(time.time()) - 8 * 86400)})
    asyncio.run(accounts.keep_instagram_fresh())
    assert config.get("IG_ACCESS_TOKEN") == "newtoken123"


ID = "abc.apps.googleusercontent.com"


def begin():
    return {k: v[0] for k, v in parse_qs(urlparse(accounts.youtube_login(ID, "secret123", "http://127.0.0.1:8765/oauth/youtube")).query).items()}


def test_youtube_login(monkeypatch):
    q = begin()
    calls = answers(monkeypatch, ("/token", {"access_token": "a", "refresh_token": "refresh1", "scope": accounts.YT_SCOPES}),
                    ("/channels", {"items": [{"id": "UC1", "snippet": {"title": "Chan"}}]}))
    asyncio.run(accounts.youtube_finish(q["state"], "code"))
    sent = calls[0][2]["data"]
    import base64, hashlib
    assert base64.urlsafe_b64encode(hashlib.sha256(sent["code_verifier"].encode()).digest()).rstrip(b"=").decode() == q["code_challenge"]
    assert sent["redirect_uri"] == q["redirect_uri"] and config.youtube_ready() and config.get("YT_CHANNEL_ID") == "UC1"
    with pytest.raises(accounts.ConnectError, match="too old"):  # the same link cannot be used twice
        asyncio.run(accounts.youtube_finish(q["state"], "code"))


def test_youtube_refuses_forged_or_partial_logins(monkeypatch):
    q = begin()
    calls = answers(monkeypatch, ("/token", {"access_token": "a", "refresh_token": "r", "scope": "https://www.googleapis.com/auth/youtube.upload"}))
    with pytest.raises(accounts.ConnectError):
        asyncio.run(accounts.youtube_finish("forged", "code"))
    assert not calls
    with pytest.raises(accounts.ConnectError, match="every permission"):
        asyncio.run(accounts.youtube_finish(q["state"], "code"))
    assert not config.youtube_ready()


def test_claude_login_waits_shows_link_and_can_be_cancelled():
    async def main():
        login = accounts.ClaudeLogin()
        fake = "import time; print('Visit https://claude.ai/oauth/authorize?x=1 now', flush=True); time.sleep(30)"
        login.job = asyncio.create_task(login._run([sys.executable, "-c", fake]))
        for _ in range(100):
            if login.link:
                break
            await asyncio.sleep(0.05)
        assert login.waiting() and login.link == "https://claude.ai/oauth/authorize?x=1"
        login.cancel()
        await asyncio.wait([login.job])
        assert not login.waiting() and not login.link
        await login._run([sys.executable, "-c", "raise SystemExit(1)"])
        assert "did not finish" in login.problem
    asyncio.run(main())


def test_status_never_contains_secrets(monkeypatch):
    async def claude(): return accounts.OFF
    monkeypatch.setattr(accounts, "_claude", claude)
    answers(monkeypatch, ("/me", {"user_id": "7", "username": "me"}))
    config.save({"IG_ACCESS_TOKEN": "SECRETTOKEN", "IG_USER_ID": "7", "FAL_KEY": "SECRETKEY"})
    got = asyncio.run(accounts.status())
    assert got["instagram"] == {"state": "on", "note": "Connected as @me"} and got["fal"]["state"] == "on" and "SECRET" not in str(got)


def test_wrong_youtube_channel_is_refused(monkeypatch):
    monkeypatch.setenv("YT_HANDLE", "@Mine-1")
    def reply(handle):
        answers(monkeypatch, ("/token", {"access_token": "a", "refresh_token": "refresh1", "scope": accounts.YT_SCOPES}),
                ("/channels", {"items": [{"id": "UC1", "snippet": {"title": "Chan", "customUrl": handle}}]}))
    reply("@other")
    with pytest.raises(accounts.ConnectError, match="@mine-1"):
        asyncio.run(accounts.youtube_finish(begin()["state"], "code"))
    assert not config.youtube_ready()
    reply("@mine-1")
    asyncio.run(accounts.youtube_finish(begin()["state"], "code"))
    assert config.youtube_ready()
