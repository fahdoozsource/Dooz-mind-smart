"""Giant-file split step 2 (Record 54): ChatStore moved out of
zimil/memory/router_memory.py. router_memory re-imports it, so every
existing `from zimil.memory.router_memory import ChatStore` keeps
working unchanged. Behavior identical."""
from __future__ import annotations

import json
import random
import re
import threading
import time
from pathlib import Path
from typing import Any

from zimil.core import config
from zimil.core.router_text_utils import (
    _bm25_score_docs,
    _tokenize_query,
    _tokenize_terms,
    atomic_write_json,
)
from tools.builtin import parse_github_ref


class ChatStore:
    """Thread-safe persistent multi-session manager with per-session GitHub repos and cross-session awareness."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config.CHATS_PATH
        self._lock = threading.RLock()
        self._data = self._load()

    def _default_chat(
        self,
        title: str = "محادثة جديدة",
        github_repo: str = "",
        github_branch: str = "",
        owner_user_id: str = "owner",
        chat_id: str = "",
    ) -> dict[str, Any]:
        now = time.time()
        clean_id = str(chat_id or "").strip()[:80]
        return {
            "id": clean_id or f"chat_{int(now * 1000)}_{random.randint(100, 999)}",
            "title": title,
            "created_at": now,
            "updated_at": now,
            "github_repo": github_repo,
            "github_branch": github_branch,
            "owner_user_id": owner_user_id or "owner",
            "summary": "",
            "messages": [],
        }

    def _normalize_loaded_chat(self, chat: dict[str, Any]) -> None:
        chat.setdefault("github_repo", "")
        chat.setdefault("github_branch", "")
        chat.setdefault("owner_user_id", "owner")
        chat.setdefault("summary", "")
        if not isinstance(chat.get("messages"), list):
            chat["messages"] = []

    def _load(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and isinstance(loaded.get("chats"), list) and loaded["chats"]:
                    for c in loaded["chats"]:
                        if isinstance(c, dict):
                            self._normalize_loaded_chat(c)
                    loaded.setdefault("active_by_user", {})
                    return loaded
            except (OSError, json.JSONDecodeError):
                pass
        first = self._default_chat("المحادثة الأولى", owner_user_id="owner")
        state = {"active_id": first["id"], "active_by_user": {"owner": first["id"]}, "chats": [first]}
        atomic_write_json(self.path, state)
        return state

    def _save(self) -> None:
        atomic_write_json(self.path, self._data)

    def _visible_chats(self, user_id: str = "owner", user_role: str = "owner") -> list[dict[str, Any]]:
        if user_role == "owner":
            return list(self._data["chats"])
        return [c for c in self._data["chats"] if c.get("owner_user_id") == user_id]

    def _active_id_for(self, user_id: str = "owner", user_role: str = "owner") -> str:
        by_user = self._data.setdefault("active_by_user", {})
        preferred = (by_user.get(user_id) or self._data.get("active_id")) if user_role == "owner" else by_user.get(user_id)
        visible = self._visible_chats(user_id, user_role)
        if not visible:
            created = self._default_chat("المحادثة الأولى", owner_user_id=user_id)
            self._data["chats"].insert(0, created)
            by_user[user_id] = created["id"]
            if user_role == "owner":
                self._data["active_id"] = created["id"]
            self._save()
            return created["id"]
        for c in visible:
            if c["id"] == preferred:
                return c["id"]
        return visible[0]["id"]

    def _set_active_id_for(self, chat_id: str, user_id: str = "owner", user_role: str = "owner") -> None:
        self._data.setdefault("active_by_user", {})[user_id] = chat_id
        if user_role == "owner":
            self._data["active_id"] = chat_id

    def _find(self, chat_id: str | None = None, user_id: str = "owner", user_role: str = "owner") -> dict[str, Any]:
        visible = self._visible_chats(user_id, user_role)
        if not visible:
            created = self._default_chat("المحادثة الأولى", owner_user_id=user_id)
            self._data["chats"].insert(0, created)
            self._set_active_id_for(created["id"], user_id, user_role)
            self._save()
            return created
        target_id = chat_id or self._active_id_for(user_id, user_role)
        for chat in visible:
            if chat["id"] == target_id:
                return chat
        return visible[0]

    def get_active_chat(self, user_id: str = "owner", user_role: str = "owner") -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._find(None, user_id, user_role)))

    def get_chat_repo(self, chat_id: str | None = None, user_id: str = "owner", user_role: str = "owner") -> tuple[str, str]:
        with self._lock:
            chat = self._find(chat_id, user_id, user_role)
            return str(chat.get("github_repo") or ""), str(chat.get("github_branch") or "")

    def set_chat_repo(
        self,
        repo: str,
        branch: str = "",
        chat_id: str | None = None,
        user_id: str = "owner",
        user_role: str = "owner",
    ) -> dict[str, Any]:
        raw_repo = (repo or "").strip()
        clean_repo = ""
        clean_branch = (branch or "").strip()[:80]
        if raw_repo:
            ref = parse_github_ref(raw_repo)
            clean_repo = ref["full_name"]
            if not clean_branch and ref.get("branch"):
                clean_branch = ref["branch"]
        with self._lock:
            chat = self._find(chat_id, user_id, user_role)
            chat["github_repo"] = clean_repo
            chat["github_branch"] = clean_branch
            chat["updated_at"] = time.time()
            self._save()
            return {"chat_id": chat["id"], "github_repo": clean_repo, "github_branch": clean_branch}

    def migrate_legacy_repo_once(self, legacy_repo: str) -> None:
        clean = (legacy_repo or "").strip()
        if not clean:
            return
        with self._lock:
            if any(c.get("github_repo") for c in self._data["chats"]):
                return
            if len(self._data["chats"]) == 1:
                self._data["chats"][0]["github_repo"] = clean
                self._save()

    def summary_payload(self, user_id: str = "owner", user_role: str = "owner") -> dict[str, Any]:
        with self._lock:
            active_id = self._active_id_for(user_id, user_role)
            active = self._find(active_id, user_id, user_role)
            self._set_active_id_for(active["id"], user_id, user_role)
            visible = self._visible_chats(user_id, user_role)
            summaries = [
                {
                    "id": c["id"],
                    "title": c.get("title") or "بدون عنوان",
                    "updated_at": c.get("updated_at") or c.get("created_at") or 0,
                    "message_count": len(c.get("messages") or []),
                    "github_repo": c.get("github_repo") or "",
                    "github_branch": c.get("github_branch") or "",
                    "summary": c.get("summary") or "",
                    "owner_user_id": c.get("owner_user_id") or "owner",
                }
                for c in visible
            ]
            return {"active_id": active["id"], "chats": summaries, "active_chat": active}

    def list_user_chats(self, user_id: str) -> list[dict[str, Any]]:
        """Return a detached snapshot of every chat owned by one account.

        This is intended for the owner-gated administration view. It does not
        change active-chat state and never includes another account's chats.
        """
        uid = str(user_id or "").strip()
        if not uid:
            return []
        with self._lock:
            rows = [
                chat for chat in self._data.get("chats", [])
                if str(chat.get("owner_user_id") or "owner") == uid
            ]
            return json.loads(json.dumps(rows, ensure_ascii=False))

    def create_chat(
        self,
        title: str | None = None,
        github_repo: str = "",
        github_branch: str = "",
        user_id: str = "owner",
        user_role: str = "owner",
        chat_id: str = "",
    ) -> dict[str, Any]:
        clean_repo = ""
        clean_branch = (github_branch or "").strip()[:80]
        if (github_repo or "").strip():
            ref = parse_github_ref(github_repo)
            clean_repo = ref["full_name"]
            if not clean_branch and ref.get("branch"):
                clean_branch = ref["branch"]
        with self._lock:
            visible_count = len(self._visible_chats(user_id, user_role))
            clean_title = (title or "").strip()[:60] or f"محادثة {visible_count + 1}"
            chat = self._default_chat(clean_title, github_repo=clean_repo, github_branch=clean_branch, owner_user_id=user_id, chat_id=chat_id)
            self._data["chats"].insert(0, chat)
            self._set_active_id_for(chat["id"], user_id, user_role)
            self._save()
            return self.summary_payload(user_id, user_role)

    def switch_chat(self, chat_id: str, user_id: str = "owner", user_role: str = "owner") -> dict[str, Any]:
        with self._lock:
            if any(c["id"] == chat_id for c in self._visible_chats(user_id, user_role)):
                self._set_active_id_for(chat_id, user_id, user_role)
                self._save()
            return self.summary_payload(user_id, user_role)

    def rename_chat(self, chat_id: str, title: str, user_id: str = "owner", user_role: str = "owner") -> dict[str, Any]:
        clean = (title or "").strip()[:60]
        if not clean:
            raise ValueError("عنوان المحادثة لا يمكن أن يكون فارغاً.")
        with self._lock:
            chat = self._find(chat_id, user_id, user_role)
            chat["title"] = clean
            chat["updated_at"] = time.time()
            self._save()
            return self.summary_payload(user_id, user_role)

    def delete_chat(self, chat_id: str, user_id: str = "owner", user_role: str = "owner") -> dict[str, Any]:
        with self._lock:
            visible_ids = {c["id"] for c in self._visible_chats(user_id, user_role)}
            if chat_id in visible_ids:
                self._data["chats"] = [c for c in self._data["chats"] if c["id"] != chat_id]
            remaining_visible = self._visible_chats(user_id, user_role)
            if not remaining_visible:
                fresh = self._default_chat("المحادثة الأولى", owner_user_id=user_id)
                self._data["chats"].insert(0, fresh)
                self._set_active_id_for(fresh["id"], user_id, user_role)
            elif not any(c["id"] == self._active_id_for(user_id, user_role) for c in remaining_visible):
                self._set_active_id_for(remaining_visible[0]["id"], user_id, user_role)
            self._save()
            return self.summary_payload(user_id, user_role)

    def purge_user(self, user_id: str) -> None:
        """Record 17: delete ALL chats owned by a purged user (1-year rule sweep)."""
        uid = str(user_id or "").strip()
        if not uid:
            return
        with self._lock:
            self._data["chats"] = [c for c in self._data.get("chats", []) if c.get("owner_user_id") != uid]
            by_user = self._data.get("active_by_user") or {}
            by_user.pop(uid, None)
            self._data["active_by_user"] = by_user
            if self._data.get("active_id") and all(c["id"] != self._data["active_id"] for c in self._data["chats"]):
                self._data["active_id"] = self._data["chats"][0]["id"] if self._data["chats"] else ""
            self._save()

    def clear_active_chat(self, user_id: str = "owner", user_role: str = "owner") -> dict[str, Any]:
        with self._lock:
            active = self._find(None, user_id, user_role)
            active["messages"] = []
            active["summary"] = ""
            active["updated_at"] = time.time()
            self._save()
            return self.summary_payload(user_id, user_role)

    def _rebuild_summary(self, chat: dict[str, Any]) -> str:
        snippets: list[str] = []
        for m in chat.get("messages") or []:
            if m.get("role") == "user":
                txt = " ".join(str(m.get("content") or "").split())
                if txt:
                    snippets.append(txt[:70])
        return " • ".join(snippets[-3:])[:240]

    def append_message(
        self,
        role: str,
        content: str,
        meta: dict[str, Any] | None = None,
        chat_id: str | None = None,
        user_id: str = "owner",
        user_role: str = "owner",
    ) -> dict[str, Any]:
        with self._lock:
            target = self._find(chat_id, user_id, user_role)
            msg: dict[str, Any] = {"role": role, "content": content, "ts": time.time()}
            if meta:
                msg["meta"] = meta
            msgs = target.setdefault("messages", [])
            msgs.append(msg)
            if role == "user" and len(msgs) == 1:
                cur_t = target.get("title") or ""
                if cur_t.startswith("محادثة ") or cur_t == "المحادثة الأولى":
                    short = " ".join(content.strip().split())[:42]
                    if short:
                        target["title"] = short + ("…" if len(content.strip()) > 42 else "")
            target["summary"] = self._rebuild_summary(target)
            target["updated_at"] = time.time()
            self._data["chats"].sort(key=lambda c: float(c.get("updated_at") or 0), reverse=True)
            self._set_active_id_for(target["id"], user_id, user_role)
            self._save()
            return msg

    def get_context_window(
        self,
        max_messages: int,
        chat_id: str | None = None,
        user_id: str = "owner",
        user_role: str = "owner",
    ) -> list[dict[str, str]]:
        with self._lock:
            target = self._find(chat_id, user_id, user_role)
            raw = list(target.get("messages") or [])
        window = raw[-max(2, int(max_messages)) :]
        normalized: list[dict[str, str]] = []
        for item in window:
            role = item.get("role")
            content = str(item.get("content") or "").strip()
            if role not in ("user", "model") or not content:
                continue
            normalized.append({"role": role, "content": content})
        while normalized and normalized[-1]["role"] == "model":
            normalized.pop()
        return normalized

    def other_sessions_context(
        self,
        exclude_chat_id: str | None = None,
        user_id: str = "owner",
        user_role: str = "owner",
        limit: int = 8,
    ) -> str:
        with self._lock:
            lines: list[str] = []
            for c in self._visible_chats(user_id, user_role):
                if exclude_chat_id and c["id"] == exclude_chat_id:
                    continue
                msgs = c.get("messages") or []
                repo = str(c.get("github_repo") or "").strip()
                if not msgs and not repo:
                    continue
                summary = str(c.get("summary") or "").strip()
                repo_part = f" | GitHub: `{repo}`" if repo else ""
                sum_part = f" | ملخص: {summary}" if summary else ""
                lines.append(f"- «{c.get('title') or 'محادثة'}» ({len(msgs)} رسالة){repo_part}{sum_part}")
                if len(lines) >= max(1, int(limit)):
                    break
        return "\n".join(lines)[:1200]

    def search_other_sessions(
        self,
        query: str,
        exclude_chat_id: str | None = None,
        user_id: str = "owner",
        user_role: str = "owner",
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        tokens = _tokenize_query(query)
        candidates: list[dict[str, Any]] = []
        doc_bags: list[list[str]] = []
        with self._lock:
            for c in self._visible_chats(user_id, user_role):
                if exclude_chat_id and c["id"] == exclude_chat_id:
                    continue
                msgs = c.get("messages") or []
                title = str(c.get("title") or "محادثة")
                repo = str(c.get("github_repo") or "")
                summary = str(c.get("summary") or "")
                if not msgs and not repo:
                    continue
                recent_text = " ".join(str(m.get("content") or "")[:400] for m in msgs[-12:])
                candidates.append({
                    "id": c["id"],
                    "title": title,
                    "github_repo": repo,
                    "message_count": len(msgs),
                    "summary": summary,
                    "updated_at": float(c.get("updated_at") or 0),
                    "msgs": msgs,
                })
                doc_bags.append(_tokenize_terms(f"{title} {title} {repo} {repo} {summary} {recent_text}"))
        if not tokens:
            candidates.sort(key=lambda x: x["updated_at"], reverse=True)
            return [
                {"id": x["id"], "title": x["title"], "github_repo": x["github_repo"], "message_count": x["message_count"], "summary": x["summary"], "snippet": x["summary"]}
                for x in candidates[: max(1, min(10, int(limit)))]
            ]
        bm25_scores = _bm25_score_docs(tokens, doc_bags)
        scored: list[tuple[float, float, dict[str, Any]]] = []
        for idx, x in enumerate(candidates):
            score = bm25_scores[idx] * 2.5
            best_snippet = x["summary"]
            for tok in tokens:
                if tok in x["title"].lower() or tok in x["github_repo"].lower():
                    score += 1.0
                elif tok in x["summary"].lower():
                    score += 0.5
            for m in reversed(x["msgs"][-30:]):
                content = str(m.get("content") or "")
                low = content.lower()
                if any(tok in low for tok in tokens):
                    if best_snippet == x["summary"]:
                        best_snippet = " ".join(content.split())[:220]
                    score += 0.25
                    break
            if score > 0.0:
                scored.append((score, x["updated_at"], {"id": x["id"], "title": x["title"], "github_repo": x["github_repo"], "message_count": x["message_count"], "summary": x["summary"], "snippet": best_snippet}))
        scored.sort(key=lambda pair: (pair[0], pair[1]), reverse=True)
        return [item for _, _, item in scored[: max(1, min(10, int(limit)))]]

    def export_markdown(self, chat_id: str | None = None, user_id: str = "owner", user_role: str = "owner") -> tuple[str, str]:
        with self._lock:
            chat = self._find(chat_id, user_id, user_role)
            title = str(chat.get("title") or "dooz-chat")
            lines = [f"# {title}", ""]
            if chat.get("github_repo"):
                lines.append(f"> مستودع GitHub المرتبط بالجلسة: `{chat['github_repo']}`")
                lines.append("")
            for msg in chat.get("messages") or []:
                who = "أنت" if msg.get("role") == "user" else "ZiMiL (زميل)"
                lines.append(f"## {who}")
                lines.append("")
                lines.append(str(msg.get("content") or ""))
                lines.append("")
            slug = re.sub(r"[^\w\u0600-\u06FF-]+", "-", title).strip("-") or "dooz-chat"
            return f"{slug[:48]}.md", "\n".join(lines).strip() + "\n"
