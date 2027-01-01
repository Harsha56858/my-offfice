"""Finished videos that already exist on this PC. They are listed in data/library.json and used from where they are."""
import asyncio
import json
import subprocess
from pathlib import Path

from . import config

LIST, THUMBS = config.DATA / "library.json", config.DATA / "thumbs"
_slots = asyncio.Semaphore(2)


def _load() -> tuple[Path, dict[str, dict]]:
    if not LIST.exists():
        return Path(), {}
    data = json.loads(LIST.read_text(encoding="utf-8"))
    return Path(data["folder"]), {v["id"]: v for v in data["videos"]}


def videos() -> list[dict]:
    folder, items = _load()
    return [{**v, "missing": not (folder / v["file"]).exists()} for v in items.values()]


def path(video_id: str, small: bool = False) -> Path:
    """`small` gives the lighter copy for watching, if there is one. Posting always uses the best file."""
    folder, items = _load()
    if video_id not in items:
        raise KeyError(video_id)
    v = items[video_id]
    light = folder / v["play"] if small and v.get("play") else None
    return light if light and light.exists() else folder / v["file"]


def media_path(media: dict) -> Path:
    return path(media["library"]) if media.get("library") else config.MEDIA / media["file"]


async def thumb(video_id: str) -> Path | None:
    source, out = path(video_id, small=True), THUMBS / f"{video_id}.jpg"
    if out.exists():
        return out
    at = str(_load()[1][video_id].get("thumb", 5))
    async with _slots:
        if not out.exists():
            THUMBS.mkdir(parents=True, exist_ok=True)
            p = await asyncio.create_subprocess_exec("ffmpeg", "-v", "error", "-y", "-ss", at, "-i", str(source), "-frames:v", "1", "-vf", "scale=360:-2", str(out),
                                                     stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            await p.wait()
    return out if out.exists() else None


def show_in_folder(video_id: str) -> None:
    subprocess.Popen(f'explorer /select,"{path(video_id)}"')
