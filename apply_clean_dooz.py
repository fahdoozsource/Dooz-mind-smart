from pathlib import Path

p = Path("web_app.py")
src = p.read_text(encoding="utf-8")

start = "# === DOOZ_FULL_UI_V3 ==="
end = "# === END DOOZ_FULL_UI_V3 ==="
if start in src and end in src:
    src = src[:src.index(start)] + src[src.index(end) + len(end):]

snippet = r'''<style id="d3-style">
  #d3-bar{position:sticky;top:0;z-index:999;display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding:8px;background:#111520;border-bottom:1px solid #2b354d;direction:rtl}
  #d3-bar button,#d3-bar select{background:#1c2336;color:#fff;border:1px solid #3c4a6e;border-radius:8px;padding:6px 10px;font-size:12px;cursor:pointer}
  #d3-drawer{display:none;position:fixed;top:52px;right:8px;width:240px;max-height:60vh;overflow:auto;background:#10141f;border:1px solid #334155;border-radius:10px;padding:8px;z-index:1000;direction:rtl}
  .d3-chat-item{padding:7px 9px;border-radius:7px;margin-bottom:4px;cursor:pointer;font-size:12px;color:#e2e8f0}
  .d3-chat-item.active{background:#2563eb;color:#fff}
  textarea{min-height:160px !important;max-height:55vh !important;font-size:15px !important;line-height:1.6 !important;resize:vertical !important}
  .d3-copy{float:left;margin:4px;padding:3px 9px;font-size:11px;border-radius:6px;border:1px solid #475569;background:#0f172a;color:#f8fafc;cursor:pointer}
</style>
<div id="d3-bar">
  <button type="button" id="d3-chats-btn">المحادثات</button>
  <button type="button" id="d3-new-btn">+ جديدة</button>
  <select id="d3-model"></select>
  <button type="button" id="d3-tts">نطق مصري</button>
  <button type="button" id="d3-stt">مايك</button>
  <button type="button" id="d3-gh">GitHub</button>
  <span id="d3-info" style="font-size:12px;color:#93c5fd;"></span>
</div>
<div id="d3-drawer"></div>
<script id="d3-js">
(function(){
  let ttsOn = false, state = {active_id:null, chats:[]};
  const info = t => { const el = document.getElementById('d3-info'); if(el) el.textContent = t; };
  function grow(ta){ ta.style.height='auto'; ta.style.height=Math.min(ta.scrollHeight, window.innerHeight*0.55)+'px'; }
  function addCopy(){
    document.querySelectorAll('pre').forEach(pre=>{
      if(pre.dataset.d3c) return; pre.dataset.d3c='1';
      const b=document.createElement('button'); b.type='button'; b.className='d3-copy'; b.textContent='نسخ';
      b.onclick=async()=>{ const txt=(pre.querySelector('code')?.innerText)||pre.innerText; await navigator.clipboard.writeText(txt); b.textContent='تم'; setTimeout(()=>b.textContent='نسخ',1100); };
      pre.prepend(b);
    });
  }
  function speak(txt){
    if(!ttsOn || !('speechSynthesis' in window)) return;
    const clean=(txt||'').replace(/```[\s\S]*?```/g,' كود ').trim();
    if(!clean) return;
    speechSynthesis.cancel();
    const u=new SpeechSynthesisUtterance(clean.slice(0,500)); u.lang='ar-EG'; speechSynthesis.speak(u);
  }
  function drawList(){
    const d=document.getElementById('d3-drawer'); if(!d) return;
    d.innerHTML='<div style="font-weight:700;margin-bottom:6px;color:#fff;">المحادثات</div>';
    (state.chats||[]).forEach(c=>{
      const row=document.createElement('div');
      row.className='d3-chat-item'+(c.id===state.active_id?' active':'');
      row.textContent=c.title||c.id;
      row.onclick=async()=>{ await fetch('/api/chats/switch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:c.id})}); await loadChats(); d.style.display='none'; };
      d.appendChild(row);
    });
  }
  async function loadChats(){ try{ const r=await fetch('/api/chats'); if(r.ok){ state=await r.json(); drawList(); } }catch(e){} }
  async function loadModels(){
    try{
      const r=await fetch('/api/models'); if(!r.ok) return; const d=await r.json();
      const s=document.getElementById('d3-model'); s.innerHTML='';
      (d.models||[]).forEach(m=>{ const o=document.createElement('option'); o.value=m; o.textContent=m; if(m===d.active_model) o.selected=true; s.appendChild(o); });
      s.onchange=async()=>{ await fetch('/api/models',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({active_model:s.value})}); info('نموذج: '+s.value); };
    }catch(e){}
  }
  window.addEventListener('DOMContentLoaded', ()=>{
    const bar=document.getElementById('d3-bar'); if(bar && bar.parentElement!==document.body) document.body.prepend(bar);
    document.getElementById('d3-chats-btn').onclick=()=>{ const d=document.getElementById('d3-drawer'); d.style.display=d.style.display==='block'?'none':'block'; };
    document.getElementById('d3-new-btn').onclick=async()=>{ await fetch('/api/chats/new',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}); await loadChats(); info('محادثة جديدة محفوظة'); };
    document.getElementById('d3-tts').onclick=e=>{ ttsOn=!ttsOn; e.target.textContent=ttsOn?'نطق: شغال':'نطق مصري'; if(ttsOn) speak('تمام يا فهد'); };
    document.getElementById('d3-stt').onclick=()=>{
      const SR=window.SpeechRecognition||window.webkitSpeechRecognition; if(!SR){ info('المايك غير مدعوم'); return; }
      const r=new SR(); r.lang='ar-EG'; r.onresult=ev=>{ const ta=document.querySelector('textarea'); if(ta){ ta.value=(ta.value?ta.value+' ':'')+ev.results[0][0].transcript; grow(ta); ta.focus(); } }; r.start(); info('اسمعك...');
    };
    document.getElementById('d3-gh').onclick=async()=>{ const r=await fetch('/api/github/status'); const d=await r.json(); info(d.ok?'Git OK':'Git غير مربوط'); };
    document.addEventListener('input', e=>{ if(e.target && e.target.tagName==='TEXTAREA') grow(e.target); });
    const ta=document.querySelector('textarea'); if(ta) grow(ta);
    addCopy();
    new MutationObserver(()=>{ addCopy(); const m=document.querySelectorAll('.msg.bot,.message,.assistant'); const last=m[m.length-1]; if(last && !last.dataset.sp){ last.dataset.sp='1'; speak(last.innerText); } }).observe(document.body,{childList:true,subtree:true});
    loadChats(); loadModels();
  });
})();
</script>'''

block = f'''
# === DOOZ_FULL_UI_V3 ===
import json as _d3_json
import subprocess as _d3_sp
import time as _d3_time
from pathlib import Path as _D3Path

_D3_BASE = _D3Path.home() / "dooz_mind_smart"
_D3_CHATS = _D3_BASE / "chats_history.json"
_D3_CFG = _D3_BASE / "dooz_runtime_config.json"
_D3_SNIPPET = {snippet!r}

def _d3_load_chats():
    if not _D3_CHATS.exists():
        return {{"active_id": "c1", "chats": [{{"id": "c1", "title": "محادثة 1", "messages": []}}]}}
    try:
        d = _d3_json.loads(_D3_CHATS.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("chats"):
            return d
    except Exception:
        pass
    return {{"active_id": "c1", "chats": [{{"id": "c1", "title": "محادثة 1", "messages": []}}]}}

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
    return {{"active_model": models[0], "models": models}}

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
            cid = f"c_{{int(_d3_time.time())}}"
            title = (_r3.get_json(silent=True) or {{}}).get("title") or f"محادثة {{len(d['chats'])+1}}"
            d["chats"].insert(0, {{"id": cid, "title": title, "messages": []}})
            d["active_id"] = cid
            _d3_save_chats(d)
            return _j3(d)

        @app.route("/api/chats/switch", methods=["POST"])
        def _d3_chats_switch():
            d = _d3_load_chats()
            cid = (_r3.get_json(silent=True) or {{}}).get("id")
            if any(c["id"] == cid for c in d["chats"]):
                d["active_id"] = cid
                _d3_save_chats(d)
            return _j3(d)

        @app.route("/api/models", methods=["GET", "POST"])
        def _d3_models():
            cfg = _d3_load_cfg()
            if _r3.method == "POST":
                m = (_r3.get_json(silent=True) or {{}}).get("active_model")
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
                return _j3({{"ok": True, "status": out.strip()}})
            except Exception as e:
                return _j3({{"ok": False, "error": str(e)}}), 200

        @app.after_request
        def _d3_after(resp):
            try:
                if "text/html" in (resp.content_type or "") and resp.status_code == 200:
                    html = resp.get_data(as_text=True)
                    tag = "<" + "/body>"
                    if "d3-style" not in html and tag in html:
                        resp.set_data(html.replace(tag, _D3_SNIPPET + "\\n" + tag))
            except Exception:
                pass
            return resp
except Exception:
    pass
# === END DOOZ_FULL_UI_V3 ===
'''

p.write_text(src + "\n" + block, encoding="utf-8")
print("CLEAN_PATCH_OK")
