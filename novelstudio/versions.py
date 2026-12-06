"""章节版本：只追加的 versions + 带稳定 pid 的段落。

- 每次修订都生成新版本，旧版本永远不改（审计、diff、回滚都靠它）。
- patch 替换段落内容但保留 pid；patch 把一段拆成多段时，第一段沿用 pid，其余分配新 pid。
  pid 稳定，新旧版本才能逐段对齐，issue 里的「第几段」在修订后也不会指错。
"""
import json
import re

from . import hierarchy
from .db import DB
from .text import norm


class Chapters:
    def __init__(self, db: DB):
        self.db = db

    def _new_pid(self, ch) -> str:
        n = self.db.get(f"pid:{ch}", 0) + 1
        self.db.put(f"pid:{ch}", n)
        return f"p{ch:03d}-{n:03d}"

    def create(self, ch, paragraphs: list[dict], scenes: list[dict] = (), *, parent=None, actor="writer",
               reason="draft") -> int:
        """paragraphs: [{"text", "scene", "pid"?}]；没给 pid 的段落分配新 pid。"""
        with self.db.tx():
            vid = self.db.x("INSERT INTO versions(ch, parent, actor, reason, created_at) VALUES (?,?,?,?,?)",
                            ch, parent, actor, reason, self.db.clock()).lastrowid
            for seq, p in enumerate(paragraphs):
                self.db.x("INSERT INTO paragraphs(version, seq, pid, scene, text) VALUES (?,?,?,?,?)",
                          vid, seq, p.get("pid") or self._new_pid(ch), p.get("scene"), p["text"].strip())
            for s in scenes:
                self.db.x("INSERT INTO scenes(version, id, location, characters) VALUES (?,?,?,?)",
                          vid, s["id"], s.get("location"), json.dumps(s.get("characters", []), ensure_ascii=False))
            hierarchy.register_chapter(self.db, ch)
        return vid

    def version(self, vid):
        return self.db.one("SELECT * FROM versions WHERE id = ?", vid)

    def paragraphs(self, vid) -> list:
        return self.db.q("SELECT * FROM paragraphs WHERE version = ? ORDER BY seq", vid)

    def scenes(self, vid) -> list[dict]:
        return [{"id": s["id"], "location": s["location"], "characters": json.loads(s["characters"])}
                for s in self.db.q("SELECT * FROM scenes WHERE version = ?", vid)]

    def text(self, vid) -> str:
        return "\n\n".join(p["text"] for p in self.paragraphs(vid))

    def numbered(self, vid) -> str:
        """给模型看的带 pid 正文：Editor、Writer 的 patch 都按 pid 定位。"""
        return "\n".join(f"[{p['pid']}] {p['text']}" for p in self.paragraphs(vid))

    def current(self, ch):
        row = self.db.one("SELECT current, final FROM chapters WHERE ch = ?", ch)
        return row["current"] if row else None

    def finals(self, from_ch=1) -> list[int]:
        return [r["ch"] for r in self.db.q("SELECT ch FROM chapters WHERE final = 1 AND ch >= ? ORDER BY ch", from_ch)]

    def set_current(self, ch, vid, *, final: bool):
        hierarchy.register_chapter(self.db, ch)
        self.db.x("INSERT INTO chapters(ch, current, final) VALUES (?,?,?) "
                  "ON CONFLICT(ch) DO UPDATE SET current = excluded.current, final = excluded.final",
                  ch, vid, int(final))

    def patch(self, vid, patches: dict[str, str], *, actor="writer", reason="patch") -> int:
        old = self.version(vid)
        rows = []
        for p in self.paragraphs(vid):
            if p["pid"] not in patches:
                rows.append({"pid": p["pid"], "scene": p["scene"], "text": p["text"]})
                continue
            parts = [s for s in re.split(r"\n\s*\n", patches[p["pid"]]) if s.strip()] or [""]
            rows.append({"pid": p["pid"], "scene": p["scene"], "text": parts[0]})
            rows += [{"scene": p["scene"], "text": extra} for extra in parts[1:]]
        rows = [r for r in rows if r["text"].strip()]  # 空字符串 = 删除这一段
        return self.create(old["ch"], rows, self.scenes(vid), parent=vid, actor=actor, reason=reason)

    def diff(self, a, b) -> list[dict]:
        """按 pid 对齐的段落级 diff。新版本的顺序为主，被删掉的段落插在原来的位置附近。"""
        old = {p["pid"]: p["text"] for p in self.paragraphs(a)}
        out, seen = [], set()
        for p in self.paragraphs(b):
            seen.add(p["pid"])
            if p["pid"] not in old:
                out.append({"pid": p["pid"], "op": "added", "old": None, "new": p["text"]})
            elif old[p["pid"]] != p["text"]:
                out.append({"pid": p["pid"], "op": "changed", "old": old[p["pid"]], "new": p["text"]})
            else:
                out.append({"pid": p["pid"], "op": "same", "old": p["text"], "new": p["text"]})
        out += [{"pid": pid, "op": "removed", "old": t, "new": None} for pid, t in old.items() if pid not in seen]
        return out

    def changed_pids(self, a, b) -> set[str]:
        return {d["pid"] for d in self.diff(a, b) if d["op"] in ("added", "changed")}

    def locate(self, vid, quote: str, min_len: int = 4) -> str | None:
        """引句 → 所在段落的 pid。找不到就说明这条「证据」是编的（或跨段拼接的），调用方会拒收。"""
        q = norm(quote)
        if len(q) < min_len:
            return None
        for p in self.paragraphs(vid):
            if q in norm(p["text"]):
                return p["pid"]
        return None