"""Builds the public demo as a plain website:  python demo/build.py OUTPUT_FOLDER

It records one real run of the free demo brain and lets the dashboard replay it in the browser. It reads no .env, keys,
accounts or saved data, and the website has no server, so a visitor cannot reach anything of yours."""
import asyncio
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents import brains, config, core, media, outbox  # noqa: E402
from agents.roster import ROLES  # noqa: E402

CODE = "https://github.com/Harsha56858/my-offfice"
NOTICE = f"""<p id="demonote"><strong>Live demo.</strong> You will see a recorded sample run, whatever you type. No AI is used and nothing is posted. <a href="{CODE}">Get the code and run your own</a></p>"""
STYLE = """<style>#links,#ideas,#mic,#langbox,#ask label:has(#brain){display:none!important}#demonote{margin:0 0 0 auto;max-width:640px;font-size:14.5px}#demonote a{font-weight:600;color:var(--blue)}@media(max-width:900px){#demonote{margin:4px 0 0}header{flex-wrap:wrap}}</style>"""
ABOUT = """<meta name="description" content="Watch ten AI agents divide one task and work together in a 3D office. Open source.">"""


async def record(work: Path) -> list[dict]:
    config.DATA, config.MEDIA = work, work / "media"
    config.MEDIA.mkdir(parents=True)
    media.paid = lambda: False
    box = outbox.Outbox(work / "outbox.json")
    run, frames, seen = core.Run("Demo", brains.DemoBrain(), box), [], set()
    run.start()
    async for snap in run.watch():
        snap = json.loads(json.dumps(snap))
        for n in snap["nodes"]:
            for k in ("started", "ended"):
                n[k] = n[k] and round(n[k] - run.created, 2)
        new = [i for i in box.items.values() if i["id"] not in seen]
        seen.update(i["id"] for i in new)
        frames.append({"at": round(time.time() - run.created, 2), "snap": snap, "outbox": json.loads(json.dumps(new))})
    bad = [n["title"] for n in frames[-1]["snap"]["nodes"] if n["status"] != "done"]
    if bad or frames[-1]["snap"]["state"] != "done":
        raise SystemExit(f"The sample run did not finish: {bad}")
    return frames


def page() -> str:
    html = (ROOT / "static/index.html").read_text(encoding="utf-8")
    for old, new, times in [('"/static/', '"./static/', None), ('"/media/', '"./media/', 2), ("</head>", ABOUT + STYLE + "</head>", 1),
                            ('<div id="links"></div>', '<div id="links"></div>' + NOTICE, 1), ("<script>\nconst $ =", '<script src="./demo.js"></script>\n<script>\nconst $ =', 1)]:
        found = html.count(old)
        if not found or (times and found != times):
            raise SystemExit(f"index.html changed: found {old!r} {found} times.")
        html = html.replace(old, new)
    return html


def main(out: Path):
    if out.exists() and any(p.name != ".git" for p in out.iterdir()):
        raise SystemExit(f"{out} is not empty.")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        frames = asyncio.run(record(Path(tmp) / "data"))
        shutil.copytree(Path(tmp) / "data/media", out / "media")
    team = [{"role": k, "name": r.name, "does": r.does} for k, r in ROLES.items()]
    (out / "demo.json").write_text(json.dumps({"team": team, "frames": frames}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out / "index.html").write_text(page(), encoding="utf-8", newline="\n")
    shutil.copy(ROOT / "demo/demo.js", out)
    shutil.copy(ROOT / "LICENSE", out)
    shutil.copytree(ROOT / "static", out / "static", ignore=shutil.ignore_patterns("index.html"))
    (out / ".nojekyll").touch()
    print(f"Built {out}: {len(frames)} steps, {frames[-1]['at']:.0f} seconds")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
