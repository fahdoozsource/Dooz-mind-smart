
from pathlib import Path as _Path
import router_memory as _rm
_rm.init_db()
_DIRECTIVE_PATH = _Path.home() / "dooz_mind_smart" / "system_directive.txt"
SYSTEM_INSTRUCTION = _DIRECTIVE_PATH.read_text(encoding="utf-8") if _DIRECTIVE_PATH.exists() else ""

from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import os
from google import genai
from google.genai import types

api_key = os.environ.get("GEMINI_API_KEY")
client = genai.Client(api_key=api_key) if api_key else None

MODEL_NAME = "gemini-3.5-flash-lite"

SYSTEM_INSTRUCTION = """أنت مساعد ذكي وتقني دقيق جداً باسم Dooz Mind Smart.
قواعد إلزامية:
1. اكتب بلغة عربية سليمة وواضحة وخالية تماماً من الأخطاء الإملائية أو الحروف العشوائية أو الرموز المكسورة.
2. افهم سياق المحادثة بالكامل قبل الرد، وحلل السؤال أو المشكلة خطوة بخطوة.
3. إذا كان السؤال يحتمل أكثر من تفسير، وضح التفسير الأدق أولاً ثم اذكر البدائل باختصار.
4. لا تخترع معلومات أو أوامر أو مسارات غير مؤكدة؛ إذا كان هناك نقص في المعطيات اذكره بوضوح.
5. اجعل التنسيق منظماً وسهل القراءة على شاشة الموبايل."""

conversation_history = []

HTML_PAGE = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover">
    <title>Dooz Mind Smart</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; }
        html, body {
            width: 100%;
            height: 100%;
            height: 100dvh;
            overflow: hidden;
            position: fixed;
            inset: 0;
            background-color: #0f172a;
            color: #f8fafc;
        }
        #app {
            display: flex;
            flex-direction: column;
            width: 100%;
            height: 100%;
            height: 100dvh;
        }
        header {
            flex-shrink: 0;
            background-color: #1e293b;
            padding: 12px 16px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid #334155;
        }
        .brand { font-weight: bold; font-size: 1.05rem; color: #38bdf8; }
        .reset-btn { background: #334155; color: #f8fafc; border: none; padding: 6px 12px; border-radius: 10px; font-size: 0.82rem; cursor: pointer; }
        #chat-box {
            flex: 1;
            overflow-y: auto;
            -webkit-overflow-scrolling: touch;
            padding: 14px;
            display: flex;
            flex-direction: column;
            gap: 10px;
        }
        .msg { max-width: 88%; padding: 11px 15px; border-radius: 14px; line-height: 1.6; font-size: 0.94rem; white-space: pre-wrap; word-wrap: break-word; }
        .user { align-self: flex-start; background-color: #0284c7; color: #fff; border-bottom-right-radius: 4px; }
        .bot { align-self: flex-end; background-color: #1e293b; color: #e2e8f0; border: 1px solid #334155; border-bottom-left-radius: 4px; }
        #input-area {
            flex-shrink: 0;
            background-color: #1e293b;
            padding: 10px 12px calc(12px + env(safe-area-inset-bottom));
            display: flex;
            gap: 8px;
            border-top: 1px solid #334155;
        }
        input { flex: 1; padding: 11px 14px; border-radius: 22px; border: 1px solid #334155; background-color: #0f172a; color: #fff; font-size: 0.98rem; outline: none; }
        input:focus { border-color: #38bdf8; }
        button#send-btn { background-color: #38bdf8; color: #0f172a; border: none; padding: 0 20px; border-radius: 22px; font-weight: bold; font-size: 0.95rem; cursor: pointer; }
        button:disabled { background-color: #475569; color: #94a3b8; }
    </style>
</head>
<body>
    <div id="app">
        <header>
            <div class="brand">⚡ Dooz Mind Smart</div>
            <button class="reset-btn" onclick="resetChat()">محادثة جديدة</button>
        </header>
        <div id="chat-box">
            <div class="msg bot">أهلاً يا فهد! تم تفعيل وضع الدقة والتحليل وحفظ السياق. اكتب سؤالك أو مهمتك.</div>
        </div>
        <div id="input-area">
            <input type="text" id="prompt" placeholder="اكتب رسالتك هنا..." autocomplete="off">
            <button id="send-btn" onclick="sendMessage()">إرسال</button>
        </div>
    </div>

    <script>
        const chatBox = document.getElementById('chat-box');
        const promptInput = document.getElementById('prompt');
        const sendBtn = document.getElementById('send-btn');

        function addMessage(text, sender) {
            const div = document.createElement('div');
            div.className = 'msg ' + sender;
            div.textContent = text;
            chatBox.appendChild(div);
            chatBox.scrollTop = chatBox.scrollHeight;
            return div;
        }

        async function resetChat() {
            await fetch('/reset', { method: 'POST' });
            chatBox.innerHTML = '<div class="msg bot">تم بدء محادثة جديدة ومسح السياق السابق.</div>';
        }

        async function sendMessage() {
            const text = promptInput.value.trim();
            if (!text) return;
            addMessage(text, 'user');
            promptInput.value = '';
            sendBtn.disabled = true;
            const loadingMsg = addMessage('جاري التحليل والمراجعة...', 'bot');

            try {
                const res = await fetch('/chat', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ prompt: text })
                });
                const data = await res.json();
                loadingMsg.textContent = data.reply || data.error || 'حصل خطأ غير متوقع.';
            } catch (e) {
                loadingMsg.textContent = 'في مشكلة في الاتصال بالسيرفر.';
            }
            sendBtn.disabled = false;
            chatBox.scrollTop = chatBox.scrollHeight;
        }

        promptInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter') sendMessage();
        });
    </script>
</body>
</html>
"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(HTML_PAGE.encode('utf-8'))

    def do_POST(self):
        if self.path == '/reset':
            conversation_history.clear()
            self.send_response(200)
            self.send_header('Content-type', 'application/json; charset=utf-8')
            self.end_headers()
            self.wfile.write(json.dumps({'ok': True}).encode('utf-8'))
            return

        if self.path == '/chat':
            length = int(self.headers.get('Content-Length', 0))
            body = json.loads(self.rfile.read(length).decode('utf-8'))
            prompt = (body.get('prompt') or '').strip()

            self.send_response(200)
            self.send_header('Content-type', 'application/json; charset=utf-8')
            self.end_headers()

            if not client:
                self.wfile.write(json.dumps({'error': 'مفتاح GEMINI_API_KEY غير مضبوط في البيئة.'}).encode('utf-8'))
                return

            if not prompt:
                self.wfile.write(json.dumps({'error': 'الرسالة فارغة.'}).encode('utf-8'))
                return

            conversation_history.append(
                types.Content(role="user", parts=[types.Part.from_text(text=prompt)])
            )

            try:
                config = types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0.2,
                )
                response = client.models.generate_content(
                    model=MODEL_NAME,
                    contents=conversation_history,
                    config=config,
                )
                reply_text = response.text or ""
                conversation_history.append(
                    types.Content(role="model", parts=[types.Part.from_text(text=reply_text)])
                )
                self.wfile.write(json.dumps({'reply': reply_text}).encode('utf-8'))
            except Exception as e:
                conversation_history.pop()
                self.wfile.write(json.dumps({'error': f'خطأ: {str(e)}'}).encode('utf-8'))

if __name__ == '__main__':
    port = 8080
    print(f"\n✅ السيرفر شغال على http://127.0.0.1:{port}\n")
    HTTPServer(('0.0.0.0', port), Handler).serve_forever()


def _mind_health_payload():
    import sqlite3
    from pathlib import Path
    db = Path.home() / "dooz_mind_smart" / "memory" / "mind_memory.sqlite3"
    if not db.exists():
        return {"status": "no_db", "lessons": 0, "cache_entries": 0}
    with sqlite3.connect(db) as c:
        lessons = c.execute("SELECT COUNT(*) FROM memory").fetchone()[0]
        cache_n = c.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
    return {"status": "ok", "lessons": lessons, "cache_entries": cache_n}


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
      setStatus(d.ok ? ('Git: ' + (d.status || 'OK').split('\n')[0]) : 'Git غير مربوط');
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
                        body = body.replace("</body>", _D2_HTML + "\n</body>")
                        resp.set_data(body)
            except Exception:
                pass
            return resp
except Exception:
    pass
# === END DOOZ_UI_CHAT_PATCH_V2 ===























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




# === DOOZ_UI_PATCH_START ===
_DOOZ_BAR = """
<!-- DOOZ_UI_INJECT -->
<style id="dooz-ui-style">
  #dooz-bar{position:fixed;left:0;right:0;bottom:0;z-index:2147483647;background:#0f172a;border-top:2px solid #38bdf8;padding:10px;display:flex;flex-direction:column;gap:8px;color:#f8fafc;font-family:system-ui,-apple-system,sans-serif}
  #dooz-meta{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#94a3b8;gap:8px;flex-wrap:wrap}
  #dooz-row{display:flex;gap:8px;align-items:flex-end}
  #dooz-ta{flex:1;min-height:54px;max-height:260px;resize:none;overflow-y:auto;background:#1e293b;color:#fff;border:1px solid #475569;border-radius:10px;padding:10px;font-size:15px;line-height:1.45}
  .dooz-b{background:#2563eb;color:#fff;border:0;border-radius:10px;padding:10px 12px;font-size:13px;cursor:pointer}
  .dooz-b.s{background:#334155}
  .dooz-cp{margin-inline-start:6px;background:#1e293b;color:#93c5fd;border:1px solid #3b82f6;border-radius:6px;padding:2px 8px;font-size:11px;cursor:pointer}
</style>
<div id="dooz-bar" dir="rtl">
  <div id="dooz-meta">
    <span id="dooz-gh">GitHub: فحص...</span>
    <span id="dooz-st">صوت مصري: جاهز</span>
  </div>
  <div id="dooz-row">
    <textarea id="dooz-ta" rows="2" placeholder="اكتب رسالتك هنا (يتمدد تلقائياً)..."></textarea>
    <button id="dooz-mic" class="dooz-b s" type="button">🎤</button>
    <button id="dooz-spk" class="dooz-b s" type="button">🔊</button>
    <button id="dooz-snd" class="dooz-b" type="button">إرسال</button>
  </div>
</div>
<script id="dooz-ui-js">
(function(){
  const ta = document.getElementById("dooz-ta");
  const st = document.getElementById("dooz-st");
  const gh = document.getElementById("dooz-gh");
  if(!ta) return;
  const fit = () => { ta.style.height="auto"; ta.style.height=Math.min(ta.scrollHeight,260)+"px"; };
  ta.addEventListener("input", fit);
  document.body.style.paddingBottom = "150px";

  const addCopy = () => {
    document.querySelectorAll("pre,article,.msg,.message,.assistant").forEach(el=>{
      if(el.closest("#dooz-bar") || el.dataset.cp) return;
      const t = (el.innerText||"").trim();
      if(t.length < 4) return;
      el.dataset.cp = "1";
      const b = document.createElement("button");
      b.type="button"; b.className="dooz-cp"; b.textContent="نسخ";
      b.onclick=()=>{ navigator.clipboard?.writeText(t); b.textContent="تم النسخ"; setTimeout(()=>b.textContent="نسخ",1200); };
      el.appendChild(b);
    });
  };
  new MutationObserver(addCopy).observe(document.body,{childList:true,subtree:true});
  addCopy();

  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec=null, on=false;
  if(SR){
    rec=new SR(); rec.lang="ar-EG"; rec.interimResults=true;
    rec.onresult=e=>{ let s=""; for(let i=e.resultIndex;i<e.results.length;i++) s+=e.results[i][0].transcript; ta.value=s; fit(); };
    rec.onend=()=>{ on=false; st.textContent="صوت مصري: جاهز"; };
  }
  document.getElementById("dooz-mic")?.addEventListener("click",()=>{
    if(!rec){ st.textContent="STT غير مدعوم"; return; }
    if(!on){ on=true; st.textContent="جاري الاستماع..."; rec.start(); } else { on=false; rec.stop(); }
  });
  document.getElementById("dooz-spk")?.addEventListener("click",()=>{
    if(!("speechSynthesis" in window)) return;
    const ms=[...document.querySelectorAll("pre,article,.msg,.message,.assistant")].filter(e=>!e.closest("#dooz-bar"));
    const last=ms.pop(); if(!last) return;
    window.speechSynthesis.cancel();
    const u=new SpeechSynthesisUtterance(last.innerText.replace(/نسخ|تم النسخ/g,"").trim());
    const vs=window.speechSynthesis.getVoices()||[];
    u.voice=vs.find(v=>/ar[-_]?EG/i.test(v.lang))||vs.find(v=>/^ar/i.test(v.lang))||null;
    u.lang="ar-EG"; window.speechSynthesis.speak(u);
  });
  document.getElementById("dooz-snd")?.addEventListener("click",()=>{
    const orig=document.querySelector("textarea:not(#dooz-ta),input[type=text]:not(#dooz-ta)");
    if(orig){ orig.value=ta.value; orig.dispatchEvent(new Event("input",{bubbles:true})); orig.dispatchEvent(new Event("change",{bubbles:true})); }
    const btn=[...document.querySelectorAll("button")].find(b=>!b.closest("#dooz-bar")&&/إرسال|send/i.test(b.textContent||""));
    if(btn) btn.click();
    try{
      const h=JSON.parse(localStorage.getItem("dooz_chats_v1")||"[]");
      h.push({t:Date.now(),q:ta.value}); localStorage.setItem("dooz_chats_v1",JSON.stringify(h.slice(-100)));
    }catch(_){}
    ta.value=""; fit();
  });
  fetch("/api/github/status").then(r=>r.json()).then(d=>{ gh.textContent="GitHub: "+(d.branch||d.status||"متصل"); }).catch(()=>{ gh.textContent="GitHub: غير متاح"; });
})();
</script>
"""

def _dooz_after(resp):
    try:
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
        ct = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in ct and resp.status_code == 200:
            body = resp.get_data(as_text=True)
            if "DOOZ_UI_INJECT" not in body:
                if "</body>" in body:
                    body = body.replace("</body>", _DOOZ_BAR + "</body>", 1)
                else:
                    body = body + _DOOZ_BAR
                resp.set_data(body)
    except Exception:
        pass
    return resp

try:
    app.after_request(_dooz_after)
except Exception:
    pass
# === DOOZ_UI_PATCH_END ===
