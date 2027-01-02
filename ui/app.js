    (function () {
      try {
        const _cap = window.Capacitor;
        if (_cap && _cap.isNativePlatform && _cap.isNativePlatform()) {
          const _isBundledUi = (() => {
            try {
              return location.protocol === 'file:' || location.protocol === 'capacitor:' ||
                ((location.protocol === 'https:' || location.protocol === 'http:') &&
                  (location.hostname === 'localhost' || location.hostname.endsWith('.localhost') || location.hostname === '127.0.0.1') &&
                  !location.port);
            } catch (_) { return false; }
          })();
          const _zimilBase = () => {
            try {
              const _saved = String(localStorage.getItem('zimil_server_url') || '').replace(/\/+$/, '');
              if (_saved) return _saved;
            } catch (_) {}
            return _isBundledUi ? 'http://127.0.0.1:8080' : '';
          };
          const _origFetch = window.fetch.bind(window);
          window.fetch = (input, init) => {
            try {
              const _baseNow = _zimilBase();
              if (_baseNow && typeof input === 'string' && input.startsWith('/') && !input.startsWith('//')) {
                input = _baseNow + input;
              } else if (_baseNow && input && typeof input === 'object' && typeof input.url === 'string' && input.url.startsWith('/') && !input.url.startsWith('//') && typeof Request !== 'undefined') {
                input = new Request(_baseNow + input.url, input);
              }
            } catch (_) {}
            return _origFetch(input, init);
          };
          try {
            Object.defineProperty(window, '__zimilApiBase', { configurable: true, get: _zimilBase });
          } catch (_) { window.__zimilApiBase = _zimilBase(); }
        }
      } catch (e) {}
      const state = {
        activeId: null,
        chats: [],
        activeMessages: [],
        models: [],
        activeModel: '',
        voiceOut: false,
        // Record 64: empty string = the SERVER resolves from the
        // owner's saved settings (single source of truth). These used
        // to be hardcoded 'Kore'/'msa_modern' while the server default
        // was Charon/'zimil_voice' — chat and live spoke in different
        // voices mid-conversation.
        ttsModel: '',
        ttsVoice: '',
        ttsStyle: '',
        ttsConfigured: false,
        githubRepo: '',
        githubUsername: '',
        githubTokenSet: false,
        ghBrowsePath: '',
        ghBrowseBranch: '',
        ghActiveFilePath: '',
        memTab: 'verified',
        memKindFilter: '',
        memTagFilter: '',
        memCategories: {},
        isOwner: true,
        role: 'owner',
        hasOwner: false,
        faceEnrolled: false,
        voiceReady: false,
        authMode: 'local_open',
        currentUser: null,
        ownerPanelCollapsed: true,
        pendingLessons: 0,
        staleLessons: 0,
        includeThoughts: true,
        sending: false,
        mode: 'demo',
      };
      let activeAudio = null;
      let activeAudioUrl = null;
      let activeSpeakBtn = null;
      let ttsSeq = 0;

      const el = (id) => document.getElementById(id);
      const chatBox = el('chat-box');
      const promptInput = el('prompt');
      const sendBtn = el('send-btn');
      const statusLine = el('status-line');
      const overlay = el('overlay');
      const toastEl = el('toast');
      let toastTimer = null;

      function toast(msg) {
        toastEl.textContent = msg;
        toastEl.classList.add('show');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => toastEl.classList.remove('show'), 2200);
      }

      // Record 67 (owner): never fail silently — the first UI script
      // error per page load surfaces as the slim top toast (shared
      // once-flag with zimil-v2.js; app.js loads first so this wins).
      if (!window.__zimilUiTrap) {
        window.__zimilUiTrap = true;
        window.addEventListener('error', (ev) => {
          if (window.__zimilUiErrShown) return;
          window.__zimilUiErrShown = true;
          try {
            const msg = String((ev && ev.message) || 'خطأ غير معروف').slice(0, 90);
            toast('⚠️ حصل خطأ في الواجهة: ' + msg + ' — دوّن الرسالة دي وابعتهالي.');
          } catch (_) {}
        });
      }

      function setStatus(msg) {
        statusLine.textContent = msg || '';
        statusLine.classList.toggle('show', Boolean(msg));
      }

      async function apiFetch(url, options) {
        const opts = options || {};
        const res = await fetch(url, opts);
        if (res.status === 401 && url !== '/api/auth/login') {
          openModal('modal-auth');
          throw new Error('مطلوب تسجيل الدخول');
        }
        return res;
      }

      function escapeHtml(text) {
        return String(text || '')
          .replace(/&/g, '&amp;')
          .replace(/</g, '&lt;')
          .replace(/>/g, '&gt;')
          .replace(/"/g, '&quot;')
          .replace(/'/g, '&#39;');
      }

      async function copyText(text, btn) {
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(text);
          } else {
            const tmp = document.createElement('textarea');
            tmp.value = text;
            document.body.appendChild(tmp);
            tmp.select();
            document.execCommand('copy');
            tmp.remove();
          }
          if (btn) {
            const old = btn.textContent;
            btn.textContent = 'تم النسخ';
            setTimeout(() => { btn.textContent = old; }, 1200);
          } else {
            toast('تم النسخ');
          }
        } catch (err) {
          toast('تعذر النسخ');
        }
      }

      function formatInline(raw) {
        let html = escapeHtml(raw);
        html = html.replace(
          /!\[([^\]]*)\]\((\/generated\/[a-zA-Z0-9._-]+)\)/g,
          (_, alt, src) => `<a href="${src}" target="_blank" rel="noopener noreferrer"><img class="chat-gen-img" src="${src}" alt="${alt}"></a>`
        );
        html = html.replace(/`([^`\n]+)`/g, '<code class="inline-code">$1</code>');
        html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
        html = html.replace(
          /(https?:\/\/[^\s<]+)/g,
          (url) => `<a href="${url}" target="_blank" rel="noopener noreferrer" dir="ltr">${url}</a>`
        );
        return html;
      }

      function renderMarkdownSafe(container, markdown) {
        container.innerHTML = '';
        const text = String(markdown || '');
        const segments = text.split(/```([a-zA-Z0-9_-]*)\n?([\s\S]*?)```/g);
        // segments pattern: [plain, lang, code, plain, lang, code, ...]
        for (let i = 0; i < segments.length; i += 3) {
          const plain = segments[i] || '';
          renderPlainBlock(container, plain);
          if (i + 2 < segments.length) {
            const lang = (segments[i + 1] || 'text').trim();
            const code = (segments[i + 2] || '').replace(/\n$/, '');
            const card = document.createElement('div');
            card.className = 'code-card';
            const head = document.createElement('div');
            head.className = 'code-head';
            const label = document.createElement('span');
            label.textContent = lang || 'code';
            const copyBtn = document.createElement('button');
            copyBtn.type = 'button';
            copyBtn.className = 'copy-btn';
            copyBtn.textContent = 'نسخ';
            copyBtn.onclick = () => copyText(code, copyBtn);
            head.appendChild(label);
            head.appendChild(copyBtn);
            const pre = document.createElement('pre');
            pre.textContent = code;
            card.appendChild(head);
            card.appendChild(pre);
            container.appendChild(card);
          }
        }
      }

      function renderPlainBlock(container, plain) {
        const lines = plain.split('\n');
        let listEl = null;
        let listTag = '';
        let quoteLines = [];
        let paraLines = [];

        const flushPara = () => {
          if (!paraLines.length) return;
          const p = document.createElement('p');
          p.innerHTML = paraLines.map(formatInline).join('<br>');
          container.appendChild(p);
          paraLines = [];
        };

        const flushQuote = () => {
          if (!quoteLines.length) return;
          const bq = document.createElement('blockquote');
          bq.innerHTML = quoteLines.map(formatInline).join('<br>');
          container.appendChild(bq);
          quoteLines = [];
        };

        const flushList = () => {
          if (!listEl) return;
          container.appendChild(listEl);
          listEl = null;
          listTag = '';
        };

        const flushAll = () => { flushPara(); flushQuote(); flushList(); };

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) {
            flushAll();
            continue;
          }
          if (/^([-*_])\1{2,}$/.test(trimmed)) {
            flushAll();
            container.appendChild(document.createElement('hr'));
          } else if (/^>\s?/.test(trimmed)) {
            flushPara(); flushList();
            quoteLines.push(trimmed.replace(/^>\s?/, ''));
          } else if (/^###\s+/.test(trimmed)) {
            flushAll();
            const h = document.createElement('h3');
            h.innerHTML = formatInline(trimmed.replace(/^###\s+/, ''));
            container.appendChild(h);
          } else if (/^##?\s+/.test(trimmed)) {
            flushAll();
            const h = document.createElement('h2');
            h.innerHTML = formatInline(trimmed.replace(/^##?\s+/, ''));
            container.appendChild(h);
          } else if (/^[-*+]\s+/.test(trimmed)) {
            flushPara(); flushQuote();
            if (listTag !== 'ul') { flushList(); listEl = document.createElement('ul'); listTag = 'ul'; }
            const li = document.createElement('li');
            li.innerHTML = formatInline(trimmed.replace(/^[-*+]\s+/, ''));
            listEl.appendChild(li);
          } else if (/^\d+[.)]\s+/.test(trimmed)) {
            flushPara(); flushQuote();
            if (listTag !== 'ol') { flushList(); listEl = document.createElement('ol'); listTag = 'ol'; }
            const li = document.createElement('li');
            li.innerHTML = formatInline(trimmed.replace(/^\d+[.)]\s+/, ''));
            listEl.appendChild(li);
          } else {
            flushQuote(); flushList();
            paraLines.push(line);
          }
        }
        flushAll();
      }

      function stripCodeForSpeech(text) {
        const parts = String(text || '').split('```');
        return parts
          .filter((_, idx) => idx % 2 === 0)
          .join(' يوجد كود جاهز للنسخ. ')
          .replace(/https?:\/\/\S+/g, ' ')
          .replace(/[#>*_`~]/g, '')
          .replace(/^\s*[-*_]{3,}\s*$/gm, ' ')
          .replace(/\s+/g, ' ')
          .trim();
      }

      function stopSpeaking() {
        // Record 64: chat speech always silences live speech first
        // (one speech lock across both engines — no overlapping voices).
        if (window.zimilStopLiveSpeech) { try { window.zimilStopLiveSpeech(); } catch (err) {} }
        ttsSeq += 1;
        if (typeof abortTtsSegs === 'function') { try { abortTtsSegs(); } catch (err) {} }
        if (activeAudio) {
          const oldAudio = activeAudio;
          activeAudio = null;
          // Clear handlers BEFORE clearing src so Chrome doesn't fire onerror after onended/stop.
          oldAudio.onended = null;
          oldAudio.onerror = null;
          try {
            oldAudio.pause();
            oldAudio.removeAttribute('src');
            oldAudio.load();
          } catch (err) {}
        }
        if (activeAudioUrl) {
          try { URL.revokeObjectURL(activeAudioUrl); } catch (err) {}
          activeAudioUrl = null;
        }
        if ('speechSynthesis' in window) {
          try { window.speechSynthesis.cancel(); } catch (err) {}
        }
        if (activeSpeakBtn) {
          activeSpeakBtn.textContent = activeSpeakBtn.dataset.idleLabel || 'استماع';
          activeSpeakBtn = null;
        }
      }

      // Record 64: shared stop bridges between the chat and live
      // speech engines (see stopSpeaking / zimil-v2 stopLiveSpeech).
      window.zimilStopChatSpeech = function () { stopSpeaking(); };
      window.zimilStopAllSpeech = function () {
        if (window.__zimilStoppingAll) return;
        window.__zimilStoppingAll = true;
        try { stopSpeaking(); } catch (err) {}
        try { if (window.zimilStopLiveSpeech) window.zimilStopLiveSpeech(); } catch (err) {}
        window.__zimilStoppingAll = false;
      };

      // Record 64: pin ONE browser voice per style for the whole
      // session (persisted by name across reloads). getVoices() is
      // empty on early calls (voices load async) — the old code then
      // fell back to the OS default voice (often female) and a real
      // voice later: the mid-conversation gender switch.
      let pinnedBrowserVoice = null;
      let pinnedBrowserVoiceFor = null;
      async function pickBrowserVoice(preferEgy) {
        const key = preferEgy ? 'egy' : 'msa';
        if (pinnedBrowserVoice && pinnedBrowserVoiceFor === key) return pinnedBrowserVoice;
        let voices = [];
        try { voices = window.speechSynthesis.getVoices() || []; } catch (err) {}
        if (!voices.length) {
          try {
            await new Promise((res) => {
              let done = false;
              const finish = () => { if (!done) { done = true; res(); } };
              window.speechSynthesis.addEventListener('voiceschanged', finish, { once: true });
              setTimeout(finish, 900);
            });
            voices = window.speechSynthesis.getVoices() || [];
          } catch (err) {}
        }
        let savedName = null;
        try { savedName = localStorage.getItem('zimil_browser_voice_' + key); } catch (err) {}
        const byName = savedName ? voices.find((v) => v.name === savedName) : null;
        const pick = byName || (preferEgy
          ? (voices.find((v) => /ar[-_]?EG/i.test(v.lang)) || voices.find((v) => /^ar/i.test(v.lang)) || null)
          : (voices.find((v) => /ar[-_]?SA/i.test(v.lang)) || voices.find((v) => /^ar(?![-_]?EG)/i.test(v.lang)) || voices.find((v) => /^ar/i.test(v.lang)) || null));
        pinnedBrowserVoice = pick;
        pinnedBrowserVoiceFor = key;
        if (pick) { try { localStorage.setItem('zimil_browser_voice_' + key, pick.name); } catch (err) {} }
        return pick;
      }

      // Record 65: ONE shared speaker for every surface (chat, live,
      // urgent alerts, training listen): server neural voice first,
      // pinned browser voice as fallback, full speech lock always.
      window.zimilPickBrowserVoice = pickBrowserVoice;
      window.zimilSpeakText = function (t) { return speakEgyptian(t, true, null); };

      async function speakBrowserFallback(clean, btn, reqId) {
        if (reqId !== undefined && reqId !== ttsSeq) return;
        if (!('speechSynthesis' in window)) {
          toast('النطق غير مدعوم في هذا المتصفح');
          return;
        }
        const preferEgy = state.ttsStyle === 'egyptian_soft';
        const voice = await pickBrowserVoice(preferEgy);
        if (reqId !== undefined && reqId !== ttsSeq) return;
        const utt = new SpeechSynthesisUtterance(clean.slice(0, 700));
        if (voice) utt.voice = voice;
        utt.lang = voice && voice.lang ? voice.lang : (preferEgy ? 'ar-EG' : 'ar-SA');
        utt.rate = 0.98;
        utt.onend = () => { if (reqId === undefined || reqId === ttsSeq) stopSpeaking(); };
        utt.onerror = () => { if (reqId === undefined || reqId === ttsSeq) stopSpeaking(); };
        if (btn) { btn.textContent = 'إيقاف'; activeSpeakBtn = btn; }
        window.speechSynthesis.speak(utt);
      }

      async function speakEgyptian(text, force, btn) {
        if (!force && !state.voiceOut) return;
        if (btn && activeSpeakBtn === btn) {
          stopSpeaking();
          return;
        }
        const clean = stripCodeForSpeech(text).slice(0, 900);
        if (!clean) return;
        stopSpeaking();
        const reqId = ttsSeq;
        let finished = false;
        let audioRef = null;
        if (btn) { btn.textContent = 'جاري...'; activeSpeakBtn = btn; }

        try {
          const res = await apiFetch('/api/tts', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              text: clean,
              model: state.ttsModel,
              voice: state.ttsVoice,
              style: state.ttsStyle,
            }),
          });
          if (reqId !== ttsSeq) return;
          if (!res.ok) {
            throw new Error('fallback');
          }
          const blob = await res.blob();
          if (reqId !== ttsSeq) return;
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          audioRef = audio;
          activeAudioUrl = url;
          activeAudio = audio;
          audio.onended = () => {
            if (finished || reqId !== ttsSeq) return;
            finished = true;
            stopSpeaking();
          };
          audio.onerror = () => {
            if (finished || reqId !== ttsSeq) return;
            finished = true;
            stopSpeaking();
            const fallbackReq = ttsSeq;
            speakBrowserFallback(clean, btn, fallbackReq);
          };
          if (btn) btn.textContent = 'إيقاف';
          await audio.play();
        } catch (err) {
          if (finished || reqId !== ttsSeq) return;
          if (err && err.name === 'AbortError') return;
          finished = true;
          if (audioRef && activeAudio === audioRef) {
            stopSpeaking();
          } else if (activeSpeakBtn === btn && btn) {
            btn.textContent = btn.dataset.idleLabel || 'استماع';
            activeSpeakBtn = null;
          }
          // Record 65: once per session, say out loud that the neural
          // voice failed and the robotic browser voice is speaking.
          // The silent fallback let the owner hear an 'old-model
          // voice' for weeks without knowing why.
          if (!window.__zimilTtsFallbackToasted) {
            window.__zimilTtsFallbackToasted = true;
            toast(state.ttsConfigured
              ? 'الصوت العصبي مش متاح حاليًا — شغال صوت المتصفح الاحتياطي'
              : 'استخدام صوت المتصفح الاحتياطي (فعّل GEMINI_API_KEY للصوت العصبي)');
          }
          speakBrowserFallback(clean, btn, ttsSeq);
        }
      }

      // Record 32d: voice+text word-for-word sync. Segments arrive with the
      // stream (event 'tts_segment'); each is fetched+played in order while
      // its words are highlighted on screen; the next segment prefetches
      // during playback so audio never waits. Stop aborts everything at once.
      let ttsSegSeq = 0;
      let ttsSegBusy = false;
      let activeSegRef = null;
      let activeSegAudio = null;
      let activeSegUrl = null;
      let liveSegCtx = null; // {bubble, getText, done}
      const ttsSegQueue = [];
      const ttsSegPrefetch = new Map();
      const ttsAudioCache = new Map(); // Record 57: server-pushed tts_audio (base64), keyed by segment index+text

      function escapeSegHtml(s) {
        return String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
      }

      function renderStreamBubble() {
        if (!liveSegCtx || !liveSegCtx.bubble || liveSegCtx.done) return;
        const full = liveSegCtx.getText() || '';
        const seg = activeSegRef;
        if (seg && ttsSegBusy) {
          const a = Math.min(seg.start, full.length);
          const b = Math.min(Math.max(seg.start, seg.end), full.length);
          liveSegCtx.bubble.innerHTML =
            escapeSegHtml(full.slice(0, a)) +
            '<mark class="zimil-karaoke">' + escapeSegHtml(full.slice(a, b)) + '</mark>' +
            escapeSegHtml(full.slice(b));
        } else {
          renderMarkdownSafe(liveSegCtx.bubble, full);
        }
      }

      // Record 58: per-opening id (sessionStorage) — the text self-edit
      // password unlock is asked once per app opening, keyed by this.
      function zimilOpenId58() {
        try {
          var v = sessionStorage.getItem('zimil-open-58');
          if (!v) { v = Math.random().toString(16).slice(2) + Date.now().toString(16); sessionStorage.setItem('zimil-open-58', v); }
          return v;
        } catch (e) { return ''; }
      }

      async function fetchSegAudio(seg, mySeq) {
        const clean = stripCodeForSpeech(seg.text || '').trim();
        if (!clean) return null;
        const _cached57 = ttsAudioCache.get(seg.index);
        if (_cached57 && _cached57.audio_b64 && _cached57.text === seg.text) {
          try {
            const _bin = atob(_cached57.audio_b64);
            const _bytes = new Uint8Array(_bin.length);
            for (let _i = 0; _i < _bin.length; _i++) _bytes[_i] = _bin.charCodeAt(_i);
            if (mySeq !== ttsSegSeq) return null;
            return URL.createObjectURL(new Blob([_bytes], {type: _cached57.mime || 'audio/mpeg'}));
          } catch (e) { /* fall through to the fetch path */ }
        }
        const res = await apiFetch('/api/tts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: clean.slice(0, 900), model: state.ttsModel, voice: state.ttsVoice, style: state.ttsStyle }),
        });
        if (!res.ok) throw new Error('tts segment failed');
        const blob = await res.blob();
        if (mySeq !== ttsSegSeq) return null;
        return URL.createObjectURL(blob);
      }

      async function ttsSegPlayer() {
        if (ttsSegBusy) return;
        ttsSegBusy = true;
        // Record 64: segmented chat speech silences live speech first.
        if (window.zimilStopLiveSpeech) { try { window.zimilStopLiveSpeech(); } catch (err) {} }
        const mySeq = ttsSegSeq;
        try {
          while (ttsSegQueue.length && mySeq === ttsSegSeq) {
            const seg = ttsSegQueue.shift();
            activeSegRef = seg;
            renderStreamBubble();
            if (ttsSegQueue.length && !ttsSegPrefetch.has(ttsSegQueue[0].index)) {
              const nx = ttsSegQueue[0];
              ttsSegPrefetch.set(nx.index, fetchSegAudio(nx, mySeq).catch(() => null));
            }
            let url = null;
            try {
              const pf = ttsSegPrefetch.get(seg.index);
              if (pf) ttsSegPrefetch.delete(seg.index);
              url = pf ? await pf : await fetchSegAudio(seg, mySeq);
            } catch (err) { url = null; }
            if (mySeq !== ttsSegSeq) break;
            const clean = stripCodeForSpeech(seg.text || '').trim();
            if (!url && clean && ('speechSynthesis' in window)) {
              // Record 65: never guess timing. The old code slept a
              // heuristic estimate then played the next segment, so
              // browser voice + server voice overlapped whenever the
              // estimate undershot. Wait for the real utterance end
              // (events), with the pinned session voice.
              try {
                window.speechSynthesis.cancel();
                const u = new SpeechSynthesisUtterance(clean.slice(0, 700));
                const v = await pickBrowserVoice(state.ttsStyle === 'egyptian_soft');
                if (mySeq !== ttsSegSeq) break;
                if (v) u.voice = v;
                u.lang = v && v.lang ? v.lang : (state.ttsStyle === 'egyptian_soft' ? 'ar-EG' : 'ar-SA');
                u.rate = 0.98;
                await new Promise((resolve) => {
                  let settled = false;
                  const done = () => { if (!settled) { settled = true; resolve(); } };
                  u.onend = done;
                  u.onerror = done;
                  setTimeout(done, 25000);
                  window.speechSynthesis.speak(u);
                });
              } catch (err) {}
              continue;
            }
            if (!url) continue;
            activeSegUrl = url;
            const audio = new Audio(url);
            activeSegAudio = audio;
            const waitEnd = new Promise((resolve) => {
              let settled = false;
              const done = () => { if (!settled) { settled = true; resolve(); } };
              audio.onended = done;
              audio.onerror = done;
              const chk = setInterval(() => {
                if (mySeq !== ttsSegSeq) { clearInterval(chk); try { audio.pause(); } catch (e) {} done(); }
              }, 180);
              audio.addEventListener('ended', () => clearInterval(chk));
              audio.play().catch(done);
            });
            await waitEnd;
            if (activeSegAudio === audio) activeSegAudio = null;
            if (activeSegUrl === url) { try { URL.revokeObjectURL(url); } catch (e) {} activeSegUrl = null; }
          }
        } catch (err) {
        } finally {
          ttsSegBusy = false;
          activeSegRef = null;
          if (mySeq !== ttsSegSeq) { ttsSegQueue.length = 0; ttsSegPrefetch.clear(); ttsAudioCache.clear(); }
          if (liveSegCtx && liveSegCtx.done && !ttsSegQueue.length) liveSegCtx = null;
        }
      }

      function enqueueTtsSeg(seg) {
        if (!seg || typeof seg.text !== 'string' || !seg.text.trim()) return;
        ttsSegQueue.push(seg);
        ttsSegPlayer();
      }

      function abortTtsSegs() {
        ttsSegSeq += 1;
        ttsSegQueue.length = 0;
        ttsSegPrefetch.clear();
        activeSegRef = null;
        if (activeSegAudio) { try { activeSegAudio.pause(); } catch (e) {} activeSegAudio = null; }
        if (activeSegUrl) { try { URL.revokeObjectURL(activeSegUrl); } catch (e) {} activeSegUrl = null; }
        if ('speechSynthesis' in window) { try { window.speechSynthesis.cancel(); } catch (e) {} }
      }

      function formatRoutingLabel(reason) {
        const map = {
          'deep: code/analysis': 'توجيه تلقائي: عميق',
          'balanced: explanation': 'توجيه تلقائي: متوازن',
          'fast: chat': 'توجيه تلقائي: سريع',
        };
        return map[reason] || ('توجيه: ' + reason);
      }

      function attachThinkingBox(row, bubble, thinkingText) {
        const text = String(thinkingText || '').trim();
        if (!text) return null;
        let details = row.querySelector('.thinking-box');
        if (!details) {
          details = document.createElement('details');
          details.className = 'thinking-box';
          const summary = document.createElement('summary');
          summary.textContent = '🧠 خطوات التفكير';
          const body = document.createElement('div');
          body.className = 'thinking-body';
          details.appendChild(summary);
          details.appendChild(body);
          row.insertBefore(details, bubble);
        }
        const bodyEl = details.querySelector('.thinking-body');
        bodyEl.setAttribute('dir', 'auto');
        bodyEl.textContent = String(text || '').replace(/\*\*/g, '').replace(/^#+\s*/gm, '').trim();
        return details;
      }

      function stepIcon(status) {
        if (status === 'done') return '✅';
        if (status === 'error') return '⚠️';
        return '⏳';
      }

      function getUiLang() {
        const pref = localStorage.getItem('zimil_lang_mode') || 'auto';
        if (pref === 'ar' || pref === 'en') return pref;
        const nav = String(navigator.language || 'ar').toLowerCase();
        return nav.startsWith('en') ? 'en' : 'ar';
      }

      const STEP_PHASE_MAP_AR = {
        agents: 'تشكيل الفريق',
        route: 'اختيار أسرع وأدق نموذج',
        memory: 'مراجعة الذاكرة والخبرات السابقة',
        model: 'تفكير وتحليل',
        tool: 'تشغيل أداة بحث أو فحص',
        selftest: 'اختبار الكود تلقائياً',
        compress: 'تنظيم السياق لتوفير السرعة',
        synthesize: 'تجهيز الإجابة النهائية',
      };
      const STEP_PHASE_MAP_EN = {
        agents: 'Assigned agent team',
        route: 'Selected best model',
        memory: 'Reviewed verified memory',
        model: 'Thought & analyzed',
        tool: 'Ran verification/search tool',
        selftest: 'Self-tested code',
        compress: 'Compressed context',
        synthesize: 'Prepared final answer',
      };

      function upsertStepsBox(row, bubble, steps, running) {
        const list = Array.isArray(steps) ? steps : [];
        if (!list.length && !running) return null;
        const lang = getUiLang();
        const isEn = lang === 'en';
        let box = row.querySelector('.steps-box');
        if (!box) {
          box = document.createElement('details');
          box.className = 'steps-box';
          box.open = Boolean(running);
          const summary = document.createElement('summary');
          const listEl = document.createElement('div');
          listEl.className = 'steps-list';
          box.appendChild(summary);
          box.appendChild(listEl);
          const thinkEl = row.querySelector('.thinking-box');
          row.insertBefore(box, thinkEl || bubble);
        } else if (running && box.dataset.wasRunning !== '1') {
          box.open = true;
        } else if (!running && box.dataset.wasRunning === '1') {
          // Arena-style auto-collapse: tuck the entire live trace into ONE neat capsule once the answer arrives!
          box.open = false;
        }
        box.dataset.wasRunning = running ? '1' : '0';

        const sumEl = box.querySelector('summary');
        const listEl = box.querySelector('.steps-list');
        const totalMs = list.reduce((acc, s) => acc + (s.duration_ms || 0), 0);
        const durTxt = totalMs ? (totalMs >= 1000 ? (totalMs / 1000).toFixed(1) + (isEn ? 's' : 'ث') : totalMs + 'ms') : '';
        sumEl.textContent = running
          ? (isEn ? `◈ Working... • ${list.length} step(s)` : `◈ جاري العمل الحي... • ${list.length} خطوات`)
          : (isEn
              ? `✦ Thought & worked • ${list.length} steps${durTxt ? ' • ' + durTxt : ''}`
              : `✦ فكّر ونفّذ • ${list.length} خطوة${durTxt ? ' • ' + durTxt : ''}`);
        listEl.innerHTML = '';
        for (const s of list) {
          const item = document.createElement('div');
          const stClass = s.status === 'done' ? 'is-done' : (s.status === 'error' ? 'is-error' : 'is-running');
          item.className = 'step-item ' + stClass;
          const main = document.createElement('div');
          main.className = 'step-item-main';
          const orb = document.createElement('span');
          orb.className = 'step-orb';
          orb.setAttribute('aria-hidden', 'true');
          const txtWrap = document.createElement('div');
          const t = document.createElement('div');
          t.style.fontWeight = '700';
          t.style.color = s.status === 'error' ? '#fde68a' : '#e2f1ff';
          const phaseKey = String(s.phase || '').toLowerCase();
          // Role-safe step rendering: regular users see clean translated summaries without internal IDs/raw errors!
          const labelSafe = state.isOwner
            ? (s.title || (isEn ? STEP_PHASE_MAP_EN[phaseKey] : STEP_PHASE_MAP_AR[phaseKey]) || (isEn ? 'Step' : 'خطوة'))
            : ((isEn ? STEP_PHASE_MAP_EN[phaseKey] : STEP_PHASE_MAP_AR[phaseKey]) || (isEn ? 'Processing step' : 'خطوة تنفيذ'));
          t.textContent = labelSafe;
          txtWrap.appendChild(t);
          if (s.detail && state.isOwner) {
            const d = document.createElement('div');
            d.className = 'step-detail';
            d.textContent = s.detail;
            txtWrap.appendChild(d);
          }
          main.appendChild(orb);
          main.appendChild(txtWrap);
          item.appendChild(main);
          if (s.duration_ms !== undefined && s.duration_ms !== null) {
            const ms = document.createElement('span');
            ms.className = 'step-ms';
            ms.textContent = s.duration_ms >= 1000 ? ((s.duration_ms / 1000).toFixed(1) + (isEn ? 's' : 'ث')) : (s.duration_ms + 'ms');
            item.appendChild(ms);
          }
          listEl.appendChild(item);
        }
        return box;
      }

      function populateMetaFooter(footer, meta) {
        if (!meta) return;
        const old = footer.querySelector('.meta-info-group');
        if (old) old.remove();
        const group = document.createElement('span');
        group.className = 'meta-info-group';
        group.style.display = 'inline-flex';
        group.style.flexWrap = 'wrap';
        group.style.alignItems = 'center';
        group.style.gap = '6px';

        if (meta.model && state.isOwner) {
          const info = document.createElement('span');
          info.className = 'meta-owner-only';
          const parts = [meta.model];
          if (meta.cached) parts.push('كاش');
          if (meta.latency_ms !== undefined) parts.push(meta.latency_ms + 'ms');
          if (meta.tools_used && meta.tools_used.length) parts.push('أدوات: ' + meta.tools_used.join(', '));
          if (meta.cost_usd !== undefined && meta.cost_usd !== null && meta.cost_usd > 0) parts.push('$' + Number(meta.cost_usd).toFixed(5));
          info.textContent = parts.join(' • ');
          group.appendChild(info);
        }
        if (meta.routing_reason && state.isOwner) {
          const rBadge = document.createElement('span');
          rBadge.className = 'badge route meta-owner-only';
          rBadge.textContent = formatRoutingLabel(meta.routing_reason);
          group.appendChild(rBadge);
        }
        if (meta.learned_candidates && meta.learned_candidates > 0 && state.isOwner) {
          const lBtn = document.createElement('button');
          lBtn.type = 'button';
          lBtn.className = 'meta-link meta-owner-only';
          lBtn.textContent = '+' + meta.learned_candidates + ' درس للمراجعة';
          lBtn.onclick = async () => {
            state.memTab = 'candidate';
            updateMemTabUI();
            await loadMemory();
            openDrawer('drawer-memory');
          };
          group.appendChild(lBtn);
        }
        footer.prepend(group);
      }

      function addMessageElement(role, content, meta) {
        const row = document.createElement('div');
        row.className = 'msg-row ' + (role === 'user' ? 'user' : 'model');

        const bubble = document.createElement('div');
        bubble.className = 'msg-bubble';
        if (role === 'user') {
          bubble.textContent = content;
        } else {
          renderMarkdownSafe(bubble, content);
        }
        row.appendChild(bubble);

        if (role !== 'user' && meta && meta.thinking) {
          attachThinkingBox(row, bubble, meta.thinking);
        }
        if (role !== 'user' && meta && Array.isArray(meta.steps) && meta.steps.length) {
          upsertStepsBox(row, bubble, meta.steps, false);
        }

        const footer = document.createElement('div');
        footer.className = 'msg-meta';
        if (role !== 'user' && meta) {
          populateMetaFooter(footer, meta);
        }

        const copyBtn = document.createElement('button');
        copyBtn.type = 'button';
        copyBtn.className = 'meta-action';
        copyBtn.textContent = 'نسخ';
        copyBtn.onclick = () => copyText(bubble.dataset.raw || content, copyBtn);
        footer.appendChild(copyBtn);

        if (role !== 'user') {
          const spkBtn = document.createElement('button');
          spkBtn.type = 'button';
          spkBtn.className = 'meta-action';
          spkBtn.textContent = 'استماع';
          spkBtn.onclick = () => speakEgyptian(bubble.dataset.raw || content, true, spkBtn);
          footer.appendChild(spkBtn);
        }

        bubble.dataset.raw = content;
        row.appendChild(footer);

        // Record 38: spelling-correction verdict bar (صح/غلط) — the user's
        // rating teaches ZiMiL their dialect/spelling (server keeps it as a
        // candidate lesson for the owner's audit).
        if (role !== 'user' && meta && meta.correction && meta.correction.wrong && meta.correction.right) {
          const corr = meta.correction;
          const bar = document.createElement('div');
          bar.className = 'zimil-correction-bar';
          const lbl = document.createElement('span');
          lbl.className = 'zcb-lbl';
          lbl.textContent = `📝 لاحظت دي: «${corr.wrong}» — قصدك «${corr.right}»؟`;
          bar.appendChild(lbl);
          const mkCorrBtn = (txt, ok) => {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = ok ? 'zcb-ok' : 'zcb-no';
            b.textContent = txt;
            b.onclick = async () => {
              bar.querySelectorAll('button').forEach((x) => { x.disabled = true; });
              lbl.textContent = ok ? '✅ تمام — حفظتها كتصحيح محتمل للمراجعة.' : '👍 ولا يهمك — اتجاهلتها.';
              try {
                await apiFetch('/api/corrections/feedback', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ wrong: corr.wrong, right: corr.right, confirmed: ok }),
                });
              } catch (_) {}
            };
            return b;
          };
          bar.appendChild(mkCorrBtn('صح ✓', true));
          bar.appendChild(mkCorrBtn('غلط ✗', false));
          row.appendChild(bar);
        }

        // Record 39 (owner order): EVERY ZiMiL reply ends with a success
        // verdict panel in the Arena «هل نجحت المهمة؟» spirit (own Zimil
        // design, no exceptions — owner and users alike).
        if (role !== 'user' && String(content || '').trim().length > 15) {
          const checkin = document.createElement('div');
          checkin.className = 'zimil-checkin zimil-verdict-panel';
          const qLbl = document.createElement('span');
          qLbl.className = 'zc-q';
          qLbl.textContent = 'هل نجحت المهمة؟';
          const bOk = document.createElement('button');
          bOk.type = 'button';
          bOk.className = 'zc-ok';
          bOk.textContent = 'نجحت ✓';
          const bEdit = document.createElement('button');
          bEdit.type = 'button';
          bEdit.textContent = 'لسه محتاجة شغل ✎';
          const bAlt = document.createElement('button');
          bAlt.type = 'button';
          bAlt.textContent = 'بديل أدق ↻';
          const tweakBox = document.createElement('div');
          tweakBox.className = 'zc-tweak';
          const tweakInp = document.createElement('input');
          tweakInp.type = 'text';
          tweakInp.placeholder = 'إيه اللي تحب نعدّله أو نوضّحه أكتر؟';
          const tweakSend = document.createElement('button');
          tweakSend.type = 'button';
          tweakSend.textContent = 'نفّذ';
          tweakBox.appendChild(tweakInp);
          tweakBox.appendChild(tweakSend);

          const logFb = async (verdict, note) => {
            try {
              await apiFetch('/api/logic/feedback', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ verdict, pattern_key: 'reply_quality', note: note || '' }),
              });
            } catch (_) {}
          };
          // Record 41 (owner): once you press صح/غلط the panel's buttons
          // disappear by themselves — the verdict is registered and done.
          const hidePanel = () => {
            checkin.style.transition = 'opacity .3s';
            checkin.style.opacity = '0';
            setTimeout(() => checkin.remove(), 320);
          };
          bOk.onclick = async () => {
            await logFb('approved', 'مناسب');
            hidePanel();
            toast('اتسجّل رضاك ✓');
          };
          bEdit.onclick = () => {
            tweakBox.classList.toggle('open');
            if (tweakBox.classList.contains('open')) tweakInp.focus();
          };
          tweakSend.onclick = async () => {
            const note = tweakInp.value.trim();
            if (!note) return;
            await logFb('tweak', note.slice(0, 60));
            hidePanel();
            promptInput.value = 'عدّل الرد السابق بهذا الشكل: ' + note;
            autoGrow();
            tweakBox.classList.remove('open');
            sendMessage();
          };
          bAlt.onclick = async () => {
            await logFb('alternative', 'بديل أدق');
            hidePanel();
            promptInput.value = 'اعرض لي بديلاً أدق وأفضل مع ذكر ليه هو الأفضل.';
            autoGrow();
            sendMessage();
          };
          checkin.appendChild(qLbl);
          checkin.appendChild(bOk);
          checkin.appendChild(bEdit);
          checkin.appendChild(bAlt);
          checkin.appendChild(tweakBox);
          row.appendChild(checkin);
        }

        // Record 32: per-reply report (every reply) + owner correction-from-anywhere box.
        if (role !== 'user') {
          const actRow = document.createElement('div');
          actRow.className = 'zmsg-actions';
          const repBtn = document.createElement('button');
          repBtn.type = 'button';
          repBtn.className = 'zmsg-act-btn';
          repBtn.textContent = '🚩 بلاغ عن مشكلة في الرد ده';
          const corrBtn = document.createElement('button');
          corrBtn.type = 'button';
          corrBtn.className = 'zmsg-act-btn';
          corrBtn.textContent = '✏️ إصلاح من المالك';
          const form = document.createElement('div');
          form.className = 'zmsg-form';
          form.style.display = 'none';
          const ta = document.createElement('textarea');
          ta.rows = 2;
          ta.placeholder = 'اشرح المشكلة أو التصحيح بالعامية المصرية…';
          const fRow = document.createElement('div');
          fRow.className = 'zmsg-form-row';
          const fileInp = document.createElement('input');
          fileInp.type = 'file';
          fileInp.accept = 'image/*,video/*,audio/*';
          fileInp.multiple = true;
          fileInp.style.display = 'none';
          const attachBtn = document.createElement('button');
          attachBtn.type = 'button';
          attachBtn.className = 'zmsg-act-btn';
          attachBtn.textContent = '📎 إرفاق صورة / فيديو / صوت';
          const sendBtn = document.createElement('button');
          sendBtn.type = 'button';
          sendBtn.className = 'zmsg-act-btn';
          sendBtn.textContent = 'إرسال';
          const hint = document.createElement('span');
          hint.style.fontSize = '.72rem';
          hint.style.opacity = '.8';
          hint.textContent = 'الفيديو حتى ٥ دقائق • الصور مفتوحة';
          fRow.appendChild(fileInp);
          fRow.appendChild(attachBtn);
          fRow.appendChild(sendBtn);
          fRow.appendChild(hint);
          form.appendChild(ta);
          form.appendChild(fRow);
          const toB64 = (f) => new Promise((res, rej) => {
            const rd = new FileReader();
            rd.onload = () => res(String(rd.result || ''));
            rd.onerror = rej;
            rd.readAsDataURL(f);
          });
          const readMedia = async (files) => {
            const out = [];
            for (const f of Array.from(files || []).slice(0, 6)) {
              const kind = f.type.startsWith('image/') ? 'image' : f.type.startsWith('video/') ? 'video' : 'audio';
              if (kind === 'video' && f.duration && f.duration > 300) {
                hint.textContent = '⚠️ الفيديو أطول من ٥ دقائق — قصّره الأول';
                continue;
              }
              out.push({ kind, name: f.name, b64: await toB64(f) });
            }
            return out;
          };
          repBtn.onclick = () => {
            form.style.display = form.style.display === 'none' ? '' : 'none';
            ta.placeholder = 'اشرح المشكلة اللي ظهرت في الرد ده (لقطة شاشة / فيديو / ملاحظة)…';
            ta.focus();
          };
          corrBtn.onclick = () => {
            form.style.display = form.style.display === 'none' ? '' : 'none';
            ta.placeholder = 'اكتب التصحيح — زميل هيحفظه كدرس وميكررهوش…';
            ta.focus();
          };
          attachBtn.onclick = () => fileInp.click();
          sendBtn.onclick = async () => {
            const note = ta.value.trim().slice(0, 2000);
            const media = await readMedia(fileInp.files);
            if (!note && !media.length) { hint.textContent = 'اكتب ملاحظة أو ارفق ملف الأول'; return; }
            const mode = (repBtn.onclick && form.dataset.mode) || '';
            sendBtn.disabled = true;
            try {
              if (corrBtn.dataset.on === '1') {
                const cr = await apiFetch('/api/owner/corrections', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ original: String(content || '').slice(0, 800), correction: note, media }),
                });
                const cd = await cr.json().catch(() => ({}));
                if (!cd.ok) throw new Error(cd.error || 'فشل الحفظ');
                hint.textContent = cd.message || '✅ اتحفظ التصحيح';
              } else {
                const rr = await apiFetch('/api/reports/create', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({
                    chat_id: state.chatId || '',
                    reply_excerpt: String(content || '').slice(0, 600),
                    note,
                    media,
                  }),
                });
                const rd = await rr.json().catch(() => ({}));
                if (!rd.ok) throw new Error(rd.error || 'فشل الإرسال');
                hint.textContent = '✅ اتسجل البلاغ — المالك هيشوفه';
              }
              form.style.display = 'none';
            } catch (err) {
              hint.textContent = '⚠️ ' + (err && err.message ? err.message : 'حصلت مشكلة');
              sendBtn.disabled = false;
            }
          };
          repBtn.addEventListener('click', () => { corrBtn.dataset.on = ''; });
          corrBtn.addEventListener('click', () => { corrBtn.dataset.on = '1'; });
          actRow.appendChild(repBtn);
          actRow.appendChild(corrBtn);
          row.appendChild(actRow);
          row.appendChild(form);
        }

        chatBox.appendChild(row);
        chatBox.scrollTop = chatBox.scrollHeight;
        return { row, bubble, footer };
      }

      function renderWelcome() {
        chatBox.innerHTML = '';
        const card = document.createElement('div');
        card.className = 'welcome-card';
        const repoLine = state.githubRepo
          ? ('المستودع المرتبط بهذه الجلسة: ' + state.githubRepo)
          : 'جلسة جديدة مستقلة (بدون مستودع مرتبط • ذاكرة محادثة 0 • مطّلعة على ملخصات الجلسات الأخرى).';
        const modeHint = (state.mode === 'live'
          ? 'الذكاء الاصطناعي الحي مفعّل. '
          : 'وضع المعاينة المحلي (بدون مفتاح API). ') + repoLine;
        card.innerHTML = `
          <h1>أهلاً بيك في ZiMiL — زميل</h1>
          <p>${escapeHtml(modeHint)}</p>
          <div class="quick-grid">
            <button class="quick-btn" type="button" id="welcome-link-repo">📁 ربط مستودع لهذه الصفحة</button>
            <button class="quick-btn" type="button" data-prompt="/sessions">الجلسات الأخرى</button>
            <button class="quick-btn" type="button" data-prompt="/health">فحص حالة الخادم</button>
            <button class="quick-btn" type="button" data-prompt="/calc 2**3**2 + sqrt(144)">اختبار الحاسبة</button>
            <button class="quick-btn" type="button" data-prompt="/help">دليل الأوامر</button>
          </div>
        `;
        const wLink = card.querySelector('#welcome-link-repo');
        if (wLink) wLink.onclick = () => el('btn-git').click();
        card.querySelectorAll('.quick-btn').forEach((btn) => {
          btn.onclick = () => {
            promptInput.value = btn.dataset.prompt;
            autoGrow();
            sendMessage();
          };
        });
        chatBox.appendChild(card);
      }

      // Record 43 (owner): the chat reloads from the server on every open;
      // as the conversation grows, the newest slice renders full-size and
      // older messages COMPRESS upward (smaller + clamped, tap to expand)
      // — nothing is ever deleted. Scrolling to the top loads the next
      // older chunk while keeping the reading position, until the very
      // first message. Scroll back down and the newest are right there.
      const _MSG_WINDOW = 25;
      function _zCompressDom() {
        const rows = chatBox.querySelectorAll('.msg-row');
        rows.forEach((row, i) => {
          if (i < rows.length - 8 && !row.dataset.zcompressed) {
            row.dataset.zcompressed = '1';
            row.classList.add('msg-compressed');
            row.addEventListener('click', () => row.classList.toggle('msg-expanded'));
          }
        });
      }
      function _zLoadOlder() {
        const total = state.activeMessages.length;
        const shown = state._msgShown || 0;
        if (!total || shown >= total) return;
        const beforeH = chatBox.scrollHeight;
        const beforeT = chatBox.scrollTop;
        state._msgWindow = Math.min(total, shown + _MSG_WINDOW);
        renderActiveMessages();
        chatBox.scrollTop = beforeT + (chatBox.scrollHeight - beforeH);
      }
      function renderActiveMessages() {
        if (!state.activeMessages.length) {
          renderWelcome();
          return;
        }
        const msgs = state.activeMessages;
        state._msgShown = Math.min(msgs.length, state._msgWindow || _MSG_WINDOW);
        const start = msgs.length - state._msgShown;
        chatBox.innerHTML = '';
        if (start > 0) {
          const s = document.createElement('div');
          s.className = 'msg-older-sentinel';
          s.textContent = '⬆️ في ' + start + ' رسالة أقدم محفوظة على السيرفر — لفّ لفوق أو دوس هنا تنزّلهم (مفيش حاجة بتتمسح أبداً)';
          s.onclick = () => _zLoadOlder();
          chatBox.appendChild(s);
        }
        for (let i = start; i < msgs.length; i++) {
          addMessageElement(msgs[i].role, msgs[i].content, msgs[i].meta);
        }
        _zCompressDom();
      }
      try {
        if (chatBox && !chatBox.dataset.zscroll43) {
          chatBox.dataset.zscroll43 = '1';
          chatBox.addEventListener('scroll', () => {
            if (chatBox.scrollTop < 60) _zLoadOlder();
          }, { passive: true });
        }
      } catch (_) {}

      function autoGrow() {
        promptInput.style.height = 'auto';
        promptInput.style.height = Math.min(promptInput.scrollHeight, window.innerHeight * 0.4) + 'px';
      }

      // ---- Owner-mode switch phrases («كلمتين من الشات» — typed or spoken, the owner record 12) ----
      function normalizeOwnerSwitchText(t) {
        return String(t || '').toLowerCase()
          .replace(/[ً-ٰٟ]/g, '').replace(/ـ/g, '')
          .replace(/[إأآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي')
          .replace(/\s+/g, ' ').trim();
      }
      function detectOwnerModeText(t) {
        let probe = normalizeOwnerSwitchText(t);
        if (!probe) return null;
        for (const pre of ['بقولك يازميل ', 'بقولك يا زميل ']) {
          if (probe.startsWith(pre)) { probe = probe.slice(pre.length).trim(); break; }
        }
        const offs = ['وضع مستخدم', 'وضع المستخدم', 'ارجع وضع مستخدم', 'رجعني وضع مستخدم', 'الغاء وضع المالك', 'خروج من وضع المالك', 'شيل وضع المالك', 'user mode'];
        const ons = ['وضع المالك', 'وضع مالك', 'فعل وضع المالك', 'شغل وضع المالك', 'شغلي وضع المالك', 'افتح وضع المالك', 'تفعيل وضع المالك', 'owner mode', 'وضع دووز', 'وضع دوز', 'شغل وضع دووز', 'فعل وضع دووز', 'dooz mode', 'fahdooooz go'];
        const resetTargets = ['وضع المالك', 'وضع مالك', 'وضع دووز', 'وضع دوز', 'fahdooooz go', 'fahdooooz'];
        if (probe.includes(normalizeOwnerSwitchText('اعاده تعيين')) && resetTargets.some((t) => probe.includes(normalizeOwnerSwitchText(t)))) return 'reset';
        for (const p of offs) { const pn = normalizeOwnerSwitchText(p); if (probe === pn || probe.startsWith(pn + ' ') || probe.startsWith(pn + '،')) return 'off'; }
        for (const p of ons) { const pn = normalizeOwnerSwitchText(p); if (probe === pn || probe.startsWith(pn + ' ') || probe.startsWith(pn + '،')) return 'on'; }
        if (probe.split(' ').length <= 6) {
          for (const p of offs) { if (probe.includes(normalizeOwnerSwitchText(p))) return 'off'; }
          for (const p of ons) { if (probe.includes(normalizeOwnerSwitchText(p))) return 'on'; }
        }
        return null;
      }

      // ---- Owner biometrics: camera first, then voice degrees (all data server-side only) ----
      const bioState = { token: '', action: 'owner_on', faceEnrolled: false, faceOk: false, voiceOk: false, emailOk: false, voiceNeeded: false, voiceReady: false, voiceConsentApproved: false, stream: null, busy: false };
      function bioStatus(msg) { const s = el('owner-bio-status'); if (s) s.textContent = msg; }
      function bioVoiceStatus(vt) {
        const s = el('owner-voice-status');
        if (vt) {
          bioState.voiceReady = !!vt.ready;
          if (s) s.textContent = vt.message || '';
          const miss = vt.missing_moods || [];
          const sel = el('owner-voice-mood');
          if (sel && miss.length) sel.value = miss[0];
        }
      }
      function parseGuestScopesClient(text) {
        // Mirror of unified_commands.parse_guest_scopes (server re-validates).
        const n = normalizeOwnerSwitchText(text);
        if (!n) return null;
        const found = new Set();
        let rest = ' ' + n + ' ';
        for (const k of ['محادثه صوتيه', 'صوت مباشر', 'مكالمه صوتيه']) {
          if (rest.includes(k)) { found.add('voice'); rest = rest.split(k).join(' '); }
        }
        const map = {
          chat: ['محادثه', 'الشات', 'دردشه'],
          memory: ['الذاكره', 'الدروس'],
          tools: ['الادوات', 'مركز التحكم'],
          pages: ['الصفحات', 'المواقع', 'الروابط'],
        };
        for (const [scope, kws] of Object.entries(map)) {
          for (const k of kws) { if (rest.includes(k)) { found.add(scope); break; } }
        }
        if (!found.size) return null;
        return ['chat', 'voice', 'memory', 'tools', 'pages'].filter((s) => found.has(s));
      }
      function detectGuestModeText(t) {
        let probe = normalizeOwnerSwitchText(t);
        if (!probe) return null;
        for (const pre of ['بقولك يازميل ', 'بقولك يا زميل ']) {
          if (probe.startsWith(pre)) { probe = probe.slice(pre.length).trim(); break; }
        }
        const offs = ['الغاء وضع الضيف', 'إلغاء وضع الضيف', 'خرج من وضع الضيف', 'رجعني من وضع الضيف'];
        const ons = ['وضع الضيف', 'فعل وضع الضيف', 'شغل وضع الضيف', 'تفعيل وضع الضيف'];
        const hit = (arr) => arr.some((x) => { const pn = normalizeOwnerSwitchText(x); return probe === pn || probe.startsWith(pn + ' ') || probe.includes(pn); });
        if (hit(offs)) return { mode: 'off' };
        if (hit(ons)) return { mode: 'on', scopes: parseGuestScopesClient(t) };
        // Record 18 dictation: «تلفوني هيكون مع صاحبي… يقدر يستخدم كذا وكذا بس»
        const lent = ['هيكون مع', 'هيكون عند', 'هسيب', 'مع حد', 'مع صاحبي', 'عند صاحبي', 'لصاحبي', 'تليفوني هيكون'];
        const allow = ['يقدر', 'يستخدم', 'يستخد', 'يوصل', 'يفتح', 'حدد', 'ممنوع', 'محظور', 'فقط'];
        const scopes = parseGuestScopesClient(t);
        if (scopes && lent.some((m) => probe.includes(m)) && allow.some((m) => probe.includes(m))) {
          return { mode: 'on', scopes, dictated: true };
        }
        return null;
      }
      function showBiometricBox() {
        const c = el('owner-biometric-card'); if (c) c.style.display = '';
        const vb = el('owner-voice-box'); if (vb) vb.style.display = bioState.faceOk ? '' : 'none';
        const cb = el('owner-cam-btn'); if (cb) cb.textContent = bioState.faceEnrolled ? '📷 تأكيد الكاميرا' : '📷 تسجيل بصمة الوجه';
      }
      function bioAutoRun() {
        // the owner: the camera opens BY ITSELF — no capture button needed.
        setTimeout(() => { if (bioState.token && !bioState.busy) bioConfirmCamera(); }, 150);
      }
      async function bioStart(action, presetToken) {
        bioState.action = action || 'owner_on';
        bioState.faceOk = false; bioState.voiceOk = false; bioState.emailOk = false;
        bioState.token = presetToken || '';
        bioState.faceEnrolled = !!state.faceEnrolled;
        showBiometricBox();
        if (presetToken) { bioStatus('📷 الكاميرا بتفتح لوحدها…'); bioAutoRun(); return bioState; }
        try {
          const r = await fetch('/api/auth/biometric/challenge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: bioState.action }) });
          const d = await r.json().catch(() => ({}));
          if (!r.ok || !d.ok) { bioStatus(d.error || 'تعذر بدء التأكيد'); return null; }
          bioState.token = d.token;
          bioState.faceEnrolled = !!d.face_enrolled;
          bioState.voiceNeeded = !!d.voice_needed;
          bioVoiceStatus(d.voice_training);
          try {
            const profileResponse = await fetch('/api/voice/profile', { headers: { 'Accept': 'application/json' } });
            const profile = await profileResponse.json().catch(() => ({}));
            bioState.voiceConsentApproved = Boolean(profileResponse.ok && profile.ok && profile.settings && profile.settings.approved);
            const consentWrap = el('owner-voiceprint-consent-wrap');
            const revokeButton = el('owner-voiceprint-revoke-btn');
            if (consentWrap) consentWrap.style.display = bioState.voiceConsentApproved ? 'none' : '';
            if (revokeButton) revokeButton.style.display = bioState.voiceConsentApproved ? '' : 'none';
          } catch (e) {
            bioState.voiceConsentApproved = false;
          }
          bioStatus(bioState.faceEnrolled
            ? '📷 الكاميرا بتفتح لوحدها دلوقتي… خليك قدامها ثانيتين.'
            : 'لسه مفيش بصمة وش — اكتب كلمة التعرف وادخل، وبعدين نسجلها.');
          showBiometricBox();
          if (bioState.faceEnrolled) bioAutoRun();
        } catch (e) { bioStatus('تعذر الاتصال بالسيرفر'); }
        return bioState;
      }
      function captureFaceFrame(video) {
        const S = 64;
        const c = document.createElement('canvas'); c.width = S; c.height = S;
        const ctx = c.getContext('2d');
        const vw = video.videoWidth || 640, vh = video.videoHeight || 480;
        const side = Math.min(vw, vh);
        ctx.translate(S, 0); ctx.scale(-1, 1);
        ctx.drawImage(video, (vw - side) / 2, (vh - side) / 2, side, side, 0, 0, S, S);
        const data = ctx.getImageData(0, 0, S, S).data;
        const px = [];
        for (let i = 0; i < data.length; i += 4) {
          px.push(Math.round((((data[i] * 0.299) + (data[i + 1] * 0.587) + (data[i + 2] * 0.114)) / 255) * 1000) / 1000);
        }
        return { w: S, h: S, pixels: px };
      }
      let _bioLandmarker = null;
      let _bioLandmarkerPromise = null;
      async function bioLoadLandmarker() {
        // Record 16 (modern upgrade): MediaPipe FaceLandmarker aligns the face
        // (eye-line rotation/scale) before capture — steadier matches across
        // pose/distance. Pure progressive enhancement: ANY failure (offline,
        // old browser, no model) falls back to today's raw capture silently.
        // The server still matches PIXELS — alignment can never forge a match.
        if (_bioLandmarker) return _bioLandmarker;
        if (_bioLandmarkerPromise) return _bioLandmarkerPromise;
        _bioLandmarkerPromise = (async () => {
          try {
            const mod = await import('https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/vision_bundle.mjs');
            const vision = await mod.FilesetResolver.forVisionTasks('https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm');
            const opts = {
              baseOptions: {
                modelAssetPath: 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',
                delegate: 'CPU',
              },
              runningMode: 'IMAGE',
              numFaces: 1,
            };
            _bioLandmarker = await mod.FaceLandmarker.createFromOptions(vision, opts);
            return _bioLandmarker;
          } catch (e) { return null; }
        })();
        return _bioLandmarkerPromise;
      }
      let _bioEmbedder = null;
      let _bioEmbedderPromise = null;
      async function bioLoadEmbedder() {
        // Record 18 (the owner's professional-upgrade ask): MediaPipe FaceEmbedder
        // computes a deep face vector ON THIS DEVICE (no server deps, works on
        // Termux). Progressive enhancement like the landmarker: any failure
        // (offline, old browser) → null → server falls back to pixels only.
        if (_bioEmbedder) return _bioEmbedder;
        if (_bioEmbedderPromise) return _bioEmbedderPromise;
        _bioEmbedderPromise = (async () => {
          try {
            const mod = await import('https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/vision_bundle.mjs');
            if (!mod.FaceEmbedder) return null;
            const vision = await mod.FilesetResolver.forVisionTasks('https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm');
            _bioEmbedder = await mod.FaceEmbedder.createFromOptions(vision, {
              baseOptions: {
                modelAssetPath: 'https://storage.googleapis.com/mediapipe-models/face_embedder/face_embedder/float16/1/face_embedder.task',
                delegate: 'CPU',
              },
              runningMode: 'IMAGE',
            });
            return _bioEmbedder;
          } catch (e) { return null; }
        })();
        return _bioEmbedderPromise;
      }
      async function bioComputeEmbedding(video) {
        try {
          const emb = await bioLoadEmbedder();
          if (!emb || !video) return null;
          const res = emb.embed(video);
          const list = res && res.embeddings && res.embeddings[0] && res.embeddings[0].embedding;
          if (!list || list.length < 16) return null;
          return Array.from(list.slice(0, 512)).map((x) => Math.round(Number(x) * 10000) / 10000);
        } catch (e) { return null; }
      }
      async function captureFaceFrameSmart(video) {
        try {
          const lm = await bioLoadLandmarker();
          if (!lm) return captureFaceFrame(video);
          const vw = video.videoWidth || 0, vh = video.videoHeight || 0;
          if (!vw || !vh) return captureFaceFrame(video);
          const sc = document.createElement('canvas'); sc.width = vw; sc.height = vh;
          sc.getContext('2d').drawImage(video, 0, 0);
          const res = lm.detect(sc);
          const pts = res && res.faceLandmarks && res.faceLandmarks[0];
          if (!pts || pts.length < 10) return captureFaceFrame(video);
          const PX = (p) => ({ x: p.x * vw, y: p.y * vh });
          let eR, eL;
          if (pts.length > 473) { eR = PX(pts[468]); eL = PX(pts[473]); }
          else { eR = PX(pts[33]); eL = PX(pts[362]); }
          const mx = (eR.x + eL.x) / 2, my = (eR.y + eL.y) / 2;
          const dx = eL.x - eR.x, dy = eL.y - eR.y;
          const dist = Math.hypot(dx, dy);
          if (!(dist > 1)) return captureFaceFrame(video);
          const ang = Math.atan2(dy, dx) * 180 / Math.PI;
          const k = 24 / dist;
          const S = 64;
          const c = document.createElement('canvas'); c.width = S; c.height = S;
          const ctx = c.getContext('2d');
          const m = new DOMMatrix().translate(32, 27).rotate(-ang).scale(k, k).translate(-mx, -my);
          const full = new DOMMatrix([-1, 0, 0, 1, S, 0]).multiply(m);
          ctx.setTransform(full.a, full.b, full.c, full.d, full.e, full.f);
          ctx.drawImage(video, 0, 0);
          const data = ctx.getImageData(0, 0, S, S).data;
          const px = [];
          for (let i = 0; i < data.length; i += 4) px.push(Math.round((((data[i] * 0.299) + (data[i + 1] * 0.587) + (data[i + 2] * 0.114)) / 255) * 1000) / 1000);
          return { w: S, h: S, pixels: px };
        } catch (e) { return captureFaceFrame(video); }
      }
      async function bioCameraFrames() {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new Error('الكاميرا غير متاحة في هذا المتصفح');
        await bioEnsureStream();
        const video = el('owner-cam-video');
        await new Promise((res) => setTimeout(res, 350));
        // Record 16: 4 frames — the server now accepts a GOOD majority, so a
        // stranger crossing one frame (or a noisy capture) no longer fails him.
        const frames = [await captureFaceFrameSmart(video)];
        bioStatus('تمام.. حرّك وشك سنة صغيرة كده ↙↗ وقول أي حاجة بصوتك — ولو حد عدى جنبك عادي كمّل');
        for (let i = 0; i < 3; i++) {
          await new Promise((res) => setTimeout(res, 450));
          frames.push(await captureFaceFrameSmart(video));
        }
        return frames;
      }
      let _micMeterTimer = null;
      function bioMicMeter(stream, active) {
        const bar = el('owner-mic-fill');
        const wrap = el('owner-mic-meter');
        if (!bar || !wrap) return;
        if (_micMeterTimer) { clearInterval(_micMeterTimer); _micMeterTimer = null; }
        wrap.style.display = active ? '' : 'none';
        if (!active || !stream) return;
        try {
          const AC = window.AudioContext || window.webkitAudioContext;
          if (!bioState._meterCtx) bioState._meterCtx = new AC();
          const ac = bioState._meterCtx;
          const src = ac.createMediaStreamSource(stream);
          const an = ac.createAnalyser(); an.fftSize = 256;
          src.connect(an);
          const buf = new Uint8Array(an.frequencyBinCount);
          _micMeterTimer = setInterval(() => {
            an.getByteTimeDomainData(buf);
            let peak = 0;
            for (let i = 0; i < buf.length; i++) { const v = Math.abs(buf[i] - 128) / 128; if (v > peak) peak = v; }
            bar.style.width = Math.min(100, Math.round(peak * 140)) + '%';
          }, 120);
        } catch (e) {}
      }
      function bioStopCamera() {
        if (bioState.stream) { bioState.stream.getTracks().forEach((t) => t.stop()); bioState.stream = null; }
        const v = el('owner-cam-video'); if (v) { v.style.display = 'none'; v.srcObject = null; }
        const b = el('owner-cam-stop-btn'); if (b) b.style.display = 'none';
      }
      async function bioConfirmCamera() {
        if (bioState.busy) return;
        bioState.busy = true;
        try {
          if (!bioState.token) { await bioStart(bioState.action); if (!bioState.token) return; }
          if (!bioState.faceEnrolled && !(state.isOwner && state.hasOwner)) {
            bioStatus('لسه مفيش بصمة وش متسجلة — اكتب كلمة التعرف وادخل المالك، وبعدين هنسجّل بصمة وشك من الإعدادات.');
            return;
          }
          bioStatus('📷🎙️ الكاميرا والمايك مفتوحين مع بعض… بص قدامها وقول أي حاجة بصوتك');
          const liveStream = await bioEnsureStream();
          const sb = el('owner-cam-stop-btn'); if (sb) sb.style.display = '';
          const recHandle = bioStartRecorder(liveStream); // mic records WHILE the camera looks
          const frames = await bioCameraFrames();
          const voiceBlob = await bioRecorderBlob(recHandle);
          const bioEmbedding = await bioComputeEmbedding(el('owner-cam-video'));
          if (!bioState.faceEnrolled && state.isOwner && state.hasOwner) {
            const r = await fetch('/api/auth/biometric/face/enroll', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ frames, embedding: bioEmbedding }) });
            const d = await r.json().catch(() => ({}));
            if (!r.ok || !d.ok) { bioStatus(d.error || 'تعذر تسجيل بصمة الوش'); return; }
            state.faceEnrolled = true; bioState.faceEnrolled = true; bioState.faceOk = true;
            bioStatus('✅ بصمة وشك اتحفظت على السيرفر' + (d.embedding_stored ? ' (مع بصمة عميقة FaceEmbedder ✓)' : '') + ' — بنراجع صوتك اللي اتسجل مع الكاميرا…');
            showBiometricBox();
            if (voiceBlob) await bioSendVoiceBlob(voiceBlob, '');
            else bioRecordVoice(true);
            return;
          }
          const r = await fetch('/api/auth/biometric/face/verify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: bioState.token, frames, embedding: bioEmbedding }) });
          const d = await r.json().catch(() => ({}));
          if (d.voice_training) bioVoiceStatus(d.voice_training);
          if (r.ok && d.face_ok) {
            bioState.faceOk = true; bioState.voiceNeeded = !!d.voice_needed;
            if (d.voice_ready) bioState.voiceNeeded = true;
            showBiometricBox();
            bioStatus('✅ الوش اتأكد — بنراجع صوتك اللي اتسجل معاه في نفس اللحظة…');
            if (voiceBlob) { await bioSendVoiceBlob(voiceBlob, ''); return; }
            maybeGuestSubmit();
            setTimeout(() => bioRecordVoice(true), 500);
          } else if (d.locked) {
            bioState.faceOk = false; bioState.token = '';
            bioStatus(d.lock_message || '⛔ اتقفل التحدي — ابدأ من جديد بقول «وضع المالك».');
            toast('⛔ محاولات كتير غلط — ابدأ من جديد');
          } else {
            bioState.faceOk = false;
            bioStatus((d.error || d.note || 'التأكيد بالكاميرا ما تمش — جرّب تاني في إضاءة أوضح.') + (typeof d.attempts_left === 'number' ? ` (باقي ${d.attempts_left} محاولات)` : ''));
          }
        } catch (err) {
          bioStatus('تعذر فتح الكاميرا: ' + (err.message || err));
        } finally { bioState.busy = false; }
      }
      function arrayBufferToBase64(buf) {
        let bin = '';
        const bytes = new Uint8Array(buf);
        for (let i = 0; i < bytes.length; i += 8192) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
        return btoa(bin);
      }
      async function audioBufferToWavB64(audio) {
        const targetRate = 8000;
        const len = Math.max(1, Math.round(audio.duration * targetRate));
        const offline = new OfflineAudioContext(1, len, targetRate);
        const src = offline.createBufferSource();
        src.buffer = audio; src.connect(offline.destination); src.start();
        const rendered = await offline.startRendering();
        const samples = rendered.getChannelData(0);
        const bytes = new Uint8Array(44 + samples.length * 2);
        const dv = new DataView(bytes.buffer);
        const wstr = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
        wstr(0, 'RIFF'); dv.setUint32(4, 36 + samples.length * 2, true); wstr(8, 'WAVEfmt ');
        dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
        dv.setUint32(24, targetRate, true); dv.setUint32(28, targetRate * 2, true);
        dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
        wstr(36, 'data'); dv.setUint32(40, samples.length * 2, true);
        for (let i = 0; i < samples.length; i++) {
          const s = Math.max(-1, Math.min(1, samples[i]));
          dv.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
        }
        return arrayBufferToBase64(bytes.buffer);
      }
      async function bioEnsureStream() {
        if (!bioState.stream) bioState.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' }, audio: true });
        const video = el('owner-cam-video');
        video.srcObject = bioState.stream; video.style.display = '';
        await video.play().catch(() => {});
        return bioState.stream;
      }
      function pickRecorderMime(stream) {
        // Record 18: prefer Opus — smallest cleanest voice, decodes cheapest
        // on the server side (the owner's Termux). Silent fallback to defaults.
        const prefs = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'];
        for (const m of prefs) {
          try { if (window.MediaRecorder && MediaRecorder.isTypeSupported(m)) return new MediaRecorder(stream, { mimeType: m }); } catch (e) {}
        }
        return new MediaRecorder(stream);
      }
      function bioStartRecorder(stream) {
        try {
          const chunks = [];
          const rec = pickRecorderMime(stream);
          rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
          const done = new Promise((res) => { rec.onstop = () => res(); });
          rec.start();
          return { rec, chunks, done, t0: Date.now() };
        } catch (e) { return null; }
      }
      async function bioRecorderBlob(handle) {
        if (!handle) return null;
        const waitMs = Math.max(0, 3000 - (Date.now() - handle.t0));
        if (waitMs) await new Promise((r) => setTimeout(r, waitMs));
        try { handle.rec.stop(); } catch (e) {}
        await handle.done;
        return new Blob(handle.chunks, { type: handle.rec.mimeType || 'audio/webm' });
      }
      async function bioBlobToWavB64(blob) {
        const AC = window.AudioContext || window.webkitAudioContext;
        const ac = new AC();
        try {
          const audio = await ac.decodeAudioData((await blob.arrayBuffer()).slice(0));
          return await audioBufferToWavB64(audio);
        } finally { await ac.close().catch(() => {}); }
      }
      function bioHandleVoiceResponse(r, d) {
        if (d.voice_training) bioVoiceStatus(d.voice_training);
        if (d.voice_ok) bioState.voiceOk = true;
        if (d.locked) {
          bioState.token = ''; bioState.faceOk = false; bioState.voiceOk = false;
          bioStatus(d.lock_message || '⛔ اتقفل التحدي — ابدأ من جديد.');
          toast('⛔ محاولات صوت غلط كتير — ابدأ من جديد');
        } else if (r.ok && d.ok) {
          if (d.mode === 'enroll') {
            bioStatus('🎙️ ' + ((d.voice_training && d.voice_training.message) || 'اتحفظت عينة صوتك'));
          } else {
            bioStatus('🎙️ صوتك اتعرف (' + Math.round((d.score || 0) * 100) + '%) ✓');
          }
          if (d.voice_training && d.voice_training.ready) toast('تمام صوتك معروف ومميز جدا ✅');
          maybeGuestSubmit();
          if (bioState.action === 'owner_on' && (d.mode === 'verify' || !bioState.voiceNeeded || (d.voice_training && d.voice_training.ready))) {
            const pin = el('auth-phrase-input');
            if (pin && pin.value.trim()) { el('auth-phrase-btn').click(); }
            else if (pin) { pin.focus(); }
          }
        } else {
          bioStatus(((d.error || 'ما قدرتش أقرا الصوت — جرّب تاني أقرب للمايك.') + ' خليك معايا… اضغط «🎙️ سجّل صوتي» وجرّب تاني.') + (typeof d.attempts_left === 'number' ? ` (باقي ${d.attempts_left} محاولات)` : ''));
        }
      }
      async function bioSendVoiceBlob(blob, mood) {
        let wav_b64 = '';
        try { wav_b64 = await bioBlobToWavB64(blob); }
        catch (e) { bioStatus('المتصفح ما عرفش يحوّل التسجيل — جرّب Chrome الحديث.'); return; }
        const r = await fetch('/api/auth/biometric/voice/verify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: bioState.token, wav_b64, mood: mood || '' }) });
        const d = await r.json().catch(() => ({}));
        bioHandleVoiceResponse(r, d);
      }
      async function bioRecordVoice(auto) {
        if (bioState.busy) return;
        bioState.busy = true;
        const moodEl = el('owner-voice-mood');
        const mood = auto ? '' : (moodEl ? moodEl.value : 'normal');
        if (!bioState.voiceConsentApproved) {
          const consent = el('owner-voiceprint-consent');
          if (!consent || !consent.checked) {
            bioStatus('قبل تسجيل بصمة الهوية، لازم توافق على استخدامها بشكل مستقل. موافقة تدريب الصوت العام مش بديل عنها.');
            bioState.busy = false;
            return;
          }
          try {
            const approval = await fetch('/api/voice/approve', {
              method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({})
            });
            const approvalData = await approval.json().catch(() => ({}));
            if (!approval.ok || !approvalData.ok) throw new Error(approvalData.error || 'تعذر حفظ موافقة بصمة الصوت');
            bioState.voiceConsentApproved = true;
            const consentWrap = el('owner-voiceprint-consent-wrap');
            const revokeButton = el('owner-voiceprint-revoke-btn');
            if (consentWrap) consentWrap.style.display = 'none';
            if (revokeButton) revokeButton.style.display = '';
          } catch (error) {
            bioStatus(error.message || 'تعذر حفظ موافقة بصمة الصوت');
            bioState.busy = false;
            return;
          }
        }
        if (typeof MediaRecorder === 'undefined') { bioStatus('متصفحك ما يدعمش التسجيل الصوتي (MediaRecorder) — جرّب Chrome أو Edge الحديث.'); bioState.busy = false; return; }
        try {
          if (!bioState.token) await bioStart(bioState.action);
          if (bioState.faceEnrolled && !bioState.faceOk) { bioStatus('📷 الكاميرا أولاً يا زميل — أكّد بيها وبعدين نسجّل صوتك.'); return; }
          let stream = bioState.stream;
          let ownStream = false;
          if (!(stream && stream.getAudioTracks && stream.getAudioTracks().length)) {
            stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            ownStream = true;
          }
          const chunks = [];
          const rec = pickRecorderMime(stream);
          rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
          const done = new Promise((res) => { rec.onstop = () => res(); });
          rec.start();
          bioMicMeter(stream, true);
          bioStatus(auto ? '🎙️ قول أي حاجة بصوتك دلوقتي (~3 ثوانٍ) — ده تأكيد بصمة صوتك…' : '🎙️ اتكلم دلوقتي (~3 ثوانٍ) بصوتك بالدرجة المختارة…');
          await new Promise((r) => setTimeout(r, 3000));
          rec.stop(); await done;
          bioMicMeter(null, false);
          if (ownStream) stream.getTracks().forEach((t) => t.stop());
          await bioSendVoiceBlob(new Blob(chunks, { type: rec.mimeType || 'audio/webm' }), mood);
        } catch (err) {
          bioStatus('تعذر التسجيل الصوتي: ' + (err.message || err));
        } finally { bioState.busy = false; }
      }

      function hideGuestEl(id, show) { const n = el(id); if (n) n.style.display = show ? '' : 'none'; }
      function applyGuestLock() {
        const gm = state.guestMode;
        const locked = Boolean(gm && gm.active);
        const banner = el('guest-lock-banner');
        if (banner) banner.style.display = locked ? '' : 'none';
        if (!locked) {
          for (const id of ['btn-settings', 'btn-account', 'btn-zimil-hub', 'btn-tools', 'btn-top-menu', 'btn-memory', 'btn-git', 'btn-live-voice-open', 'btn-tts', 'btn-new-chat']) hideGuestEl(id, true);
          if (el('btn-usage')) el('btn-usage').style.display = state.isOwner ? '' : 'none';
          return;
        }
        const allowed = gm.allowed || [];
        const names = { chat: 'المحادثة', voice: 'الصوت المباشر', memory: 'الذاكرة', tools: 'الأدوات', pages: 'الصفحات' };
        if (el('guest-lock-scopes')) el('guest-lock-scopes').textContent = allowed.map((s) => names[s] || s).join('، ') || 'لا شيء بعد';
        hideGuestEl('btn-settings', false);
        hideGuestEl('btn-account', false);
        hideGuestEl('btn-usage', false);
        hideGuestEl('btn-zimil-hub', allowed.includes('pages'));
        hideGuestEl('btn-tools', allowed.includes('tools'));
        hideGuestEl('btn-top-menu', allowed.includes('tools'));
        hideGuestEl('btn-git', allowed.includes('tools'));
        hideGuestEl('btn-memory', allowed.includes('memory'));
        hideGuestEl('btn-live-voice-open', allowed.includes('voice'));
        hideGuestEl('btn-tts', allowed.includes('voice'));
        hideGuestEl('btn-new-chat', allowed.includes('chat'));
      }
      function fillGuestSettings() {
        const gm = state.guestMode;
        if (!gm) return;
        const btn = el('guest-save-btn');
        const st = el('guest-mode-status');
        if (gm.active) {
          for (const s of ['chat', 'voice', 'memory', 'tools', 'pages']) {
            const c = el('guest-scope-' + s);
            if (c) c.checked = (gm.allowed || []).includes(s);
          }
          if (btn) btn.textContent = '🔓 إلغاء وضع الضيف (ببصمتك)';
          if (st) st.textContent = '🔒 وضع الضيف مفعّل على الجهاز ده حالياً — الفك ببصمة المالك.';
        } else {
          if (btn) btn.textContent = '🔒 تفعيل وضع الضيف على الجهاز ده';
          if (st) st.textContent = state.isOwner ? 'وضع الضيف مش مفعّل على الجهاز ده.' : '';
        }
      }
      function guestAllowedFromBoxes() {
        return ['chat', 'voice', 'memory', 'tools', 'pages'].filter((s) => { const c = el('guest-scope-' + s); return c && c.checked; });
      }
      async function submitGuestToggle() {
        const pend = bioState.guestPending;
        if (!pend) return;
        const r = await fetch('/api/auth/guest', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ enabled: pend.enabled, allowed: pend.allowed, biometric_token: bioState.token || '' }),
        });
        const d = await r.json().catch(() => ({}));
        if (r.ok && d.ok) {
          bioState.guestPending = null;
          toast(pend.enabled ? '🔒 وضع الضيف اتفعّل على الجهاز ده' : '🔓 اتشال وضع الضيف');
          bioStatus(pend.enabled ? '🔒 وضع الضيف شغال — وصول الجهاز ده متحدد دلوقتي.' : '🔓 وضع الضيف اتشال — كل حاجة رجعت.');
          await loadAuthStatus();
        } else {
          bioStatus(d.error || 'تعذر تنفيذ وضع الضيف');
        }
      }
      function maybeGuestSubmit() {
        if (bioState.action !== 'guest_toggle' || !bioState.guestPending) return;
        if (bioState.faceOk && (!bioState.voiceNeeded || bioState.voiceOk)) submitGuestToggle();
      }
      async function startGuestToggleFlow(enabled, allowed) {
        bioState.guestPending = { enabled: Boolean(enabled), allowed: allowed || [] };
        if (state.faceEnrolled) {
          openModal('modal-auth');
          await bioStart('guest_toggle');
          bioStatus(enabled ? '🔒 أكّد ببصمتك (كاميرا+صوت) لتفعيل وضع الضيف على الجهاز ده…' : '🔓 أكّد ببصمتك (كاميرا+صوت) لإلغاء وضع الضيف…');
        } else {
          await submitGuestToggle();
        }
      }
      async function handleGuestPhrase(mode, scopes) {
        if (mode === 'off' && state.guestMode && state.guestMode.active) {
          openModal('modal-auth');
          await startGuestToggleFlow(false, state.guestMode.allowed || []);
          return;
        }
        if (Array.isArray(scopes) && scopes.length) {
          for (const s of ['chat', 'voice', 'memory', 'tools', 'pages']) {
            const c = el('guest-scope-' + s);
            if (c) c.checked = scopes.includes(s);
          }
        }
        openModal('modal-settings');
        setTimeout(() => { const gb = el('guest-mode-box'); if (gb) gb.scrollIntoView({ behavior: 'smooth', block: 'center' }); }, 300);
      }
      window.addEventListener('zimil:guest-mode', (e) => { handleGuestPhrase((e.detail && e.detail.mode) || 'on', e.detail && e.detail.scopes); });

      // Offline outbox (record 24): while the server is down, chat requests are
      // kept in localStorage and sent automatically the moment it returns.
      function zimilShowOfflineBanner(show) {
        const b = el('zimil-offline-banner');
        if (b) b.style.display = show ? 'block' : 'none';
      }
      let zimilHealthFailures = 0;
      let zimilHealthInFlight = false;
      function zimilHealthOk() {
        zimilHealthFailures = 0;
        zimilShowOfflineBanner(false);
        if (zimilOutboxRead().length) setTimeout(zimilFlushOutbox, 600);
      }
      function zimilHealthFailed() {
        zimilHealthFailures = Math.min(zimilHealthFailures + 1, 99);
        if (zimilHealthFailures >= 4) {
          el('mode-label').textContent = 'غير متصل';
          zimilShowOfflineBanner(true);
        }
      }
      function zimilOutboxRead() {
        try { const q = JSON.parse(localStorage.getItem('zimil_outbox') || '[]'); return Array.isArray(q) ? q : []; } catch (_) { return []; }
      }
      function zimilQueueOffline(msg) {
        try {
          const q = zimilOutboxRead();
          q.push({ text: String(msg || ''), ts: Date.now() });
          while (q.length > 20) q.shift();
          localStorage.setItem('zimil_outbox', JSON.stringify(q));
        } catch (_) {}
      }
      async function zimilFlushOutbox() {
        if (state.sending || !navigator.onLine) return;
        const q = zimilOutboxRead();
        if (!q.length) return;
        const item = q.shift();
        try { localStorage.setItem('zimil_outbox', JSON.stringify(q)); } catch (_) {}
        promptInput.value = item.text || '';
        await sendMessage();
        if (zimilOutboxRead().length) setTimeout(zimilFlushOutbox, 4000);
      }
      window.addEventListener('online', () => { zimilHealthFailures = 0; loadHealth(); zimilSyncPack(); setTimeout(() => { if (zimilOutboxRead().length) zimilFlushOutbox(); }, 800); });
      setInterval(() => { if (navigator.onLine && !state.sending && zimilOutboxRead().length) zimilFlushOutbox(); }, 30000);
      setInterval(() => { if (document.visibilityState !== 'hidden') loadHealth(); }, 15000);
      // Record 63: first-run setup card — visible only to the owner
      // when NO provider key is configured yet (fresh install). Keys
      // are set from Termux (dooz key set) by design; the card just
      // guides and re-checks /api/keys/status honestly.
      async function zimilSetupCardCheck() {
        const card = el('zimil-setup-card');
        if (!card || !state.isOwner) return;
        if (document.body.classList.contains('preview-as-user') || document.body.classList.contains('is-regular-user')) return;
        try { if (localStorage.getItem('zimil_setup_card_dismissed') === '1') return; } catch (_) {}
        try {
          const res = await apiFetch('/api/keys/status');
          if (!res.ok) return;
          const d = await res.json();
          const provs = (d && d.providers) || {};
          const anyCfg = Object.values(provs).some((pp) => pp && pp.configured);
          if (!anyCfg) {
            card.style.display = '';
            document.body.classList.add('zimil-setup-card-visible');
          }
        } catch (_) {}
      }
      setTimeout(zimilSetupCardCheck, 1200);
      (function zimilSetupCardWire() {
        const x = el('zimil-setup-dismiss');
        if (x) x.addEventListener('click', () => {
          const card = el('zimil-setup-card');
          if (card) card.style.display = 'none';
          document.body.classList.remove('zimil-setup-card-visible');
          try { localStorage.setItem('zimil_setup_card_dismissed', '1'); } catch (_) {}
        });
        const r = el('zimil-setup-recheck');
        if (r) r.addEventListener('click', async () => {
          const card = el('zimil-setup-card');
          const txt = el('zimil-setup-text');
          try { localStorage.removeItem('zimil_setup_card_dismissed'); } catch (_) {}
          try {
            const res = await apiFetch('/api/keys/status');
            const d = res.ok ? await res.json() : {};
            const provs = (d && d.providers) || {};
            const anyCfg = Object.values(provs).some((pp) => pp && pp.configured);
            if (anyCfg) {
              if (txt) txt.textContent = '✅ المفتاح وصل — زميل جاهز يشتغل بالذكاء الحقيقي. أهلًا بيك!';
              setTimeout(() => {
                if (card) card.style.display = 'none';
                document.body.classList.remove('zimil-setup-card-visible');
              }, 4000);
            } else if (txt) {
              txt.textContent = 'لسه مفيش مفتاح مضبوط. في Termux اكتب dooz key set GEMINI_API_KEY وحط المفتاح، وبعدين دوس الزر ده تاني.';
            }
          } catch (_) {}
        });
      })();
      // Record 40 ROOT FIX — false "server off" banner: the full health
      // payload (/health/mind) scans providers and can take seconds on a
      // busy phone, so a slow-but-working server used to look dead. Now:
      // (1) a dedicated ultra-light /health/ping drives the online/offline
      // state, (2) a 4s ping timeout, (3) the banner needs FOUR straight
      // failures (~60s of real silence) before it can ever appear, and
      // (4) any success hides it immediately.
      async function zimilPing() {
        if (zimilHealthInFlight) return;
        zimilHealthInFlight = true;
        const ctl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
        const timer = ctl ? setTimeout(() => ctl.abort(), 4000) : null;
        try {
          const opts = { cache: 'no-store' };
          if (ctl) opts.signal = ctl.signal;
          const res = await fetch('/health/ping', opts);
          if (res.ok) { zimilHealthOk(); return; }
          zimilHealthFailed();
        } catch (_) { zimilHealthFailed(); }
        finally {
          if (timer) clearTimeout(timer);
          zimilHealthInFlight = false;
        }
      }
      setInterval(() => {
        if (document.visibilityState !== 'hidden' && navigator.onLine) zimilPing();
      }, 15000);
      setInterval(zimilSyncPack, 5 * 60 * 1000);
      zimilSyncPack();

      // Offline knowledge pack (record 25): while online we cache a compact
      // per-account pack (verified lessons + profile) so ZiMiL keeps answering
      // from the user's own saved data with server/internet down. Anything
      // that truly needs the server is queued and flushed on reconnect.
      function zimilPackRead() {
        try { const pk = JSON.parse(localStorage.getItem('zimil_pack') || 'null'); return (pk && Array.isArray(pk.lessons)) ? pk : null; } catch (_) { return null; }
      }
      async function zimilSyncPack() {
        if (!navigator.onLine) return;
        try {
          const res = await fetch('/api/offline-pack');
          if (!res.ok) return;
          const pack = await res.json();
          if (pack && pack.ok) {
            try { localStorage.setItem('zimil_pack', JSON.stringify(pack)); } catch (_) {
              try { localStorage.setItem('zimil_pack', JSON.stringify(Object.assign({}, pack, { lessons: (pack.lessons || []).slice(0, 60) }))); } catch (_) {}
            }
            zimilSyncUpgradeBtn(pack);
          }
        } catch (_) {}
      }
      function zimilPurgeLocal() {
        try { localStorage.removeItem('zimil_pack'); } catch (_) {}
        try { localStorage.removeItem('zimil_outbox'); } catch (_) {}
      }
      function zimilNormAr(t) {
        return String(t || '').toLowerCase().replace(/[ً-ٰٟ]/g, '').replace(/ـ/g, '').replace(/[إأآ]/g, 'ا').replace(/ة/g, 'ه').replace(/\s+/g, ' ').trim();
      }
      function zimilOfflineAnswer(text) {
        const q = zimilNormAr(text);
        if (!q) return '';
        if (/^(سلام|اهلا|هاي|صباح الخير|مساء الخير)/.test(q) || (q.length <= 14 && /(عامل ايه|اخبارك|ازيك|حمدلله|hello|hi)/.test(q))) {
          return 'أهلاً بيك! 👋 السيرفر فاصل دلوقتي، بس أنا معاك من ذاكرة جهازك — اسألني عن أي معلومة محفوظة عندك (دروسك وملفك جاهزين)، وأي حاجة محتاجة السيرفر هحفظها وتتنفذ أول ما يرجع بكامل القوة.';
        }
        const pack = zimilPackRead();
        if (!pack || !pack.lessons || !pack.lessons.length) return '';
        const qt = new Set(q.split(' ').filter((w) => w.length > 2));
        let best = null; let bestScore = 0;
        for (const l of pack.lessons) {
          const hay = zimilNormAr((l.title || '') + ' ' + (l.fix || ''));
          let score = 0;
          qt.forEach((w) => { if (hay.indexOf(w) >= 0) score += 1; });
          if (score > bestScore) { bestScore = score; best = l; }
        }
        if (best && bestScore >= Math.min(2, qt.size)) {
          return 'لقيت دي في ذاكرتك المحفوظة على جهازك:\n' + (best.title ? '• ' + best.title + '\n' : '') + (best.fix || '');
        }
        return '';
      }
      function zimilSyncUpgradeBtn(pack) {
        const b = el('zimil-name-upgrade');
        if (!b) return;
        const nm = (pack && pack.assistant_name) || state.assistantName || '';
        b.style.display = (nm === 'ZiMiL') ? '' : 'none';
      }
      (function _bindNameUpgrade() {
        const b = el('zimil-name-upgrade');
        if (!b) return;
        b.onclick = async () => {
          if (!window.confirm('«ZiMiLK DoOoZ» اسم نهائي — ما ينفعش يرجع بعده لـ ZiMiL أبداً (إلا بحذف الحساب). متأكد؟')) return;
          try {
            const { data } = await regPost('/api/auth/assistant-name', { name: 'ZiMiLK DoOoZ' });
            if (data && data.ok) {
              state.assistantName = 'ZiMiLK DoOoZ';
              applyAssistantName('ZiMiLK DoOoZ');
              b.style.display = 'none';
              toast('تم — اسم المساعد دلوقتي ZiMiLK DoOoZ (نهائي).');
            }
          } catch (_) { toast('حصلت مشكلة — جرّب تاني.'); }
        };
      })();
      // Owner power auto-off (record 25): idle 10 minutes, or the page is
      // closed/reloaded/hidden away -> revoke the owner session server-side
      // and wipe local owner-scoped data (pack + outbox).
      (function _ownerAutoOff() {
        let _idleTimer = null;
        const _reset = () => {
          if (_idleTimer) clearTimeout(_idleTimer);
          _idleTimer = setTimeout(async () => {
            if (state.isOwner) {
              try { await fetch('/api/auth/logout', { method: 'POST' }); } catch (_) {}
              zimilPurgeLocal();
              location.reload();
            }
          }, 10 * 60 * 1000);
        };
        ['pointerdown', 'keydown', 'touchstart'].forEach((ev) => window.addEventListener(ev, _reset, { passive: true }));
        _reset();
        window.addEventListener('pagehide', () => {
          if (state.isOwner) {
            try { navigator.sendBeacon('/api/auth/logout', ''); } catch (_) {}
            zimilPurgeLocal();
          }
        });
      })();

      // Record 32c: stop-anytime + resume-from-checkpoint (strict owner rule).
      const stopGenBtn = el('btn-stop-gen');
      const setStopUI = (on) => { if (stopGenBtn) stopGenBtn.style.display = on ? '' : 'none'; };
      if (stopGenBtn) stopGenBtn.onclick = async () => {
        stopSpeaking();
        try {
          await apiFetch('/api/chat/stop', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ chat_id: state.chatId || '' }),
          });
        } catch (_) {}
        toast('⏹ بنوقف زميل عند أقرب نقطة آمنة وهنحفظ مكان المهمة…');
      };
      const resumePausedChat = async (instruction) => {
        try {
          const res = await apiFetch('/api/chat/resume', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ chat_id: state.chatId || '', instruction: instruction || '' }),
          });
          const d = await res.json().catch(() => ({}));
          if (d.reply) addMessageElement('model', d.reply);
          await loadChats(false);
          toast(d.stopped ? '⏸️ وقفت تاني واتحفظ مكانها' : '✅ كملت المهمة من مكان ما وقفت بالظبط');
        } catch (_) {
          toast('⚠️ تعذر الاستئناف دلوقتي');
        }
        checkPausedBanner();
      };
      let _pausedSeenTs = 0;
      const checkPausedBanner = async () => {
        try {
          if (!state.chatId || state.sending) return;
          const res = await apiFetch('/api/chat/checkpoint?chat_id=' + encodeURIComponent(state.chatId));
          const d = await res.json().catch(() => ({}));
          const cp = d.checkpoint;
          let banner = el('zimil-paused-banner');
          if (!cp) { if (banner) banner.remove(); return; }
          if (_pausedSeenTs === cp.updated_at && banner) return;
          _pausedSeenTs = cp.updated_at;
          if (!banner) {
            banner = document.createElement('div');
            banner.id = 'zimil-paused-banner';
            banner.className = 'zimil-paused-banner';
            chatBox.prepend(banner);
          }
          banner.innerHTML = '';
          const _t = document.createElement('span');
          _t.textContent = '⏸️ فيه مهمة واقفة محفوظة: ' + String(cp.prompt || '').slice(0, 80);
          const _b = document.createElement('button');
          _b.type = 'button';
          _b.className = 'meta-action';
          _b.textContent = '▶ كمّل من مكان ما وقف';
          _b.onclick = () => { banner.remove(); resumePausedChat(''); };
          const _x = document.createElement('button');
          _x.type = 'button';
          _x.className = 'meta-action';
          _x.textContent = 'إخفاء';
          _x.onclick = () => banner.remove();
          banner.appendChild(_t);
          banner.appendChild(_b);
          banner.appendChild(_x);
        } catch (_) {}
      };
      setInterval(checkPausedBanner, 20000);

      async function sendMessage() {
        const text = promptInput.value.trim();
        if (!text || state.sending) return;
        const guestSwitch = detectGuestModeText(text);
        if (guestSwitch) {
          promptInput.value = '';
          autoGrow();
          addMessageElement('user', text);
          const gMode = guestSwitch.mode;
          if (gMode === 'off' && state.guestMode && state.guestMode.active) {
            addMessageElement('model', '🔓 تمام يا زميل — فك قفل وضع الضيف محتاج تأكيد بصمتك (الكاميرا والصوت بيفتحوا دلوقتي).');
          } else if (guestSwitch.scopes && guestSwitch.scopes.length) {
            const gNames = { chat: 'المحادثة', voice: 'الصوت المباشر', memory: 'الذاكرة والدروس', tools: 'الأدوات', pages: 'الصفحات' };
            addMessageElement('model', '🔒 فهمت من كلامك: اللي معاه التليفون هيقدر يستخدم بس: ' + guestSwitch.scopes.map((s) => gNames[s] || s).join('، ') + ' — وأي حاجة تانية ممنوعة. حدّدتهم لك في إعدادات المالك ← «وضع الضيف» تحت — دوس زر التفعيل وأكّد ببصمتك (كاميرا+صوت) وهيشتغل على طول.');
          } else {
            addMessageElement('model', '🔒 وضع الضيف: حدّد الأماكن المسموحة وفعّله من إعدادات المالك ← «وضع الضيف» (التفعيل والفك ببصمتك). فتحتها لك دلوقتي.');
          }
          await handleGuestPhrase(gMode, guestSwitch.scopes);
          return;
        }
        const ownerSwitch = detectOwnerModeText(text);
        if (ownerSwitch) {
          promptInput.value = '';
          autoGrow();
          addMessageElement('user', text);
          if (ownerSwitch === 'off') {
            addMessageElement('model', '👤 تمام — رجعنا لوضع المستخدم. بمسح جلسة المالك من الجهاز دلوقتي (بياناتك محفوظة على السيرفر أماناً).');
            await fetch('/api/auth/logout', { method: 'POST' }).catch(() => {});
            zimilPurgeLocal();
            state.activeMessages = []; state.chats = []; state.githubRepo = '';
            updateGithubBadge();
            renderWelcome();
            await boot();
            return;
          }
          if (ownerSwitch === 'reset') {
            addMessageElement('model', '🔒 كل بيانات اعتماد المالك تُدار من Termux فقط: أوقف السيرفر بالأمر dooz stop، ثم استخدم dooz owner password لكلمة مرور الدخول، وdooz owner phrase لكلمة التعرف، وdooz owner mode لإعادة ضبط الوجه والصوت وربط الجهاز، أو dooz owner reset لإعادة ضبط كلمة المرور والوضع معاً. حسابك وبياناتك ستظل محفوظة.');
            return;
          }
          addMessageElement('model', '🔑 تمام يا زميل — اكتب كلمة التعرف كتابةً، والكاميرا والمايك بيفتحوا مع بعض ويتأكدوا مع بعض، وهيتفعّل فوراً.');
          const phraseCard = el('owner-phrase-card'); if (phraseCard) phraseCard.style.display = '';
          openModal('modal-auth');
          await bioStart('owner_on');
          const phraseInput = el('auth-phrase-input'); if (phraseInput) phraseInput.focus();
          return;
        }
        if (chatBox.querySelector('.welcome-card')) {
          chatBox.innerHTML = '';
        }

        state.sending = true;
        sendBtn.disabled = true;
        setStopUI(true);
        promptInput.value = '';
        autoGrow();

        addMessageElement('user', text);
        const botRef = addMessageElement('model', 'جاري التفكير والتنفيذ...');
        const liveSteps = [];
        let accumulated = '';
        let usedSegTts = false;
        if (state.voiceOut) {
          liveSegCtx = { bubble: botRef.bubble, getText: () => accumulated, done: false };
        }
        upsertStepsBox(botRef.row, botRef.bubble, liveSteps, true);

        try {
          const res = await apiFetch('/chat/stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ prompt: text, voice: Boolean(state.voiceOut), open_id: zimilOpenId58() }),
          });
          if (!res.ok || !res.body) {
            const errData = await res.json().catch(() => ({}));
            throw new Error(errData.error || 'فشل الاتصال بالسيرفر');
          }

          const reader = res.body.getReader();
          const decoder = new TextDecoder('utf-8');
          let buffer = '';
          let finalMeta = null;

          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const blocks = buffer.split('\n\n');
            buffer = blocks.pop() || '';
            for (const block of blocks) {
              let eventName = 'message';
              let dataLine = '';
              for (const line of block.split('\n')) {
                if (line.startsWith('event:')) eventName = line.slice(6).trim();
                else if (line.startsWith('data:')) dataLine += line.slice(5).trim();
              }
              if (!dataLine) continue;
              const payload = JSON.parse(dataLine);
              if (eventName === 'step') {
                const idx = liveSteps.findIndex((s) => s.id === payload.id);
                if (idx >= 0) liveSteps[idx] = payload;
                else liveSteps.push(payload);
                upsertStepsBox(botRef.row, botRef.bubble, liveSteps, true);
                chatBox.scrollTop = chatBox.scrollHeight;
              } else if (eventName === 'thinking') {
                const tb = attachThinkingBox(botRef.row, botRef.bubble, payload.text || '');
                if (tb) tb.open = true;
                chatBox.scrollTop = chatBox.scrollHeight;
              } else if (eventName === 'delta') {
                accumulated += payload.text || '';
                botRef.bubble.dataset.raw = accumulated;
                if (liveSegCtx && !liveSegCtx.done) renderStreamBubble();
                else renderMarkdownSafe(botRef.bubble, accumulated);
                chatBox.scrollTop = chatBox.scrollHeight;
              } else if (eventName === 'tts_audio') {
                ttsAudioCache.set(payload.index, payload);
              } else if (eventName === 'tts_segment') {
                usedSegTts = true;
                enqueueTtsSeg(payload);
              } else if (eventName === 'done') {
                accumulated = payload.reply || accumulated;
                finalMeta = payload.meta || null;
                botRef.bubble.dataset.raw = accumulated;
                renderMarkdownSafe(botRef.bubble, accumulated);
                if (payload.github_repo !== undefined) {
                  state.githubRepo = payload.github_repo || '';
                  updateGithubBadge();
                }
                const doneSteps = (finalMeta && Array.isArray(finalMeta.steps) && finalMeta.steps.length) ? finalMeta.steps : liveSteps;
                if (doneSteps.length) {
                  upsertStepsBox(botRef.row, botRef.bubble, doneSteps, false);
                }
                if (finalMeta) {
                  if (finalMeta.thinking) {
                    attachThinkingBox(botRef.row, botRef.bubble, finalMeta.thinking);
                  }
                  populateMetaFooter(botRef.footer, finalMeta);
                  if (finalMeta.learned_candidates) {
                    loadHealth();
                    loadOwnerMemoryPanel();
                    toast('تعلّم النظام ' + finalMeta.learned_candidates + ' درساً جديداً بانتظار اعتمادك');
                  }
                }
                if (liveSegCtx) liveSegCtx.done = true;
                if (!usedSegTts) speakEgyptian(accumulated, false);
                zimilHealthFailures = 0;
                zimilShowOfflineBanner(false);
              } else if (eventName === 'stopped') {
                abortTtsSegs();
                liveSegCtx = null;
                accumulated = payload.reply || accumulated;
                botRef.bubble.dataset.raw = accumulated;
                renderMarkdownSafe(botRef.bubble, accumulated);
                if (liveSteps.length) upsertStepsBox(botRef.row, botRef.bubble, liveSteps, false);
                toast('⏸️ اتحفظ مكان المهمة — ابعت «كمّل» أو أي تعديل وهكمل من مكان ما وقفت');
              } else if (eventName === 'error') {
                throw new Error(payload.error || 'خطأ غير متوقع');
              }
            }
          }
          await loadChats(false);
        } catch (err) {
          if (err && err.name === 'TypeError') {
            zimilShowOfflineBanner(true);
            const _off = zimilOfflineAnswer(text);
            if (_off) {
              botRef.bubble.textContent = _off + '\n\n(من ذاكرة جهازك الأوفلاين — السيرفر فاصل دلوقتي، وكل بياناتك هتتحدث أول ما يرجع.)';
            } else {
              zimilQueueOffline(text);
              botRef.bubble.textContent = '⚠️ السيرفر فاصل دلوقتي — طلبك محتاج السيرفر فحفظته، وهيتنفذ بكامل القوة أول ما يرجع لوحده (في انتظار التنفيذ: ' + zimilOutboxRead().length + '). اسألني عن أي معلومة محفوظة عندك في الوقت ده.';
            }
          } else {
            botRef.bubble.textContent = err.message || 'حصل خطأ في الاتصال بالسيرفر.';
          }
          botRef.bubble.dataset.raw = botRef.bubble.textContent;
        } finally {
          state.sending = false;
          sendBtn.disabled = false;
          setStopUI(false);
          chatBox.scrollTop = chatBox.scrollHeight;
        }
      }

      async function loadHealth() {
        if (zimilHealthInFlight) return;
        zimilHealthInFlight = true;
        const _ctl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
        const _timer = _ctl ? setTimeout(() => _ctl.abort(), 8000) : null;
        try {
          const _opts = { cache: 'no-store' };
          if (_ctl) _opts.signal = _ctl.signal;
          const res = await fetch('/health/mind', _opts);
          if (!res.ok) { zimilHealthFailed(); return; }
          const data = await res.json();
          state.mode = data.mode || 'demo';
          el('mode-dot').classList.toggle('live', state.mode === 'live');
          const ver = data.version ? (' • v' + data.version) : '';
          el('mode-label').textContent = (state.mode === 'live' ? 'حي' : 'معاينة') + ver;
          zimilHealthOk();
          state.pendingLessons = data.pending_lessons || 0;
          el('mem-stats-badge').textContent = (data.verified_lessons !== undefined ? data.verified_lessons : (data.lessons || 0)) + ' موثّق';
          el('btn-memory').textContent = state.pendingLessons > 0 ? ('الذاكرة (' + state.pendingLessons + ')') : 'الذاكرة';
        } catch (err) {
          zimilHealthFailed();
        } finally {
          if (_timer) clearTimeout(_timer);
          zimilHealthInFlight = false;
        }
      }

      async function loadChats(rerender = true) {
        try {
          const res = await apiFetch('/api/chats');
          if (!res.ok) return;
          const data = await res.json();
          state.activeId = data.active_id;
          state.chats = data.chats || [];
          const act = data.active_chat || {};
          state.activeMessages = act.messages || [];
          state._msgWindow = 25; state._msgShown = 0; // Record 43: fresh window per load
          state.githubRepo = act.github_repo || '';
          state.ghBrowseBranch = act.github_branch || '';
          updateGithubBadge();
          renderChatsList();
          if (rerender) renderActiveMessages();
        } catch (err) {}
      }

      function renderProjectPicker() {
        // Record 40: «اختيار المشروع» — projects derived from the chats'
        // GitHub repos («عام» = no repo). Picking one filters the list and
        // switches to that project's most recent chat in one tap.
        const host = el('chat-project-picker');
        if (!host) return;
        const names = [...new Set((state.chats || []).map((c) => c.github_repo || 'عام'))].sort();
        if (!host.dataset.built || host.dataset.count !== String(names.length)) {
          host.innerHTML = '';
          host.dataset.built = '1';
          host.dataset.count = String(names.length);
          for (const name of names) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'proj-chip';
            b.textContent = '🗂️ ' + name;
            b.dataset.project = name;
            b.onclick = () => {
              const first = (state.chats || []).find((c) => (c.github_repo || 'عام') === name);
              if (first) {
                apiFetch('/api/chats/switch', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ id: first.id }),
                }).then(async () => { await loadChats(true); });
              }
              host.querySelectorAll('.proj-chip').forEach((x) => x.classList.toggle('active', x === b));
            };
            host.appendChild(b);
          }
        } else {
          host.querySelectorAll('.proj-chip').forEach((x) => {
            const act = (state.chats || []).find((c) => c.id === state.activeId);
            x.classList.toggle('active', !!act && (act.github_repo || 'عام') === x.dataset.project);
          });
        }
      }

      function renderChatsList() {
        renderProjectPicker();
        const list = el('chats-list');
        const q = (el('chat-search').value || '').trim().toLowerCase();
        list.innerHTML = '';
        const filtered = state.chats.filter((c) => !q || String(c.title || '').toLowerCase().includes(q));
        if (!filtered.length) {
          const empty = document.createElement('p');
          empty.className = 'small-muted';
          empty.textContent = 'لا توجد محادثات مطابقة.';
          list.appendChild(empty);
          return;
        }
        for (const c of filtered) {
          const card = document.createElement('div');
          card.className = 'card' + (c.id === state.activeId ? ' active' : '');
          card.style.cursor = 'pointer';
          card.onclick = async () => {
            await apiFetch('/api/chats/switch', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ id: c.id }),
            });
            await loadChats(true);
            closeAll();
          };
          const title = document.createElement('strong');
          title.style.cssText = 'font-size:0.88rem;color:#f1f5f9;line-height:1.4;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;';
          title.textContent = (c.id === state.activeId ? '● ' : '') + (c.title || 'محادثة');
          const row = document.createElement('div');
          row.className = 'card-row';
          row.style.cssText = 'align-items:center;gap:6px;flex-wrap:wrap;';
          const metaWrap = document.createElement('div');
          metaWrap.style.cssText = 'display:flex;gap:5px;flex-wrap:wrap;align-items:center;min-width:0;';
          const cntPill = document.createElement('span');
          cntPill.className = 'chat-card-meta-pill';
          cntPill.textContent = '💬 ' + (c.message_count || 0);
          metaWrap.appendChild(cntPill);
          if (c.github_repo) {
            const repoPill = document.createElement('span');
            repoPill.className = 'chat-card-meta-pill repo';
            repoPill.dir = 'ltr';
            repoPill.textContent = '📁 ' + c.github_repo;
            metaWrap.appendChild(repoPill);
          }
          // Record 40: project picker groups inside the chat list — every
          // chat belongs to a project (its GitHub repo, or «عام») and the
          // header shows the current project so switching is one tap.
          const projName = c.github_repo || 'عام';
          const projPill = document.createElement('span');
          projPill.className = 'chat-card-meta-pill project';
          projPill.textContent = '🗂️ ' + projName;
          metaWrap.appendChild(projPill);
          const actions = document.createElement('div');
          actions.style.cssText = 'display:flex;gap:5px;flex-shrink:0;';

          const renameBtn = document.createElement('button');
          renameBtn.type = 'button';
          renameBtn.className = 'chat-card-ico-btn';
          renameBtn.title = 'إعادة تسمية';
          renameBtn.setAttribute('aria-label', 'إعادة تسمية');
          renameBtn.textContent = '✎';
          renameBtn.onclick = async (ev) => {
            ev.stopPropagation();
            const next = prompt('اكتب الاسم الجديد للمحادثة:', c.title || '');
            if (!next || !next.trim()) return;
            await apiFetch('/api/chats/rename', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ id: c.id, title: next.trim() }),
            });
            await loadChats(false);
          };

          const delBtn = document.createElement('button');
          delBtn.type = 'button';
          delBtn.className = 'chat-card-ico-btn danger';
          delBtn.title = 'حذف المحادثة';
          delBtn.setAttribute('aria-label', 'حذف المحادثة');
          delBtn.textContent = '🗑';
          delBtn.onclick = async (ev) => {
            ev.stopPropagation();
            await apiFetch('/api/chats/delete', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ id: c.id }),
            });
            await loadChats(true);
          };

          actions.appendChild(renameBtn);
          actions.appendChild(delBtn);
          row.appendChild(metaWrap);
          row.appendChild(actions);
          card.appendChild(title);
          card.appendChild(row);
          list.appendChild(card);
        }
      }

      async function createNewChat() {
        await apiFetch('/api/chats/new', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: '{}',
        });
        state.githubRepo = '';
        state.ghBrowsePath = '';
        state.ghBrowseBranch = '';
        state.ghActiveFilePath = '';
        if (el('gh-browser-card')) el('gh-browser-card').style.display = 'none';
        if (el('gh-file-card')) el('gh-file-card').style.display = 'none';
        if (el('gh-repo-input')) el('gh-repo-input').value = '';
        await loadChats(true);
        closeAll();
        toast('تم فتح صفحة جديدة مستقلة (بدون مستودع مرتبط)');
      }

      // Record 32: owner-private chat «أنا وزميلي» (owner-only, chat_id owner-*).
      window.zimilOpenOwnerChat = async () => {
        const cid = 'owner-private-' + Date.now();
        await apiFetch('/api/chats/new', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ chat_id: cid, title: '💬 أنا وزميلي' }),
        });
        state.githubRepo = '';
        state.ghBrowsePath = '';
        state.ghBrowseBranch = '';
        state.ghActiveFilePath = '';
        if (el('gh-browser-card')) el('gh-browser-card').style.display = 'none';
        if (el('gh-file-card')) el('gh-file-card').style.display = 'none';
        if (el('gh-repo-input')) el('gh-repo-input').value = '';
        await loadChats(true);
        closeAll();
        toast('💬 غرفة «أنا وزميلي» الخاصة اتفتحت — كلامك هنا بينك وبين زميل بس');
      };

      // Record 32b: open (or create) a FIXED owner thread by id — e.g. reports review room.
      window.zimilOpenThread = async (chatId, title) => {
        const hdrs = { 'Content-Type': 'application/json' };
        let sw = await (await apiFetch('/api/chats/switch', { method: 'POST', headers: hdrs, body: JSON.stringify({ id: chatId }) })).json().catch(() => ({}));
        if (sw.active_id && sw.active_id !== chatId) {
          await apiFetch('/api/chats/new', { method: 'POST', headers: hdrs, body: JSON.stringify({ chat_id: chatId, title: title || chatId }) });
          sw = await (await apiFetch('/api/chats/switch', { method: 'POST', headers: hdrs, body: JSON.stringify({ id: chatId }) })).json().catch(() => ({}));
        }
        state.githubRepo = '';
        state.ghBrowsePath = '';
        state.ghBrowseBranch = '';
        state.ghActiveFilePath = '';
        if (el('gh-browser-card')) el('gh-browser-card').style.display = 'none';
        if (el('gh-file-card')) el('gh-file-card').style.display = 'none';
        if (el('gh-repo-input')) el('gh-repo-input').value = '';
        await loadChats(true);
        closeAll();
        toast('💬 اتفتحت الغرفة الخاصة');
      };

      async function loadModels() {
        try {
          const res = await apiFetch('/api/models');
          if (!res.ok) return;
          const data = await res.json();
          state.models = data.models || [];
          state.activeModel = data.active_model || '';
          const sel = el('model-select');
          sel.innerHTML = '';
          for (const m of state.models) {
            const opt = document.createElement('option');
            opt.value = m.id;
            const flag = m.configured ? '● ' : '○ ';
            opt.textContent = flag + (m.label || m.id);
            if (m.id === state.activeModel) opt.selected = true;
            sel.appendChild(opt);
          }
        } catch (err) {}
      }

      let cachedToolsList = [];
      let toolsFilterMode = 'all';

      function renderToolsCatalog() {
        const list = el('tools-list');
        if (!list) return;
        const q = (el('tools-search-input')?.value || '').trim().toLowerCase();
        const filtered = cachedToolsList.filter((t) => {
          if (toolsFilterMode === 'read_only' && t.permission !== 'read_only') return false;
          if (toolsFilterMode === 'write' && t.permission === 'read_only') return false;
          if (!q) return true;
          return (t.name || '').toLowerCase().includes(q) || (t.description || '').toLowerCase().includes(q);
        });
        list.innerHTML = '';
        if (!filtered.length) {
          const empty = document.createElement('p');
          empty.className = 'small-muted';
          empty.textContent = 'لا توجد أدوات مطابقة للبحث.';
          list.appendChild(empty);
          return;
        }
        for (const t of filtered) {
            const card = document.createElement('div');
            card.className = 'card';
            const row = document.createElement('div');
            row.className = 'card-row';
            const nameEl = document.createElement('strong');
            nameEl.style.fontSize = '0.84rem';
            nameEl.dir = 'ltr';
            nameEl.textContent = t.name;

            const right = document.createElement('div');
            right.style.display = 'flex';
            right.style.alignItems = 'center';
            right.style.gap = '6px';
            const badge = document.createElement('span');
            badge.className = 'badge' + (t.permission !== 'read_only' ? ' write' : '');
            badge.textContent = t.permission === 'read_only' ? 'قراءة' : 'كتابة';
            const chk = document.createElement('input');
            chk.type = 'checkbox';
            chk.checked = Boolean(t.enabled);
            chk.onchange = async () => {
              await apiFetch('/api/tools/toggle', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name: t.name, enabled: chk.checked }),
              });
              toast(chk.checked ? 'تم تفعيل ' + t.name : 'تم تعطيل ' + t.name);
            };
            right.appendChild(badge);
            right.appendChild(chk);
            row.appendChild(nameEl);
            row.appendChild(right);

            const desc = document.createElement('p');
            desc.className = 'small-muted';
            desc.textContent = t.description;
            const origin = document.createElement('span');
            origin.className = 'small-muted';
            origin.style.fontSize = '0.7rem';
            origin.textContent = 'المصدر: ' + t.origin;
            card.appendChild(row);
            card.appendChild(desc);
            card.appendChild(origin);
            list.appendChild(card);
        }
      }

      async function loadTools() {
        try {
          const res = await apiFetch('/api/tools');
          if (!res.ok) return;
          const data = await res.json();
          cachedToolsList = data.tools || [];
          const cntBadge = el('tools-count-badge');
          if (cntBadge) cntBadge.textContent = cachedToolsList.length + ' أداة ←';
          renderToolsCatalog();
        } catch (err) {}
      }

      async function runToolPreview(name, args) {
        const res = await apiFetch('/api/tools/run', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name, args: args || {} }),
        });
        const data = await res.json();
        el('tools-output').style.display = 'block';
        el('tools-output-pre').textContent = JSON.stringify(data, null, 2);
        return data;
      }

      function categoryLabel(kind) {
        if (state.memCategories && state.memCategories[kind]) return state.memCategories[kind];
        const fallback = {
          lesson: 'درس',
          bug: 'خطأ وإصلاح',
          github: 'GitHub',
          architecture: 'معمارية',
          prompt: 'توجيه جاهز',
          security: 'أمان',
          tool: 'أداة',
        };
        return fallback[kind] || kind || 'درس';
      }

      function applyCategories(cats) {
        if (!Array.isArray(cats)) return;
        const map = {};
        for (const c of cats) {
          if (c && c.id) map[c.id] = c.label || c.id;
        }
        state.memCategories = map;
      }

      function updateMemStatsUI(stats) {
        const verifiedCount = stats.verified !== undefined ? stats.verified : (stats.lessons || 0);
        const candidateCount = stats.candidates || 0;
        const staleCount = stats.needs_review_count !== undefined ? stats.needs_review_count : (stats.stale_count || 0);
        const usesCount = stats.total_uses || 0;
        state.pendingLessons = candidateCount;
        state.staleLessons = staleCount;
        el('mem-count-verified').textContent = String(verifiedCount);
        el('mem-count-candidate').textContent = String(candidateCount);
        if (el('mem-count-stale')) el('mem-count-stale').textContent = String(staleCount);
        el('mem-stats-badge').textContent = verifiedCount + ' موثّق • ' + (stats.cache_entries || 0) + ' كاش';
        el('btn-memory').textContent = candidateCount > 0 ? ('الذاكرة (' + candidateCount + ')') : 'الذاكرة';
        el('om-verified').textContent = verifiedCount + ' موثّق';
        el('om-pending').textContent = candidateCount + ' للمراجعة';
        el('om-uses').textContent = usesCount + ' استخدام';
      }

      function updateMemTabUI() {
        el('mem-tab-verified').classList.toggle('active', state.memTab === 'verified');
        el('mem-tab-candidate').classList.toggle('active', state.memTab === 'candidate');
        if (el('mem-tab-stale')) {
          el('mem-tab-stale').classList.toggle('active', state.memTab === 'stale');
          el('mem-tab-stale').style.display = state.isOwner ? '' : 'none';
        }
        const candTab = el('mem-tab-candidate');
        if (candTab) candTab.style.display = state.isOwner ? '' : 'none';
        if (el('mem-backup-card')) el('mem-backup-card').style.display = state.isOwner ? 'flex' : 'none';
      }

      async function verifyMemoryLesson(id, opts) {
        const body = Object.assign({ id }, opts || {});
        const vRes = await apiFetch('/api/memory/verify', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        if (vRes.ok) {
          toast(body.merge_into_id ? 'تم دمج الدرس مع الموثّق القديم' : (body.replace_id ? 'تم استبدال الدرس القديم' : 'تم اعتماد الدرس في الذاكرة الموثّقة'));
          await Promise.all([loadOwnerMemoryPanel(), el('drawer-memory').classList.contains('open') ? loadMemory() : Promise.resolve()]);
        } else {
          const err = await vRes.json().catch(() => ({}));
          toast(err.error || 'تعذر اعتماد الدرس');
        }
      }

      async function voteMemoryLesson(id, vote) {
        const res = await apiFetch('/api/memory/feedback', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id, vote }),
        });
        if (res.ok) {
          toast(vote === 'reviewed' ? 'تم تأكيد صلاحية الدرس' : 'تم تسجيل تقييمك');
          await Promise.all([loadOwnerMemoryPanel(), el('drawer-memory').classList.contains('open') ? loadMemory() : Promise.resolve()]);
        } else {
          const err = await res.json().catch(() => ({}));
          toast(err.error || 'تعذر تسجيل التقييم');
        }
      }

      function buildConflictBox(item) {
        const conf = item && item.conflicts;
        if (!conf || conf.status === 'clean' || !Array.isArray(conf.matches) || !conf.matches.length) return null;
        const top = conf.matches[0];
        const box = document.createElement('div');
        box.className = 'conflict-box' + (conf.status === 'similar' ? ' similar' : '');
        const head = document.createElement('div');
        head.style.fontWeight = '700';
        const lbl = conf.status === 'conflict' ? '⚠️ تعارض محتمل مع درس موثّق' : (conf.status === 'duplicate' ? '⚠️ درس مكرر تقريباً' : 'ℹ️ درس مشابه موجود');
        head.textContent = lbl + ' (' + Math.round((top.similarity || 0) * 100) + '%)';
        const desc = document.createElement('div');
        desc.className = 'small-muted';
        desc.textContent = 'القديم: «' + top.title + '» — ' + (top.reasons ? top.reasons.join('، ') : '') + ' | الحل القديم: ' + top.fix;
        const btns = document.createElement('div');
        btns.style.display = 'flex';
        btns.style.flexWrap = 'wrap';
        btns.style.gap = '4px';
        const mergeBtn = document.createElement('button');
        mergeBtn.type = 'button';
        mergeBtn.className = 'mini-btn';
        mergeBtn.textContent = 'دمج مع القديم';
        mergeBtn.onclick = () => verifyMemoryLesson(item.id, { merge_into_id: top.id });
        const repBtn = document.createElement('button');
        repBtn.type = 'button';
        repBtn.className = 'mini-btn';
        repBtn.textContent = 'استبدال القديم';
        repBtn.onclick = () => verifyMemoryLesson(item.id, { replace_id: top.id });
        const forceBtn = document.createElement('button');
        forceBtn.type = 'button';
        forceBtn.className = 'btn-ok';
        forceBtn.textContent = 'اعتماد رغم ذلك';
        forceBtn.onclick = () => verifyMemoryLesson(item.id, { force: true });
        btns.appendChild(mergeBtn);
        btns.appendChild(repBtn);
        btns.appendChild(forceBtn);
        box.appendChild(head);
        box.appendChild(desc);
        box.appendChild(btns);
        return box;
      }

      async function deleteMemoryLesson(id, isCandidate) {
        const dRes = await apiFetch('/api/memory?id=' + id, { method: 'DELETE' });
        if (dRes.ok) {
          toast(isCandidate ? 'تم رفض الدرس المقترح' : 'تم حذف الدرس');
          await Promise.all([loadOwnerMemoryPanel(), el('drawer-memory').classList.contains('open') ? loadMemory() : Promise.resolve()]);
        } else {
          const err = await dRes.json().catch(() => ({}));
          toast(err.error || 'تعذر الحذف');
        }
      }

      function buildAuditBox(item, onUpdated) {
        const wrap = document.createElement('div');
        wrap.style.cssText = 'margin-top:6px;padding:7px 9px;border-radius:10px;background:rgba(45,212,191,0.08);border:1px solid rgba(45,212,191,0.28);font-size:0.78rem;line-height:1.5;display:flex;flex-direction:column;gap:4px;';

        if (item.plain_summary) {
          const ps = document.createElement('div');
          ps.style.color = '#e2f1ff';
          const lbl = document.createElement('strong');
          lbl.textContent = '💡 ببساطة: ';
          ps.appendChild(lbl);
          ps.appendChild(document.createTextNode(item.plain_summary));
          wrap.appendChild(ps);
        }

        const verdictMap = {
          approve: { text: '✅ أوصي بالاعتماد', cls: 'badge ok' },
          reject: { text: '⛔ أوصي بالرفض', cls: 'badge danger' },
          unsure: { text: '⚠️ مش متأكد — قرارك', cls: 'badge pending' },
          pending: { text: '⏳ جاري الفحص...', cls: 'badge' },
        };
        const head = document.createElement('div');
        head.style.cssText = 'display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:space-between;';
        const left = document.createElement('div');
        left.style.cssText = 'display:flex;align-items:center;gap:5px;flex-wrap:wrap;';
        if (item.audit_verdict && verdictMap[item.audit_verdict]) {
          const vb = document.createElement('span');
          vb.className = verdictMap[item.audit_verdict].cls;
          const pct = item.audit_confidence ? ' ' + item.audit_confidence + '%' : '';
          const rds = item.audit_rounds ? ' • ' + item.audit_rounds + ' جولات' : '';
          vb.textContent = 'التدقيق العلمي: ' + verdictMap[item.audit_verdict].text + pct + rds;
          left.appendChild(vb);
        } else {
          const nb = document.createElement('span');
          nb.className = 'badge';
          nb.textContent = 'التدقيق العلمي: لم يُفحص بعد';
          left.appendChild(nb);
        }
        head.appendChild(left);

        if (state.isOwner) {
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'mini-btn';
          btn.textContent = item.audit_verdict ? '🔍 إعادة الفحص' : '🔍 افحص (5 جولات)';
          btn.onclick = async () => {
            btn.disabled = true;
            btn.textContent = 'جاري الفحص...';
            try {
              const r = await apiFetch('/api/memory/audit', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: item.id, max_rounds: 5 }),
              });
              const d = await r.json().catch(() => ({}));
              if (!r.ok || !d.ok) {
                toast(d.error || 'تعذر الفحص');
              } else {
                toast(d.auto_approved ? 'تم الفحص والاعتماد تلقائياً (تحقق 100%)' : 'انتهى الفحص العلمي (' + (d.rounds || 1) + ' جولات)');
                if (typeof onUpdated === 'function') await onUpdated();
              }
            } catch (_) {
              toast('تعذر الاتصال بخادم الفحص');
            } finally {
              btn.disabled = false;
            }
          };
          head.appendChild(btn);
        }
        wrap.appendChild(head);

        if (item.audit_reason) {
          const rs = document.createElement('div');
          rs.className = 'small-muted';
          rs.textContent = 'السبب: ' + item.audit_reason;
          wrap.appendChild(rs);
        }

        if (Array.isArray(item.audit_sources) && item.audit_sources.length) {
          const srcRow = document.createElement('div');
          srcRow.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px;margin-top:2px;';
          for (const s of item.audit_sources.slice(0, 4)) {
            const u = String(s && s.url || '');
            if (!/^https?:\/\//i.test(u)) continue;
            const a = document.createElement('a');
            a.href = u;
            a.target = '_blank';
            a.rel = 'noopener noreferrer';
            a.className = 'badge';
            a.style.textDecoration = 'none';
            a.textContent = '🔗 ' + String(s.title || u).slice(0, 32);
            srcRow.appendChild(a);
          }
          if (srcRow.childNodes.length) wrap.appendChild(srcRow);
        }
        return wrap;
      }

      async function loadOwnerMemoryPanel() {
        const panel = el('owner-mem-panel');
        if (!panel) return;
        try {
          const res = await apiFetch('/api/memory?status=candidate&limit=5');
          if (!res.ok) return;
          const data = await res.json();
          state.isOwner = data.is_owner !== false;
          applyCategories(data.categories);
          const stats = data.stats || {};
          updateMemStatsUI(stats);
          panel.classList.toggle('show', state.isOwner);
          if (!state.isOwner) return;

          const items = data.items || [];
          const hasPending = (stats.candidates || 0) > 0;
          panel.classList.toggle('has-pending', hasPending);
          const toggleBtn = el('om-toggle-btn');
          toggleBtn.style.display = hasPending ? '' : 'none';
          toggleBtn.textContent = state.ownerPanelCollapsed ? 'عرض المراجعة' : 'إخفاء';

          const list = el('owner-pending-list');
          list.innerHTML = '';
          if (!hasPending || state.ownerPanelCollapsed) return;

          for (const item of items) {
            const card = document.createElement('div');
            card.className = 'pending-inline-card';
            const row = document.createElement('div');
            row.className = 'card-row';

            const titleWrap = document.createElement('div');
            titleWrap.style.display = 'flex';
            titleWrap.style.alignItems = 'center';
            titleWrap.style.gap = '6px';
            titleWrap.style.minWidth = '0';
            titleWrap.style.flexWrap = 'wrap';
            const title = document.createElement('strong');
            title.style.fontSize = '0.82rem';
            title.textContent = item.title;
            const cat = document.createElement('span');
            cat.className = 'badge';
            cat.textContent = categoryLabel(item.kind);
            const src = document.createElement('span');
            src.className = 'badge pending';
            src.textContent = (item.source_model || 'ai') + ' • ' + Math.round((item.confidence !== undefined ? item.confidence : 0.7) * 100) + '%';
            titleWrap.appendChild(title);
            titleWrap.appendChild(cat);
            titleWrap.appendChild(src);

            const actions = document.createElement('div');
            actions.style.display = 'flex';
            actions.style.gap = '4px';
            actions.style.flexShrink = '0';
            const okBtn = document.createElement('button');
            okBtn.type = 'button';
            okBtn.className = 'btn-ok';
            okBtn.textContent = 'اعتماد ✓';
            okBtn.onclick = () => verifyMemoryLesson(item.id);
            const noBtn = document.createElement('button');
            noBtn.type = 'button';
            noBtn.className = 'btn-danger';
            noBtn.textContent = 'رفض ✕';
            noBtn.onclick = () => deleteMemoryLesson(item.id, true);
            actions.appendChild(okBtn);
            actions.appendChild(noBtn);

            row.appendChild(titleWrap);
            row.appendChild(actions);

            const fix = document.createElement('p');
            fix.className = 'small-muted';
            fix.textContent = (item.root_cause ? 'السبب: ' + item.root_cause + ' — ' : '') + 'الحل: ' + item.fix;

            card.appendChild(row);
            card.appendChild(fix);
            card.appendChild(buildAuditBox(item, () => Promise.all([loadOwnerMemoryPanel(), el('drawer-memory').classList.contains('open') ? loadMemory() : Promise.resolve()])));
            const cBoxInline = buildConflictBox(item);
            if (cBoxInline) card.appendChild(cBoxInline);
            if (item.tags) {
              const tRow = document.createElement('div');
              tRow.className = 'tag-row';
              for (const t of String(item.tags).split(',').filter(Boolean)) {
                const chip = document.createElement('span');
                chip.className = 'tag-chip';
                chip.textContent = '#' + t;
                tRow.appendChild(chip);
              }
              card.appendChild(tRow);
            }
            list.appendChild(card);
          }

          if ((stats.candidates || 0) > items.length) {
            const more = document.createElement('button');
            more.type = 'button';
            more.className = 'mini-btn';
            more.textContent = 'عرض كل الدروس المنتظرة (' + stats.candidates + ')';
            more.onclick = async () => {
              state.memTab = 'candidate';
              await loadMemory();
              openDrawer('drawer-memory');
            };
            list.appendChild(more);
          }
        } catch (err) {}
      }

      async function handleMemoryImportFile(file) {
        if (!file) return;
        try {
          const text = await file.text();
          const parsed = JSON.parse(text);
          const payload = Array.isArray(parsed) ? { items: parsed } : parsed;
          const res = await apiFetch('/api/memory/import', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok || !data.ok) {
            toast(data.error || 'تعذر استيراد ملف الذاكرة');
            return;
          }
          toast('تم استيراد ' + (data.imported || 0) + ' درساً للمراجعة (تخطّى ' + (data.skipped_duplicates || 0) + ' مكرر)');
          state.memTab = 'candidate';
          state.ownerPanelCollapsed = false;
          await Promise.all([loadOwnerMemoryPanel(), el('drawer-memory').classList.contains('open') ? loadMemory() : Promise.resolve()]);
        } catch (err) {
          toast('ملف JSON غير صالح');
        } finally {
          el('mem-import-file').value = '';
        }
      }

      function renderTagChips(tags) {
        const container = el('mem-tag-chips');
        if (!container) return;
        container.innerHTML = '';
        const list = Array.isArray(tags) ? tags : [];
        if (!list.length && !state.memTagFilter) return;
        if (state.memTagFilter) {
          const clearChip = document.createElement('button');
          clearChip.type = 'button';
          clearChip.className = 'tag-chip active';
          clearChip.textContent = '✕ #' + state.memTagFilter;
          clearChip.onclick = () => { state.memTagFilter = ''; loadMemory(); };
          container.appendChild(clearChip);
        }
        for (const t of list) {
          if (t === state.memTagFilter) continue;
          const chip = document.createElement('button');
          chip.type = 'button';
          chip.className = 'tag-chip';
          chip.textContent = '#' + t;
          chip.onclick = () => { state.memTagFilter = t; loadMemory(); };
          container.appendChild(chip);
        }
      }

      async function loadMemory() {
        const q = (el('mem-search').value || '').trim();
        const params = new URLSearchParams({ status: state.memTab });
        if (q) params.set('q', q);
        if (state.memKindFilter) params.set('kind', state.memKindFilter);
        if (state.memTagFilter) params.set('tag', state.memTagFilter);
        try {
          const res = await apiFetch('/api/memory?' + params.toString());
          if (!res.ok) return;
          const data = await res.json();
          state.isOwner = data.is_owner !== false;
          if (!state.isOwner && state.memTab === 'candidate') state.memTab = 'verified';
          applyCategories(data.categories);
          updateMemStatsUI(data.stats || {});
          updateMemTabUI();
          renderTagChips(data.tags || []);

          const list = el('memory-list');
          list.innerHTML = '';
          const items = data.items || [];
          if (!items.length) {
            const p = document.createElement('p');
            p.className = 'small-muted';
            p.textContent = state.memTab === 'candidate'
              ? 'لا توجد دروس مقترحة بانتظار الاعتماد.'
              : (state.memTab === 'stale' ? 'لا توجد دروس قديمة أو ضعيفة التقييم حالياً.' : 'لا توجد دروس موثّقة مطابقة.');
            list.appendChild(p);
            return;
          }
          for (const item of items) {
            const card = document.createElement('div');
            card.className = 'card';
            const row = document.createElement('div');
            row.className = 'card-row';
            const title = document.createElement('strong');
            title.style.fontSize = '0.84rem';
            title.textContent = item.title;

            const actions = document.createElement('div');
            actions.style.display = 'flex';
            actions.style.gap = '4px';
            actions.style.flexShrink = '0';

            if (state.isOwner && item.status === 'candidate') {
              const okBtn = document.createElement('button');
              okBtn.type = 'button';
              okBtn.className = 'btn-ok';
              okBtn.textContent = 'اعتماد ✓';
              okBtn.onclick = () => verifyMemoryLesson(item.id);
              actions.appendChild(okBtn);
            }

            if (state.isOwner) {
              const del = document.createElement('button');
              del.type = 'button';
              del.className = 'btn-danger';
              del.textContent = item.status === 'candidate' ? 'رفض ✕' : 'حذف';
              del.onclick = () => deleteMemoryLesson(item.id, item.status === 'candidate');
              actions.appendChild(del);
            }

            row.appendChild(title);
            row.appendChild(actions);

            const badges = document.createElement('div');
            badges.style.display = 'flex';
            badges.style.flexWrap = 'wrap';
            badges.style.gap = '5px';

            const catBadge = document.createElement('span');
            catBadge.className = 'badge';
            catBadge.textContent = categoryLabel(item.kind);
            badges.appendChild(catBadge);

            const srcBadge = document.createElement('span');
            srcBadge.className = 'badge' + (item.status === 'candidate' ? ' pending' : ' ok');
            srcBadge.textContent = item.source_model || 'user';
            badges.appendChild(srcBadge);

            const confPct = Math.round(((item.confidence !== undefined ? item.confidence : 1) * 100));
            const confBadge = document.createElement('span');
            confBadge.className = 'badge';
            confBadge.textContent = 'ثقة ' + confPct + '%';
            badges.appendChild(confBadge);

            if (item.uses && item.uses > 0) {
              const useBadge = document.createElement('span');
              useBadge.className = 'badge';
              useBadge.textContent = 'استُخدم ' + item.uses;
              badges.appendChild(useBadge);
            }

            const fix = document.createElement('p');
            fix.className = 'small-muted';
            fix.textContent = (item.root_cause ? 'السبب: ' + item.root_cause + ' — ' : '') + 'الحل: ' + item.fix;

            if (item.needs_review) {
              const stB = document.createElement('span');
              stB.className = 'badge danger';
              stB.textContent = item.is_stale ? ('قديم ' + item.age_days + ' يوم') : 'تقييم منخفض';
              badges.appendChild(stB);
            }

            card.appendChild(row);
            card.appendChild(badges);
            card.appendChild(fix);
            card.appendChild(buildAuditBox(item, () => Promise.all([loadMemory(), loadOwnerMemoryPanel()])));

            if (state.isOwner && item.status === 'candidate') {
              const cBox = buildConflictBox(item);
              if (cBox) card.appendChild(cBox);
            }

            if (item.status === 'verified') {
              const fbRow = document.createElement('div');
              fbRow.style.display = 'flex';
              fbRow.style.gap = '6px';
              fbRow.style.flexWrap = 'wrap';
              fbRow.style.alignItems = 'center';
              const upBtn = document.createElement('button');
              upBtn.type = 'button';
              upBtn.className = 'vote-btn';
              upBtn.textContent = '👍 ' + (item.helpful_count || 0);
              upBtn.onclick = () => voteMemoryLesson(item.id, 'helpful');
              const dnBtn = document.createElement('button');
              dnBtn.type = 'button';
              dnBtn.className = 'vote-btn';
              dnBtn.textContent = '👎 ' + (item.unhelpful_count || 0);
              dnBtn.onclick = () => voteMemoryLesson(item.id, 'unhelpful');
              fbRow.appendChild(upBtn);
              fbRow.appendChild(dnBtn);
              if (state.isOwner && item.needs_review) {
                const rvBtn = document.createElement('button');
                rvBtn.type = 'button';
                rvBtn.className = 'btn-ok';
                rvBtn.textContent = 'تأكيد صلاحيته ✓';
                rvBtn.onclick = () => voteMemoryLesson(item.id, 'reviewed');
                fbRow.appendChild(rvBtn);
              }
              card.appendChild(fbRow);
            }

            if (item.tags) {
              const tRow = document.createElement('div');
              tRow.className = 'tag-row';
              for (const t of String(item.tags).split(',').filter(Boolean)) {
                const chip = document.createElement('button');
                chip.type = 'button';
                chip.className = 'tag-chip' + (state.memTagFilter === t ? ' active' : '');
                chip.textContent = '#' + t;
                chip.onclick = () => {
                  state.memTagFilter = state.memTagFilter === t ? '' : t;
                  loadMemory();
                };
                tRow.appendChild(chip);
              }
              card.appendChild(tRow);
            }

            if (item.evidence && item.status === 'candidate') {
              const ev = document.createElement('span');
              ev.className = 'small-muted';
              ev.style.fontSize = '0.7rem';
              ev.textContent = 'الدليل: ' + item.evidence;
              card.appendChild(ev);
            }
            list.appendChild(card);
          }
        } catch (err) {}
      }

      function updateGithubBadge() {
        const sBtn = el('btn-session-repo');
        if (sBtn) {
          sBtn.textContent = state.githubRepo ? ('📁 ' + state.githubRepo) : '📁 ربط مستودع';
          sBtn.classList.toggle('active', Boolean(state.githubRepo));
        }
        const sBadge = el('gh-session-badge');
        if (sBadge) {
          sBadge.textContent = state.githubRepo || 'غير مرتبط';
          sBadge.classList.toggle('ok', Boolean(state.githubRepo));
        }
        const uBtn = el('gh-session-unlink-btn');
        if (uBtn) uBtn.style.display = state.githubRepo ? '' : 'none';
        const badge = el('gh-linked-badge');
        if (badge) {
          badge.textContent = state.githubRepo || 'غير مرتبط';
          badge.classList.toggle('ok', Boolean(state.githubRepo));
        }
        const input = el('gh-repo-input');
        if (input) input.value = state.githubRepo || '';
        const uInput = el('gh-user-input');
        if (uInput && !uInput.value && state.githubUsername) uInput.value = state.githubUsername;
        const authBadge = el('gh-auth-badge');
        if (authBadge) {
          authBadge.textContent = state.githubTokenSet ? 'مربوط بتوكن' : 'عام فقط';
          authBadge.classList.toggle('ok', state.githubTokenSet);
        }
      }

      async function loadGithubRepos() {
        const list = el('gh-repos-list');
        list.innerHTML = '<p class="small-muted">جاري تحميل المشاريع...</p>';
        const user = (el('gh-user-input').value || state.githubUsername || '').trim();
        try {
          const qs = user ? ('?user=' + encodeURIComponent(user)) : '';
          const res = await apiFetch('/api/github/repos' + qs);
          const data = await res.json();
          if (!res.ok || !data.ok) {
            list.innerHTML = '';
            const p = document.createElement('p');
            p.className = 'small-muted';
            p.textContent = data.error || 'أدخل اسم مستخدم GitHub أولاً.';
            list.appendChild(p);
            return;
          }
          state.githubTokenSet = Boolean(data.token_configured);
          updateGithubBadge();
          list.innerHTML = '';
          const repos = data.repos || [];
          if (!repos.length) {
            list.innerHTML = '<p class="small-muted">لا توجد مشاريع مطابقة.</p>';
            return;
          }
          for (const repo of repos) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'gh-item';
            const nameSpan = document.createElement('span');
            nameSpan.className = 'gh-item-name';
            nameSpan.textContent = repo.full_name;
            const meta = document.createElement('span');
            meta.className = 'badge' + (repo.private ? ' write' : ' ok');
            meta.textContent = repo.private ? 'خاص' : (repo.language || 'عام');
            btn.appendChild(nameSpan);
            btn.appendChild(meta);
            btn.onclick = async () => {
              await apiFetch('/api/github/link', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ repo: repo.full_name }),
              });
              state.githubRepo = repo.full_name;
              state.ghBrowsePath = '';
              state.ghBrowseBranch = repo.default_branch || '';
              updateGithubBadge();
              await loadChats(false);
              setStatus('GitHub (هذه الجلسة): ' + repo.full_name);
              await browseGithubRepo(repo.full_name, '', repo.default_branch || '');
            };
            list.appendChild(btn);
          }
        } catch (err) {
          list.innerHTML = '<p class="small-muted">تعذر الاتصال بـ GitHub.</p>';
        }
      }

      async function browseGithubRepo(repo, subPath, branch) {
        const card = el('gh-browser-card');
        const list = el('gh-browser-list');
        card.style.display = 'flex';
        el('gh-browser-title').textContent = repo + (subPath ? ('/' + subPath) : '');
        list.innerHTML = '<p class="small-muted">جاري القراءة...</p>';
        const params = new URLSearchParams({ repo });
        if (subPath) params.set('path', subPath);
        if (branch) params.set('branch', branch);
        const res = await apiFetch('/api/github/repo?' + params.toString());
        const data = await res.json();
        list.innerHTML = '';
        if (!res.ok || !data.ok) {
          const p = document.createElement('p');
          p.className = 'small-muted';
          p.textContent = data.error || 'تعذر فتح المجلد.';
          list.appendChild(p);
          return;
        }
        state.ghBrowsePath = subPath || '';
        for (const item of data.entries || []) {
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'gh-item';
          const nameSpan = document.createElement('span');
          nameSpan.className = 'gh-item-name';
          nameSpan.textContent = (item.type === 'dir' ? '📁 ' : '📄 ') + item.name;
          btn.appendChild(nameSpan);
          btn.onclick = () => {
            if (item.type === 'dir') {
              browseGithubRepo(repo, item.path, branch);
            } else {
              viewGithubFile(repo, item.path, branch);
            }
          };
          list.appendChild(btn);
        }
      }

      async function viewGithubFile(repo, filePath, branch) {
        const params = new URLSearchParams({ repo, path: filePath });
        if (branch) params.set('branch', branch);
        const res = await apiFetch('/api/github/file?' + params.toString());
        const data = await res.json();
        if (!res.ok || !data.ok) {
          toast(data.error || 'تعذر قراءة الملف');
          return;
        }
        state.ghActiveFilePath = filePath;
        el('gh-file-card').style.display = 'block';
        el('gh-file-title').textContent = filePath;
        el('gh-file-pre').textContent = data.content || '';
      }

      async function loadSettings() {
        try {
          const res = await apiFetch('/api/settings');
          if (!res.ok) return;
          const data = await res.json();
          el('set-thinking').value = data.thinking_level || 'medium';
          el('set-max-history').value = data.max_history || 20;
          el('set-failover').checked = Boolean(data.auto_failover);
          if (el('set-auto-approve-audit')) el('set-auto-approve-audit').checked = Boolean(data.auto_approve_audited_lessons);
          state.includeThoughts = data.include_thoughts !== false;
          el('set-include-thoughts').checked = state.includeThoughts;
          el('set-directive').value = data.system_directive || '';
          el('set-directive').readOnly = !data.can_edit_directive;
          state.voiceOut = Boolean(data.voice_enabled);
          state.ttsModel = data.tts_model || '';
          state.ttsVoice = data.tts_voice || '';
          state.ttsStyle = data.tts_style || '';
          state.ttsConfigured = Boolean(data.tts_configured);
          state.githubRepo = data.github_repo || '';
          state.githubUsername = data.github_username || '';
          state.githubTokenSet = Boolean(data.github_token_configured);
          if (state.ttsModel) el('set-tts-model').value = state.ttsModel;
          if (state.ttsVoice) el('set-tts-voice').value = state.ttsVoice;
          if (state.ttsStyle) el('set-tts-style').value = state.ttsStyle;
          el('tts-status-badge').textContent = state.ttsConfigured ? 'صوت عصبي جاهز' : 'احتياطي متصفح';
          el('tts-status-badge').classList.toggle('ok', state.ttsConfigured);
          el('btn-tts').classList.toggle('active', state.voiceOut);
          el('btn-tts').textContent = state.voiceOut ? 'الصوت: شغال' : 'الصوت';
          updateGithubBadge();
        } catch (err) {}
      }

      function fmtBytes(n) {
        const num = Number(n || 0);
        if (num < 1024) return num + 'B';
        return (num / 1024).toFixed(1) + 'KB';
      }

      async function loadBackups() {
        if (!state.isOwner || !el('mem-backup-card')) return;
        try {
          const res = await apiFetch('/api/backups');
          if (!res.ok) return;
          const data = await res.json();
          const d = data.drive || {};
          const dBadge = el('drive-status-badge');
          if (dBadge) {
            dBadge.textContent = d.configured ? 'Drive مربوط' : 'Drive غير مربوط';
            dBadge.classList.toggle('ok', Boolean(d.configured));
          }
          const lList = el('bak-local-list');
          lList.innerHTML = '';
          for (const b of (data.local || []).slice(0, 5)) {
            const row = document.createElement('div');
            row.className = 'backup-item';
            const lbl = document.createElement('span');
            lbl.style.overflow = 'hidden';
            lbl.style.textOverflow = 'ellipsis';
            lbl.style.whiteSpace = 'nowrap';
            lbl.dir = 'ltr';
            lbl.textContent = b.filename + ' (' + (b.verified_count ?? '?') + '/' + (b.candidate_count ?? '?') + ')';
            const acts = document.createElement('div');
            acts.style.display = 'flex';
            acts.style.gap = '4px';
            const dl = document.createElement('button');
            dl.type = 'button';
            dl.className = 'mini-btn';
            dl.textContent = 'تنزيل';
            dl.onclick = () => { window.location.href = '/api/backups/local/download?filename=' + encodeURIComponent(b.filename); };
            const rs = document.createElement('button');
            rs.type = 'button';
            rs.className = 'mini-btn';
            rs.textContent = 'استعادة';
            rs.onclick = async () => {
              const r = await apiFetch('/api/backups/local/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ filename: b.filename }) });
              const rd = await r.json().catch(() => ({}));
              toast(r.ok ? ('تم استعادة ' + (rd.imported || 0) + ' للمراجعة') : (rd.error || 'تعذرت الاستعادة'));
              if (r.ok) { state.memTab = 'candidate'; await Promise.all([loadMemory(), loadOwnerMemoryPanel()]); }
            };
            acts.appendChild(dl);
            acts.appendChild(rs);
            row.appendChild(lbl);
            row.appendChild(acts);
            lList.appendChild(row);
          }
          const dList = el('bak-drive-list');
          dList.innerHTML = '';
          if (d.error) {
            const pe = document.createElement('p');
            pe.className = 'small-muted';
            pe.textContent = 'Drive: ' + d.error;
            dList.appendChild(pe);
          }
          for (const f of (d.files || []).slice(0, 5)) {
            const row = document.createElement('div');
            row.className = 'backup-item';
            const lbl = document.createElement('span');
            lbl.dir = 'ltr';
            lbl.textContent = '☁️ ' + (f.version ? ('v' + String(f.version).padStart(3, '0') + ' • ') : '') + f.name + ' (' + fmtBytes(f.size) + ')';
            const rs = document.createElement('button');
            rs.type = 'button';
            rs.className = 'mini-btn';
            rs.textContent = 'استيراد للمراجعة';
            rs.onclick = async () => {
              const r = await apiFetch('/api/backups/drive/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ file_id: f.id }) });
              const rd = await r.json().catch(() => ({}));
              toast(r.ok ? ('تم استعادة ' + (rd.imported || 0) + ' من Drive للمراجعة') : (rd.error || 'تعذرت الاستعادة'));
              if (r.ok) { state.memTab = 'candidate'; await Promise.all([loadMemory(), loadOwnerMemoryPanel()]); }
            };
            row.appendChild(lbl);
            row.appendChild(rs);
            dList.appendChild(row);
          }
        } catch (err) {}
      }

      function fmtUsd(v) {
        if (v === null || v === undefined) return 'غير متاح';
        return '$' + Number(v).toFixed(Number(v) < 0.01 ? 5 : 4);
      }

      async function loadUsage() {
        if (!state.isOwner) return;
        const days = parseInt((el('usage-days-select') && el('usage-days-select').value) || '7', 10) || 7;
        try {
          const res = await apiFetch('/api/usage?days=' + days);
          if (!res.ok) return;
          const d = await res.json();
          const t = d.totals || {};
          const td = d.today || {};
          const kpis = el('usage-kpis');
          kpis.innerHTML = '';
          const cards = [
            ['طلبات اليوم', String(td.requests || 0)],
            ['تكلفة اليوم', fmtUsd(td.cost_usd)],
            ['إجمالي الطلبات', String(t.requests || 0) + ' (' + (t.cached_hits || 0) + ' كاش)'],
            ['التكلفة الإجمالية', fmtUsd(t.total_cost_usd)],
          ];
          for (const [label, val] of cards) {
            const c = document.createElement('div');
            c.className = 'kpi-card';
            const l = document.createElement('span');
            l.className = 'kpi-label';
            l.textContent = label;
            const v = document.createElement('span');
            v.className = 'kpi-val';
            v.textContent = val;
            c.appendChild(l);
            c.appendChild(v);
            kpis.appendChild(c);
          }
          const dChart = el('usage-days-chart');
          dChart.innerHTML = '';
          const byDay = d.by_day || [];
          const maxReq = Math.max(1, ...byDay.map((x) => x.requests || 0));
          if (!byDay.length) {
            dChart.innerHTML = '<p class="small-muted">لا يوجد استهلاك مسجّل بعد.</p>';
          } else {
            for (const entry of byDay) {
              const row = document.createElement('div');
              row.className = 'bar-row';
              const dayS = document.createElement('span');
              dayS.dir = 'ltr';
              dayS.style.width = '78px';
              dayS.textContent = entry.day.slice(5);
              const track = document.createElement('div');
              track.className = 'bar-track';
              const fill = document.createElement('div');
              fill.className = 'bar-fill';
              fill.style.width = Math.max(4, Math.round(((entry.requests || 0) / maxReq) * 100)) + '%';
              track.appendChild(fill);
              const info = document.createElement('span');
              info.dir = 'ltr';
              info.textContent = (entry.requests || 0) + ' • ' + fmtUsd(entry.cost_usd);
              row.appendChild(dayS);
              row.appendChild(track);
              row.appendChild(info);
              dChart.appendChild(row);
            }
          }
          const mList = el('usage-models-list');
          mList.innerHTML = '';
          for (const m of d.by_model || []) {
            const row = document.createElement('div');
            row.className = 'backup-item';
            const nm = document.createElement('span');
            nm.dir = 'ltr';
            nm.textContent = m.model_id + ' (' + m.requests + ')';
            const cst = document.createElement('span');
            cst.dir = 'ltr';
            cst.textContent = ((m.input_tokens || 0) + (m.output_tokens || 0) + (m.thinking_tokens || 0)) + ' tok • ' + fmtUsd(m.cost_usd);
            row.appendChild(nm);
            row.appendChild(cst);
            mList.appendChild(row);
          }
          if (el('usage-note')) el('usage-note').textContent = d.pricing_note || '';
        } catch (err) {}
      }

      function applyAssistantName(name) {
        const nm = name || 'ZiMiL';
        const brand = el('zimil-brand-name');
        if (brand && brand.firstChild && brand.firstChild.nodeType === 3) brand.firstChild.nodeValue = nm;
        document.title = nm === 'ZiMiL' ? 'ZiMiL — مساعدك الذكي' : ('ZiMiL — ' + nm);
      }
      function maybeAskAssistantName() {
        try {
          if (!state.currentUser) return;
          if (localStorage.getItem('zimil_name_asked')) return;
          const dlg = el('zimil-name-dialog');
          if (!dlg) return;
          dlg.style.display = 'flex';
          const pick = async (nm) => {
            dlg.style.display = 'none';
            try { localStorage.setItem('zimil_name_asked', nm); } catch (_) {}
            applyAssistantName(nm);
            state.assistantName = nm;
            try { await regPost('/api/auth/assistant-name', { name: nm }); } catch (_) {}
          };
          const _b1 = el('zimil-name-main'); if (_b1) _b1.onclick = () => pick('ZiMiL');
          const _b2 = el('zimil-name-alt'); if (_b2) _b2.onclick = () => pick('ZiMiLK DoOoZ');
        } catch (_) {}
      }
      async function loadAuthStatus() {
        try {
          const res = await fetch('/api/auth/status');
          if (!res.ok) return;
          const d = await res.json();
          state.hasOwner = Boolean(d.has_owner);
          state.faceEnrolled = Boolean(d.biometric_face_enrolled);
          state.voiceReady = Boolean(d.voice_training_ready);
            state.authMode = d.auth_mode || 'local_open';
          state.isOwner = Boolean(d.is_owner);
          state.role = d.role || 'guest';
          state.currentUser = d.user || null;
          state.assistantName = (d.user && d.user.assistant_name) || 'ZiMiL';
          applyAssistantName(state.assistantName);
          zimilSyncUpgradeBtn({ assistant_name: state.assistantName });
          zimilSyncPack();
          maybeAskAssistantName();
          if (el('btn-usage')) el('btn-usage').style.display = state.isOwner ? '' : 'none';
          document.body.classList.toggle('is-regular-user', !state.isOwner);
          if (!state.isOwner) document.body.classList.remove('preview-as-user');
          if (el('btn-preview-user')) {
            el('btn-preview-user').style.display = state.isOwner ? '' : 'none';
          }
          const accBtn = el('btn-account');
          if (accBtn) {
            if (d.has_owner || d.token_auth_enabled || !state.isOwner) {
              accBtn.style.display = '';
              accBtn.textContent = state.currentUser ? (state.isOwner ? '👑' : '👤') : '🔒';
              accBtn.title = state.currentUser ? state.currentUser.display_name : 'دخول';
            } else {
              accBtn.style.display = 'none';
            }
          }
          if (el('auth-role-badge')) {
            el('auth-role-badge').textContent = state.isOwner ? (d.has_owner ? 'مالك' : 'مالك (محلي)') : (state.role === 'user' ? 'مستخدم' : 'زائر');
            el('auth-role-badge').classList.toggle('ok', state.isOwner);
          }
          if (el('voice-training-consent-toggle') && d.voice_training_consent) {
            el('voice-training-consent-toggle').checked = Boolean(d.voice_training_consent.granted);
          }
          if (el('voice-training-consent-status')) {
            const _vc = d.voice_training_consent;
            el('voice-training-consent-status').textContent = !_vc || !_vc.recorded
              ? 'لم تمنح موافقة تدريب الصوت. المحادثة الصوتية العادية متاحة.'
              : (_vc.granted ? 'الموافقة الاختيارية مفعّلة.' : 'الموافقة غير مفعّلة — لا يوجد إذن باستخدام صوتك للتدريب.');
          }
          if (el('auth-setup-box')) el('auth-setup-box').style.display = (!d.has_owner && state.isOwner) ? 'flex' : 'none';
          if (el('auth-users-box')) el('auth-users-box').style.display = (d.has_owner && state.isOwner) ? 'flex' : 'none';
          if (el('logout-btn')) el('logout-btn').style.display = (d.auth_mode === 'session' || d.auth_mode === 'token') ? '' : 'none';
          if (el('owner-phrase-card')) el('owner-phrase-card').style.display = (d.passphrase_set && state.isOwner) ? '' : 'none';
          if (el('auth-token-details')) el('auth-token-details').style.display = state.isOwner ? '' : 'none';
          if (el('owner-device-status')) {
            el('owner-device-status').textContent = d.device_challenge
              ? 'جهاز جديد — اكتب كلمة التعرف'
              : (d.passphrase_set ? 'كلمة التعرف معيّنة ✓' : 'كلمة التعرف غير معيّنة');
          }
          state.guestMode = d.guest_mode || null;
          fillGuestSettings();
          applyGuestLock();
          if (el('owner-face-status')) {
            el('owner-face-status').textContent = d.biometric_face_enrolled
              ? ('📷 بصمة الوش متسجلة ✓' + (d.voice_training_ready ? ' • 🎙️ تمام صوتك معروف ومميز جدا ✅' : ' • 🎙️ بنحفظ درجات صوتك — دوس «بصمة الوجه + الصوت» لتكميلها'))
              : '📷 لسه مفيش بصمة وش — دوس «بصمة الوجه + الصوت» لتسجيلها (سيرفر فقط).';
          }
          if (d.has_owner && state.isOwner && el('auth-users-list')) {
            const ur = await apiFetch('/api/auth/users');
            if (ur.ok) {
              const ud = await ur.json();
              const ul = el('auth-users-list');
              ul.innerHTML = '';
              for (const u of ud.users || []) {
                const row = document.createElement('div');
                row.className = 'backup-item';
                const sp = document.createElement('span');
                sp.dir = 'ltr';
                sp.textContent = u.username + ' (' + (u.role === 'owner' ? 'مالك' : 'مستخدم') + ')';
                row.appendChild(sp);
                if (u.role !== 'owner') {
                  const del = document.createElement('button');
                  del.type = 'button';
                  del.className = 'btn-danger';
                  del.textContent = 'حذف';
                  del.onclick = async () => {
                    await apiFetch('/api/auth/users?id=' + encodeURIComponent(u.id), { method: 'DELETE' });
                    loadAuthStatus();
                  };
                  row.appendChild(del);
                }
                ul.appendChild(row);
              }
            }
          }
        } catch (err) {}
      }

      function closeAll() {
        document.querySelectorAll('.drawer, .modal').forEach((node) => node.classList.remove('open'));
        overlay.classList.remove('open');
      }

      function openDrawer(id) {
        closeAll();
        el(id).classList.add('open');
        overlay.classList.add('open');
      }

      function openModal(id) {
        closeAll();
        el(id).classList.add('open');
        overlay.classList.add('open');
      }

      // Wire events
      overlay.onclick = closeAll;
      document.querySelectorAll('[data-close]').forEach((btn) => {
        btn.onclick = closeAll;
      });

      el('btn-chats').onclick = async () => { await loadChats(false); openDrawer('drawer-chats'); };
      el('btn-tools').onclick = async () => { await loadTools(); openDrawer('drawer-tools'); };
      el('btn-session-repo').onclick = () => el('btn-git').click();
      el('btn-memory').onclick = async () => { await Promise.all([loadMemory(), loadBackups()]); openDrawer('drawer-memory'); };
      el('btn-usage').onclick = async () => { await loadUsage(); openDrawer('drawer-usage'); };
      el('usage-days-select').onchange = loadUsage;
      el('usage-refresh-btn').onclick = loadUsage;
      el('btn-account').onclick = async () => { await loadAuthStatus(); openModal('modal-settings'); };
      el('btn-settings').onclick = async () => { await Promise.all([loadSettings(), loadAuthStatus()]); openModal('modal-settings'); };
      if (el('mem-tab-stale')) el('mem-tab-stale').onclick = () => { state.memTab = 'stale'; loadMemory(); };
      el('bak-local-btn').onclick = async () => {
        const r = await apiFetch('/api/backups/local', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
        toast(r.ok ? 'تم إنشاء نسخة احتياطية محلية' : 'تعذر إنشاء النسخة');
        if (r.ok) loadBackups();
      };
      if (el('bak-drive-latest-btn')) el('bak-drive-latest-btn').onclick = async () => {
        if (window.zimilDriveLatest) { await window.zimilDriveLatest(); }
        else toast('جرّب تاني بعد تحديث الصفحة');
      };
      el('gh-session-unlink-btn').onclick = async () => {
        await apiFetch('/api/github/link', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ repo: '' }) });
        state.githubRepo = '';
        state.ghBrowsePath = '';
        el('gh-browser-card').style.display = 'none';
        el('gh-file-card').style.display = 'none';
        updateGithubBadge();
        await loadChats(false);
        toast('تم فك المستودع من هذه الجلسة');
      };
      el('setup-owner-btn').onclick = async () => {
        const username = el('setup-user-input').value.trim();
        const password = el('setup-pass-input').value;
        const r = await fetch('/api/auth/setup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password }) });
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.ok) { toast(d.error || 'تعذر إنشاء حساب المالك'); return; }
        el('setup-pass-input').value = '';
        toast('تم تفعيل حساب المالك بنجاح');
        await boot();
      };
      el('auth-phrase-btn').onclick = async () => {
        const phrase = el('auth-phrase-input').value.trim();
        const r = await fetch('/api/auth/owner/phrase', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ phrase, biometric_token: bioState.token || '' }) });
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.ok) {
          el('auth-err').textContent = d.error || 'كلمة التعرف غير صحيحة';
          if (d.camera_required) {
            showBiometricBox();
            if (!bioState.token) await bioStart('owner_on');
          }
          return;
        }
        bioState.token = ''; bioState.faceOk = false; bioState.voiceOk = false; bioStopCamera();
        el('auth-phrase-input').value = '';
        el('auth-err').textContent = '';
        closeAll();
        toast('تم التعرف — أهلاً بك يا زميل 👑');
        await boot();
      };
      el('add-user-btn').onclick = async () => {
        const username = el('new-user-name').value.trim();
        const password = el('new-user-pass').value;
        const r = await apiFetch('/api/auth/users', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password }) });
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.ok) { toast(d.error || 'تعذر إضافة المستخدم'); return; }
        el('new-user-name').value = '';
        el('new-user-pass').value = '';
        toast('تم إضافة المستخدم: ' + username);
        loadAuthStatus();
      };
      if (el('owner-cam-btn')) el('owner-cam-btn').onclick = () => { bioConfirmCamera(); };
      if (el('voice-training-consent-save')) el('voice-training-consent-save').onclick = async () => {
        const granted = Boolean(el('voice-training-consent-toggle') && el('voice-training-consent-toggle').checked);
        try {
          const response = await apiFetch('/api/privacy/voice-training-consent', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ granted })
          });
          const data = await response.json();
          if (!response.ok || !data.ok) throw new Error(data.error || 'تعذر حفظ الاختيار');
          if (el('voice-training-consent-status')) {
            el('voice-training-consent-status').textContent = granted
              ? 'الموافقة الاختيارية محفوظة. لا تُستخدم التسجيلات قبل وجود موافقتك المسجلة.'
              : 'تم سحب الموافقة. لن تُستخدم تسجيلات جديدة منك للتدريب.';
          }
          toast(data.message || 'تم حفظ اختيار الخصوصية');
        } catch (error) {
          toast(error.message || 'تعذر حفظ اختيار الخصوصية');
        }
      };
      if (el('owner-cam-stop-btn')) el('owner-cam-stop-btn').onclick = () => { bioStopCamera(); };
      if (el('owner-voice-btn')) el('owner-voice-btn').onclick = () => { bioRecordVoice(); };
      if (el('owner-voiceprint-revoke-btn')) el('owner-voiceprint-revoke-btn').onclick = async () => {
        if (!confirm('سحب الموافقة هيحذف عينات بصمة الهوية المحفوظة ويوقف استخدامها. متأكد؟')) return;
        try {
          const r = await fetch('/api/voice/revoke', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}) });
          const d = await r.json().catch(() => ({}));
          if (!r.ok || !d.ok) throw new Error(d.error || 'تعذر سحب موافقة بصمة الصوت');
          bioState.voiceConsentApproved = false;
          bioState.voiceReady = false;
          const consentWrap = el('owner-voiceprint-consent-wrap');
          const revokeButton = el('owner-voiceprint-revoke-btn');
          if (consentWrap) consentWrap.style.display = '';
          if (revokeButton) revokeButton.style.display = 'none';
          const consent = el('owner-voiceprint-consent');
          if (consent) consent.checked = false;
          bioVoiceStatus({ ready: false, message: 'تم حذف عينات بصمة الهوية وسحب الموافقة.' });
          toast(d.message || 'تم سحب موافقة بصمة الصوت');
        } catch (error) { toast(error.message || 'تعذر سحب موافقة بصمة الصوت'); }
      };
      if (el('owner-face-btn')) el('owner-face-btn').onclick = async () => {
        openModal('modal-auth');
        const pc = el('owner-phrase-card'); if (pc && !state.faceEnrolled) pc.style.display = 'none';
        await bioStart('voice_train');
        toast(state.faceEnrolled ? '📷 أكّد بالكاميرا وبعدين كمّل درجات صوتك' : '📷 سجّل بصمة وشك الأول');
      };
      if (el('guest-save-btn')) el('guest-save-btn').onclick = async () => {
        const isActive = Boolean(state.guestMode && state.guestMode.active);
        await startGuestToggleFlow(!isActive, guestAllowedFromBoxes());
      };
      if (el('guest-unlock-btn')) el('guest-unlock-btn').onclick = async () => {
        await startGuestToggleFlow(false, (state.guestMode && state.guestMode.allowed) || []);
      };
      el('open-login-btn').onclick = () => openModal('modal-auth');
      el('logout-btn').onclick = async () => {
        await fetch('/api/auth/logout', { method: 'POST' });
        zimilPurgeLocal();
        el('owner-mem-panel').classList.remove('show');
        state.activeMessages = [];
        state.chats = [];
        state.githubRepo = '';
        updateGithubBadge();
        renderWelcome();
        toast('تم تسجيل الخروج');
        await boot();
      };
      el('btn-new-chat').onclick = createNewChat;
      el('drawer-new-chat').onclick = createNewChat;
      el('chat-search').oninput = renderChatsList;
      el('mem-search').oninput = loadMemory;
      el('mem-tab-verified').onclick = () => { state.memTab = 'verified'; loadMemory(); };
      el('mem-tab-candidate').onclick = () => { state.memTab = 'candidate'; loadMemory(); };
      el('mem-filter-kind').onchange = (ev) => { state.memKindFilter = ev.target.value; loadMemory(); };
      el('mem-export-btn').onclick = () => { window.location.href = '/api/memory/export'; };
      el('om-export-btn').onclick = () => { window.location.href = '/api/memory/export'; };
      el('mem-import-btn').onclick = () => el('mem-import-file').click();
      el('om-import-btn').onclick = () => el('mem-import-file').click();
      el('mem-import-file').onchange = (ev) => handleMemoryImportFile(ev.target.files && ev.target.files[0]);
      el('om-manage-btn').onclick = async () => {
        if (state.pendingLessons > 0) state.memTab = 'candidate';
        await loadMemory();
        openDrawer('drawer-memory');
      };
      el('om-toggle-btn').onclick = () => {
        state.ownerPanelCollapsed = !state.ownerPanelCollapsed;
        loadOwnerMemoryPanel();
      };

      el('model-select').onchange = async (ev) => {
        const val = ev.target.value;
        await apiFetch('/api/models', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ active_model: val }),
        });
        state.activeModel = val;
        setStatus('النموذج: ' + val);
        toast('تم التحويل إلى ' + val);
      };

      el('btn-tts').onclick = async () => {
        state.voiceOut = !state.voiceOut;
        el('btn-tts').classList.toggle('active', state.voiceOut);
        el('btn-tts').textContent = state.voiceOut ? 'الصوت: شغال' : 'الصوت';
        apiFetch('/api/settings', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ voice_enabled: state.voiceOut }),
        }).catch(() => {});
        if (state.voiceOut) {
          speakEgyptian('مرحباً بك، الصوت العربي الحديث جاهز للعمل معك الآن.', true);
        } else {
          stopSpeaking();
        }
      };

      el('test-tts-btn').onclick = () => {
        state.ttsModel = el('set-tts-model').value;
        state.ttsVoice = el('set-tts-voice').value;
        state.ttsStyle = el('set-tts-style').value;
        const sample = state.ttsStyle === 'egyptian_soft'
          ? 'أهلاً يا زميل، دي تجربة للصوت المصري الهادئ.'
          : 'مرحباً المالك، هذه تجربة للصوت العربي الحديث باللغة الفصحى الواضحة.';
        speakEgyptian(sample, true, el('test-tts-btn'));
      };

      el('btn-git').onclick = async () => {
        try {
          const res = await apiFetch('/api/github/status');
          const d = await res.json();
          if (d.linked_repo) state.githubRepo = d.linked_repo;
          if (d.github_username) state.githubUsername = d.github_username;
          state.githubTokenSet = Boolean(d.token_configured);
          updateGithubBadge();
        } catch (err) {}
        openDrawer('drawer-github');
        if (state.githubUsername || state.githubTokenSet) {
          loadGithubRepos();
        }
        if (state.githubRepo) {
          browseGithubRepo(state.githubRepo, state.ghBrowsePath || '', state.ghBrowseBranch || '');
        }
      };

      el('gh-connect-btn').onclick = async () => {
        const uname = el('gh-user-input').value.trim();
        const tok = el('gh-token-input').value.trim();
        const payload = { github_username: uname };
        if (tok) payload.github_token = tok;
        const res = await apiFetch('/api/github/connect', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) {
          el('gh-account-note').textContent = data.error || 'تعذر حفظ الاتصال.';
          return;
        }
        el('gh-token-input').value = '';
        state.githubUsername = data.github_username || '';
        state.githubTokenSet = Boolean(data.token_configured);
        updateGithubBadge();
        el('gh-account-note').textContent = state.githubTokenSet
          ? 'تم الربط بتوكن قراءة فقط بنجاح.'
          : 'تم حفظ اسم المستخدم للمشاريع العامة.';
        await loadGithubRepos();
      };

      el('gh-clear-token-btn').onclick = async () => {
        await apiFetch('/api/github/connect', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ clear_token: true }),
        });
        state.githubTokenSet = false;
        el('gh-token-input').value = '';
        updateGithubBadge();
        toast('تم مسح رمز GitHub المحلي');
      };

      el('gh-refresh-repos-btn').onclick = loadGithubRepos;
      el('gh-up-btn').onclick = () => {
        if (!state.githubRepo) return;
        const parts = (state.ghBrowsePath || '').split('/').filter(Boolean);
        parts.pop();
        browseGithubRepo(state.githubRepo, parts.join('/'), state.ghBrowseBranch || '');
      };
      el('gh-file-copy-btn').onclick = () => copyText(el('gh-file-pre').textContent, el('gh-file-copy-btn'));
      el('gh-file-ask-btn').onclick = () => {
        if (!state.githubRepo || !state.ghActiveFilePath) return;
        const url = `https://github.com/${state.githubRepo}/blob/${state.ghBrowseBranch || 'main'}/${state.ghActiveFilePath}`;
        promptInput.value = `راجع هذا الملف واشرح وظيفته وأي ملاحظات فيه:
${url}`;
        closeAll();
        autoGrow();
        promptInput.focus();
      };

      // Voice recognition (ar-EG)
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      let recognition = null;
      let listening = false;
      let voicePrimerTimer = null;
      let lastPrimedTranscript = '';
      el('btn-mic').onclick = () => {
        if (!SR) {
          toast('المايك يحتاج Chrome على رابط آمن أو 127.0.0.1');
          return;
        }
        if (listening && recognition) {
          recognition.stop();
          return;
        }
        lastPrimedTranscript = '';
        recognition = new SR();
        recognition.lang = 'ar-EG';
        recognition.interimResults = true;
        recognition.onstart = () => {
          listening = true;
          el('btn-mic').classList.add('recording');
          setStatus('جاري الاستماع...');
        };
        recognition.onresult = (ev) => {
          let transcript = '';
          let hasInterim = false;
          // resultIndex marks only the changed suffix; rebuild the full utterance.
          for (let i = 0; i < ev.results.length; i++) {
            transcript += ev.results[i][0].transcript;
            if (!ev.results[i].isFinal) hasInterim = true;
          }
          promptInput.value = transcript;
          autoGrow();

          // Owner-only, debounced, read-only priming while the user speaks.
          // Partial text never runs tools or sends a final answer.
          if (state.isOwner && hasInterim && transcript.trim().length >= 3 &&
              transcript !== lastPrimedTranscript) {
            lastPrimedTranscript = transcript;
            if (voicePrimerTimer) clearTimeout(voicePrimerTimer);
            const partial = transcript;
            voicePrimerTimer = setTimeout(() => {
              apiFetch('/api/voice/primer', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ text: partial }),
              }).catch(() => {});
            }, 260);
          }
        };
        recognition.onerror = () => {
          toast('تعذر التقاط الصوت — تأكد من إذن المايك');
        };
        recognition.onend = () => {
          listening = false;
          el('btn-mic').classList.remove('recording');
          setStatus('');
        };
        recognition.start();
      };

      // Tools actions & GitHub connector
      el('gh-link-btn').onclick = async () => {
        const raw = el('gh-repo-input').value.trim();
        if (!raw) { toast('اكتب owner/repo أو رابط المستودع'); return; }
        const res = await apiFetch('/api/github/link', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ repo: raw }),
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.ok) {
          state.githubRepo = data.github_repo || '';
          el('gh-repo-input').value = state.githubRepo;
          updateGithubBadge();
          await loadChats(false);
          el('gh-status-note').textContent = 'تم ربط المستودع بهذه الجلسة: ' + state.githubRepo;
          toast('تم ربط ' + state.githubRepo);
        } else {
          el('gh-status-note').textContent = data.error || 'تعذر ربط المستودع';
          toast('تعذر الربط');
        }
      };
      el('gh-browse-btn').onclick = async () => {
        const target = el('gh-repo-input').value.trim() || state.githubRepo;
        if (!target) { toast('أدخل رابط مستودع GitHub أولاً'); return; }
        const data = await runToolPreview('github_list_repo', { repo: target });
        el('gh-status-note').textContent = data.ok
          ? ('تم استعراض ' + data.repo + ' (' + (data.count || 0) + ' عنصر)')
          : (data.error || 'تعذر الاستعراض');
      };
      el('gh-unlink-btn').onclick = async () => {
        await apiFetch('/api/github/link', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ repo: '' }),
        });
        state.githubRepo = '';
        el('gh-repo-input').value = '';
        updateGithubBadge();
        await loadChats(false);
        el('gh-status-note').textContent = 'تم فك ارتباط المستودع من هذه الجلسة.';
        toast('تم فك الارتباط');
      };
      if (el('btn-open-tools-catalog')) {
        el('btn-open-tools-catalog').onclick = async () => {
          await loadTools();
          openDrawer('drawer-tools-catalog');
        };
      }
      if (el('btn-tools-catalog-back')) {
        el('btn-tools-catalog-back').onclick = () => openDrawer('drawer-tools');
      }
      if (el('tools-search-input')) {
        el('tools-search-input').addEventListener('input', renderToolsCatalog);
      }
      document.querySelectorAll('#tools-filter-bar .tools-filter-chip').forEach((chip) => {
        chip.onclick = () => {
          toolsFilterMode = chip.dataset.tfilter || 'all';
          document.querySelectorAll('#tools-filter-bar .tools-filter-chip').forEach((c) => c.classList.toggle('active', c === chip));
          renderToolsCatalog();
        };
      });
      if (el('owner-update-btn')) {
        el('owner-update-btn').onclick = async () => {
          const curPass = el('owner-cur-pass').value;
          const newUser = el('owner-new-user').value.trim();
          const msgEl = el('owner-update-msg');
          if (!curPass) { msgEl.style.color = 'var(--danger)'; msgEl.textContent = 'اكتب كلمة المرور الحالية أولاً.'; return; }
          if (!newUser) { msgEl.style.color = 'var(--danger)'; msgEl.textContent = 'اكتب اسم المستخدم الجديد.'; return; }
          if (state.faceEnrolled && !(bioState.action === 'owner_update' && bioState.faceOk && bioState.token)) {
            msgEl.style.color = 'var(--danger)';
            msgEl.textContent = '📷 لازم تأكيد الكاميرا الأول — افتح نافذة الدخول من زر «بصمة الوجه + الصوت» وأكّد.';
            openModal('modal-auth');
            await bioStart('owner_update');
            return;
          }
          if (bioState.voiceNeeded && !bioState.voiceOk) { msgEl.style.color = 'var(--danger)'; msgEl.textContent = '🎙️ سجّل صوتك مرة واحدة مع الكاميرا الأول.'; return; }
          const r = await apiFetch('/api/auth/owner/update', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ current_password: curPass, new_username: newUser, biometric_token: bioState.token || '' }),
          });
          const d = await r.json().catch(() => ({}));
          if (r.ok && d.ok) {
            el('owner-cur-pass').value = '';
            el('owner-new-user').value = '';
            msgEl.style.color = 'var(--accent)';
            msgEl.textContent = 'تم تحديث بيانات المالك بنجاح ✓ (' + (d.user?.username || '') + ')';
            toast('تم تحديث بيانات المالك');
            await loadAuthStatus();
          } else {
            msgEl.style.color = 'var(--danger)';
            msgEl.textContent = d.error || 'تعذر تحديث بيانات المالك.';
          }
        };
      }
      el('quick-health').onclick = () => runToolPreview('system_health', {});
      el('quick-git').onclick = () => runToolPreview('github_status', {});
      el('quick-files').onclick = () => runToolPreview('file_list', { path: '.' });
      el('tools-output-copy').onclick = () => copyText(el('tools-output-pre').textContent, el('tools-output-copy'));

      // Memory save
      el('mem-save-btn').onclick = async () => {
        const kind = el('mem-kind').value || 'lesson';
        const tags = el('mem-tags').value.trim();
        const title = el('mem-title').value.trim();
        const root_cause = el('mem-cause').value.trim();
        const fix = el('mem-fix').value.trim();
        if (!title || !fix) {
          toast('اكتب العنوان والحل أولاً');
          return;
        }
        const res = await apiFetch('/api/memory', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ kind, tags, title, root_cause, fix }),
        });
        if (res.ok) {
          el('mem-title').value = '';
          el('mem-cause').value = '';
          el('mem-fix').value = '';
          el('mem-tags').value = '';
          await Promise.all([loadMemory(), loadOwnerMemoryPanel()]);
          toast(state.isOwner ? 'تم حفظ الدرس في الذاكرة' : 'تم إرسال الدرس للمراجعة');
        }
      };

      // Settings save
      el('add-model-btn').onclick = async () => {
        const id = el('custom-model-id').value.trim();
        const provider = el('custom-model-provider').value.trim();
        if (!id) { toast('اكتب اسم النموذج أولاً'); return; }
        const res = await apiFetch('/api/models', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ add_model: id, provider: provider || undefined }),
        });
        if (res.ok) {
          el('custom-model-id').value = '';
          await loadModels();
          toast('تمت إضافة وتفعيل النموذج: ' + id);
        }
      };

      el('save-settings-btn').onclick = async () => {
        const payload = {
          thinking_level: el('set-thinking').value,
          max_history: parseInt(el('set-max-history').value, 10) || 20,
          auto_failover: el('set-failover').checked,
          auto_approve_audited_lessons: el('set-auto-approve-audit') ? el('set-auto-approve-audit').checked : false,
          include_thoughts: el('set-include-thoughts').checked,
          tts_model: el('set-tts-model').value,
          tts_voice: el('set-tts-voice').value,
          tts_style: el('set-tts-style').value,
        };
        if (!el('set-directive').readOnly) {
          payload.system_directive = el('set-directive').value;
        }
        const res = await apiFetch('/api/settings', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        if (res.ok) {
          state.includeThoughts = payload.include_thoughts;
          state.ttsModel = payload.tts_model;
          state.ttsVoice = payload.tts_voice;
          state.ttsStyle = payload.tts_style;
          closeAll();
          toast('تم حفظ الإعدادات');
        } else {
          const err = await res.json().catch(() => ({}));
          toast(err.error || 'تعذر الحفظ');
        }
      };

      // Record 37: dedicated TTS save — explicit 💾 button + auto-save on
      // any change; the choice persists server-side and never drifts alone.
      const TTS_STYLE_BADGES = {
        msa_modern: 'فصحى افتراضياً',
        msa_calm: 'فصحى هادئة',
        egyptian_soft: 'مصرية هادئة',
        egyptian_authentic: 'مصرية أصيلة 🇪🇬',
        zimil_voice: 'صوت زميلي المميز 🎙️',
      };
      const ttsSaveStatus = (txt, ok) => {
        const st = el('tts-save-status');
        if (st) st.textContent = txt;
        const badge = el('tts-status-badge');
        if (badge && ok) badge.textContent = TTS_STYLE_BADGES[el('set-tts-style').value] || badge.textContent;
      };
      let _ttsSaveTimer = null;
      const saveTtsNow = async (announce) => {
        const payload = {
          tts_model: el('set-tts-model').value,
          tts_voice: el('set-tts-voice').value,
          tts_style: el('set-tts-style').value,
        };
        try {
          const res = await apiFetch('/api/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          if (!res.ok) throw new Error('bad');
          state.ttsModel = payload.tts_model;
          state.ttsVoice = payload.tts_voice;
          state.ttsStyle = payload.tts_style;
          ttsSaveStatus('✅ اتحفظ على سيرفر زميل — اختيار الصوت ثابت ومش هيتغير وحده أبداً.', true);
          if (announce) toast('🔊 تم حفظ إعدادات الصوت على السيرفر');
          return true;
        } catch (e) {
          ttsSaveStatus('⚠️ تعذّر الحفظ الآن — جرّب الزر تاني (الاختيار الحالي شغال لحد ما يتحفظ).', false);
          if (announce) toast('تعذر حفظ الصوت — حاول تاني');
          return false;
        }
      };
      const ttsSaveBtn = el('tts-save-btn');
      if (ttsSaveBtn) ttsSaveBtn.onclick = () => saveTtsNow(true);
      ['set-tts-model', 'set-tts-voice', 'set-tts-style'].forEach((id) => {
        const sel = el(id);
        if (sel) sel.addEventListener('change', () => {
          ttsSaveStatus('⏳ جاري الحفظ التلقائي على السيرفر…', false);
          clearTimeout(_ttsSaveTimer);
          _ttsSaveTimer = setTimeout(() => saveTtsNow(false), 700);
        });
      });

      el('btn-export-chat').onclick = () => {
        if (!state.activeId) return;
        window.location.href = '/api/chats/export?id=' + encodeURIComponent(state.activeId);
      };

      // Auth login (supports owner/user account OR legacy DOOZ_ACCESS_TOKEN)
      el('auth-submit-btn').onclick = async () => {
        const submitBtn = el('auth-submit-btn');
        const username = el('auth-user-input').value.trim();
        const password = el('auth-pass-input').value;
        const token = el('auth-token-input').value.trim();
        const payload = username ? { username, password } : { token };
        submitBtn.disabled = true;
        try {
          const res = await fetch('/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          const data = await res.json().catch(() => ({}));
          if (res.ok && data.ok !== false) {
            el('auth-err').textContent = '';
            el('auth-pass-input').value = '';
            el('auth-token-input').value = '';
            closeAll();
            await boot();
          } else if (data.needs_verification) {
            el('auth-err').textContent = '';
            state.regEmail = data.email || username;
            showRegisterStep2(state.regEmail);
            toast('📧 حسابك لسّه محتاج تأكيد الإيميل بالكود — اكتبه هنا وهتدخل تلقائياً');
          } else {
            el('auth-err').textContent = data.error || 'بيانات الدخول غير صحيحة';
          }
        } catch (_) {
          el('auth-err').textContent = 'تعذر الاتصال بالسيرفر — تأكد من الاتصال وحاول مرة تانية.';
        } finally {
          submitBtn.disabled = false;
        }
      };

      // Record 18 (the owner): self-service email registration / code verification
      // / password reset — the user opens his own account from any device.
      async function regPost(path, payload) {
        const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        return { status: r.status, data: await r.json().catch(() => ({})) };
      }
      function showRegisterStep2(email) {
        if (el('register-step-1')) el('register-step-1').style.display = 'none';
        if (el('register-step-2')) el('register-step-2').style.display = '';
        if (el('register-step-3')) el('register-step-3').style.display = 'none';
        if (email && el('reg-email-input')) el('reg-email-input').value = email;
        const c = el('reg-code-input'); if (c) c.focus();
      }
      function showRegisterStep3(email, ticket) {
        state.regEmail = String(email || state.regEmail || '').trim().toLowerCase();
        state.regTicket = String(ticket || '');
        if (el('register-step-1')) el('register-step-1').style.display = 'none';
        if (el('register-step-2')) el('register-step-2').style.display = 'none';
        if (el('register-step-3')) el('register-step-3').style.display = '';
        if (el('reg-pass-input')) el('reg-pass-input').focus();
      }
      if (el('reg-send-code-btn')) el('reg-send-code-btn').onclick = async () => {
        const email = el('reg-email-input').value.trim();
        if (!email) { el('auth-err').textContent = 'اكتب بريدك الإلكتروني الأول.'; return; }
        const btn = el('reg-send-code-btn');
        btn.disabled = true;
        try {
          const { data } = await regPost('/api/auth/register/start', { email });
          if (data.ok && data.needs_verification) {
            el('auth-err').textContent = '';
            state.regEmail = data.email || email;
            showRegisterStep2(state.regEmail);
            toast(data.message || '📧 بعتنا كود التأكيد لبريدك.');
          } else {
            el('auth-err').textContent = data.error || 'تعذر إرسال كود التأكيد.';
          }
        } catch (_) {
          el('auth-err').textContent = 'تعذر الاتصال بالسيرفر — حاول مرة تانية.';
        } finally {
          btn.disabled = false;
        }
      };
      if (el('reg-verify-btn')) el('reg-verify-btn').onclick = async () => {
        const email = state.regEmail || el('reg-email-input').value.trim();
        const code = el('reg-code-input').value.trim();
        const btn = el('reg-verify-btn');
        btn.disabled = true;
        try {
          const { data } = await regPost('/api/auth/verify-email', { email, code });
          if (data.ok && data.legacy_account_verified) {
            el('auth-err').textContent = '';
            el('reg-code-input').value = '';
            closeAll();
            toast(data.message || '✅ أهلاً بيك');
            await boot();
          } else if (data.ok && data.registration_ticket) {
            el('auth-err').textContent = '';
            el('reg-code-input').value = '';
            showRegisterStep3(data.email || email, data.registration_ticket);
            toast(data.message || '✅ البريد اتأكد. كمّل بيانات حسابك.');
          } else {
            el('auth-err').textContent = data.error || 'الكود غير صحيح';
          }
        } catch (_) {
          el('auth-err').textContent = 'تعذر الاتصال بالسيرفر — حاول مرة تانية.';
        } finally {
          btn.disabled = false;
        }
      };
      if (el('reg-complete-btn')) el('reg-complete-btn').onclick = async () => {
        const password = el('reg-pass-input').value;
        const termsOk = el('reg-accept-terms') && el('reg-accept-terms').checked;
        if (!termsOk) { el('auth-err').textContent = 'لازم توافق على شروط الاستخدام كاملة علشان تكمل التسجيل.'; return; }
        if (!state.regTicket) { el('auth-err').textContent = 'أكد بريدك الإلكتروني الأول.'; showRegisterStep2(state.regEmail); return; }
        const btn = el('reg-complete-btn');
        btn.disabled = true;
        try {
          const { data } = await regPost('/api/auth/register', {
            email: state.regEmail, password, display_name: el('reg-display-name-input').value.trim(),
            accept_terms: true, registration_ticket: state.regTicket
          });
          if (data.ok) {
            state.regTicket = '';
            el('reg-pass-input').value = '';
            el('reg-display-name-input').value = '';
            el('auth-err').textContent = '';
            closeAll();
            toast(data.message || '✅ أهلاً بيك في ZiMiL');
            await boot();
          } else {
            el('auth-err').textContent = data.error || 'تعذر إنشاء الحساب';
          }
        } catch (_) {
          el('auth-err').textContent = 'تعذر الاتصال بالسيرفر — حاول مرة تانية.';
        } finally {
          btn.disabled = false;
        }
      };
      if (el('reg-resend-btn')) el('reg-resend-btn').onclick = async () => {
        const { data } = await regPost('/api/auth/resend-code', { email: state.regEmail || el('reg-email-input').value.trim(), purpose: 'register' });
        if (data.ok) toast('📧 لو البريد متاح، بعتنا كود جديد (قد تحتاج تنتظر دقيقة قبل إعادة الإرسال).');
        else { el('auth-err').textContent = data.error || ''; toast(data.error || 'تعذر الإرسال'); }
      };
      if (el('reset-send-btn')) el('reset-send-btn').onclick = async () => {
        const { data } = await regPost('/api/auth/password-reset', { email: el('reset-email-input').value.trim() });
        if (data.ok) { el('reset-step-2').style.display = ''; toast('📧 لو الإيميل مسجل، كود الاسترداد في طريقه إليه (١٠ دقائق)'); }
        else el('auth-err').textContent = data.error || 'تعذر إرسال كود الاسترداد';
      };
      if (el('reset-confirm-btn')) el('reset-confirm-btn').onclick = async () => {
        const { data } = await regPost('/api/auth/password-reset/confirm', { email: el('reset-email-input').value.trim(), code: el('reset-code-input').value.trim(), password: el('reset-newpass-input').value });
        if (data.ok) { el('auth-err').textContent = ''; closeAll(); toast(data.message || '✅ كلمة المرور اتغيّرت'); await boot(); }
        else el('auth-err').textContent = data.error || 'تعذر تغيير كلمة المرور';
      };
      // APK bundled UI: server address field (native app only).
      try {
        const _cap2 = window.Capacitor;
        if (_cap2 && _cap2.isNativePlatform && _cap2.isNativePlatform() && el('zimil-server-card')) {
          el('zimil-server-card').style.display = '';
          el('zimil-server-url').value = localStorage.getItem('zimil_server_url') || '';
        }
      } catch (e) {}
      if (el('zimil-server-save-btn')) el('zimil-server-save-btn').onclick = () => {
        const v = el('zimil-server-url').value.trim().replace(/\/+$/, '');
        if (v) localStorage.setItem('zimil_server_url', v); else localStorage.removeItem('zimil_server_url');
        location.reload();
      };

      promptInput.addEventListener('input', autoGrow);
      promptInput.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) {
          ev.preventDefault();
          sendMessage();
        }
      });
      sendBtn.onclick = sendMessage;

      async function boot() {
        await loadHealth();
        await loadAuthStatus();
        if (state.authMode === 'required') {
          el('owner-mem-panel').classList.remove('show');
          renderWelcome();
          openModal('modal-auth');
          return;
        }
        await Promise.all([loadModels(), loadChats(true), loadSettings(), loadOwnerMemoryPanel()]);
      }

      boot();
    })();

/* Record 26: design-proposal wiring — visible tools button, sidebar account row,
   sky light theme, and فانوس state helpers on top of the existing avatar engine. */
(function () {
  function ready(fn) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn);
    else fn();
  }
  ready(function () {
    const byId = (id) => document.getElementById(id);
    const clickProxy = (id) => { const el = byId(id); if (el) el.click(); };

    const toolsBtn = byId('btn-tools-visible');
    if (toolsBtn) toolsBtn.onclick = () => clickProxy('btn-tools');

    const accBtn = byId('drawer-account-btn');
    if (accBtn) accBtn.onclick = () => {
      document.querySelectorAll('.drawer, .modal').forEach((n) => n.classList.remove('open'));
      clickProxy('btn-account');
    };

    const themeBtn = byId('btn-theme-toggle');
    function applyTheme(light) {
      document.body.classList.toggle('z-light', !!light);
      if (themeBtn) themeBtn.textContent = light ? '🌙' : '☀️';
    }
    let savedLight = false;
    try { savedLight = localStorage.getItem('zimil_light') === '1'; } catch (_) {}
    applyTheme(savedLight);
    if (themeBtn) themeBtn.onclick = () => {
      const now = !document.body.classList.contains('z-light');
      applyTheme(now);
      try { localStorage.setItem('zimil_light', now ? '1' : '0'); } catch (_) {}
    };

    /* فانوس: public state helper + shrink once the conversation is underway */
    window.zimilFanoos = function (state) {
      try {
        if (window.ZimilAvatar && window.ZimilAvatar.setState) window.ZimilAvatar.setState(state);
      } catch (_) {}
    };
    function maybeShrink() {
      const stage = byId('zimil-stage');
      const chatBox = byId('chat-box');
      if (stage && chatBox && chatBox.children.length > 6) stage.classList.add('za-mini');
    }
    const liveBtn = byId('btn-live-voice-open');
    if (liveBtn) liveBtn.addEventListener('click', () => { window.zimilFanoos('listening'); maybeShrink(); });
    const sendBtn = byId('send-btn');
    if (sendBtn) sendBtn.addEventListener('click', () => setTimeout(maybeShrink, 400));
  });
})();
