import asyncio
import json
import time

import pytest

from agents import brains, config, core, media, roster, social
from agents.core import Run, check_plan
from agents.outbox import Outbox


def task(key, role="writer", deps=(), split=False):
    return {"key": key, "role": role, "title": key, "brief": key, "depends_on": list(deps), "split": split}


def plan(*tasks):
    return roster.Plan(reason="r", tasks=list(tasks))


class Fake:
    """A scripted brain that records how many agents think at the same time."""
    def __init__(self, *plans, fail=(), delay=0.02):
        self.plans, self.fail, self.delay = list(plans), fail, delay
        self.now = self.peak = 0
        self.log = []

    async def ask(self, system, prompt, schema=None, web=False, tag=""):
        self.now += 1
        self.peak = max(self.peak, self.now)
        try:
            await asyncio.sleep(self.delay)
            self.log.append((tag, prompt))
            if tag == "plan":
                return self.plans.pop(0)
            if tag == "split":
                return roster.SubPlan(tasks=[{"title": "s1", "brief": "s1"}, {"title": "s2", "brief": "s2"}])
            brief = prompt.split("Your brief: ")[-1].split("\n")[0]
            if brief in self.fail and "<work from=\"s" not in prompt:
                raise brains.BrainError("boom")
            if schema is roster.InstagramPost:
                return schema(format="image", caption="cap")
            if schema is roster.ImageJob:
                return schema(prompt="p", headline="Hello", shape="square")
            return f"out:{brief}"
        finally:
            self.now -= 1


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "MEDIA", tmp_path / "media")
    for k in ("FAL_KEY", "IG_USER_ID", "IG_ACCESS_TOKEN", "YT_CLIENT_ID", "MAX_AGENTS", "MAX_PARALLEL", "IG_HOST"):
        monkeypatch.delenv(k, raising=False)


def go(brain, during=None):
    async def main():
        run = Run("do it", brain, Outbox())
        run.start()
        if during:
            await during(run)
        await run.job
        return run
    return asyncio.run(main())


def test_parallel_order_and_handover():
    b = Fake(plan(task("a"), task("b"), task("c", deps=["a", "b"])))
    run = go(b)
    assert run.state == "done" and b.peak == 2
    c = next(p for t, p in b.log if "Your brief: c" in p)
    assert "out:a" in c and "out:b" in c
    assert run.nodes["c"].started >= max(run.nodes["a"].ended, run.nodes["b"].ended)


def test_parallel_limit(monkeypatch):
    monkeypatch.setenv("MAX_PARALLEL", "2")
    b = Fake(plan(*[task(f"t{i}") for i in range(7)]))
    assert go(b).state == "done" and b.peak == 2


def test_split_makes_sub_agents_even_with_one_slot(monkeypatch):
    monkeypatch.setenv("MAX_PARALLEL", "1")
    run = go(Fake(plan(task("a", split=True))))
    assert run.state == "done" and [n.parent for n in run.nodes.values()] == [None, "lead", "a", "a"]


def test_split_respects_agent_cap(monkeypatch):
    monkeypatch.setenv("MAX_AGENTS", "5")
    run = go(Fake(plan(task("a", split=True), task("b", split=True))))
    assert run.state == "done" and len(run.nodes) <= 5


def test_one_sub_agent_failing_is_reported():
    run = go(Fake(plan(task("a", split=True)), fail=("s1",)))
    assert run.nodes["a"].status == "done" and "s1" in run.nodes["a"].note


def test_failure_skips_only_dependents():
    run = go(Fake(plan(task("a"), task("b", deps=["a"]), task("c")), fail=("a",)))
    assert [run.nodes[k].status for k in "abc"] == ["failed", "skipped", "done"] and run.state == "done"


def test_everything_failing_fails_the_run():
    run = go(Fake(plan(task("a")), fail=("a",)))
    assert run.state == "failed" and "boom" in run.nodes["lead"].note


def test_bad_plan_gets_one_correction():
    bad = plan(task("a", deps=["b"]), task("b", deps=["a"]))
    b = Fake(bad, plan(task("a")))
    assert go(b).state == "done" and "circle" in b.log[1][1]
    assert go(Fake(bad, bad)).state == "failed"


@pytest.mark.parametrize("p,word", [
    (plan(), "1 to 9"), (plan(task("a"), task("a")), "unique"), (plan(task("a", "ghost")), "Unknown"),
    (plan(task("a", deps=["x"])), "unknown"), (plan(task("a", "instagram")), "image or video"),
    (plan(task("i", "image"), task("y", "youtube", ["i"])), "video")])
def test_plan_checks(p, word):
    assert word in check_plan(p)


def test_stop():
    async def stop(run):
        while "a" not in run.nodes or run.nodes["a"].status != "working":
            await asyncio.sleep(0.01)
        run.job.cancel()
    run = go(Fake(plan(task("a")), delay=0.5), stop)
    assert run.state == "stopped" and all(n.status == "stopped" for n in run.nodes.values())


def test_team_talk_reaches_the_dashboard():
    p = plan(task("a"))
    p.talk = [roster.TalkLine(role="lead", line=" Hello team. "), roster.TalkLine(role="nobody", line="x"), roster.TalkLine(role="writer", line="")]
    assert go(Fake(p)).snapshot()["talk"] == [{"role": "lead", "line": "Hello team."}]


def test_paid_ai_is_asked_first_and_can_be_refused(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "x")
    used = []
    async def image(prompt, headline, shape, ai):
        used.append(ai)
        return {"kind": "image", "file": "f.jpg", "public_url": None, "ai": ai}
    monkeypatch.setattr(media, "image", image)
    async def refuse(run):
        while "i" not in run.spend:
            await asyncio.sleep(0.01)
        assert run.nodes["i"].status == "asking" and used == []
        assert run.answer_spend("i", False) and not run.answer_spend("i", True)
    assert go(Fake(plan(task("i", "image"))), refuse).state == "done" and used == [False]


def box_item(**kw):
    box = Outbox()
    return box, box.add("instagram", "cap", demo=False, media={"kind": "image", "file": "a.jpg", "public_url": "https://x/a.jpg"}, **kw)


def test_post_waits_for_approval_then_sends_once(monkeypatch):
    sent = []
    async def post(m, text):
        sent.append(text)
        await asyncio.sleep(0.02)
        return "ok"
    monkeypatch.setattr(social, "post_instagram", post)
    run = go(Fake(plan(task("i", "image"), task("p", "instagram", ["i"]))))
    item = next(iter(run.outbox.items.values()))
    assert sent == [] and item["state"] == "waiting" and item["media"]["kind"] == "image"
    async def twice():
        return await asyncio.gather(run.outbox.decide(item["id"], True, "edited"), run.outbox.decide(item["id"], True), return_exceptions=True)
    results = asyncio.run(twice())
    assert sent == ["edited"] and isinstance(results[1], ValueError) and item["state"] == "sent"


def test_refused_can_retry_but_unsure_cannot(monkeypatch):
    box, item = box_item()
    async def refuse(*a): raise social.SocialError("no")
    async def lost(*a): raise social.Unsure("lost")
    monkeypatch.setattr(social, "post_instagram", refuse)
    assert asyncio.run(box.decide(item["id"], True))["state"] == "failed"
    monkeypatch.setattr(social, "post_instagram", lost)
    assert asyncio.run(box.decide(item["id"], True))["state"] == "unsure"
    with pytest.raises(ValueError):
        asyncio.run(box.decide(item["id"], True))


def test_restart_while_sending_is_unsure():
    box, item = box_item()
    item["state"] = "sending"
    box.save()
    assert Outbox().items[item["id"]]["state"] == "unsure"


def fake_api(monkeypatch, answers):
    calls = []
    async def call(http, method, url, **kw):
        calls.append((method, url, kw))
        for part, answer in answers:
            if part in url:
                return answer
        raise AssertionError(url)
    monkeypatch.setattr(social, "_call", call)
    monkeypatch.setenv("IG_USER_ID", "77")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "tok")
    return calls


def test_instagram_steps(monkeypatch):
    calls = fake_api(monkeypatch, [("/77/media_publish", {"id": "M"}), ("/77/media", {"id": "C"}), ("/C", {"status_code": "FINISHED"})])
    asyncio.run(social.post_instagram({"kind": "video", "file": "v.mp4", "public_url": "https://x/v.mp4"}, "hi", 0))
    assert [c[1].rsplit("/v27.0/")[1] for c in calls] == ["77/media", "C", "77/media_publish"]
    assert calls[0][2]["json"] == {"caption": "hi", "media_type": "REELS", "video_url": "https://x/v.mp4"}
    assert calls[2][2]["json"] == {"creation_id": "C"} and calls[2][2]["final"]
    with pytest.raises(social.SocialError, match="public web link"):
        asyncio.run(social.post_instagram({"kind": "image", "file": "a.jpg", "public_url": None}, "hi"))


def test_own_comments_are_ignored(monkeypatch):
    fake_api(monkeypatch, [("/P/comments", {"data": [{"id": "1", "text": "hi", "username": "fan"}, {"id": "2", "text": "x", "username": "me"}, {"id": "3", "text": "y", "username": "fan2", "replies": {"data": [{"username": "me"}]}}]}),
                           ("/77/media", {"data": [{"id": "P"}]}), ("/77", {"username": "me"})])
    found, problems = asyncio.run(social.comments())
    assert [c["id"] for c in found] == ["1"] and not problems


def test_real_http_errors(monkeypatch):
    """A refusal is certain; a server crash or cut connection at the last step is not."""
    from aiohttp import web
    async def main():
        async def bad(r): return web.json_response({"error": {"message": "bad token"}}, status=400)
        async def crash(r): return web.Response(status=502)
        app = web.Application()
        app.router.add_post("/bad", bad)
        app.router.add_post("/crash", crash)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        async with social._http("t") as http:
            with pytest.raises(social.SocialError, match="bad token"):
                await social._call(http, "POST", base + "/bad", final=True)
            with pytest.raises(social.Unsure):
                await social._call(http, "POST", base + "/crash", final=True)
            with pytest.raises(social.SocialError):
                await social._call(http, "POST", base + "/crash")
        await runner.cleanup()
        async with social._http("t") as http:
            with pytest.raises(social.Unsure):
                await social._call(http, "POST", base + "/bad", final=True)
    asyncio.run(main())


def test_claude_code_has_no_tools_unless_needed(monkeypatch):
    monkeypatch.setattr(brains, "claude_exe", lambda: "claude")
    b = brains.ClaudeCodeBrain()
    cmd = b.command("sys", roster.Plan)
    assert cmd[cmd.index("--tools") + 1] == "" and "--allowedTools" not in cmd
    json.loads(cmd[cmd.index("--json-schema") + 1])
    cmd = b.command("sys", web=True)
    assert cmd[cmd.index("--tools") + 1] == "WebSearch"


def test_claude_code_answers():
    parse = brains.ClaudeCodeBrain.parse
    assert parse('{"result":" hi ","is_error":false}', "", 0) == "hi"
    assert parse('{"structured_output":{"tasks":[]},"result":""}', "", 0, roster.SubPlan).tasks == []
    for out, code in (('{"is_error":true,"result":"Not logged in"}', 1), ("", 1), ('{"result":"no json"}', 0)):
        with pytest.raises(brains.BrainError):
            parse(out, "", code, roster.SubPlan)


def test_demo_end_to_end_makes_real_files(tmp_path):
    b = brains.DemoBrain()
    b.delay = 0
    run = go(b)
    assert run.state == "done", run.nodes["lead"].note
    assert all(n.status == "done" for n in run.nodes.values()), [(n.id, n.note) for n in run.nodes.values()]
    assert sorted(i["kind"] for i in run.outbox.items.values()) == ["instagram", "reply", "youtube"]
    video = run.nodes["reel"].artifacts[-1]
    assert (tmp_path / "media" / video["file"]).stat().st_size > 10000
    item = next(i for i in run.outbox.items.values() if i["kind"] == "instagram")
    assert "nothing was really posted" in asyncio.run(run.outbox.decide(item["id"], True))["note"]


def test_server_blocks_other_websites():
    from fastapi.testclient import TestClient
    import app
    c = TestClient(app.app, base_url="http://127.0.0.1")
    assert c.get("/").status_code == 200
    assert c.post("/api/runs", json={"task": "hello", "brain": "demo"}).status_code == 403
    assert c.get("/api/outbox", headers={"Host": "evil.com"}).status_code == 400
    assert c.post("/api/runs", json={"task": "hello", "brain": "nope"}, headers={"X-Agent-Team": "1"}).status_code == 400


def test_bad_login_says_what_to_do():
    with pytest.raises(brains.BrainError, match="log in"):
        brains.ClaudeCodeBrain.parse('{"is_error":true,"result":"Failed to authenticate. API Error: 401 Invalid bearer token"}', "", 1)


def test_claude_code_ignores_other_tools_tokens(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "old")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:1")
    env = brains.ClaudeCodeBrain.env()
    assert env["CLAUDE_CONFIG_DIR"] == str(config.CLAUDE_HOME)
    assert "PATH" in {k.upper() for k in env} and not [k for k in env if k.startswith("ANTHROPIC")]
