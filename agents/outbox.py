"""Everything public waits here until a person approves it. Each item is sent at most once."""
import json
import time
import uuid

from . import config, social


class Outbox:
    def __init__(self, path=None):
        self.path = path or config.DATA / "outbox.json"
        self.items: dict[str, dict] = {}
        if self.path.exists():
            self.items = json.loads(self.path.read_text(encoding="utf-8"))
        for item in self.items.values():
            if item["state"] == "sending":  # the app closed in the middle of sending
                item.update(state="unsure", note="The app closed while sending. Check your account before posting again.")

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, kind: str, text: str, *, demo: bool, media=None, **extra) -> dict:
        item = {"id": uuid.uuid4().hex[:10], "kind": kind, "text": text, "media": media, "extra": extra,
                "demo": demo, "state": "waiting", "note": "", "created": time.time()}
        self.items[item["id"]] = item
        self.save()
        return item

    def handled_comments(self) -> set[str]:
        return {i["extra"]["comment_id"] for i in self.items.values() if i["kind"] == "reply" and not i["demo"]}

    async def decide(self, item_id: str, approve: bool, text: str | None = None, privacy: str = "private", title: str | None = None) -> dict:
        item = self.items[item_id]
        if item["state"] not in ("waiting", "failed"):
            raise ValueError("This item was already handled.")
        if not approve:
            item.update(state="dismissed", note="")
            self.save()
            return item
        if text is not None:
            if not text.strip():
                raise ValueError("The text is empty.")
            item["text"] = text
        if title is not None and item["kind"] == "youtube":
            if not title.strip():
                raise ValueError("The title is empty.")
            item["extra"]["title"] = title.strip()[:100]
        # Marked before the first await, so a double click cannot send it twice.
        item.update(state="sending", note="")
        self.save()
        try:
            if item["demo"]:
                note = "Demo: nothing was really posted."
            elif item["kind"] == "instagram":
                note = await social.post_instagram(item["media"], item["text"])
            elif item["kind"] == "youtube":
                note = await social.post_youtube(item["media"], item["extra"]["title"], item["text"], item["extra"]["tags"], privacy)
            else:
                note = await social.reply(item["extra"]["platform"], item["extra"]["comment_id"], item["text"])
            item.update(state="sent", note=note)
        except social.SocialError as e:
            item.update(state="failed", note=f"Not posted. {e}")
        except BaseException as e:
            item.update(state="unsure", note=f"It may or may not be posted. Check your account first. {e}")
            if not isinstance(e, Exception):
                raise
        finally:
            self.save()
        return item
