"""Images and video. With FAL_KEY: AI models. Without: free designed cards and ffmpeg motion."""
import asyncio
import base64
import shutil
import textwrap
import uuid
from pathlib import Path

import aiohttp
from PIL import Image, ImageDraw, ImageFont

from . import config

SIZES = {"portrait": (1080, 1920), "square": (1080, 1080), "landscape": (1920, 1080)}
FAL_SIZES = {"portrait": "portrait_16_9", "square": "square_hd", "landscape": "landscape_16_9"}
DEFAULT_IMAGE, DEFAULT_VIDEO = "fal-ai/flux/schnell", "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"


class MediaError(Exception):
    pass


def paid() -> bool:
    return config.has("FAL_KEY")


def price(kind: str) -> str:
    model = config.get("FAL_IMAGE_MODEL", DEFAULT_IMAGE) if kind == "image" else config.get("FAL_VIDEO_MODEL", DEFAULT_VIDEO)
    known = {DEFAULT_IMAGE: "about $0.01", DEFAULT_VIDEO: "about $0.35 for 5 seconds"}
    return f"{model}, {known.get(model, 'see its price on fal.ai')}"


def _path(ext: str) -> Path:
    config.MEDIA.mkdir(parents=True, exist_ok=True)
    return config.MEDIA / f"{uuid.uuid4().hex[:12]}.{ext}"


def _artifact(kind: str, path: Path, url: str | None = None, ai: bool = False) -> dict:
    return {"kind": kind, "file": path.name, "public_url": url, "ai": ai}


async def _fal(model: str, body: dict, timeout: int) -> dict:
    headers = {"Authorization": f"Key {config.get('FAL_KEY')}"}
    async with aiohttp.ClientSession(headers=headers, timeout=aiohttp.ClientTimeout(total=120)) as http:
        async def call(method, url, **kw):
            async with http.request(method, url, **kw) as r:
                data = await r.json(content_type=None)
                if r.status >= 400:
                    raise MediaError(f"fal.ai error {r.status}: {str((data or {}).get('detail', data))[:250]}")
                return data
        job = await call("POST", f"https://queue.fal.run/{model}", json=body)
        try:
            async with asyncio.timeout(timeout):
                while True:
                    status = await call("GET", job["status_url"])
                    if status["status"] == "COMPLETED":
                        break
                    await asyncio.sleep(2)
        except (TimeoutError, asyncio.CancelledError) as e:
            try:  # do not keep paying for something nobody waits for
                await call("PUT", job["cancel_url"])
            except Exception:
                pass
            if isinstance(e, asyncio.CancelledError):
                raise
            raise MediaError("fal.ai took too long, so the job was cancelled.") from e
        if status.get("error"):
            raise MediaError(f"fal.ai: {str(status['error'])[:250]}")
        return await call("GET", job["response_url"])


async def _download(url: str, path: Path) -> None:
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300)) as http:
        async with http.get(url) as r:
            r.raise_for_status()
            with path.open("wb") as f:
                async for chunk in r.content.iter_chunked(1 << 16):
                    f.write(chunk)


def _font(text: str, size: int):
    names = ["Nirmala.ttc", "NotoSansTelugu-Bold.ttf" if any("\u0c00" <= c <= "\u0c7f" for c in text) else "NotoSansDevanagari-Bold.ttf"] if any("\u0900" <= c <= "\u0dff" for c in text) else ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def draw_card(headline: str, shape: str) -> Path:
    w, h = SIZES[shape]
    img = Image.new("RGB", (w, h), "#F7F8FB")
    d = ImageDraw.Draw(img)
    size = w // 9
    font = _font(headline, size)
    d.ellipse((w * .45, h - w * .55, w * 1.25, h + w * .25), fill="#2156F5")
    d.ellipse((w * .78, h * .07, w * .9, h * .07 + w * .12), fill="#E5383B")
    lines = textwrap.wrap(headline or "Untitled", 13)[:6]
    y = h * .5 - len(lines) * size * 1.15 / 2
    for line in lines:
        d.text((w * .09, y), line, font=font, fill="#0B1B3F")
        y += size * 1.15
    path = _path("jpg")
    img.save(path, quality=93)
    return path


async def image(prompt: str, headline: str, shape: str, use_ai: bool) -> dict:
    if not use_ai:
        return _artifact("image", await asyncio.to_thread(draw_card, headline, shape))
    out = await _fal(config.get("FAL_IMAGE_MODEL", DEFAULT_IMAGE), {"prompt": prompt, "image_size": FAL_SIZES[shape]}, 300)
    url = out["images"][0]["url"]
    path = _path("jpg")
    await _download(url, path)
    return _artifact("image", path, url, True)


async def video(motion: str, frame: dict, use_ai: bool) -> dict:
    src = config.MEDIA / frame["file"]
    path = _path("mp4")
    if use_ai:
        link = frame["public_url"] or "data:image/jpeg;base64," + base64.b64encode(src.read_bytes()).decode()
        out = await _fal(config.get("FAL_VIDEO_MODEL", DEFAULT_VIDEO), {"prompt": motion, "image_url": link}, 1200)
        url = out["video"]["url"]
        await _download(url, path)
        return _artifact("video", path, url, True)
    if not shutil.which("ffmpeg"):
        raise MediaError("ffmpeg is not installed, so the free video could not be made.")
    zoom = ("scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
            "zoompan=z='1+0.12*on/180':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d=180:s=1080x1920:fps=30,format=yuv420p")
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-v", "error", "-filter_threads", "1", "-i", str(src), "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-vf", zoom, "-t", "6", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-threads", "2", "-x264-params", "rc-lookahead=8", "-c:a", "aac",  # fits a server with 512 MB
        "-movflags", "+faststart", str(path), stderr=asyncio.subprocess.PIPE)
    try:
        _, err = await proc.communicate()
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode == -9:
        raise MediaError("The video needed more memory than this computer has.")
    if proc.returncode:
        raise MediaError(f"ffmpeg failed: {err.decode(errors='replace')[-200:]}")
    return _artifact("video", path)
