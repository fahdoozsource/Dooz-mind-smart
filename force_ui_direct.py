from pathlib import Path

p = Path("web_app.py")
src = p.read_text(encoding="utf-8", errors="replace")

# استبدال أي بلوك قديم للحقن
start_tag = "# === DOOZ_UI_PATCH_START ==="
if start_tag in src:
    src = src[:src.index(start_tag)]

ui_block = r'''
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
'''

p.write_text(src + "\n" + ui_block, encoding="utf-8")
print("DIRECT_UI_OK")
