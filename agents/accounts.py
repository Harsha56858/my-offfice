"""Connecting accounts from the dashboard. Secrets go into .env on this PC and are never sent back to the page."""
import asyncio
import base64
import hashlib
import json
import re
import secrets
import time
from urllib.parse import urlencode

import aiohttp

from . import brains, config, social

YT_SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl"
KEYS = {"claude-api": ["ANTHROPIC_API_KEY"], "fal": ["FAL_KEY"],
        "instagram": ["IG_ACCESS_TOKEN", "IG_USER_ID", "IG_TOKEN_DATE"],
        "youtube": ["YT_REFRESH_TOKEN", "YT_CHANNEL_ID", "YT_CLIENT_ID", "YT_CLIENT_SECRET"]}


class ConnectError(Exception):
    """A message to show the user."""


def clean(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"[\x21-\x7e]{8,1000}", value):
        raise ConnectError("That does not look right. Copy it again without spaces or line breaks.")
    return value


_cache: dict[str, tuple[float, dict]] = {}


async def _cached(name: str, check) -> dict:
    """Live checks cost a request, so each answer is kept for a minute."""
    if name not in _cache or time.time() - _cache[name][0] > 60:
        try:
            result = {"state": "on", "note": await check()}
        except (social.SocialError, social.Unsure) as e:
            result = {"state": "problem", "note": f"Saved, but not working: {e}"}
        _cache[name] = (time.time(), result)
    return _cache[name][1]


OFF = {"state": "off", "note": ""}


# ---------- Claude ----------
class ClaudeLogin:
    """Runs Claude Code's own login, which opens the browser. We never see the password or token."""
    def __init__(self):
        self.job: asyncio.Task | None = None
        self.link = self.problem = ""

    def waiting(self) -> bool:
        return bool(self.job and not self.job.done())

    def start(self):
        if self.waiting():
            return
        exe = brains.claude_exe()
        if not exe:
            raise ConnectError("Claude Code is not installed on this PC.")
        self.link = self.problem = ""
        self.job = asyncio.create_task(self._run([exe, "auth", "login", "--claudeai"]))

    def cancel(self):
        if self.waiting():
            self.job.cancel()

    async def _run(self, command: list[str], limit: float = 300):
        proc = await asyncio.create_subprocess_exec(*command, env=brains.ClaudeCodeBrain.env(), stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            async with asyncio.timeout(limit):
                while chunk := await proc.stdout.read(4096):
                    found = re.search(r"https://(?:[\w-]+\.)*(?:claude\.ai|claude\.com|anthropic\.com)/[^\s\x1b]+", chunk.decode("utf-8", "replace"))
                    if found:
                        self.link = found[0]
                if await proc.wait():
                    self.problem = "The login did not finish. Try again."
        except TimeoutError:
            self.problem = "The login took longer than 5 minutes. Try again."
        finally:
            self.link = ""
            _cache.pop("claude", None)
            if proc.returncode is None:
                proc.kill()
                await proc.wait()


claude_login = ClaudeLogin()


async def _claude() -> dict:
    exe = brains.claude_exe()
    if not exe:
        return {"state": "off", "note": "Claude Code is not installed on this PC."}
    if claude_login.waiting():
        return {"state": "waiting", "note": "Finish the login in your browser.", "link": claude_login.link}
    if "claude" in _cache and time.time() - _cache["claude"][0] < 20:
        return _cache["claude"][1]
    try:
        out, _, _ = await brains.run_program([exe, "auth", "status"], brains.ClaudeCodeBrain.env(), timeout=40)
        info = json.loads(out)
    except (TimeoutError, ValueError):
        info = {}
    result = {"state": "on", "note": "Logged in with your Claude account"} if info.get("loggedIn") else {"state": "off", "note": claude_login.problem}
    _cache["claude"] = (time.time(), result)
    return result


async def connect_claude_api(key: str) -> None:
    import anthropic
    key = clean(key)
    try:
        await anthropic.AsyncAnthropic(api_key=key, max_retries=1).models.list(limit=1)  # free request
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        raise ConnectError("Claude did not accept this key.") from e
    except anthropic.APIError as e:
        raise ConnectError("Could not check the key with Claude right now. Try again.") from e
    config.save({"ANTHROPIC_API_KEY": key})


def connect_fal(key: str) -> None:
    config.save({"FAL_KEY": clean(key)})


# ---------- Instagram ----------
async def _ig_me(token: str) -> dict:
    async with social._http(token) as http:
        got = await social._call(http, "GET", f"https://graph.instagram.com/{config.get('IG_API_VERSION', 'v27.0')}/me", params={"fields": "user_id,username"})
    me = got["data"][0] if isinstance(got.get("data"), list) and got["data"] else got
    if not me.get("user_id"):
        raise social.SocialError("Instagram did not say which account this is.")
    return me


async def _ig_shared(token: str) -> list[dict]:
    """Meta's newer "Unified login" tokens: the Instagram accounts that were shared with the app."""
    async with social._http(token) as http:
        got = await social._call(http, "GET", f"https://graph.facebook.com/{config.get('IG_API_VERSION', 'v27.0')}/me/assigned_instagram_accounts",
                                 params={"fields": "id,username"})
    return [a for a in got.get("data") or [] if a.get("id")]


async def connect_instagram(token: str) -> None:
    token = clean(token)
    try:
        shared = await _ig_shared(token)
        if len(shared) > 1:
            raise ConnectError("This token opens more than one Instagram account. Make it again and share only the one the team should use.")
        host, user = "graph.facebook.com", shared[0]["id"] if shared else ""
        problem = "the login did not share an Instagram account"
    except social.SocialError as e:
        user, problem = "", str(e)
    if not user:  # the older kind of token, "Instagram login"
        try:
            host, user = "graph.instagram.com", (await _ig_me(token))["user_id"]
        except social.SocialError as e:
            raise ConnectError(f"Instagram did not accept this token. Unified login: {problem}. Instagram login: {e}") from e
    config.save({"IG_ACCESS_TOKEN": token, "IG_USER_ID": str(user), "IG_HOST": host, "IG_TOKEN_DATE": str(int(time.time()))})
    _cache.pop("instagram", None)


async def keep_instagram_fresh() -> None:
    """Instagram tokens last 60 days; renew weekly so the login does not run out."""
    if not config.instagram_ready() or config.get("IG_HOST", "graph.instagram.com") != "graph.instagram.com":
        return
    if time.time() - float(config.get("IG_TOKEN_DATE", "0")) < 7 * 86400:
        return
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as http:
            got = await social._call(http, "GET", "https://graph.instagram.com/refresh_access_token",
                                     params={"grant_type": "ig_refresh_token", "access_token": config.get("IG_ACCESS_TOKEN")})
        config.save({"IG_ACCESS_TOKEN": clean(got["access_token"]), "IG_TOKEN_DATE": str(int(time.time()))})
    except (social.SocialError, ConnectError, KeyError):
        pass  # the account check shows the problem if the token has really ended


# ---------- YouTube ----------
_pending: dict[str, dict] = {}


def youtube_login(client_id: str, client_secret: str, redirect: str) -> str:
    client_id, client_secret = clean(client_id), clean(client_secret)
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise ConnectError("The client ID should end with .apps.googleusercontent.com.")
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
    _pending.clear()
    _pending[state] = {"id": client_id, "secret": client_secret, "verifier": verifier, "redirect": redirect, "until": time.time() + 900}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": YT_SCOPES, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"})


async def youtube_finish(state: str, code: str) -> None:
    p = _pending.pop(state, None)
    if not p or time.time() > p["until"]:
        raise ConnectError("This YouTube login is too old. Start it again.")
    if not code:
        raise ConnectError("YouTube access was not allowed.")
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as http:
            got = await social._call(http, "POST", "https://oauth2.googleapis.com/token", data={
                "client_id": p["id"], "client_secret": p["secret"], "code": code, "code_verifier": p["verifier"],
                "grant_type": "authorization_code", "redirect_uri": p["redirect"]})
        if not got.get("refresh_token") or not set(YT_SCOPES.split()) <= set(got.get("scope", "").split()):
            raise ConnectError("Google did not give every permission. Try again and tick all the boxes.")
        channel = await _yt_channel(got["access_token"])
        want, handle = config.get("YT_HANDLE").lower(), channel["snippet"].get("customUrl", "").lower()
        if want and handle and want != handle:
            raise ConnectError(f"You chose the channel {channel['snippet']['title']} ({handle}), but this app is set up for {want}. "
                               "Log in again and pick that channel, or change YT_HANDLE in .env.")
    except social.SocialError as e:
        raise ConnectError(f"Google refused the login. {e}") from e
    config.save({"YT_CLIENT_ID": p["id"], "YT_CLIENT_SECRET": p["secret"], "YT_REFRESH_TOKEN": got["refresh_token"], "YT_CHANNEL_ID": channel["id"]})
    _cache.pop("youtube", None)


async def _yt_channel(access: str) -> dict:
    async with social._http(access) as http:
        got = await social._call(http, "GET", "https://youtube.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"})
    if not got.get("items"):
        raise social.SocialError("This Google account has no YouTube channel.")
    return got["items"][0]


# ---------- all ----------
async def status() -> dict:
    async def instagram():
        if config.get("IG_HOST") == "graph.facebook.com":
            async with social._http(config.get("IG_ACCESS_TOKEN")) as http:
                return "Connected as @" + str((await social._call(http, "GET", social._ig(config.get("IG_USER_ID")), params={"fields": "username"})).get("username"))
        return "Connected as @" + str((await _ig_me(config.get("IG_ACCESS_TOKEN"))).get("username"))

    async def youtube():
        return "Connected to " + (await _yt_channel(await social._yt_token()))["snippet"]["title"]

    async def off():
        return OFF
    claude, ig, yt = await asyncio.gather(
        _claude(),
        off() if not config.instagram_ready() else _cached("instagram", instagram),
        _cached("youtube", youtube) if config.youtube_ready() else off())
    key = lambda name, note: {"state": "on", "note": note} if config.has(name) else OFF
    return {"claude": claude, "claude-api": key("ANTHROPIC_API_KEY", "Key saved"), "instagram": ig, "youtube": yt,
            "fal": key("FAL_KEY", "Key saved. It is first tested when you approve a paid image or video.")}


def disconnect(name: str) -> None:
    if name not in KEYS:
        raise ConnectError("This cannot be disconnected here.")
    config.save({k: "" for k in KEYS[name]})
    _cache.pop(name, None)
