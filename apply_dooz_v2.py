from pathlib import Path

p = Path("web_app.py")
if not p.exists():
    raise SystemExit("web_app.py not found in ~/dooz_mind_smart")

src = p.read_text(encoding="utf-8")
marker = "DOOZ_UI_CHAT_PATCH_V2"
if marker in src:
    print("ALREADY V2")
    raise SystemExit(0)

patch = '''
# === DOOZ_UI_CHAT_PATCH_V2 ===
import json as _d2_json
import os as _d2_os
import subprocess as _d2_sp
import time as _d2_time
from pathlib import Path as _D2Path

_D2_BASE = _D2Path.home() / "dooz_mind_smart"
_D2_CHATS = _D2_BASE / "chats_history.json"
_D2_CFG = _D2_BASE / "dooz_runtime_config.json"

def _d2_load_chats():
    if not _D2_CHATS.exists():
        return {"active_id": "chat_1", "chats": [{"id": "chat_1", "title": "محادثة 1", "messages": []}]}
    try:
        d = _d2_json.loads(_D2_CHATS.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("chats"):
            return d
    except Exception:
        pass
    return {"active_id": "chat_1", "chats": [{"id": "chat_1", "title": "محادثة 1", "messages": []}]}

def _d2_save_chats(d):
    tmp = _D2_CHATS.with_suffix(".json.tmp")
    tmp.write_text(_d2_json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_D2_CHATS)

def _d2_load_cfg():
    default_models = [
        "gemini-2.5-flash",
        "gemini-2.5-pro",
        "gemini-2.0-flash",
    ]
    if _D2_CFG.exists():
        try:
            c = _d2_json.loads(_D2_CFG.read_text(encoding="utf-8"))
            if isinstance(c, dict):
                c.setdefault("models", default_models)
                c.setdefault("active_model", default_models[0])
                return c
        except Exception:
            pass
    return {"active_model": default_models[0], "models": default_models}

def _d2_save_cfg(c):
    _D2_CFG.write_text(_d2_json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")

_D2_HTML = """
<style id="dooz-v2-style">
  #dooz-v2-bar {
    display:flex; gap:8px; flex-wrap:wrap; align-items:center;
    padding:8px 10px; background:#14171f; border-bottom:1px solid #2b3040;
    color:#eef2ff; font-size:13px; direction:rtl;
  }
  #dooz-v2-bar select, #dooz-v2-bar button {
    background:#1f2433; color:#fff; border:1px solid #3c445c;
    border-radius:8px; padding:5px 10px; cursor:pointer; font-size:12px;
  }
  #dooz-v2-side {
    position:fixed; top:52px; right:8px; width:220px; max-height:62vh;
    overflow:auto; background:#12151d; border:1px solid #2e3548;
    border-radius:10px; padding:8px; z-index:9999; color:#fff; direction:rtl;
    display:none;
  }
  .dooz-v2-item { padding:6px 8px; border-radius:7px; cursor:pointer; margin-bottom:4px; font-size:12px; }
  .dooz-v2-item.active { background:#2a3f66; }
  textarea#dooz-input, textarea[name="message"], textarea[name="prompt"], textarea {
    min-height:110px !important; max-height:48vh !important;
    line-height:1.55 !important; font-size:15px !important; resize:vertical !important;
  }
  .dooz-copy-btn {
    position:relative; float:left; margin:4px; padding:3px 8px;
    font-size:11px; border-radius:6px; border:1px solid #4a5568;
    background:#1a202c; color:#e2e8f0; cursor:pointer;
  }
</style>
<div id="dooz-v2-bar">
  <button type="button" id="d2-toggle-side">المحادثات</button>
  <button type="button" id="d2-new-chat">+ محادثة جديدة</button>
  <select id="d2-model-select" title="النموذج"></select>
  <button type="button" id="d2-voice-out">نطق مصري</button>
  <button type="button" id="d2-voice-in">مايك</button>
  <button type="button" id="d2-gh-btn">GitHub</button>
  <span id="d2-status" style="opacity:.85;"></span>
</div>
<div id="dooz-v2-side"></div>
<script id="dooz-v2-script">
(function(){
  let voiceOutEnabled = false;
  let chatsState = { active_id: null, chats: [] };

  function setStatus(msg){
    const el = document.getElementById('d2-status');
    if(el) el.textContent = msg;
  }

  function speakEgyptian(text){
    if(!voiceOutEnabled || !('speechSynthesis' in window)) return;
    const clean = (text || '').replace(/```[\\s\\S]*?```/g, ' كود جاهز للنسخ ').replace(/[#*`]/g, '').trim();
    if(!clean) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(clean.slice(0, 600));
    u.lang = 'ar-EG';
    u.rate = 1.02;
    window.speechSynthesis.speak(u);
  }

  function attachCopyButtons(){
    document.querySelectorAll('pre').forEach(pre=>{
      if(pre.dataset.d2Copied) return;
      pre.dataset.d2Copied = '1';
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'dooz-copy-btn';
      btn.textContent = 'نسخ';
      btn.onclick = async ()=>{
        const code = pre.querySelector('code')?.innerText || pre.innerText;
        try{ await navigator.clipboard.writeText(code); btn.textContent = 'تم النسخ'; }
        catch(e){ btn.textContent = 'فشل'; }
        setTimeout(()=>btn.textContent='نسخ', 1200);
      };
      pre.prepend(btn);
    });
  }

  function renderSide(){
    const side = document.getElementById('dooz-v2-side');
    if(!side) return;
    side.innerHTML = '<div style="font-weight:700;margin-bottom:6px;">المحادثات المحفوظة</div>';
    (chatsState.chats || []).forEach(c=>{
      const row = document.createElement('div');
      row.className = 'dooz-v2-item' + (c.id === chatsState.active_id ? ' active' : '');
      row.textContent = c.title || c.id;
      row.onclick = async ()=>{
        await fetch('/api/chats/switch', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({id:c.id})});
        await loadChats();
        side.style.display = 'none';
      };
      side.appendChild(row);
    });
  }

  async function loadChats(){
    try{
      const r = await fetch('/api/chats');
      if(r.ok){ chatsState = await r.json(); renderSide(); }
    }catch(e){}
  }

  async function loadModels(){
    try{
      const r = await fetch('/api/models');
      if(!r.ok) return;
      const d = await r.json();
      const sel = document.getElementById('d2-model-select');
      sel.innerHTML = '';
      (d.models || []).forEach(m=>{
        const opt = document.createElement('option');
        opt.value = m; opt.textContent = m;
        if(m === d.active_model) opt.selected = true;
        sel.appendChild(opt);
      });
      sel.onchange = async ()=>{
        await fetch('/api/models', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({active_model:sel.value})});
        setStatus('النموذج: ' + sel.value);
      };
    }catch(e){}
  }

  function autoGrow(ta){
    ta.style.height = 'auto';
    ta.style.height = Math.min(ta.scrollHeight, window.innerHeight * 0.48) + 'px';
  }

  window.addEventListener('DOMContentLoaded', ()=>{
    const bar = document.getElementById('dooz-v2-bar');
    if(bar && bar.parentElement !== document.body) document.body.prepend(bar);

    document.getElementById('d2-toggle-side').onclick = ()=>{
      const s = document.getElementById('dooz-v2-side');
      s.style.display = (s.style.display === 'block') ? 'none' : 'block';
    };

    document.getElementById('d2-new-chat').onclick = async ()=>{
      await fetch('/api/chats/new', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'});
      await loadChats();
      setStatus('تم فتح محادثة جديدة وحفظ القديمة');
    };

    document.getElementById('d2-voice-out').onclick = (e)=>{
      voiceOutEnabled = !voiceOutEnabled;
      e.target.textContent = voiceOutEnabled ? 'النطق: شغال' : 'نطق مصري';
      if(voiceOutEnabled) speakEgyptian('تمام يا فهد، الصوت المصري شغال معاك.');
    };

    document.getElementById('d2-voice-in').onclick = ()=>{
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if(!SR){ setStatus('المتصفح لا يدعم المايك'); return; }
      const rec = new SR();
      rec.lang = 'ar-EG';
      rec.onresult = (ev)=>{
        const txt = ev.results[0][0].transcript;
        const ta = document.querySelector('textarea');
        if(ta){ ta.value = (ta.value ? ta.value + ' ' : '') + txt; autoGrow(ta); ta.focus(); }
      };
      rec.start();
      setStatus('اسمعك...');
    };

    document.getElementById('d2-gh-btn').onclick = async ()=>{
      const r = await fetch('/api/github/status');
      const d = await r.json();
      setStatus(d.ok ? ('Git: ' + (d.status || 'OK').split('\\n')[0]) : 'Git غير مربوط');
    };

    document.addEventListener('input', e=>{
      if(e.target && e.target.tagName === 'TEXTAREA') autoGrow(e.target);
    });

    document.addEventListener('keydown', e=>{
      if(e.target && e.target.tagName === 'TEXTAREA' && e.ctrlKey && e.key === 'Enter'){
        const form = e.target.closest('form');
        if(form) form.requestSubmit();
      }
    });

    const obs = new MutationObserver(()=>{
      attachCopyButtons();
      const msgs = document.querySelectorAll('.message, .assistant, [data-role="assistant"]');
      const last = msgs[msgs.length - 1];
      if(last && last.dataset.d2Spoken !== '1'){
        last.dataset.d2Spoken = '1';
        speakEgyptian(last.innerText);
      }
    });
    obs.observe(document.body, {childList:true, subtree:true});

    loadChats();
    loadModels();
    attachCopyButtons();
  });
})();
</script>
"""

try:
    if "app = Flask" in src or "@app.route" in src:
        from flask import request as _f_req, jsonify as _f_json

        @app.route("/api/chats", methods=["GET"])
        def _d2_api_chats():
            return _f_json(_d2_load_chats())

        @app.route("/api/chats/new", methods=["POST"])
        def _d2_api_chats_new():
            d = _d2_load_chats()
            cid = f"chat_{int(_d2_time.time())}"
            title = (_f_req.get_json(silent=True) or {}).get("title") or f"محادثة {len(d['chats'])+1}"
            d["chats"].insert(0, {"id": cid, "title": title, "messages": []})
            d["active_id"] = cid
            _d2_save_chats(d)
            return _f_json(d)

        @app.route("/api/chats/switch", methods=["POST"])
        def _d2_api_chats_switch():
            d = _d2_load_chats()
            cid = (_f_req.get_json(silent=True) or {}).get("id")
            if any(c["id"] == cid for c in d["chats"]):
                d["active_id"] = cid
                _d2_save_chats(d)
            return _f_json(d)

        @app.route("/api/models", methods=["GET", "POST"])
        def _d2_api_models():
            cfg = _d2_load_cfg()
            if _f_req.method == "POST":
                body = _f_req.get_json(silent=True) or {}
                m = body.get("active_model")
                if m:
                    if m not in cfg["models"]:
                        cfg["models"].append(m)
                    cfg["active_model"] = m
                    _d2_save_cfg(cfg)
            return _f_json(cfg)

        @app.route("/api/github/status", methods=["GET"])
        def _d2_api_gh_status():
            try:
                out = _d2_sp.check_output(["git", "status", "-sb"], cwd=str(_D2_BASE), stderr=_d2_sp.STDOUT, text=True)
                return _f_json({"ok": True, "status": out.strip()})
            except Exception as e:
                return _f_json({"ok": False, "error": str(e)}), 200

        @app.after_request
        def _d2_inject(resp):
            try:
                if "text/html" in (resp.content_type or "") and resp.status_code == 200:
                    body = resp.get_data(as_text=True)
                    if "dooz-v2-style" not in body and "</body>" in body:
                        body = body.replace("</body>", _D2_HTML + "\\n</body>")
                        resp.set_data(body)
            except Exception:
                pass
            return resp
except Exception:
    pass
# === END DOOZ_UI_CHAT_PATCH_V2 ===
'''

p.write_text(src + "\n" + patch, encoding="utf-8")
print("APPLIED V2 OK")
