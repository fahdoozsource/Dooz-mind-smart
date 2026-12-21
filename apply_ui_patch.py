from pathlib import Path
import re

p = Path("web_app.py")
src = p.read_text(encoding="utf-8", errors="replace")

marker = "# === DOOZ_UI_PATCH_START ==="
if marker in src:
    src = src[:src.index(marker)]

inject_html = r"""
<!-- DOOZ_UI_INJECT -->
<style id="dooz-ui-style">
  #dooz-bar{position:sticky;bottom:0;z-index:9999;background:#0f172a;border-top:1px solid #334155;padding:10px;display:flex;flex-direction:column;gap:8px;color:#e2e8f0;font-family:system-ui,-apple-system,sans-serif}
  #dooz-meta{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#94a3b8;gap:8px;flex-wrap:wrap}
  #dooz-input-row{display:flex;gap:8px;align-items:flex-end}
  #dooz-ta{flex:1;min-height:48px;max-height:240px;resize:none;overflow-y:auto;background:#1e293b;color:#f8fafc;border:1px solid #475569;border-radius:10px;padding:10px;font-size:15px;line-height:1.45}
  .dooz-btn{background:#2563eb;color:#fff;border:0;border-radius:10px;padding:10px 12px;font-size:13px;cursor:pointer;white-space:nowrap}
  .dooz-btn.sec{background:#334155}
  .dooz-copy{margin-inline-start:6px;background:#1e293b;color:#93c5fd;border:1px solid #3b82f6;border-radius:6px;padding:2px 8px;font-size:11px;cursor:pointer}
</style>
<div id="dooz-bar" dir="rtl">
  <div id="dooz-meta">
    <span id="dooz-gh">GitHub: فحص...</span>
    <span id="dooz-voice-status">صوت مصرى: جاهز</span>
  </div>
  <div id="dooz-input-row">
    <textarea id="dooz-ta" rows="1" placeholder="اكتب رسالتك هنا (يتمدد تلقائياً)..."></textarea>
    <button id="dooz-mic" class="dooz-btn sec" type="button">🎤</button>
    <button id="dooz-speak" class="dooz-btn sec" type="button">🔊</button>
    <button id="dooz-send" class="dooz-btn" type="button">إرسال</button>
  </div>
</div>
<script id="dooz-ui-script">
(function(){
  const ta = document.getElementById("dooz-ta");
  const micBtn = document.getElementById("dooz-mic");
  const speakBtn = document.getElementById("dooz-speak");
  const sendBtn = document.getElementById("dooz-send");
  const ghEl = document.getElementById("dooz-gh");
  const stEl = document.getElementById("dooz-voice-status");
  if(!ta) return;

  function resizeTA(){
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, 240) + "px";
  }
  ta.addEventListener("input", resizeTA);

  function addCopyButtons(){
    document.querySelectorAll("pre, .msg, .message, .assistant, article").forEach(el => {
      if(el.dataset.doozCopy) return;
      if(el.closest("#dooz-bar")) return;
      const txt = (el.innerText || "").trim();
      if(txt.length < 4) return;
      el.dataset.doozCopy = "1";
      const b = document.createElement("button");
      b.type = "button";
      b.className = "dooz-copy";
      b.textContent = "نسخ";
      b.onclick = () => {
        navigator.clipboard?.writeText(txt);
        b.textContent = "تم النسخ";
        setTimeout(()=> b.textContent = "نسخ", 1200);
      };
      el.appendChild(b);
    });
  }

  function speakAr(text){
    if(!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    const voices = window.speechSynthesis.getVoices() || [];
    u.voice = voices.find(v => /ar[-_]?EG/i.test(v.lang)) || voices.find(v => /^ar/i.test(v.lang)) || null;
    u.lang = "ar-EG";
    window.speechSynthesis.speak(u);
  }

  let recog = null, listening = false;
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if(SR){
    recog = new SR();
    recog.lang = "ar-EG";
    recog.interimResults = true;
    recog.onresult = (e) => {
      let t = "";
      for(let i = e.resultIndex; i < e.results.length; i++) t += e.results[i][0].transcript;
      ta.value = t;
      resizeTA();
    };
    recog.onend = () => { listening = false; stEl.textContent = "صوت مصرى: جاهز"; };
  }

  micBtn?.addEventListener("click", () => {
    if(!recog){ stEl.textContent = "STT غير مدعوم"; return; }
    if(!listening){ listening = true; stEl.textContent = "جاري الاستماع..."; recog.start(); }
    else { listening = false; recog.stop(); }
  });

  speakBtn?.addEventListener("click", () => {
    const msgs = [...document.querySelectorAll("pre, .msg, .message, .assistant, article")].filter(el => !el.closest("#dooz-bar"));
    const last = msgs.pop();
    if(last) speakAr(last.innerText.replace(/نسخ|تم النسخ/g, "").trim());
  });

  function syncToNativeInput(){
    const orig = document.querySelector("textarea:not(#dooz-ta), input[type=text]:not(#dooz-ta)");
    if(orig){
      orig.value = ta.value;
      orig.dispatchEvent(new Event("input", {bubbles:true}));
      orig.dispatchEvent(new Event("change", {bubbles:true}));
    }
  }

  sendBtn?.addEventListener("click", () => {
    syncToNativeInput();
    const btn = [...document.querySelectorAll("button")].find(b => !b.closest("#dooz-bar") && /إرسال|send/i.test(b.textContent||""));
    if(btn) btn.click();
    try{
      const hist = JSON.parse(localStorage.getItem("dooz_chats_v1") || "[]");
      hist.push({t: Date.now(), q: ta.value});
      localStorage.setItem("dooz_chats_v1", JSON.stringify(hist.slice(-100)));
    }catch(_){}
    ta.value = "";
    resizeTA();
  });

  fetch("/api/github/status").then(r => r.json()).then(d => {
    ghEl.textContent = "GitHub: " + (d.branch || d.status || "متصل");
  }).catch(() => { ghEl.textContent = "GitHub: غير متاح"; });

  new MutationObserver(addCopyButtons).observe(document.body, {childList:true, subtree:true});
  addCopyButtons();
})();
</script>
"""

patch_block = f"""
{marker}
_DOOZ_INJECT = {inject_html!r}

def _dooz_wrap_response(resp):
    try:
        ct = resp.headers.get("Content-Type", "")
        if "text/html" in ct and resp.status_code == 200:
            body = resp.get_data(as_text=True)
            if "DOOZ_UI_INJECT" not in body:
                if "</body>" in body:
                    body = body.replace("</body>", _DOOZ_INJECT + "</body>", 1)
                else:
                    body = body + _DOOZ_INJECT
                resp.set_data(body)
    except Exception:
        pass
    return resp

try:
    app.after_request(_dooz_wrap_response)
except Exception:
    pass
# === DOOZ_UI_PATCH_END ===
"""

src = src + "\n" + patch_block
p.write_text(src, encoding="utf-8")
print("PATCHED_OK")
