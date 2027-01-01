"""Private, separate adaptive-style profiles for users and the project owner.

Only lightweight communication preferences are retained; raw messages, secrets,
credentials, and conversation transcripts are never written by this module.
The owner's profile is stored separately and is never returned to user accounts.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_USER_FILE = DATA_DIR / "user_personality_profiles.json"
_OWNER_FILE = DATA_DIR / "owner_personality_profile.json"
_LOCK = threading.RLock()
_MIN_REPEAT_COUNT = 2

_SIGNAL_RULES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("dialect", ("بالمصري", "عامية مصرية", "بالعامية المصرية", "لهجة مصرية", "باللهجة المصرية", "اتكلم مصري", "كلمني مصري"), "مصري طبيعي وبسيط"),
    ("brevity", ("باختصار", "مختصر", "الزبدة", "من غير رغي", "سريع", "على طول"), "مختصر وعملي ويدخل في المطلوب"),
    ("detail", ("بالتفصيل", "اشرحلي خطوة", "افهمني"), "شرح تدريجي بالتفصيل مع أمثلة"),
    ("examples", ("مثال عملي", "اديني مثال", "بالأمثلة", "مثال"), "يفضل أمثلة عملية توضّح الفكرة"),
    ("stepwise", ("خطوة خطوة", "خطوة بخطوة", "واحدة واحدة", "بالترتيب"), "يفضل شرح مرتب خطوة بخطوة"),
    ("structure", ("نقاط", "عناوين", "جدول", "قائمة"), "يفضل تنظيم الرد في نقاط وعناوين واضحة"),
    ("directness", ("بصراحة", "قول الحقيقة", "خليك صريح", "دون مجاملة", "ما تجاملنيش"), "صريح ومباشر بلا مجاملة فارغة"),
    ("warmth", ("يا صديقي", "يا صاحبي", "حبيبي", "تسلم", "شكراً"), "ودود ودافئ مع احترام الحدود"),
    ("formality", ("حضرتك", "سيادتك", "بعد إذن", "بكل احترام", "من فضلكم"), "مهذب ورسمي عند الحاجة"),
    ("emoji", ("😊", "👍", "❤️", "😂", "🔥", "🙏"), "يقبل الإيموجي باعتدال عندما يناسب السياق"),
)


def _read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _write(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _signals(message: str) -> list[tuple[str, str]]:
    msg = str(message or "")
    low = msg.lower()
    found = []
    for key, markers, value in _SIGNAL_RULES:
        if any(marker in low for marker in markers):
            found.append((key, value))
    # A lightweight style observation, not a stored copy of the message.
    if len(msg) > 420 and not any(k == "brevity" for k, _ in found):
        found.append(("detail", "يميل إلى تقديم سياق وتفاصيل كثيرة"))
    return found


def _update_profile(profile: dict[str, Any], message: str) -> bool:
    signals = _signals(message)
    if not signals:
        return False
    profile["version"] = 1
    profile["interactions"] = min(1000000, int(profile.get("interactions") or 0) + 1)
    traits = profile.setdefault("traits", {})
    for key, value in signals:
        old = traits.get(key) if isinstance(traits, dict) else None
        count = min(1000, int(old.get("count") or 0) + 1) if isinstance(old, dict) else 1
        traits[key] = {"value": value, "count": count, "updated_at": time.time()}
    profile["updated_at"] = time.time()
    # Bound profile growth and ensure no user-controlled arbitrary keys persist.
    profile["traits"] = {k: traits[k] for k, _, _ in _SIGNAL_RULES if k in traits}
    return True


class PersonalityLearningStore:
    """Owns separate user and owner learning files with role-aware access."""

    def __init__(self, user_path: Path | None = None, owner_path: Path | None = None):
        self.user_path = Path(user_path) if user_path is not None else _USER_FILE
        self.owner_path = Path(owner_path) if owner_path is not None else _OWNER_FILE

    def observe_message(self, user_id: str, message: str, *, is_owner: bool = False) -> bool:
        if not str(message or "").strip() or any(
            marker in str(message) for marker in ("sk-", "ghp_", "github_pat_", "AIza")
        ):
            return False
        with _LOCK:
            if is_owner:
                profile = _read(self.owner_path)
                changed = _update_profile(profile, message)
                if changed:
                    _write(self.owner_path, profile)
                return changed
            uid = str(user_id or "").strip()[:64]
            if not uid or uid == "owner":
                return False
            data = _read(self.user_path)
            profiles = data.setdefault("profiles", {})
            if not isinstance(profiles, dict):
                profiles = {}
                data["profiles"] = profiles
            profile = profiles.setdefault(uid, {})
            changed = _update_profile(profile, message)
            if changed:
                # Prevent unbounded account growth on shared deployments.
                if len(profiles) > 200:
                    oldest = sorted(
                        ((str(k), float(v.get("updated_at") or 0))
                         for k, v in profiles.items() if isinstance(v, dict) and k != uid),
                        key=lambda item: item[1],
                    )
                    for key, _ in oldest[:len(profiles) - 200]:
                        profiles.pop(key, None)
                _write(self.user_path, data)
            return changed

    @staticmethod
    def _format(profile: dict[str, Any]) -> str:
        traits = profile.get("traits") if isinstance(profile, dict) else {}
        if not isinstance(traits, dict):
            return ""
        lines = []
        for key, _, _ in _SIGNAL_RULES:
            trait = traits.get(key)
            if isinstance(trait, dict) and str(trait.get("value") or "").strip():
                count = max(0, int(trait.get("count") or 0))
                if count < _MIN_REPEAT_COUNT:
                    continue
                lines.append(f"- {trait['value']} (ملاحظة متكررة: {count})")
        return "\n".join(lines[:10])

    def user_prompt_context(self, user_id: str) -> str:
        uid = str(user_id or "").strip()[:64]
        if not uid or uid == "owner":
            return ""
        with _LOCK:
            data = _read(self.user_path)
        profiles = data.get("profiles") if isinstance(data, dict) else {}
        profile = profiles.get(uid, {}) if isinstance(profiles, dict) else {}
        return self._format(profile) if isinstance(profile, dict) else ""

    def owner_prompt_context(self, *, is_owner: bool) -> str:
        if not is_owner:
            return ""
        with _LOCK:
            profile = _read(self.owner_path)
        return self._format(profile)

    def clear_user(self, user_id: str) -> bool:
        uid = str(user_id or "").strip()[:64]
        if not uid or uid == "owner":
            return False
        with _LOCK:
            data = _read(self.user_path)
            profiles = data.get("profiles") if isinstance(data, dict) else {}
            if not isinstance(profiles, dict) or uid not in profiles:
                return False
            profiles.pop(uid, None)
            _write(self.user_path, data)
            return True

    def clear_owner(self, *, is_owner: bool) -> bool:
        if not is_owner:
            return False
        with _LOCK:
            if self.owner_path.exists():
                self.owner_path.unlink()
                return True
        return False
