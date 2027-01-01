"""Instagram and YouTube through their official APIs only."""
import asyncio
import contextlib
import json
import os
import tempfile
from pathlib import Path

import aiohttp

from . import config, library
from .brains import run_program


class SocialError(Exception):
    """It definitely was not published."""


class Unsure(Exception):
    """The connection broke at the last step: it may or may not be published."""


async def _call(http, method, url, final=False, want="json", **kw):
    try:
        async with http.request(method, url, **kw) as r:
            data = await r.json(content_type=None) if "json" in r.headers.get("Content-Type", "") else {}
            if r.status >= 500 and final:
                raise Unsure(f"The server answered with error {r.status}.")
            if r.status >= 400:
                err = (data or {}).get("error", data)
                msg = err.get("message") if isinstance(err, dict) else err
                raise SocialError(f"{r.status}: {str(msg or r.reason)[:300]}")
            return dict(r.headers) if want == "headers" else data
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
        raise (Unsure if final else SocialError)(f"Connection problem ({type(e).__name__}).") from e


def _http(token: str):
    return aiohttp.ClientSession(headers={"Authorization": f"Bearer {token}"}, timeout=aiohttp.ClientTimeout(total=900))


# ---------- Instagram ----------
def _ig(path: str) -> str:
    return f"https://{config.get('IG_HOST', 'graph.instagram.com')}/{config.get('IG_API_VERSION', 'v27.0')}/{path}"


async def probe(path: Path) -> dict:
    """Width, height, seconds and Mbit per second of a video."""
    try:
        out, _, _ = await run_program(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration,bit_rate",
                                       "-of", "json", str(path)], dict(os.environ))
        got = json.loads(out)
        v, f = got["streams"][0], got["format"]
        return {"width": v["width"], "height": v["height"], "seconds": float(f["duration"]), "mbit": float(f["bit_rate"]) / 1e6}
    except (TimeoutError, OSError, ValueError, KeyError, IndexError) as e:
        raise SocialError("This video file could not be read.") from e


def _index_first(path: Path) -> bool:
    """Instagram wants the file's index (moov) before the picture data."""
    with path.open("rb") as f:
        while len(head := f.read(8)) == 8:
            size, kind, used = int.from_bytes(head[:4], "big"), head[4:], 8
            if kind in (b"moov", b"mdat"):
                return kind == b"moov"
            if size == 1:
                size, used = int.from_bytes(f.read(8), "big"), 16
            if size < used:
                return False
            f.seek(size - used, 1)
    return False


@contextlib.asynccontextmanager
async def _for_instagram(path: Path):
    """The file itself when it fits Instagram's rules, or a temporary lighter copy. The original is never changed."""
    info = await probe(path)
    if not 3 <= info["seconds"] <= 900:
        raise SocialError("Instagram only takes videos from 3 seconds to 15 minutes long.")
    heavy = info["mbit"] > 24 or info["width"] > 1920 or path.stat().st_size > 290e6
    if not heavy and _index_first(path):
        yield path
        return
    with tempfile.TemporaryDirectory(prefix="agent-team-") as folder:
        copy = Path(folder) / "reel.mp4"
        rate = min(16, 2100 / info["seconds"])  # also keeps it under 300 MB
        how = (["-vf", "scale='min(1920,iw)':-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-maxrate", f"{rate:.2f}M", "-bufsize", f"{rate * 2:.2f}M",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"] if heavy else ["-c", "copy"])
        try:
            _, err, code = await run_program(["ffmpeg", "-v", "error", "-y", "-i", str(path), *how, "-movflags", "+faststart", str(copy)], dict(os.environ), timeout=900)
        except (TimeoutError, OSError) as e:
            raise SocialError("The video could not be made ready for Instagram.") from e
        if code:
            raise SocialError(f"The video could not be made ready for Instagram. {err.decode('utf-8', 'replace')[-200:]}")
        yield copy


async def post_instagram(media: dict, caption: str, poll: float = 15) -> str:
    if not config.instagram_ready():
        raise SocialError("Instagram is not connected. Add IG_USER_ID and IG_ACCESS_TOKEN to .env.")
    user, token = config.get("IG_USER_ID"), config.get("IG_ACCESS_TOKEN")
    url, reel = media.get("public_url"), media["kind"] == "video"
    local_ok = reel and config.get("IG_HOST") == "graph.facebook.com"
    if not url and not local_ok:
        raise SocialError("Instagram needs the media at a public web link, and this file is only on your PC. "
                          "Make it with FAL_KEY set, or post the file by hand.")
    body: dict = {"caption": caption}
    if reel:
        body["media_type"] = "REELS"
        body.update({"video_url": url} if url else {"upload_type": "resumable"})
    else:
        body["image_url"] = url
    if media.get("ai"):
        body["is_ai_generated"] = True
    async with contextlib.AsyncExitStack() as stack:
        path = None
        if reel and not url:
            source = library.media_path(media)
            if not source.exists():
                raise SocialError("This video was moved or deleted.")
            path = await stack.enter_async_context(_for_instagram(source))
        http = await stack.enter_async_context(_http(token))
        box = (await _call(http, "POST", _ig(f"{user}/media"), json=body))["id"]
        if path:
            with path.open("rb") as f:
                await _call(http, "POST", f"https://rupload.facebook.com/ig-api-upload/{config.get('IG_API_VERSION', 'v27.0')}/{box}",
                            data=f, headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(path.stat().st_size)})
        for _ in range(40):
            state = (await _call(http, "GET", _ig(box), params={"fields": "status_code"})).get("status_code")
            if state == "FINISHED":
                break
            if state in ("ERROR", "EXPIRED"):
                raise SocialError(f"Instagram could not process the media ({state}).")
            await asyncio.sleep(poll)
        else:
            raise SocialError("Instagram took too long to process the media.")
        done = await _call(http, "POST", _ig(f"{user}/media_publish"), final=True, json={"creation_id": box})
    return f"Published on Instagram (media id {done.get('id')})."


async def _ig_comments() -> list[dict]:
    user, found = config.get("IG_USER_ID"), []
    async with _http(config.get("IG_ACCESS_TOKEN")) as http:
        me = (await _call(http, "GET", _ig(user), params={"fields": "username"})).get("username")
        posts = await _call(http, "GET", _ig(f"{user}/media"), params={"fields": "id,caption,comments_count", "limit": "50"})
        for post in [p for p in posts.get("data", []) if p.get("comments_count", 1)][:20]:  # the newest 20 of the last 50 posts that have comments
            got = await _call(http, "GET", _ig(f"{post['id']}/comments"), params={"fields": "id,text,username,replies{username}", "limit": "50"})
            found += [{"platform": "instagram", "id": c["id"], "author": c.get("username", ""), "text": c.get("text", ""),
                       "post": (post.get("caption") or "")[:200]} for c in got.get("data", [])
                      if c.get("username") != me and not any(r.get("username") == me for r in (c.get("replies") or {}).get("data", []))]
    return found


# ---------- YouTube ----------
async def _yt_token() -> str:
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as http:
        got = await _call(http, "POST", "https://oauth2.googleapis.com/token", data={
            "client_id": config.get("YT_CLIENT_ID"), "client_secret": config.get("YT_CLIENT_SECRET"),
            "refresh_token": config.get("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"})
    return got["access_token"]


async def post_youtube(media: dict, title: str, description: str, tags: list[str], privacy: str) -> str:
    if not config.youtube_ready():
        raise SocialError("YouTube is not connected. Add the YT_ values to .env.")
    if media["kind"] != "video":
        raise SocialError("YouTube needs a video.")
    path = library.media_path(media)
    size = str(path.stat().st_size)
    meta = {"snippet": {"title": title[:100], "description": description[:4900], "tags": tags, "categoryId": "22"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "containsSyntheticMedia": bool(media.get("ai"))}}
    async with _http(await _yt_token()) as http:
        head = await _call(http, "POST", "https://www.googleapis.com/upload/youtube/v3/videos", want="headers",
                           params={"uploadType": "resumable", "part": "snippet,status"}, json=meta,
                           headers={"X-Upload-Content-Length": size, "X-Upload-Content-Type": "video/mp4"})
        link = next((v for k, v in head.items() if k.lower() == "location"), None)
        if not link:
            raise SocialError("YouTube did not open an upload.")
        with path.open("rb") as f:
            done = await _call(http, "PUT", link, final=True, data=f, headers={"Content-Length": size, "Content-Type": "video/mp4"})
    return f"Uploaded to YouTube as {privacy}: https://youtu.be/{done.get('id')}"


async def _yt_comments() -> list[dict]:
    channel = config.get("YT_CHANNEL_ID")
    async with _http(await _yt_token()) as http:
        got = await _call(http, "GET", "https://youtube.googleapis.com/youtube/v3/commentThreads", params={
            "part": "snippet", "allThreadsRelatedToChannelId": channel, "maxResults": "30", "textFormat": "plainText"})
    found = []
    for item in got.get("items", []):
        top = item["snippet"]["topLevelComment"]
        s = top["snippet"]
        if s.get("authorChannelId", {}).get("value") != channel:
            found.append({"platform": "youtube", "id": top["id"], "author": s.get("authorDisplayName", ""),
                          "text": s.get("textDisplay", ""), "post": ""})
    return found


async def comments() -> tuple[list[dict], list[str]]:
    """New comments from every connected account, and what went wrong."""
    jobs = {}
    if config.instagram_ready():
        jobs["Instagram"] = _ig_comments()
    if config.youtube_ready() and config.has("YT_CHANNEL_ID"):
        jobs["YouTube"] = _yt_comments()
    results = await asyncio.gather(*jobs.values(), return_exceptions=True)
    found, problems = [], []
    if config.youtube_ready() and not config.has("YT_CHANNEL_ID"):
        problems.append("YouTube comments need YT_CHANNEL_ID in .env.")
    for name, r in zip(jobs, results):
        if isinstance(r, Exception):
            problems.append(f"{name} comments could not be read: {r}")
        else:
            found += r
    return found, problems


async def reply(platform: str, comment_id: str, text: str) -> str:
    if platform == "instagram":
        async with _http(config.get("IG_ACCESS_TOKEN")) as http:
            await _call(http, "POST", _ig(f"{comment_id}/replies"), final=True, json={"message": text})
    else:
        async with _http(await _yt_token()) as http:
            await _call(http, "POST", "https://youtube.googleapis.com/youtube/v3/comments", final=True,
                        params={"part": "snippet"}, json={"snippet": {"parentId": comment_id, "textOriginal": text}})
    return f"Reply sent on {platform.title()}."
