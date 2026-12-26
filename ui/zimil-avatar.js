/* ZiMiL v2.4.3 — Interactive Full-Body 3D-Shaded SVG Companion + Review Strip + Optional «زميلك» Alias + 3-Option Proposal Card */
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
  function applyBrand(choice) {
    const isZamilek = choice === 'زميلك';
    const label = isZamilek ? 'زميلك' : 'ZiMiL';
    try { localStorage.setItem(BRAND_KEY, label); } catch (_) {}
    document.title = isZamilek ? 'زميلك — مساعدك الذكي' : 'ZiMiL — زميل';
    const bn = document.querySelector('.brand-name');
    if (bn) bn.textContent = isZamilek ? 'زميلك • مساعدك الشخصي' : 'ZiMiL • زميل';
    const cap = document.getElementById('za-brand-cap');
    if (cap) cap.textContent = label;
    const banner = document.getElementById('za-alias-banner');
    if (banner) banner.style.display = 'none';
  }

  function injectStage() {
    const chatBox = document.getElementById('chat-box');
    if (!chatBox || document.getElementById('zimil-stage')) return;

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
        <div class="za-holo-core" role="img" aria-label="ZiMiL AI Core">
          <div class="zhc-aura"></div>
          <div class="zhc-eg-ring" aria-hidden="true"></div>
          <div class="zhc-ring zhc-r1"></div>
          <div class="zhc-ring zhc-r2"></div>
          <div class="zhc-ring zhc-r3"></div>
          <div class="zhc-sphere">
            <div class="zhc-plasma"></div>
            <div class="zhc-spec"></div>
            <div class="zhc-waves" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
          </div>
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
      btn.onclick = () => applyBrand(btn.dataset.alias);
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
