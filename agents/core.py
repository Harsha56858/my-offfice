"""The engine: the lead plans, specialists work in parallel, sub-agents split big parts, the lead combines."""
import asyncio
import graphlib
import json
import time
import uuid
from dataclasses import dataclass, field

from . import config, media, roster, social
from .brains import BrainError, DemoBrain
from .outbox import Outbox
from .roster import ROLES

KNOWN_ERRORS = (BrainError, media.MediaError, social.SocialError)


@dataclass
class Node:
    id: str
    parent: str | None
    role: str
    title: str
    brief: str = ""
    depends_on: list[str] = field(default_factory=list)
    split: bool = False
    status: str = "waiting"  # waiting | working | asking | done | failed | skipped | stopped
    note: str = ""
    result: str = ""
    artifacts: list[dict] = field(default_factory=list)
    started: float | None = None
    ended: float | None = None


def check_plan(plan: roster.Plan) -> str | None:
    """Returns what is wrong with a plan, in words the lead can act on."""
    keys = [t.key for t in plan.tasks]
    if not 1 <= len(keys) <= 9:
        return "There must be 1 to 9 tasks."
    if len(set(keys)) != len(keys) or "lead" in keys or "" in keys:
        return "Every task needs a unique key, and it cannot be 'lead'."
    for t in plan.tasks:
        if t.role not in ROLES:
            return f"Unknown specialist '{t.role}'. Use one of: {', '.join(ROLES)}."
        missing = set(t.depends_on) - set(keys)
        if missing:
            return f"Task '{t.key}' depends on unknown tasks: {', '.join(sorted(missing))}."
    graph = {t.key: set(t.depends_on) for t in plan.tasks}
    try:
        order = list(graphlib.TopologicalSorter(graph).static_order())
    except graphlib.CycleError:
        return "Tasks depend on each other in a circle."
    makes: dict[str, set[str]] = {}
    role = {t.key: t.role for t in plan.tasks}
    for key in order:
        makes[key] = {role[key]} | set().union(*(makes[d] for d in graph[key]))
        if role[key] == "youtube" and "video" not in makes[key]:
            return f"Task '{key}' must depend on a video task."
        if role[key] == "instagram" and not makes[key] & {"image", "video"}:
            return f"Task '{key}' must depend on an image or video task."
    return None


class Run:
    def __init__(self, task: str, brain, outbox: Outbox):
        self.id = uuid.uuid4().hex[:10]
        self.task, self.brain, self.outbox = task, brain, outbox
        self.demo = isinstance(brain, DemoBrain)
        self.nodes: dict[str, Node] = {"lead": Node("lead", None, "lead", "Lead agent")}
        self.state, self.answer = "running", ""
        self.talk: list[dict] = []
        self.slots = asyncio.Semaphore(int(config.get("MAX_PARALLEL", "4")))
        self.max_agents = int(config.get("MAX_AGENTS", "20"))
        self.spend: dict[str, asyncio.Future] = {}
        self.version = 0
        self._changed = asyncio.Event()
        self.created = time.time()
        self.job: asyncio.Task | None = None

    # ---- live updates ----
    def changed(self):
        self.version += 1
        self._changed.set()
        self._changed = asyncio.Event()

    def set(self, node: Node, status: str, note: str = ""):
        node.status, node.note = status, note
        if status == "working" and node.started is None:
            node.started = time.time()
        if status in ("done", "failed", "skipped", "stopped"):
            node.ended = time.time()
        self.changed()

    def snapshot(self) -> dict:
        return {"id": self.id, "task": self.task, "state": self.state, "answer": self.answer, "demo": self.demo,
                "created": self.created, "talk": self.talk, "nodes": [vars(n) for n in self.nodes.values()]}

    async def watch(self):
        seen = -1
        while True:
            waiter = self._changed
            if self.version != seen:
                seen = self.version
                yield self.snapshot()
                if self.state != "running":
                    return
            await waiter.wait()

    # ---- thinking ----
    async def think(self, node: Node, system: str, prompt: str, **kw):
        async with self.slots:
            self.set(node, "working", node.note)
            return await self.brain.ask(system, prompt, **kw)

    # ---- the run ----
    def start(self):
        self.job = asyncio.create_task(self._main())

    async def _main(self):
        lead = self.nodes["lead"]
        try:
            await self._plan(lead)
            team = [n for n in self.nodes.values() if n.parent == "lead"]
            self.set(lead, "working", "Team is working")
            jobs: dict[str, asyncio.Task] = {}
            async with asyncio.TaskGroup() as group:
                for n in team:
                    jobs[n.id] = group.create_task(self._after(n, jobs))
            if not any(n.status == "done" for n in team):
                raise BrainError("No agent could finish its task. First problem: " + next((n.note for n in team if n.note), "unknown"))
            lead.note = "Combining the work"
            report = "\n\n".join(f"## {n.title} ({ROLES[n.role].name}) - {n.status}\n{n.result or n.note}" for n in team)
            self.answer = await self.think(lead, roster.LEAD_FINAL, f"Creator's request:\n{self.task}\n\nTeam output:\n{report}", tag="final answer")
            self.state = "done"
            self.set(lead, "done")
        except asyncio.CancelledError:
            self._close("stopped", "Stopped by you")
        except Exception as e:
            self._close("failed", self._explain(e))
        finally:
            self._save()

    def _close(self, state: str, note: str):
        for n in self.nodes.values():
            if n.status in ("waiting", "working", "asking"):
                n.status, n.ended = "stopped", time.time()
        lead = self.nodes["lead"]
        lead.status, lead.note = state, note
        self.state = state
        self.changed()

    @staticmethod
    def _explain(e: Exception) -> str:
        return str(e) if isinstance(e, KNOWN_ERRORS) else f"Unexpected problem: {type(e).__name__}: {e}"

    def _save(self):
        folder = config.DATA / "runs"
        folder.mkdir(parents=True, exist_ok=True)
        parts = [f"# {self.task}", self.answer] + [f"---\n\n## {n.title}\n\n{n.result or n.note}" for n in self.nodes.values() if n.id != "lead"]
        (folder / f"{self.id}.md").write_text("\n\n".join(parts), encoding="utf-8")

    async def _plan(self, lead: Node):
        lead.note = "Dividing the task"
        prompt, problem = f"Creator's request:\n{self.task}", None
        for _ in range(2):
            plan = await self.think(lead, roster.LEAD_PLAN, prompt, schema=roster.Plan, tag="plan")
            problem = check_plan(plan)
            if not problem:
                break
            prompt += f"\n\nYour last plan was rejected: {problem} Make a corrected plan."
        if problem:
            raise BrainError(f"The lead could not make a valid plan. {problem}")
        lead.result = plan.reason
        self.talk = [{"role": t.role, "line": t.line.strip()[:240]} for t in plan.talk if t.line.strip() and (t.role == "lead" or t.role in ROLES)][:10]
        for t in plan.tasks:
            self.nodes[t.key] = Node(t.key, "lead", t.role, t.title, t.brief, list(dict.fromkeys(t.depends_on)), t.split)
        self.changed()

    async def _after(self, node: Node, jobs: dict[str, asyncio.Task]):
        """Waits for the tasks this one needs, then works. One failure never stops the others."""
        await asyncio.sleep(0)  # let every sibling be registered first
        if node.depends_on:
            await asyncio.wait([jobs[d] for d in node.depends_on])
            bad = [self.nodes[d].title for d in node.depends_on if self.nodes[d].status != "done"]
            if bad:
                return self.set(node, "skipped", f"Needed first: {', '.join(bad)}")
        await self._work(node)

    async def _work(self, node: Node):
        try:
            if node.split and ROLES[node.role].kind == "text" and len(self.nodes) + 2 <= self.max_agents:
                await self._split(node)
            else:
                await getattr(self, f"_do_{ROLES[node.role].kind}")(node)
            self.set(node, "done", node.note)
        except Exception as e:
            self.set(node, "failed", self._explain(e))

    def _prompt(self, node: Node) -> str:
        parts = [f"Creator's whole request (for context):\n{self.task}", f"Your brief: {node.title}\n{node.brief}"]
        for d in node.depends_on:
            parts.append(f"<work from=\"{self.nodes[d].title}\">\n{self.nodes[d].result}\n</work>")
        return "\n\n".join(parts)

    def _media_for(self, node: Node, kind: str) -> dict | None:
        """The newest image or video made by the tasks this one builds on, nearest first."""
        level = node.depends_on
        while level:
            for d in level:
                for a in reversed(self.nodes[d].artifacts):
                    if a["kind"] == kind:
                        return a
            level = [dd for d in level for dd in self.nodes[d].depends_on]
        return None

    async def _split(self, node: Node):
        role = ROLES[node.role]
        node.note = "Dividing into sub-agents"
        prompt = self._prompt(node)
        plan = await self.think(node, roster.SUB_PLAN + "\nYour skill: " + role.does, prompt, schema=roster.SubPlan, tag="split")
        room = min(4, self.max_agents - len(self.nodes))
        if not 2 <= len(plan.tasks) <= room:  # not worth it or no room left: do it alone
            node.note = ""
            return await self._do_text(node)
        kids = []
        for i, t in enumerate(plan.tasks, 1):
            kid = Node(f"{node.id}.{i}", node.id, node.role, t.title, t.brief, list(node.depends_on))
            self.nodes[kid.id] = kid
            kids.append(kid)
        self.set(node, "working", "Sub-agents are working")
        async with asyncio.TaskGroup() as group:
            for kid in kids:
                group.create_task(self._work(kid))
        good = [k for k in kids if k.status == "done"]
        if not good:
            raise BrainError(f"All sub-agents failed. {kids[0].note}")
        node.note = "Combining sub-agents' work"
        lost = [k.title for k in kids if k.status != "done"]
        work = "\n\n".join(f"<work from=\"{k.title}\">\n{k.result}\n</work>" for k in good)
        gap = f"\n\nThese parts failed, so say they are missing: {', '.join(lost)}" if lost else ""
        node.result = await self.think(node, roster.MERGE, f"{prompt}\n\n{work}{gap}", tag=role.name)
        node.note = f"Missing: {', '.join(lost)}" if lost else ""

    async def _do_text(self, node: Node):
        role = ROLES[node.role]
        node.result = await self.think(node, role.system, self._prompt(node), web=role.web, tag=role.name)
        if not node.result:
            raise BrainError("The agent gave an empty answer.")

    async def _job(self, node: Node, extra: str = ""):
        role = ROLES[node.role]
        return await self.think(node, role.system, self._prompt(node) + extra, schema=role.schema, tag=node.role)

    async def _may_spend(self, node: Node, what: str) -> bool:
        """True = use the paid AI model, False = make the free version."""
        if self.demo or not media.paid():
            return False
        answer = self.spend[node.id] = asyncio.get_running_loop().create_future()
        self.set(node, "asking", f"Use paid AI? {what}")
        try:
            return await answer
        finally:
            self.spend.pop(node.id, None)
            self.set(node, "working")

    def answer_spend(self, node_id: str, yes: bool) -> bool:
        waiting = self.spend.get(node_id)
        if not waiting or waiting.done():
            return False
        waiting.set_result(yes)
        return True

    async def _do_image(self, node: Node):
        job = await self._job(node)
        ai = await self._may_spend(node, media.price("image"))
        self.set(node, "working", "Making the image")
        node.artifacts.append(await media.image(job.prompt, job.headline, job.shape, ai))
        node.result = f"Image ready{'' if ai else ' (free designed card, not an AI picture)'}.\nHeadline: {job.headline}\nPrompt: {job.prompt}"
        node.note = ""

    async def _do_video(self, node: Node):
        job = await self._job(node)
        frame = self._media_for(node, "image")
        ai = await self._may_spend(node, media.price("video") + ("" if frame else f" + {media.price('image')}"))
        self.set(node, "working", "Making the video")
        if not frame:
            frame = await media.image(job.first_frame_prompt, job.headline, "portrait", ai)
            node.artifacts.append(frame)
        node.artifacts.append(await media.video(job.motion_prompt, frame, ai))
        node.result = f"Video ready{'' if ai else ' (free camera move over the image, not an AI video)'}.\nHeadline: {job.headline}\nMotion: {job.motion_prompt}"
        node.note = ""

    async def _do_instagram(self, node: Node):
        video, image = self._media_for(node, "video"), self._media_for(node, "image")
        job = await self._job(node, f"\n\nMedia you have: {'video' if video else 'image'}")
        item = (video or image) if job.format == "reel" else (image or video)
        self.outbox.add("instagram", job.caption[:2200], demo=self.demo, media=item)
        node.result, node.note = job.caption, "Waiting in your outbox"

    async def _do_youtube(self, node: Node):
        job = await self._job(node)
        self.outbox.add("youtube", job.description, demo=self.demo, media=self._media_for(node, "video"), title=job.title[:100], tags=job.tags)
        node.result, node.note = f"{job.title}\n\n{job.description}", "Waiting in your outbox"

    async def _do_replies(self, node: Node):
        if self.demo:
            found, problems = [{"platform": "instagram", "id": "demo-1", "author": "demo_fan", "text": "How did you make this?", "post": "Demo post"}], []
        else:
            found, problems = await social.comments()
            handled = self.outbox.handled_comments()
            found = [c for c in found if c["id"] not in handled][:40]
            if problems and not found:
                raise social.SocialError(" ".join(problems))
            if not (config.instagram_ready() or config.youtube_ready()):
                # Nothing connected: write replies to whatever comments the creator pasted in.
                node.result = await self.think(node, roster.BASE + "Draft replies to the comments in the request, for the creator to "
                    "paste by hand. If there are no comments, give reply templates for common ones.", self._prompt(node), tag="replies")
                node.note = "No account connected, so these are drafts to paste"
                return
        if not found:
            node.result = "There are no new comments to answer."
            return
        job = await self._job(node, "\n\nComments:\n" + json.dumps(found, ensure_ascii=False))
        by_id, lines = {c["id"]: c for c in found}, []
        for r in job.replies:
            c = by_id.pop(r.comment_id, None)  # ignores invented or repeated ids
            if c and r.reply.strip():
                self.outbox.add("reply", r.reply, demo=self.demo, comment_id=c["id"], platform=c["platform"], author=c["author"], comment=c["text"])
                lines.append(f"{c['author']}: {c['text']}\nReply: {r.reply}")
        node.result = "\n\n".join(lines + problems) or "No comment needed a reply."
        node.note = f"{len(lines)} {'reply' if len(lines) == 1 else 'replies'} waiting in your outbox" if lines else ""
