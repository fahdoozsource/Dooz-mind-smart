/* ZiMiL — Full-body SVG companion CHARACTER (Record 31) + journey strip + proposal card */
(function () {
  if (window.__zimilAvatarLoaded) return;
  window.__zimilAvatarLoaded = true;

  const BRAND_KEY = 'zimil_brand_alias';
  const STATES = {
    idle:      { label: 'جاهز معاك',      step: 0 },
    listening: { label: 'بيسمعك...',      step: 1 },
    thinking:  { label: 'بيفكّر ويحلّل...', step: 2 },
    searching: { label: 'بيبحث ويفحص...',  step: 2 },
    reviewing: { label: 'بيراجع الدقة...', step: 3 },
    writing:   { label: 'بيكتبلك الرد...', step: 4 },
    speaking:  { label: 'بيتكلم معاك...',  step: 4 },
    done:      { label: 'تمت المراجعة ✓',  step: 5 },
    unsure:    { label: 'مش متأكد — بدوّر على مصدر...', step: 0 },
  };

  function getBrand() {
    try { return localStorage.getItem(BRAND_KEY) || ''; } catch (_) { return ''; }
  }
  // Record 38: formal assistant names are chosen once (first use, server-
  // stored, final) and must read identically everywhere; «زميلك» stays a
  // device-local nickname on top of the formal name.
  const FORMAL_NAMES = ['ZiMiL', 'ZiMiLK DoOoZ'];
  function applyBrand(choice) {
    const isZamilek = choice === 'زميلك';
    const label = isZamilek ? 'زميلك' : (FORMAL_NAMES.includes(choice) ? choice : 'ZiMiL');
    try { localStorage.setItem(BRAND_KEY, label); } catch (_) {}
    document.title = isZamilek ? 'زميلك — مساعدك الذكي' : ('ZiMiL — ' + label);
    const bn = document.querySelector('.brand-name');
    if (bn) bn.textContent = isZamilek ? 'زميلك • مساعدك الشخصي' : (label + ' • مساعدك الذكي');
    const cap = document.getElementById('za-brand-cap');
    if (cap) cap.textContent = label;
    const banner = document.getElementById('za-alias-banner');
    if (banner) banner.style.display = 'none';
  }

  // Record 38: pull the server-side formal name into the stage caption so
  // it updates identically everywhere (the final name beats a nickname).
  async function syncNameFromServer() {
    try {
      const res = await fetch('/api/auth/status');
      if (!res.ok) return;
      const d = await res.json();
      const nm = d && d.user && d.user.assistant_name;
      if (nm === 'ZiMiLK DoOoZ') applyBrand(nm);
      else if (nm === 'ZiMiL' && !getBrand()) applyBrand('ZiMiL');
    } catch (_) {}
  }

  function injectStage() {
    const chatBox = document.getElementById('chat-box');
    if (!chatBox || document.getElementById('zimil-stage')) return;

    // Record 40: the big stage is NO LONGER created on page load — the chat
    // gets the full height and the assistant lives in the small floating
    // ball (see the NOVA-40 block below). The classic stage builder is kept
    // intact below and can be re-enabled from the hub (classic toggle).
    if (!window.__zimilWantClassicStage) return;

    const stage = document.createElement('section');
    stage.id = 'zimil-stage';
    stage.className = 'za-stage state-idle';
    stage.setAttribute('aria-label', 'مجسم زميل التفاعلي');
    stage.innerHTML = `
      <div class="za-top-row">
        <span class="za-cap"><strong id="za-brand-cap">ZiMiL</strong> • <span id="za-state-lbl">جاهز معاك</span></span>
        <div class="za-ctrl">
          <span class="za-themes" title="لون المجسم على جهازك">
            <button type="button" class="za-dot" data-theme="blue" style="background:#339ec9;" aria-label="أزرق"></button>
            <button type="button" class="za-dot" data-theme="emerald" style="background:#2ecc71;" aria-label="زمردي"></button>
            <button type="button" class="za-dot" data-theme="violet" style="background:#a855f7;" aria-label="بنفسجي"></button>
            <button type="button" class="za-dot" data-theme="amber" style="background:#f39c12;" aria-label="كهرماني"></button>
          </span>
          <button type="button" id="za-rename-btn" title="تغيير الاسم على جهازك">الاسم</button>
          <button type="button" id="za-toggle-btn" title="تصغير أو إظهار المجسم">تصغير</button>
        </div>
      </div>
      <div id="za-alias-banner" class="za-alias-banner" style="display:none;">
        <span>تحب تسمّي المساعد على جهازك فقط:</span>
        <button type="button" data-alias="زميلك" class="za-pill-ok">«زميلك»</button>
        <button type="button" data-alias="ZiMiL" class="za-pill-sec">ZiMiL</button>
      </div>
      <div class="za-body-wrap" id="za-body-wrap">
        <div class="zhc-char" role="img" aria-label="مجسم زميل">
          <span class="zhc-qm" aria-hidden="true">؟</span>
          <svg viewBox="0 0 120 152" aria-hidden="true">
            <rect class="zhc-leg" x="45" y="118" width="12" height="22" rx="5"></rect>
            <rect class="zhc-leg" x="63" y="118" width="12" height="22" rx="5"></rect>
            <ellipse class="zhc-shoe" cx="50" cy="142" rx="9" ry="4"></ellipse>
            <ellipse class="zhc-shoe" cx="70" cy="142" rx="9" ry="4"></ellipse>
            <g class="zhc-arm-l-g">
              <rect class="zhc-arm-l-in" x="24" y="72" width="12" height="34" rx="6"></rect>
              <circle class="zhc-hand" cx="30" cy="108" r="6"></circle>
            </g>
            <rect class="zhc-tablet" x="12" y="94" width="22" height="15" rx="3"></rect>
            <g class="zhc-arm-r-g">
              <rect class="zhc-arm-r-in" x="84" y="72" width="12" height="34" rx="6"></rect>
              <circle class="zhc-hand" cx="90" cy="108" r="6"></circle>
            </g>
            <g class="zhc-mag">
              <circle class="zhc-magc" cx="100" cy="82" r="10"></circle>
              <line class="zhc-magh" x1="107" y1="89" x2="114" y2="97"></line>
            </g>
            <rect class="zhc-body-i" x="36" y="66" width="48" height="56" rx="14"></rect>
            <rect class="zhc-belly" x="46" y="80" width="28" height="34" rx="10"></rect>
            <rect class="zhc-belt" x="36" y="113" width="48" height="5"></rect>
            <circle class="zhc-core" cx="60" cy="92" r="4"></circle>
            <g class="zhc-head">
              <path class="zhc-band" d="M36 38 A25 25 0 0 1 84 38"></path>
              <rect class="zhc-ear" x="32" y="40" width="6" height="12" rx="3"></rect>
              <rect class="zhc-ear" x="82" y="40" width="6" height="12" rx="3"></rect>
              <circle class="zhc-face" cx="60" cy="42" r="24"></circle>
              <path class="zhc-hair" d="M37 38 a23 23 0 0 1 46 0 z"></path>
              <rect class="zhc-brow" x="45" y="35" width="9" height="2.4" rx="1.2"></rect>
              <rect class="zhc-brow" x="66" y="35" width="9" height="2.4" rx="1.2"></rect>
              <ellipse class="zhc-eye-w" cx="50" cy="44" rx="5.5" ry="6.5"></ellipse>
              <ellipse class="zhc-eye-w" cx="70" cy="44" rx="5.5" ry="6.5"></ellipse>
              <circle class="zhc-pupil" cx="50" cy="45" r="2.6"></circle>
              <circle class="zhc-pupil" cx="70" cy="45" r="2.6"></circle>
              <path class="zhc-nose" d="M60 47 q2 4 0 6" fill="none" stroke="rgba(10,40,60,.2)" stroke-width="1.4" stroke-linecap="round"></path>
              <ellipse class="zhc-cheek" cx="44" cy="53" rx="3" ry="1.8"></ellipse>
              <ellipse class="zhc-cheek" cx="76" cy="53" rx="3" ry="1.8"></ellipse>
              <path class="zhc-mouth za-mouth" d="M54 57 q6 4 12 0"></path>
              <path class="zhc-micb" d="M86 52 q7 9 -1 13"></path>
              <circle class="zhc-micc" cx="84" cy="66" r="2.6"></circle>
            </g>
            <circle class="zhc-dot zhc-d1" cx="90" cy="14" r="3"></circle>
            <circle class="zhc-dot zhc-d2" cx="99" cy="7" r="2.2"></circle>
            <circle class="zhc-dot zhc-d3" cx="106" cy="15" r="1.6"></circle>
            <g class="zhc-check">
              <circle cx="97" cy="30" r="8" fill="#22c55e"></circle>
              <path d="M93.5 30.5 l2.5 2.5 l4.5 -5" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"></path>
            </g>
          </svg>
        </div>
        <div class="za-side-info">
          <div class="za-journey" id="za-journey">
            <span data-s="1">① فهم</span><i>←</i>
            <span data-s="2">② فكّر</span><i>←</i>
            <span data-s="3">③ راجع</span><i>←</i>
            <span data-s="4">④ نفّذ</span><i>←</i>
            <span data-s="5">✓ تم</span>
          </div>
          <div id="za-proposal" class="za-proposal" style="display:none;"></div>
        </div>
      </div>
    `;

    chatBox.parentNode.insertBefore(stage, chatBox);

    // Toggle collapse
    const tog = document.getElementById('za-toggle-btn');
    const wrap = document.getElementById('za-body-wrap');
    tog.onclick = () => {
      const closed = wrap.style.display === 'none';
      wrap.style.display = closed ? 'flex' : 'none';
      tog.textContent = closed ? 'تصغير' : 'إظهار';
    };

    // Optional personal alias («زميلك»)
    const saved = getBrand();
    if (saved) {
      applyBrand(saved);
    } else {
      document.getElementById('za-alias-banner').style.display = 'flex';
    }
    document.getElementById('za-rename-btn').onclick = () => {
      const b = document.getElementById('za-alias-banner');
      b.style.display = b.style.display === 'none' ? 'flex' : 'none';
    };
    stage.querySelectorAll('[data-alias]').forEach((btn) => {
      btn.onclick = async () => {
        applyBrand(btn.dataset.alias);
        // Record 38: a formal-name pick is saved server-side too, so the
        // same name shows identically on every device/surface.
        if (btn.dataset.alias === 'ZiMiL') {
          try {
            await fetch('/api/auth/assistant-name', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ name: 'ZiMiL' }),
            });
          } catch (_) {}
          syncNameFromServer();
        }
      };
    });
    // Auto-enable lightweight mode on low-RAM Android devices (<= 2GB RAM) to save battery & CPU
    if ((navigator.deviceMemory && navigator.deviceMemory <= 3) || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4)) {
      stage.classList.add('za-lite');
    }
    stage.querySelectorAll('[data-theme]').forEach((btn) => {
      btn.onclick = () => setTheme(btn.dataset.theme);
    });
  }

  function setState(st) {
    const stage = document.getElementById('zimil-stage');
    if (!stage) return;
    const key = STATES[st] ? st : 'idle';
    stage.className = 'za-stage state-' + key;
    const lbl = document.getElementById('za-state-lbl');
    if (lbl) lbl.textContent = STATES[key].label;
    const curStep = STATES[key].step;
    stage.querySelectorAll('#za-journey span').forEach((sp) => {
      const n = Number(sp.dataset.s || 0);
      sp.classList.toggle('done', curStep > 0 && n < curStep);
      sp.classList.toggle('active', curStep > 0 && n === curStep);
    });
  }

  // Smart 3-Option Proposal Card ONLY for big/open-ended tasks (never annoys simple Qs)
  const BIG_TASK_RE = /(ابني|صمم|اعمل لي|خطة|مشروع|تطبيق|موقع|تطوير|تعديل كبير|حملة|بحث شامل|تسويق|محتوى|استراتيجية|refactor|build|design|plan|create)/i;
  function maybeShowProposal(promptText) {
    const box = document.getElementById('za-proposal');
    const inp = document.getElementById('prompt');
    if (!box || !promptText || promptText.length < 16 || !BIG_TASK_RE.test(promptText)) {
      if (box) box.style.display = 'none';
      return;
    }
    box.style.display = 'block';
    box.innerHTML = `
      <div class="za-prop-h">فهمت هدفك — اختار مسار التنفيذ:</div>
      <div class="za-prop-row">
        <button type="button" data-mode="سريع ⚡">سريع (أقل كوتا)</button>
        <button type="button" data-mode="متوازن ⭐" class="rec">متوازن ⭐</button>
        <button type="button" data-mode="شامل 🚀">شامل ودقيق</button>
        <button type="button" data-close="1" class="za-prop-x">✕</button>
      </div>
    `;
    box.querySelectorAll('button').forEach((b) => {
      b.onclick = () => {
        if (b.dataset.close) { box.style.display = 'none'; return; }
        if (inp) {
          inp.value = `نفّذ الطلب بوضع (${b.dataset.mode}): ${promptText}`;
          inp.dispatchEvent(new Event('input'));
          inp.focus();
        }
        box.style.display = 'none';
      };
    });
  }

  // Auto-wire to UI actions cleanly without touching core chat logic
  function hookEvents() {
    const sendBtn = document.getElementById('send-btn');
    const promptInp = document.getElementById('prompt');
    if (sendBtn && !sendBtn.dataset.zaHooked) {
      sendBtn.dataset.zaHooked = '1';
      sendBtn.addEventListener('click', () => {
        const txt = (promptInp ? promptInp.value : '').trim();
        maybeShowProposal(txt);
        setState('thinking');
        setTimeout(() => { if (document.getElementById('zimil-stage')?.classList.contains('state-thinking')) setState('reviewing'); }, 900);
        setTimeout(() => { if (document.getElementById('zimil-stage')?.classList.contains('state-reviewing')) setState('writing'); }, 1800);
        setTimeout(() => { setState('done'); setTimeout(() => setState('idle'), 2000); }, 4200);
      });
    }
    // Sync speaking state + lightweight Web Audio Analyser lip-sync (runs ONLY while audio plays)
    let audioCtx = null, rafId = 0, srcMap = new WeakMap();
    function stopMeter() {
      if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
      const mouth = document.querySelector('#zimil-stage .za-mouth');
      if (mouth) mouth.style.transform = '';
    }
    function startMeter(el) {
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return;
        if (!audioCtx) audioCtx = new AC();
        let node = srcMap.get(el);
        if (!node) {
          const src = audioCtx.createMediaElementSource(el);
          const analyser = audioCtx.createAnalyser();
          analyser.fftSize = 64;
          src.connect(analyser);
          analyser.connect(audioCtx.destination);
          node = { analyser, buf: new Uint8Array(analyser.frequencyBinCount) };
          srcMap.set(el, node);
        }
        const mouth = document.querySelector('#zimil-stage .za-mouth');
        const tick = () => {
          if (el.paused || el.ended) { stopMeter(); return; }
          node.analyser.getByteFrequencyData(node.buf);
          let sum = 0;
          for (let i = 0; i < node.buf.length; i++) sum += node.buf[i];
          const amp = Math.min(1, sum / (node.buf.length * 140));
          if (mouth) mouth.style.transform = `scaleY(${(0.8 + amp * 1.4).toFixed(2)})`;
          rafId = requestAnimationFrame(tick);
        };
        rafId = requestAnimationFrame(tick);
      } catch (_err) { /* graceful fallback to CSS animation on cross-origin audio */ }
    }
    document.addEventListener('play', (ev) => {
      if (ev.target && ev.target.tagName === 'AUDIO') { setState('speaking'); startMeter(ev.target); }
    }, true);
    document.addEventListener('ended', (ev) => {
      if (ev.target && ev.target.tagName === 'AUDIO') { stopMeter(); setState('idle'); }
    }, true);
    document.addEventListener('pause', (ev) => {
      if (ev.target && ev.target.tagName === 'AUDIO') { stopMeter(); setState('idle'); }
    }, true);
  }

  // Optional device-local avatar accent theme (blue | emerald | violet | amber)
  const THEMES = { blue: '#339ec9', emerald: '#2ecc71', violet: '#a855f7', amber: '#f39c12' };
  function setTheme(name) {
    const col = THEMES[name] || THEMES.blue;
    try { localStorage.setItem('zimil_avatar_theme', name in THEMES ? name : 'blue'); } catch (_e) {}
    const stage = document.getElementById('zimil-stage');
    if (stage) stage.style.setProperty('--za-accent', col);
  }

  // Live SSE streaming helper driving avatar animations step-by-step (v2.4.2)
  async function streamWithAvatar(message, { onDelta, onEval, onDone, onError } = {}) {
    setState('thinking');
    try {
      const resp = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message }),
      });
      if (!resp.ok || !resp.body) throw new Error('stream HTTP ' + resp.status);
      const reader = resp.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const parts = buf.split('\n\n');
        buf = parts.pop() || '';
        for (const blk of parts) {
          const evMatch = blk.match(/^event:\s*(\S+)/m);
          const dataMatch = blk.match(/^data:\s*(.+)$/m);
          if (!evMatch || !dataMatch) continue;
          const ev = evMatch[1], payload = JSON.parse(dataMatch[1]);
          if (ev === 'stage' && payload.state) setState(payload.state);
          if (ev === 'delta' && onDelta) onDelta(payload.text || '');
          if (ev === 'eval' && onEval) onEval(payload);
          if (ev === 'done') { setState('done'); setTimeout(() => setState('idle'), 2000); if (onDone) onDone(payload); }
          if (ev === 'error' && onError) onError(payload.error || 'error');
        }
      }
    } catch (err) {
      setState('idle');
      if (onError) onError(String(err));
    }
  }

  window.ZimilAvatar = { setState, applyBrand, maybeShowProposal, setTheme, streamWithAvatar };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      injectStage(); hookEvents();
      try { const th = localStorage.getItem('zimil_avatar_theme'); if (th) setTheme(th); } catch (_e) {}
    });
  } else {
    injectStage();
    hookEvents();
    try { const th = localStorage.getItem('zimil_avatar_theme'); if (th) setTheme(th); } catch (_e) {}
  }
})();

/* NOVA-START */
/* ===== ZiMiL Nova character + hub (Record 38; lives inside the existing
   stage when present so journey/proposal/rename/themes keep working) ===== */
;(()=>{const init=()=>{const $=i=>document.getElementById(i),chat=$('chat-box');if(!chat||$('nv-hero'))return;
const hero=document.createElement('div');hero.id='nv-hero';hero.dataset.s='idle';hero.setAttribute('aria-hidden','true');
hero.innerHTML='<svg viewBox="0 0 200 270"><g class="all"><g class="lL" data-p="leg"><path d="M82 190v54" stroke="#1e3a8a" stroke-width="18" stroke-linecap="round"/><ellipse cx="78" cy="254" rx="18" ry="10" fill="#f59e0b"/></g><g class="lR" data-p="leg"><path d="M118 190v54" stroke="#1e3a8a" stroke-width="18" stroke-linecap="round"/><ellipse cx="122" cy="254" rx="18" ry="10" fill="#f59e0b"/></g><path data-p="body" d="M66 138q34-16 68 0l6 56q-40 18-80 0Z" fill="#0ea5e9"/><path d="M88 134l12 20 12-20" fill="#e0f2fe"/><g class="aL" data-p="arm"><path d="M70 142L46 188" stroke="#0284c7" stroke-width="15" stroke-linecap="round"/><circle cx="44" cy="193" r="10" fill="#e9b48c"/></g><g class="aR" data-p="arm"><path d="M130 142l24 46" stroke="#0284c7" stroke-width="15" stroke-linecap="round"/><circle cx="156" cy="193" r="10" fill="#e9b48c"/></g><g class="head"><circle class="p ear" data-p="ear" cx="48" cy="84" r="13" fill="#e9b48c"/><circle class="p ear" data-p="ear" cx="152" cy="84" r="13" fill="#e9b48c"/><ellipse cx="100" cy="80" rx="52" ry="56" fill="#f2c29b"/><path class="p hair" data-p="hair" d="M46 76C36 30 78 8 112 20q14-18 34-10-14 6-11 18 30 18 19 54-8-30-28-38-30 20-70 12-8 8-10 20Z" fill="#14213d"/><path class="p brL" d="M66 63q11-7 23-1" stroke="#14213d" stroke-width="5" fill="none" stroke-linecap="round"/><path class="p brR" d="M111 62q12-6 23 1" stroke="#14213d" stroke-width="5" fill="none" stroke-linecap="round"/><g class="eye" data-p="eye"><ellipse cx="78" cy="80" rx="12" ry="11" fill="#fff"/><g class="pu"><circle cx="78" cy="80" r="6.5" fill="#0369a1"/><circle cx="80" cy="77" r="2" fill="#fff"/></g></g><g class="eye" data-p="eye"><ellipse cx="122" cy="80" rx="12" ry="11" fill="#fff"/><g class="pu"><circle cx="122" cy="80" r="6.5" fill="#0369a1"/><circle cx="124" cy="77" r="2" fill="#fff"/></g></g><path class="p" data-p="nose" d="M100 88q-9 15 3 15" stroke="#c98d66" stroke-width="3.5" fill="none" stroke-linecap="round"/><ellipse id="nv-m" data-p="mouth" cx="100" cy="116" rx="13" ry="2.5" fill="#7f1d2d"/></g></g></svg>';
/* Record 40 orb avatar: a small FLOATING transparent ball over the chat.
   The five workflow steps orbit the ball as pills — فهم ① فكّر ② راجع ③
   نفّذ ④ تم ✓ — each step has its own calm color; the ACTIVE step lights
   up, grows and pulses; the assistant's name sits above the ball. */
hero.id='nv-orb';
hero.innerHTML='<div class="nv-name" id="nv-name-bar">ZiMiL</div>'+hero.innerHTML+
  '<span class="nv-step s1" data-step="1">① فهم</span>'+
  '<span class="nv-step s2" data-step="2">② فكّر</span>'+
  '<span class="nv-step s3" data-step="3">③ بحث وتحليل</span>'+
  '<span class="nv-step s4" data-step="4">④ راجع</span>'+
  '<span class="nv-step s5" data-step="5">⑤ نفّذ</span>'+
  '<span class="nv-step s6" data-step="6">✓ تمّت كل حاجة</span>';
document.body.appendChild(hero);
const orbitState=()=>{const st=hero.dataset.s;
  // Record 41: six owner-named steps — فهم ① فكّر ② بحث وتحليل ③ راجع ④
  // نفّذ ⑤ تمّت كل حاجة ✓. Nova signals first, classic stage states win.
  let cur=st==='listen'?1:st==='think'?2:st==='ask'?3:st==='write'?4:(st==='talk'||st==='sad')?5:st==='happy'?6:0;
  const _stg=$('zimil-stage');
  if(_stg){const _sc=_stg.className;
    if(/state-listening/.test(_sc))cur=1; else if(/state-thinking/.test(_sc))cur=2;
    else if(/state-searching/.test(_sc))cur=3; else if(/state-reviewing/.test(_sc))cur=4;
    else if(/state-(writing|speaking)/.test(_sc))cur=5; else if(/state-done/.test(_sc))cur=6;}
  hero.querySelectorAll('.nv-step').forEach(el=>{const n=Number(el.dataset.step);
    el.classList.toggle('on',cur>0&&n===cur);
    el.classList.toggle('done',(cur>0&&n<cur)||cur===6&&n===6)});
  const nm=$('nv-name-bar');
  if(nm){const saved=(()=>{try{return localStorage.getItem('zimil_brand_alias')||''}catch(_){return ''}})();
    const target=saved||'ZiMiL';
    if(nm.textContent!==target)nm.textContent=target;}};
setInterval(orbitState,400);
hero.addEventListener('click',e=>{const fabBtn=$('nv-fab');if(fabBtn)fabBtn.click()});
const G={'المحادثة':{'btn-new-chat':'محادثة جديدة','btn-chats':'السجل','btn-copy-all':'نسخ الكل'},
'المشروع الحالي':{'chat-project-picker':'اختيار المشروع','btn-project-new':'مشروع جديد'},
'الإبداع':{'btn-img-gen-open':'توليد صورة','btn-media-open':'الوسائط'},
'الصوت والرؤية':{'btn-live-voice-open':'صوت مباشر','btn-wake-word':'كلمني (صوت مباشر)','btn-tts':'القراءة','btn-vision-quick':'الكاميرا'},
'العقل والأدوات':{'btn-zimil-hub':'المركز','btn-tools':'الأدوات','btn-memory':'الذاكرة','btn-git':'البرمجة','btn-training-open':'تدريب ذاتي'},
'النظام':{'btn-owner-bell':'الإشعارات','btn-usage':'الاستهلاك','btn-settings':'الإعدادات','btn-account':'الحساب','btn-theme-toggle':'فاتح/غامق'}};
const hub=document.createElement('nav'),fab=document.createElement('button');hub.id='nv-hub';hub.hidden=true;hub.setAttribute('aria-label','لوحة زميل');
fab.id='nv-fab';fab.type='button';fab.textContent='✦';fab.setAttribute('aria-label','لوحة زميل');
const draw=()=>{hub.textContent='';for(const[t,items]of Object.entries(G)){const h=document.createElement('h4'),d=document.createElement('div');h.textContent=t;
for(const[id,name]of Object.entries(items)){const src=$(id);if(!src||src.hidden||src.disabled||src.style.display==='none')continue;
const b=document.createElement('button');b.type='button';b.textContent=name;b.onclick=e=>{e.stopPropagation();hub.hidden=true;if(src.tagName==='BUTTON'||src.tagName==='A')src.click();else{if(src.id==='chat-project-picker'){const cb=$('btn-chats');if(cb)cb.click();}setTimeout(()=>src.scrollIntoView({behavior:'smooth',block:'center'}),250)}};d.appendChild(b)}
if(d.children.length)hub.append(h,d)}
for(const[k,l,a,b,v]of[['--nv-btn','حجم الأزرار',40,56,44],['--nv-char','حجم الشخصية',90,240,170]]){const w=document.createElement('label'),r=document.createElement('input');w.textContent=l;r.type='range';r.min=a;r.max=b;r.value=localStorage.getItem('nv'+k)||v;r.oninput=()=>{document.body.style.setProperty(k,r.value+'px');localStorage.setItem('nv'+k,r.value)};r.oninput();w.appendChild(r);hub.appendChild(w)}};
fab.onclick=e=>{e.stopPropagation();draw();hub.hidden=!hub.hidden};
document.addEventListener('click',e=>{if(!hub.contains(e.target)&&e.target!==fab)hub.hidden=true});
document.addEventListener('keydown',e=>{if(e.key==='Escape')hub.hidden=true});
document.body.append(hub);(document.querySelector('.arena-header')||document.body).append(fab);draw();setTimeout(draw,2500);
const mouth=$('nv-m'),svgEl=hero.querySelector('svg');let talkUntil=0,moodUntil=0,mood='idle',writeUntil=0,an,buf;
const shape=(x,y)=>{if(mouth){mouth.setAttribute('rx',x);mouth.setAttribute('ry',y)}};
const vis=c=>'مبp'.includes(c)?[12,1.5]:'وؤُouw'.includes(c)?[7,9]:'اأآإَa'.includes(c)?[12,11]:'يىِie'.includes(c)?[16,5]:'ف'.includes(c)?[13,3]:[11,6];
const ss=window.speechSynthesis;if(ss&&!ss.__nvPatched){ss.__nvPatched=true;const say=ss.speak.bind(ss);ss.speak=u=>{let t;u.addEventListener('boundary',e=>{clearInterval(t);const w=u.text.slice(e.charIndex).split(/\s/)[0];let i=0;t=setInterval(()=>{if(i>=w.length){clearInterval(t);shape(13,2.5);return}shape(...vis(w[i++].toLowerCase()));talkUntil=Date.now()+300},80/(u.rate||1))});u.addEventListener('start',()=>talkUntil=Date.now()+600);u.addEventListener('end',()=>{clearInterval(t);shape(13,2.5)});say(u)}}
const listen=()=>{const d=()=>{if(!an)return;an.getByteTimeDomainData(buf);let m=0;for(const v of buf)m=Math.max(m,Math.abs(v-128));if(m>4){talkUntil=Date.now()+250;shape(11+m/30,Math.min(13,2+m/7))}else if(Date.now()>talkUntil)shape(13,2.5);requestAnimationFrame(d)};d()};
const tap=(ctx,node)=>{if(!an){an=ctx.createAnalyser();an.fftSize=512;buf=new Uint8Array(512);listen()}if(an.context===ctx&&node.connect)node.connect(an)};
const BS=window.AudioBufferSourceNode;if(BS&&!BS.__nvPatched){BS.__nvPatched=true;const st=BS.prototype.start;BS.prototype.start=function(...a){try{tap(this.context,this)}catch(e){}return st.apply(this,a)}}
const mp=HTMLMediaElement.prototype.play,seen=new WeakSet;let mc;if(!HTMLMediaElement.__nvPatched){HTMLMediaElement.__nvPatched=true;HTMLMediaElement.prototype.play=function(...a){const r=mp.apply(this,a);Promise.resolve(r).then(()=>{if(seen.has(this)||!this.captureStream)return;mc=mc||new AudioContext;tap(mc,mc.createMediaStreamSource(this.captureStream()));seen.add(this)}).catch(()=>{});return r}}
new MutationObserver(()=>{writeUntil=Date.now()+900;const t=(chat.lastElementChild?.textContent||'').slice(-200);mood=/للأسف|آسف|خطأ|فشل/.test(t)?'sad':/[؟?]\s*$/.test(t)?'ask':/تمام|ممتاز|مبروك|نجح|!/.test(t)?'happy':'idle';moodUntil=writeUntil+2500}).observe(chat,{childList:true,subtree:true,characterData:true});
const look=(x,y)=>hero.querySelectorAll('.pu').forEach(p=>p.style.transform=`translate(${x}px,${y}px)`);
addEventListener('pointermove',e=>{const r=svgEl.getBoundingClientRect(),dx=e.clientX-r.x-r.width/2,dy=e.clientY-r.y-r.height/3,d=Math.hypot(dx,dy)||1;look(4*dx/d,3*dy/d)},{passive:true});
svgEl.addEventListener('click',e=>{const p=e.target.closest('[data-p]');if(!p)return;hero.dataset.r=p.dataset.p;setTimeout(()=>delete hero.dataset.r,900)});
const state=()=>{const n=Date.now(),s=$('btn-stop-gen'),p=$('prompt');hero.dataset.s=n<talkUntil?'talk':s&&s.offsetParent?(n<writeUntil?'write':'think'):p&&p.value?'listen':n<moodUntil?mood:'idle';hero.classList.toggle('ball-big',hero.dataset.s==='think'||hero.dataset.s==='write'||hero.dataset.s==='talk');};
setInterval(state,200)};
document.readyState==='loading'?document.addEventListener('DOMContentLoaded',init):init()})();
/* NOVA-END */
