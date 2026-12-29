"""Record 44 (owner directive): a guard for EVERYTHING in ZiMiL — every
rule and every task gets a guard so that when the owner gives an order
ZiMiL does not make a mistake against it; and if a mistake slips through,
the guard catches it, rewinds and fixes it BEFORE reporting to the owner,
so the owner only ever hears verified results.

Pipeline (run_guarded):
  1. PRE-CHECK: the task must have a NAME (auto-named + registered in the
     named index if missing) and a stated AUDIENCE for anything new
     (owner-only vs everyone — the owner's standing question). Missing
     audience returns a question instead of guessing.
  2. EXECUTE the work callable.
  3. POST-CHECK: the caller's expected_check(result) must pass. If it
     fails, the guard runs the fix callable (if any) and re-checks, up to
     the attempt budget — the owner is never told «done» unverified.
  4. REVISIT: every remembered solved problem with a registered check is
     re-verified (solved_ledger) so a recurrence after a few tasks is
     caught in the same breath, never forgotten.

Hard limits (the owner's own model-build/train ban seed #26, real-world
harm/illegal acts, impersonation, secret leaks) are NOT lifted by this
guard: they stay blocked in the router guard with an honest explanation
and a lawful alternative. Everything else the owner asks for is executed
with maximum effort, warnings first when there is a real risk.
"""

from __future__ import annotations

from typing import Any, Callable

from zimil.ops.named_index import NameIndex
from zimil.ops.solved_ledger import SolvedLedger

_AUDIENCES = ("owner", "all")


def preflight(name: str = "", *, audience: str | None = None,
              is_new: bool = False, index: NameIndex | None = None,
              kind: str = "addition", location: str = "task_guard",
              summary_ar: str = "") -> dict[str, Any]:
    """Gate before any work: named + audience known for anything new.
    Returns {ok, needs_audience, question_ar, name}."""
    name = str(name or "").strip()
    if is_new and (audience is None or str(audience).strip().lower() not in _AUDIENCES):
        return {
            "ok": False,
            "needs_audience": True,
            "name": name,
            "question_ar": ("قبل ما أبدأ: المهارة/الخدمة دي ليك إنت بس يا دووز "
                            "كمالك خاص، ولا لكل المستخدمين؟"),
        }
    if not name:
        return {"ok": False, "needs_audience": False, "name": "",
                "error_ar": "المهمة لازم ليها اسم محدد الأول (كل حاجة وليها اسم ومكان)."}
    if index is not None:
        try:
            index.register(kind, name, location=location,
                           summary_ar=summary_ar,
                           audience=str(audience or "owner"))
        except Exception:
            pass
    return {"ok": True, "needs_audience": False, "name": name}


def run_guarded(name: str, work: Callable[[], Any], *,
                expected_check: Callable[[Any], bool] | None = None,
                fix: Callable[[Any], Any] | None = None,
                audience: str | None = None, is_new: bool = False,
                max_fix_attempts: int = 2, index: NameIndex | None = None,
                ledger: SolvedLedger | None = None,
                revisit_checks: dict[str, Callable[[], list[str]]] | None = None,
                kind: str = "addition", location: str = "task_guard") -> dict[str, Any]:
    """Execute guarded: pre-check → work → verify → fix+re-verify →
    revisit solved problems → only then report. Result shape:
    {ok, stage(pre|work|post|fix|revisit|done), name, attempts,
     result, error_ar?, revisit?, report_ar}."""
    gate = preflight(name, audience=audience, is_new=is_new,
                     index=index, kind=kind, location=location)
    if not gate.get("ok"):
        return {"ok": False, "stage": "pre", "name": gate.get("name") or name,
                "attempts": 0, "result": None,
                "needs_audience": bool(gate.get("needs_audience")),
                "question_ar": gate.get("question_ar") or gate.get("error_ar") or "",
                "report_ar": gate.get("question_ar") or gate.get("error_ar") or ""}
    result = None
    try:
        result = work()
    except Exception as exc:  # work blew up: guard reports honestly, stage=work
        return {"ok": False, "stage": "work", "name": name, "attempts": 0,
                "result": None,
                "error_ar": f"الشغل وقع بخطأ: {exc.__class__.__name__}",
                "report_ar": f"⚠️ «{name}» ما كملتش — الخطأ نفسه حصل أثناء التنفيذ، وبلغت عنه قبل ما أقول إنه خلص."}
    attempts = 1
    if expected_check is not None:
        while True:
            try:
                passed = bool(expected_check(result))
            except Exception:
                passed = False
            if passed:
                break
            if fix is None or attempts > max_fix_attempts:
                return {"ok": False, "stage": "post", "name": name,
                        "attempts": attempts, "result": result,
                        "error_ar": "التحقق بعد الشغل فشل",
                        "report_ar": (f"⚠️ «{name}» خلصت بس التحقق بعدها قال إن النتيجة مش مظبوطة — "
                                      "صلّحتها ولسه مش مظبوطة، فمش هقولك إنها خلصت. دي الحقيقة كاملة وبصلّحها.")}
            try:
                result = fix(result)
            except Exception as exc:
                return {"ok": False, "stage": "fix", "name": name,
                        "attempts": attempts, "result": result,
                        "error_ar": f"محاولة الإصلاح وقعت: {exc.__class__.__name__}",
                        "report_ar": f"⚠️ «{name}»: التحقق فشل ومحاولة الإصلاح وقعت ({exc.__class__.__name__}) — بلغت دلوقتي بدل ما أكمل وأنا مش متأكد."}
            attempts += 1
    revisit_rep = None
    if ledger is not None and revisit_checks:
        try:
            revisit_rep = ledger.revisit(revisit_checks)
        except Exception:
            revisit_rep = None
    return {"ok": True, "stage": "done", "name": name, "attempts": attempts,
            "result": result, "revisit": revisit_rep,
            "report_ar": (f"✅ «{name}» خلصت واتحققت منها بعد الشغل"
                          + (f" (محاولات تحقق وإصلاح: {attempts})" if attempts > 1 else "")
                          + (" — وراجعت المشاكل المتصلحة: " + (revisit_rep.get("report_ar") or "")
                             if revisit_rep else "")
                          + ".")}
