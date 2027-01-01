"""Where the thinking happens: Claude API, Claude Code on this PC, or a free demo."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from pydantic import BaseModel, ValidationError

from . import config


class BrainError(Exception):
    """A message that is safe and useful to show the user."""


def claude_exe() -> str | None:
    found = shutil.which("claude")
    if not found:
        return None
    # npm installs a .cmd wrapper; cmd.exe would mangle our arguments, so use the real program.
    real = Path(found).parent / "node_modules/@anthropic-ai/claude-code/bin/claude.exe"
    if real.exists():
        return str(real)
    return None if os.name == "nt" and not found.lower().endswith(".exe") else found


def available() -> dict[str, bool]:
    return {"api": config.has("ANTHROPIC_API_KEY"), "claude-code": claude_exe() is not None, "demo": True}


def default() -> str:
    return next(name for name, ok in available().items() if ok)


def _schema(model: type[BaseModel]) -> dict:
    from anthropic import transform_schema
    return transform_schema(model)


def _validate(schema: type[BaseModel], raw):
    try:
        return schema.model_validate_json(raw) if isinstance(raw, str) else schema.model_validate(raw)
    except ValidationError as e:
        raise BrainError(f"The agent's answer was not in the expected format ({e.error_count()} problems).") from e


class ApiBrain:
    def __init__(self):
        import anthropic
        self.sdk = anthropic
        self.client = anthropic.AsyncAnthropic()

    async def ask(self, system: str, prompt: str, schema=None, web=False, tag=""):
        messages = [{"role": "user", "content": prompt}]
        output: dict = {"effort": "medium"}
        if schema:
            output["format"] = {"type": "json_schema", "schema": _schema(schema)}
        args = dict(model=config.get("CLAUDE_MODEL", "claude-opus-5-6"), max_tokens=64000, system=system,
                    output_config=output, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        if web:
            args["tools"] = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 6}]
        text = ""
        try:
            for _ in range(6):  # a long web search may pause and need resuming
                async with self.client.beta.messages.stream(messages=messages, **args) as stream:
                    reply = await stream.get_final_message()
                text += "".join(b.text for b in reply.content if b.type == "text")
                if reply.stop_reason != "pause_turn":
                    break
                messages.append({"role": "assistant", "content": reply.content})
                if reply.container:
                    args["container"] = reply.container.id
        except self.sdk.AuthenticationError as e:
            raise BrainError("Claude rejected the API key. Check ANTHROPIC_API_KEY in .env.") from e
        except self.sdk.RateLimitError as e:
            raise BrainError("Claude's rate limit was reached. Wait a little, or lower MAX_PARALLEL.") from e
        except self.sdk.APIStatusError as e:
            raise BrainError(f"Claude API error {e.status_code}: {e.message}") from e
        except self.sdk.APIConnectionError as e:
            raise BrainError("Could not reach the Claude API. Check the internet connection.") from e
        if reply.stop_reason != "end_turn":
            raise BrainError(f"Claude stopped before finishing ({reply.stop_reason}).")
        return _validate(schema, text) if schema else text.strip()


async def run_program(command: list[str], env: dict, text: bytes = b"", timeout: float = 60, cwd=None) -> tuple[bytes, bytes, int]:
    """Starting a big program can take Windows seconds, so it happens in a thread and the dashboard never freezes.
    The text goes in through a file: it is all there from the start, so a slow PC cannot make it arrive too late."""
    stopped, procs = threading.Event(), []

    def work():
        with tempfile.TemporaryFile() as f:
            f.write(text)
            f.seek(0)
            proc = subprocess.Popen(command, cwd=cwd, env=env, stdin=f, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        procs.append(proc)
        if stopped.is_set():
            proc.kill()
        out, err = proc.communicate()
        return out, err, proc.returncode

    try:
        return await asyncio.wait_for(asyncio.to_thread(work), timeout)
    finally:
        stopped.set()
        for proc in procs:
            if proc.poll() is None:
                proc.kill()


class ClaudeCodeBrain:
    """Runs `claude -p` with no file, command or connector access; only web search when a role needs it."""

    def __init__(self):
        self.exe = claude_exe()
        if not self.exe:
            raise BrainError("Claude Code was not found on this PC.")
        self.cwd = tempfile.mkdtemp(prefix="agent-team-")

    def command(self, system: str, schema=None, web=False) -> list[str]:
        tools = "WebSearch" if web else ""
        cmd = [self.exe, "-p", "--output-format", "json", "--model", config.get("CLAUDE_MODEL", "claude-opus-5-6"),
               "--safe-mode", "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence", "--tools", tools,
               "--system-prompt", system]
        if web:
            cmd += ["--allowedTools", tools]
        if schema:
            cmd += ["--json-schema", json.dumps(_schema(schema))]
        return cmd

    @staticmethod
    def env() -> dict[str, str]:
        """A login of our own: tokens or servers that other tools left in Claude Code's settings cannot get in the way."""
        config.CLAUDE_HOME.mkdir(parents=True, exist_ok=True)
        keep = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ANTHROPIC_", "CLAUDE_CODE_", "CLAUDECODE"))
                or k.upper() == "CLAUDE_CODE_OAUTH_TOKEN"}
        return keep | {"CLAUDE_CONFIG_DIR": str(config.CLAUDE_HOME)}

    async def ask(self, system: str, prompt: str, schema=None, web=False, tag=""):
        try:
            out, err, code = await run_program(self.command(system, schema, web), self.env(), prompt.encode(), 900, self.cwd)
        except TimeoutError as e:
            raise BrainError("This agent took longer than 15 minutes and was stopped.") from e
        return self.parse(out.decode("utf-8", "replace"), err.decode("utf-8", "replace"), code, schema)

    @staticmethod
    def parse(out: str, err: str, code: int, schema=None):
        try:
            data = json.loads(out)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            err = re.sub(r"\x1b\[[0-9;]*m", "", err)
            raise BrainError(f"Claude Code failed: {(err or out).strip()[-300:] or f'exit code {code}'}")
        if code or data.get("is_error"):
            why = str(data.get("result") or data.get("subtype") or "unknown error")
            hint = " Press \"Connect accounts\" and log in with Claude." if any(w in why.lower() for w in ("logged", "login", "authenticat", "401")) else ""
            raise BrainError(f"Claude Code: {why[:300]}{hint}")
        if schema:
            return _validate(schema, data.get("structured_output") or data.get("result") or "")
        return str(data.get("result") or "").strip()


SAMPLES = {
    "Researcher": """With a real brain, this agent searches the web and gives links.

### Three angles to compare
- **Behind the scenes:** show the agents at work, not the finished post.
- **One request, many workers:** one sentence goes in, a full plan comes out.
- **Before and after:** the same task by hand, then with the team.

**Pick:** one request, many workers. It is clear in the first three seconds.""",
    "Content writer": """**Hook (0 to 3 seconds):** I gave one sentence to ten workers. None of them are human.

**Scene 1:** The lead reads the request and divides it.

**Scene 2:** The researcher, the writer and the designers work at the same time.

**Scene 3:** The finished reel waits for my approval. Nothing is posted without me.

**Ending:** Which job would you give them first?""",
    "Money agent": """### Three honest ways to start
- **Edit for others:** offer one short sample video to a local business.
- **Templates:** sell the layouts you already use.
- **Teaching:** run a small paid session on how you make your videos.

**Pitch to send:** Hello, I make short videos for small businesses. May I make one sample for you this week?

Income is never promised. Test one idea first.""",
    "final answer": """Your reel is ready to check.

### What the team made
- **Angle:** one request, many workers
- **Script:** a hook, three scenes and a question at the end
- **Cover and video:** made without paid AI
- **Posts:** one for Instagram and one for YouTube, both waiting for you

### Your next step
Open **To approve** in the outbox. Read each post, change what you like, then approve or dismiss it.""",
}


class DemoBrain:
    """Scripted answers, so the whole system can be seen working for free. Uses no AI."""
    delay = 1.0

    async def ask(self, system: str, prompt: str, schema=None, web=False, tag=""):
        await asyncio.sleep(self.delay * (11 if tag == "plan" else 3))  # slow enough to watch the office
        canned = {
            "plan": {"reason": "Demo plan that uses every specialist.", "talk": [
                {"role": "lead", "line": "This is a demo talk. We need one reel about our agent team. Who starts?"},
                {"role": "researcher", "line": "I do. I will check what people are watching first, so we pick the right angle."},
                {"role": "writer", "line": "Good. Send me the best angle and I will keep the hook under three seconds."},
                {"role": "image", "line": "I need the hook line for the cover, so please finish that first."},
                {"role": "video", "line": "Then I will film in the studio, using your cover as the first frame."},
                {"role": "lead", "line": "Perfect. Nothing gets posted until the boss approves it. Let's go."}], "tasks": [
                self._t("research", "researcher", "Find what is trending", [], True),
                self._t("money", "earner", "Find ways to earn", []),
                self._t("replies", "replies", "Reply to comments", []),
                self._t("script", "writer", "Write hook and script", ["research"]),
                self._t("cover", "image", "Make the cover image", ["script"]),
                self._t("reel", "video", "Make the reel", ["cover", "script"]),
                self._t("insta", "instagram", "Prepare Instagram reel", ["reel", "script"]),
                self._t("yt", "youtube", "Prepare YouTube Short", ["reel", "script"])]},
            "split": {"tasks": [{"title": "Trending topics", "brief": "Demo part 1"},
                                {"title": "Competitor posts", "brief": "Demo part 2"}]},
            "image": {"prompt": "A desk at night", "headline": "Your AI team at work", "shape": "portrait"},
            "video": {"motion_prompt": "Slow push in", "first_frame_prompt": "A desk", "headline": "Your AI team at work"},
            "instagram": {"format": "reel", "caption": "DEMO caption: one request, a whole team of agents. #ai"},
            "youtube": {"title": "DEMO: my AI agent team", "description": "Demo description.", "tags": ["ai"]},
            "replies": {"replies": [{"comment_id": "demo-1", "reply": "DEMO reply: thank you, tutorial coming soon!"}]},
        }.get(tag)
        if schema:
            return schema.model_validate(canned)
        return f"**Sample text, not written by AI.** {SAMPLES.get(tag, 'The result of this job appears here.')}"

    @staticmethod
    def _t(key, role, title, deps, split=False):
        return {"key": key, "role": role, "title": title, "brief": title, "depends_on": deps, "split": split}


def make(name: str):
    if name not in available():
        raise BrainError("Unknown brain.")
    if not available()[name]:
        raise BrainError("Add ANTHROPIC_API_KEY to .env first." if name == "api" else "Claude Code was not found.")
    return {"api": ApiBrain, "claude-code": ClaudeCodeBrain, "demo": DemoBrain}[name]()
