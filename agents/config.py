"""Settings come from .env (or real environment variables, which win)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MEDIA = DATA / "media"
CLAUDE_HOME = Path.home() / ".agent-team" / "claude"  # this app's own Claude login


def load_env(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip("\"'")
        if value:
            os.environ.setdefault(key.strip(), value)


def save(values: dict[str, str], path: Path | None = None) -> None:
    """Changes only these keys in .env (an empty value removes it) and keeps everything else in the file."""
    path = path or ROOT / ".env"
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    kept = [l for l in lines if l.lstrip().startswith("#") or l.split("=", 1)[0].strip() not in values]
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(kept + [f"{k}={v}" for k, v in values.items() if v]) + "\n", encoding="utf-8")
    tmp.replace(path)
    for k, v in values.items():
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)


def get(key: str, default: str = "") -> str:
    return os.environ.get(key) or default


def has(*keys: str) -> bool:
    return all(os.environ.get(k) for k in keys)


def instagram_ready() -> bool:
    return has("IG_USER_ID", "IG_ACCESS_TOKEN")


def youtube_ready() -> bool:
    return has("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
