"""Start with:  python app.py   then open http://127.0.0.1:8765"""
import asyncio
import json
import os
import webbrowser
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import urlencode

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agents import accounts, brains, config, gate, library, social
from agents.core import Run
from agents.outbox import Outbox
from agents.roster import ROLES

config.load_env()
config.MEDIA.mkdir(parents=True, exist_ok=True)


def own_page(x_agent_team: str = Header(default="")):
    """Other websites cannot send this header to us, so they cannot start runs or approve posts."""
    if x_agent_team != "1":
        raise HTTPException(403, "Open the dashboard to do this.")


PORT = int(os.environ.get("PORT", "8765"))
HOST = os.environ.get("HOST", "127.0.0.1")
PUBLIC = os.environ.get("PUBLIC_HOST") or os.environ.get("RENDER_EXTERNAL_HOSTNAME") or ""  # for example my-office.onrender.com


@asynccontextmanager
async def lifespan(_):
    fresh = asyncio.create_task(accounts.keep_instagram_fresh())
    yield
    fresh.cancel()
    accounts.claude_login.cancel()


app = FastAPI(title="Agent team", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"] + ([PUBLIC] if PUBLIC else []))
app.add_middleware(gate.Gate)  # added last, so it is asked first
app.mount("/media", StaticFiles(directory=config.MEDIA), name="media")
app.mount("/static", StaticFiles(directory=config.ROOT / "static"), name="static")
runs: dict[str, Run] = {}
outbox = Outbox()


class NewRun(BaseModel):
    task: str = Field(min_length=3, max_length=20000)
    brain: str


class Decision(BaseModel):
    approve: bool
    text: str | None = None
    title: str | None = Field(None, max_length=300)
    privacy: str = Field("private", pattern="^(private|unlisted|public)$")


def find(run_id: str) -> Run:
    if run_id not in runs:
        raise HTTPException(404, "That run is not open any more.")
    return runs[run_id]


@app.get("/")
def page():
    return FileResponse(config.ROOT / "static/index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/status")
def status():
    return {"brains": brains.available(), "default": brains.default(),
            "latest": next(reversed(runs), None), "online": bool(gate.password()),
            "team": [{"role": k, "name": r.name, "does": r.does} for k, r in ROLES.items()]}


class Login(BaseModel):
    key: str = Field("", max_length=2000)
    client_id: str = Field("", max_length=300)
    client_secret: str = Field("", max_length=300)


@app.get("/api/accounts")
async def list_accounts():
    return await accounts.status()


@app.post("/api/accounts/{name}", dependencies=[Depends(own_page)])
async def connect(name: str, body: Login):
    try:
        if name == "claude":
            accounts.claude_login.start()
        elif name == "claude-api":
            await accounts.connect_claude_api(body.key)
        elif name == "instagram":
            await accounts.connect_instagram(body.key)
        elif name == "fal":
            accounts.connect_fal(body.key)
        elif name == "youtube":
            return {"open": accounts.youtube_login(body.client_id, body.client_secret, (f"https://{PUBLIC}" if PUBLIC else f"http://127.0.0.1:{PORT}") + "/oauth/youtube")}
        else:
            raise HTTPException(404, "Unknown account.")
    except accounts.ConnectError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.post("/api/accounts/{name}/disconnect", dependencies=[Depends(own_page)])
async def disconnect(name: str):
    if name == "claude":  # only stops a login that is waiting
        accounts.claude_login.cancel()
        return {"ok": True}
    try:
        accounts.disconnect(name)
    except accounts.ConnectError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.get("/oauth/youtube")
async def youtube_back(state: str = "", code: str = ""):
    """Google sends the browser back here. The secret `state` proves that we started this login."""
    try:
        await accounts.youtube_finish(state, code)
        said = {"connected": "YouTube"}
    except accounts.ConnectError as e:
        said = {"problem": str(e)}
    return RedirectResponse("/?" + urlencode(said), status_code=303)


@app.post("/api/runs", dependencies=[Depends(own_page)])
async def new_run(body: NewRun):
    if any(r.state == "running" for r in runs.values()):
        raise HTTPException(409, "The team is still busy. Wait for it, or stop it first.")
    try:
        run = Run(body.task.strip(), brains.make(body.brain), outbox)
    except brains.BrainError as e:
        raise HTTPException(400, str(e)) from e
    runs[run.id] = run
    run.start()
    return {"id": run.id}


@app.get("/api/runs/{run_id}/events")
async def events(run_id: str):
    run = find(run_id)

    async def stream():
        async for snap in run.watch():
            yield f"data: {json.dumps(snap, ensure_ascii=False)}\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/api/runs/{run_id}/stop", dependencies=[Depends(own_page)])
async def stop(run_id: str):
    run = find(run_id)
    if run.state == "running":
        run.job.cancel()
    return {"ok": True}


@app.post("/api/runs/{run_id}/spend/{node_id}", dependencies=[Depends(own_page)])
async def spend(run_id: str, node_id: str, body: Decision):
    if not find(run_id).answer_spend(node_id, body.approve):
        raise HTTPException(409, "This was already answered.")
    return {"ok": True}


@app.get("/api/library")
def list_library():
    return library.videos()


def library_file(video_id: str, small: bool = False):
    try:
        file = library.path(video_id, small)
    except KeyError as e:
        raise HTTPException(404, "Not found.") from e
    if not file.exists():
        raise HTTPException(404, "This video was moved or deleted.")
    return file


@app.get("/library/{video_id}/video")
def library_video(video_id: str):
    return FileResponse(library_file(video_id, small=True), media_type="video/mp4")


@app.get("/library/{video_id}/thumb")
async def library_thumb(video_id: str):
    library_file(video_id)
    if not (file := await library.thumb(video_id)):
        raise HTTPException(404, "No picture.")
    return FileResponse(file, headers={"Cache-Control": "max-age=3600"})


@app.post("/api/library/{video_id}/show", dependencies=[Depends(own_page)])
def library_show(video_id: str):
    library_file(video_id)
    library.show_in_folder(video_id)
    return {"ok": True}


@app.post("/api/library/{video_id}/{place}", dependencies=[Depends(own_page)])
async def library_prepare(video_id: str, place: Literal["youtube", "instagram"]):
    """Only puts it in the outbox. Posting still needs a separate approval there."""
    file = library_file(video_id)
    v = next(v for v in library.videos() if v["id"] == video_id)
    warning = [v["note"]] if v["note"] else []
    if place == "instagram":
        if not config.instagram_ready() or config.get("IG_HOST") != "graph.facebook.com":
            raise HTTPException(409, "Connect Instagram first, with a token from “Unified login”.")
        try:
            info = await social.probe(file)
        except social.SocialError as e:
            raise HTTPException(409, str(e)) from e
        if info["width"] > info["height"]:
            warning.append("This video is wide, so Instagram shows it small with empty space above and below.")
    for i in outbox.items.values():
        if i["kind"] == place and (i["media"] or {}).get("library") == video_id:
            if i["state"] in ("waiting", "failed", "sending"):
                raise HTTPException(409, "This video is already waiting under To approve.")
            if i["state"] in ("sent", "unsure"):
                warning.append("You may have posted this video here before.")
    extra = {"title": v["title"], "tags": v["tags"]} if place == "youtube" else {}
    return outbox.add(place, v["text"], demo=False, media={"kind": "video", "library": video_id, "ai": v["ai"]}, warning=" ".join(dict.fromkeys(warning)), **extra)


@app.get("/api/outbox")
def list_outbox():
    return sorted(outbox.items.values(), key=lambda i: -i["created"])[:100]


@app.post("/api/outbox/{item_id}", dependencies=[Depends(own_page)])
async def decide(item_id: str, body: Decision):
    if item_id not in outbox.items:
        raise HTTPException(404, "Not found.")
    try:
        return await outbox.decide(item_id, body.approve, body.text, body.privacy, body.title)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


if __name__ == "__main__":
    if HOST != "127.0.0.1" and len(gate.password()) < gate.MIN_LENGTH:
        raise SystemExit(f"Set APP_PASSWORD to at least {gate.MIN_LENGTH} characters. Without it, anyone with the link could post from your accounts.")

    class Server(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            if self.started and os.environ.get("OPEN_BROWSER"):  # only once the page can really load
                webbrowser.open(f"http://127.0.0.1:{PORT}")

    Server(uvicorn.Config(app, host=HOST, port=PORT)).run()
