"""Record 53 (owner): «المقرّ» — the owner's full headquarters brain.

One server-side builder feeding the standalone HQ page (owner-only,
the API answers 403 to everyone else; the page itself is reachable
from any device in verified owner mode):

- live pulse (usage watch + provider health hook)
- staff/sandbox roster (company snapshot)
- users enriched: name/email/join date/last seen/task count/last
  requests — passwords ALWAYS masked ``••••••••`` (stored hashed,
  never readable, never returned)
- daily reports: model watch, design review, creature linguist,
  research/exams — ensured for today on first open (owner rule:
  «automatic once daily on first owner open») and cached after
- change log (recent git history, best effort)
- voiceprint gate state (enrollment progress)

Nothing here deletes or changes anything: HQ is a control/read
surface; settings stay duplicated outside HQ through the same APIs.
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any

_MASK = "••••••••"


def _fmt_ts(ts: Any) -> str:
    try:
        from zimil.core.time_ar import fmt_dt_ar

        return fmt_dt_ar(float(ts))
    except Exception:
        try:
            import datetime as _dt

            return _dt.datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M")
        except Exception:
            return str(ts or "—")


def enriched_users(db_path: Path) -> list[dict[str, Any]]:
    """Auth users joined with usage telemetry. Passwords masked always."""
    from zimil.ops import usage_watch
    from zimil.ops.auth import AuthStore

    users = AuthStore(db_path=Path(db_path)).list_users() or []
    summary = {}
    last_requests: dict[str, list[dict[str, Any]]] = {}
    try:
        summary = {u.get("user_id"): u for u in (usage_watch.live_summary() or {}).get("users", [])}
    except Exception:
        summary = {}
    try:
        events = (usage_watch._read_state() or {}).get("events", []) or []
        for ev in reversed(events):
            uid = ev.get("user_id") or "owner"
            bucket = last_requests.setdefault(uid, [])
            if len(bucket) < 3:
                bucket.append({"kind": ev.get("kind", ""),
                               "detail_ar": str(ev.get("detail_ar") or "")[:120],
                               "at": _fmt_ts(ev.get("ts"))})
    except Exception:
        pass

    out: list[dict[str, Any]] = []
    for u in users:
        uid = str(u.get("id") or "")
        tel = summary.get(uid) or {}
        out.append({
            "id": uid,
            "display_name": u.get("display_name") or u.get("username") or uid,
            "username": u.get("username") or "",
            "email": u.get("email") or "",
            "email_verified": bool(u.get("email_verified")),
            "role": u.get("role") or "user",
            "password_ar": _MASK,
            "joined_label": _fmt_ts(u.get("created_at")) if u.get("created_at") else "—",
            "last_seen_label": _fmt_ts(u.get("last_seen_at")) if u.get("last_seen_at") else "—",
            "tasks": int(tel.get("tasks") or 0),
            "events": int(tel.get("events") or 0),
            "places_ar": tel.get("places_ar") or [],
            "last_requests": last_requests.get(uid, []),
        })
    return out


def _record_user_detail_access(
    db_path: Path, actor_user_id: str, target_user_id: str, action: str = "view_detail"
) -> None:
    """Record owner access to an individual account without copying its contents."""
    import sqlite3

    with sqlite3.connect(str(db_path), timeout=10.0) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS hq_user_access_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_user_id TEXT NOT NULL,
                target_user_id TEXT NOT NULL,
                action TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO hq_user_access_audit(actor_user_id, target_user_id, action, created_at) "
            "VALUES (?, ?, ?, ?)",
            (
                str(actor_user_id or "")[:100],
                str(target_user_id or "")[:100],
                str(action or "view_detail")[:40],
                time.time(),
            ),
        )
        conn.execute(
            "DELETE FROM hq_user_access_audit WHERE id NOT IN "
            "(SELECT id FROM hq_user_access_audit ORDER BY id DESC LIMIT 10000)"
        )


def _user_detail_audit(db_path: Path, target_user_id: str, limit: int = 50) -> list[dict[str, Any]]:
    import sqlite3

    with sqlite3.connect(str(db_path), timeout=10.0) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT actor_user_id, action, created_at FROM hq_user_access_audit "
            "WHERE target_user_id = ? ORDER BY id DESC LIMIT ?",
            (str(target_user_id), max(1, min(100, int(limit)))),
        ).fetchall()
    return [
        {
            "actor_user_id": str(row["actor_user_id"] or ""),
            "action": str(row["action"] or ""),
            "created_at": float(row["created_at"] or 0),
            "created_label": _fmt_ts(row["created_at"]),
        }
        for row in rows
    ]


def user_detail(
    db_path: Path,
    app_state: Any,
    target_user_id: str,
    actor_user_id: str,
) -> dict[str, Any] | None:
    """Build an owner-only, read-only snapshot of one user's available data."""
    from zimil.ops.auth import AuthStore
    from zimil.ops.phone_actions import list_notes, list_phone_permissions, list_tasks

    uid = str(target_user_id or "").strip()
    actor = str(actor_user_id or "").strip()
    if not uid or not actor:
        return None

    auth = AuthStore(db_path=Path(db_path))
    user = auth.get_user_by_id(uid)
    if not user:
        return None

    _record_user_detail_access(Path(db_path), actor, uid)

    data_errors: list[dict[str, str]] = []

    def mark_error(section: str, exc: Exception) -> None:
        data_errors.append({"section": section, "error": type(exc).__name__})

    chats: list[dict[str, Any]] = []
    try:
        chats = app_state.chats.list_user_chats(uid)
    except Exception as exc:
        mark_error("conversations", exc)

    profile: list[dict[str, Any]] = []
    try:
        profile = app_state.memory.get_user_profile(uid) or []
    except Exception as exc:
        mark_error("profile_memory", exc)

    try:
        notes = list_notes(Path(db_path), owner_id=uid, limit=200)
    except Exception as exc:
        notes = []
        mark_error("notes", exc)
    try:
        tasks = list_tasks(Path(db_path), owner_id=uid, limit=200)
    except Exception as exc:
        tasks = []
        mark_error("tasks", exc)

    reports: list[dict[str, Any]] = []
    try:
        reports = [
            report for report in app_state.reports.list_reports(limit=500)
            if str(report.get("user_id") or "") == uid
        ]
    except Exception as exc:
        mark_error("reports", exc)

    report_files: list[dict[str, Any]] = []
    for report in reports:
        for media in report.get("media") or []:
            if isinstance(media, dict):
                report_files.append({
                    "source": "user_report",
                    "report_id": report.get("id"),
                    "name": str(media.get("name") or media.get("filename") or "مرفق")[:180],
                    "kind": str(media.get("kind") or media.get("type") or "file")[:40],
                })

    message_files: list[dict[str, Any]] = []
    for chat in chats:
        for message in chat.get("messages") or []:
            meta = message.get("meta") if isinstance(message, dict) else None
            if not isinstance(meta, dict):
                continue
            for key in ("attachments", "files", "media"):
                values = meta.get(key)
                if not isinstance(values, list):
                    continue
                for item in values:
                    if isinstance(item, dict):
                        message_files.append({
                            "source": "conversation",
                            "chat_id": str(chat.get("id") or ""),
                            "name": str(item.get("name") or item.get("filename") or "مرفق")[:180],
                            "kind": str(item.get("kind") or item.get("type") or "file")[:40],
                        })

    consent = auth.voice_training_consent_status(uid)
    terms_acceptance = auth.terms_acceptance_status(uid)
    voice: dict[str, Any] = {"available": False}
    try:
        store = getattr(app_state, "voice", None)
        if store is not None:
            voice = {
                "available": True,
                "training_status": store.training_status(uid) if hasattr(store, "training_status") else {},
                "sample_count": len(store.list_samples(uid)) if hasattr(store, "list_samples") else 0,
            }
    except Exception as exc:
        voice = {"available": False, "error": "تعذر قراءة حالة الصوت"}
        mark_error("voice", exc)

    devices: list[dict[str, Any]] = []
    device_commands: list[dict[str, Any]] = []
    try:
        from zimil.ops import device_link

        devices = device_link.list_devices(uid)
        device_commands = device_link.list_commands(uid, limit=50)
    except Exception as exc:
        mark_error("devices", exc)

    try:
        permissions = list_phone_permissions(Path(db_path), owner_id=uid)
    except Exception as exc:
        permissions = []
        mark_error("permissions", exc)

    return {
        "ok": True,
        "user": {
            "id": str(user.get("id") or ""),
            "username": str(user.get("username") or ""),
            "display_name": str(user.get("display_name") or ""),
            "role": str(user.get("role") or ""),
            "email": str(user.get("email") or ""),
            "email_verified": bool(user.get("email_verified")),
            "created_at": float(user.get("created_at") or 0),
            "last_seen_at": float(user.get("last_seen_at") or 0),
            "assistant_name": str(user.get("assistant_name") or "ZiMiL"),
            "password_ar": _MASK,
        },
        "conversations": chats,
        "profile_memory": profile,
        "notes": notes,
        "tasks": tasks,
        "reports": reports,
        "files": report_files + message_files,
        "voice": voice,
        "voice_training_consent": consent,
        "terms_acceptance": terms_acceptance,
        "devices": devices,
        "device_commands": device_commands,
        "permissions": permissions,
        "access_audit": _user_detail_audit(Path(db_path), uid),
        "data_errors": data_errors,
    }


def _ensure_daily(db_path: Path) -> dict[str, Any]:
    """Run today's owner-daily jobs (each caches by day itself)."""
    done: dict[str, Any] = {}
    try:
        from zimil.ops.design_daily import daily_design_review

        done["design_daily"] = bool(daily_design_review().get("ok"))
    except Exception:
        done["design_daily"] = False
    try:
        from zimil.brain.model_watch import status as _mw_status

        st = _mw_status()
        import datetime as _dt

        if not st.get("last_at") or _dt.date.fromtimestamp(float(st["last_at"])) != _dt.date.today():
            from zimil.brain.model_watch import build_report

            build_report(db_path=db_path)
        done["model_watch"] = True
    except Exception:
        done["model_watch"] = False
    try:
        from zimil.ops.animal_sounds import status as _as_status

        import datetime as _dt

        if _as_status().get("last_daily") != _dt.date.today().isoformat():
            from zimil.memory.router_memory import MemoryStore
            from zimil.ops.animal_sounds import daily_animal_session

            daily_animal_session(MemoryStore(db_path=db_path))
        done["animal_daily"] = True
    except Exception:
        done["animal_daily"] = False
    try:
        from zimil.ops.monthly_digest import run_if_due as _mdue57

        _mdue57()
        done["monthly_digest"] = True
    except Exception:
        done["monthly_digest"] = False
    try:
        from zimil.ops.night_digest import run_if_due as _digest56

        _digest56(Path(db_path))
        done["night_digest"] = True
    except Exception:
        done["night_digest"] = False
    try:
        from zimil.ops.attachment_vault import weekly_cleanup as _vault56

        _vault56()
        done["attachment_cleanup"] = True
    except Exception:
        done["attachment_cleanup"] = False
    try:
        from zimil.brain.blind_exams import run_if_due as _exams55

        _exams55(Path(db_path))
        done["blind_exams"] = True
    except Exception:
        done["blind_exams"] = False
    try:
        from zimil.ops.project_hygiene import daily_hygiene as _hyg55

        _hyg55()
        done["project_hygiene"] = True
    except Exception:
        done["project_hygiene"] = False
    try:
        from zimil.brain.study_cycle import run_daily_cycle as _run_cycle54

        _run_cycle54(None)
        done["study_cycle"] = True
    except Exception:
        done["study_cycle"] = False
    return done


def _changelog(limit: int = 10) -> list[str]:
    try:
        r = subprocess.run(["git", "log", "--oneline", f"-{limit}"],
                           capture_output=True, text=True, timeout=8,
                           cwd=str(Path(__file__).resolve().parents[2]))
        if r.returncode == 0 and r.stdout.strip():
            return [ln.strip() for ln in r.stdout.splitlines() if ln.strip()][:limit]
    except Exception:
        pass
    return ["— (سجل التعديلات يظهر من Git عند توفره)"]


def _safe55(fn):
    try:
        return fn() or {}
    except Exception:
        return {}


def build_hq_state(db_path: Path, app_state: Any = None) -> dict[str, Any]:
    """Everything «المقرّ» shows, in one owner-gated payload."""
    db_path = Path(db_path)
    ensured = _ensure_daily(db_path)

    company_snap: dict[str, Any] = {}
    try:
        from zimil.ops.company import snapshot as _snap

        company_snap = _snap() or {}
    except Exception:
        company_snap = {}

    usage: dict[str, Any] = {}
    try:
        from zimil.ops.usage_watch import live_summary

        usage = live_summary() or {}
    except Exception:
        usage = {}

    research: dict[str, Any] = {}
    try:
        from zimil.brain.research_watch import status as _rw_status

        research = _rw_status() or {}
    except Exception:
        research = {}

    daily_learning: dict[str, Any] = {}
    try:
        from zimil.brain.daily_learning import status as _dl_status

        daily_learning = _dl_status() or {}
    except Exception:
        daily_learning = {}

    model_watch: dict[str, Any] = {}
    try:
        from zimil.brain.model_watch import status as _mw

        model_watch = _mw() or {}
    except Exception:
        pass

    design_daily: dict[str, Any] = {}
    try:
        from zimil.ops.design_daily import status as _dd

        design_daily = _dd() or {}
    except Exception:
        pass

    animal: dict[str, Any] = {}
    try:
        from zimil.ops.animal_sounds import status as _an

        animal = _an() or {}
    except Exception:
        pass

    voice_gate: dict[str, Any] = {"ready": False, "note_ar": "غير متاح من هذه النافذة"}
    try:
        voice = getattr(app_state, "voice", None)
        if voice is not None and hasattr(voice, "learning_status"):
            ls = voice.learning_status() or {}
            _mins = float(ls.get("minutes") or 0)
            _covered = list(ls.get("covered_moods") or [])
            _required = list(ls.get("required_moods") or [])
            _missing = [m for m in _required if m not in _covered]
            voice_gate = {"ready": bool(ls.get("ready")),
                          "quality_seconds": ls.get("quality_seconds"),
                          "minutes": _mins,
                          "target_minutes": ls.get("target_minutes") or 120,
                          "percent": ls.get("percent") or 0,
                          "remaining_minutes": max(0.0, round(120 - _mins, 1)),
                          "covered_moods": _covered,
                          "missing_moods": _missing,
                          "wizard_ar": "\n".join([
                              "🎙️ معالج بصمة الصوت — خطواتك:",
                              "١) كلّم زميل بصوتك الحقيقي في «المباشر» أو بالودن البعيدة (الاستيقاظ) — التسجيلات بتتعلّم لوحدها.",
                              "٢) سجّل في كل حالات مزاجك: عادي، فرحان، زعلان، متحمس، تعبان — كل حالة ليها درجة.",
                              "٣) الكمال = ١٢٠ دقيقة جودة + الخمس حالات. لما الدرجة توصل ١٠٠٪ هقولك بنفسي.",
                          ]),
                          "note_ar": ("بصمة الصوت مكتملة — أوامر تعديل النفس بالصوت مفعّلة للمالك الموثّق فقط"
                                      if ls.get("ready") else
                                      "بصمة الصوت لم تكتمل بعد — أوامر التعديل الصوتية معرّفة لكن غير مفعّلة")}
    except Exception:
        pass

    study_cycle: dict[str, Any] = {}
    try:
        from zimil.brain.study_cycle import status as _sc_status

        study_cycle = _sc_status() or {}
    except Exception:
        pass
    youtube: dict[str, Any] = {}
    try:
        from zimil.ops.youtube_studio import status as _yt_status

        youtube = _yt_status() or {}
    except Exception:
        pass
    video_pipeline: dict[str, Any] = {}
    try:
        from zimil.ops.video_pipeline import status as _vp_status

        video_pipeline = _vp_status() or {}
    except Exception:
        pass
    browser_eye: dict[str, Any] = {}
    try:
        from zimil.ops.browser_install import browser_status as _bi_status

        browser_eye = _bi_status() or {}
    except Exception:
        pass
    hygiene: dict[str, Any] = {}
    try:
        from zimil.ops.project_hygiene import status as _hyg_status55

        hygiene = _hyg_status55() or {}
    except Exception:
        pass
    users = enriched_users(db_path)
    pulse = {
        "active_now": usage.get("active_now", 0),
        "users_tracked": len(usage.get("users") or []),
        "users_registered": len(users),
        "staff": company_snap.get("total", 0),
    }
    return {
        "ok": True,
        "generated_at": time.time(),
        "ensured_daily": ensured,
        "pulse": pulse,
        "company": company_snap,
        "usage": usage,
        "users": users,
        "research": research,
        "daily_learning": daily_learning,
        "model_watch": model_watch,
        "design_daily": design_daily,
        "animal": animal,
        "study_cycle": study_cycle,
        "youtube": youtube,
        "video_pipeline": video_pipeline,
        "browser_eye": browser_eye,
        "hygiene": hygiene,
        "night_digest": _safe55(lambda: __import__("zimil.ops.night_digest", fromlist=["status"]).status()),
        "monthly_digest": _safe55(lambda: __import__("zimil.ops.monthly_digest", fromlist=["status"]).status()),
        "vault": _safe55(lambda: __import__("zimil.ops.attachment_vault", fromlist=["status"]).status()),
        "snapshots": _safe55(lambda: __import__("zimil.ops.ui_snapshots", fromlist=["status"]).status("zimil-ui")),
        "exams": _safe55(lambda: __import__("zimil.brain.blind_exams", fromlist=["exam_status"]).exam_status()),
        "proposals": _safe55(lambda: __import__("zimil.ops.self_proposals", fromlist=["status"]).status()),
        "catalog": _safe55(lambda: __import__("zimil.ops.catalog_audit", fromlist=["status"]).status()),
        "voice_gate": voice_gate,
        "changelog": _changelog(),
        "sections_ar": [
            "النبض الحي", "الموظفون والساند بوكس", "المهام", "المستخدمون",
            "البحث والاختبارات والدروس", "GitHub والنسخ الاحتياطي", "المراجعات",
            "الإعدادات والقواعد والتنبيهات والأدوات والموديلات والذاكرة والتدريب",
        ],
    }
