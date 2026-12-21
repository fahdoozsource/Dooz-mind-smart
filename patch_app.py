from pathlib import Path

p = Path("web_app.py")
src = p.read_text(encoding="utf-8")

s, e = "# === DOOZ_FULL_UI_V3 ===", "# === END DOOZ_FULL_UI_V3 ==="
while s in src and e in src:
    src = src[:src.index(s)] + src[src.index(e) + len(e):]

hook = r"""
# === DOOZ_FULL_UI_V3 ===
import json as _d3_json
import subprocess as _d3_sp
import time as _d3_time
from pathlib import Path as _D3Path

_D3_BASE = _D3Path.home() / "dooz_mind_smart"
_D3_CHATS = _D3_BASE / "chats_history.json"
_D3_CFG = _D3_BASE / "dooz_runtime_config.json"
_D3_UI = _D3_BASE / "dooz_ui_snippet.html"

def _d3_load_chats():
    if not _D3_CHATS.exists():
        return {"active_id": "c1", "chats": [{"id": "c1", "title": "محادثة 1", "messages": []}]}
    try:
        d = _d3_json.loads(_D3_CHATS.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("chats"):
            return d
    except Exception:
        pass
    return {"active_id": "c1", "chats": [{"id": "c1", "title": "محادثة 1", "messages": []}]}

def _d3_save_chats(d):
    tmp = _D3_CHATS.with_suffix(".json.tmp")
    tmp.write_text(_d3_json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_D3_CHATS)

def _d3_load_cfg():
    models = ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"]
    if _D3_CFG.exists():
        try:
            c = _d3_json.loads(_D3_CFG.read_text(encoding="utf-8"))
            if isinstance(c, dict):
                c.setdefault("models", models)
                c.setdefault("active_model", models[0])
                return c
        except Exception:
            pass
    return {"active_model": models[0], "models": models}

def _d3_save_cfg(c):
    _D3_CFG.write_text(_d3_json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")

try:
    if "app" in globals() and hasattr(app, "route"):
        from flask import request as _r3, jsonify as _j3

        @app.route("/api/chats", methods=["GET"])
        def _d3_chats():
            return _j3(_d3_load_chats())

        @app.route("/api/chats/new", methods=["POST"])
        def _d3_chats_new():
            d = _d3_load_chats()
            cid = "c_" + str(int(_d3_time.time()))
            title = (_r3.get_json(silent=True) or {}).get("title") or ("محادثة " + str(len(d["chats"]) + 1))
            d["chats"].insert(0, {"id": cid, "title": title, "messages": []})
            d["active_id"] = cid
            _d3_save_chats(d)
            return _j3(d)

        @app.route("/api/chats/switch", methods=["POST"])
        def _d3_chats_switch():
            d = _d3_load_chats()
            cid = (_r3.get_json(silent=True) or {}).get("id")
            if any(c["id"] == cid for c in d["chats"]):
                d["active_id"] = cid
                _d3_save_chats(d)
            return _j3(d)

        @app.route("/api/models", methods=["GET", "POST"])
        def _d3_models():
            cfg = _d3_load_cfg()
            if _r3.method == "POST":
                m = (_r3.get_json(silent=True) or {}).get("active_model")
                if m:
                    if m not in cfg["models"]:
                        cfg["models"].append(m)
                    cfg["active_model"] = m
                    _d3_save_cfg(cfg)
            return _j3(cfg)

        @app.route("/api/github/status", methods=["GET"])
        def _d3_gh():
            try:
                out = _d3_sp.check_output(["git", "status", "-sb"], cwd=str(_D3_BASE), stderr=_d3_sp.STDOUT, text=True)
                return _j3({"ok": True, "status": out.strip()})
            except Exception as e:
                return _j3({"ok": False, "error": str(e)}), 200

        @app.after_request
        def _d3_after(resp):
            try:
                if "text/html" in (resp.content_type or "") and resp.status_code == 200 and _D3_UI.exists():
                    html = resp.get_data(as_text=True)
                    tag = chr(60) + "/body" + chr(62)
                    if "d3-style" not in html and tag in html:
                        resp.set_data(html.replace(tag, _D3_UI.read_text(encoding="utf-8") + chr(10) + tag))
            except Exception:
                pass
            return resp
except Exception:
    pass
# === END DOOZ_FULL_UI_V3 ===
"""

p.write_text(src + hook, encoding="utf-8")
print("PATCH_SUCCESS")
