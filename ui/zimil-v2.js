    (function () {
      const zEl = (id) => document.getElementById(id);
      const esc = (s) => String(s || '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
      // Record 37: URLs saved percent-encoded look broken/overflow cards —
      // decode for DISPLAY (href keeps the original) and wrap anywhere.
      const decodeSafe = (u) => {
        const s = String(u || '');
        try { return decodeURIComponent(s); } catch (e) { try { return decodeURI(s); } catch (e2) { return s; } }
      };
      let toastTimer = null;
      let currentUndoId = null;

      function zToast(msg, undoDecisionId) {
        const box = zEl('zimil-toast');
        const txt = zEl('zimil-toast-msg');
        const btn = zEl('zimil-toast-undo');
        if (!box || !txt || !btn) return;
        txt.textContent = msg;
        currentUndoId = undoDecisionId || null;
        btn.style.display = currentUndoId ? 'inline-block' : 'none';
        box.classList.add('show');
        if (toastTimer) clearTimeout(toastTimer);
        toastTimer = setTimeout(() => box.classList.remove('show'), currentUndoId ? 9000 : 3200);
      }

      const undoToastBtn = zEl('zimil-toast-undo');
      if (undoToastBtn) {
        undoToastBtn.onclick = async () => {
          if (!currentUndoId) return;
          const r = await fetch('/api/decisions/undo', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: currentUndoId }),
          });
          const d = await r.json();
          zToast(d.ok ? 'تم التراجع بنجاح وإرجاع الحالة السابقة.' : (d.error || 'تعذر التراجع.'));
          loadDecisions();
        };
      }

      function fmtSec(sec) {
        const s = Math.max(0, Math.floor(sec || 0));
        if (s >= 3600) return `${Math.floor(s / 3600)}س ${Math.floor((s % 3600) / 60)}د`;
        if (s >= 60) return `${Math.floor(s / 60)}د ${s % 60}ث`;
        return `${s}ث`;
      }

      function openZModal(id) {
        const ov = zEl('overlay');
        const m = zEl(id);
        if (ov) ov.classList.add('open');
        if (m) m.classList.add('open');
      }
      // Record 39 TRIAL (owner-approved, reversible via ZIMIL_FADE_SHEET=false):
      // sheets slide/fade out gradually instead of vanishing instantly.
      window.ZIMIL_FADE_SHEET = window.ZIMIL_FADE_SHEET !== false;
      function closeZModal(id) {
        const m = zEl(id);
        const fade = () => {
          if (m) m.classList.remove('open');
          const anyOpen = document.querySelector('.modal.open, .drawer.open');
          const ov = zEl('overlay');
          if (!anyOpen && ov) ov.classList.remove('open');
        };
        const card = m ? m.querySelector('.modal-card') : null;
        if (window.ZIMIL_FADE_SHEET && card && m.classList.contains('open')) {
          card.classList.remove('zimil-dragging');
          card.style.transform = '';
          card.classList.add('zimil-fading');
          setTimeout(() => { card.classList.remove('zimil-fading'); fade(); }, 300);
        } else {
          fade();
        }
      }
      // Drag-down-to-dismiss on the hub tabs bar (touch): sheet follows the
      // finger, past ~90px it fades away, otherwise it springs back.
      (function () {
        const tabs = document.getElementById('zimil-hub-tabs');
        const modal = document.getElementById('modal-zimil-hub');
        if (!tabs || !modal) return;
        const card = modal.querySelector('.modal-card');
        if (!card) return;
        let startY = null; let dy = 0;
        tabs.addEventListener('touchstart', (e) => {
          if (!window.ZIMIL_FADE_SHEET) return;
          startY = e.touches[0].clientY; dy = 0;
          card.classList.add('zimil-dragging');
        }, { passive: true });
        tabs.addEventListener('touchmove', (e) => {
          if (startY === null || !window.ZIMIL_FADE_SHEET) return;
          dy = Math.max(0, e.touches[0].clientY - startY);
          card.style.transform = 'translateY(' + dy + 'px)';
          card.style.opacity = String(Math.max(0.35, 1 - dy / 260));
        }, { passive: true });
        const endDrag = () => {
          if (startY === null) return;
          const shouldClose = dy > 90;
          startY = null;
          card.classList.remove('zimil-dragging');
          card.style.transform = '';
          card.style.opacity = '';
          if (shouldClose && window.ZIMIL_FADE_SHEET) closeZModal('modal-zimil-hub');
          dy = 0;
        };
        tabs.addEventListener('touchend', endDrag, { passive: true });
        tabs.addEventListener('touchcancel', endDrag, { passive: true });
      })();
      document.querySelectorAll('[data-close="modal-zimil-hub"], [data-close="modal-media"], [data-close="modal-image-gen"]').forEach((btn) => {
        btn.addEventListener('click', () => closeZModal(btn.getAttribute('data-close')));
      });
      const zOv = zEl('overlay');
      if (zOv) {
        zOv.addEventListener('click', () => {
          ['modal-zimil-hub', 'modal-media', 'modal-image-gen'].forEach((id) => {
            const m = zEl(id);
            if (m) m.classList.remove('open');
          });
        });
      }

      // Copy entire active chat
      const copyAllBtn = zEl('btn-copy-all');
      if (copyAllBtn) {
        copyAllBtn.onclick = async () => {
          try {
            const r = await fetch('/api/chats');
            const d = await r.json();
            const chats = d.chats || [];
            const active = chats.find((c) => c.id === d.active_id) || chats[0];
            if (!active || !(active.messages || []).length) {
              zToast('لا توجد رسائل لنسخها بعد.');
              return;
            }
            const fullText = active.messages.map((m) => `${m.role === 'user' ? 'أنت' : 'زميل دوز'}: ${m.content}`).join('\n\n---\n\n');
            await navigator.clipboard.writeText(fullText);
            zToast(`تم نسخ المحادثة كاملة (${active.messages.length} رسالة).`);
          } catch (_) {
            zToast('تعذر النسخ التلقائي — تأكد من صلاحية الحافظة.');
          }
        };
      }

      // Quiet auto-hiding digest banner (self-learning)
      let _digestHideTimer = null;
      let _digestDismissedKey = '';
      async function loadDigest() {
        try {
          const r = await fetch('/api/memory/digest');
          if (!r.ok) return;
          const d = await r.json();
          const b = zEl('zimil-digest-banner');
          const t = zEl('zimil-digest-text');
          if (!b || !t) return;
          if (d.has_updates) {
            const key = `${d.candidate_count || 0}:${d.pending_models_count || 0}`;
            if (key === _digestDismissedKey) {
              b.classList.remove('show');
              return;
            }
            const parts = [];
            if (d.candidate_count > 0) parts.push(`${d.candidate_count} درس للمراجعة (افتح الذاكرة)`);
            if (d.pending_models_count > 0) parts.push(`${d.pending_models_count} نموذج مجاني جديد بالرادار`);
            t.textContent = `تعلّم ذاتي: ${parts.join(' • ')}`;
            b.dataset.digestKey = key;
            b.classList.add('show');
            if (_digestHideTimer) clearTimeout(_digestHideTimer);
            _digestHideTimer = setTimeout(() => {
              _digestDismissedKey = key;
              b.classList.remove('show');
            }, 12000);
          } else {
            b.classList.remove('show');
          }
        } catch (_) {}
      }
      const digestOpen = zEl('zimil-digest-open');
      if (digestOpen) digestOpen.onclick = () => {
        const b = zEl('zimil-digest-banner');
        if (b) b.classList.remove('show');
        const mb = zEl('btn-memory');
        if (mb) mb.click();
      };
      const digestClose = zEl('zimil-digest-close');
      if (digestClose) digestClose.onclick = () => {
        if (_digestHideTimer) clearTimeout(_digestHideTimer);
        const b = zEl('zimil-digest-banner');
        if (b) {
          _digestDismissedKey = b.dataset.digestKey || _digestDismissedKey;
          b.classList.remove('show');
        }
      };

      // 1-Box smart lesson parser
      const parseBtn = zEl('quick-lesson-parse-btn');
      if (parseBtn) {
        parseBtn.onclick = async () => {
          const raw = (zEl('quick-lesson-input')?.value || '').trim();
          const box = zEl('quick-lesson-preview');
          if (!raw || !box) return;
          const r = await fetch('/api/memory/parse', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text: raw }),
          });
          const d = await r.json();
          if (!d.ok) { zToast(d.error || 'تعذر تحليل الجملة.'); return; }
          const pv = d.preview;
          box.style.display = 'block';
          box.innerHTML = `
            <div><strong>${esc(pv.kind)}</strong> • ${esc(pv.title)}</div>
            <div style="opacity:.85;margin:4px 0;">الحل: ${esc(pv.fix)}</div>
            <div style="display:flex;gap:6px;margin-top:6px;">
              <button class="btn-primary" id="ql-confirm-btn" type="button" style="flex:1;padding:5px 8px;">تأكيد وحفظ بالذاكرة</button>
              <button class="btn-secondary" id="ql-cancel-btn" type="button" style="padding:5px 8px;">إلغاء</button>
            </div>`;
          zEl('ql-cancel-btn').onclick = () => { box.style.display = 'none'; };
          zEl('ql-confirm-btn').onclick = async () => {
            const sr = await fetch('/api/memory', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(pv),
            });
            const sd = await sr.json();
            if (sd.ok) {
              zToast('تم حفظ الدرس بنجاح في الذاكرة.');
              zEl('quick-lesson-input').value = '';
              box.style.display = 'none';
              loadDecisions();
            } else {
              zToast(sd.error || 'تعذر حفظ الدرس.');
            }
          };
        };
      }

      // 24-hour Decision Log + 5-min Undo
      async function loadDecisions() {
        const list = zEl('zimil-decisions-list');
        if (!list) return;
        try {
          const r = await fetch('/api/decisions');
          if (!r.ok) return;
          const d = await r.json();
          const items = d.items || [];
          if (!items.length) {
            list.innerHTML = '<div class="small-muted">لا توجد قرارات خلال آخر 24 ساعة.</div>';
            return;
          }
          list.innerHTML = items.map((it) => `
            <div class="zimil-decision-item">
              <div style="display:flex;justify-content:space-between;gap:6px;">
                <strong>${esc(it.title)}</strong>
                <span class="badge">يُحذف خلال ${fmtSec(it.ttl_remaining_sec)}</span>
              </div>
              <div class="small-muted">${esc(it.summary || it.action)}</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                ${it.can_undo ? `<button class="mini-btn" data-zundo="${it.id}" type="button">تراجع (${fmtSec(it.undo_remaining_sec)})</button>` : (it.undone ? '<span class="badge">تم التراجع</span>' : '<span class="badge">انتهت مهلة الـ5د</span>')}
                <button class="mini-btn" data-zdel="${it.id}" type="button">حذف من السجل</button>
              </div>
            </div>`).join('');
          list.querySelectorAll('[data-zundo]').forEach((b) => {
            b.onclick = async () => {
              const ur = await fetch('/api/decisions/undo', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: Number(b.dataset.zundo) }) });
              const ud = await ur.json();
              zToast(ud.ok ? 'تم التراجع عن القرار.' : (ud.error || 'تعذر التراجع.'));
              loadDecisions();
            };
          });
          list.querySelectorAll('[data-zdel]').forEach((b) => {
            b.onclick = async () => {
              await fetch(`/api/decisions?id=${encodeURIComponent(b.dataset.zdel)}`, { method: 'DELETE' });
              loadDecisions();
            };
          });
        } catch (_) {}
      }
      const decRef = zEl('decisions-refresh-btn');
      if (decRef) decRef.onclick = loadDecisions;
      const memBtn = zEl('btn-memory');
      if (memBtn) memBtn.addEventListener('click', () => setTimeout(loadDecisions, 220));

      // Record 35 (owner two-button rule): pull the newest Drive copy and
      // FULLY replace ZiMiL's memory with it — old<->new both ways. A local
      // safety snapshot of the current copy is saved first (server-side).
      // Owner-only, from any surface the owner opens.
      window.zimilDriveLatest = async () => {
        // Record 36: the pull button opens the full numbered Drive version
        // list (update number + date + time per version). Pulling one row
        // FULLY replaces the SERVER memory with that version: a local
        // safety snapshot is always taken first, and for non-latest
        // versions the current copy is also uploaded as a NEW numbered
        // version before replacing — testing an old copy never loses the
        // newest one. Owner-only (enforced server-side).
        try {
          const _old36 = document.getElementById('zimil-drive-versions');
          if (_old36) { _old36.remove(); return; }
          const panel = document.createElement('div');
          panel.id = 'zimil-drive-versions';
          panel.style.cssText = 'position:fixed;left:12px;right:12px;bottom:12px;max-height:62vh;overflow:auto;z-index:9999;background:#0f172a;border:1px solid #334155;border-radius:14px;padding:12px;box-shadow:0 18px 50px rgba(0,0,0,.55);display:flex;flex-direction:column;gap:8px;';
          panel.innerHTML = '<div class="small-muted">📥 بنجيب كل نسخ Drive المرقّمة…</div>';
          document.body.appendChild(panel);
          const rr = await fetch('/api/backups/drive/list');
          const rd = await rr.json().catch(() => ({}));
          const items = (rd && rd.items) || [];
          if (!items.length) {
            panel.innerHTML = '<div class="small-muted">مفيش أي نسخة على Drive لسه — ارفع نسخة السيرفر الحالي الأول من زرار «احفظ نسخة السيرفر الحالي على Drive».</div><button class="mini-btn" type="button" id="zdrive-close36">✕ قفل</button>';
          } else {
            panel.innerHTML = '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;"><strong>📥 اسحب نسخة من Drive — اختار رقم التحديث</strong><button class="mini-btn" type="button" id="zdrive-close36">✕ قفل</button></div>'
              + '<div class="small-muted">السحب آمن: النسخة بتتفتح في فرع معزول — والأحدث العايشة على السيرفر لا تُمسّ أبداً. ولما تخلص دوس «↩️ ارجع للأحدث» في الشريط اللي فوق فالفرع يتمسح نهائياً.</div>'
              + items.map((x) => '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:7px 9px;border:1px solid rgba(52,211,153,.25);border-radius:10px;">'
                + '<span><strong>' + (x.version ? ('v' + String(x.version).padStart(3, '0')) : '—') + '</strong> • ' + esc(x.date_text || '') + ' ' + esc(x.time_text || '') + (x.is_latest ? ' <span class="badge ok">الأحدث</span>' : '') + '<br><span class="small-muted" dir="ltr">' + esc(x.name || '') + '</span></span>'
                + '<button class="btn-primary" type="button" data-zdrivever="' + esc(x.id || '') + '" data-zdrivelatest="' + (x.is_latest ? '1' : '0') + '" style="padding:4px 10px;white-space:nowrap;">📥 اسحب دي</button></div>').join('');
          }
          const _close36 = panel.querySelector('#zdrive-close36');
          if (_close36) _close36.onclick = () => panel.remove();
          panel.querySelectorAll('[data-zdrivever]').forEach((b) => {
            b.onclick = async () => {
              // Record 38 (owner rule #17 replacement): pulling a version
              // opens it as an ISOLATED branch — the newest server memory is
              // never touched. «ارجع للأحدث» erases the branch completely.
              const _msg = 'سحب آمن بفرع معزول: النسخة الأحدث على السيرفر هتفضل زي ما هي بالحرف، والنسخة اللي اخترتها هتتفتح في فرع/نسخة منفصلة تجرّب عليها براحتك.\nلو دوست «ارجع للأحدث» الفرع هيتمسح نهائياً وكأن لم يكن، والشغل يرجع للأحدث كما كان.\n\nأكمل؟';
              if (!window.confirm(_msg)) return;
              zToast('📥 بنسحب النسخة المختارة من Drive لفرع معزول…');
              const r2 = await fetch('/api/backups/drive/open-version', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ file_id: b.dataset.zdrivever }) });
              const d2 = await r2.json().catch(() => ({}));
              if (r2.ok && d2.ok !== false) {
                const rep = d2.counts || {};
                zToast('✅ اتفتحت في فرع معزول (' + ((d2.branch || {}).name || '') + ') — موثّق: ' + (rep.verified || 0) + ' • مرشّح: ' + (rep.candidate || 0) + ' — الأحدث على السيرفر لم يتغير.');
                panel.remove();
                if (window.zimilShowBranchBanner) window.zimilShowBranchBanner(d2.branch || {});
                setTimeout(() => location.reload(), 900);
              } else {
                zToast(d2.error || 'تعذر السحب من Drive — الزر ده للمالك فقط');
              }
            };
          });
        } catch (e) {
          zToast('تعذر فتح قائمة نسخ Drive — جرّب تاني');
        }
      };

      // Record 38: isolated-branch banner — visible in EVERY version/surface
      // while a pulled Drive copy is open, with the way back to latest.
      window.zimilShowBranchBanner = (branch) => {
        let banner = document.getElementById('zimil-branch-banner');
        if (!banner) {
          banner = document.createElement('div');
          banner.id = 'zimil-branch-banner';
          banner.style.cssText = 'position:fixed;top:10px;left:12px;right:12px;z-index:10000;background:linear-gradient(90deg,#7c2d12,#9a3412);color:#ffedd5;border:1px solid #fdba74;border-radius:14px;padding:10px 12px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;box-shadow:0 14px 40px rgba(0,0,0,.5);';
          document.body.appendChild(banner);
        }
        const ver = branch && branch.version ? 'v' + String(branch.version).padStart(3, '0') : '';
        banner.innerHTML = '<span style="font-weight:700;">🌿 أنت دلوقتي على فرع نسخة قديمة ' + (ver ? esc(ver) + ' ' : '') + '(' + esc((branch && branch.name) || '') + ') — الأحدث الأصلية على السيرفر سليمة ومتلمستش.</span>'
          + '<button type="button" id="zimil-branch-close" class="btn-primary" style="padding:6px 12px;white-space:nowrap;">↩️ ارجع للأحدث (يمسح الفرع)</button>';
        const cb = banner.querySelector('#zimil-branch-close');
        if (cb) cb.onclick = async () => {
          if (!window.confirm('هترجع للأحدث وفرع النسخة القديمة هيتمسح نهائياً بكل حاجة فيه من السيرفر — وكأنه مكنش موجود. أكمل؟')) return;
          try {
            const r = await (await fetch('/api/backups/drive/branch/close', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
            if (r && r.ok) { zToast('✅ رجعت للأحدث — الفرع اتمسح نهائياً.'); setTimeout(() => location.reload(), 700); }
            else zToast((r && r.error) || 'تعذر الرجوع للأحدث');
          } catch (e) { zToast('تعذر الرجوع للأحدث — جرّب تاني'); }
        };
      };
      // Show the banner on load when a branch is still open (any device).
      (async () => {
        try {
          const h = await (await fetch('/api/backups/drive/branches', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
          if (h && h.active_branch) window.zimilShowBranchBanner(h.active_branch);
        } catch (_) {}
      })();

      // Record 38: Drive-health top banner — drops from the top like a phone
      // notification, repeats every 30 minutes while ignored, and vanishes
      // forever once acted on (upload/cancel) or once sync is healthy again.
      (function () {
        const KEY = 'zimil_drive_health_banner';
        const REPEAT_MS = 30 * 60 * 1000;
        const hideBanner = () => { const b = document.getElementById('zimil-drive-health-banner'); if (b) b.remove(); };
        const showBanner = (item) => {
          hideBanner();
          const b = document.createElement('div');
          b.id = 'zimil-drive-health-banner';
          b.setAttribute('role', 'alert');
          b.style.cssText = 'position:fixed;top:10px;left:12px;right:12px;z-index:10001;background:linear-gradient(90deg,#082f49,#0c4a6e);color:#e0f2fe;border:1px solid #38bdf8;border-radius:16px;padding:12px 14px;box-shadow:0 18px 50px rgba(0,0,0,.55);display:flex;gap:10px;align-items:center;flex-wrap:wrap;';
          b.innerHTML = '<span style="flex:1;min-width:200px;"><strong>📡 ' + esc(item.title || 'مزامنة Drive محتاجة نسخة جديدة') + '</strong><br><span class="small-muted" style="color:#bae6fd;">' + esc(item.body || '') + '</span></span>'
            + '<button type="button" id="zdh-upload" class="btn-primary" style="padding:7px 12px;white-space:nowrap;">📤 اعمل نسخة Drive دلوقتي</button>'
            + '<button type="button" id="zdh-dismiss" class="btn-secondary" style="padding:7px 12px;white-space:nowrap;">إلغاء</button>';
          document.body.appendChild(b);
          try { localStorage.setItem(KEY, JSON.stringify({ id: item.id, at: Date.now() })); } catch (_) {}
          const done = async (act) => {
            hideBanner();
            try {
              if (act === 'upload') {
                zToast('📤 بنرفع نسخة Drive جديدة دلوقتي…');
                const r = await (await fetch('/api/backups/drive/upload', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json().catch(() => ({}));
                if (r && (r.ok || r.file_id)) zToast('✅ اترفعت نسخة Drive جديدة: ' + (r.name || '') + (r.version ? ' (v' + String(r.version).padStart(3, '0') + ')' : ''));
                else zToast((r && r.error) || 'تعذر الرفع — جرّب من قسم النسخ الاحتياطي');
              }
              await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'resolve', id: Number(item.id) }) }).catch(() => {});
            } catch (_) {}
            try { localStorage.removeItem(KEY); } catch (_) {}
          };
          const up = b.querySelector('#zdh-upload'); if (up) up.onclick = () => done('upload');
          const dis = b.querySelector('#zdh-dismiss'); if (dis) dis.onclick = () => done('dismiss');
          setTimeout(hideBanner, 25000);
          try {
            if ('Notification' in window && Notification.permission === 'granted') {
              new Notification(item.title || '📡 مزامنة Drive', { body: item.body || '', icon: '/icon-192.png' });
            }
          } catch (_) {}
        };
        const poll = async () => {
          try {
            const d = await (await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'list' }) })).json();
            if (!d || !d.ok) return;
            const item = (d.items || []).find((x) => x.status === 'pending' && x.kind === 'drive_health');
            if (!item) { hideBanner(); try { localStorage.removeItem(KEY); } catch (_) {} return; }
            let last = null;
            try { last = JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (_) {}
            const fresh = !last || last.id !== item.id || (Date.now() - Number(last.at || 0) >= REPEAT_MS);
            if (fresh && !document.getElementById('zimil-drive-health-banner')) showBanner(item);
          } catch (_) {}
        };
        poll();
        setInterval(poll, 60000);
      })();

      // Record 39: URGENT voice alerts — ZiMiL proactively SPEAKS critical
      // problems to the owner (kind='urgent_voice'), repeats every 10
      // minutes while unopened, and never again once seen/resolved. One of
      // only two repeating alerts (the other is Drive health @30min).
      (function () {
        const KEY = 'zimil_urgent_voice_spoken';
        const REPEAT_MS = 10 * 60 * 1000;
        const hideUrgent = () => { const b = document.getElementById('zimil-urgent-voice-banner'); if (b) b.remove(); };
        const speakUrgent = (text) => {
          try {
            if (!('speechSynthesis' in window)) return;
            window.speechSynthesis.cancel();
            const clean = String(text || '').replace(/<[^>]*>/g, ' ').slice(0, 320);
            if (!clean.trim()) return;
            const u = new SpeechSynthesisUtterance(clean);
            u.lang = 'ar-EG';
            u.rate = 1.0;
            const v = window.speechSynthesis.getVoices().find((x) => /^ar/i.test(x.lang || ''));
            if (v) u.voice = v;
            window.speechSynthesis.speak(u);
          } catch (_) {}
        };
        const showUrgent = (item) => {
          hideUrgent();
          const b = document.createElement('div');
          b.id = 'zimil-urgent-voice-banner';
          b.setAttribute('role', 'alert');
          b.style.cssText = 'position:fixed;top:10px;left:12px;right:12px;z-index:10002;background:linear-gradient(90deg,#450a0a,#7f1d1d);color:#fee2e2;border:1px solid #f87171;border-radius:16px;padding:12px 14px;box-shadow:0 18px 50px rgba(0,0,0,.6);display:flex;gap:10px;align-items:center;flex-wrap:wrap;';
          b.innerHTML = '<span style="flex:1;min-width:200px;"><strong>🚨 ' + esc(item.title || 'تنبيه عاجل من زميل') + '</strong><br><span class="small-muted" style="color:#fecaca;">' + esc(item.body || '') + '</span></span>'
            + '<button type="button" id="zuv-open" class="btn-primary" style="padding:7px 12px;white-space:nowrap;">👀 شوفتو — افتح الحل</button>'
            + '<button type="button" id="zuv-repeat" class="btn-secondary" style="padding:7px 12px;white-space:nowrap;">🔊 عيده صوت</button>';
          document.body.appendChild(b);
          const done = async () => {
            hideUrgent();
            try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch (_) {}
            try {
              await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'resolve', id: Number(item.id) }) }).catch(() => {});
            } catch (_) {}
          };
          const op = b.querySelector('#zuv-open'); if (op) op.onclick = done;
          const rp = b.querySelector('#zuv-repeat'); if (rp) rp.onclick = () => speakUrgent((item.title || '') + ' ' + (item.body || ''));
        };
        const pollUrgent = async () => {
          try {
            const d = await (await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'list' }) })).json();
            if (!d || !d.ok) return;
            const items = (d.items || []).filter((x) => x.status === 'pending' && (x.kind === 'urgent_voice' || x.kind === 'digest-voice'));
            // Record 40: the periodic project report is now SPOKEN on
            // every surface (browser/app), not only Telegram.
            if (!items.length) { hideUrgent(); return; }
            let spoken = {};
            try { spoken = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (_) {}
            for (const item of items) {
              const lastAt = Number(spoken[String(item.id)] || 0);
              if (!lastAt || Date.now() - lastAt >= REPEAT_MS) {
                spoken[String(item.id)] = Date.now();
                try { localStorage.setItem(KEY, JSON.stringify(spoken)); } catch (_) {}
                showUrgent(item);
                speakUrgent((item.title || 'تنبيه') + '. ' + (item.body || ''));
                break;
              }
            }
          } catch (_) {}
        };
        pollUrgent();
        setInterval(pollUrgent, 60000);
        document.addEventListener('visibilitychange', () => { if (!document.hidden) pollUrgent(); });
      })();

      // Zimil Hub Modal (6 tabs)
      async function _renderHubTabInner(tab) {
        const body = zEl('zimil-hub-body');
        if (!body) return;
        document.querySelectorAll('#zimil-hub-tabs .zimil-tab').forEach((t) => t.classList.toggle('active', t.dataset.ztab === tab));
        body.innerHTML = '<div class="small-muted">جاري التحميل...</div>';

        if (tab === 'agents') {
          // Record 31 privacy: the roster is OWNER-ONLY. Regular users only
          // ever meet ZiMiL working solo.
          if (document.body.classList.contains('is-regular-user')) {
            body.innerHTML = '<div class="small-muted">زميل بيشتغل بنفسه من الأول للآخر لخدمتك — اسأله في أي مجال (بحث، كتابة، تحليل، تصميم، حسابات) وهيساعدك فوراً، وكل خطوة بتظهر في الشات لايف.</div>';
            return;
          }
          const d = await (await fetch('/api/agents')).json();
          const votes = d.votes || [];
          body.innerHTML = `<div class="small-muted" style="margin-bottom:4px;">كل وكيل له <strong>مكتب واحد محدد</strong> وحدود واضحة — ممنوع تداخل الاختصاصات!</div>
            <div class="zimil-agent-grid">${(d.agents || []).map((a) => `
            <div class="zimil-agent-card" style="border-color:${esc(a.color)}44;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">
                <strong style="color:${esc(a.color)};">${esc(a.icon)} ${esc(a.name)}</strong>
                <span class="badge" style="font-size:0.62rem;">🧠 ${a.memory_count || 0}</span>
              </div>
              <div style="font-size:0.7rem;opacity:.9;margin-bottom:2px;">🏢 ${esc(a.office || a.role)}</div>
              <div class="small-muted">${esc(a.description)}</div>
              ${a.boundaries ? `<div style="font-size:0.66rem;color:#94a3b8;margin-top:3px;border-top:1px dashed rgba(148,163,184,0.2);padding-top:3px;">🚧 ${esc(a.boundaries)}</div>` : ''}
            </div>`).join('')}</div>
            ${votes.length ? `<div class="zimil-menu-group-title" style="margin-top:8px;">🗳️ سجل التصويت الجماعي وتصحيح الأخطاء</div>
              ${votes.slice(0, 5).map((v) => `<div class="zimil-decision-item"><div style="display:flex;justify-content:space-between;"><strong>${esc(v.target_agent)}</strong><span class="badge ${v.status === 'approved' ? 'ok' : ''}">${esc(v.status)} (${v.agree}/${v.disagree})</span></div><div class="small-muted">${esc(v.issue)}</div></div>`).join('')}` : ''}`;
          return;
        }
        if (tab === 'audit') {
          const d = await (await fetch('/api/audit/status')).json();
          const pending = d.pending || [];
          const hrs = d.interval_hours || 72;
          const cleanHrs = d.cleanup_interval_hours || 240;
          body.innerHTML = `
            <div class="zimil-decision-item" style="background:rgba(15,23,42,0.72);">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                <span class="small-muted"><strong>الفحص الدوري للنماذج والدروس:</strong> كل <strong>${Math.round(hrs/24)} أيام (${hrs} ساعة)</strong> — بموافقتك فقط!</span>
                <button class="btn-primary" id="zaud-run" type="button" style="padding:5px 10px;">🔍 فحص الآن</button>
              </div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:6px;padding-top:6px;border-top:1px solid rgba(148,163,184,0.16);">
                <span class="small-muted"><strong>التنظيف والصيانة الشاملة:</strong> كل <strong>${Math.round(cleanHrs/24)} أيام (${cleanHrs} ساعة)</strong> — كاش + ترتيب وسوم + VACUUM (ممنوع مسح محادثاتك!).</span>
                <button class="btn-secondary" id="zaud-clean" type="button" style="padding:5px 10px;">🧹 تنظيف شامل الآن</button>
              </div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:6px;padding-top:6px;border-top:1px solid rgba(148,163,184,0.16);">
                <span class="small-muted"><strong>🕸️ خريطة المعرفة والتعارضات:</strong> يربط الدروس المتشابهة (للدمج) ويمسك المتعاكسة (لمنع اللخبطة) + مراجعة الدروس القديمة (>60 يوم).</span>
                <button class="btn-secondary" id="zaud-graph" type="button" style="padding:5px 10px;">🕸️ افحص الخريطة</button>
              </div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:6px;padding-top:6px;border-top:1px solid rgba(148,163,184,0.16);">
                <span class="small-muted"><strong>🌊 رادار تحديث الذاكرة (Live Drift Guard):</strong> يكتشف أي درس تقني قديم (نماذج/أسعار/API مر عليها >14 يوم) لتحديثه فوراً.</span>
                <button class="btn-secondary" id="zaud-drift" type="button" style="padding:5px 10px;">🌊 افحص التحديثات</button>
              </div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:6px;padding-top:6px;border-top:1px solid rgba(148,163,184,0.16);">
                <span class="small-muted"><strong>🔬 فحص زميل نفسه بالكامل:</strong> مسح ملف بملف وسطر بسطر — أخطاء صياغة، تعريفات مكررة، كود ميت محتمل، بنود TODO. قراءة فقط: التنظيف والحذف بقرارك أنت.</span>
                <button class="btn-secondary" id="zaud-inspect" type="button" style="padding:5px 10px;">🔬 افحص الكود كله</button>
                <button class="btn-primary" id="zaud-cleanup" type="button" style="padding:5px 10px;">🧹 نظّف ورتّب بأمان</button>
              </div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:6px;padding-top:6px;border-top:1px solid rgba(148,163,184,0.16);">
                <span class="small-muted"><strong>🛡️ الفحص الأمني:</strong> أسرار مكشوفة + حماية .env + ثغرات المكتبات المعروفة + نقاط حساسة. الآمن يُصلح تلقائياً، والباقي تقرير عربي كامل (الضرر + الإصلاح + أدوات دفاع). يشتغل تلقائياً كمان مرتين يومياً.</span>
                <button class="btn-primary" id="zaud-security" type="button" style="padding:5px 10px;">🛡️ افحص الأمان</button>
              </div>
              <div id="zaud-inspect-out" class="small-muted" style="margin-top:6px;display:none;"></div>
              <div id="zaud-cleanup-out" class="small-muted" style="margin-top:6px;display:none;"></div>
              <div id="zaud-security-out" class="small-muted" style="margin-top:6px;display:none;"></div>
              <div id="zaud-graph-out" class="small-muted" style="margin-top:6px;display:none;"></div>
              <div id="zaud-drift-out" class="small-muted" style="margin-top:6px;display:none;"></div>
            </div>
            <div style="display:flex;flex-direction:column;gap:6px;">
              ${pending.length ? pending.map((f) => `
                <div class="zimil-decision-item">
                  <div style="display:flex;justify-content:space-between;gap:6px;align-items:center;">
                    <strong>${esc(f.title)}</strong>
                    <span class="badge ${f.kind === 'stale_review' ? 'ok' : 'danger'}">${f.kind === 'dead_model' ? 'نموذج ضعيف' : f.kind === 'stale_review' ? 'تجديد ثقة (>60 يوم)' : 'درس مكرر'}</span>
                  </div>
                  <div class="small-muted">${esc(f.reason)}</div>
                  <div style="display:flex;gap:6px;">
                    <button class="btn-primary" data-zares="approve" data-zaid="${f.id}" type="button" style="padding:4px 10px;">موافقة وتنفيذ</button>
                    <button class="btn-secondary" data-zares="reject" data-zaid="${f.id}" type="button" style="padding:4px 10px;">رفض</button>
                  </div>
                </div>`).join('') : '<div class="small-muted">✅ الذاكرة والنماذج نظيفة — لا توجد ملاحظات معلقة حالياً.</div>'}
            </div>
            <details style="margin-top:6px;padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(51,158,201,0.22);" open>
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#7dd3fc;">🧰 مساعد جسر: ربط وتثبيت الأدوات الناقصة بسهولة</summary>
              <div id="zaud-helper-box" style="display:flex;flex-direction:column;gap:6px;margin-top:8px;"><span class="small-muted">جاري التحميل...</span></div>
            </details>`;
          zEl('zaud-run').onclick = async () => {
            zToast('جاري تشغيل فحص النماذج والدروس...');
            const r = await (await fetch('/api/audit/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ force: true }) })).json();
            zToast(`اكتمل الفحص • ${r.new_findings || 0} ملاحظة جديدة.`);
            renderHubTab('audit');
          };
          zEl('zaud-clean').onclick = async () => {
            zToast('جاري التنظيف الشامل وتحسين قاعدة البيانات...');
            const c = await (await fetch('/api/audit/cleanup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ force: true }) })).json();
            zToast(c.ok ? `تم التنظيف • كاش محذوف: ${c.expired_cache_removed} • وسوم منسّقة: ${c.tags_normalized} • توفير: ${c.saved_bytes}B` : 'تعذر التنظيف');
          };
          zEl('zaud-graph').onclick = async () => {
            const out = zEl('zaud-graph-out');
            if (out) { out.style.display = 'block'; out.textContent = 'جاري تحليل تشابه وتعارض الدروس...'; }
            const g = await (await fetch('/api/memory/graph/scan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
            if (!out) return;
            const items = g.items || [];
            out.innerHTML = g.ok
              ? `✅ روابط جديدة: <strong>${g.links_added || 0}</strong> • تعارضات مكتشفة: <strong>${g.contradictions_found || 0}</strong>` +
                (items.slice(0, 6).map((x) => `<div style="margin-top:5px;padding:4px;border-radius:8px;background:rgba(15,23,42,0.5);">• درس #${x.from_id} ↔ #${x.to_id}: <strong>${esc(x.relation === 'contradicts' ? '⚠️ تعارض' : x.relation === 'similar' ? '🔁 مشابه للدمج' : '➕ متكامل')}</strong> (${Math.round((x.score||0)*100)}%) — ${esc(x.note)}${x.context_note ? `<div style="color:#fde68a;">📌 السياق: ${esc(x.context_note)}</div>` : ''}</div>`).join(''))
              : '❌ تعذر الفحص';
          };
          if (zEl('zaud-drift')) zEl('zaud-drift').onclick = async () => {
            const out = zEl('zaud-drift-out');
            if (out) { out.style.display = 'block'; out.textContent = 'جاري فحص الدروس سريعة التغيّر...'; }
            const dr = await (await fetch('/api/drift/scan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"days":14}' })).json();
            if (!out) return;
            out.innerHTML = dr.ok
              ? `🌊 دروس تحتاج تحديث (>14 يوم): <strong>${dr.flagged_count || 0}</strong>` +
                (dr.items || []).slice(0, 5).map((x) => `<div>• <strong>${esc(x.title)}</strong> (${x.age_days} يوم) — ${esc(x.reason)}</div>`).join('')
              : '❌ تعذر الفحص';
          };
          if (zEl('zaud-inspect')) zEl('zaud-inspect').onclick = async () => {
            const out = zEl('zaud-inspect-out');
            if (out) { out.style.display = 'block'; out.textContent = 'جاري فحص كود زميل نفسه سطراً بسطر…'; }
            try {
              const r = await (await fetch('/api/self-inspect', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
              if (!out) return;
              if (!r.ok) { out.textContent = '❌ ' + (r.error || 'تعذر الفحص'); return; }
              out.innerHTML = `<div class="zimil-decision-item" style="margin-top:6px;">
                <strong>🔬 نتيجة الفحص الشامل</strong> <span class="badge">${esc(r.verdict || '')}</span>
                <div class="small-muted" style="margin-top:6px;">ملفات مفحوصة: <strong>${r.files_scanned}</strong> (بايثون: ${r.python_files}) • أسطر بايثون: <strong>${r.total_lines_python}</strong> • TODO/FIXME: <strong>${r.todo_count}</strong></div>
                ${(r.syntax_errors || []).length ? `<div style="margin-top:6px;color:#fca5a5;">❌ أخطاء صياغة (${r.syntax_errors.length}):<br/>${r.syntax_errors.map((e) => `• ${esc(e.path)}:${e.line} — ${esc(e.error)}`).join('<br/>')}</div>` : '<div class="small-muted" style="margin-top:6px;">✅ لا أخطاء صياغة إطلاقاً.</div>'}
                ${(r.duplicate_definitions || []).length ? `<div style="margin-top:6px;color:#fcd34d;">⚠️ تعريفات مكررة (الأول ميت بصمت):<br/>${r.duplicate_definitions.map((d) => `• ${esc(d.name)} في ${esc(d.path)} (سطران ${(d.lines || []).join('، ')})`).join('<br/>')}</div>` : ''}
                ${(r.dead_code_candidates || []).length ? `<details style="margin-top:6px;"><summary style="cursor:pointer;">🧹 كود ميت محتمل (مش مستخدم في أي مكان) — ${r.dead_code_candidates.length}</summary><div class="small-muted" style="margin-top:4px;">${r.dead_code_candidates.map((d) => `• <code dir="ltr">${esc(d.name)}</code> — ${esc(d.defined_in)}`).join('<br/>')}<br/>ملحوظة: ترشيح احتمالي للمراجعة فقط — لا يُحذف شيء إلا بقرارك.</div></details>` : ''}
                ${(r.largest_files || []).length ? `<details style="margin-top:6px;"><summary style="cursor:pointer;">📏 أكبر الملفات (للترتيب لاحقاً)</summary><div class="small-muted" style="margin-top:4px;">${r.largest_files.map((f) => `• ${esc(f.path)} — ${f.lines} سطر`).join('<br/>')}</div></details>` : ''}
                ${(r.workflow_steps || []).length ? `<details style="margin-top:6px;"><summary style="cursor:pointer;">👣 خطوات عمل الفحص نفسه (إيه اللي حصل بالظبط)</summary><div class="small-muted" style="margin-top:4px;">${r.workflow_steps.map((s, i) => `${i + 1}. ${esc(s)}`).join('<br/>')}</div></details>` : ''}
              </div>`;
            } catch (e) { if (out) out.textContent = '❌ تعذر الفحص — جرّب تاني.'; }
          };
          if (zEl('zaud-cleanup')) zEl('zaud-cleanup').onclick = async () => {
            const out = zEl('zaud-cleanup-out');
            if (out) { out.style.display = 'block'; out.textContent = 'جاري تنظيف الكاش القابل لإعادة التوليد فقط (الكود لا يُمسّ)…'; }
            try {
              const r = await (await fetch('/api/self-inspect/cleanup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ apply: true }) })).json();
              if (!out) return;
              if (!r.ok) { out.textContent = '❌ ' + (r.error || 'تعذر التنظيف'); return; }
              out.innerHTML = `<div class="zimil-decision-item" style="margin-top:6px;">
                <strong>🧹 نتيجة التنظيف والترتيب</strong> <span class="badge">${esc(r.verdict || '')}</span>
                <div class="small-muted" style="margin-top:6px;">عناصر متشالة: <strong>${r.removed_count}</strong> • بايتات متحررة: <strong>${r.bytes_found}</strong> • ملفات مصدر متلمسة: <strong>0</strong></div>
                ${(r.steps || []).length ? `<details style="margin-top:6px;" open><summary style="cursor:pointer;">👣 خطوات التنظيف بالتفصيل — ${r.steps.length} عنصر</summary><div class="small-muted" style="margin-top:4px;">${r.steps.map((s) => `• ${esc(s.path)} — ${s.bytes} بايت ${s.done ? '✅ اتشال' : ''}`).join('<br/>')}</div></details>` : ''}
                <div class="small-muted" style="margin-top:6px;">${esc(r.note || '')}</div>
              </div>`;
            } catch (e) { if (out) out.textContent = '❌ تعذر التنظيف — جرّب تاني.'; }
          };
          if (zEl('zaud-security')) zEl('zaud-security').onclick = async () => {
            const out = zEl('zaud-security-out');
            if (out) { out.style.display = 'block'; out.textContent = 'جاري الفحص الأمني الشامل…'; }
            try {
              const r = await (await fetch('/api/security/scan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ auto_fix: true }) })).json();
              if (!out) return;
              if (!r.ok) { out.textContent = '❌ ' + (r.error || 'تعذر الفحص الأمني'); return; }
              const sevBadge = (s) => s === 'critical' ? '<span class="badge danger">حرج</span>' : (s === 'warning' ? '<span class="badge">تحذير</span>' : '<span class="badge ok">ملاحظة</span>');
              out.innerHTML = `<div class="zimil-decision-item" style="margin-top:6px;">
                <strong>🛡️ نتيجة الفحص الأمني</strong> <span class="badge">${esc(r.verdict || '')}</span>
                ${(r.auto_fixed || []).length ? `<div class="small-muted" style="margin-top:6px;color:#6ee7b7;">🔧 أُصلح تلقائياً (آمن فقط): ${r.auto_fixed.map((x) => esc(x)).join('، ')}</div>` : ''}
                <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                ${(r.findings || []).map((f) => `<div class="zimil-decision-item" style="padding:7px;">${sevBadge(f.severity)} <strong>${esc(f.title)}</strong>${f.auto_fixed ? ' <span class="badge ok">أُصلح ✓</span>' : ''}
                  <div class="small-muted">${esc(f.detail)}</div>
                  <div class="small-muted" style="color:#7dd3fc;">الإصلاح: ${esc(f.fix)}</div></div>`).join('')}
                </div>
                ${(r.recommendations || []).length ? `<details style="margin-top:8px;"><summary style="cursor:pointer;">🧭 اقتراحات دفاع إضافية</summary><div class="small-muted" style="margin-top:4px;">${r.recommendations.map((x) => `• ${esc(x)}`).join('<br/>')}</div></details>` : ''}
              </div>`;
            } catch (e) { if (out) out.textContent = '❌ تعذر الفحص الأمني — جرّب تاني.'; }
          };
          body.querySelectorAll('[data-zares]').forEach((b) => {
            b.onclick = async () => {
              const rr = await (await fetch('/api/audit/resolve', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: Number(b.dataset.zaid), action: b.dataset.zares }) })).json();
              zToast(rr.ok ? (b.dataset.zares === 'approve' ? 'تم التنفيذ بنجاح!' : 'تم الرفض.') : (rr.error || 'خطأ'));
              renderHubTab('audit');
            };
          });
          fetch('/api/tools/helper').then((r) => r.json()).then((hd) => {
            const box = zEl('zaud-helper-box');
            if (!box || !hd.ok) return;
            const allTools = hd.items || [];
            const todoTools = allTools.filter((t) => !t.ready);
            const doneTools = allTools.filter((t) => t.ready);
            box.innerHTML = (todoTools.length ? todoTools.map((t) => `
              <div class="zimil-decision-item" style="padding:7px;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                  <strong>${esc(t.name)}</strong>
                  <span class="badge">${t.auth_needed === 'login' ? 'يحتاج ربط' : (t.kind === 'github_cloud' ? 'سحابي/GitHub' : 'أمر Termux')}</span>
                </div>
                <div class="small-muted">${esc(t.why)}</div>
                <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
                  <code dir="ltr" style="font-size:0.68rem;padding:2px 6px;border-radius:6px;background:rgba(2,6,23,0.7);color:#bae6fd;">${esc(t.command)}</code>
                  <button class="mini-btn" type="button" data-copy-cmd="${esc(t.command)}">📋 نسخ</button>
                  ${t.link ? `<a href="${esc(t.link)}" target="_blank" rel="noopener" style="font-size:0.7rem;color:#339ec9;">اربط / افتح ↗</a>` : ''}
                </div>
              </div>`).join('') : '<div class="small-muted">✅ ممتاز! كل الأدوات المقترحة جاهزة بالفعل.</div>')
              + (doneTools.length ? `<details style="margin-top:6px;"><summary class="small-muted" style="cursor:pointer;">✅ أدوات مثبتة وجاهزة (${doneTools.length})</summary><div class="small-muted" style="margin-top:4px;">${doneTools.map((x) => '• ' + esc(x.name)).join('<br>')}</div></details>` : '');
            box.querySelectorAll('[data-copy-cmd]').forEach((cb) => {
              cb.onclick = () => {
                navigator.clipboard?.writeText(cb.dataset.copyCmd || '');
                zToast('تم نسخ الأمر — الصقه في Termux!');
              };
            });
          }).catch(() => {});
          return;
        }
        if (tab === 'skills') {
          const d = await (await fetch('/api/skills')).json();
          const installed = d.installed || [];
          const curated = d.curated || [];
          const instRepos = new Set(installed.map((s) => s.repo));
          const pendingCurated = curated.filter((c) => !instRepos.has(c.repo));
          body.innerHTML = `
            <div class="small-muted">مهارات <strong>SKILL.md</strong> الجاهزة: إرشادات Markdown <strong>فقط</strong> بدون تشغيل كود — ويفحصها فحص أمني صارم قبل الحفظ. أي مهارة تثبّتها تختفي فوراً من قائمة الاقتراحات وتتنقل لقسم «مثبّتة».</div>
            <div style="display:flex;gap:6px;">
              <input class="field-input" id="zsk-repo" type="text" placeholder="owner/repo أو رابط GitHub" dir="ltr" style="flex:1;">
              <button class="btn-primary" id="zsk-install" type="button">تثبيت آمن</button>
            </div>
            <div class="zimil-menu-group-title" style="margin-top:4px;">حزم مقترحة لم تُثبّت بعد (${pendingCurated.length})</div>
            <div style="display:flex;flex-direction:column;gap:6px;">
              ${pendingCurated.length ? pendingCurated.map((c) => `
                <div class="zimil-skill-card">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                    <strong>${esc(c.label)}</strong>
                    <button class="btn-primary" data-zsk-add="${esc(c.repo)}" type="button" style="padding:4px 10px;font-size:0.74rem;">تثبيت</button>
                  </div>
                  <div class="small-muted">${esc(c.summary)}</div>
                  <span class="badge" dir="ltr" style="align-self:flex-start;">${esc(c.repo)}</span>
                </div>`).join('') : '<div class="small-muted">✅ ممتاز! كل الحزم المقترحة مثبّتة بالفعل.</div>'}
            </div>
            <details style="margin-top:6px;">
              <summary class="zimil-menu-group-title" style="cursor:pointer;">✅ المهارات المثبّتة والمفعّلة (${installed.length})</summary>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:6px;">
                ${installed.length ? installed.map((s) => `
                  <div class="zimil-skill-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                      <strong dir="ltr">${esc(s.repo)}</strong>
                      <div style="display:flex;gap:5px;">
                        <button class="mini-btn" data-zsk-tog="${esc(s.id)}" data-en="${s.enabled ? '0' : '1'}" type="button">${s.enabled ? '✅ مفعّلة' : 'موقوفة'}</button>
                        <button class="mini-btn" data-zsk-del="${esc(s.id)}" type="button" style="border-color:rgba(248,113,113,0.45);color:#fca5a5;">حذف</button>
                      </div>
                    </div>
                    <div class="small-muted">${esc(s.description || s.source_file)} (${s.chars || 0} حرف)</div>
                  </div>`).join('') : '<div class="small-muted">لا توجد مهارات مثبّتة بعد.</div>'}
              </div>
            </details>`;
          const doInstall = async (repoStr) => {
            if (!repoStr) return;
            zToast('جاري الفحص الأمني والتثبيت...');
            const r = await (await fetch('/api/skills/install', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ repo: repoStr }) })).json();
            zToast(r.ok ? 'تم تثبيت المهارة بأمان!' : (r.error || 'تعذر التثبيت'));
            renderHubTab('skills');
          };
          zEl('zsk-install').onclick = () => doInstall(zEl('zsk-repo').value.trim());
          body.querySelectorAll('[data-zsk-add]').forEach((b) => { b.onclick = () => doInstall(b.dataset.zskAdd); });
          body.querySelectorAll('[data-zsk-tog]').forEach((b) => {
            b.onclick = async () => {
              await fetch('/api/skills/toggle', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: b.dataset.zskTog, enabled: b.dataset.en === '1' }) });
              renderHubTab('skills');
            };
          });
          body.querySelectorAll('[data-zsk-del]').forEach((b) => {
            b.onclick = async () => {
              await fetch('/api/skills/delete', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: b.dataset.zskDel }) });
              renderHubTab('skills');
            };
          });
          return;
        }
        if (tab === 'reminders') {
          const d = await (await fetch('/api/reminders')).json();
          const items = d.items || [];
          body.innerHTML = `
            <div class="small-muted">تنبيهات استباقية حقيقية يتابعها فحص أمني مستمر لحماية السرعة والأمان والذاكرة:</div>
            ${items.length ? items.map((r) => `
              <div class="reminder-card ${esc(r.level || 'info')}">
                <strong>${r.level === 'warn' ? '⚠️ ' : '💡 '}${esc(r.title)}</strong>
                <div class="small-muted">${esc(r.detail)}</div>
              </div>`).join('') : '<div class="small-muted">✅ لا توجد مخاطر أو تنبيهات عاجلة الآن — كله ممتاز!</div>'}`;
          return;
        }
        if (tab === 'profile') {
          const d = await (await fetch('/api/profile')).json();
          const items = d.items || [];
          body.innerHTML = `
            <div class="small-muted">هنا <strong>تفضيلاتك وأسلوبك الشخصي فقط</strong> (معزول تماماً عن <strong>عقل Zimil العلمي</strong> في «الذاكرة طويلة المدى» الذي يحتفظ بالحقائق والأخطاء المُصححة لكل المستخدمين).</div>
            <button class="btn-secondary" id="zp-open-mem" type="button" style="align-self:flex-start;">🧠 فتح ذاكرة Zimil العلمية</button>
            <div style="display:flex;gap:6px;">
              <input class="field-input" id="zp-key" type="text" placeholder="عنوان مختصر (مثلاً style_tone)" style="flex:1;" dir="ltr">
              <input class="field-input" id="zp-val" type="text" placeholder="أسلوبك أو تفضيلك..." style="flex:2;">
              <button class="btn-primary" id="zp-add" type="button">حفظ</button>
            </div>
            <div id="zp-list" style="display:flex;flex-direction:column;gap:6px;">
              ${items.length ? items.map((f) => `
                <div class="zimil-prof-chip">
                  <div><strong>${esc(f.category)}</strong> • ${esc(f.fact_value)} <span class="badge">${esc(f.source)}</span></div>
                  <button class="mini-btn" data-pfdel="${esc(f.fact_key)}" type="button">حذف</button>
                </div>`).join('') : '<div class="small-muted">لسه ما اتعلمش ملاحظات خاصة — كل ما تتكلم هيفهمك أكتر تلقائياً.</div>'}
            </div>
            ${items.length ? '<button class="btn-danger" id="zp-clear" type="button">مسح ملف أسلوبي بالكامل</button>' : ''}`;
          if (zEl('zp-open-mem')) {
            zEl('zp-open-mem').onclick = () => {
              zEl('modal-zimil-hub').classList.remove('open');
              const mb = zEl('btn-memory');
              if (mb) mb.click();
            };
          }
          zEl('zp-add').onclick = async () => {
            const k = zEl('zp-key').value.trim() || 'note';
            const v = zEl('zp-val').value.trim();
            if (!v) return;
            await fetch('/api/profile', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ category: 'preference', key: k, value: v }) });
            renderHubTab('profile');
          };
          body.querySelectorAll('[data-pfdel]').forEach((b) => {
            b.onclick = async () => {
              await fetch(`/api/profile?key=${encodeURIComponent(b.dataset.pfdel)}`, { method: 'DELETE' });
              renderHubTab('profile');
            };
          });
          const clr = zEl('zp-clear');
          if (clr) clr.onclick = async () => {
            await fetch('/api/profile/clear', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
            renderHubTab('profile');
          };
          return;
        }
        if (tab === 'radar') {
          const d = await (await fetch('/api/models/radar')).json();
          const counts = d.counts || { pending: (d.items || []).length, approved: 0, dismissed: 0 };
          const activeFilter = window._radarFilter || 'pending';
          const listToShow = activeFilter === 'approved' ? (d.approved || []) : (activeFilter === 'dismissed' ? (d.dismissed || []) : (d.pending || d.items || []));
          const fbCnt = d.fallback_count || 0;
          const fbMax = d.fallback_max || 20;
          body.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <span class="small-muted">النماذج المضافة بالاحتياطي (<strong dir="ltr">${fbCnt}/${fbMax}</strong>) — مرتّبة الأقوى والأهم أولاً.</span>
              <button class="btn-primary" id="zr-scan" type="button">فحص الآن</button>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button class="zimil-tab ${activeFilter === 'pending' ? 'active' : ''}" data-rf="pending" type="button">جديدة (${counts.pending})</button>
              <button class="zimil-tab ${activeFilter === 'approved' ? 'active' : ''}" data-rf="approved" type="button">المضافة (${counts.approved})</button>
              <button class="zimil-tab ${activeFilter === 'dismissed' ? 'active' : ''}" data-rf="dismissed" type="button">المتجاهلة (${counts.dismissed})</button>
            </div>
            <div style="display:flex;flex-direction:column;gap:8px;">
              ${listToShow.length ? listToShow.map((m) => `
                <div class="zimil-decision-item" style="${m.is_broken ? 'border-color:rgba(248,113,113,0.65);' : ''}">
                  <div style="display:flex;justify-content:space-between;gap:6px;align-items:center;flex-wrap:wrap;">
                    <strong dir="ltr">${esc(m.id)}</strong>
                    <div style="display:flex;gap:4px;flex-wrap:wrap;">
                      <span class="badge ${m.is_alias ? 'danger' : 'ok'}">${esc(m.role_hint || m.provider)}</span>
                      ${m.is_broken ? `<span class="badge danger">⚠️ بايظ (${m.success_rate}%)</span>` : (m.requests ? `<span class="badge">${m.success_rate}% (${m.requests})</span>` : '')}
                    </div>
                  </div>
                  <div class="small-muted" style="line-height:1.45;">
                    <div>💪 <strong>أقوى ما فيه:</strong> ${esc(m.strength || m.summary || m.provider)}</div>
                    <div>🎯 <strong>هينفعنا في:</strong> ${esc(m.best_for || 'احتياطي عام')}</div>
                  </div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                    ${m.status === 'pending' ? `
                      <button class="btn-primary" data-zr="approve" data-zmid="${esc(m.id)}" type="button" style="padding:4px 10px;">موافق وإضافة</button>
                      <button class="btn-secondary" data-zr="dismiss" data-zmid="${esc(m.id)}" type="button" style="padding:4px 10px;">تجاهل</button>
                    ` : ''}
                    ${m.status === 'approved' ? `
                      <button class="btn-secondary" data-zr="remove" data-zmid="${esc(m.id)}" type="button" style="padding:4px 10px;border-color:rgba(248,113,113,0.5);color:#fca5a5;">${m.is_broken ? '⚠️ إزالة البايظ' : 'إزالة من الاحتياطي'}</button>
                    ` : ''}
                    ${m.status === 'dismissed' ? `
                      <button class="btn-secondary" data-zr="reopen" data-zmid="${esc(m.id)}" type="button" style="padding:4px 10px;">إرجاع للمراجعة</button>
                    ` : ''}
                    <button class="mini-btn" data-zping="${esc(m.id)}" type="button">⚡ اختبار</button>
                    <button class="mini-btn" data-zbench="${esc(m.id)}" type="button" style="border-color:rgba(167,139,250,0.45);color:#ddd6fe;">📊 الجودة</button>
                    <span class="small-muted" data-zping-out="${esc(m.id)}" dir="ltr"></span>
                  </div>
                  <div class="small-muted" data-zbench-out="${esc(m.id)}" style="display:none;padding:6px 8px;border-radius:10px;background:rgba(15,23,42,0.75);border:1px solid rgba(167,139,250,0.28);margin-top:4px;font-size:0.72rem;"></div>
                </div>`).join('') : '<div class="small-muted">✅ القائمة نظيفة — لا توجد نماذج في هذا القسم حالياً.</div>'}
            </div>
            <details style="margin-top:8px;padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(51,158,201,0.22);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#7dd3fc;">🌐 مزودون مجانيون إضافيون (Groq / Mistral / Cloudflare / Cohere / Cerebras / SambaNova / HF)</summary>
              <div id="zr-providers-guide" style="display:flex;flex-direction:column;gap:6px;margin-top:8px;"><span class="small-muted">جاري التحميل...</span></div>
            </details>`;
          fetch('/api/providers/guide').then((r) => r.json()).then((gd) => {
            const box = zEl('zr-providers-guide');
            if (!box || !gd.ok) return;
            box.innerHTML = (gd.providers || []).map((p) => `
              <div class="zimil-decision-item" style="padding:7px;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                  <strong>${esc(p.name)}</strong>
                  <span class="badge ${p.configured ? 'ok' : ''}">${p.configured ? 'مربوط ✅' : esc(p.env_key)}</span>
                </div>
                <div class="small-muted">${esc(p.free_note)} • <em>${esc(p.best_for)}</em></div>
                <a href="${esc(p.signup_url)}" target="_blank" rel="noopener" style="font-size:0.71rem;color:#339ec9;">رابط الحصول على المفتاح المجاني ↗</a>
              </div>`).join('');
          }).catch(() => {});
          body.querySelectorAll('[data-zbench]').forEach((b) => {
            b.onclick = async () => {
              const mid = b.dataset.zbench;
              const out = body.querySelector(`[data-zbench-out="${CSS.escape(mid)}"]`);
              if (out) { out.style.display = 'block'; out.textContent = 'جاري فحص السرعة + العربي + الكود/JSON...'; }
              b.disabled = true;
              try {
                const br = await (await fetch('/api/models/radar/benchmark', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: mid }) })).json();
                if (!out) return;
                out.innerHTML = br.ok
                  ? `<strong>التقييم: ${br.overall_score}/10</strong> — ${esc(br.verdict)}<br>السرعة: ${esc(br.speed_label)} (<span dir="ltr">${br.latency_ms}ms</span>) • العربي: ${br.arabic_score}/10 • الكود/JSON: ${br.code_score}/10`
                  : `❌ ${esc(br.error || 'فشل الاختبار')}`;
              } catch (_) {
                if (out) out.textContent = '❌ تعذر الاتصال';
              } finally { b.disabled = false; }
            };
          });
          body.querySelectorAll('[data-rf]').forEach((b) => {
            b.onclick = () => { window._radarFilter = b.dataset.rf; renderHubTab('radar'); };
          });
          zEl('zr-scan').onclick = async () => {
            zToast('جاري فحص الرادار من المزودين...');
            const sr = await (await fetch('/api/models/radar/scan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
            zToast(sr.ok ? `تم الفحص • ${sr.new_count || 0} نموذج جديد.` : (sr.error || 'تعذر الفحص.'));
            window._radarFilter = 'pending';
            renderHubTab('radar');
            loadDigest();
          };
          body.querySelectorAll('[data-zping]').forEach((b) => {
            b.onclick = async () => {
              const mid = b.dataset.zping;
              const outEl = body.querySelector(`[data-zping-out="${CSS.escape(mid)}"]`);
              if (outEl) outEl.textContent = '...';
              b.disabled = true;
              try {
                const pr = await (await fetch('/api/models/radar/ping', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: mid }) })).json();
                if (outEl) outEl.textContent = pr.ok ? `OK ${pr.latency_ms}ms` : `ERR: ${String(pr.error || '').slice(0, 40)}`;
              } catch (e) {
                if (outEl) outEl.textContent = 'ERR';
              } finally {
                b.disabled = false;
              }
            };
          });
          body.querySelectorAll('[data-zr]').forEach((b) => {
            b.onclick = async () => {
              const act = b.dataset.zr;
              const rr = await (await fetch('/api/models/radar/resolve', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: b.dataset.zmid, action: act }) })).json();
              const msg = act === 'approve'
                ? 'تمت إضافة النموذج للاحتياطي ونُقل لقسم المضافة!'
                : (act === 'remove' ? 'تمت إزالة النموذج من الاحتياطي.' : (act === 'reopen' ? 'تم إرجاع النموذج للمراجعة.' : 'تم تجاهل النموذج وإخفاؤه.'));
              zToast(rr.ok ? msg : (rr.error || 'خطأ'));
              renderHubTab('radar');
              loadDigest();
            };
          });
          return;
        }
        if (tab === 'ownerchat') {
          // Record 32: owner-private room «أنا وزميلي» — teach-back first, then execute on approval.
          body.innerHTML = `
            <div class="zimil-decision-item" style="background:rgba(15,23,42,0.75);border-color:rgba(245,158,11,0.4);">
              <strong style="color:#fcd34d;">💬 غرفة «أنا وزميلي» — خاصة بالمالك فقط</strong>
              <div class="small-muted" style="margin-top:6px;">هنا كلامك مع زميل لوحدكم: ابعت نص أو صورة أو سكرين شوت أو فيديو أو فويس نوت. زميل هيقولك «فهمت إيه وهنعمل إيه» ويستنى موافقتك، وبعدها ينفّذ في مكانه الصح مع أوامر Termux وروابط GitHub لو احتاج. لو قال غلط، صحّحه وهيعيد الفهم.</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;">
                <button class="btn-primary" id="zowner-open" type="button" style="padding:6px 14px;">💬 افتح الغرفة الخاصة</button>
                <button class="mini-btn" id="zowner-rules-go" type="button">📜 قواعد المالك</button>
              </div>
              <div class="small-muted" style="margin-top:6px;">💡 كمان: أي غلط من زميل في أي شات تقدر تصحّحه فوراً من زر «✏️ إصلاح من المالك» تحت الرد — بيتحفظ كدرس ثابت.</div>
            </div>
            <div class="zimil-menu-group-title" style="margin-top:10px;">🔔 تنبيهات زميل ليك</div>
            <div id="znot-list"><div class="small-muted">بنجيب التنبيهات…</div></div>`;
          const _op = zEl('zowner-open');
          if (_op) _op.onclick = async () => {
            const _cl = document.querySelector('[data-close="modal-zimil-hub"]');
            if (_cl) _cl.click();
            if (window.zimilOpenOwnerChat) { await window.zimilOpenOwnerChat(); }
            else zToast('افتح الغرفة من الأعلى — زر محادثة جديدة');
          };
          const _rg = zEl('zowner-rules-go');
          if (_rg) _rg.onclick = () => renderHubTab('rules');
          // Record 39: ephemeral sandbox credentials — the ONLY place a
          // secret may be typed. It is injected into one sandbox run and
          // wiped completely afterwards; never visible in lists/responses.
          (function () {
            const listEl = zEl('znot-list');
            if (!listEl || !listEl.parentElement) return;
            const card = document.createElement('div');
            card.className = 'zimil-decision-item';
            card.style.cssText = 'margin-top:10px;border-color:rgba(248,113,113,0.45);background:rgba(30,10,10,0.55);';
            card.innerHTML = '<strong style="color:#fca5a5;">🔑 أسرار مؤقتة لصناديق الرمل</strong>'
              + '<div class="small-muted" style="margin-top:4px;">لما زميل يحتاج كلمة سر/كود لمهمة في المعمل، الطلب بيظهر هنا. اكتب السر هنا بس (مش في الشات أبداً) — بيُستخدم مرة واحدة في المعمل ثم يُمحى كاملاً تلقائياً.</div>'
              + '<div id="zcred-list" style="margin-top:6px;"><span class="small-muted">بنجيب الطلبات…</span></div>';
            listEl.parentElement.insertBefore(card, listEl);
            const renderCreds = async () => {
              const box = zEl('zcred-list');
              if (!box) return;
              try {
                const r = await (await fetch('/api/owner/sandbox-credentials', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'list' }) })).json();
                if (!r || !r.ok) { box.innerHTML = '<span class="small-muted">تعذر جلب الطلبات.</span>'; return; }
                const pend = (r.requests || []).filter((x) => x.status === 'pending' || x.status === 'ready');
                box.innerHTML = pend.length ? pend.map((x) => '<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:6px;"><span style="flex:1;min-width:180px;">' + esc(x.purpose || 'طلب سر') + ' <span class="badge">' + esc(x.profile || '') + '</span> <span class="badge">' + esc(x.status) + '</span></span>'
                  + '<input type="password" autocomplete="off" id="zcred-in-' + esc(x.request_id) + '" placeholder="السر هنا فقط" style="padding:6px 10px;border-radius:10px;background:#0f172a;color:#e2e8f0;border:1px solid #475569;min-width:170px;" />'
                  + '<button type="button" class="mini-btn" data-zcredset="' + esc(x.request_id) + '" style="color:#fca5a5;">🔑 ابعت وامسح بعد الاستخدام</button>'
                  + '<button type="button" class="mini-btn" data-zcredwipe="' + esc(x.request_id) + '">🗑️ امسح الطلب</button></div>').join('')
                  : '<span class="small-muted">مفيش طلبات أسرار دلوقتي. لما وكيل في المعمل يحتاج سراً هيظهر هنا فوراً.</span>';
                box.querySelectorAll('[data-zcredset]').forEach((b) => {
                  b.onclick = async () => {
                    const inp = zEl('zcred-in-' + b.dataset.zcredset);
                    const secret = inp ? inp.value : '';
                    if (!secret) { zToast('اكتب السر الأول في الخانة'); return; }
                    const rr = await (await fetch('/api/owner/sandbox-credentials', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'set', request_id: b.dataset.zcredset, secret }) })).json().catch(() => ({}));
                    if (inp) inp.value = '';
                    zToast(rr.ok ? '✅ اتبعتلو السر المؤقت — هيُستخدم مرة في المعمل ويُمحى كاملاً' : (rr.error || rr.message || 'تعذر الإرسال'));
                    renderCreds();
                  };
                });
                box.querySelectorAll('[data-zcredwipe]').forEach((b) => {
                  b.onclick = async () => {
                    await fetch('/api/owner/sandbox-credentials', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'wipe', request_id: b.dataset.zcredwipe }) }).catch(() => {});
                    zToast('🗑️ اتمسح الطلب والسر (لو كان موجود)');
                    renderCreds();
                  };
                });
              } catch (_) { box.innerHTML = '<span class="small-muted">تعذر جلب الطلبات.</span>'; }
            };
            renderCreds();
          })();
          // Record 32b: pending proactive notifications from ZiMiL.
          try {
            const _nr = await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'list' }) });
            const _nd = await _nr.json().catch(() => ({}));
            const _box = zEl('znot-list');
            if (_box && _nd.ok) {
              const _items = (_nd.items || []).filter((x) => x.status === 'pending');
              _box.innerHTML = _items.length ? _items.map((x) => `<div class="zimil-decision-item" style="padding:7px 10px;"><div style="display:flex;justify-content:space-between;gap:6px;align-items:flex-start;"><strong>🔔 ${esc(x.title || 'زميل عايز يكلمك')}</strong><span style="white-space:nowrap;">${x.action_url ? `<button class="mini-btn" data-znotvoice="${x.id}" type="button" style="color:#6ee7b7;">🎙️ فعّل بصمة صوتك</button> ` : ''}${x.action_url_2 ? `<button class="mini-btn" data-znotvoice2="${x.id}" type="button" style="color:#6ee7b7;">${esc(x.action_label_2 || '🎙️ بصمة وضع المالك')}</button> ` : ''}${x.kind === 'drive_health' && x.action_url_2 ? `<button class="mini-btn" data-znotdrive="${x.id}" type="button" style="color:#7dd3fc;">${esc(x.action_label_2 || '📤 اعمل نسخة Drive دلوقتي')}</button> ` : ''}<button class="mini-btn" data-znotopen="${x.id}" data-zact="${esc(x.action_url || '')}" type="button">💬 ادخل ورد عليه</button></span></div><div class="small-muted" style="margin-top:2px;">${esc(x.body || '')}</div></div>`).join('') : '<div class="small-muted">مفيش تنبيهات دلوقتي. لما زميل يفكّر في حاجة وعايز يسألك عنها هتظهر هنا وتوصلك بجرس 🔔.</div>';
              _box.querySelectorAll('[data-znotvoice]').forEach((b) => {
                b.onclick = async () => {
                  await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'resolve', id: Number(b.dataset.znotvoice) }) }).catch(() => {});
                  renderHubTab('bench');
                  zToast('🎙️ هنا بصمة صوتك — فعّلها من قسم البصمة وخلاص، الإشعار اختفى تلقائياً');
                };
              });
              // Record 35: owner-mode voiceprint activation (any device/phone
              // with a camera) — second button on the owner notification.
              _box.querySelectorAll('[data-znotvoice2]').forEach((b) => {
                b.onclick = async () => {
                  await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'resolve', id: Number(b.dataset.znotvoice2) }) }).catch(() => {});
                  const _cl2 = document.querySelector('[data-close="modal-zimil-hub"]');
                  if (_cl2) _cl2.click();
                  setTimeout(() => {
                    const _c2 = document.getElementById('owner-device-card');
                    if (_c2) { _c2.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
                  }, 300);
                  zToast('🎙️ هنا تفعيل بصمة وضع المالك — بالكاميرا والصوت من أي جهاز، والإشعار اختفى تلقائياً');
                };
              });
              _box.querySelectorAll('[data-znotdrive]').forEach((b) => {
                b.onclick = async () => {
                  zToast('📤 بنرفع نسخة Drive جديدة دلوقتي…');
                  try {
                    const _rd36 = await fetch('/api/backups/drive/upload', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
                    const _dd36 = await _rd36.json().catch(() => ({}));
                    if ((_rd36.ok && _dd36.ok !== false) || _dd36.file_id) {
                      await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'resolve', id: Number(b.dataset.znotdrive) }) }).catch(() => {});
                      zToast('✅ اترفعت نسخة Drive جديدة: ' + (_dd36.name || '') + (_dd36.version ? ' (v' + String(_dd36.version).padStart(3, '0') + ')' : ''));
                    } else { zToast(_dd36.error || 'تعذر رفع نسخة Drive — جرّب من زرار الحفظ في النسخ الاحتياطي'); }
                  } catch (e) { zToast('تعذر رفع نسخة Drive — جرّب تاني'); }
                };
              });
              _box.querySelectorAll('[data-znotopen]').forEach((b) => {
                b.onclick = async () => {
                  await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'resolve', id: Number(b.dataset.znotopen) }) }).catch(() => {});
                  const _cl = document.querySelector('[data-close="modal-zimil-hub"]');
                  if (_cl) _cl.click();
                  // Record 42: a notification carrying action_url="#modal-…"
                  // (e.g. the nightly-training report) takes the owner
                  // straight to that exact place when opened.
                  if (b.dataset.zact && b.dataset.zact.startsWith('#')) {
                    const _midEl = document.getElementById(b.dataset.zact.slice(1));
                    if (_midEl) {
                      _midEl.classList.add('open');
                      const _ov2 = document.getElementById('overlay');
                      if (_ov2) _ov2.classList.add('open');
                      if (b.dataset.zact === '#modal-training' && typeof window._zRefreshTrainingStatus === 'function') window._zRefreshTrainingStatus();
                      zToast('🥋 وصلت لتقرير التدريب — تقدر تسمعه من زرار 🔊 تحت.');
                      return;
                    }
                  }
                  if (window.zimilOpenOwnerChat) await window.zimilOpenOwnerChat();
                  zToast('💬 اكتب ردك هنا على تنبيه زميل');
                };
              });
            }
          } catch (_) {}
          return;
        }
        if (tab === 'digest') {
          // Record 32e: periodic project digest reports — owner reviews, hides,
          // edits the schedule, or discusses any problem with ZiMiL in his room.
          const _dpost = async (payload) => {
            const rr = await fetch('/api/digest-reports', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
            return rr.json();
          };
          const render = async () => {
            const d = await _dpost({ action: 'list' });
            if (!d.ok) { body.innerHTML = '<div class="small-muted">🗞️ تقارير المشروع للمالك فقط.</div>'; return; }
            const sch = d.schedule || {};
            const fmt = (ts) => { try { return new Date(Number(ts) * 1000).toLocaleString('ar-EG'); } catch (e) { return '—'; } };
            let html = `<div class="zimil-decision-item" style="background:rgba(15,23,42,0.75);border-color:rgba(245,158,11,0.4);">
              <strong style="color:#fcd34d;">🗞️ تقرير المشروع الدوري — كل ${esc(String(sch.interval_days || 3))} أيام الساعة ${esc(String(sch.hour ?? 2))}:${esc(String(sch.minute ?? 0).padStart(2, '0'))}</strong>
              <div class="small-muted" style="margin-top:4px;">التقرير القادم: <strong>${fmt(sch.next_due)}</strong> — بيجمع كل اللي اتحفظ في ذاكرة زميل واتعمل في المشروع من آخر تقرير. راجعته وخلاص؟ دوس «إخفاء». فيه أي حاجة غلط؟ دوس «ناقش مع زميل» وهيفتحلك غرفة «أنا وزميلي» تكتبله فيها المشكلة عادي ونصلّحها سوا.</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:8px;">
                <label>كل <input id="zd-interval" type="number" min="1" max="30" value="${esc(String(sch.interval_days || 3))}" style="width:56px;"> أيام</label>
                <label>الساعة <input id="zd-hour" type="number" min="0" max="23" value="${esc(String(sch.hour ?? 2))}" style="width:56px;"></label>
                <label>الدقائق <input id="zd-minute" type="number" min="0" max="59" value="${esc(String(sch.minute ?? 0))}" style="width:56px;"></label>
                <button class="mini-btn" id="zd-save" type="button">💾 حفظ الجدولة</button>
                <button class="mini-btn" id="zd-now" type="button">🗞️ ولّد تقرير دلوقتي</button>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:6px;">
                <label>أو حدّد التاريخ والساعة بالظبط للتقرير الجاي: <input id="zd-when" type="datetime-local"></label>
              </div>
            </div>`;
            const reps = d.reports || [];
            if (!reps.length) {
              html += '<div class="small-muted" style="margin-top:10px;">لسه مفيش تقارير. أول تقرير هيتولّد في ميعاده — أو دوس «ولّد تقرير دلوقتي».</div>';
            } else {
              html += reps.map((r) => {
                const hidden = r.status === 'hidden';
                return `<div class="zimil-decision-item" style="padding:8px 10px;${hidden ? 'opacity:.55;' : ''}">
                  <div style="display:flex;justify-content:space-between;gap:6px;align-items:flex-start;">
                    <strong>🗞️ ${esc(r.title || 'تقرير المشروع')}</strong>
                    <span>${hidden ? '' : `<button class="mini-btn" data-zdhide="${r.id}" type="button">👁️ إخفاء — كله تمام</button>`}<button class="mini-btn" data-zddiscuss="${r.id}" type="button">💬 ناقش مع زميل</button></span>
                  </div>
                  <div class="small-muted" style="margin-top:2px;">${fmt(r.created_at)}${hidden ? ' — مخفي بعد المراجعة ✓' : ' — بانتظار مراجعتك'}</div>
                  <div style="white-space:pre-wrap;margin-top:6px;font-size:.86rem;max-height:300px;overflow:auto;">${esc(r.body || '')}</div>
                </div>`;
              }).join('');
            }
            body.innerHTML = html;
            const _sv = zEl('zd-save');
            if (_sv) _sv.onclick = async () => {
              const payload = { action: 'schedule', interval_days: Number((zEl('zd-interval') || {}).value || 3), hour: Number((zEl('zd-hour') || {}).value || 2), minute: Number((zEl('zd-minute') || {}).value || 0) };
              const when = (zEl('zd-when') || {}).value || '';
              if (when) payload.next_due = Math.floor(new Date(when).getTime() / 1000);
              const rr = await _dpost(payload);
              zToast(rr.ok ? '✅ اتحفظت جدولة التقرير' : (rr.error || 'تعذر الحفظ'));
              if (rr.ok) render();
            };
            const _nw = zEl('zd-now');
            if (_nw) _nw.onclick = async () => {
              zToast('🗞️ بنولّد التقرير دلوقتي…');
              const rr = await _dpost({ action: 'generate_now' });
              zToast(rr.ok ? '✅ التقرير جاهز تحت' : (rr.error || 'تعذر التوليد دلوقتي'));
              if (rr.ok) render();
            };
            body.querySelectorAll('[data-zdhide]').forEach((b) => {
              b.onclick = async () => { await _dpost({ action: 'hide', id: Number(b.dataset.zdhide) }); render(); };
            });
            body.querySelectorAll('[data-zddiscuss]').forEach((b) => {
              b.onclick = async () => {
                const rep = reps.find((x) => String(x.id) === String(b.dataset.zddiscuss));
                const _cl = document.querySelector('[data-close="modal-zimil-hub"]');
                if (_cl) _cl.click();
                if (window.zimilOpenOwnerChat) await window.zimilOpenOwnerChat();
                const inp = document.getElementById('prompt');
                if (inp && rep) {
                  inp.value = 'راجع معايا ' + (rep.title || 'تقرير المشروع') + ' — فيه حاجة محتاجة إصلاح: ';
                  inp.focus();
                }
                zToast('💬 اكتب المشكلة كاملة هنا وهصلّحها معاك');
              };
            });
          };
          render();
          return;
        }
        if (tab === 'faults') {
          // Record 38: the dedicated faults place — grouped by similar use;
          // cause, solution, problem/benefit %, method + links; fixes are
          // owner-approval-gated (ZiMiL proposes, the owner decides).
          const _fpost = async (payload) => {
            const rr = await fetch('/api/faults', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
            return rr.json();
          };
          const _statusLbl = { open: '🟠 مفتوح', pending_approval: '🟡 بانتظار اعتمادك', approved: '🟢 معتمد — جاهز للإصلاح', fixed: '✅ اتصلح', dismissed: '⚪ متجاهل' };
          const _pctBar = (lbl, v, col) => (v == null || v === '' ? '' : `<div style="display:flex;align-items:center;gap:6px;font-size:0.66rem;margin-top:2px;"><span style="min-width:86px;">${lbl}</span><span style="flex:1;height:6px;border-radius:3px;background:rgba(148,163,184,.25);overflow:hidden;"><span style="display:block;height:100%;width:${Math.max(0, Math.min(100, Number(v) || 0))}%;background:${col};"></span></span><strong>${v}%</strong></div>`);
          const render = async () => {
            const d = await _fpost({ action: 'list' });
            if (!d.ok && !d.groups) { body.innerHTML = '<div class="small-muted">🛠️ مكان الأعطال للمالك فقط.</div>'; return; }
            const groups = d.groups || {};
            const card = (f) => `<div class="zimil-decision-item" style="padding:8px 10px;">
              <div style="display:flex;justify-content:space-between;gap:6px;align-items:center;flex-wrap:wrap;">
                <strong>${esc(f.title || '')}</strong>
                <span class="badge ${f.status === 'fixed' ? 'ok' : (f.status === 'pending_approval' ? 'danger' : '')}">${esc(_statusLbl[f.status] || f.status || '')}</span>
              </div>
              <div class="small-muted">النوع: ${esc(f.kind || '')} • ${esc(f.at || '')}</div>
              ${f.cause ? `<div style="font-size:0.74rem;margin-top:2px;">🔎 <strong>السبب:</strong> ${esc(f.cause)}</div>` : ''}
              ${f.solution ? `<div style="font-size:0.74rem;margin-top:2px;">💡 <strong>الحل:</strong> ${esc(f.solution)}</div>` : ''}
              ${_pctBar('حجم المشكلة', f.problem_pct, '#f87171')}
              ${_pctBar('فايدة الإصلاح', f.benefit_pct, '#34d399')}
              ${f.method ? `<div style="font-size:0.72rem;margin-top:2px;">🧭 <strong>الطريقة:</strong> ${esc(f.method)}</div>` : ''}
              ${(f.links && f.links.length) ? '<div style="font-size:0.72rem;margin-top:2px;">🔗 ' + f.links.map((u) => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(u)}</a>`).join('<br>🔗 ') + '</div>' : ''}
              <div style="display:flex;gap:6px;margin-top:6px;flex-wrap:wrap;">
                ${f.status === 'pending_approval' ? `<button class="btn-primary" type="button" style="padding:4px 10px;" data-fault-act="approve" data-fault-id="${f.id}">✅ اعتماد الإصلاح</button>` : ''}
                ${f.status === 'approved' ? `<button class="btn-primary" type="button" style="padding:4px 10px;" data-fault-act="fixed" data-fault-id="${f.id}">🔧 تم الإصلاح</button>` : ''}
                ${(f.status === 'open' || f.status === 'pending_approval' || f.status === 'approved') ? `<button class="btn-secondary" type="button" style="padding:4px 10px;" data-fault-act="dismiss" data-fault-id="${f.id}">تجاهل</button>` : ''}
              </div>
            </div>`;
            let html = `<div class="zimil-decision-item" style="background:rgba(15,23,42,0.75);border-color:rgba(248,113,113,0.4);">
              <strong style="color:#fca5a5;">🛠️ مكان الأعطال — كل عطل موثّق بسبب وحل ونِسب وطريقة وروابط</strong>
              <div class="small-muted" style="margin-top:4px;">الأعطال متجمّعة بالتشابه. زميل بيقترح الإصلاح، و<strong>أنت بس اللي بتعتمده</strong> — مفيش إصلاح ذاتي من غير موافقتك الصريحة على العطل ده بالذات.</div>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                <input class="field-input" id="zfault-title" type="text" placeholder="عنوان العطل… مثال: أداة الصور بتفشل عند الحجم الكبير">
                <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                  <select class="field-input" id="zfault-kind" style="min-width:130px;"><option value="model">🧠 نموذج</option><option value="tool" selected>🔧 أداة</option><option value="skill">🎯 مهارة</option><option value="system">⚙️ نظام</option></select>
                  <input class="field-input" id="zfault-problem" type="number" min="0" max="100" placeholder="المشكلة %" style="max-width:110px;">
                  <input class="field-input" id="zfault-benefit" type="number" min="0" max="100" placeholder="الفايدة %" style="max-width:110px;">
                </div>
                <textarea class="field-input" id="zfault-cause" rows="2" placeholder="السبب… ايه اللي بيحصل بالظبط؟"></textarea>
                <textarea class="field-input" id="zfault-solution" rows="2" placeholder="الحل المقترح… (هيتحفظ وينتظر اعتمادك قبل أي تنفيذ)"></textarea>
                <input class="field-input" id="zfault-method" type="text" placeholder="الطريقة… خطوات الإصلاح">
                <input class="field-input" id="zfault-links" type="text" placeholder="روابط داعمة (افصل بمسافة)">
                <button class="btn-primary" id="zfault-add" type="button" style="padding:6px 14px;align-self:flex-start;">+ سجّل العطل</button>
              </div>
            </div>`;
            const gnames = Object.keys(groups);
            if (!gnames.length) html += '<div class="small-muted" style="margin-top:8px;">✅ لسه مفيش أعطال مسجلة.</div>';
            for (const g of gnames) {
              html += `<div class="zimil-menu-group-title" style="margin-top:12px;">🗂️ ${esc(g)} (${groups[g].length})</div>` + groups[g].map(card).join('');
            }
            body.innerHTML = html;
            body.querySelectorAll('[data-fault-act]').forEach((b) => {
              b.onclick = async () => {
                const rr = await _fpost({ action: b.dataset.faultAct, fault_id: b.dataset.faultId });
                zToast(rr.ok ? '✅ اتحدّث العطل' : (rr.error || 'تعذر التحديث'));
                if (rr.ok) render();
              };
            });
            const _add = zEl('zfault-add');
            if (_add) _add.onclick = async () => {
              const rr = await _fpost({
                action: 'add',
                title: (zEl('zfault-title') || {}).value || '',
                kind: (zEl('zfault-kind') || {}).value || 'system',
                cause: (zEl('zfault-cause') || {}).value || '',
                solution: (zEl('zfault-solution') || {}).value || '',
                method: (zEl('zfault-method') || {}).value || '',
                problem_pct: (zEl('zfault-problem') || {}).value || null,
                benefit_pct: (zEl('zfault-benefit') || {}).value || null,
                links: String((zEl('zfault-links') || {}).value || '').split(/\s+/).filter(Boolean),
              });
              zToast(rr.ok ? '🛠️ اتسجل العطل' : (rr.error || 'تعذر التسجيل'));
              if (rr.ok) render();
            };
          };
          await render();
          return;
        }

        if (tab === 'rules') {
          // Record 32: rules office — every rule is reviewed before it is saved; users never see this.
          const _rpost = async (payload) => {
            const rr = await fetch('/api/rules', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
            return rr.json();
          };
          const render = async () => {
            const d = await _rpost({ action: 'list' });
            if (!d.ok) { body.innerHTML = '<div class="small-muted">📜 مكان القواعد للمالك فقط.</div>'; return; }
            const cats = d.categories || [];
            const grouped = d.grouped || {};
            const _ruleById = {};
            for (const _items2 of Object.values(grouped)) for (const _r2 of _items2) _ruleById[_r2.id] = _r2;
            let _editingRuleId = null;
            const catOpts = cats.map((c) => `<option value="${esc(c.id)}">${esc(c.icon)} ${esc(c.label_ar)}</option>`).join('');
            let html = `<div class="zimil-decision-item" style="background:rgba(15,23,42,0.75);border-color:rgba(245,158,11,0.4);">
              <strong style="color:#fcd34d;">📜 مكتب القواعد — مراجعة صارمة قبل أي حفظ 🎖️</strong>
              <div class="small-muted" style="margin-top:4px;">القواعد دي بتتحقن في ذاكرة زميل مع كل رد، وبتتراجع كل قاعدة قبل حفظها وبتتفعل على الكل. اكتب القاعدة بالعامية المصرية زي ما بتتكلم، ولو ما حددتش مين تخصّه زميل هيستنتج ويقولك. للتعليم خطوة خطوة افتح غرفة «أنا وزميلي» واكتب «قاعدة جديدة: …» — هيقولك فهم إيه وتستنى موافقتك قبل الحفظ.</div>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                <textarea class="field-input" id="zrule-body" rows="2" placeholder="القاعدة بالعامية المصرية… مثال: ممنوع حذف أي محادثة من غير إذني"></textarea>
                <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                  <select class="field-input" id="zrule-cat" style="min-width:150px;">${catOpts}</select>
                  <select class="field-input" id="zrule-aud" style="max-width:210px;"><option value="owner">👑 للمالك DooZ بس</option><option value="all">👥 للمالك والمستخدمين</option></select>
                  <input class="field-input" id="zrule-applies" type="text" placeholder="تخص مين؟ (all = الكل)" value="all" style="max-width:190px;">
                  <button class="mini-btn" id="zrule-suggest" type="button">💡 اقترح التصنيف</button>
                  <button class="btn-primary" id="zrule-add" type="button" style="padding:5px 12px;">+ حفظ القاعدة</button>
                </div>
              </div>
            </div>`;
            // Record 35 (owner correction): rules old/new in separate
            // places + a فحص وتقييم button per rule + «خلّي زميل يحفظها تاني».
            const _nowR = Date.now() / 1000;
            const _isNewRule = (r) => r.source !== 'owner-default' && Number(r.created_at) > 0 && (_nowR - Number(r.created_at) < 7 * 86400);
            const _ruleRow = (r) => `<div class="zimil-decision-item" style="padding:7px 10px;"><div style="display:flex;justify-content:space-between;gap:6px;align-items:flex-start;"><span>${esc(r.body)} <span class="badge">تخص: ${esc(r.applies_to || 'all')}</span> <span class="badge ${r.audience === 'all' ? 'ok' : ''}">${r.audience === 'all' ? '👥 للمالك والمستخدمين' : '👑 للمالك بس'}</span> <span class="badge ${Number(r.attest_done || 0) ? 'ok' : ''}" title="التأكيد السباعي: سبع موافقات متتالية من غير تعديل تثبّت العنصر">${Number(r.attest_done || 0) ? '✅ مثبّتة 7/7' : '🔏 تأكيد ' + Number(r.attest_count || 0) + '/7'}</span></span><span style="white-space:nowrap;"><button class="mini-btn" data-zruleaudit="${r.id}" type="button" style="color:#6ee7b7;">🔍 فحص وتقييم</button> <button class="mini-btn" data-zrulereaffirm="${r.id}" type="button">🔁 نعم — احفظها تاني</button> <button class="mini-btn" data-zruleedit="${r.id}" type="button">✏️ تعديل</button> <button class="mini-btn" data-zruledel="${r.id}" type="button">حذف</button></span></div><div id="zrule-audit-${r.id}"></div></div>`;
            for (const c of cats) {
              const items = grouped[c.id] || [];
              html += `<div class="zimil-menu-group-title" style="margin-top:10px;">${esc(c.icon)} ${esc(c.label_ar)} (${items.length})</div>`;
              const _newR = items.filter(_isNewRule);
              const _oldR = items.filter((r) => !_isNewRule(r));
              if (_newR.length) html += `<div class="small-muted" style="margin:4px 0 2px;font-weight:700;color:#6ee7b7;">🆕 جديد (${_newR.length})</div>` + _newR.map(_ruleRow).join('');
              if (_oldR.length) html += `<div class="small-muted" style="margin:4px 0 2px;font-weight:700;color:#fcd34d;">📚 قديم (${_oldR.length})</div>` + _oldR.map(_ruleRow).join('');
              if (!items.length) html += '<div class="small-muted">لسه مفيش قواعد هنا.</div>';
            }
            html += `<div class="zimil-menu-group-title" style="margin-top:14px;">🚩 شكاوى المستخدمين على ردود زميل</div><div id="zrep-list"><div class="small-muted">بنجيب الشكاوى…</div></div>`;
            body.innerHTML = html;
            body.querySelectorAll('[data-zruleedit]').forEach((b) => {
              b.onclick = () => {
                const r = _ruleById[Number(b.dataset.zruleedit)];
                if (!r) return;
                _editingRuleId = r.id;
                if (zEl('zrule-body')) zEl('zrule-body').value = r.body || '';
                if (zEl('zrule-cat')) zEl('zrule-cat').value = r.category || '';
                if (zEl('zrule-aud')) zEl('zrule-aud').value = r.audience || 'owner';
                if (zEl('zrule-applies')) zEl('zrule-applies').value = r.applies_to || 'all';
                const _ad2 = zEl('zrule-add');
                if (_ad2) _ad2.textContent = '💾 حفظ التعديل';
                if (zEl('zrule-body')) zEl('zrule-body').focus();
                zToast('✏️ عدّل نص القاعدة وبعدين دوس «حفظ التعديل»');
              };
            });
            body.querySelectorAll('[data-zruledel]').forEach((b) => {
              b.onclick = async () => {
                const rr = await _rpost({ action: 'delete', id: Number(b.dataset.zruledel) });
                zToast(rr.ok ? '🗑️ اتحذفت القاعدة' : (rr.error || 'تعذر الحذف'));
                if (rr.ok) render();
              };
            });
            body.querySelectorAll('[data-zruleaudit]').forEach((b) => {
              b.onclick = async () => {
                const _panel = zEl('zrule-audit-' + b.dataset.zruleaudit);
                if (!_panel) return;
                _panel.innerHTML = '<div class="small-muted">🔍 زميل بيفحص القاعدة وبيقيّمها…</div>';
                const rr = await _rpost({ action: 'audit', id: Number(b.dataset.zruleaudit) });
                if (!rr.ok) { _panel.innerHTML = '<div class="small-muted">' + esc(rr.error || 'تعذر الفحص') + '</div>'; return; }
                const ev = rr.evaluation || {};
                _panel.innerHTML = `<div class="small-muted" style="margin-top:4px;border-top:1px dashed rgba(255,255,255,.15);padding-top:4px;">
                  <strong style="color:#6ee7b7;">🔍 فحص القاعدة:</strong> ${esc(ev.role || '')} • الأهمية <strong>${ev.importance_pct ?? '—'}%</strong> • الفايدة <strong>${ev.usefulness_pct ?? '—'}%</strong> • الوضوح <strong>${ev.clarity_pct ?? '—'}%</strong> • الثقة <strong>${ev.confidence_pct ?? '—'}%</strong>
                  ${(ev.problems || []).length ? '<div>⚠️ ' + (ev.problems.map((x) => esc(x)).join('<br>⚠️ ')) + '</div>' : ''}
                  <div>💡 ${esc(ev.recommendation || '')}</div>
                  ${(() => { const fr = ev.five_rounds; if (!fr || !fr.rounds) return ''; let s = '<div style="margin-top:6px;border-top:1px dashed rgba(255,255,255,.15);padding-top:6px;"><strong style="color:#7dd3fc;">⭐ المراجعة الخماسية الصارمة:</strong> الدقة <strong>' + (fr.accuracy_pct ?? '—') + '%</strong> • الثقة <strong>' + (fr.confidence_pct ?? '—') + '%</strong> • الفايدة <strong>' + (fr.benefit_pct ?? '—') + '%</strong> • الخطر <strong>' + (fr.risk_pct ?? '—') + '%</strong> • القرار <strong>' + esc(fr.verdict || '') + '</strong><br>' + fr.rounds.map((r) => esc(r.name) + ': <strong>' + r.score_pct + '%</strong>').join(' • '); if ((fr.problems || []).length) s += '<br>⚠️ ' + fr.problems.map((x) => esc(x)).join('<br>⚠️ '); if ((fr.solutions || []).length) s += '<br>💡 ' + fr.solutions.map((x) => esc(x)).join('<br>💡 '); if ((fr.conflicts || []).length) s += '<br>🚨 تعارضات: ' + fr.conflicts.map((x) => esc(x)).join('<br>🚨 '); return s + '</div>'; })()}
                  </div>`;
              };
            });
            body.querySelectorAll('[data-zrulereaffirm]').forEach((b) => {
              b.onclick = async () => {
                const rr = await _rpost({ action: 'reaffirm', id: Number(b.dataset.zrulereaffirm) });
                const _ev = (rr && rr.evaluation) || {};
                if (rr.ok && Number(_ev.attest_done || 0)) zToast('✅ القاعدة اتثبّتت 7/7 — خلاص مش هتتنبّه تاني (المراجعة الصامتة مكملة)');
                else if (rr.ok) zToast('🔏 تأكيد ' + Number(_ev.attest_count || 0) + '/7 — زميل حفظها تاني في ذاكرته الموثقة');
                else zToast((rr && rr.error) || 'تعذر إعادة الحفظ');
                renderHubTab('rules');
              };
            });
            const _sg = zEl('zrule-suggest');
            if (_sg) _sg.onclick = async () => {
              const rr = await _rpost({ action: 'suggest', body: (zEl('zrule-body') || {}).value || '' });
              if (rr.ok && zEl('zrule-cat')) zEl('zrule-cat').value = rr.category;
              zToast('💡 التصنيف المقترح: ' + (rr.category || ''));
            };
            const _ad = zEl('zrule-add');
            if (_ad) _ad.onclick = async () => {
              const _payload = { body: (zEl('zrule-body') || {}).value || '', category: (zEl('zrule-cat') || {}).value || '', applies_to: (zEl('zrule-applies') || {}).value || 'all', audience: (zEl('zrule-aud') || {}).value || 'owner' };
              if (_editingRuleId) _payload.action = 'update', _payload.id = _editingRuleId;
              else _payload.action = 'create';
              const rr = await _rpost(_payload);
              zToast(rr.ok ? (_editingRuleId ? '✅ اتعدّلت القاعدة' : '✅ اتحفظت القاعدة وهتتطبق على الكل') : (rr.error || 'تعذر الحفظ'));
              if (rr.ok) { _editingRuleId = null; render(); }
            };
            // reports list
            try {
              const rres = await fetch('/api/reports/list', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
              const rd = await rres.json();
              const box = zEl('zrep-list');
              if (box && rd.ok) {
                const items = rd.reports || [];
                box.innerHTML = items.length ? items.map((x) => {
                  const media = (x.media || []).map((m) => `<a class="mini-btn" style="text-decoration:none;" target="_blank" href="/api/reports/file?id=${x.id}&name=${encodeURIComponent(m.name)}">📎 ${esc(m.kind)}: ${esc(m.orig_name || m.name)}</a>`).join(' ');
                  return `<div class="zimil-decision-item" style="padding:7px 10px;"><div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;"><strong>🚩 ${esc(x.username || x.user_id)}</strong><span class="badge">${esc(x.status || '')}</span></div><div class="small-muted" style="margin-top:2px;">${esc(x.note || '—')}</div><div class="small-muted" dir="ltr" style="text-align:left;">${esc((x.reply_excerpt || '').slice(0, 160))}</div><div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px;">${media}</div><div style="margin-top:6px;"><button class="btn-primary" data-zrev="${x.id}" type="button" style="padding:4px 12px;font-size:.72rem;">🤖 خلّي زميل يراجعها بملفاتها</button></div><div id="zrev-out-${x.id}"></div></div>`;
                }).join('') : '<div class="small-muted">لسه مفيش شكاوى. زر البلاغ ظاهر تحت كل رد من ردود زميل للمستخدمين.</div>';
              }
            } catch (_) {}
          };
          await render();
          return;
        }
        if (tab === 'memory') {
          // Record 32g: memory mirror — view (and for the owner: edit/delete)
          // everything ZiMiL saved. Non-owners only see verified lessons.
          const _mpost = async (url, payload) => {
            const rr = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
            return rr.json();
          };
          let _editingLessonId = null;
          const render = async (q) => {
            const url = '/api/memory?limit=40' + (q ? '&q=' + encodeURIComponent(q) : '');
            const d = await (await fetch(url)).json();
            const items = d.items || [];
            const owner = !!d.is_owner;
            let html = `<div class="zimil-decision-item" style="background:rgba(15,23,42,0.75);border-color:rgba(251,191,36,0.4);">
              <strong style="color:#fcd34d;">🧠 مرآة الذاكرة — كل اللي زميل حافظه</strong>
              <div class="small-muted" style="margin-top:4px;">${owner ? 'أنت المالك: تقدر تعدّل أو تحذف أي درس محفوظ من هنا مباشرة.' : 'بتشوف الدروس المعتمدة فقط. التعديل والحذف للمالك.'}</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;">
                <input class="field-input" id="zmem-q" type="text" placeholder="دوّر في الذاكرة…" value="${esc(q || '')}" style="max-width:230px;">
                <button class="mini-btn" id="zmem-search" type="button">🔍 بحث</button>
              </div>
              ${owner ? `<div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                <input class="field-input" id="zmem-title" type="text" placeholder="عنوان الدرس">
                <textarea class="field-input" id="zmem-fix" rows="2" placeholder="الحل / الخلاصة"></textarea>
                <input class="field-input" id="zmem-tags" type="text" placeholder="وسوم (مفصولة بفاصلة)">
                <button class="btn-primary" id="zmem-save" type="button" style="align-self:flex-start;padding:4px 12px;font-size:.78rem;">💾 حفظ التعديل</button>
              </div>` : ''}
            </div>`;
            // Record 34: organized sections by kind + per-item agent review.
            // Record 35 (owner correction): OLD vs NEW in separate places —
            // new = candidates awaiting his decision or saved in the last
            // 7 days; old = the established verified archive. Kind sections
            // with counts stay inside each place.
            const _kindAr = { lesson: 'دروس', bug: 'أخطاء وإصلاح', knowledge: 'معرفة موثقة', skill: 'مهارات ووصفات', architecture: 'معمارية', prompt: 'توجيهات جاهزة', security: 'أمان', tool: 'أدوات', github: 'GitHub' };
            const _kindOrder = ['lesson', 'bug', 'knowledge', 'skill', 'architecture', 'prompt', 'security', 'tool', 'github'];
            const _nowSecs = Date.now() / 1000;
            const _isNewLesson = (it) => it.status === 'candidate' || (Number(it.created_at) > 0 && (_nowSecs - Number(it.created_at) < 7 * 86400));
            const _lessonRow = (it) => `<div class="zimil-decision-item" style="padding:7px 10px;">
              <div style="display:flex;justify-content:space-between;gap:6px;align-items:flex-start;">
                <span><strong>${esc(it.title || '')}</strong> <span class="badge ${it.status === 'verified' ? 'ok' : ''}">${esc(it.status || '')}</span></span>
                ${owner ? `<span style="white-space:nowrap;"><button class="mini-btn" data-zmemedit="${it.id}" type="button">✏️ تعديل</button> ${it.status === 'candidate' ? `<button class="mini-btn" data-zmemverify="${it.id}" type="button" style="color:#6ee7b7;">✅ اعتماد كموثوق</button> ` : ''}<button class="mini-btn" data-zmemaudit="${it.id}" type="button" style="color:#6ee7b7;">🔍 فحص وتقييم</button> <button class="mini-btn" data-zmemdel="${it.id}" type="button">🗑️ حذف</button></span>` : ''}
              </div>
              <div class="small-muted" style="margin-top:2px;">${esc(it.fix || '')}</div>
              ${it.root_cause ? `<div class="small-muted">السبب: ${esc(it.root_cause)}</div>` : ''}
              <div id="zmem-audit-${it.id}"></div>
            </div>`;
            const _renderBucket = (label, bucketItems) => {
              if (!bucketItems.length) return '';
              const _sorted = [...bucketItems].sort((a, b2) => (((_kindOrder.indexOf(a.kind) + 99) % 99) - ((_kindOrder.indexOf(b2.kind) + 99) % 99)) || (Number(b2.created_at || 0) - Number(a.created_at || 0)));
              let _lk = '__none__';
              return `<div class="zimil-menu-group-title" style="margin-top:12px;">${label} (${bucketItems.length})</div>` + _sorted.map((it) => {
                const _kh = it.kind !== _lk ? ((_lk = it.kind), `<div class="small-muted" style="margin:10px 0 2px;font-weight:700;color:#fcd34d;">📂 ${esc(_kindAr[it.kind] || it.kind || 'دروس')} (${bucketItems.filter((x) => x.kind === it.kind).length})</div>`) : '';
                return _kh + _lessonRow(it);
              }).join('');
            };
            html += items.length ? (_renderBucket('🆕 جديد — لسه واصل أو بانتظار قرارك', items.filter(_isNewLesson)) + _renderBucket('📚 قديم — الأرشيف الموثّق', items.filter((it) => !_isNewLesson(it)))) : '<div class="small-muted">لسه مفيش دروس مطابقة.</div>';
            body.innerHTML = html;
            const _sq = zEl('zmem-search');
            if (_sq) _sq.onclick = () => render((zEl('zmem-q') || {}).value || '');
            if (owner) {
              const _sv = zEl('zmem-save');
              if (_sv) _sv.onclick = async () => {
                if (!_editingLessonId) { zToast('دوس «تعديل» على درس الأول'); return; }
                const rr = await _mpost('/api/memory/edit', { id: _editingLessonId, title: (zEl('zmem-title') || {}).value || '', fix: (zEl('zmem-fix') || {}).value || '', tags: (zEl('zmem-tags') || {}).value || '' });
                zToast(rr.ok ? '✅ اتعدّل الدرس' : (rr.error || 'تعذر التعديل'));
                if (rr.ok) { _editingLessonId = null; render((zEl('zmem-q') || {}).value || ''); }
              };
              const _byId = {};
              items.forEach((it) => { _byId[it.id] = it; });
              body.querySelectorAll('[data-zmemedit]').forEach((b) => {
                b.onclick = () => {
                  const it = _byId[Number(b.dataset.zmemedit)];
                  if (!it) return;
                  _editingLessonId = it.id;
                  if (zEl('zmem-title')) zEl('zmem-title').value = it.title || '';
                  if (zEl('zmem-fix')) zEl('zmem-fix').value = it.fix || '';
                  if (zEl('zmem-tags')) zEl('zmem-tags').value = it.tags || '';
                  zToast('✏️ عدّل الدرس وبعدين دوس «حفظ التعديل»');
                };
              });
              body.querySelectorAll('[data-zmemdel]').forEach((b) => {
                b.onclick = async () => {
                  if (!window.confirm('تحذف الدرس ده نهائياً من ذاكرة زميل؟')) return;
                  const rr = await _mpost('/api/memory/delete', { id: Number(b.dataset.zmemdel) });
                  zToast(rr.ok ? '🗑️ اتحذف الدرس' : (rr.error || 'تعذر الحذف'));
                  if (rr.ok) render((zEl('zmem-q') || {}).value || '');
                };
              });
              body.querySelectorAll('[data-zmemverify]').forEach((b) => {
                b.onclick = async () => {
                  if (!window.confirm('اعتماد الدرس ده كموثوق رسمياً في ذاكرة زميل للكل؟')) return;
                  const rr = await _mpost('/api/memory/verify', { id: Number(b.dataset.zmemverify) });
                  zToast(rr.ok ? '✅ الدرس بقى موثّق رسمياً' : (rr.error || 'تعذر الاعتماد'));
                  if (rr.ok) render((zEl('zmem-q') || {}).value || '');
                };
              });
              body.querySelectorAll('[data-zmemaudit]').forEach((b) => {
                b.onclick = async () => {
                  const box = zEl('zmem-audit-' + b.dataset.zmemaudit);
                  if (box) box.innerHTML = '<div class="small-muted" style="margin-top:4px;">🔍 الوكلاء بيفحصوا الدرس دلوقتي…</div>';
                  const rr = await _mpost('/api/memory/audit', { id: Number(b.dataset.zmemaudit), allow_web: false });
                  if (!box) return;
                  if (!rr.ok) { box.innerHTML = `<div class="small-muted" style="margin-top:4px;">تعذر الفحص: ${esc(rr.error || 'خطأ')}</div>`; return; }
                  const ev = rr.evaluation || {};
                  const probs = (ev.problems && ev.problems.length ? ev.problems : (rr.flags || []));
                  box.innerHTML = `<div class="small-muted" style="margin-top:6px;padding:7px 9px;border-radius:9px;background:rgba(15,23,42,.85);border:1px solid rgba(52,211,153,.35);">
                    <strong style="color:#6ee7b7;">🔍 نتيجة فحص الوكلاء (${rr.rounds} جولات)</strong> — الحكم: <strong>${esc(rr.verdict || '')}</strong> • الثقة: <strong>${rr.confidence}%</strong><br>
                    📂 الدور: ${esc(ev.role || '')} • الأهمية: <strong>${ev.importance_pct ?? '—'}%</strong> • الفايدة: <strong>${ev.usefulness_pct ?? '—'}%</strong> • الوضوح: <strong>${ev.clarity_pct ?? '—'}%</strong><br>
                    ${probs.length ? '⚠️ المشكلات: ' + probs.map((p) => esc(p)).join('؛ ') + '<br>' : ''}
                    ✅ التوصية: ${esc(ev.recommendation || '')}
                    ${(() => { const fr = ev.five_rounds; if (!fr || !fr.rounds) return ''; let s = '<br><strong style="color:#7dd3fc;">⭐ المراجعة الخماسية الصارمة:</strong> الدقة <strong>' + (fr.accuracy_pct ?? '—') + '%</strong> • الثقة <strong>' + (fr.confidence_pct ?? '—') + '%</strong> • الفايدة <strong>' + (fr.benefit_pct ?? '—') + '%</strong> • الخطر <strong>' + (fr.risk_pct ?? '—') + '%</strong> • القرار <strong>' + esc(fr.verdict || '') + '</strong><br>' + fr.rounds.map((r) => esc(r.name) + ': <strong>' + r.score_pct + '%</strong>').join(' • '); if ((fr.problems || []).length) s += '<br>⚠️ ' + fr.problems.map((x) => esc(x)).join('<br>⚠️ '); if ((fr.solutions || []).length) s += '<br>💡 ' + fr.solutions.map((x) => esc(x)).join('<br>💡 '); if ((fr.conflicts || []).length) s += '<br>🚨 تعارضات: ' + fr.conflicts.map((x) => esc(x)).join('<br>🚨 '); return s; })()}
                    ${rr.item && rr.item.plain_summary ? '<br>💬 ببساطة: ' + esc(rr.item.plain_summary) : ''}
                  </div>`;
                };
              });
            }
          };
          await render('');
          return;
        }
        if (tab === 'bench') {
          const [d, sav, pbs, regs, vp, lb, vpr, docs, rts, tpls, cost, lf, goalsRes, hubRes, permsRes, notesRes, tasksRes] = await Promise.all([
            fetch('/api/benchmark').then((r) => r.json()),
            fetch('/api/savings').then((r) => r.json()).catch(() => ({})),
            fetch('/api/playbooks').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/regression').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/voice/profile').then((r) => r.json()).catch(() => ({ ok: false, settings: {}, samples: [] })),
            fetch('/api/agents/leaderboard').then((r) => r.json()).catch(() => ({ items: [], coaching_queue: [] })),
            fetch('/api/voice/presets').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/docs').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/routines').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/templates').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/savings/cost').then((r) => r.json()).catch(() => ({})),
            fetch('/api/live/files').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/goals').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/hub/packs').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/phone/permissions').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/notes').then((r) => r.json()).catch(() => ({ items: [] })),
            fetch('/api/tasks').then((r) => r.json()).catch(() => ({ items: [] })),
          ]);
          const goalItems = goalsRes.items || [];
          const hubItems = hubRes.items || [];
          const permItems = permsRes.items || [];
          const noteItems = notesRes.items || [];
          const taskItems = tasksRes.items || [];
          const rows = d.items || [];
          const pbItems = pbs.items || [];
          const regItems = regs.items || [];
          const vpSet = vp.settings || {};
          // Record 31: voiceprint controls stay HIDDEN until the automatic
          // analysis completes (120-min corpus) AND the user approves.
          const vpReady = !!(vpSet.analysis_complete && vpSet.approved);
          const vpSamples = vp.samples || [];
          const lbItems = lb.items || [];
          const vprItems = vpr.items || [];
          const docItems = docs.items || [];
          const rtItems = rts.items || [];
          const tplItems = tpls.items || [];
          const lfItems = lf.items || [];
          body.innerHTML = `
            <div class="small-muted" style="margin-bottom:6px;">⚡ <strong>سرعة زميل واستهلاكه كله في مكان واحد:</strong> تكلفة الاستهلاك وبنك الذكاء، أهدافك، تحكم الهاتف، ملفاتك وقوالبك، ومقارنة النماذج — مرتبة بمجموعات واضحة من غير زحمة.</div>
            <div class="zimil-decision-item" style="background:rgba(15,23,42,0.75);border-color:rgba(52,211,153,0.38);">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                <strong style="color:#6ee7b7;">💰 مقياس التوفير وبنك ذكاء Zimil</strong>
                <a href="/api/memory/export/jsonl" class="mini-btn" style="text-decoration:none;color:#bae6fd;" download>⬇️ تصدير العقل (JSONL)</a>
              </div>
              <div class="small-muted">دروس مؤكدة: <strong>${sav.verified_lessons || 0}</strong> • وصفات مجربة: <strong>${sav.playbooks_count || 0}</strong> • استدعاءات API موفّرة: <strong>${sav.estimated_api_calls_saved || 0}</strong> (~<strong dir="ltr">${sav.estimated_tokens_saved || 0}</strong> توكن • تقديراً <strong dir="ltr">$${cost.estimated_usd_saved || 0}</strong>)</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">
                <a href="/api/workspace/snapshot" class="mini-btn" style="text-decoration:none;color:#a7f3d0;" download>📦 نسخة المشروع ZIP</a>
                <a href="/api/brain/pack/export" class="mini-btn" style="text-decoration:none;color:#fde68a;" download>🤝 تصدير حزمة معرفة (.json)</a>
                <span class="badge ok">🛡️ حماية الخصوصية المباشرة مفعّلة</span>
              </div>
            </div>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(52,211,153,0.28);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#6ee7b7;">📂 الملفات النشطة والتعديلات لايف (${lf.total_files || 0} ملف • <span dir="ltr" style="color:#4ade80;">+${lf.total_added || 0}</span> <span dir="ltr" style="color:#f87171;">-${lf.total_deleted || 0}</span>)</summary>
              <div style="display:flex;flex-direction:column;gap:4px;margin-top:8px;">
                ${lfItems.length ? lfItems.map((f) => `<div class="small-muted" style="display:flex;justify-content:space-between;gap:8px;font-family:monospace;font-size:0.72rem;" dir="ltr"><span>${esc(f.path)}</span><span><strong style="color:#4ade80;">+${f.added}</strong> <strong style="color:#f87171;">-${f.deleted}</strong></span></div>`).join('') : '<div class="small-muted">لا توجد تغييرات مسجلة بعد.</div>'}
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(51,158,201,0.34);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#7dd3fc;">🎯 محرك الأهداف المتعددة / Goal Engine (${goalItems.length})</summary>
              <div class="small-muted">🎯 بيتابع أهدافك المتعددة خطوة بخطوة، وبيقترح الخطوة الجاية بناءً على ذاكرتك الموثقة وتقدّمك الفعلي — جرّب وقول لزميل «عايز أحقق هدف كذا».</div>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                <input class="field-input" id="zgoal-in" type="text" placeholder="مثال: بحث منافسين + صمّم صفحة + اختبرها + جهّز PR">
                <button class="btn-primary" id="zgoal-add" type="button" style="padding:5px 10px;">+ تقسيم الهدف على الـ 13 وكيلاً</button>
                ${goalItems.map((g) => `<div class="zimil-decision-item" style="padding:6px;"><div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;"><strong>${esc(g.goal_text)} <span class="badge ${g.status === 'done' ? 'ok' : g.status === 'awaiting_approval' ? 'danger' : ''}">${g.progress_pct}%</span></strong><div style="display:flex;gap:4px;">${g.status !== 'done' ? `<button class="btn-primary" data-zgoaladv="${g.id}" data-zgoalapp="${g.status === 'awaiting_approval' ? '1' : '0'}" type="button" style="padding:3px 9px;font-size:.7rem;">${g.status === 'awaiting_approval' ? '✅ اعتماد وتنفيذ' : '▶️ الخطوة التالية'}</button>` : ''}<button class="mini-btn" data-zgoaldel="${g.id}" type="button">حذف</button></div></div><div class="small-muted" style="margin-top:4px;">${(g.steps || []).map((st) => `<div>${st.status === 'done' ? '✅' : st.status === 'awaiting_approval' ? '⏸️' : '•'} <strong>${esc(st.agent)}:</strong> ${esc(st.title)}${st.requires_approval ? ' <span class="badge">موافقة</span>' : ''}</div>`).join('')}</div></div>`).join('')}
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(251,191,36,0.34);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#fde68a;">📚 حزم معلومات جاهزة لتقوية زميل (${hubItems.length})</summary>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                <div class="small-muted">ببساطة: كل حزمة هي مجموعة دروس جاهزة ومراجَعة أمنياً. اضغط «أضفها لزميل» عشان يحفظها في ذاكرته وتستفيد منها أوفلاين (ولا تنفّذ أي كود!).</div>
                ${(() => {
                  let doneIds = [];
                  try { doneIds = JSON.parse(localStorage.getItem('zimil_installed_packs') || '[]'); } catch (_) {}
                  const doneSet = new Set(doneIds);
                  const todo = hubItems.filter((h) => !doneSet.has(h.id));
                  const done = hubItems.filter((h) => doneSet.has(h.id));
                  return (todo.length ? todo.map((hp) => `<div class="zimil-decision-item" style="padding:8px;"><div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;align-items:center;"><strong>${esc(hp.title)} <span class="badge ok">${hp.safety && hp.safety.safe ? 'آمنة 100%' : 'مرفوضة'}</span></strong><div style="display:flex;gap:4px;"><button class="mini-btn" data-zhubvote="${esc(hp.id)}" type="button">${hp.voted ? '⭐' : '☆'} ${hp.votes || 0}</button><button class="btn-primary" data-zhubinst="${esc(hp.id)}" type="button" style="padding:4px 10px;font-size:.72rem;">أضفها لزميل</button></div></div><div class="small-muted" style="margin-top:4px;">${esc(hp.summary)} • تحتوي على ${hp.lessons_count} درس جاهز و${hp.playbooks_count} طريقة عمل.</div></div>`).join('') : '<div class="small-muted">✅ ممتاز! كل الحزم الجاهزة اتضافت بالفعل.</div>')
                    + (done.length ? `<details style="margin-top:4px;"><summary class="small-muted" style="cursor:pointer;">✅ حزم مضافة بالفعل (${done.length})</summary><div class="small-muted" style="margin-top:4px;">${done.map((x) => '• ' + esc(x.title)).join('<br>')}</div></details>` : '');
                })()}
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(192,132,252,0.34);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#d8b4fe;">📱 تحكم الهاتف + الأذونات + الملاحظات (${noteItems.length}) والمهام (${taskItems.length})</summary>
              <div class="small-muted">📱 من هنا بتتحكم في جهازك وأذوناته وملاحظاتك ومهامك — كل حاجة شغالة بموافقتك وبتفضل على جهازك.</div>
              <div style="display:flex;flex-direction:column;gap:8px;margin-top:8px;">
                <div style="display:flex;gap:6px;"><input class="field-input" id="zphone-cmd" type="text" placeholder="أمر صوتي/نصي: اعمل ملاحظة... / ضيف مهمة... / افتح يوتيوب" style="flex:1;"><button class="btn-primary" id="zphone-run" type="button" style="padding:5px 10px;">نفّذ</button></div>
                <div id="zphone-out" class="small-muted"></div>
                <div class="small-muted"><strong>🔐 الأذونات (مرة واحدة لكل نوع):</strong></div>
                <div style="display:flex;flex-direction:column;gap:4px;">
                  ${permItems.map((pm) => `<div style="display:flex;justify-content:space-between;gap:6px;align-items:center;font-size:0.74rem;"><span>${esc(pm.label)} ${pm.available ? '' : '<span class="badge">تثبيت: ' + esc(pm.setup_cmd) + '</span>'}</span><button class="mini-btn" data-zperm="${esc(pm.scope)}" data-zpermst="${pm.status === 'granted' ? 'ask' : 'granted'}" type="button">${pm.status === 'granted' ? '✅ مسموح' : '🔒 اسمح مرة'}</button></div>`).join('')}
                </div>
                <div class="small-muted"><strong>📝 الملاحظات السريعة:</strong> ${noteItems.slice(0, 6).map((n) => `<div style="display:flex;justify-content:space-between;gap:6px;"><span>• ${esc(n.title)}</span><button class="mini-btn" data-znotedel="${n.id}" type="button">حذف</button></div>`).join('') || 'لا توجد ملاحظات بعد.'}</div>
                <div class="small-muted"><strong>☑️ المهام:</strong> ${taskItems.slice(0, 8).map((t) => `<div style="display:flex;justify-content:space-between;gap:6px;align-items:center;"><span style="text-decoration:${t.done ? 'line-through' : 'none'};">${t.done ? '✅' : '⬜'} ${esc(t.title)}</span><div style="display:flex;gap:4px;"><button class="mini-btn" data-ztasktog="${t.id}" type="button">${t.done ? 'إعادة' : 'تم'}</button><button class="mini-btn" data-ztaskdel="${t.id}" type="button">حذف</button></div></div>`).join('') || 'لا توجد مهام بعد.'}</div>
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(51,158,201,0.25);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#7dd3fc;">📘 دفتر الوصفات المجربة / Playbooks (${pbItems.length})</summary>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                <input class="field-input" id="zpb-title" type="text" placeholder="اسم الوصفة (مثال: نشر موقع على Cloudflare)">
                <textarea class="field-input" id="zpb-steps" rows="2" placeholder="الخطوات المجربة باختصار..."></textarea>
                <button class="btn-primary" id="zpb-save" type="button" style="padding:5px 10px;">حفظ وصفة مجربة</button>
                <div class="small-muted">⭐ <strong>الوصفات (Playbooks):</strong> طرق عمل مجرّبة وموثقة 100% — زميل بيستخدمها جاهزة في مهامك المشابهة بدل ما يبدأ من الصفر. الوصفة الجديدة بتتحفظ بعد مراجعة المالك واعتمادها، وكل استخدام ناجح بيقوّي ثقتها.</div>
                ${pbItems.map((p) => `<div class="zimil-decision-item" style="padding:6px;"><div style="display:flex;justify-content:space-between;gap:6px;align-items:center;flex-wrap:wrap;"><strong>${esc(p.title)} <span class="badge">${p.uses || 0}×</span></strong><div style="display:flex;gap:4px;"><button class="btn-primary" data-zpbuse="${p.id}" type="button" style="padding:3px 9px;font-size:.7rem;">▶️ استخدم الآن</button><button class="mini-btn" data-zpbdel="${p.id}" type="button">حذف</button></div></div><div class="small-muted">${esc(p.steps)}</div></div>`).join('')}
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(167,139,250,0.28);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#c4b5fd;">🧪 اختبارات عدم التكرار / Auto-Regression (${regItems.length})</summary>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                <input class="field-input" id="zreg-t" type="text" placeholder="عنوان الاختبار (مثال: ربط دومين Cloudflare)">
                <input class="field-input" id="zreg-q" type="text" placeholder="السؤال المرجعي">
                <input class="field-input" id="zreg-mc" type="text" placeholder="لازم الرد يحتوي على (مثال: CNAME)">
                <div style="display:flex;gap:6px;">
                  <button class="btn-primary" id="zreg-add" type="button" style="padding:5px 10px;">+ حفظ الاختبار</button>
                  <button class="btn-secondary" id="zreg-run" type="button" style="padding:5px 10px;">▶️ شغّل الكل (0 API)</button>
                </div>
                <div id="zreg-out" class="small-muted"></div>
                ${regItems.map((c) => `<div class="small-muted">• <strong>${esc(c.title)}</strong> — <span class="badge ${c.last_status === 'pass' ? 'ok' : c.last_status === 'fail' ? 'danger' : ''}">${esc(c.last_status)}</span></div>`).join('')}
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(251,191,36,0.28);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#fde68a;">🎙️ بصمة الصوت وقفل «اسمع صوتي أنا بس»${(typeof state !== 'undefined' && state.isOwner) ? ` (${vpSamples.length} عينة)` : ''}</summary>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                ${(typeof state !== 'undefined' && state.isOwner) ? `<div class="small-muted">⏱️ البصمة بتتجمع <strong>تلقائياً</strong> من ملاحظاتك الصوتية ومحادثاتك الصوتية — النظام بيحلّل وبيصنّف كل عينة بنفسه في كل درجات الصوت (طبيعي / تعبان / مبسوط / هادي / عالي) من غير ما تختار أي درجة بنفسك. الهدف 120 دقيقة، والتقدّم الحالي: <strong>${vpSet.corpus_minutes ?? 0} دقيقة</strong>${vpSet.analysis_complete ? ' — التحليل اكتمل ✓' : ''}. <em>ملاحظة أمان: فلتر صوتي ذكي للخصوصية (وليس قفلاً بنكياً)، وتقييم النبرة غير طبي.</em></div>` : ''}
                ${vp.voice_learning ? ((typeof state !== 'undefined' && state.isOwner) ? `<div class="small-muted" style="margin-top:4px;">🎙️ تقدّم تعلّم بصمة الصوت: <strong>${vp.voice_learning.minutes} من 120 دقيقة (${vp.voice_learning.percent}%)</strong> — درجات محفوظة: ${vp.voice_learning.covered_moods ? vp.voice_learning.covered_moods.length : 0}/5${vp.voice_learning.ready ? ' — <strong style="color:#6ee7b7;">جاهزة للتفعيل ✓</strong>' : ''}</div>` : `<div class="small-muted" style="margin-top:4px;">🎙️ بصمة صوتك بتتجهز: <strong>${vp.voice_learning.percent}%</strong>${vp.voice_learning.ready ? ' — جاهزة ✓' : ''}<div style="height:8px;border-radius:99px;background:rgba(148,163,184,.25);margin-top:6px;overflow:hidden;"><div style="height:100%;width:${vp.voice_learning.percent}%;background:linear-gradient(90deg,#38bdf8,#34d399);"></div></div></div>`) : ''}
                ${(typeof state !== 'undefined' && state.isOwner) && vpSet.analysis_complete && !vpSet.approved ? '<button class="btn-primary" id="zvp-approve" type="button" style="padding:5px 10px;">✅ التحليل اكتمل — اعتمد بصمة صوتي واظهر الأدوات</button>' : ''}
                <div id="zvp-controls" style="display:${vpReady ? 'flex' : 'none'};flex-direction:column;gap:6px;">
                  <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
                    <button class="btn-primary" id="zvp-enroll" type="button" style="padding:5px 10px;">🎙️ سجّل عينة صوت (3ث)</button>
                    <button class="btn-secondary" id="zvp-test" type="button" style="padding:5px 10px;">🔍 اختبر صوتي الآن</button>
                  </div>
                  <label class="small-muted" style="display:flex;align-items:center;gap:6px;cursor:pointer;">
                    <input type="checkbox" id="zvp-lock" ${vpSet.lock_enabled ? 'checked' : ''}>
                    <span>تفعيل قفل <strong>«اسمع صوتي أنا بس»</strong> (يتجاهل الأصوات الغريبة البعيدة)</span>
                  </label>
                </div>
                ${vpReady ? '<div class="small-muted">✅ البصمة جاهزة ومعتمدة — زميل بيتعرف على صوتك في المحادثات الصوتية.</div>' : '<div class="small-muted">🔒 أزرار البصمة مخفية لحد ما التحليل يخلص (120 دقيقة تجميع تلقائي) وتوافق بنفسك — التعلم شغال في الخلفية من غير ما تعمل حاجة.</div>'}
                <div id="zvp-out" class="small-muted"></div>
                ${(typeof state !== 'undefined' && state.isOwner) ? vpSamples.map((s) => `<div class="small-muted" style="display:flex;justify-content:space-between;align-items:center;"><span>• ${esc(s.label)} — F0: ${s.features?.f0_hz || 0}Hz • RMS: ${s.features?.rms || 0}</span><button class="mini-btn" data-zvpdel="${s.id}" type="button">حذف</button></div>`).join('') : ''}
              </div>
            </details>
            <details class="zimil-owner-only" style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(52,211,153,0.25);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#6ee7b7;">🏆 لوحة جودة الفريق (Agent Leaderboard) • يحتاج تدريب HR: ${(lb.coaching_queue || []).length}</summary>
              <div style="display:flex;flex-direction:column;gap:4px;margin-top:8px;">
                ${(lb.coaching_queue || []).length ? `<div class="small-muted" style="color:#fde68a;">📌 يُحوَّل للتدريب والمتابعة: ${esc((lb.coaching_queue || []).join('، '))}</div>` : ''}
                ${lbItems.map((a) => `<div class="small-muted" style="display:flex;justify-content:space-between;gap:6px;"><span><strong>${esc(a.name)}</strong> (${a.total} مهمة)</span><span class="badge ${a.needs_hr_coaching ? 'danger' : 'ok'}">${a.first_try_rate}%</span></div>`).join('')}
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(244,114,182,0.26);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#f9a8d4;">🗣️ مكتبة الأصوات (رجالي / نسائي / عربي / إنجليزي — ${vprItems.length} صوت)</summary>
              <div style="display:flex;flex-direction:column;gap:4px;margin-top:8px;">
                <div class="small-muted">الردود المسموعة تُحفظ في الكاش المحلي لتتكرر بصفر API، ومع متصفحك (Web Speech) أو <strong>Sherpa-ONNX</strong> السحابي المجاني تقدر تمتلك صوتك الخاص مستقبلاً. <em>ممنوع استنساخ صوت أي شخص بدون موافقته الصريحة.</em></div>
                ${vprItems.map((v) => `<div class="small-muted">• <strong>${esc(v.name)}</strong> — <span class="badge ok">${esc(v.lang)}</span> (${esc(v.engine)})</div>`).join('')}
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(96,165,250,0.28);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#93c5fd;">🧾 ملفاتي الشخصية / Ask My PDFs (${docItems.length})</summary>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                <input class="field-input" id="zdoc-name" type="text" placeholder="اسم الملف (مثال: عقد الشقة أو مذكرة الشبكات)">
                <textarea class="field-input" id="zdoc-body" rows="2" placeholder="الصق نص الملف أو الـ PDF هنا لحفظه محلياً..."></textarea>
                <button class="btn-primary" id="zdoc-add" type="button" style="padding:5px 10px;">+ فهرسة محلياً (0 API)</button>
                <div style="display:flex;gap:6px;">
                  <input class="field-input" id="zdoc-q" type="text" placeholder="اسأل جوه ملفاتك..." style="flex:1;">
                  <button class="btn-secondary" id="zdoc-ask" type="button" style="padding:5px 10px;">اسأل</button>
                </div>
                <div id="zdoc-out" class="small-muted" style="white-space:pre-wrap;"></div>
                ${docItems.map((d0) => `<div class="small-muted" style="display:flex;justify-content:space-between;"><span>• ${esc(d0.doc_name)} (${d0.chunks} فقرة)</span><button class="mini-btn" data-zdocdel="${esc(d0.doc_name)}" type="button">حذف</button></div>`).join('')}
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(52,211,153,0.28);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#6ee7b7;">🎯 البروتوكولات الذكية / Smart Routines (${rtItems.length})</summary>
              <div style="display:flex;flex-direction:column;gap:5px;margin-top:8px;">
                ${rtItems.map((rt) => `<div class="zimil-decision-item" style="padding:6px;"><div style="display:flex;justify-content:space-between;align-items:center;gap:6px;"><strong>${esc(rt.title)} <span class="badge">${esc(rt.schedule_hint)}</span></strong><button class="btn-primary" data-zrtrun="${rt.id}" type="button" style="padding:3px 9px;font-size:.7rem;">▶️ شغّل</button></div>${rt.last_summary ? `<div class="small-muted">${esc(rt.last_summary)}</div>` : ''}</div>`).join('')}
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(251,191,36,0.28);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#fde68a;">🔄 مقارنة النماذج (Arena Compare) + 📲 ملخص Telegram</summary>
              <div class="small-muted">📲 <strong>تيليجرام نافذة على نفس السيرفر:</strong> سيرفر زميل واحد شغال على موبايلك (بأمر dooz tg-poll)، والبوت مجرد قناة وصول — نفس الدماغ والذاكرة والدروس بالظبط اللي في الموقع هنا. أي حاجة بتتكتب في البوت بتتحفظ في ذاكرة زميل، وردوده من نفس المكان.</div>
              <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                <div style="display:flex;gap:6px;">
                  <input class="field-input" id="zar-q" type="text" placeholder="اكتب سؤال لمقارنة الذاكرة المحلية مع المحرك الأساسي..." style="flex:1;">
                  <button class="btn-primary" id="zar-go" type="button" style="padding:5px 10px;">قارن</button>
                </div>
                <div id="zar-out" class="small-muted" style="white-space:pre-wrap;"></div>
                <div style="display:flex;gap:6px;padding-top:6px;border-top:1px solid rgba(148,163,184,0.16);">
                  <button class="btn-secondary" id="ztg-prev" type="button" style="padding:5px 10px;">معاينة ملخص اليوم</button>
                  <button class="btn-primary" id="ztg-send" type="button" style="padding:5px 10px;">📲 أرسل على Telegram</button>
                </div>
                <div id="ztg-out" class="small-muted" style="white-space:pre-wrap;"></div>
              </div>
            </details>
            <details style="padding:8px;border-radius:12px;background:rgba(15,23,42,0.55);border:1px solid rgba(196,181,253,0.28);">
              <summary style="cursor:pointer;font-size:0.78rem;font-weight:700;color:#ddd6fe;">✨ قوالب Zimil الجاهزة (${tplItems.length})</summary>
              <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;">
                ${tplItems.map((tp) => `<button class="mini-btn" data-ztpl="${esc(tp.prompt)}" type="button" style="padding:5px 9px;">${esc(tp.title)}</button>`).join('')}
              </div>
            </details>
            ${rows.length ? `
            <table class="zimil-bench-table">
              <thead><tr><th>النموذج</th><th>الطلبات</th><th>النجاح</th><th>السرعة</th></tr></thead>
              <tbody>${rows.map((r) => `
                <tr>
                  <td dir="ltr">
                    <div>${esc(r.model_id)}</div>
                    <div class="small-muted" style="font-size:0.65rem;">${esc(r.provider)}${r.breaker_state === 'open' ? (' • ⛔ تبريد ' + r.retry_in_seconds + 'ث') : ''}</div>
                    ${r.last_error ? `<div style="font-size:0.64rem;color:#fca5a5;max-width:170px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${esc(r.last_error)}">${esc(r.last_error)}</div>` : ''}
                  </td>
                  <td>${r.requests}</td>
                  <td style="color:${r.success_rate >= 75 ? '#6ee7b7' : (r.success_rate >= 40 ? '#fde68a' : '#fca5a5')};font-weight:700;">${r.success_rate}%</td>
                  <td dir="ltr">${r.avg_latency_ms}ms</td>
                </tr>`).join('')}</tbody>
            </table>` : '<div class="small-muted">لم تتجمع بيانات أداء كافية بعد — جرّب عدة رسائل وارجع هنا.</div>'}`;
          if (zEl('zpb-save')) zEl('zpb-save').onclick = async () => {
            const t = zEl('zpb-title').value.trim();
            const s = zEl('zpb-steps').value.trim();
            if (!t || !s) return;
            await fetch('/api/playbooks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: t, steps: s }) });
            zToast('تم حفظ الوصفة المجربة في دفتر Zimil!');
            renderHubTab('bench');
          };
          if (zEl('zgoal-add')) zEl('zgoal-add').onclick = async () => {
            const goal = zEl('zgoal-in').value.trim();
            if (!goal) return;
            const r = await (await fetch('/api/goals', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ goal }) })).json();
            zToast(r.ok ? '🎯 تم تقسيم الهدف على الفريق!' : (r.error || 'تعذر إنشاء الهدف'));
            renderHubTab('bench');
          };
          body.querySelectorAll('[data-zgoaladv]').forEach((b) => {
            b.onclick = async () => {
              const r = await (await fetch('/api/goals/advance', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: Number(b.dataset.zgoaladv), approve: b.dataset.zgoalapp === '1' }) })).json();
              zToast(r.awaiting_approval ? (r.message || '⏸️ خطوة حساسة بانتظار موافقتك') : (r.completed ? '✅ اكتمل الهدف بالكامل!' : '▶️ تم تنفيذ الخطوة!'));
              renderHubTab('bench');
            };
          });
          body.querySelectorAll('[data-zgoaldel]').forEach((b) => {
            b.onclick = async () => {
              await fetch(`/api/goals?id=${encodeURIComponent(b.dataset.zgoaldel)}`, { method: 'DELETE' });
              renderHubTab('bench');
            };
          });
          body.querySelectorAll('[data-zhubvote]').forEach((b) => {
            b.onclick = async () => {
              await fetch('/api/hub/packs/vote', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: b.dataset.zhubvote }) });
              renderHubTab('bench');
            };
          });
          body.querySelectorAll('[data-zhubinst]').forEach((b) => {
            b.onclick = async () => {
              const pid = b.dataset.zhubinst;
              const r = await (await fetch('/api/hub/packs/install', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: pid }) })).json();
              if (r.ok) {
                try {
                  const arr = JSON.parse(localStorage.getItem('zimil_installed_packs') || '[]');
                  if (!arr.includes(pid)) arr.push(pid);
                  localStorage.setItem('zimil_installed_packs', JSON.stringify(arr));
                } catch (_) {}
                zToast(`✅ اتضافت الحزمة (+${r.lessons_imported || 0} درس و+${r.playbooks_imported || 0} طريقة عمل) وتم إخفاؤها من القائمة!`);
                renderHubTab('bench');
              } else {
                zToast(r.error || 'تم رفض الحزمة');
              }
            };
          });
          if (zEl('zphone-run')) zEl('zphone-run').onclick = async () => {
            const text = zEl('zphone-cmd').value.trim();
            if (!text) return;
            const r = await (await fetch('/api/phone/intent', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) })).json();
            const out = zEl('zphone-out');
            if (r.needs_permission) {
              if (out) out.innerHTML = `<div style="color:#fde68a;">${esc(r.prompt_ar)}</div><button class="btn-primary" id="zphone-grant" type="button" style="margin-top:4px;padding:3px 10px;">✅ اسمح مرة واحدة</button>`;
              if (zEl('zphone-grant')) zEl('zphone-grant').onclick = async () => {
                await fetch('/api/phone/permissions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ scope: r.scope, status: 'granted' }) });
                zToast('✅ تم تفعيل الإذن — أعد الضغط على «نفّذ»!');
                renderHubTab('bench');
              };
            } else {
              if (out) out.textContent = r.message || r.error || 'تم';
              if (r.executed) { zEl('zphone-cmd').value = ''; setTimeout(() => renderHubTab('bench'), 400); }
            }
          };
          body.querySelectorAll('[data-zperm]').forEach((b) => {
            b.onclick = async () => {
              await fetch('/api/phone/permissions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ scope: b.dataset.zperm, status: b.dataset.zpermst }) });
              renderHubTab('bench');
            };
          });
          body.querySelectorAll('[data-znotedel]').forEach((b) => {
            b.onclick = async () => {
              await fetch(`/api/notes?id=${encodeURIComponent(b.dataset.znotedel)}`, { method: 'DELETE' });
              renderHubTab('bench');
            };
          });
          body.querySelectorAll('[data-ztasktog]').forEach((b) => {
            b.onclick = async () => {
              await fetch('/api/tasks/toggle', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: Number(b.dataset.ztasktog) }) });
              renderHubTab('bench');
            };
          });
          body.querySelectorAll('[data-ztaskdel]').forEach((b) => {
            b.onclick = async () => {
              await fetch(`/api/tasks?id=${encodeURIComponent(b.dataset.ztaskdel)}`, { method: 'DELETE' });
              renderHubTab('bench');
            };
          });
          body.querySelectorAll('[data-zpbuse]').forEach((b) => {
            b.onclick = async () => {
              const r = await (await fetch('/api/playbooks/use', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: Number(b.dataset.zpbuse) }) })).json();
              if (!r.ok || !r.item) { zToast('تعذر تحميل الوصفة.'); return; }
              const pr = zEl('prompt');
              if (pr) pr.value = `نفّذ الوصفة المجربة دي خطوة بخطوة: ${r.item.title}\n${r.item.steps}`;
              zEl('modal-zimil-hub')?.classList.remove('open');
              zToast('✅ الوصفة جاهزة في مربع الكتابة — دوس إرسال!');
            };
          });
          body.querySelectorAll('[data-zpbdel]').forEach((b) => {
            b.onclick = async () => {
              await fetch(`/api/playbooks?id=${encodeURIComponent(b.dataset.zpbdel)}`, { method: 'DELETE' });
              renderHubTab('bench');
            };
          });
          if (zEl('zreg-add')) zEl('zreg-add').onclick = async () => {
            const title = zEl('zreg-t').value.trim();
            const query = zEl('zreg-q').value.trim();
            const must_contain = zEl('zreg-mc').value.trim();
            if (!title || !query) return;
            await fetch('/api/regression', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title, query, must_contain }) });
            zToast('تم حفظ اختبار عدم التكرار!');
            renderHubTab('bench');
          };
          if (zEl('zreg-run')) zEl('zreg-run').onclick = async () => {
            const out = zEl('zreg-out');
            const r = await (await fetch('/api/regression/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
            if (out) out.textContent = r.ok ? `✅ نجح: ${r.passed}/${r.total} • فشل: ${r.failed}` : 'تعذر التشغيل';
          };
          const captureVoiceFeatures = async (statusEl) => {
            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
              throw new Error('المتصفح لا يدعم التقاط المايك هنا — افتح على localhost أو HTTPS.');
            }
            const stream = await navigator.mediaDevices.getUserMedia({ audio: { noiseSuppression: true, echoCancellation: true, autoGainControl: true } });
            const ctxA = new (window.AudioContext || window.webkitAudioContext)();
            const src = ctxA.createMediaStreamSource(stream);
            const an = ctxA.createAnalyser();
            an.fftSize = 1024;
            src.connect(an);
            const bufF = new Float32Array(an.fftSize);
            const bufB = new Uint8Array(an.frequencyBinCount);
            const bandsSum = new Array(12).fill(0);
            let rmsSum = 0, zcrSum = 0, ticks = 0, centSum = 0, f0Sum = 0, f0Cnt = 0;
            const binHz = ctxA.sampleRate / an.fftSize;
            if (statusEl) statusEl.textContent = '🔴 تكلّم طبيعي الآن لمدة 3 ثوانٍ...';
            const startedAt = Date.now();
            while (Date.now() - startedAt < 3000) {
              await new Promise((r) => setTimeout(r, 120));
              an.getFloatTimeDomainData(bufF);
              an.getByteFrequencyData(bufB);
              let s = 0, zc = 0;
              for (let i = 0; i < bufF.length; i++) {
                s += bufF[i] * bufF[i];
                if (i > 0 && (bufF[i] >= 0) !== (bufF[i - 1] >= 0)) zc++;
              }
              rmsSum += Math.sqrt(s / bufF.length);
              zcrSum += zc / bufF.length;
              let num = 0, den = 0;
              for (let k = 0; k < bufB.length; k++) { num += (k * binHz) * bufB[k]; den += bufB[k]; }
              if (den > 0) centSum += num / den;
              for (let b = 0; b < 12; b++) {
                const startK = Math.floor((b * 180) / binHz);
                const endK = Math.max(startK + 1, Math.floor(((b + 1) * 180) / binHz));
                let bs = 0;
                for (let k = startK; k < Math.min(bufB.length, endK); k++) bs += bufB[k];
                bandsSum[b] += Math.log1p(bs / Math.max(1, endK - startK));
              }
              let bestLag = 0, bestC = 0;
              for (let lag = Math.floor(ctxA.sampleRate / 360); lag < Math.floor(ctxA.sampleRate / 75); lag += 2) {
                let c = 0;
                for (let i = 0; i < 400; i += 2) c += bufF[i] * bufF[i + lag];
                if (c > bestC) { bestC = c; bestLag = lag; }
              }
              if (bestLag > 0 && bestC > 0.01) { f0Sum += ctxA.sampleRate / bestLag; f0Cnt++; }
              ticks++;
            }
            stream.getTracks().forEach((t) => t.stop());
            try { await ctxA.close(); } catch (_) {}
            const n = Math.max(1, ticks);
            return {
              f0_hz: f0Cnt ? Number((f0Sum / f0Cnt).toFixed(1)) : 0,
              rms: Number((rmsSum / n).toFixed(4)),
              zcr: Number((zcrSum / n).toFixed(4)),
              centroid_hz: Number((centSum / n).toFixed(1)),
              bands: bandsSum.map((v) => Number((v / n).toFixed(4))),
              syllables_per_sec: 3.0,
              duration_s: 3.0,
            };
          };
          // Record 31: tool lifecycle catalog — available (complete install
          // command) / installed&linked (with uses) / install problems.
          if (!document.body.classList.contains('is-regular-user')) {
            const _catBox = document.createElement('div');
            _catBox.className = 'zimil-decision-item';
            _catBox.style.cssText = 'margin-top:8px;border-color:rgba(56,189,248,0.3);';
            _catBox.innerHTML = '<strong>🧰 دورة حياة الأدوات على جهازك</strong><div class="small-muted">بفحص الجهاز دلوقتي…</div>';
            body.appendChild(_catBox);
            fetch('/api/tools/catalog').then((r) => r.json()).then((r) => {
              if (!r.ok || !r.catalog) { _catBox.innerHTML = '<strong>🧰 دورة حياة الأدوات</strong><div class="small-muted">تعذّر الفحص — ' + esc(r.error || '') + '</div>'; return; }
              const c = r.catalog;
              const _row = (t, badge) => `<div class="small-muted" style="display:flex;justify-content:space-between;gap:6px;align-items:flex-start;"><span>• <strong>${esc(t.title_ar || t.id)}</strong> — ${esc(t.uses_ar || '')}</span><span>${badge || ''}</span></div>`;
              const _cmdBtn = (t) => (t.install_cmd ? `<button class="mini-btn" type="button" data-zcmd="${esc(t.install_cmd)}" dir="ltr">${esc(t.install_cmd)}</button>` : '');
              _catBox.innerHTML = `<strong>🧰 دورة حياة الأدوات على جهازك</strong>
                <div class="small-muted" style="margin-top:4px;">المثبّتة والمربوطة (${c.installed_count}) — بتنتقل هنا تلقائياً بعد التثبيت:</div>
                ${(c.installed || []).map((t) => _row(t, '<span class="badge ok">مثبّتة ✓</span>')).join('')}
                <div class="small-muted" style="margin-top:8px;">متاحة للتثبيت (${c.available_count}) — الأمر كامل: تحميل + تثبيت + ربط (اضغطه يتنسخ):</div>
                ${(c.available || []).map((t) => _row(t, _cmdBtn(t) + ' <button class="btn-primary" data-zcatinst="' + esc(t.id) + '" type="button" style="padding:3px 10px;font-size:.7rem;">⬇ ثبّتها من هنا</button>')).join('') || '<div class="small-muted">كل الأدوات المعروفة مثبّتة على الجهاز ✓</div>'}
                <div class="small-muted" style="margin-top:8px;color:#fca5a5;">مشاكل تثبيت الأدوات (${c.problems_count}) — المشكلة والحل:</div>
                ${(c.problems || []).map((pr) => `<div class="small-muted"><strong>⚠️ ${esc(pr.problem_ar)}</strong><br>الحل: ${esc(pr.solution_ar)}</div>`).join('')}`;
              _catBox.querySelectorAll('[data-zcmd]').forEach((b) => {
                b.onclick = () => { try { navigator.clipboard.writeText(b.dataset.zcmd); } catch (_) {} zToast('📋 اتنسخ أمر التثبيت — الصقه في Termux'); };
              });
            }).catch(() => { _catBox.innerHTML = '<strong>🧰 دورة حياة الأدوات</strong><div class="small-muted">تعذر الاتصال بالسيرفر.</div>'; });

            // Record 32: tool proposals — full details first, install only on owner approval.
            const _propBox = document.createElement('div');
            _propBox.className = 'zimil-decision-item';
            _propBox.style.cssText = 'margin-top:8px;border-color:rgba(192,132,252,0.35);';
            _propBox.innerHTML = '<strong>🔭 اقتراحات أدوات جديدة</strong><div class="small-muted">بنجيب الاقتراحات…</div>';
            body.appendChild(_propBox);
            const _renderProps = async () => {
              try {
                const rr = await fetch('/api/tools/proposals', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'list' }) });
                const rd = await rr.json();
                if (!rd.ok) { _propBox.innerHTML = '<strong>🔭 اقتراحات أدوات جديدة</strong><div class="small-muted">اقتراحات الأدوات للمالك فقط.</div>'; return; }
                const items = rd.proposals || [];
                const _badge = (st) => st === 'installed' ? '<span class="badge ok">مثبّتة ✓</span>' : st === 'failed' ? '<span class="badge danger">فشل التثبيت</span>' : '<span class="badge">منتظرة موافقتك</span>';
                const _card = (x) => `<div style="border:1px solid rgba(192,132,252,.25);border-radius:10px;padding:7px 9px;margin-top:6px;">
                  <div style="display:flex;justify-content:space-between;gap:6px;align-items:flex-start;flex-wrap:wrap;"><strong>${esc(x.title_ar || x.name)} <span dir="ltr">${esc(x.name)}</span></strong><span>${_badge(x.status)}</span></div>
                  <div class="small-muted">${esc(x.purpose_ar || '')}</div>
                  <div class="small-muted">ليه؟ ${esc(x.why_ar || '')}</div>
                  <div class="small-muted">القوة التقديرية: <strong>${Number(x.strength_pct || 0)}%</strong> • النوع: ${x.kind === 'repo' ? 'داخل زميل (بتسافر مع dooz update)' : x.kind === 'pkg' ? 'حزمة جهاز (pkg)' : 'حزمة بايثون (pip)'} • الثقة: ${esc(x.trust_ar || '')}</div>
                  ${x.source_url ? `<div class="small-muted wrap-any">المصدر: <a href="${esc(x.source_url)}" target="_blank" rel="noopener" dir="ltr">${esc(decodeSafe(x.source_url))}</a></div>` : ''}
                  ${x.install_cmd ? `<div class="small-muted" dir="ltr" style="text-align:left;">${esc(x.install_cmd)}</div>` : ''}
                  ${x.result_ar ? `<div class="small-muted" style="color:${x.status === 'failed' ? '#fca5a5' : '#6ee7b7'};">${esc(x.result_ar)}</div>` : ''}
                  ${x.status === 'proposed' ? `<button class="btn-primary" data-zpropinst="${x.id}" type="button" style="padding:4px 12px;font-size:.72rem;margin-top:4px;">✅ موافق — ثبّتها دلوقتي</button>` : ''}
                </div>`;
                const _sec = (title, list) => `<div class="small-muted" style="margin-top:8px;"><strong>${title} (${list.length})</strong></div>` + (list.length ? list.map(_card).join('') : '<div class="small-muted">—</div>');
                _propBox.innerHTML = '<strong>🔭 اقتراحات أدوات جديدة</strong>'
                  + `<div class="small-muted" style="margin-top:2px;">${esc(rd.trusted_note || '')}</div>`
                  + _sec('🆕 اكتشافات جديدة منتظرة موافقتك', items.filter((x) => x.status === 'proposed'))
                  + _sec('✅ مثبّتة ومربوطة', items.filter((x) => x.status === 'installed'))
                  + _sec('⚠️ فشل تثبيتها (المشكلة والحل فوق كل واحدة)', items.filter((x) => x.status === 'failed'))
                  + `<details style="margin-top:10px;"><summary class="small-muted" style="cursor:pointer;">➕ اقترح أداة جديدة يدوياً (أو قل لزميل في «أنا وزميلي»: اقترح أداة…)</summary>
                    <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px;">
                      <input class="field-input" id="zp-name" type="text" placeholder="الاسم التقني (مثال: whisper أو اسم ريبو GitHub)" dir="ltr">
                      <input class="field-input" id="zp-title" type="text" placeholder="الاسم بالعربي">
                      <input class="field-input" id="zp-purpose" type="text" placeholder="هيعمل إيه؟">
                      <input class="field-input" id="zp-why" type="text" placeholder="ليه زميل محتاجها؟">
                      <div style="display:flex;gap:6px;flex-wrap:wrap;">
                        <input class="field-input" id="zp-strength" type="number" min="0" max="100" placeholder="القوة %" style="max-width:110px;">
                        <select class="field-input" id="zp-kind" style="max-width:210px;"><option value="repo">داخل زميل (GitHub repo)</option><option value="pkg">حزمة جهاز pkg</option><option value="pip">حزمة بايثون pip</option></select>
                      </div>
                      <input class="field-input" id="zp-url" type="text" placeholder="رابط المصدر (GitHub مفضّل)" dir="ltr">
                      <input class="field-input" id="zp-cmd" type="text" placeholder="أمر التثبيت (pkg install … / pip install …)" dir="ltr">
                      <input class="field-input" id="zp-probe" type="text" placeholder="نام أمر/وحدة للفحص بعد التثبيت (اختياري)" dir="ltr">
                      <input class="field-input" id="zp-trust" type="text" placeholder="الثقة والأمان (مثال: GitHub رسمي — 95%)">
                      <button class="btn-primary" id="zp-add" type="button" style="padding:5px 12px;align-self:flex-start;">+ أضف الاقتراح</button>
                    </div>
                  </details>`;
                _propBox.querySelectorAll('[data-zpropinst]').forEach((b) => {
                  b.onclick = async () => {
                    b.disabled = true;
                    zToast('⏳ بنثبّت الأداة…');
                    const ir = await fetch('/api/tools/proposals', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'install', id: Number(b.dataset.zpropinst) }) });
                    const id2 = await ir.json().catch(() => ({}));
                    zToast(id2.ok ? '✅ اتثبّتت الأداة وبقت مربوطة بزميل' : ((id2.proposal && id2.proposal.result_ar) || id2.error || 'فشل التثبيت — شوف السبب فوق'));
                    _renderProps();
                  };
                });
                const _add = zEl('zp-add');
                if (_add) _add.onclick = async () => {
                  const v = (i) => { const e = zEl(i); return e ? e.value.trim() : ''; };
                  const cr = await fetch('/api/tools/proposals', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'create', name: v('zp-name'), title_ar: v('zp-title'), purpose_ar: v('zp-purpose'), why_ar: v('zp-why'), strength_pct: Number(v('zp-strength') || 0), kind: v('zp-kind') || 'repo', source_url: v('zp-url'), install_cmd: v('zp-cmd'), probe: v('zp-probe'), trust_ar: v('zp-trust') }) });
                  const cd = await cr.json().catch(() => ({}));
                  zToast(cd.ok ? '✅ اتسجل الاقتراح — وافق عليه من البطاقة فوق' : (cd.error || 'تعذر الحفظ'));
                  if (cd.ok) _renderProps();
                };
              } catch (_) { _propBox.innerHTML = '<strong>🔭 اقتراحات أدوات جديدة</strong><div class="small-muted">تعذر الاتصال بالسيرفر.</div>'; }
            };
            _renderProps();
          }
          const _vpErr = (e) => {
            const _n = (e && e.name) || '';
            if (_n === 'NotAllowedError' || _n === 'SecurityError') return '🎙️ المايك مقفول — اسمح للمتصفح باستخدام المايك من إعدادات الموقع وجرب تاني.';
            if (_n === 'NotFoundError' || _n === 'OverconstrainedError') return '🎙️ المتصفح مش لاقي مايك — وصّل مايك أو جرّب من متصفح تاني.';
            if (_n === 'NotReadableError') return '🎙️ المايك مشغول في برنامج تاني — اقفله وجرب تاني.';
            return '❌ ' + ((e && e.message) || e);
          };
          if (zEl('zvp-approve')) zEl('zvp-approve').onclick = async () => {
            const r = await (await fetch('/api/voice/approve', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
            if (r.ok) { zToast('✅ بصمة الصوت معتمدة — الأدوات ظهرت'); renderHubTab('bench'); } else zToast(r.error || 'تعذر الاعتماد');
          };
          if (zEl('zvp-enroll')) zEl('zvp-enroll').onclick = async () => {
            const out = zEl('zvp-out');
            try {
              const features = await captureVoiceFeatures(out);
              const mood = 'auto'; // Record 31: التصنيف تلقائي من السيرفر
              const r = await (await fetch('/api/voice/enroll', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mood, features }) })).json();
              if (out) out.textContent = r.ok ? `✅ تم حفظ عينة صوت (${r.item.label}) — F0: ${features.f0_hz}Hz` : (r.error || 'تعذر الحفظ');
              if (r.ok) renderHubTab('bench');
            } catch (e) { if (out) out.textContent = _vpErr(e); }
          };
          if (zEl('zvp-test')) zEl('zvp-test').onclick = async () => {
            const out = zEl('zvp-out');
            try {
              const features = await captureVoiceFeatures(out);
              const r = await (await fetch('/api/voice/verify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ features }) })).json();
              if (out) out.textContent = `${r.matched ? '✅' : '⛔'} ${r.note} • ${r.tone?.label || ''}`;
            } catch (e) { if (out) out.textContent = _vpErr(e); }
          };
          if (zEl('zvp-lock')) zEl('zvp-lock').onchange = async (e) => {
            const r = await (await fetch('/api/voice/lock', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: !!e.target.checked }) })).json();
            zToast(r.ok ? (r.settings.lock_enabled ? '🔒 تم تفعيل قفل صوت المالك!' : 'تم إيقاف قفل الصوت.') : 'تعذر التعديل');
          };
          body.querySelectorAll('[data-zvpdel]').forEach((b) => {
            b.onclick = async () => {
              await fetch(`/api/voice/sample?id=${encodeURIComponent(b.dataset.zvpdel)}`, { method: 'DELETE' });
              renderHubTab('bench');
            };
          });
          if (zEl('zdoc-add')) zEl('zdoc-add').onclick = async () => {
            const doc_name = zEl('zdoc-name').value.trim();
            const content = zEl('zdoc-body').value.trim();
            if (!doc_name || !content) return;
            const r = await (await fetch('/api/docs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ doc_name, content }) })).json();
            zToast(r.ok ? `تمت فهرسة ${r.chunks_indexed} فقرة محلياً!` : (r.error || 'خطأ'));
            renderHubTab('bench');
          };
          if (zEl('zdoc-ask')) zEl('zdoc-ask').onclick = async () => {
            const out = zEl('zdoc-out');
            const r = await (await fetch('/api/docs/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ query: zEl('zdoc-q').value.trim() }) })).json();
            if (out) out.textContent = r.reply || 'لا نتائج.';
          };
          body.querySelectorAll('[data-zdocdel]').forEach((b) => {
            b.onclick = async () => {
              await fetch(`/api/docs?name=${encodeURIComponent(b.dataset.zdocdel)}`, { method: 'DELETE' });
              renderHubTab('bench');
            };
          });
          body.querySelectorAll('[data-zrtrun]').forEach((b) => {
            b.onclick = async () => {
              const r = await (await fetch('/api/routines/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: Number(b.dataset.zrtrun) }) })).json();
              zToast(r.ok ? '✅ اكتمل البروتوكول!' : (r.error || 'خطأ'));
              renderHubTab('bench');
            };
          });
          if (zEl('zar-go')) zEl('zar-go').onclick = async () => {
            const out = zEl('zar-out');
            if (out) out.textContent = 'جاري مقارنة الإجابات...';
            const r = await (await fetch('/api/arena/compare', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt: zEl('zar-q').value.trim() }) })).json();
            if (out) out.textContent = r.ok ? `🏆 الفائز بعد المراجعة: ${r.winner}\n` + (r.candidates || []).map((c) => `• ${c.name} (${c.latency_ms}ms): ${c.reply.slice(0, 140)}`).join('\n') : (r.error || 'خطأ');
          };
          if (zEl('ztg-prev')) zEl('ztg-prev').onclick = async () => {
            const r = await (await fetch('/api/digest/telegram/preview')).json();
            if (zEl('ztg-out')) zEl('ztg-out').textContent = r.preview || '';
          };
          if (zEl('ztg-send')) zEl('ztg-send').onclick = async () => {
            const r = await (await fetch('/api/digest/telegram/send', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
            if (zEl('ztg-out')) zEl('ztg-out').textContent = r.ok ? '✅ تم إرسال الملخص إلى Telegram!' : (r.error || '') + '\n' + (r.preview || '');
          };
          body.querySelectorAll('[data-ztpl]').forEach((b) => {
            b.onclick = () => {
              const pr = zEl('prompt');
              if (pr) pr.value = b.dataset.ztpl;
              zEl('modal-zimil-hub')?.classList.remove('open');
              zToast('✨ القالب جاهز في مربع الكتابة — عدّله ودوس إرسال!');
            };
          });
          return;
        }
        if (tab === 'connect') {
          const d = await (await fetch('/api/user/connections')).json();
          const items = d.items || [];
          body.innerHTML = `
            <div class="zimil-decision-item" style="background:rgba(15,23,42,0.72);border-color:rgba(51,158,201,0.28);">
              <strong style="color:#7dd3fc;">🔌 دليل جسر: اربط أي منصة في ثوانٍ (قراءة + سحب + تعديل بأمان)</strong>
              <div style="display:flex;gap:6px;margin-top:6px;">
                <input class="field-input" id="zc-guide-q" type="text" placeholder="اكتب اسم أي منصة (Notion, Telegram, Shopify, WordPress...)" style="flex:1;">
                <button class="btn-primary" id="zc-guide-btn" type="button" style="padding:5px 10px;">ابحث</button>
              </div>
              <div id="zc-guide-out" class="small-muted" style="margin-top:6px;display:flex;flex-direction:column;gap:5px;"></div>
            </div>
            <div class="small-muted">اربط حسابك الشخصي (GitHub أو Drive) بشكل معزول تماماً — لا يرى أحد مفاتيح المالك أبداً.</div>
            <select class="field-select" id="zc-svc">
              <option value="github">GitHub (Personal Access Token)</option>
              <option value="google_drive">Google Drive (OAuth / Backup Ref)</option>
            </select>
            <input class="field-input" id="zc-label" type="text" placeholder="اسم تعريفي لحسابك">
            <input class="field-input" id="zc-token" type="password" placeholder="التوكن الشخصي (يُحفظ مخفياً ولا يُعرض)" dir="ltr">
            <button class="btn-primary" id="zc-save" type="button">حفظ الربط المعزول</button>
            <div style="display:flex;flex-direction:column;gap:5px;">
              ${items.map((c) => `<div class="zimil-prof-chip"><span><strong>${esc(c.service)}</strong> • ${esc(c.label || 'مربوط')}</span><span class="badge ${c.connected ? 'ok' : ''}">${c.connected ? 'متصل' : 'غير مكتمل'}</span></div>`).join('')}
            </div>`;
          if (zEl('zc-guide-btn')) zEl('zc-guide-btn').onclick = async () => {
            const q = (zEl('zc-guide-q')?.value || '').trim();
            const out = zEl('zc-guide-out');
            const g = await (await fetch('/api/connectors/guide?q=' + encodeURIComponent(q))).json();
            if (!out || !g.ok) return;
            out.innerHTML = (g.items || []).slice(0, 6).map((p) => `<div style="padding:6px;border-radius:8px;background:rgba(15,23,42,0.55);border:1px solid rgba(51,158,201,0.18);"><strong>${esc(p.name)}</strong> <span class="badge">${esc(p.env_key)}</span><div>الصلاحيات: ${esc(p.scopes)}</div><div>${esc(p.steps)}</div>${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener" style="color:#339ec9;">رابط الإعداد الرسمي ↗</a>` : ''}</div>`).join('');
          };
          zEl('zc-save').onclick = async () => {
            const sr = await (await fetch('/api/user/connections', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ service: zEl('zc-svc').value, label: zEl('zc-label').value, token: zEl('zc-token').value }),
            })).json();
            zToast(sr.ok ? 'تم حفظ الربط المعزول بأمان.' : (sr.error || 'خطأ'));
            renderHubTab('connect');
          };
          return;
        }
        if (tab === 'keys') {
          const d = await (await fetch('/api/keys/status')).json();
          const provs = d.providers || {};
          const provName = { gemini: 'Gemini — بحث وصوت وصور', groq: 'Groq — سرعة فائقة', openrouter: 'OpenRouter — بوابة نماذج كتير', anthropic: 'Anthropic Claude', openai: 'OpenAI', deepseek: 'DeepSeek — كود قوي ورخيص' };
          body.innerHTML = `<div class="small-muted" style="margin-bottom:6px;">🔑 منظم مفاتيح زميل: كل مزود يقدر يشتغل بمفاتيح متعددة — الأساسي ثم <b dir="ltr">_2</b> ثم <b dir="ltr">_3</b> (DeepSeek بثلاثة مفاتيح). لما حصة مفتاح تخلص زميل يبرّده تلقائياً وينقل على اللي بعده من غير ما تحس. المفاتيح نفسها لا تظهر هنا أبداً — مخفياً فقط.</div>
            ${Object.keys(provName).map((p) => {
              const s = provs[p] || {};
              const rows = (s.keys || []).map((k) => `<span class="badge ${k.state === 'live' ? 'ok' : 'danger'}" title="${esc(k.last_error || 'سليم')}">${esc(k.masked)} ${k.state === 'live' ? '• حي' : `• مبرّد ${k.cooldown_left_seconds}ث`}</span>`).join(' ');
              return `<div class="zimil-decision-item" style="margin-top:6px;"><div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;"><strong>${esc(provName[p])}</strong><span class="badge ${s.configured ? 'ok' : ''}">${s.configured ? `${s.live_count}/${s.key_count} حي` : 'غير مضبوط'}</span></div>
              <div class="small-muted wrap-any" dir="ltr" style="text-align:left;margin-top:4px;">${esc(s.env_base || '')}</div>
              ${rows ? `<div style="margin-top:4px;display:flex;gap:4px;flex-wrap:wrap;">${rows}</div>` : '<div class="small-muted" style="margin-top:4px;">أضف المفتاح في ملف البيئة .env ثم أعد تشغيل زميل.</div>'}</div>`;
            }).join('')}
            <div style="margin-top:8px;"><button class="btn-secondary" id="zkey-refresh" type="button">🔄 تحديث الحالة</button></div>`;
          const rb = zEl('zkey-refresh');
          if (rb) rb.onclick = () => renderHubTab('keys');
          return;
        }
        if (tab === 'plugin') {
          body.innerHTML = `
            <div class="small-muted">فاحص أمان الإضافات يفحص مستودع GitHub للقراءة فقط بحثاً عن أوامر خطرة قبل التفكير في تثبيته.</div>
            <input class="field-input" id="zpl-repo" type="text" placeholder="owner/repo" dir="ltr">
            <button class="btn-primary" id="zpl-btn" type="button">فحص الأمان الآن</button>
            <div id="zpl-out" class="small-muted" style="white-space:pre-wrap;"></div>`;
          zEl('zpl-btn').onclick = async () => {
            const out = zEl('zpl-out');
            out.textContent = 'جاري الفحص...';
            const r = await (await fetch('/api/tools/inspect', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ repo: zEl('zpl-repo').value.trim() }),
            })).json();
            if (!r.ok) { out.textContent = r.error || 'تعذر الفحص.'; return; }
            out.textContent = `المستودع: ${r.repo}\nدرجة الخطورة: ${r.risk_level}\nملفات مفحوصة: ${(r.py_files_scanned || []).length}\nنتائج: ${(r.findings || []).length}\n${(r.findings || []).map((f) => `- [${f.pattern}] ${f.file}: ${f.reason}`).join('\n')}\n\n${r.install_policy || ''}`;
          };
        }
      }

      // Record 37: hub tabs can never freeze dead again — every render is
      // wrapped with a timeout + friendly error + retry button.
      async function renderHubTab(tab) {
        const body = zEl('zimil-hub-body');
        document.querySelectorAll('#zimil-hub-tabs .zimil-tab').forEach((t) => t.classList.toggle('active', t.dataset.ztab === tab));
        const attempt = _renderHubTabInner(tab);
        attempt.catch(() => {});
        try {
          await Promise.race([
            attempt,
            new Promise((_, rej) => setTimeout(() => rej(new Error('انتهت مهلة التحميل (25 ثانية)')), 25000)),
          ]);
        } catch (e) {
          if (body) {
            body.innerHTML = `<div class="zimil-decision-item" style="text-align:center;padding:14px;">
              <div style="font-size:1rem;margin-bottom:6px;">⚠️ تعذّر تحميل هذا التبويب</div>
              <div class="small-muted" style="margin-bottom:10px;">${esc(String((e && e.message) || e).slice(0, 140))}<br/>غالباً الشبكة بطيئة أو السيرفر مشغول لحظة — جرّب تاني وهتشتغل.</div>
              <button class="btn-primary" id="z37-retry" type="button">🔄 إعادة المحاولة</button></div>`;
            const rb = zEl('z37-retry');
            if (rb) rb.onclick = () => renderHubTab(tab);
          }
        }
      }

      const hubBtn = zEl('btn-zimil-hub');
      if (hubBtn) hubBtn.onclick = () => { openZModal('modal-zimil-hub'); renderHubTab('agents'); };
      // Record 41: autonomous training button — ZiMiL goes trains/exams
      // himself on trusted platforms and reports score + level + 5-rounds.
      const _trainBtn = zEl('btn-training-open');
      if (_trainBtn) _trainBtn.onclick = () => { openZModal('modal-training'); _zRefreshTrainingStatus(); };
      const _trainRun = zEl('btn-training-run');
      if (_trainRun) _trainRun.onclick = async () => {
        const out = zEl('training-result');
        const btn = _trainRun;
        const oldTxt = btn.textContent;
        btn.disabled = true;
        btn.textContent = 'زميل بيتدرب ويمتحن… ⏳';
        if (out) out.textContent = '🔍 بدوّر على منصة تدريب موثوقة وبجهّز الأسئلة…';
        try {
          const d = await (await fetch('/api/training/run', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              skill: (zEl('training-skill') && zEl('training-skill').value) || 'programming',
              url: (zEl('training-url') && zEl('training-url').value) || '',
              auto_search: !!(zEl('training-auto') && zEl('training-auto').checked),
            }),
          })).json();
          const r = (d && d.report) || {};
          if (!out) return;
          if (!r.ok) { out.textContent = '⚠️ ' + (r.report_ar || (d && d.error) || 'التدريب ما كملش — جرّب رابط تاني.'); return; }
          const fr = r.five_rounds || {};
          const roundsTxt = (r.rounds || []).map((x) => 'جولة ' + x.round + ': ' + x.score + '%').join(' ← ');
          let html = '<strong>🥋 نتيجة التدريب الذاتي</strong><br>المصدر: ' + esc(r.source_name || '') +
            '<br>الدرجات: ' + esc(roundsTxt) +
            '<br><strong>الدرجة النهائية: ' + esc(String(r.final_score)) + '% — المستوى: ' + esc(r.level || '') + '</strong>' +
            '<br>طريقة التقييم: ' + esc(r.score_basis || '') +
            '<br><br>' + esc(r.report_ar || '');
          if (fr.rounds) {
            html += '<br><br><strong>⭐ الفحص الخماسي الكامل:</strong> الدقة ' + esc(String(fr.accuracy_pct ?? '—')) + '% • الثقة ' + esc(String(fr.confidence_pct ?? '—')) + '% • الفايدة ' + esc(String(fr.benefit_pct ?? '—')) + '% • الخطر ' + esc(String(fr.risk_pct ?? '—')) + '% • القرار ' + esc(fr.verdict || '');
            if ((fr.problems || []).length) html += '<br>⚠️ ' + fr.problems.map((x) => esc(x)).join('<br>⚠️ ');
          }
          out.innerHTML = html;
        } catch (_) {
          if (out) out.textContent = '⚠️ حصلت مشكلة أثناء التدريب — جرّب تاني.';
        } finally {
          btn.disabled = false;
          btn.textContent = oldTxt;
        }
      };
      // Record 42: training modal extras — last report, certified skills,
      // «مراقب المكاتب» weekly scorecard, silent nightly toggle, and
      // listen-to-the-report on demand (never an automatic voice alarm).
      let _zLastTrainingText = '';
      async function _zRefreshTrainingStatus() {
        try {
          const d = await (await fetch('/api/training/status')).json();
          if (!d || !d.ok) return;
          const lr = d.last_report;
          const lrEl = zEl('training-last-report');
          if (lrEl) lrEl.textContent = lr ? ('🌙 آخر تقرير تدريب:\n' + (lr.report_ar || '')) : 'لسه مفيش تقرير تدريب — شغّل تدريب دلوقتي أو فعّل التدريب الليلي الصامت.';
          _zLastTrainingText = lr ? String(lr.report_ar || '') : '';
          const sc = d.scorecard || {};
          const scEl = zEl('training-scorecard');
          if (scEl) scEl.textContent = sc.report_ar || '🧑‍💼 كارت «مراقب المكاتب» الأسبوعي هيظهر هنا…';
          const certs = d.certified_skills || [];
          const certEl = zEl('training-certified');
          if (certEl) certEl.innerHTML = certs.length
            ? '<strong>🏅 المهارات المعتمدة (محفوظة للأبد — تأكيد سباعي ×7):</strong><br>' + certs.map((s) => '• ' + esc(s.skill || '') + ' — ' + esc(s.source_name || '') + ' (' + esc(String(s.score ?? '—')) + '%، ' + esc(s.date || '') + ')').join('<br>')
            : '🏅 المهارات المعتمدة: لسه مفيش — أول 100% موثّقة هتتحفظ هنا للأبد.';
          const nightlyOn = zEl('training-nightly-on');
          if (nightlyOn && d.schedule) nightlyOn.checked = !!d.schedule.enabled;
        } catch (_) {}
      }
      window._zRefreshTrainingStatus = _zRefreshTrainingStatus;
      const _trainListenBtn = zEl('btn-training-listen');
      if (_trainListenBtn) _trainListenBtn.onclick = () => {
        if (!_zLastTrainingText) { zToast('لسه مفيش تقرير تدريب تسمعه — اعمل تدريب الأول أو فعّل التدريب الليلي.'); return; }
        try {
          window.speechSynthesis.cancel();
          const u = new SpeechSynthesisUtterance(_zLastTrainingText.slice(0, 1200));
          u.lang = 'ar-EG'; u.rate = 1;
          window.speechSynthesis.speak(u);
          zToast('🔊 بسمعك آخر تقرير تدريب دلوقتي…');
        } catch (_) { zToast('⚠️ الصوت مش متاح في المتصفح ده دلوقتي.'); }
      };
      const _nightlyChk = zEl('training-nightly-on');
      if (_nightlyChk) _nightlyChk.onchange = async () => {
        try {
          await fetch('/api/training/nightly', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: _nightlyChk.checked }) });
          zToast(_nightlyChk.checked ? '🌙 التدريب الليلي اتشغّل — زميل هيتدرب لوحده بالليل ويبعتلك إشعار عادي بتقريره الصبح.' : '🌙 التدريب الليلي اتقفل.');
        } catch (_) { zToast('⚠️ ما قدرتش أحفظ الإعداد — جرّب تاني.'); }
      };
      // Record 42: 📜 rules office UI — owner edits, deletes, or re-audiences
      // ANY rule (owner-only / everyone), straight from the rules modal.
      async function _zLoadRules(filter) {
        const listEl = zEl('rules-list'); if (!listEl) return;
        listEl.innerHTML = '<div class="small-muted">بحمّل القواعد…</div>';
        try {
          const d = await (await fetch('/api/rules', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'list' }) })).json();
          if (!d || !d.ok) { listEl.innerHTML = '<div class="small-muted">⚠️ ' + esc((d && d.error) || 'مكان القواعد للمالك فقط.') + '</div>'; return; }
          const all = Object.values(d.grouped || {}).flat().filter((r) => r && r.status !== 'deleted');
          const q = String(filter || '').trim();
          const rows = q ? all.filter((r) => ((r.title || '') + ' ' + (r.body || '')).includes(q)) : all;
          if (!rows.length) { listEl.innerHTML = '<div class="small-muted">مفيش قواعد مطابقة.</div>'; return; }
          listEl.innerHTML = rows.map((r) => `
            <div class="zimil-decision-item" style="padding:10px 12px;" data-rule-id="${esc(String(r.id))}">
              <input class="field-input zrule-title" value="${esc(r.title || '')}" style="width:100%;margin-bottom:6px;">
              <textarea class="field-input zrule-body" rows="3" style="width:100%;line-height:1.7;">${esc(r.body || '')}</textarea>
              <div style="display:flex;gap:8px;align-items:center;margin-top:6px;flex-wrap:wrap;">
                <label>الجمهور:
                  <select class="zrule-aud field-input" style="width:auto;">
                    <option value="all"${r.audience === 'all' ? ' selected' : ''}>👥 للجميع</option>
                    <option value="owner"${r.audience !== 'all' ? ' selected' : ''}>👑 للمالك فقط</option>
                  </select>
                </label>
                <span class="small-muted">${esc(r.category || '')}</span>
                <button type="button" class="btn-secondary zrule-save" style="margin-inline-start:auto;">💾 احفظ</button>
                <button type="button" class="mini-btn zrule-del" style="color:#fca5a5;">🗑️ امسح</button>
              </div>
            </div>`).join('');
          listEl.querySelectorAll('[data-rule-id]').forEach((card) => {
            const id = Number(card.dataset.ruleId);
            card.querySelector('.zrule-save').onclick = async () => {
              const rr = await (await fetch('/api/rules', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'update', id, title: card.querySelector('.zrule-title').value, body: card.querySelector('.zrule-body').value, audience: card.querySelector('.zrule-aud').value }) })).json();
              zToast(rr && rr.ok ? '✅ القاعدة اتعدّلت واتحفظت.' : '⚠️ ما اتحفظتش — جرّب تاني.');
              if (rr && rr.ok) _zLoadRules(zEl('rules-search') ? zEl('rules-search').value : '');
            };
            card.querySelector('.zrule-del').onclick = async () => {
              if (!confirm('تمسح القاعدة دي نهائيًا؟')) return;
              await fetch('/api/rules', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'delete', id }) });
              zToast('🗑️ القاعدة اتمسحت.');
              _zLoadRules(zEl('rules-search') ? zEl('rules-search').value : '');
            };
          });
        } catch (_) { listEl.innerHTML = '<div class="small-muted">⚠️ تعذر تحميل القواعد — جرّب تاني.</div>'; }
      }
      const _rulesBtn = zEl('btn-rules-open');
      if (_rulesBtn) _rulesBtn.onclick = () => { openZModal('modal-rules'); _zLoadRules(''); };
      const _rulesSearch = zEl('rules-search');
      if (_rulesSearch) _rulesSearch.oninput = () => _zLoadRules(_rulesSearch.value);
      // Record 42: 🔑 named platform keys — generate a fresh random key with
      // a chosen name (shown once), copy it, revoke anytime. Keys only ever
      // act as normal/public users on /v1.
      async function _zLoadKeys() {
        const listEl = zEl('pkey-list'); if (!listEl) return;
        try {
          const d = await (await fetch('/api/platform-keys', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'list' }) })).json();
          if (!d || !d.ok) { listEl.innerHTML = '<div class="small-muted">⚠️ ' + esc((d && d.error) || 'مفاتيح المنصات للمالك فقط.') + '</div>'; return; }
          const keys = d.keys || [];
          listEl.innerHTML = keys.length ? keys.map((k) => `
            <div class="zimil-decision-item" style="padding:9px 12px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
              <strong>🔑 ${esc(k.name || 'مفتاح')}</strong>
              <code>${esc(k.hint || '•••')}</code>
              <span class="small-muted">اتعمل: ${esc(k.created || '—')} • آخر استخدام: ${esc(k.last_used || 'لسه')} • ${esc(String(k.uses || 0))} مرة</span>
              <button type="button" class="mini-btn zpkey-revoke" style="color:#fca5a5;margin-inline-start:auto;" data-kid="${esc(k.id || '')}">🚫 إلغاء المفتاح</button>
            </div>`).join('') : '<div class="small-muted">لسه مفيش مفاتيح — اعمل أول مفتاح من الزرار فوق واربطه بأي منصة.</div>';
          listEl.querySelectorAll('.zpkey-revoke').forEach((b) => {
            b.onclick = async () => {
              if (!confirm('تلغي المفتاح ده؟ أي منصة بتستخدمه هتتوقف فورًا.')) return;
              await fetch('/api/platform-keys', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'revoke', id: b.dataset.kid }) });
              zToast('🚫 المفتاح اتلغى.');
              _zLoadKeys();
            };
          });
          const envNote = zEl('pkey-env-note');
          if (envNote) envNote.textContent = d.env_key_configured ? 'وكمان مفتاح ملف «.env» (ZIMIL_API_KEY) شغال لو محطوط هناك.' : 'مفتاح ملف «.env» مش محطوط — المفاتيح المسماة فوق كفاية، وتقدر تعمل منها أي عدد بأسماء مختلفة.';
        } catch (_) { listEl.innerHTML = '<div class="small-muted">⚠️ تعذر تحميل المفاتيح — جرّب تاني.</div>'; }
      }
      const _keysBtn = zEl('btn-platform-keys-open');
      if (_keysBtn) _keysBtn.onclick = () => { openZModal('modal-platform-keys'); _zLoadKeys(); };
      const _pkeyGen = zEl('btn-pkey-generate');
      if (_pkeyGen) _pkeyGen.onclick = async () => {
        try {
          const d = await (await fetch('/api/platform-keys', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'generate', name: (zEl('pkey-name') || {}).value || '' }) })).json();
          if (!d || !d.ok) { zToast('⚠️ ' + ((d && d.error) || 'ما قدرتش أعمل المفتاح.')); return; }
          const once = zEl('pkey-once'); const plain = zEl('pkey-plain');
          if (once) once.style.display = ''; if (plain) plain.textContent = d.key;
          zToast('✅ المفتاح اتعمل — انسخه دلوقتي (بيظهر مرة واحدة بس).');
          _zLoadKeys();
        } catch (_) { zToast('⚠️ حصلت مشكلة — جرّب تاني.'); }
      };
      const _pkeyCopy = zEl('btn-pkey-copy');
      if (_pkeyCopy) _pkeyCopy.onclick = async () => {
        const t = (zEl('pkey-plain') || {}).textContent || '';
        try { await navigator.clipboard.writeText(t); zToast('📋 اتنسخ — اربطه بأي منصة دلوقتي.'); }
        catch (_) { zToast('انسخه يدويًا من المربع اللي فوق.'); }
      };
      // Record 42: 📡 السماع من بعيد (owner toggle) — the server-side ear
      // hears the wake call even with the screen off; the server must be
      // running on this same device (Termux alive).
      async function _zAfarSync() {
        const btn = zEl('btn-afar-wake'); if (!btn) return;
        try {
          const d = await (await fetch('/api/wake/afar/status')).json();
          const st = (d && d.status) || {};
          btn.textContent = st.enabled ? '📡 بسمع من بعيد 🟢' : '📡 من بعيد';
          btn.title = st.enabled
            ? 'السماع من بعيد شغال — زميل سامعك من السيرفر حتى والشاشة مقفولة. دوس تقفل'
            : 'السماع من بعيد: زميل يسمع نداءك من السيرفر حتى والشاشة مقفولة (السيرفر لازم يكون شغال على نفس الجهاز)';
        } catch (_) {}
      }
      const _afarBtn = zEl('btn-afar-wake');
      if (_afarBtn) _afarBtn.onclick = async () => {
        try {
          const cur = await (await fetch('/api/wake/afar/status')).json();
          const on = !((cur && cur.status) || {}).enabled;
          const d = await (await fetch('/api/wake/afar', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: on }) })).json();
          const caps = ((d && d.status) || {}).capabilities || {};
          _zAfarSync();
          if (on) zToast('📡 السماع من بعيد اتشغّل — قول «بقولك يا زميل» من أي مكان (والسيرفر شغال على جهازك) وهيسمعك. ' + (caps.offline_transcription ? 'التعرف الصوتي الأُوفلاين جاهز له.' : 'ملحوظة: من غير تعرّف صوتي أُوفلاين (Vosk/whisper) هيكتشف صوتك ويحفظ المقطع ويبلّغك بيه.'));
          else zToast('📡 السماع من بعيد اتقفل.');
        } catch (_) { zToast('⚠️ تعذر التبديل — جرّب تاني.'); }
      };
      _zAfarSync();
      // Record 37: delegated tab clicks — survive re-renders, never dead.
      const hubTabsBar = document.getElementById('zimil-hub-tabs');
      if (hubTabsBar) hubTabsBar.addEventListener('click', (ev) => {
        const t = ev.target && ev.target.closest ? ev.target.closest('.zimil-tab[data-ztab]') : null;
        if (t) renderHubTab(t.dataset.ztab);
      });
      // Record 37: top shortcut buttons via clean JS binding (no inline onclick).
      const driveLatestBtn = document.getElementById('btn-drive-latest');
      if (driveLatestBtn) driveLatestBtn.addEventListener('click', (ev) => {
        ev.preventDefault();
        if (window.zimilDriveLatest) {
          try { window.zimilDriveLatest(); } catch (e) { zToast('تعذر فتح نسخ Drive — جرّب تاني'); }
        }
      });
      const archivistBtn = document.getElementById('btn-archivist-open');
      if (archivistBtn) archivistBtn.addEventListener('click', (ev) => {
        ev.preventDefault();
        const p = document.getElementById('prompt');
        if (p) { p.value = '/books'; p.focus(); }
        window.scrollTo(0, 0);
      });
      const hunterBtn = document.getElementById('btn-hunter-open');
      if (hunterBtn) hunterBtn.addEventListener('click', (ev) => {
        ev.preventDefault();
        const p = document.getElementById('prompt');
        if (p) { p.value = 'شغّل الصيّاد: دور على عملاء محتاجين خدمتي — خدمتي هي: '; p.focus(); }
        window.scrollTo(0, 0);
      });

      // Media Analyze Modal
      const mediaOpen = zEl('btn-media-open');
      if (mediaOpen) mediaOpen.onclick = () => openZModal('modal-media');
      const mediaBtn = zEl('media-analyze-btn');
      if (mediaBtn) {
        mediaBtn.onclick = async () => {
          const out = zEl('media-result');
          const file = zEl('media-file-input')?.files?.[0];
          const yt = (zEl('media-yt-input')?.value || '').trim();
          const prompt = (zEl('media-prompt-input')?.value || '').trim();
          if (!file && !yt) { out.textContent = 'اختر صورة/فيديو قصير أو الصق رابط YouTube عام أولاً.'; return; }
          out.textContent = 'جاري التحليل عبر Gemini 4 Hydrogen...';
          try {
            const payload = { prompt, youtube_url: yt };
            if (file) {
              if (file.size > 20 * 1024 * 1024) { out.textContent = 'حجم الملف أكبر من 20MB.'; return; }
              const dataUrl = await new Promise((resolve, reject) => {
                const reader = new FileReader();
                reader.onload = () => resolve(String(reader.result || ''));
                reader.onerror = () => reject(new Error('تعذر قراءة الملف.'));
                reader.readAsDataURL(file);
              });
              const commaIdx = dataUrl.indexOf(',');
              payload.data_b64 = commaIdx >= 0 ? dataUrl.slice(commaIdx + 1) : dataUrl;
              payload.mime_type = file.type || 'image/jpeg';
            }
            const res = await fetch('/api/media/analyze', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
            const r = await res.json().catch(() => ({ ok: false, error: 'رد غير متوقع من السيرفر.' }));
            out.textContent = r.ok ? (r.text || r.reply || 'تم التحليل.') : (r.error || 'تعذر التحليل.');
          } catch (err) {
            out.textContent = 'خطأ أثناء التحليل: ' + (err && err.message ? err.message : String(err));
          }
        };
      }
      const readFileAsB64 = (file) => new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
          const s = String(reader.result || '');
          const idx = s.indexOf(',');
          resolve(idx >= 0 ? s.slice(idx + 1) : s);
        };
        reader.onerror = () => reject(new Error('تعذر قراءة الملف.'));
        reader.readAsDataURL(file);
      });
      const localBtn = zEl('media-local-btn');
      if (localBtn) {
        localBtn.onclick = async () => {
          const out = zEl('media-result');
          const file = zEl('media-file-input')?.files?.[0];
          if (!file) { out.textContent = 'اختر صورة أو ملف PDF/DOCX/TXT أولاً.'; return; }
          if (file.size > 20 * 1024 * 1024) { out.textContent = 'حجم الملف أكبر من 20MB.'; return; }
          out.textContent = 'جاري الاستخراج المحلي المجاني...';
          try {
            const data_b64 = await readFileAsB64(file);
            const isImg = (file.type || '').startsWith('image/');
            const res = await fetch('/api/media/local', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ mode: isImg ? 'ocr' : 'document', filename: file.name || 'file.txt', data_b64 }),
            });
            const r = await res.json().catch(() => ({ ok: false, error: 'رد غير متوقع من السيرفر.' }));
            if (!r.ok) { out.textContent = r.error || 'تعذر الاستخراج.'; return; }
            const hdr = r.engine ? `[${r.engine}] ` : `[${r.format || 'ملف'}] `;
            out.textContent = hdr + (r.text || '');
          } catch (err) {
            out.textContent = 'خطأ: ' + (err && err.message ? err.message : String(err));
          }
        };
      }
      const ytBtn = zEl('media-yt-btn');
      if (ytBtn) {
        ytBtn.onclick = async () => {
          const out = zEl('media-result');
          const yt = (zEl('media-yt-input')?.value || '').trim();
          if (!yt) { out.textContent = 'الصق رابط YouTube أولاً.'; return; }
          out.textContent = 'جاري سحب ترجمة وبيانات YouTube عبر yt-dlp...';
          try {
            const res = await fetch('/api/media/local', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ mode: 'youtube', youtube_url: yt }),
            });
            const r = await res.json().catch(() => ({ ok: false, error: 'رد غير متوقع من السيرفر.' }));
            if (!r.ok) { out.textContent = r.error || 'تعذر سحب الترجمة.'; return; }
            out.textContent = `🎬 ${r.title || ''}\n${r.channel ? 'القناة: ' + r.channel + '\n' : ''}\n${r.transcript || ''}`;
          } catch (err) {
            out.textContent = 'خطأ: ' + (err && err.message ? err.message : String(err));
          }
        };
      }

      // FLUX.1 Free Image Gen Modal
      const imgOpen = zEl('btn-img-gen-open');
      if (imgOpen) imgOpen.onclick = () => openZModal('modal-image-gen');
      const imgBtn = zEl('img-gen-btn');
      if (imgBtn) {
        imgBtn.onclick = async () => {
          const out = zEl('img-gen-result');
          const pr = (zEl('img-gen-prompt')?.value || '').trim();
          if (!pr) { zToast('اكتب وصف الصورة الأول.'); return; }
          out.innerHTML = '<div class="small-muted">جاري التوليد عبر Cloudflare FLUX.1...</div>';
          const r = await (await fetch('/api/image/generate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt: pr }) })).json();
          if (!r.ok) { out.innerHTML = `<div class="small-muted">${esc(r.error || 'تعذر توليد الصورة.')}</div>`; return; }
          out.innerHTML = `<img class="zimil-gen-preview" src="${esc(r.url)}" alt="Generated"><div style="margin-top:6px;"><a class="btn-secondary" href="${esc(r.url)}" download="${esc(r.filename)}" style="display:inline-block;text-decoration:none;">تحميل الصورة</a></div>`;
        };
      }

      // Grouped Top Menu Modal (organizes ALL top buttons cleanly by category)
      const menuModal = document.createElement('div');
      menuModal.className = 'modal';
      menuModal.id = 'modal-top-menu';
      menuModal.innerHTML = `
        <div class="modal-card" style="max-width:420px;">
          <div class="card-row">
            <h2 style="font-size:1rem;color:var(--accent);">القائمة المنظمة • ZiMiL</h2>
            <button class="icon-btn" type="button" id="top-menu-close">✕</button>
          </div>
          <div class="zimil-menu-group-title">المحادثة</div>
          <div class="zimil-menu-grid">
            <button class="zimil-menu-card-btn" type="button" data-proxy="btn-copy-all">📋 <span>نسخ المحادثة كلها</span></button>
            <button class="zimil-menu-card-btn" type="button" data-proxy="btn-new-chat">➕ <span>محادثة جديدة</span></button>
          </div>
          <div class="zimil-menu-group-title">شخصي والصوت</div>
          <div class="zimil-menu-grid">
            <button class="zimil-menu-card-btn" type="button" data-zhub="profile">✨ <span>أسلوبي التلقائي</span></button>
            <button class="zimil-menu-card-btn" type="button" data-proxy="btn-tts">🔊 <span>الصوت (TTS)</span></button>
            <button class="zimil-menu-card-btn" type="button" id="menu-lang-toggle">🌐 <span id="menu-lang-label">اللغة: تلقائي</span></button>
            <button class="zimil-menu-card-btn" type="button" id="menu-preview-toggle">👁 <span>معاينة كمستخدم</span></button>
          </div>
          <div class="zimil-menu-group-title zimil-owner-only">العقل والذاكرة (للمالك فقط)</div>
          <div class="zimil-menu-grid zimil-owner-only">
            <button class="zimil-menu-card-btn" type="button" data-proxy="btn-memory">🧠 <span>الذاكرة والدروس</span></button>
            <button class="zimil-menu-card-btn" type="button" data-proxy="btn-usage">📊 <span>الاستهلاك والتكلفة</span></button>
            <button class="zimil-menu-card-btn" type="button" data-zhub="bench">⚡ <span>مقارنة الأداء</span></button>
          </div>
          <div class="zimil-menu-group-title zimil-owner-only">الفريق والأدوات (للمالك فقط)</div>
          <div class="zimil-menu-grid zimil-owner-only">
            <button class="zimil-menu-card-btn" type="button" data-zhub="agents">👑 <span>القدرات الداخلية (9)</span></button>
            <button class="zimil-menu-card-btn" type="button" data-zhub="skills">📦 <span>المهارات (Skills)</span></button>
            <button class="zimil-menu-card-btn" type="button" data-zhub="reminders">🔔 <span>تنبيهات ذكية</span></button>
            <button class="zimil-menu-card-btn" type="button" data-zhub="radar">📡 <span>أجدد نماذج الذكاء الاصطناعي</span></button>
            <button class="zimil-menu-card-btn" type="button" data-proxy="btn-tools">🛠️ <span>الأدوات والإضافات</span></button>
            <button class="zimil-menu-card-btn" type="button" data-zhub="plugin">🛡️ <span>فحص أداة قبل تثبيتها</span></button>
          </div>
          <div class="zimil-menu-group-title zimil-owner-only">الحساب والربط (للمالك فقط)</div>
          <div class="zimil-menu-grid zimil-owner-only">
            <button class="zimil-menu-card-btn" type="button" data-proxy="btn-git">🔗 <span>مستودع GitHub</span></button>
            <button class="zimil-menu-card-btn" type="button" data-zhub="connect">🔐 <span>حساباتي المعزولة</span></button>
            <button class="zimil-menu-card-btn" type="button" data-proxy="btn-settings">⚙️ <span>الإعدادات</span></button>
          </div>
        </div>`;
      document.body.appendChild(menuModal);

      // Tactile ripple micro-interaction on every button across the app
      document.addEventListener('pointerdown', (ev) => {
        const btn = ev.target.closest('button, .tool-chip, .quick-btn, .zimil-menu-card-btn');
        if (!btn || btn.disabled) return;
        const rect = btn.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const size = Math.max(rect.width, rect.height) * 0.9;
        const dot = document.createElement('span');
        dot.className = 'zimil-ripple-dot';
        dot.style.width = size + 'px';
        dot.style.height = size + 'px';
        dot.style.left = (ev.clientX - rect.left - size / 2) + 'px';
        dot.style.top = (ev.clientY - rect.top - size / 2) + 'px';
        btn.appendChild(dot);
        setTimeout(() => dot.remove(), 520);
      }, { passive: true });

      const topMenuBtn = zEl('btn-top-menu');
      function applyUiLanguage() {
        const mode = localStorage.getItem('zimil_lang_mode') || 'auto';
        const effective = (mode === 'ar' || mode === 'en') ? mode : (String(navigator.language || 'ar').toLowerCase().startsWith('en') ? 'en' : 'ar');
        const isEn = effective === 'en';
        document.documentElement.lang = effective;
        document.documentElement.dir = isEn ? 'ltr' : 'rtl';
        const lbl = zEl('menu-lang-label');
        if (lbl) lbl.textContent = mode === 'auto' ? (isEn ? 'Lang: Auto' : 'اللغة: تلقائي') : (mode === 'en' ? 'Lang: English' : 'اللغة: عربي');
        const pr = zEl('prompt');
        if (pr) pr.placeholder = isEn ? 'Message ZiMiL...' : 'اكتب رسالتك';
        const nc = zEl('btn-new-chat');
        if (nc) nc.textContent = isEn ? '+ New' : '+ جديدة';
        const mbTxt = zEl('btn-top-menu')?.querySelector('span');
        if (mbTxt) mbTxt.textContent = isEn ? 'Menu ▾' : 'القائمة ▾';
      }
      applyUiLanguage();
      const langToggleBtn = zEl('menu-lang-toggle');
      if (langToggleBtn) {
        langToggleBtn.onclick = () => {
          const cur = localStorage.getItem('zimil_lang_mode') || 'auto';
          const next = cur === 'auto' ? 'ar' : (cur === 'ar' ? 'en' : 'auto');
          localStorage.setItem('zimil_lang_mode', next);
          applyUiLanguage();
          zToast(next === 'en' ? 'Language: English' : (next === 'ar' ? 'اللغة: العربية' : 'اللغة: تلقائي حسب الجهاز'));
        };
      }
      const closeTopMenu = () => {
        menuModal.classList.remove('open');
        const anyOpen = document.querySelector('.modal.open, .drawer.open');
        if (!anyOpen && zEl('overlay')) zEl('overlay').classList.remove('open');
      };
      if (topMenuBtn) {
        topMenuBtn.onclick = () => openZModal('modal-top-menu');
      }
      zEl('top-menu-close').onclick = closeTopMenu;
      if (zEl('overlay')) {
        zEl('overlay').addEventListener('click', () => {
          menuModal.classList.remove('open');
          const sh = zEl('composer-action-sheet');
          if (sh) sh.classList.remove('show');
          if (zEl('btn-plus-menu')) zEl('btn-plus-menu').classList.remove('open');
        });
      }
      menuModal.querySelectorAll('[data-proxy]').forEach((b) => {
        b.onclick = () => {
          closeTopMenu();
          const target = zEl(b.dataset.proxy);
          if (target) target.click();
        };
      });
      menuModal.querySelectorAll('[data-zhub]').forEach((b) => {
        b.onclick = () => {
          closeTopMenu();
          openZModal('modal-zimil-hub');
          renderHubTab(b.dataset.zhub);
        };
      });

      // "+" Composer Action Sheet (Camera, Upload/Video/YouTube, FLUX Image Gen, Arabic Mic)
      const plusBtn = zEl('btn-plus-menu');
      const actionSheet = zEl('composer-action-sheet');
      const closeSheet = () => {
        if (actionSheet) actionSheet.classList.remove('show');
        if (plusBtn) plusBtn.classList.remove('open');
      };
      if (plusBtn && actionSheet) {
        plusBtn.onclick = (ev) => {
          ev.stopPropagation();
          const willOpen = !actionSheet.classList.contains('show');
          actionSheet.classList.toggle('show', willOpen);
          plusBtn.classList.toggle('open', willOpen);
        };
        document.addEventListener('click', (ev) => {
          if (!actionSheet.contains(ev.target) && ev.target !== plusBtn && !plusBtn.contains(ev.target)) {
            closeSheet();
          }
        });
        actionSheet.querySelectorAll('[data-cact]').forEach((item) => {
          item.onclick = () => {
            const act = item.dataset.cact;
            closeSheet();
            if (act === 'camera') {
              const cam = zEl('quick-cam-input');
              if (cam) cam.click();
            } else if (act === 'media') {
              openZModal('modal-media');
            } else if (act === 'imggen') {
              openZModal('modal-image-gen');
            } else if (act === 'mic') {
              const mBtn = zEl('btn-mic');
              if (mBtn) mBtn.click();
            }
          };
        });
      }
      // Forward quick camera capture straight into the Media Analyze modal
      const qCam = zEl('quick-cam-input');
      if (qCam) {
        qCam.addEventListener('change', () => {
          const f = qCam.files && qCam.files[0];
          if (!f) return;
          const mInput = zEl('media-file-input');
          if (mInput && window.DataTransfer) {
            const dt = new DataTransfer();
            dt.items.add(f);
            mInput.files = dt.files;
          }
          openZModal('modal-media');
        });
      }
      // Mirror recording glow from hidden #btn-mic onto visible "+" button
      const realMic = zEl('btn-mic');
      if (realMic && plusBtn) {
        new MutationObserver(() => {
          const isRec = realMic.classList.contains('recording');
          plusBtn.classList.toggle('rec-on', isRec);
          const lbl = zEl('cact-mic-label');
          if (lbl) lbl.textContent = isRec ? 'إيقاف التسجيل الآن' : 'إدخال صوتي (مايك)';
        }).observe(realMic, { attributes: true, attributeFilter: ['class'] });
      }

      // 👎 Feedback ONLY on finished assistant messages (never on "جاري التفكير والتنفيذ..."!) + readable durations
      const formatMsNode = (txt) => txt.replace(/(\d{4,7})ms\b/g, (_, raw) => {
        const ms = Number(raw);
        if (ms >= 60000) return `${Math.floor(ms / 60000)}د ${Math.round((ms % 60000) / 1000)}ث`;
        return `${(ms / 1000).toFixed(1)}ث`;
      });
      const chatBox = zEl('chat-box');
      if (chatBox) {
        const attachFeedback = () => {
          // Format giant ms values neatly inside step durations & footers
          chatBox.querySelectorAll('.step-dur, .msg-meta').forEach((n) => {
            if (n.childNodes.length && n.textContent && /\d{4,7}ms\b/.test(n.textContent)) {
              n.childNodes.forEach((ch) => {
                if (ch.nodeType === 3 && /\d{4,7}ms\b/.test(ch.nodeValue)) {
                  ch.nodeValue = formatMsNode(ch.nodeValue);
                }
              });
            }
          });
          // Only attach 👎 inside finished .msg-meta footer (skip pending/streaming bubbles!)
          chatBox.querySelectorAll('.msg-row.model').forEach((row) => {
            const bubble = row.querySelector('.msg-bubble');
            const meta = row.querySelector('.msg-meta');
            if (!bubble || !meta || meta.dataset.zfb === '1') return;
            const bText = (bubble.innerText || '').trim();
            if (!bText || bText.startsWith('جاري التفكير والتنفيذ')) return;
            meta.dataset.zfb = '1';
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'zimil-down-btn';
            btn.title = 'زر الإبلاغ عن خطأ: دوس هنا لو الرد فيه غلط أو عدم دقة — ملاحظتك بتتسجل فورًا وزميل بيصلّح السبب ويتعلم منه (بروتوكول تصحيح الأخطاء)';
            btn.textContent = '👎 بلّغ عن خطأ';
            btn.onclick = async () => {
              const snippet = bText.slice(0, 180);
              const r = await fetch('/api/feedback/message', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ vote: 'down', prompt: snippet, note: 'المستخدم أشار أن هذا الرد غير دقيق أو يحتاج تحسيناً' }),
              });
              if (r.ok) {
                // Record 41 (owner): after pressing, the button disappears
                // by itself — the note is registered, ZiMiL learns from it.
                btn.disabled = true;
                btn.style.transition = 'opacity .35s';
                requestAnimationFrame(() => { btn.style.opacity = '0'; });
                setTimeout(() => btn.remove(), 380);
                zToast('تمام — سجّلنا ملاحظتك عشان نتجنبها المرات الجاية.');
              }
            };
            meta.appendChild(btn);
          });
        };
        new MutationObserver(attachFeedback).observe(chatBox, { childList: true, subtree: true });
        attachFeedback();
      }

      // Owner <-> General User Preview Toggle (visual sandbox; real security is enforced server-side with HTTP 403)
      const setPreviewMode = (on) => {
        if (!document.body.classList.contains('is-regular-user')) {
          document.body.classList.toggle('preview-as-user', Boolean(on));
          const btn = zEl('btn-preview-user');
          const mBtn = zEl('menu-preview-toggle');
          if (btn) btn.textContent = on ? '👑 للمالك' : '👁 معاينة';
          if (mBtn) mBtn.innerHTML = on ? '👑 <span>رجوع لوضع المالك</span>' : '👁 <span>معاينة كمستخدم</span>';
          if (on) {
            document.querySelectorAll('.drawer.open').forEach((d) => d.classList.remove('open'));
            if (zEl('overlay')) zEl('overlay').classList.remove('open', 'show');
            zToast('دخلت وضع معاينة المستخدم العام — اضغط "رجوع للمالك" بأي وقت.');
          } else {
            zToast('رجعت لوضع المالك الكامل.');
          }
        }
      };
      const pBtn = zEl('btn-preview-user');
      const eBtn = zEl('btn-exit-preview');
      const mpBtn = zEl('menu-preview-toggle');
      if (pBtn) pBtn.onclick = () => setPreviewMode(!document.body.classList.contains('preview-as-user'));
      if (eBtn) eBtn.onclick = () => setPreviewMode(false);
      if (mpBtn) mpBtn.onclick = () => {
        closeTopMenu();
        setPreviewMode(!document.body.classList.contains('preview-as-user'));
      };

      setTimeout(() => { if (!document.body.classList.contains('is-regular-user')) loadDigest(); }, 1200);

      // ==== v2.3.0 UI: Mode Bar + Practice Mode + Media Studio + GitHub Diff Bar + Live Voice Overlay ====
      const modeStyle = document.createElement('style');
      modeStyle.textContent = `
        .zimil-mode-pill{cursor:pointer;white-space:nowrap;padding:4px 11px;border-radius:999px;font-size:.73rem;font-weight:700;background:rgba(15,23,42,.72);color:#cbd5e1;border:1px solid rgba(148,163,184,.25);transition:all .16s ease;}
        .zimil-mode-pill.active{background:linear-gradient(135deg,rgba(51,158,201,.28),rgba(51,158,201,.16));color:#f0f9ff;border-color:rgba(51,158,201,.6);}
        #zimil-live-overlay{position:fixed;inset:0;z-index:9999;display:none;flex-direction:column;align-items:center;justify-content:center;gap:16px;background:radial-gradient(900px 500px at 50% 0%,rgba(56,189,248,.25),transparent 60%),radial-gradient(700px 500px at 85% 100%,rgba(52,211,153,.18),transparent 60%),linear-gradient(180deg,#04101f,#020617);backdrop-filter:blur(18px);color:#f8fafc;padding:20px;text-align:center;overflow-y:auto;}
        #zimil-live-overlay.open{display:flex;}
        .zlive-orb{width:136px;height:136px;border-radius:50%;background:radial-gradient(circle at 35% 32%,#7dd3fc,#0284c7 55%,#082f49);box-shadow:0 0 54px rgba(56,189,248,.55),inset 0 -12px 30px rgba(0,0,0,.35);transition:transform .25s ease,box-shadow .25s ease;animation:zliveBreathe 4s ease-in-out infinite;}
        .zlive-orb.speaking{transform:scale(1.14);box-shadow:0 0 84px rgba(52,211,153,.8),inset 0 -12px 30px rgba(0,0,0,.35);animation:zlivePulse .7s ease-in-out infinite;}
        .zlive-orb.thinking{animation:zliveThink 1.6s ease-in-out infinite;}
        @keyframes zliveBreathe{50%{transform:scale(1.04)}}
        @keyframes zlivePulse{50%{transform:scale(1.2)}}
        @keyframes zliveThink{50%{transform:scale(1.07) rotate(2deg)}}
        /* Record 38: floating-bubble minimize — the conversation shrinks to
           a 76px orb in the corner; tap it to come back. */
        #zimil-live-overlay.zlive-min{inset:auto 12px calc(12px + env(safe-area-inset-bottom)) auto;width:78px;height:78px;border-radius:50%;padding:0;gap:0;background:transparent;backdrop-filter:none;overflow:visible;}
        #zimil-live-overlay.zlive-min>*{display:none!important;}
        #zimil-live-overlay.zlive-min>.zlive-orbwrap{display:flex!important;}
        #zimil-live-overlay.zlive-min video{display:none!important;}
        /* Record 40 — Gemini-style live-voice look: one glowing orb, big
           earth-friendly controls, quiet header, works in dark + light. */
        #zimil-live-overlay{z-index:10001}
        #zimil-live-overlay .zlive-orb{border-radius:50%;box-shadow:0 0 0 6px rgba(56,189,248,.16),0 0 42px 6px rgba(56,189,248,.4);animation:zliveGlow 2.4s ease-in-out infinite}
        @keyframes zliveGlow{50%{box-shadow:0 0 0 10px rgba(56,189,248,.24),0 0 64px 10px rgba(56,189,248,.55)}}
        #zimil-live-overlay .zlive-orbwrap{position:relative}
        #zimil-live-overlay button{min-height:46px;border-radius:999px}
        body.z-light #zimil-live-overlay{background:linear-gradient(180deg,#dbeeff,#f0f8ff)!important;color:#0b2f4a}
        body.z-light #zimil-live-overlay .zlive-status{color:#17557e}
        body.z-light #zimil-live-overlay #zlive-transcript{color:#0b2f4a}
        body.z-light #zimil-live-overlay #zlive-control-gate{background:#e0f2fe!important;color:#0b3b5e!important;border-color:#7dd3fc!important}
        body.z-light #zimil-live-overlay .small-muted{color:#3d6f95}
        #zimil-live-overlay.zlive-min .zlive-orb{width:66px;height:66px;cursor:pointer;touch-action:none;}
        #zimil-live-overlay.zlive-min .zlive-orbwrap{cursor:grab;}
        /* Record 42: the live conversation is WRITTEN and permanent — lines
           rise/fade gradually; scrolling up stops the fade so the owner can
           re-read anything. Cleared only by a NEW live conversation. */
        .zlive-line{padding:3px 8px;border-radius:10px;margin:3px 0;transition:opacity .7s ease;line-height:1.6;word-break:break-word;text-align:start;}
        .zlive-line.zlive-bot{background:rgba(56,189,248,.10);}
        .zlive-line.zlive-me{background:rgba(52,211,153,.10);}
        .zlive-line.zlive-interim{opacity:.75;font-style:italic;}
        #zlive-transcript.zlive-reading .zlive-line{opacity:1!important;}
      `;
      document.head.appendChild(modeStyle);

      // GitHub Diff Modal
      const diffModal = document.createElement('div');
      diffModal.className = 'modal'; diffModal.id = 'modal-gh-diff';
      diffModal.innerHTML = `<div class="modal-card" style="max-width:560px;"><div class="card-row"><h2 style="font-size:1rem;color:var(--accent);">ملخص تعديلات الفرع (GitHub Diff)</h2><button class="icon-btn" type="button" id="zgh-diff-close">✕</button></div><div id="zgh-diff-body" style="max-height:55vh;overflow-y:auto;display:flex;flex-direction:column;gap:6px;"></div></div>`;
      document.body.appendChild(diffModal);
      zEl('zgh-diff-close').onclick = () => diffModal.classList.remove('open');

      // Live Voice Overlay (v2.4.7: TRUE Gemini Live-style continuous Camera/Screen VIDEO stream + auto frame sampling when you speak + optional 3.5s auto-watch!)
      const liveOv = document.createElement('div');
      liveOv.id = 'zimil-live-overlay';
      liveOv.innerHTML = `
        <div class="zlive-orbwrap" style="position:relative;display:flex;align-items:center;justify-content:center;gap:10px;flex-wrap:wrap;">
          <div class="zlive-orb" id="zlive-orb" style="width:118px;height:118px;" title="دوسني عشان أرجعلك الشاشة الكاملة"></div>
          <video id="zlive-video" autoplay playsinline muted style="display:none;width:190px;height:130px;border-radius:16px;border:2px solid rgba(52,211,153,.65);background:#000;object-fit:cover;box-shadow:0 8px 28px rgba(0,0,0,.45);"></video>
        </div>
        <div class="zlive-eq" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span><span></span><span></span></div>
        <div style="font-size:1.35rem;font-weight:800;background:linear-gradient(90deg,#7dd3fc,#34d399);-webkit-background-clip:text;background-clip:text;color:transparent;">🎙️ دردشة صوتية مباشرة مع زميل</div>
        <div class="small-muted" style="font-size:.8rem;margin-top:-8px;max-width:520px;">سامعك على طول من غير أي زرار — قاطعني في أي لحظة وهسمعك. الكاميرا والشاشة بيتشافوا مباشرة، و«🫧 فقاعة عائمة» بتصغّر الشاشة لكرة صغيرة تفضل معاك.</div>
        <div id="zlive-control-gate" style="display:none;max-width:520px;font-size:.8rem;padding:9px 12px;border-radius:14px;background:rgba(124,45,18,.35);border:1px solid rgba(253,186,116,.6);color:#ffedd5;line-height:1.7;">
          🎛️ <strong>التحكم الكامل في الهاتف</strong> (ضغط وكتابة وفتح تطبيقات بالأوامر الصوتية) بيشتغل <strong>جوه تطبيق ZiMiL بس</strong> لأسباب أذونات أندرويد — من المتصفح زميل يقدر يشوف الشاشة بس. نزّل التطبيق وفعّل خدمة التحكم منه:
          <a href="/api/app/download" style="display:inline-block;margin-top:6px;padding:7px 14px;border-radius:999px;background:#0284c7;color:#fff;font-weight:800;text-decoration:none;">⬇️ نزّل تطبيق ZiMiL (أحدث نسخة)</a>
        </div>
        <div id="zlive-live-badge" style="display:none;font-size:.74rem;padding:3px 10px;border-radius:999px;background:rgba(16,185,129,.2);border:1px solid rgba(52,211,153,.55);color:#6ee7b7;font-weight:700;">🟢 يرى الآن مباشرة مع الصوت</div>
        <img id="zlive-preview" alt="لقطة" style="display:none;max-width:140px;max-height:84px;border-radius:10px;border:1px solid rgba(51,158,201,.4);object-fit:cover;" />
        <div id="zlive-status" class="small-muted" style="max-width:340px;font-size:.82rem;">اتكلم براحتك — ولما تفتح الكاميرا فيديو أو الشاشة هتابع معاك كل حاجة بتحركها تلقائياً!</div>
        <div id="zlive-transcript" style="width:min(92vw,440px);height:150px;overflow-y:auto;font-size:.86rem;color:#bae6fd;line-height:1.5;padding:4px 2px;" title="كلام المحادثة الصوتية مكتوب هنا للأبد لحد محادثة صوتية جديدة — لفوق تقرأ اللي فات"></div>
        <div style="display:flex;gap:7px;flex-wrap:wrap;justify-content:center;">
          <button type="button" id="zlive-cam-btn" class="btn-secondary">🎥 كاميرا فيديو</button>
          <button type="button" id="zlive-flip-btn" class="btn-secondary" style="display:none;">🔄 تبديل الكاميرا (أمامية/خلفية)</button>
          <button type="button" id="zlive-screen-btn" class="btn-secondary">🖥️ شاشة مباشرة</button>
          <button type="button" id="zlive-control-btn" class="btn-primary" style="display:none;">🎛️ تحكّم زميل في الهاتف</button>
          <button type="button" id="zlive-auto-btn" class="btn-secondary" style="display:none;">⏱ وصف تلقائي</button>
          <button type="button" id="zlive-vid-stop" class="btn-secondary" style="display:none;">⏹ إيقاف</button>
          <button type="button" id="zlive-resume" class="btn-secondary">🔄 استكمال</button>
          <button type="button" id="zlive-wake-btn" class="btn-secondary">👂 بقولك يا زميل</button>
          <button type="button" id="zlive-stop-talk" class="btn-secondary">✋ قاطع</button>
          <button type="button" id="zlive-min-btn" class="btn-secondary">🫧 فقاعة عائمة</button>
          <button type="button" id="zlive-close" class="btn-danger">إنهاء</button>
        </div>
        <div id="zlive-fallback-row" style="display:none;gap:6px;max-width:340px;width:100%;">
          <input id="zlive-type-in" class="field-input" placeholder="أو اكتب سؤالك عن الفيديو/الصوت هنا..." style="flex:1;padding:6px 10px;font-size:.8rem;" />
          <button type="button" id="zlive-type-send" class="btn-primary" style="padding:6px 12px;">إرسال</button>
        </div>`;
      document.body.appendChild(liveOv);

      // Modes switcher (Arena-style compact dropdown `#zmode-select`!)
      // Record 32b: owner bell — ZiMiL's proactive notifications to the owner.
      const _bell = zEl('btn-owner-bell');
      const _badge = zEl('zbell-badge');
      let _lastPending = 0;
      const _pollBell = async () => {
        if (document.body.classList.contains('is-regular-user')) return;
        try {
          const rr = await fetch('/api/owner/notify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'list' }) });
          const rd = await rr.json();
          if (!rd.ok) return;
          const n = Number(rd.pending || 0);
          if (_badge) { _badge.style.display = n ? '' : 'none'; _badge.textContent = n ? String(n) : ''; }
          if (n > _lastPending) {
            const first = (rd.items || []).find((x) => x.status === 'pending');
            zToast('🔔 زميل عايز يكلمك' + (first && first.title ? ': ' + first.title : ''));
          }
          _lastPending = n;
        } catch (_) {}
      };
      if (_bell) _bell.onclick = () => {
        const hb = zEl('btn-zimil-hub');
        if (hb) hb.click();
        setTimeout(() => renderHubTab('ownerchat'), 80);
      };
      _pollBell();
      setInterval(_pollBell, 45000);

      // Record 32b: delegated actions (report review + catalog install-from-here).
      document.addEventListener('click', async (e) => {
        const _rb2 = e.target.closest ? e.target.closest('[data-zrev]') : null;
        if (_rb2) {
          const _out = zEl('zrev-out-' + _rb2.dataset.zrev);
          if (_out) _out.innerHTML = '<div class="small-muted">🤖 زميل بيراجع الشكوى بملفاتها…</div>';
          try {
            const _rr = await fetch('/api/reports/review', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: Number(_rb2.dataset.zrev) }) });
            const _rd = await _rr.json().catch(() => ({}));
            if (_out) {
              _out.innerHTML = _rd.ok
                ? `<div class="zimil-decision-item" style="margin-top:6px;background:rgba(15,23,42,.6);"><strong>🤖 مراجعة زميل (اتحفظت في غرفة المراجعة):</strong><div class="small-muted" style="margin-top:4px;white-space:pre-wrap;">${esc(_rd.reply || '')}</div><button class="btn-primary" data-zrevopen="1" type="button" style="padding:4px 12px;font-size:.72rem;margin-top:6px;">💬 افتح غرفة المراجعة — رد «تمام اشتغل» للتنفيذ</button></div>`
                : '<div class="small-muted">⚠️ ' + esc(_rd.error || 'تعذر المراجعة') + '</div>';
            }
          } catch (_) { if (_out) _out.innerHTML = '<div class="small-muted">⚠️ تعذر الاتصال بالسيرفر.</div>'; }
          return;
        }
        const _ro = e.target.closest ? e.target.closest('[data-zrevopen]') : null;
        if (_ro) {
          const _cl = document.querySelector('[data-close="modal-zimil-hub"]');
          if (_cl) _cl.click();
          if (window.zimilOpenThread) await window.zimilOpenThread('owner-private-reports', '🚩 مراجعة الشكاوى');
          return;
        }
        const _ci = e.target.closest ? e.target.closest('[data-zcatinst]') : null;
        if (_ci) {
          _ci.disabled = true;
          zToast('⏳ بنثبّت الأداة من جوه زميل…');
          try {
            const _ir = await fetch('/api/tools/install_catalog', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tool_id: _ci.dataset.zcatinst }) });
            const _id2 = await _ir.json().catch(() => ({}));
            zToast(_id2.ok ? '✅ اتثبّتت الأداة وبقت مربوطة بزميل' : ((_id2.proposal && _id2.proposal.result_ar) || _id2.error || 'فشل التثبيت'));
          } catch (_) { zToast('⚠️ تعذر الاتصال بالسيرفر'); }
          renderHubTab('bench');
        }
      });

      window._zimilMode = 'chat';
      const pPanel = zEl('zimil-practice-panel');
      const mPanel = zEl('zimil-media-panel');
      const ytPanel = zEl('zimil-youtube-panel');
      const muPanel = zEl('zimil-music-panel');
      const modeSel = zEl('zmode-select');
      const applyZMode = (m) => {
        window._zimilMode = m || 'chat';
        if (modeSel && modeSel.value !== window._zimilMode) modeSel.value = window._zimilMode;
        if (pPanel) pPanel.style.display = m === 'practice' ? 'flex' : 'none';
        if (mPanel) mPanel.style.display = m === 'media' ? 'flex' : 'none';
        if (muPanel) muPanel.style.display = m === 'music' ? 'flex' : 'none';
        if (ytPanel) ytPanel.style.display = m === 'youtube' ? 'flex' : 'none';
        const pr = zEl('prompt');
        if (pr) pr.placeholder = m === 'agent'
          ? 'اكتب المهمة البرمجية أو البحثية العميقة للوكيل...'
          : (m === 'builder'
            ? 'اوصف الموقع أو التطبيق أو برنامج الكمبيوتر أو اللعبة لاستوديو البناء...'
            : (m === 'music'
              ? 'اوصف فكرة الأغنية أو استخدم استوديو الأغاني فوق...'
              : (m === 'research' ? 'اكتب موضوع البحث العميق (مصادر ومقارنات فقط)...' : 'اكتب رسالتك هنا...')));
      };
      if (modeSel) modeSel.onchange = () => applyZMode(modeSel.value);
      if (zEl('zp-close-panel')) zEl('zp-close-panel').onclick = () => applyZMode('chat');
      if (zEl('zm-close-panel')) zEl('zm-close-panel').onclick = () => applyZMode('chat');
      if (zEl('zmu-close-panel')) zEl('zmu-close-panel').onclick = () => applyZMode('chat');
      if (zEl('zyt-close-panel')) zEl('zyt-close-panel').onclick = () => applyZMode('chat');

      // Record 55: youtube tab actions (drafts only, owner + users).
      const ytOut = () => zEl('zyt-out');
      if (zEl('zyt-analyze-btn')) zEl('zyt-analyze-btn').onclick = async () => {
        const out = ytOut(); if (!out) return;
        out.style.display = 'block'; out.textContent = 'بيحلّل قناتك...';
        try {
          const r = await (await fetch('/api/youtube/analyze', {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({channel_ar: zEl('zyt-channel')?.value || '', audience_ar: zEl('zyt-audience')?.value || ''})})).json();
          out.textContent = r.ok ? (r.report_ar || '') : (r.error_ar || 'تعذّر التحليل');
        } catch (e) { out.textContent = 'تعذّر الاتصال بالسيرفر.'; }
      };
      if (zEl('zyt-package-btn')) zEl('zyt-package-btn').onclick = async () => {
        const out = ytOut(); if (!out) return;
        const topic = (zEl('zyt-topic')?.value || '').trim();
        if (!topic) { zToast('اكتب موضوع الفيديو الأول.'); return; }
        out.style.display = 'block'; out.textContent = 'بيجهّز الباقة الكاملة...';
        try {
          const r = await (await fetch('/api/youtube/package', {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({topic_ar: topic})})).json();
          if (!r.ok) { out.textContent = r.error_ar || 'تعذّر تجهيز الباقة'; return; }
          const shorts = (r.shorts || []).map((s) => `شورتس ${s.n}: ${s.idea_ar}\n${s.prompt_ar}`).join('\n\n');
          out.textContent = [r.summary_ar || '', '— برومبت الفيديو الجاهز —', r.video_prompt_ar || '',
            '— الوصف —', r.description_ar || '', '— برومبت البوستر —', r.poster_prompt_ar || '',
            '— ٣ شورتس جاهزة —', shorts].join('\n');
        } catch (e) { out.textContent = 'تعذّر الاتصال بالسيرفر.'; }
      };

      // Record 56: the other video skills, each button its own.
      document.querySelectorAll('[data-zytskill]').forEach((btn) => {
        btn.onclick = async () => {
          const out = ytOut(); if (!out) return;
          const skill = btn.getAttribute('data-zytskill');
          const topic = (zEl('zyt-topic')?.value || '').trim();
          const niche = (zEl('zyt-audience')?.value || '').trim();
          if (skill === 'catalog') {
            out.style.display = 'block';
            out.textContent = 'بيجيب قايمة المهارات...';
            try {
              const r = await (await fetch('/api/youtube/skill', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({skill: 'catalog'})})).json();
              out.textContent = (r.skills || []).map((s) => `${s.n}. ${s.name_ar}`).join('\n');
            } catch (e) { out.textContent = 'تعذّر الاتصال.'; }
            return;
          }
          if (!topic && skill !== 'virality') { zToast('اكتب موضوع الفيديو الأول فوق.'); return; }
          if (skill === 'virality' && !topic && !niche) { zToast('اكتب مجال قناتك أو موضوعها الأول.'); return; }
          out.style.display = 'block'; out.textContent = 'بيجهّز المهارة...';
          try {
            const r = await (await fetch('/api/youtube/skill', {method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({skill, topic_ar: topic, niche_ar: topic || niche, transcript_ar: topic, audience_ar: niche})})).json();
            out.textContent = r.ok ? (r.report_ar || 'تمام') : (r.error_ar || 'تعذّر تجهيز المهارة');
          } catch (e) { out.textContent = 'تعذّر الاتصال بالسيرفر.'; }
        };
      });

      // Record 55 (owner): «مذاكرة وتدريب» — straight to today's plan.
      if (zEl('btn-study-plan')) zEl('btn-study-plan').onclick = () => {
        window.location.hash = 'hq-study';
        const pr = zEl('prompt');
        if (pr) { pr.value = 'خطة المذاكرة والتدريب النهارده إيه بالتفصيل؟'; pr.focus(); }
        zToast('📚 خطة النهارده: اسأل زميل عنها، وفي «المقرّ» تقدر تضيف/تحذف مواضيع وتشغّل الدورة.');
      };

      // Music Studio 2-stage flow (Draft & Approve -> Real WAV + Suno prompt!)
      let lastSongId = '';
      let lastSunoPrompt = '';
      if (zEl('zmu-draft-btn')) zEl('zmu-draft-btn').onclick = async () => {
        const idea = (zEl('zmu-idea')?.value || '').trim();
        const out = zEl('zmu-out');
        if (!idea) { zToast('اكتب فكرة الأغنية الأول.'); return; }
        out.style.display = 'block';
        out.textContent = 'استوديو الأغاني بيكتب الكلمات وخطة التوزيع...';
        try {
          const r = await (await fetch('/api/music/draft', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              idea,
              genre: zEl('zmu-genre')?.value || 'romantic',
              dialect: zEl('zmu-dialect')?.value || 'egyptian',
              use_llm: true,
            }),
          })).json();
          if (!r.ok) { out.textContent = r.error || 'تعذر إنشاء المسودة'; return; }
          lastSongId = r.id;
          lastSunoPrompt = r.suno_prompt || '';
          const colabA = zEl('zmu-colab-btn');
          if (colabA) { colabA.href = '/api/music/colab-notebook?id=' + encodeURIComponent(r.id); colabA.style.display = 'inline-block'; }
          out.textContent = `${r.genre_label} • ${r.bpm} BPM • ${r.scale}\n\n${r.lyrics}\n\n${r.plan_text}\n\n${r.approval_question}`;
          zEl('zmu-actions').style.display = 'flex';
          zEl('zmu-audio').style.display = 'none';
        } catch (_) { out.textContent = 'خطأ في الاتصال بالاستوديو.'; }
      };
      if (zEl('zmu-approve-btn')) zEl('zmu-approve-btn').onclick = async () => {
        if (!lastSongId) return;
        const r = await (await fetch('/api/music/produce', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: lastSongId, approved: true }),
        })).json();
        if (!r.ok) { zToast(r.error || 'تعذر الإنتاج'); return; }
        const aud = zEl('zmu-audio');
        if (aud) { aud.src = r.audio_url; aud.style.display = 'block'; aud.play?.().catch(() => {}); }
        zEl('zmu-out').textContent += '\n\n✅ ' + (r.honest_note || 'تم الإنتاج!');
      };
      if (zEl('zmu-copy-suno')) zEl('zmu-copy-suno').onclick = () => {
        if (!lastSunoPrompt) return;
        navigator.clipboard?.writeText(lastSunoPrompt).then(() => zToast('📋 تم نسخ برومبت Suno الاحترافي!'));
      };
      zEl('send-btn')?.addEventListener('click', () => {
        const pr = zEl('prompt');
        if (window._zimilMode === 'research' && pr && pr.value.trim() && !pr.value.startsWith('[🔍')) {
          pr.value = '[🔍 بحث عميق: قدّم تقريراً بمصادر موثقة وجداول مقارنة مبسطة فقط — ممنوع تعديل أي كود!]\n' + pr.value;
        } else if (window._zimilMode === 'builder' && pr && pr.value.trim() && !pr.value.startsWith('[🏗️')) {
          pr.value = '[🏗️ وضع البناء: ابنِ المشروع كاملاً بأحدث الأدوات المجانية الموثوقة بدون TODO، واذكر أي أداة ناقصة تحتاج موافقة المالك قبل التثبيت!]\n' + pr.value;
        }
      }, true);

      // Practice Mode actions
      async function savePracticeEntry(sendToChat) {
        const payload = {
          platform: zEl('zpr-platform').value,
          verdict: zEl('zpr-verdict').value,
          problem_title: zEl('zpr-title').value.trim(),
          problem_url: zEl('zpr-url').value.trim(),
          notes: zEl('zpr-notes').value.trim(),
        };
        if (!payload.problem_title) { zToast('اكتب اسم المسألة أولاً.'); return; }
        const r = await (await fetch('/api/practice/submit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })).json();
        zToast(r.ok ? '✅ تم حفظ المسألة والنتيجة في سجل التدريب!' : (r.error || 'تعذر الحفظ'));
        if (sendToChat && r.ok) {
          const pr = zEl('prompt');
          if (pr) {
            pr.value = `[🎯 وضع التدريب | ${payload.platform} | النتيجة: ${payload.verdict}] مسألة: ${payload.problem_title}\n${payload.problem_url ? 'الرابط: ' + payload.problem_url + '\n' : ''}${payload.notes}\nحلّلها بأقوى 3 طرق أو حلول ممكنة واختبر الحل في sandbox_verify واستخلص الدرس في الذاكرة.`;
            if (pPanel) pPanel.style.display = 'none';
            zEl('send-btn')?.click();
          }
        }
      }
      if (zEl('zpr-send-solve')) zEl('zpr-send-solve').onclick = () => savePracticeEntry(true);
      if (zEl('zpr-save-only')) zEl('zpr-save-only').onclick = () => savePracticeEntry(false);

      // Media Studio (Image + Video MP4)
      let zmKind = 'img';
      if (zEl('zm-kind-img')) zEl('zm-kind-img').onclick = () => { zmKind = 'img'; zEl('zm-kind-img').classList.add('active'); zEl('zm-kind-vid').classList.remove('active'); zEl('zm-dur').style.display = 'none'; };
      if (zEl('zm-kind-vid')) zEl('zm-kind-vid').onclick = () => { zmKind = 'vid'; zEl('zm-kind-vid').classList.add('active'); zEl('zm-kind-img').classList.remove('active'); zEl('zm-dur').style.display = 'block'; };
      if (zEl('zm-go')) zEl('zm-go').onclick = async () => {
        const p = zEl('zm-prompt').value.trim();
        const out = zEl('zm-out');
        if (!p) { zToast('اكتب الوصف أولاً.'); return; }
        out.style.display = 'block'; out.textContent = zmKind === 'vid' ? 'جاري توليد الفيديو HD...' : 'جاري توليد الصورة...';
        try {
          const ep = zmKind === 'vid' ? '/api/media/video' : '/api/image/generate';
          const bodyObj = zmKind === 'vid' ? { prompt: p, duration_sec: Number(zEl('zm-dur').value || 5) } : { prompt: p };
          const r = await (await fetch(ep, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(bodyObj) })).json();
          if (!r.ok) { out.textContent = '❌ ' + (r.error || 'تعذر التوليد'); return; }
          if (zmKind === 'vid') {
            out.innerHTML = `<video controls playsinline src="${esc(r.url)}" style="width:100%;max-height:240px;border-radius:12px;background:#000;"></video><div class="small-muted" style="margin-top:4px;">${esc(r.note || '')}</div>`;
          } else {
            out.innerHTML = `<img src="${esc(r.url)}" style="width:100%;max-height:240px;object-fit:contain;border-radius:12px;" alt="generated">`;
          }
        } catch (_) { out.textContent = '❌ خطأ في الاتصال'; }
      };

      // Standalone Mic Button beside typing box (triggers existing voice button / SpeechRecognition)
      const micMain = zEl('btn-mic-main');
      if (micMain) {
        micMain.onclick = () => {
          const legacyMic = zEl('btn-mic');
          if (legacyMic) { legacyMic.click(); return; }
          const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
          if (!SR) { zToast('المتصفح لا يدعم الإدخال الصوتي المباشر.'); return; }
          const rec = new SR();
          rec.lang = document.documentElement.lang === 'en' ? 'en-US' : 'ar-EG';
          rec.onresult = (ev) => {
            const txt = ev.results?.[0]?.[0]?.transcript || '';
            const pr = zEl('prompt');
            if (pr && txt) pr.value = (pr.value ? pr.value + ' ' : '') + txt;
          };
          // Record 32h: browser speech needs the internet (airplane mode ->
          // 'network' error). Fall back to recording a clip and transcribing
          // it ON the phone server (Vosk Arabic, fully offline).
          rec.onerror = async (ev) => {
            const err = (ev && ev.error) || '';
            if (err !== 'network') return;
            try {
              zToast('✈️ مفيش إنترنت — هسجّل وأفرّغ على الجهاز… اتكلم (٨ ثوانٍ)');
              const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
              const mr = new MediaRecorder(stream);
              const chunks = [];
              mr.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
              const stopped = new Promise((r) => { mr.onstop = r; });
              mr.start();
              setTimeout(() => { try { mr.stop(); } catch (_) {} }, 8000);
              await stopped;
              stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
              const blob = new Blob(chunks, { type: mr.mimeType || 'audio/webm' });
              const buf = new Uint8Array(await blob.arrayBuffer());
              let bin = '';
              for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
              const resp = await fetch('/api/stt/offline', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ audio_b64: btoa(bin), ext: (blob.type.includes('ogg') ? '.ogg' : '.webm') }),
              });
              const d = await resp.json().catch(() => ({}));
              const pr = zEl('prompt');
              if (d && d.text && pr) { pr.value = (pr.value ? pr.value + ' ' : '') + d.text; zToast('✔️ اتفرّغ على الجهاز'); }
              else zToast('التفريغ المحلي مش جاهز بعد — ' + ((d && d.status && d.status.hint) || 'جرّب بعد توصيل الإنترنت'));
            } catch (_) { zToast('تعذّر التسجيل المحلي.'); }
          };
          rec.start();
          zToast('🎙️ اتكلم دلوقتي...');
        };
      }

      // Live Voice Conversation Overlay (v2.4.4 FIXED: uses real POST /chat, interim captions, 3 orb states & real barge-in!)
      let liveRec = null;
      let liveLastSpeech = Date.now();  // record 25: 60s silence closes the live session
      let liveActive = false;
      let liveBusy = false;
      let liveChatId = ''; // Record 31: fresh conversation per open
      function setLiveOrb(mode) {
        const orb = zEl('zlive-orb');
        if (orb) {
          orb.classList.toggle('speaking', mode === 'speaking');
          orb.classList.toggle('thinking', mode === 'thinking');
        }
        // Record 31: the companion character mirrors every live step.
        try { if (mode && window.ZimilAvatar) window.ZimilAvatar.setState(mode); } catch (_) {}
        const _lov = zEl('zimil-live-overlay');
        if (_lov) { _lov.classList.toggle('zl-speaking', mode === 'speaking'); _lov.classList.toggle('zl-thinking', mode === 'thinking'); _lov.classList.toggle('zl-listening', mode === 'listening'); }
      }
      // Record 38: true barge-in state — while ZiMiL speaks, the mic stays
      // hot; the owner's first words stop him instantly (echo of his own
      // voice is recognized and ignored).
      let liveSpeaking = false;
      let liveSpokenText = '';
      let pendingLiveTurn = '';
      function stopLiveSpeech() {
        liveSpeaking = false;
        try { if (window.speechSynthesis) window.speechSynthesis.cancel(); } catch (_) {}
        try { if (liveAudio) liveAudio.pause(); } catch (_) {}
        try { liveSpeechId++; } catch (_) {}
        setLiveOrb('listening');
      }
      let liveAudio = null;
      let liveSpeechId = 0;
      function liveSpeechDone() {
        liveSpeaking = false;
        setLiveOrb('listening');
        if (liveActive) zEl('zlive-status').textContent = 'سامعك — اتكلم...';
      }
      function liveSpeechStarted() {
        liveSpeaking = true;
        setLiveOrb('speaking');
        zEl('zlive-status').textContent = 'بيتكلم — قاطعني في أي وقت وهسمعك!';
      }
      function _isOwnEcho(heard) {
        const h = String(heard || '').trim();
        if (!h || !liveSpokenText) return false;
        const norm = (s) => s.replace(/\s+/g, ' ').trim();
        const hn = norm(h).slice(0, 24);
        return hn.length >= 6 && norm(liveSpokenText).includes(hn);
      }
      // Browsers cut long utterances, so the fallback speaks sentence by sentence.
      function speakInSentences(text, id) {
        if (!window.speechSynthesis) { liveSpeechDone(); return; }
        const parts = text.match(/[^.!?؟\n]{1,180}[.!?؟\n]*/g) || [text];
        const lang = /[\u0600-\u06FF]/.test(text) ? 'ar-EG' : 'en-US';
        parts.forEach((part, i) => {
          const u = new SpeechSynthesisUtterance(part);
          u.lang = lang;
          u.onstart = liveSpeechStarted;
          if (i === parts.length - 1) u.onend = u.onerror = () => { if (id === liveSpeechId) liveSpeechDone(); };
          window.speechSynthesis.speak(u);
        });
      }
      // Same server voice as the chat; the browser voice is only the fallback.
      async function speakLiveReply(replyTxt) {
        if (!liveActive) { liveSpeechDone(); return; }
        liveSpokenText = String(replyTxt || '');
        const id = ++liveSpeechId;
        try {
          const res = await fetch('/api/tts', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text: replyTxt.slice(0, 900) }),
          });
          if (!res.ok) throw new Error('tts ' + res.status);
          const url = URL.createObjectURL(await res.blob());
          if (id !== liveSpeechId) return URL.revokeObjectURL(url);
          liveAudio = new Audio(url);
          liveAudio.onended = () => { URL.revokeObjectURL(url); if (id === liveSpeechId) liveSpeechDone(); };
          liveSpeechStarted();
          await liveAudio.play();
        } catch (_) {
          if (id === liveSpeechId) speakInSentences(replyTxt, id);
        }
      }
      async function sendLiveTurn(said) {
        if (!said) return;
        // Record 38: never drop the user's words — if a turn is still being
        // produced, queue the latest one and run it right after.
        if (liveBusy) { pendingLiveTurn = said; stopLiveSpeech(); return; }
        // Owner-mode switch inside the live voice conversation (the owner record 12):
        // hear «وضع المالك», ask for the secret word (voice or typed), open the gate.
        const _saidNorm = String(said).replace(/[ً-ٰٟ]/g, '').replace(/ـ/g, '').replace(/[إأآ]/g, 'ا');
        const _isOwnerOff = _saidNorm.includes('وضع مستخدم') || _saidNorm.includes('الغاء وضع المالك');
        const _isOwnerReset = _saidNorm.includes('اعاده تعيين') && (_saidNorm.includes('وضع المالك') || _saidNorm.includes('وضع مالك') || _saidNorm.includes('وضع دووز') || _saidNorm.includes('وضع دوز') || _saidNorm.includes('fahdooooz'));
        const _isGuestOff = _saidNorm.includes('الغاء وضع الضيف') || _saidNorm.includes('خرج من وضع الضيف') || _saidNorm.includes('رجعني من وضع الضيف');
        // Record 18: dictated scopes («تلفوني هيكون مع صاحبي وخليه يقدر
        // يستخدم المحادثة والذاكرة بس») — mini-mirror of the server parser.
        const _gsFound = new Set();
        let _gsRest = ' ' + _saidNorm + ' ';
        for (const k of ['محادثة صوتية', 'محادثه صوتيه', 'صوت مباشر', 'مكالمة صوتية']) {
          if (_gsRest.includes(k)) { _gsFound.add('voice'); _gsRest = _gsRest.split(k).join(' '); }
        }
        const _gsMap = {
          chat: ['محادثة', 'محادثه', 'الشات', 'دردشة', 'دردشه'],
          memory: ['الذاكرة', 'الذاكره', 'الدروس'],
          tools: ['الأدوات', 'الادوات', 'ادوات', 'مركز التحكم'],
          pages: ['الصفحات', 'المواقع', 'الروابط'],
        };
        for (const [sc, kws] of Object.entries(_gsMap)) {
          for (const k of kws) { if (_gsRest.includes(k)) { _gsFound.add(sc); break; } }
        }
        const _gscopes = ['chat', 'voice', 'memory', 'tools', 'pages'].filter((s) => _gsFound.has(s));
        const _lentMark = ['هيكون مع', 'هيكون عند', 'هسيب', 'مع حد', 'مع صاحبي', 'عند صاحبي', 'لصاحبي', 'تليفوني هيكون'].some((m) => _saidNorm.includes(m));
        const _isGuestOn = !_isGuestOff && (_saidNorm.includes('وضع الضيف') || (_lentMark && _gscopes.length > 0));
        if (_isGuestOn || _isGuestOff) {
          const _gmode = _isGuestOff ? 'off' : 'on';
          const _gNames = { chat: 'المحادثة', voice: 'الصوت المباشر', memory: 'الذاكرة والدروس', tools: 'الأدوات', pages: 'الصفحات' };
          const gMsg = _isGuestOff
            ? 'تمام يا زميل 🔓 فك قفل وضع الضيف محتاج تأكيد بصمتك — هفتح نافذة التأكيد دلوقتي.'
            : (_gscopes.length
              ? 'تمام يا زميل 🔒 فهمت: اللي معاه التليفون هيقدر يستخدم بس ' + _gscopes.map((s) => _gNames[s] || s).join('، ') + ' — وأي حاجة تانية ممنوعة. هفتح إعدادات وضع الضيف وأحدّدها لك — أكّد ببصمتك وهيشتغل على طول.'
              : 'تمام يا زميل 🔒 وضع الضيف بيتفعّل من إعدادات المالك: حدّد الأماكن المسموحة وفعّله ببصمتك — هفتحها لك دلوقتي.');
          _zliveAppend('ZiMiL', gMsg);
          zEl('zlive-status').textContent = gMsg;
          speakLiveReply(gMsg);
          liveActive = false;
          try { if (liveRec) liveRec.stop(); } catch (_) {}
          setTimeout(() => {
            try { liveOv.classList.remove('open'); } catch (_) {}
            window.dispatchEvent(new CustomEvent('zimil:guest-mode', { detail: { mode: _gmode, scopes: _gscopes } }));
          }, 700);
          return;
        }
        const _isOwnerOn = !_isOwnerOff && !_isOwnerReset && (_saidNorm.includes('وضع المالك') || _saidNorm.includes('وضع مالك') || _saidNorm.includes('وضع دووز') || _saidNorm.includes('وضع دوز') || _saidNorm.includes('fahdooooz go'));
        if (_isOwnerReset) {
          const resetMsg = 'تمام يا زميل ♻️ إعادة تعيين وضع المالك ورا بعض: الكاميرا والصوت الأول مع بعض، وبعدين كود الإيميل، وبعدين التنفيذ — هفتح خانة إعادة التعيين دلوقتي.';
          _zliveAppend('ZiMiL', resetMsg);
          zEl('zlive-status').textContent = resetMsg;
          speakLiveReply(resetMsg);
          liveActive = false;
          try { if (liveRec) liveRec.stop(); } catch (_) {}
          setTimeout(() => {
            try { liveOv.classList.remove('open'); } catch (_) {}
            const m = document.getElementById('modal-auth'); if (m) m.classList.add('open');
            const ov = document.getElementById('overlay'); if (ov) ov.classList.add('open');
            const rb = document.getElementById('owner-reset-btn'); if (rb) rb.scrollIntoView({ behavior: 'smooth', block: 'center' });
            window.dispatchEvent(new CustomEvent('zimil:owner-reset'));
          }, 700);
          return;
        }
        if (_isOwnerOn) {
          const askMsg = 'تمام يا زميل 👑 علشان أشغّل وضع المالك: اكتب كلمة التعرف كتابةً، والكاميرا والمايك بيفتحوا مع بعض — بص وقول أي حاجة بصوتك، وهأكد الاتنين مع بعض — هفتحهالك دلوقتي.';
          _zliveAppend('ZiMiL', askMsg);
          zEl('zlive-status').textContent = askMsg;
          speakLiveReply(askMsg);
          liveActive = false;
          try { if (liveRec) liveRec.stop(); } catch (_) {}
          setTimeout(() => {
            try { liveOv.classList.remove('open'); } catch (_) {}
            const m = document.getElementById('modal-auth'); if (m) m.classList.add('open');
            const ov = document.getElementById('overlay'); if (ov) ov.classList.add('open');
            const ph = document.getElementById('owner-phrase-card'); if (ph) ph.style.display = '';
            const bc = document.getElementById('owner-cam-btn'); if (bc) bc.click();
            const inp = document.getElementById('auth-phrase-input'); if (inp) inp.focus();
          }, 700);
          return;
        }
        if (_isOwnerOff) {
          const offMsg = 'تمام يا زميل 👤 رجعنا لوضع المستخدم — صلاحيات المالك مقفولة دلوقتي.';
          _zliveAppend('ZiMiL', offMsg);
          zEl('zlive-status').textContent = offMsg;
          speakLiveReply(offMsg);
          return;
        }
        liveBusy = true;
        stopLiveSpeech();
        localStorage.setItem('zimil_live_last_ctx', said);
        _zliveAppend('أنت', said);
        zEl('zlive-status').textContent = '🧠 بفكّر وبحلّل طلبك… (خطواتي بتظهر لايف 👇)';
        setLiveOrb('thinking');
        try {
          const reqBody = {
            prompt: said,
            chat_id: liveChatId || ((typeof state !== 'undefined' && state.activeChatId) ? state.activeChatId : undefined),
          };
          const liveFrame = (typeof grabLiveVideoFrame === 'function' ? grabLiveVideoFrame() : '') || (typeof liveVisionDataUrl !== 'undefined' ? liveVisionDataUrl : '');
          if (liveFrame) {
            reqBody.images = [{ mime_type: 'image/jpeg', data: liveFrame.split(',')[1] || '' }];
            liveVisionDataUrl = '';
            const pv = zEl('zlive-preview');
            if (pv) { pv.src = liveFrame; pv.style.display = 'block'; }
          }
          const resp = await fetch('/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(reqBody),
          });
          const r = await resp.json();
          if (!resp.ok || r.error) {
            throw new Error(r.error || ('HTTP ' + resp.status));
          }
          const raw = String(r.reply || '').trim();
          const replyTxt = raw
            ? raw.replace(/```[\s\S]*?```/g, ' كتبتلك الكود في المحادثة. ').replace(/[#*`_]/g, '').slice(0, 500)
            : 'وصلني كلامك لكن مفيش نص رجع من النموذج — جرّب تعيد السؤال أو غيّر النموذج من القائمة.';
          zEl('zlive-status').textContent = '🔍 راجعت الذاكرة والمصادر — بردّ دلوقتي 🎙️';
          _zliveAppend('ZiMiL', replyTxt);
          speakLiveReply(replyTxt);
        } catch (err) {
          setLiveOrb('listening');
          zEl('zlive-status').textContent = 'تعذر الاتصال (' + String(err.message || '').slice(0, 60) + ') — اضغط «استكمال من نفس المكان».';
        } finally {
          liveBusy = false;
          if (pendingLiveTurn) {
            const _p = pendingLiveTurn; pendingLiveTurn = '';
            setTimeout(() => sendLiveTurn(_p), 60);
          }
        }
      }
      // Record 42 (owner): every word of the live voice conversation stays
      // WRITTEN — lines rise gradually and fade gradually; scrolling back
      // up (reading mode) stops the fade so anything can be re-read. The
      // transcript is erased ONLY when a brand-new live conversation starts.
      let _zlivePinned = true;
      function _zliveRestyle() {
        const b = zEl('zlive-transcript'); if (!b) return;
        const lines = b.querySelectorAll('.zlive-line:not(.zlive-interim)');
        lines.forEach((el, i) => {
          const fromEnd = lines.length - 1 - i;
          el.style.opacity = _zlivePinned ? String(Math.max(0.45, 1 - fromEnd * 0.16)) : '1';
        });
      }
      function _zliveScrollState() {
        const b = zEl('zlive-transcript'); if (!b) return;
        _zlivePinned = (b.scrollHeight - b.scrollTop - b.clientHeight) < 48;
        b.classList.toggle('zlive-reading', !_zlivePinned);
        _zliveRestyle();
      }
      function _zliveAppend(who, text) {
        const b = zEl('zlive-transcript'); if (!b) return;
        const wasPinned = _zlivePinned;
        const div = document.createElement('div');
        div.className = 'zlive-line ' + (who === 'أنت' ? 'zlive-me' : 'zlive-bot');
        div.textContent = who + ': ' + text;
        const interimEl = b.querySelector('.zlive-interim');
        if (interimEl) b.insertBefore(div, interimEl); else b.appendChild(div);
        if (who === 'أنت' && interimEl) interimEl.remove();
        _zliveRestyle();
        if (wasPinned) b.scrollTop = b.scrollHeight;
      }
      function _zliveInterim(text) {
        const b = zEl('zlive-transcript'); if (!b) return;
        let el = b.querySelector('.zlive-interim');
        if (!el) {
          el = document.createElement('div');
          el.className = 'zlive-line zlive-me zlive-interim';
          b.appendChild(el);
        }
        el.textContent = 'بيسمعك: ' + text;
        if (_zlivePinned) b.scrollTop = b.scrollHeight;
      }
      function _zliveClear() {
        const b = zEl('zlive-transcript'); if (!b) return;
        b.innerHTML = '';
        _zlivePinned = true;
        b.classList.remove('zlive-reading');
      }
      try {
        const _tb0 = zEl('zlive-transcript');
        if (_tb0 && !_tb0.dataset.zscroll) {
          _tb0.dataset.zscroll = '1';
          _tb0.addEventListener('scroll', _zliveScrollState, { passive: true });
        }
      } catch (_) {}
      // Record 42 (owner): tapping the minimized ball opens ZiMiL's own
      // shortcut sheet — live voice (same session), screen-share, camera —
      // usable right there WITHOUT entering the app; 🎙️ returns to the
      // same live conversation full-screen.
      function _zliveQuickSheet(orbEl) {
        let sheet = document.getElementById('nv-quick');
        const btnStyle = 'min-height:46px;border-radius:999px;border:1px solid rgba(125,211,252,.4);background:rgba(14,116,233,.14);color:#e0f2fe;font-weight:600;padding:8px 14px;cursor:pointer;';
        if (!sheet) {
          sheet = document.createElement('div');
          sheet.id = 'nv-quick';
          sheet.style.cssText = 'position:fixed;z-index:10003;display:flex;flex-direction:column;gap:8px;background:linear-gradient(180deg,#0b2239,#04101f);border:1px solid rgba(125,211,252,.45);border-radius:18px;padding:12px;box-shadow:0 18px 50px rgba(0,0,0,.5);width:min(86vw,250px);';
          sheet.innerHTML =
            '<div style="font-weight:700;color:#bae6fd;font-size:.9rem;">🎈 زميل معاك لايف — اختار خدمة:</div>' +
            '<button type="button" id="nvq-live" style="' + btnStyle + '">🎙️ المحادثة الصوتية المباشرة</button>' +
            '<button type="button" id="nvq-screen" style="' + btnStyle + '">🖥️ مشاركة الشاشة</button>' +
            '<button type="button" id="nvq-cam" style="' + btnStyle + '">🎥 الكاميرا</button>' +
            '<button type="button" id="nvq-close" style="' + btnStyle + 'opacity:.8;">✕ إغلاق</button>';
          document.body.appendChild(sheet);
        }
        const hide = () => { sheet.style.display = 'none'; };
        const r = orbEl.getBoundingClientRect();
        sheet.style.display = 'flex';
        const w = 250, h = 232;
        sheet.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left)) + 'px';
        sheet.style.top = (r.top > h + 18 ? r.top - h - 12 : r.bottom + 12) + 'px';
        sheet.querySelector('#nvq-close').onclick = hide;
        sheet.querySelector('#nvq-live').onclick = () => {
          hide();
          liveOv.classList.remove('zlive-min');
          liveOv.style.left = ''; liveOv.style.top = ''; liveOv.style.right = ''; liveOv.style.bottom = '';
          if (!liveActive) { liveActive = true; startLiveListen(); }
          zToast('🎙️ رجعت المحادثة الصوتية المباشرة — سامعك على طول وكلامنا مكتوب تحت زي ما هو.');
        };
        sheet.querySelector('#nvq-screen').onclick = async () => {
          hide();
          liveActive = true;
          const ok = await startLiveVideo('screen');
          zToast(ok ? '🖥️ زميل شايف شاشتك من خلال المحادثة الحية — من غير ما تدخل التطبيق. الكرة شغالة معاك.' : '⚠️ مشاركة الشاشة ما بدأتش — جرّب تاني.');
        };
        sheet.querySelector('#nvq-cam').onclick = async () => {
          hide();
          liveActive = true;
          const ok = await startLiveVideo('camera');
          zToast(ok ? '🎥 زميل شايف الكاميرا لايف — الكرة شغالة معاك بره التطبيق.' : '⚠️ الكاميرا ما فتحتش — جرّب تاني.');
        };
        setTimeout(() => {
          const _outside = (e) => {
            if (!sheet.contains(e.target) && e.target !== orbEl && !orbEl.contains(e.target)) {
              hide();
              document.removeEventListener('pointerdown', _outside, true);
            }
          };
          document.addEventListener('pointerdown', _outside, true);
        }, 60);
      }
      function startLiveListen() {
        const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!SR) {
          zEl('zlive-status').textContent = 'متصفح الويب ده مش بيدعم التعرف الصوتي المباشر — استخدم Chrome على Android أو تطبيق ZiMiL.apk.';
          return;
        }
        try { if (liveRec) liveRec.stop(); } catch (_) {}
        liveRec = new SR();
        liveRec.lang = document.documentElement.lang === 'en' ? 'en-US' : 'ar-EG';
        liveRec.continuous = true;
        liveRec.interimResults = true;
        liveRec.onresult = (ev) => {
          let interim = '';
          let finalTxt = '';
          for (let i = ev.resultIndex; i < ev.results.length; i++) {
            const t = (ev.results[i][0] && ev.results[i][0].transcript) || '';
            if (ev.results[i].isFinal) finalTxt += t + ' ';
            else interim += t;
          }
          if (interim.trim() || finalTxt.trim()) liveLastSpeech = Date.now();
          // Record 38 barge-in: the moment the owner starts talking over
          // ZiMiL's reply, ZiMiL stops and listens (his own echo is ignored).
          if (liveSpeaking && interim.trim().length >= 2 && !_isOwnEcho(interim)) {
            stopLiveSpeech();
            try { zEl('zlive-status').textContent = 'سمعتك — وقّفت كلامي، كمّل أنا بسمعك…'; } catch (_) {}
          }
          if (interim.trim()) {
            // Record 44: speech after a wake-only call cancels the
            // greeting timer — the owner is continuing his sentence.
            if (typeof window._z44WakeSpeech === 'function') window._z44WakeSpeech();
            _zliveInterim(interim.trim());
            // Record 56 (owner STRICT voice-speed rule): while he is
            // STILL speaking, ZiMiL classifies the partial intent and
            // warms the answer caches — so the reply lands the moment
            // he stops, not after a fresh analysis starts.
            clearTimeout(window._z56PrimerTimer);
            window._z56PrimerTimer = setTimeout(async () => {
              try {
                const _r56 = await (await fetch('/api/voice/primer', {method: 'POST', headers: {'Content-Type': 'application/json'},
                  body: JSON.stringify({text: interim.trim()})})).json();
                if (_r56 && _r56.predicted_ar) _zliveInterim(interim.trim() + '  ⚡' + _r56.predicted_ar);
              } catch (_) {}
            }, 900);
          }
          if (finalTxt.trim()) {
            // Record 44 (owner flow): «بقولك يا زميل» ALONE then silence →
            // ZiMiL waits, notices the silence and answers «تحت أمرك يا
            // دووز…»; wake + a following command → the command is taken
            // whole once he finishes speaking.
            const _said44 = finalTxt.trim();
            const _norm44 = _said44.replace(/[ً-ٰٟ]/g, '').replace(/ـ/g, '').replace(/[إأآ]/g, 'ا').replace(/ة/g, 'ه').replace(/[.,!?؟،:؛]/g, ' ');
            const _wakeRe44 = /^\s*(بقول\s*ل?ك\s+يا\s*زميل)(?=\s|$)/;
            const _wakeOnly44 = _wakeRe44.test(_norm44) && _norm44.replace(_wakeRe44, ' ').trim().length < 2;
            if (_wakeOnly44 && typeof window._z44WakeOnly === 'function') {
              window._z44WakeOnly(_said44);
            } else if (typeof window._z44WakeCommand === 'function' && window._z44WakeCommand(_said44)) {
              // consumed as the awaited command after a wake-only call
            } else {
              sendLiveTurn(_said44);
            }
          }
        };
        liveRec.onerror = (ev) => {
          if (ev.error === 'not-allowed') {
            liveActive = false;
            zEl('zlive-status').textContent = 'لازم تسمح بإذن الميكروفون من إعدادات المتصفح أولاً.';
          }
        };
        liveRec.onend = () => {
          if (!liveActive) return;
          if (Date.now() - liveLastSpeech > 60000) {
            liveActive = false;
            try { zEl('zlive-status').textContent = 'سكتّ دقيقة كاملة — قفلت المحادثة. ناديني تاني بـ«بقولك يا زميل».'; } catch (_) {}
            try { if (liveOv) liveOv.classList.remove('open'); } catch (_) {}
            return;
          }
          setTimeout(() => { try { liveRec.start(); } catch (_) {} }, 180);
        };
        setLiveOrb('listening');
        liveLastSpeech = Date.now();
        zEl('zlive-status').textContent = 'سامعك — اتكلم الآن...';
        try { liveRec.start(); } catch (_) {}
      }
      // TRUE Gemini Live-style continuous Camera/Screen VIDEO stream + auto-frame sampling + 3.5s auto-watch!
      let liveVisionDataUrl = '';
      let liveStream = null;
      let liveFacing = 'environment';
      let liveAutoTimer = null;
      let liveKind = '';

      function grabLiveVideoFrame() {
        const vid = zEl('zlive-video');
        if (!vid || !liveStream || vid.readyState < 2 || !vid.videoWidth) return '';
        const canvas = document.createElement('canvas');
        const scale = Math.min(1, 640 / Math.max(1, vid.videoWidth));
        canvas.width = Math.max(1, Math.round(vid.videoWidth * scale));
        canvas.height = Math.max(1, Math.round(vid.videoHeight * scale));
        canvas.getContext('2d').drawImage(vid, 0, 0, canvas.width, canvas.height);
        return canvas.toDataURL('image/jpeg', 0.72);
      }

      function stopLiveVideo() {
        if (liveAutoTimer) { clearInterval(liveAutoTimer); liveAutoTimer = null; }
        if (liveStream) { try { liveStream.getTracks().forEach((tr) => tr.stop()); } catch (_) {} liveStream = null; }
        liveKind = '';
        const vid = zEl('zlive-video');
        if (vid) { vid.srcObject = null; vid.style.display = 'none'; }
        ['zlive-live-badge', 'zlive-flip-btn', 'zlive-auto-btn', 'zlive-vid-stop', 'zlive-control-btn', 'zlive-control-gate'].forEach((id) => {
          const el = zEl(id); if (el) el.style.display = 'none';
        });
      }

      async function startLiveVideo(kind) {
        stopLiveVideo();
        try {
          let stream;
          if (kind === 'screen') {
            if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
              zToast('مشاركة الشاشة مدعومة على متصفح الكمبيوتر/Chrome الحديث — على الموبايل استخدم «كاميرا فيديو».');
              return '';
            }
            stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
          } else {
            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
              zToast('الكاميرا غير متاحة في هذا المتصفح.');
              return '';
            }
            stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: liveFacing }, audio: false });
          }
          liveStream = stream;
          liveKind = kind;
          const vid = zEl('zlive-video');
          if (vid) { vid.srcObject = stream; vid.style.display = 'block'; await vid.play().catch(() => {}); }
          stream.getVideoTracks()[0]?.addEventListener('ended', stopLiveVideo);
          if (zEl('zlive-live-badge')) {
            zEl('zlive-live-badge').textContent = kind === 'screen' ? '🖥️ يرى شاشتك مباشرة مع الصوت!' : '🟢 يرى الكاميرا فيديو مباشرة مع الصوت!';
            zEl('zlive-live-badge').style.display = 'inline-block';
          }
          if (zEl('zlive-flip-btn')) zEl('zlive-flip-btn').style.display = kind === 'camera' ? 'inline-block' : 'none';
          // Record 38: the phone-control button appears WITH screen sharing.
          if (zEl('zlive-control-btn')) zEl('zlive-control-btn').style.display = kind === 'screen' ? 'inline-block' : 'none';
          if (zEl('zlive-auto-btn')) zEl('zlive-auto-btn').style.display = 'inline-block';
          if (zEl('zlive-vid-stop')) zEl('zlive-vid-stop').style.display = 'inline-block';
          zEl('zlive-status').textContent = 'تحرك براحتك واسألني بصوتك «إيه ده؟» — هبعت الإطار الحي تلقائياً مع كل سؤال!';
          return 'ok';
        } catch (err) {
          zToast('تعذر فتح ' + (kind === 'screen' ? 'الشاشة' : 'الكاميرا') + ': ' + String(err.message || '').slice(0, 60));
          return '';
        }
      }

      if (zEl('zlive-cam-btn')) zEl('zlive-cam-btn').onclick = () => startLiveVideo('camera');
      if (zEl('zlive-flip-btn')) zEl('zlive-flip-btn').onclick = () => { liveFacing = liveFacing === 'environment' ? 'user' : 'environment'; startLiveVideo('camera'); };
      if (zEl('zlive-screen-btn')) zEl('zlive-screen-btn').onclick = () => startLiveVideo('screen');
      // Record 38: phone-control gate — full device control (tap/type/open
      // apps by voice) runs ONLY inside the Android app (accessibility
      // service); from the browser we show the honest gate + download button.
      if (zEl('zlive-control-btn')) zEl('zlive-control-btn').onclick = () => {
        const gate = zEl('zlive-control-gate');
        const nativeCtl = (window.ZimilDevice && window.ZimilDevice.control) || null;
        if (nativeCtl) {
          try {
            const r = nativeCtl('enable');
            zEl('zlive-status').textContent = '🎛️ طلبت تفعيل خدمة التحكم في الهاتف من التطبيق… ' + (r && r.message ? r.message : '');
            if (gate) gate.style.display = 'none';
          } catch (e) {
            if (gate) gate.style.display = 'block';
          }
          return;
        }
        if (gate) gate.style.display = 'block';
        zEl('zlive-status').textContent = '🎛️ التحكم الكامل في الهاتف محتاج تطبيق ZiMiL — نزّله من الزر اللي ظهر فوق وفعّل خدمة التحكم منه.';
      };
      // Record 38: floating-bubble minimize (tap orb to expand again).
      if (zEl('zlive-min-btn')) zEl('zlive-min-btn').onclick = () => {
        if (liveOv) {
          liveOv.classList.add('zlive-min');
          liveOv.style.left = ''; liveOv.style.top = ''; liveOv.style.right = ''; liveOv.style.bottom = '';
        }
        zToast('🫧 زميل اتصغّر لكرة عائمة (المحادثة شغالة معاك) — اسحبها لأي مكان، ودوسة واحدة عليها تفتح اختصاراته: محادثة مباشرة / شاشة / كاميرا.');
      };
      if (zEl('zlive-orb')) zEl('zlive-orb').onclick = () => {
        const _orbEl = zEl('zlive-orb');
        if (_orbEl && _orbEl.dataset.justDragged) return; // drag, not a tap
        // Record 42 (owner): a tap on the minimized ball shows ZiMiL's own
        // shortcut sheet (live voice / screen-share / camera) — no need to
        // enter the app; 🎙️ there returns to the SAME live conversation.
        if (liveOv && liveOv.classList.contains('zlive-min')) {
          _zliveQuickSheet(_orbEl);
        }
      };
      // Record 41 (owner): the minimized live ball can be DRAGGED anywhere;
      // a tap (no drag) expands back into the same live conversation.
      if (liveOv && zEl('zlive-orb')) {
        const _orb = zEl('zlive-orb');
        let _drag = null, _moved = false;
        _orb.addEventListener('pointerdown', (e) => {
          if (!liveOv.classList.contains('zlive-min')) return;
          _drag = { x: e.clientX, y: e.clientY, l: liveOv.offsetLeft, t: liveOv.offsetTop };
          _moved = false;
          try { _orb.setPointerCapture(e.pointerId); } catch (_) {}
        });
        _orb.addEventListener('pointermove', (e) => {
          if (!_drag) return;
          const dx = e.clientX - _drag.x, dy = e.clientY - _drag.y;
          if (Math.hypot(dx, dy) > 7) _moved = true;
          if (_moved) {
            liveOv.style.right = 'auto'; liveOv.style.bottom = 'auto';
            liveOv.style.left = Math.max(0, Math.min(innerWidth - 86, _drag.l + dx)) + 'px';
            liveOv.style.top = Math.max(0, Math.min(innerHeight - 86, _drag.t + dy)) + 'px';
          }
        });
        _orb.addEventListener('pointerup', () => {
          if (_moved) { _orb.dataset.justDragged = '1'; setTimeout(() => { delete _orb.dataset.justDragged; }, 80); }
          _drag = null; _moved = false;
        });
      }
      // Record 32f: floating-bubble bridge — the Android bubble queues an action
      // on the local server (/api/bubble/action); the owner UI consumes it here
      // and opens the matching live mode (voice / camera / screen).
      window.zimilBubbleLive = (kind) => {
        try {
          liveOv.classList.remove('zlive-min'); liveOv.classList.add('open');
          if (kind === 'camera') startLiveVideo('camera');
          else if (kind === 'screen') startLiveVideo('screen');
          else startLiveListen();
        } catch (_) {}
      };
      const zimilConsumeBubble = async () => {
        try {
          if (document.body.classList.contains('is-regular-user')) return;
          const rr = await fetch('/api/bubble/pending');
          const dd = await rr.json();
          if (dd && dd.ok && dd.action && window.zimilBubbleLive) window.zimilBubbleLive(dd.action);
        } catch (_) {}
      };
      zimilConsumeBubble();
      // Record 32g: one tap grants the microphone so the APK wake service
      // («بقولك يا زميل») is allowed to listen; the toggle itself lives on the
      // floating bubble panel.
      const _wakeBtn = zEl('zimil-wake-enable');
      if (_wakeBtn) {
        _wakeBtn.onclick = async () => {
          try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            stream.getTracks().forEach((tr) => tr.stop());
            _wakeBtn.textContent = '✅ الميكروفون متفعل — شغّل «الاستماع لندائي» من الكرة';
            zToast('🎙️ الميكروفون جاهز — افتح الكرة العائمة وشغّل الاستماع لندائي');
          } catch (_) {
            zToast('⚠️ الميكروفون محتاج إذنك من المتصفح الأول');
          }
        };
      }
      document.addEventListener('visibilitychange', () => { if (!document.hidden) zimilConsumeBubble(); });
      if (zEl('zlive-vid-stop')) zEl('zlive-vid-stop').onclick = stopLiveVideo;
      if (zEl('zlive-auto-btn')) zEl('zlive-auto-btn').onclick = () => {
        if (liveAutoTimer) {
          clearInterval(liveAutoTimer); liveAutoTimer = null;
          zEl('zlive-auto-btn').textContent = '⏱ وصف تلقائي';
          return;
        }
        zEl('zlive-auto-btn').textContent = '⏸ إيقاف التلقائي';
        liveAutoTimer = setInterval(() => {
          if (liveActive && liveStream && !liveBusy) {
            sendLiveTurn('باختصار شديد: إيه أهم حاجة شايفها قدّامك في اللقطة الحالية؟');
          }
        }, 3800);
      };
      if (zEl('btn-vision-quick')) zEl('btn-vision-quick').onclick = async () => {
        liveActive = true;
        liveOv.classList.remove('zlive-min'); liveOv.classList.add('open');
        const ok = await startLiveVideo('camera');
        if (ok) startLiveListen();
      };
      if (zEl('zlive-type-send')) zEl('zlive-type-send').onclick = () => {
        const t = (zEl('zlive-type-in')?.value || '').trim();
        if (!t) return;
        zEl('zlive-type-in').value = '';
        sendLiveTurn(t);
      };

      if (zEl('btn-live-voice-open')) zEl('btn-live-voice-open').onclick = () => {
        liveActive = true; liveOv.classList.remove('zlive-min'); liveOv.classList.add('open');
        // Record 31: every open starts a FRESH clean live conversation.
        liveChatId = 'live-' + Date.now();
        try { localStorage.setItem('zimil_live_last_ctx', ''); } catch (_) {}
        // Record 42: a NEW live conversation is the ONLY moment the written
        // transcript is erased — start clean, keep everything after that.
        try { _zliveClear(); _zliveAppend('ZiMiL', '🎙️ محادثة لايف جديدة ونظيفة — سامعك دلوقتي، اسألني بصوتك وهرد فوراً.'); } catch (_) {}
        const _lst = zEl('zlive-status'); if (_lst) _lst.textContent = '🎧 سمع ← 🧠 فكّر ← 🔍 بحث ← 🎙️ رد — كل خطوة بتظهر هنا لايف';
        setLiveOrb('listening');
        const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
        const fb = zEl('zlive-fallback-row');
        if (fb) fb.style.display = SR ? 'none' : 'flex';
        startLiveListen();
      };
      // Hands-free wake: only «بقولك يا زميل» or «بقولك يا زميل» opens the live session
      // (browser SpeechRecognition — Chrome/Edge on Android; needs mic grant).
      let wakeRec = null;
      let wakeOn = false;
      function syncWakeBtns() {
        // Record 41 (owner correction): summoning needs NO button at all —
        // wake listening starts automatically (after the one-time browser
        // mic grant; see auto-start below). The toolbar «كلمني» button now
        // opens the live voice conversation directly. Only the in-session
        // re-listen button label reflects wake state.
        const b = zEl('zlive-wake-btn');
        if (b) b.textContent = wakeOn ? '👂 بسمعك… قول «بقولك يا زميل»' : '👂 شغّل الاستيقاظ «بقولك يا زميل»';
      }
      function stopWakeWord() {
        wakeOn = false;
        try { localStorage.setItem('zimil_wake_on', '0'); } catch (_) {}
        try { if (wakeRec) wakeRec.stop(); } catch (_) {}
        wakeRec = null;
        syncWakeBtns();
      }
      async function blobToWavB64(blob) {
        const _buf = await blob.arrayBuffer();
        const _Ctx = window.AudioContext || window.webkitAudioContext;
        const _actx = new _Ctx();
        try {
          const audio = await _actx.decodeAudioData(_buf.slice(0));
          const ch = audio.getChannelData(0);
          const sr = audio.sampleRate;
          const bytes = new Uint8Array(44 + ch.length * 2);
          const dv = new DataView(bytes.buffer);
          const wstr = (o, t) => { for (let i = 0; i < t.length; i++) dv.setUint8(o + i, t.charCodeAt(i)); };
          wstr(0, 'RIFF'); dv.setUint32(4, 36 + ch.length * 2, true); wstr(8, 'WAVEfmt ');
          dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
          dv.setUint32(24, sr, true); dv.setUint32(28, sr * 2, true); dv.setUint16(32, 2, true);
          dv.setUint16(34, 16, true); wstr(36, 'data'); dv.setUint32(40, ch.length * 2, true);
          for (let i = 0; i < ch.length; i++) {
            const v = Math.max(-1, Math.min(1, ch[i]));
            dv.setInt16(44 + i * 2, v < 0 ? v * 0x8000 : v * 0x7fff, true);
          }
          let bin = '';
          for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
          return btoa(bin);
        } finally { try { _actx.close(); } catch (_) {} }
      }
      async function wakeVoiceGate() {
        // «بصوتي بس» (the owner): after the wake phrase, record a short sample and
        // verify the enrolled voiceprint server-side before opening the live
        // session. No voiceprint enrolled (or any failure) -> text wake wins.
        let proceed = true;
        let voiceNote = 'سمعتك ✅ اتكلم…';
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          const mr = new MediaRecorder(stream);
          const parts = [];
          mr.ondataavailable = (e) => { if (e.data && e.data.size) parts.push(e.data); };
          const stopped = new Promise((res) => { mr.onstop = res; });
          mr.start();
          try { zEl('zlive-status').textContent = 'سمعت النداء… بتأكد من صوتك 🎙️'; } catch (_) {}
          await new Promise((r) => setTimeout(r, 1700));
          mr.stop();
          stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
          await stopped;
          const wav_b64 = await blobToWavB64(new Blob(parts));
          const resp = await fetch('/api/voice/verify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ wav_b64 }) });
          const d = await resp.json();
          if (d && d.enrolled && d.lock_enabled && !d.matched) {
            proceed = false;
          } else if (d && d.enrolled && d.matched) {
            voiceNote = 'صوتك متطابق ✅ اتكلم…';
          }
        } catch (_) { proceed = true; }
        if (proceed) {
          liveActive = true;
          liveOv.classList.remove('zlive-min'); liveOv.classList.add('open');
          try { zEl('zlive-status').textContent = voiceNote; } catch (_) {}
          startLiveListen();
        } else {
          try { zEl('zlive-status').textContent = 'سمعت حد غير صاحب الصوت — فضلت ساكت حفاظاً على الخصوصية.'; } catch (_) {}
          startWakeWord();
        }
      }
      function startWakeWord() {
        const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!SR) {
          try { zEl('zlive-status').textContent = 'كلمة الاستيقاظ محتاجة متصفح فيه تعرف صوتي (Chrome أو Edge على أندرويد).'; } catch (_) {}
          return;
        }
        wakeOn = true;
        try { localStorage.setItem('zimil_wake_on', '1'); } catch (_) {}
        wakeRec = new SR();
        wakeRec.lang = 'ar-EG';
        wakeRec.continuous = true;
        wakeRec.interimResults = false;
        wakeRec.maxAlternatives = 1;
        wakeRec.onresult = (e) => {
          let tt = '';
          for (let i = (e.resultIndex || 0); i < e.results.length; i++) { tt += ' ' + e.results[i][0].transcript; }
          const n = String(tt).replace(/[ً-ٰٟ]/g, '').replace(/ـ/g, '').replace(/[إأآ]/g, 'ا').replace(/ة/g, 'ه');
          if (/^\s*(بقول\s*ل?ك\s+يا\s*زميل)(?=[\s.,!?؟،]|$)/.test(n)) {
            stopWakeWord();
            wakeVoiceGate();
          }
        };
        wakeRec.onend = () => { if (wakeOn && wakeRec) { try { wakeRec.start(); } catch (_) {} } };
        wakeRec.onerror = (e) => {
          const err = (e && e.error) || '';
          if (err === 'not-allowed' || err === 'service-not-allowed') {
            stopWakeWord();
            try { zEl('zlive-status').textContent = 'المايك/التعرف الصوتي مرفوض — اسمح للمتصفح بالميكروفون من إعدادات الجهاز.'; } catch (_) {}
          } else if (err === 'network') {
            try { zEl('zlive-status').textContent = 'وضع الطائرة: تعرّف المتصفح الصوتي محتاج إنترنت — استخدم زر المايك الرئيسي (بيسجل وبيفرّغ على الجهاز) أو خدمة النداء في التطبيق.'; } catch (_) {}
          }
        };
        try { wakeRec.start(); } catch (_) {}
        syncWakeBtns();
      }
      if (zEl('zlive-wake-btn')) zEl('zlive-wake-btn').onclick = () => { if (wakeOn) stopWakeWord(); else startWakeWord(); };
      // «كلمني» = open the live voice conversation right away (Record 41):
      // press once → conversation opens → just speak; minimize → draggable
      // ball → tap it to come back to the same conversation.
      if (zEl('btn-wake-word')) zEl('btn-wake-word').onclick = () => {
        const _lb = zEl('btn-live-voice-open');
        if (_lb) _lb.click();
      };
      // Record 41 (owner order): hands-free means HANDS-FREE — wake
      // listening starts automatically on page load, no button press ever
      // needed to summon ZiMiL. Browsers may still ask for the one-time
      // mic permission (or a first touch/keypress to unlock the mic);
      // after that single grant, «بقولك يا زميل» / «بقولك يا زميل» just works.
      try {
        const _autoWake = () => { if (!wakeOn) startWakeWord(); };
        _autoWake();
        window.addEventListener('pointerdown', _autoWake, { once: true });
        window.addEventListener('keydown', _autoWake, { once: true });
        document.addEventListener('visibilitychange', () => { if (!document.hidden) _autoWake(); });
      } catch (_) {}
      if (zEl('zlive-stop-talk')) zEl('zlive-stop-talk').onclick = stopLiveSpeech;
      if (zEl('zlive-resume')) zEl('zlive-resume').onclick = () => {
        const prev = localStorage.getItem('zimil_live_last_ctx') || '';
        zEl('zlive-status').textContent = prev ? ('مستكمِل من آخر نقطة: ' + prev.slice(0, 60)) : 'جاهز للاستماع...';
        if (!liveActive) { liveActive = true; }
        startLiveListen();
      };
      if (zEl('zlive-close')) zEl('zlive-close').onclick = () => {
        liveActive = false; stopLiveSpeech();
        if (typeof stopLiveVideo === 'function') stopLiveVideo();
        try { if (liveRec) liveRec.stop(); } catch (_) {}
        liveOv.classList.remove('open');
      };

      // Sleek GitHub Diff Bar Refresh
      async function refreshGhStrip() {
        const strip = zEl('zimil-gh-strip');
        if (!strip || typeof state === 'undefined' || !state.isOwner) return;
        const active = (state.chats || []).find((c) => c.id === state.activeChatId);
        const repo = active && active.github_repo ? String(active.github_repo).trim() : '';
        if (!repo) { strip.style.display = 'none'; return; }
        const branch = active.github_branch || '';
        strip.style.display = 'flex';
        zEl('zgh-repo-lbl').textContent = '🐙 ' + repo;
        zEl('zgh-branch-lbl').textContent = branch || 'main';
        // Record 50 (owner): one-tap GitHub shortcuts for this chat's repo.
        const _ghBase = 'https://github.com/' + repo;
        let _zghSc = zEl('zgh-shortcuts');
        if (!_zghSc) {
          _zghSc = document.createElement('span');
          _zghSc.id = 'zgh-shortcuts';
          _zghSc.style.cssText = 'display:flex;gap:6px;flex-wrap:wrap;align-items:center;';
          strip.appendChild(_zghSc);
        }
        _zghSc.innerHTML =
          '<a class="btn-secondary" target="_blank" rel="noopener" href="' + _ghBase + '/pulls">🔀 الـPRs</a>'
          + '<a class="btn-secondary" target="_blank" rel="noopener" href="' + _ghBase + '/releases">🚀 الإصدارات</a>'
          + '<a class="btn-secondary" target="_blank" rel="noopener" href="' + _ghBase + '/actions">🤖 الـCI</a>'
          + '<a class="btn-secondary" target="_blank" rel="noopener" href="' + _ghBase + '/commits/' + encodeURIComponent(branch || 'main') + '">📜 الكوميتات</a>'
          + '<a class="btn-secondary" target="_blank" rel="noopener" href="' + _ghBase + '/issues">🐞 المشاكل</a>'
          + '<a class="btn-secondary" target="_blank" rel="noopener" href="https://deepwiki.com/' + repo + '">📖 DeepWiki</a>'
          + '<a class="btn-secondary" target="_blank" rel="noopener" href="https://uithub.com/' + repo + '">📄 نص المشروع كله</a>'
          + '<a class="btn-secondary" target="_blank" rel="noopener" href="https://vscode.dev/github/' + repo + '">💻 VS Code ويب</a>';
        try {
          const d = await (await fetch(`/api/github/diff?repo=${encodeURIComponent(repo)}&branch=${encodeURIComponent(branch)}`)).json();
          if (!d.ok) return;
          zEl('zgh-adds').textContent = '+' + (d.additions || 0);
          zEl('zgh-dels').textContent = '-' + (d.deletions || 0);
          const prA = zEl('zgh-pr-link');
          if (prA) prA.href = d.pr_url || d.compare_url || `https://github.com/${repo}`;
          zEl('zgh-diff-btn').onclick = () => {
            zEl('zgh-diff-body').innerHTML = (d.files || []).length
              ? d.files.map((f) => `<div class="zimil-decision-item" style="flex-direction:row;justify-content:space-between;align-items:center;"><span dir="ltr" style="font-size:.73rem;overflow:hidden;text-overflow:ellipsis;">${esc(f.filename)}</span><span dir="ltr" style="font-size:.72rem;white-space:nowrap;"><span style="color:#34d399;">+${f.additions}</span> <span style="color:#fb7185;">-${f.deletions}</span></span></div>`).join('')
              : '<div class="small-muted">لا توجد تعديلات معلقة مقارنةً بالفرع الأساسي.</div>';
            diffModal.classList.add('open');
          };
        } catch (_) {}
      }
      setTimeout(refreshGhStrip, 2000);
      setInterval(refreshGhStrip, 45000);

      // Record 50 (owner): Krombo's unread reports announce themselves —
      // the toast repeats whenever the unread count changes, until seen.
      let _z50KromboSeen = null;
      async function _z50checkKrombo() {
        try {
          if (typeof state === 'undefined' || !state.isOwner) return;
          const d = await (await fetch('/api/training/weekly-reports?unread=1')).json();
          if (!d.ok) return;
          const n = d.unread_count || 0;
          const prev = _z50KromboSeen;
          _z50KromboSeen = n;
          if (n > 0 && prev !== n) {
            zToast('🕵️ عندك ' + n + ' تقرير من المفتّش كرومبو لسه ما شفتوش — افتح قسم التدريب، وبعد ما تقراه علّمه «متشاف».');
          }
        } catch (_) {}
      }
      setTimeout(_z50checkKrombo, 3500);
      setInterval(_z50checkKrombo, 120000);

      // Render any <<NEED_TOOL>>{...}<</NEED_TOOL>> inline free-tool approval cards automatically!
      function upgradeNeedToolCards() {
        const box = zEl('chat-box');
        if (!box) return;
        box.querySelectorAll('.bubble').forEach((el) => {
          const raw = el.innerHTML || '';
          if (!raw.includes('NEED_TOOL') || el.dataset.ntDone === '1') return;
          el.dataset.ntDone = '1';
          const re = /&lt;&lt;NEED_TOOL&gt;&gt;\s*(\{[\s\S]*?\})\s*&lt;&lt;\/NEED_TOOL&gt;&gt;/g;
          el.innerHTML = raw.replace(re, (_, jsonTxt) => {
            try {
              const obj = JSON.parse(jsonTxt.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&'));
              const cmd = esc(obj.command || '');
              const lnk = obj.link ? `<a href="${esc(obj.link)}" target="_blank" rel="noopener" style="font-size:.72rem;color:#339ec9;">موافقة وربط / فتح ↗</a>` : '';
              return `<div class="zimil-decision-item" style="margin:6px 0;border-color:rgba(52,211,153,.5);background:rgba(6,78,59,.22);">
                <div style="display:flex;justify-content:space-between;gap:6px;align-items:center;"><strong>🧰 طلب أداة: ${esc(obj.name || 'أداة')}</strong><span class="badge ok">${obj.free === false ? 'اختياري' : 'مجانية 100%'}</span></div>
                <div class="small-muted">${esc(obj.why || '')}</div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">${cmd ? `<code dir="ltr" style="font-size:.69rem;padding:2px 6px;border-radius:6px;background:rgba(2,6,23,.7);">${cmd}</code>` : ''}${lnk}</div>
              </div>`;
            } catch (_) { return ''; }
          });
        });
      }
      setInterval(upgradeNeedToolCards, 1800);

      // =====================================================================
      // Record 44 (owner directives): live company office, connections page
      // (same design as owner's screenshot), reply styles + language switch,
      // «بقولك يا زميل» wake-then-silence flow, and the daily exam candidates
      // that wait for the owner's approval with a full explanation first.
      // =====================================================================
      const _z44 = {
        company: null, selectedAgent: null, desks: [], canvasTimer: null,
        i18n: null, prefs: { style: 'default', lang: 'ar-EG' }, styleData: null,
        wakeTimer: null, wakePending: false,
      };
      function _z44t(key) {
        const dict = (_z44.i18n || {})[key];
        if (!dict) return key;
        return dict[_z44.prefs.lang] || dict['ar-EG'] || key;
      }
      function _z44applyLang(lang) {
        _z44.prefs.lang = (lang === 'en') ? 'en' : 'ar-EG';
        try { document.documentElement.lang = _z44.prefs.lang; } catch (_) {}
        try { document.documentElement.dir = (_z44.prefs.lang === 'en') ? 'ltr' : 'rtl'; } catch (_) {}
        document.querySelectorAll('[data-i18n]').forEach((el) => {
          const v = _z44t(el.getAttribute('data-i18n'));
          if (v && v !== el.getAttribute('data-i18n')) el.textContent = v;
        });
        const sw = zEl('btn-lang-switch');
        if (sw) sw.textContent = _z44t('lang_switch');
      }
      async function _z44loadStyle() {
        try {
          const d = await (await fetch('/api/reply-style')).json();
          if (d && d.ok && d.style) {
            _z44.styleData = d.style;
            _z44.prefs = d.style.prefs || _z44.prefs;
            _z44.i18n = d.style.i18n || null;
            _z44applyLang(_z44.prefs.lang);
            _z44renderStyleOptions();
          }
        } catch (_) {}
      }
      async function _z44saveStyle(patch) {
        try {
          const d = await (await fetch('/api/reply-style', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(patch),
          })).json();
          if (d && d.ok) {
            _z44.prefs = d.prefs || _z44.prefs;
            if (d.style) { _z44.styleData = d.style; _z44.i18n = d.style.i18n || _z44.i18n; }
            _z44applyLang(_z44.prefs.lang);
            _z44renderStyleOptions();
            zToast('🎨 اتحفظ اختيارك — زميل هيتكلم بيه على طول.');
          }
        } catch (_) { zToast('تعذّر حفظ الاختيار دلوقتي.'); }
      }
      function _z44renderStyleOptions() {
        const box = zEl('style-options');
        if (!box || !_z44.styleData) return;
        const en = _z44.prefs.lang === 'en';
        box.innerHTML = '';
        (_z44.styleData.styles || []).forEach((s) => {
          const b = document.createElement('button');
          b.type = 'button';
          b.className = 'style-opt' + (_z44.prefs.style === s.id ? ' sel' : '');
          b.innerHTML = '<span>' + esc(en ? s.label_en : s.label_ar) + '</span>' +
            (_z44.prefs.style === s.id ? '<span class="style-check">✓</span>' : '');
          b.onclick = () => _z44saveStyle({ style: s.id });
          box.appendChild(b);
        });
      }
      // -- «بقولك يا زميل» then silence (live conversation) -------------------
      window._z44WakeOnly = function (said) {
        try { _zliveAppend('user', said); } catch (_) {}
        _z44.wakePending = true;
        if (_z44.wakeTimer) clearTimeout(_z44.wakeTimer);
        try { zEl('zlive-status').textContent = '👂 سمعتك يا دووز.. هستنى تكمل كلامك.'; } catch (_) {}
        _z44.wakeTimer = setTimeout(() => {
          if (!_z44.wakePending) return;
          _z44.wakePending = false;
          const greet = 'تحت أمرك يا دووز! اؤمرني، عايزني أعملك إيه؟ أنا جاهز على طول.. شاور بس وأنا هتشقلبلك وأمشيلك على الحيطة!';
          try { _zliveAppend('zimil', greet); } catch (_) {}
          try { speakLiveReply(greet); } catch (_) {}
          try { zEl('zlive-status').textContent = 'سامعك — اؤمرني…'; } catch (_) {}
        }, 4000);
      };
      window._z44WakeSpeech = function () {
        // owner kept talking: cancel only the greeting timer, keep pending
        if (_z44.wakeTimer) { clearTimeout(_z44.wakeTimer); _z44.wakeTimer = null; }
      };
      window._z44WakeCommand = function (said) {
        if (!_z44.wakePending) return false;
        _z44.wakePending = false;
        if (_z44.wakeTimer) { clearTimeout(_z44.wakeTimer); _z44.wakeTimer = null; }
        try { sendLiveTurn(said); } catch (_) { return false; }
        return true;
      };
      // -- training candidates: explain first, approve, then solve ----------
      async function _z44refreshCandidates() {
        const box = zEl('training-candidates');
        if (!box) return;
        try {
          const d = await (await fetch('/api/training/candidates')).json();
          const list = (d && d.candidates) || [];
          if (!list.length) {
            box.innerHTML = '<div class="small-muted">لسه مفيش امتحانات في خطة النهاردة.</div>';
            return;
          }
          box.innerHTML = '';
          list.forEach((c) => {
            const card = document.createElement('div');
            card.className = 'cand-card';
            const stTxt = c.status === 'pending_approval' ? '⏳ مستني موافقتك'
              : c.status === 'approved' ? '✅ وافقت — جاهز للحل'
              : c.status === 'solved' ? ('🏁 اتحل — الدرجة ' + (c.result_score != null ? c.result_score + '%' : '—'))
              : c.status === 'rejected' ? '⛔ اترفض منك'
              : '⚠️ الحل ما كملش';
            const acts = document.createElement('div');
            acts.style.cssText = 'display:flex;gap:8px;flex-wrap:wrap;margin-top:6px;';
            if (c.status === 'pending_approval' || c.status === 'approved') {
              const okBtn = document.createElement('button');
              okBtn.type = 'button'; okBtn.className = 'btn-primary';
              okBtn.textContent = c.status === 'approved' ? '🥋 حلّه دلوقتي' : '✅ موافق — حلّه';
              okBtn.onclick = async () => {
                okBtn.disabled = true; okBtn.textContent = 'زميل بيحل في صندوقه… ⏳';
                try {
                  if (c.status !== 'approved') {
                    await (await fetch('/api/training/candidates', {
                      method: 'POST', headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({ action: 'approve', id: c.id }),
                    })).json();
                  }
                  const r = await (await fetch('/api/training/candidates', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ action: 'solve', id: c.id }),
                  })).json();
                  const rep = (r && r.report) || {};
                  const out = zEl('training-result');
                  if (out) out.textContent = rep.report_ar || 'الحل خلص.';
                  zToast('🥋 ' + (c.name || 'الامتحان') + ': ' + (rep.final_score != null ? rep.final_score + '%' : '—'));
                } catch (_) { zToast('تعذّر الحل دلوقتي — جرّب تاني.'); }
                _z44refreshCandidates();
                if (typeof window._zRefreshTrainingStatus === 'function') window._zRefreshTrainingStatus();
              };
              acts.appendChild(okBtn);
            }
            if (c.status === 'pending_approval') {
              const noBtn = document.createElement('button');
              noBtn.type = 'button'; noBtn.className = 'btn-secondary'; noBtn.textContent = '⛔ سيبه من غير حل';
              noBtn.onclick = async () => {
                try {
                  await (await fetch('/api/training/candidates', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ action: 'reject', id: c.id }),
                  })).json();
                } catch (_) {}
                _z44refreshCandidates();
              };
              acts.appendChild(noBtn);
            }
            card.innerHTML = '<strong>' + esc(c.name || c.id) + '</strong> ' +
              '<span class="badge">' + esc(stTxt) + '</span>' +
              '<div class="small-muted">' + esc(c.skill || '') + ' — ' + esc(c.note || '') + '</div>' +
              '<details><summary style="cursor:pointer;">📋 التفاصيل قبل القرار (شرح كامل)</summary>' +
              '<div class="small-muted" style="white-space:pre-wrap;line-height:1.7;">' + esc(c.explain_ar || '') + '</div></details>';
            card.appendChild(acts);
            box.appendChild(card);
          });
        } catch (_) { box.innerHTML = '<div class="small-muted">تعذّر تحميل امتحانات النهاردة دلوقتي.</div>'; }
      }
      // -- connections (owner screenshot design) ------------------------------
      async function _z44refreshConnections() {
        const box = zEl('connections-list');
        if (!box) return;
        try {
          const d = await (await fetch('/api/connections/status')).json();
          const list = (d && d.connections) || [];
          box.innerHTML = '';
          list.forEach((c) => {
            const row = document.createElement('div');
            row.className = 'conn-row';
            const left = document.createElement('div');
            left.className = 'conn-left';
            left.innerHTML = '<span class="conn-icon">' + esc(c.icon || '🔗') + '</span>' +
              '<span class="conn-name">' + esc(c.name) + '</span>' +
              (c.is_new ? '<span class="conn-new">' + esc(_z44t('new_badge')) + '</span>' : '');
            row.appendChild(left);
            const right = document.createElement('div');
            right.className = 'conn-right';
            if (c.connected) {
              const t1 = document.createElement('span');
              t1.className = 'conn-state-txt'; t1.textContent = _z44t('disconnect');
              const tg = document.createElement('button');
              tg.type = 'button'; tg.className = 'conn-toggle on'; tg.setAttribute('aria-label', c.name);
              tg.onclick = () => _z44connectIntent(c);
              right.appendChild(t1); right.appendChild(tg);
            } else {
              const b = document.createElement('button');
              b.type = 'button'; b.className = 'conn-connect'; b.textContent = _z44t('connect');
              b.onclick = () => _z44connectIntent(c);
              right.appendChild(b);
            }
            row.appendChild(right);
            row.title = c.hint_ar || '';
            box.appendChild(row);
          });
        } catch (_) { box.innerHTML = '<div class="small-muted">تعذّر تحميل الاتصالات دلوقتي.</div>'; }
      }
      async function _z44connectIntent(c) {
        try {
          const d = await (await fetch('/api/connections', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'connect_intent', service: c.id }),
          })).json();
          if (d && d.message_ar) zToast('🔗 ' + c.name + ': ' + d.message_ar);
          if (d && d.action_url) {
            const t = document.querySelector(d.action_url);
            if (t) t.scrollIntoView({ behavior: 'smooth', block: 'center' });
          }
        } catch (_) { zToast('تعذّر فتح إعداد الربط دلوقتي.'); }
      }
      // -- live company office ------------------------------------------------
      async function _z44refreshCompany() {
        try {
          const d = await (await fetch('/api/company/status')).json();
          if (d && d.ok) {
            _z44.company = d.company;
            _z44renderCompanyChips();
            try { _z45ensure3D(); } catch (_) {}
            try { _z45fillVisitTargets(); _z46renderRequests(); } catch (_) {}
            try { _z52wireHq(); } catch (_) {}
            const sum = zEl('company-summary');
            if (sum && d.company) sum.textContent = '👥 الموظفون: ' + d.company.total + ' — بيشتغلوا دلوقتي: ' + d.company.working_now + ' — الباقي قاعدين على مكاتبهم جاهزين.';
          }
        } catch (_) {}
      }
      function _z44renderCompanyChips() {
        const box = zEl('company-chips');
        if (!box || !_z44.company) return;
        box.innerHTML = '';
        (_z44.company.employees || []).forEach((e) => {
          const ch = document.createElement('button');
          ch.type = 'button';
          ch.className = 'company-chip' + (_z44.selectedAgent === e.id ? ' sel' : '');
          ch.innerHTML = esc(e.icon || '🧑') + ' ' + esc(e.name) +
            (e.working ? ' <span class="conn-dot work"></span>' : '');
          ch.onclick = () => _z44selectAgent(e.id);
          box.appendChild(ch);
        });
      }
      // Record 52 (owner): «المقرّ» brain panel — daily research, GitHub
      // recommendations (owner approves/rejects), ad-block toggle, and
      // the live-users view. All owner-gated server-side; non-owner
      // clicks get the honest lock message, never a fake action.
      async function _z52hqPost(path, body) {
        try { return await (await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })).json(); } catch (_) { return null; }
      }
      async function _z52hqGet(path) {
        try { return await (await fetch(path)).json(); } catch (_) { return null; }
      }
      function _z52hqOut(txt) { const o = zEl('z52-hq-out'); if (o) o.textContent = txt; }
      function _z52wireHq() {
        const rb = zEl('z52-research-btn');
        if (rb && !rb._z52w) { rb._z52w = 1; rb.onclick = async () => {
          _z52hqOut('🔬 بعمل بحوث النهارده العشرة من مصادر موثوقة وبحفظ الموثّق منها في الذاكرة…');
          const d = await _z52hqPost('/api/research/auto', {});
          _z52hqOut(d && d.report_ar ? d.report_ar : ((d && d.error) || 'تعذّر تنفيذ البحوث دلوقتي — راجع النت والسيرفر.'));
        }; }
        const gb = zEl('z52-github-btn');
        if (gb && !gb._z52w) { gb._z52w = 1; gb.onclick = async () => {
          _z52hqOut('🐙 بمسح جيتهب على أقوى الإضافات الجديدة…');
          const d = await _z52hqPost('/api/github/watch', {});
          if (!d || !d.ok) { _z52hqOut((d && d.error) || 'تعذّر المسح دلوقتي.'); return; }
          const lines = [d.report_ar || 'تمام.'];
          (d.candidates || []).slice(0, 5).forEach((c) => lines.push('• ' + c.name + ' ⭐' + c.stars + ' — ' + c.why_ar + ' — ' + c.url));
          lines.push('وافق على إضافة <الاسم> في الشات وأحطها احتياطي، أو ارفض إضافة <الاسم> فتتشال. مفيش تفعيل تلقائي أبدًا.');
          _z52hqOut(lines.join('\n'));
        }; }
        const ab = zEl('z52-adblock-btn');
        if (ab && !ab._z52w) { ab._z52w = 1; ab.onclick = async () => {
          const st = await _z52hqGet('/api/adblock/status');
          if (!st || !st.ok) { _z52hqOut((st && st.error) || 'تعذّر قراءة حالة منع الإعلانات.'); return; }
          const nowOn = !!(st.adblock && st.adblock.enabled);
          const d = await _z52hqPost('/api/adblock', { enabled: !nowOn });
          if (!d || !d.ok) { _z52hqOut((d && d.error) || 'تعذّر تغيير منع الإعلانات.'); return; }
          _z52hqOut((d.adblock && d.adblock.report_ar) || 'اتغيّر منع الإعلانات.');
        }; }
        const ub = zEl('z52-usage-btn');
        if (ub && !ub._z52w) { ub._z52w = 1; ub.onclick = async () => {
          _z52hqOut('👥 بجيب مين شغال على زميل دلوقتي…');
          const d = await _z52hqGet('/api/usage/live');
          if (!d || !d.ok) { _z52hqOut((d && d.error) || 'عرض المستخدمين لايف للمالك فقط.'); return; }
          const u = d.usage || {};
          const lines = [u.report_ar || ''];
          (u.users || []).slice(0, 8).forEach((x) => lines.push('• ' + x.user_name + ' — ' + (x.active_now ? 'شغال دلوقتي' : 'آخر ظهور ' + x.last_seen_ar) + ' — مهام ' + x.tasks_total + ' — ' + ((x.places_ar || []).join('، ') || 'مكان غير معروف')));
          _z52hqOut(lines.join('\n'));
        }; }
      }
      function _z44selectAgent(id) {
        _z44.selectedAgent = id;
        const e = ((_z44.company || {}).employees || []).find((x) => x.id === id);
        const box = zEl('company-detail');
        _z44renderCompanyChips();
        if (!e || !box) return;
        const promos = (e.promotions || []).map((p) => '🏆 ' + esc(p.from || '') + ' ← ' + esc(p.to || '')).join('<br>') || 'لسه مفيش ترقيات مسجلة.';
        const pens = (e.penalties || []).map((p) => '⚠️ ' + esc(p.note || '') + ' (' + esc(p.task || '') + ')').join('<br>') || 'مفيش عقوبات.';
        box.innerHTML =
          '<strong>' + esc(e.icon || '🧑') + ' ' + esc(e.name) + '</strong> — ' + esc(e.office || '') + '<br>' +
          '🎯 التارجت: ' + esc(e.target_ar || '') + '<br>' +
          '📌 شغله دلوقتي: <strong>' + esc(e.status_ar || '') + '</strong><br>' +
          '📊 التقييم: ' + (e.score != null ? (e.score + '%') : 'لسه بيتقيّم — مفيش نتائج مسجلة') +
          ' — المستوى: ' + esc(e.level || '') + '<br>' +
          '✅ مهام ناجحة: ' + e.successes + ' — ❌ مهام فاشلة: ' + e.failures + '<br>' +
          '🏅 الترقيات:<br>' + promos + '<br>🚨 العقوبات:<br>' + pens +
          '<br>📍 مكانه دلوقتي: <strong>' + esc({ desk: 'على مكتبه', sandbox: 'في الساند بوكس 🧪', meeting: 'في قاعة الاجتماع', rest: 'في الاستراحة' }[e.place || 'desk'] || 'على مكتبه') + '</strong>' +
          (e.place_reason_ar ? ' — ' + esc(e.place_reason_ar) : '') +
          '<br><span style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:6px;">' +
          '<select id="z51-place-profile" class="field-input" style="width:auto;">' +
          '<option value="work">الشغل الحقيقي</option><option value="experiments">التجارب</option>' +
          '<option value="media">الوسائط والتصميم</option><option value="web">البحث والويب</option></select>' +
          '<button type="button" class="btn-secondary" id="z51-place-sandbox">🧪 ابعثه الساند بوكس</button>' +
          '<button type="button" class="btn-secondary" id="z51-place-desk">↩ رجّعه مكتبه</button>' +
          '<button type="button" class="btn-secondary" id="z51-place-asandbox">🧪 مساعده للساند بوكس</button>' +
          '<button type="button" class="btn-secondary" id="z51-place-adesk">↩ مساعده لمكتبه</button></span>';
        const _z51prof = () => { const s2 = zEl('z51-place-profile'); return s2 ? s2.value : 'work'; };
        const _z51wire = (id, asst, place) => { const el = zEl(id); if (el) el.onclick = () => _z45sendPlace(e.id, asst, place, _z51prof(), (e.current_task || '')); };
        _z51wire('z51-place-sandbox', false, 'sandbox');
        _z51wire('z51-place-desk', false, 'desk');
        _z51wire('z51-place-asandbox', true, 'sandbox');
        _z51wire('z51-place-adesk', true, 'desk');
      }
      async function _z44recordResult(success) {
        if (!_z44.selectedAgent) { zToast('اختار موظف الأول من مكتبه أو من قايمة الأسماء تحت.'); return; }
        try {
          const d = await (await fetch('/api/company/record', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              agent_id: _z44.selectedAgent, success: !!success,
              task_title: success ? 'مهمة مسجلة من غرفة الشركة' : 'مهمة لم تكتمل — مسجلة من غرفة الشركة',
            }),
          })).json();
          if (d && d.ok) {
            _z44.company = d.company;
            _z44selectAgent(_z44.selectedAgent);
            const r = d.result || {};
            zToast(success ? ('🏆 اتسجلت نجاح — التقييم: ' + (r.score != null ? r.score + '%' : '—') + ' (' + (r.level || '') + ')')
                           : '⚠️ اتسجلت فشل وعقوبة على الموظف.');
          }
        } catch (_) { zToast('تعذّر التسجيل دلوقتي.'); }
      }
      function _z44drawOffice(t) {
        const cv = zEl('company-canvas');
        const modal = zEl('modal-company');
        if (!cv || !modal || !modal.classList.contains('open')) return;
        const ctx = cv.getContext('2d');
        const W = cv.width, H = cv.height;
        ctx.clearRect(0, 0, W, H);
        // floor + header
        ctx.fillStyle = '#0d1b29'; ctx.fillRect(0, 0, W, H);
        ctx.fillStyle = '#12263c'; ctx.fillRect(0, 0, W, 34);
        ctx.fillStyle = '#7dd3fc'; ctx.font = 'bold 15px system-ui';
        ctx.fillText('🏢 المقرّ — غرفة الشركة الحية', 14, 22);
        ctx.fillStyle = '#123248';
        for (let x = 0; x < W; x += 42) ctx.fillRect(x, 34, 1, H - 34);
        const employees = ((_z44.company || {}).employees || []);
        const cols = 5, rows = employees.length > 20 ? 5 : 4, gapX = 16, gapY = 14, mx = 14, my = 46;
        const dw = (W - mx * 2 - gapX * (cols - 1)) / cols;
        const dh = (H - my - 12 - gapY * (rows - 1)) / rows;
        _z44.desks = [];
        employees.slice(0, 24).forEach((e, i) => {
          const col = i % cols, row = Math.floor(i / cols);
          const x = mx + col * (dw + gapX), y = my + row * (dh + gapY);
          _z44.desks.push({ x, y, w: dw, h: dh, id: e.id });
          const sel = _z44.selectedAgent === e.id;
          ctx.fillStyle = sel ? '#164e63' : '#10263d';
          ctx.strokeStyle = sel ? '#22d3ee' : '#1e4b6e'; ctx.lineWidth = sel ? 2.5 : 1;
          ctx.beginPath(); ctx.roundRect(x, y, dw, dh, 10); ctx.fill(); ctx.stroke();
          // desk surface + monitor
          ctx.fillStyle = '#2b4a67'; ctx.beginPath(); ctx.roundRect(x + 8, y + dh - 20, dw - 16, 10, 4); ctx.fill();
          ctx.fillStyle = e.working ? '#67e8f9' : '#33546f';
          ctx.fillRect(x + dw / 2 - 14, y + dh - 34, 28, 16);
          ctx.fillStyle = 'rgba(255,255,255,.75)';
          const flick = e.working ? (Math.sin(t / 300 + i) > 0 ? 1 : 0.35) : 0.25;
          ctx.globalAlpha = flick; ctx.fillRect(x + dw / 2 - 11, y + dh - 31, 22, 3); ctx.globalAlpha = 1;
          // employee body: bobbing figure sitting at the desk
          const bob = e.working ? Math.sin(t / 420 + i * 1.7) * 1.6 : Math.sin(t / 900 + i) * 0.7;
          const bx = x + dw / 2, by = y + 16 + bob;
          ctx.fillStyle = e.color || '#38bdf8';
          ctx.beginPath(); ctx.roundRect(bx - 9, by + 8, 18, 20, 7); ctx.fill();
          ctx.fillStyle = '#f2c79b';
          ctx.beginPath(); ctx.arc(bx, by + 4, 7.5, 0, Math.PI * 2); ctx.fill();
          ctx.fillStyle = '#1f130d';
          ctx.beginPath(); ctx.arc(bx, by + 1.5, 7.5, Math.PI, Math.PI * 2); ctx.fill();
          if (e.working) { // typing arms
            ctx.strokeStyle = e.color || '#38bdf8'; ctx.lineWidth = 3;
            ctx.beginPath(); ctx.moveTo(bx - 8, by + 16); ctx.lineTo(bx - 3, by + 24 + Math.sin(t / 130 + i) * 2);
            ctx.moveTo(bx + 8, by + 16); ctx.lineTo(bx + 3, by + 24 + Math.cos(t / 150 + i) * 2); ctx.stroke();
          }
          // status dot + name + level
          ctx.fillStyle = e.working ? '#4ade80' : '#64748b';
          ctx.beginPath(); ctx.arc(x + dw - 11, y + 11, 4, 0, Math.PI * 2); ctx.fill();
          ctx.fillStyle = '#e2f3ff'; ctx.font = 'bold 11px system-ui'; ctx.textAlign = 'center';
          ctx.fillText((e.icon || '') + ' ' + e.name, x + dw / 2, y + dh - 24);
          ctx.fillStyle = '#8fb8d8'; ctx.font = '9px system-ui';
          ctx.fillText(e.working ? 'بيشتغل…' : 'جاهز', x + dw / 2, y + 12);
          ctx.textAlign = 'left';
          // Record 47: the assistant's own mini desk+figure inside the same
          // office box (two real desks per office), plus promotion trophy /
          // punishment warning badges.
          if (e.assistant_id) {
            const ax2 = x + dw - 30, ay2 = y + dh - 34 + (e.working ? Math.sin(t / 500 + i * 2) * 1.2 : 0);
            ctx.fillStyle = '#33546f'; ctx.beginPath(); ctx.roundRect(ax2 - 12, y + dh - 20, 24, 8, 3); ctx.fill();
            ctx.fillStyle = '#94a3b8';
            ctx.beginPath(); ctx.roundRect(ax2 - 5, ay2 + 2, 10, 13, 4); ctx.fill();
            ctx.fillStyle = '#f2c79b';
            ctx.beginPath(); ctx.arc(ax2, ay2 - 1, 4.5, 0, Math.PI * 2); ctx.fill();
          }
          ctx.font = '12px system-ui';
          if (['متقن', 'خبير', 'أسطورة 🏆'].includes(e.level || '')) ctx.fillText('🏆', x + 12, y + dh - 8);
          if ((e.penalties || []).length) ctx.fillText('⚠️', x + dw - 12, y + dh - 8);
          // Record 48: penalty countdown (remaining time) + thought bubble
          const _ps48 = e.penalty_state || {};
          if (_ps48.penalized && _ps48.remaining_sec) {
            const _h = Math.floor(_ps48.remaining_sec / 3600), _m = Math.floor((_ps48.remaining_sec % 3600) / 60);
            ctx.fillStyle = '#fca5a5'; ctx.font = 'bold 9px system-ui'; ctx.textAlign = 'center';
            ctx.fillText('⏳ متبقي ' + _h + 'س ' + _m + 'د', x + dw / 2, y + dh - 8);
            ctx.textAlign = 'left';
          }
          if (e.working && e.current_task) {
            const _bt = '💭 ' + String(e.current_task).slice(0, 22);
            ctx.font = '9px system-ui';
            const _bw = Math.min(dw - 8, ctx.measureText(_bt).width + 12);
            const _bh2 = 15, _bx2 = Math.max(x + 3, Math.min(x + dw - _bw - 3, bx - _bw / 2)), _by2 = Math.max(y + 2, by - 22);
            ctx.fillStyle = 'rgba(255,255,255,.92)';
            ctx.beginPath(); ctx.roundRect(_bx2, _by2, _bw, _bh2, 7); ctx.fill();
            ctx.fillStyle = '#12324a'; ctx.textAlign = 'center';
            ctx.fillText(_bt, _bx2 + _bw / 2, _by2 + 11);
            ctx.textAlign = 'left';
          }
        });
        // two walkers doing rounds between the aisles (live movement)
        const workers = employees.filter((e) => e.working);
        [[0.00016, 0], [0.00011, 2200]].forEach((cfg, wi) => {
          const speed = cfg[0], off = cfg[1];
          const wx = ((t * speed + off) % (W + 60)) - 30;
          const wy = my + (wi === 0 ? dh + gapY / 2 + 24 : dh * 2 + gapY * 1.5 + 24) + Math.sin(t / 500 + wi * 2) * 3;
          const walker = workers[wi % Math.max(1, workers.length)] || employees[0];
          if (!walker) return;
          ctx.fillStyle = walker.color || '#f59e0b';
          ctx.beginPath(); ctx.roundRect(wx - 8, wy, 16, 22, 7); ctx.fill();
          ctx.fillStyle = '#f2c79b';
          ctx.beginPath(); ctx.arc(wx, wy - 4, 7, 0, Math.PI * 2); ctx.fill();
          ctx.strokeStyle = walker.color || '#f59e0b'; ctx.lineWidth = 3;
          const stride = Math.sin(t / 160 + wi) * 6;
          ctx.beginPath(); ctx.moveTo(wx, wy + 22); ctx.lineTo(wx - 5 + stride, wy + 32);
          ctx.moveTo(wx, wy + 22); ctx.lineTo(wx + 5 - stride, wy + 32); ctx.stroke();
          ctx.fillStyle = '#e2f3ff'; ctx.font = '9px system-ui'; ctx.textAlign = 'center';
          ctx.fillText(walker.name, wx, wy - 14); ctx.textAlign = 'left';
        });
      }
      function _z44startCanvas() {
        if (_z44.canvasTimer) return;
        const loop = (t) => {
          _z44drawOffice(t || 0);
          _z44.canvasTimer = requestAnimationFrame(loop);
        };
        _z44.canvasTimer = requestAnimationFrame(loop);
        setInterval(() => {
          const m = zEl('modal-company');
          if (m && m.classList.contains('open')) _z44refreshCompany();
        }, 6000);
      }
      // -- Record 47: comms log + load balancing + family devices --
      // (injected into the company modal from JS so index.html stays lean)
      function _z47post(path, body) {
        return fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                             body: JSON.stringify(body || {}) }).then((r) => r.json());
      }
      function _z47injectBlocks() {
        const m = zEl('modal-company');
        if (!m || zEl('z47-devices')) return;
        const card = m.querySelector('.modal-card') || m;
        const box = document.createElement('div');
        box.innerHTML =
          '<div id="z47-comms" style="border:1px solid var(--border);border-radius:12px;padding:10px;margin-top:10px;line-height:1.8;">'
          + '<strong>🚪 تواصل الوكلاء (شوف مين بيطلب إيه من مين)</strong>'
          + '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">'
          + '<select id="z47-from" style="flex:1;min-width:130px;"></select>'
          + '<select id="z47-to" style="flex:1;min-width:130px;"></select>'
          + '<input id="z47-text" type="text" placeholder="الوكيل الأول بيطلب إيه؟ (مثال: محتاج مراجعة الكود)" style="flex:2;min-width:180px;">'
          + '<button id="z47-ask-btn" type="button" class="btn-primary">🚪 ابعت الوكيل لزميله</button></div>'
          + '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;align-items:center;">'
          + '<button id="z47-voice-btn" type="button" class="btn-secondary">🎙️ قول أمرك الصوتي (من غير لمس)</button>'
          + '<button id="z47-wake-btn" type="button" class="btn-secondary">👂 اسمع يا زميل</button>'
          + '<span id="z47-voice-out" class="small-muted">مثال: «خلي وكيل البرمجة ووكيل التصميم يخشوا غرفة الاجتماعات» / «رجّعهم مكاتبهم» / «ابعت وكيل البرمجة لمكتب وكيل البحث»</span></div>'
          + '<div id="z47-comms-log" class="small-muted" style="margin-top:6px;max-height:150px;overflow:auto;">جاري تحميل سجل التواصل…</div></div>'
          + '<div id="z47-load" style="border:1px solid var(--border);border-radius:12px;padding:10px;margin-top:10px;line-height:1.8;">'
          + '<strong>⚖️ موازنة أحمال الوكلاء</strong> <span id="z47-load-report" class="small-muted"></span>'
          + '<div style="margin-top:6px;"><button id="z47-rebalance-btn" type="button" class="btn-secondary">⚖️ وزّع الأحمال على المساعدين</button></div></div>'
          + '<div id="z47-devices" style="border:1px solid var(--border);border-radius:12px;padding:10px;margin-top:10px;line-height:1.8;">'
          + '<strong>📱 أجهزتي المربوطة (عيلتي — أجهزة عليها زميل محمّل)</strong>'
          + '<div class="small-muted" style="line-height:1.9;">📋 خطوات الربط بالتفصيل:<br>'
          + '١) لازم زميل يكون مثبت على الجهازين (اللي هتربط منه واللي هيرتبط).<br>'
          + '٢) على التليفون التاني: الإعدادات ← الواي فاي ← دوس على الشبكة ← هتلاقي «عنوان IPv4» شكله 192.168.1.x — هو ده الرقم المطلوب (رقم التليفون نفسه على الشبكة).<br>'
          + '٣) سيبك من عنوان Mac (ده رقم الجهاز نفسه — مش هو المطلوب هنا) ومن IPv6 (الطويل) ومن جهاز التوجيه 192.168.1.1 (ده الراوتر!).<br>'
          + '٤) اكتب IPv4 هنا + اسم الجهاز (والسيريال نمبر اختياري — بيقوّي التعرف على الجهاز)، دوس «اطلب كود الربط».<br>'
          + '٥) هيطلع كود ٦ أرقام صالح ٥ دقايق — وصّله لصاحب الجهاز، وهو يكتبه في نفس المكان ده عنده ويدوس «أكّد الربط».<br>'
          + '٦) أول ما يتأكد، الجهاز التاني هيطلب الأذونات فورًا (المكان/الكاميرا/الصوت/الإشعارات) — صاحب الجهاز يوافق مرة واحدة.<br>'
          + '🔒 التحكم باتجاه واحد: اللي ضاف الجهاز بيتحكم فيه؛ المضاف ميقدرش يتحكم في جهازك إلا لو ضافك هو كمان بكود جديد.</div>'
          + '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">'
          + '<input id="z47-dev-ip" type="text" dir="ltr" placeholder="عنوان IPv4 للجهاز مثال: 192.168.1.50" style="flex:1;min-width:150px;">'
          + '<input id="z47-dev-serial" type="text" dir="ltr" placeholder="السيريال نمبر (اختياري)" style="flex:1;min-width:130px;">'
          + '<input id="z47-dev-label" type="text" placeholder="اسم الجهاز (مثال: موبايل أخوي)" style="flex:1;min-width:140px;">'
          + '<button id="z47-dev-code-btn" type="button" class="btn-primary">🔑 اطلب كود ربط</button></div>'
          + '<div id="z47-dev-code-out" style="margin-top:6px;"></div>'
          + '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">'
          + '<input id="z47-dev-confirm" type="text" dir="ltr" inputmode="numeric" placeholder="الكود اللي وصلك (٦ أرقام)" style="flex:1;min-width:150px;">'
          + '<input id="z47-dev-name" type="text" placeholder="اسم الجهاز ده عندك" style="flex:1;min-width:140px;">'
          + '<button id="z47-dev-confirm-btn" type="button" class="btn-secondary">✅ أكّد الربط على الجهاز ده</button></div>'
          + '<div id="z47-dev-pending" class="small-muted" style="margin-top:6px;"></div>'
          + '<div id="z47-dev-list" style="margin-top:6px;">جاري تحميل الأجهزة…</div></div>';
        card.appendChild(box);
        // Record 50: project previews — see it, interact, revise, THEN approve final.
        const pvBox = document.createElement('div');
        pvBox.innerHTML = '<strong>🖥️ معاينة المشاريع</strong> <span class="small-muted">— أي موقع أو تطبيق أو لعبة بيبنيها زميل تظهر هنا معاينة حية قبل الاعتماد النهائي: شوفها، جرّبها، اطلب تعديلات، وبعدين اعتمدها.</span>'
          + '<div style="display:flex;gap:6px;margin-top:6px;"><button id="z50-pv-refresh" type="button" class="btn-secondary">🔄 حدّث القائمة</button></div>'
          + '<div id="z50-pv-list" class="small-muted" style="margin-top:6px;">جاري تحميل المعاينات…</div>'
          + '<div id="z50-pv-view" style="margin-top:8px;"></div>';
        card.appendChild(pvBox);
        const askBtn = zEl('z47-ask-btn');
        if (askBtn) askBtn.onclick = async () => {
          const fromId = (zEl('z47-from') || {}).value || '';
          const toId = (zEl('z47-to') || {}).value || '';
          const askText = (zEl('z47-text') || {}).value || '';
          const r = await _z47post('/api/company/ask', { from_id: fromId, to_id: toId, text_ar: askText });
          zToast(r.report_ar || r.error_ar || 'اتسجل الطلب.');
          _z47refreshComms(); _z44refreshCompany();
          // Record 48: watch him physically walk over, handshake, talk.
          if (r.ok) {
            const keyFor = (id) => {
              const emps = ((_z44.company || {}).employees || []);
              const pi = emps.findIndex((e) => e.id === id);
              if (pi >= 0) return pi;
              const base = String(id || '').replace(/2$/, '');
              const bi = emps.findIndex((e) => e.id === base);
              return bi >= 0 ? ('a' + bi) : -1;
            };
            const kFrom = keyFor(fromId), kTo = keyFor(toId);
            const homeTo = _z45.homes[kTo];
            if (kFrom !== -1 && kTo !== -1 && homeTo) {
              _z45ensureViewer(() => {
                const target = homeTo.clone();
                target.x += 16;
                _z45walkTo(kFrom, target, () => _z45greet(kFrom, kTo, askText || 'محتاج مساعدة'));
              });
            }
          }
        };
        const voiceBtn = zEl('z47-voice-btn');
        if (voiceBtn) voiceBtn.onclick = () => _z47voiceCommand();
        const wakeBtn = zEl('z47-wake-btn');
        if (wakeBtn) wakeBtn.onclick = () => _z47wakeToggle();
        async function _z50pvLoad() {
          const list = zEl('z50-pv-list'); if (!list) return;
          try {
            const d = await (await fetch('/api/projects')).json();
            if (!d.ok) { list.textContent = d.error || 'ما قدرتش أحمّل المعاينات.'; return; }
            if (!(d.projects || []).length) {
              list.innerHTML = 'لسه مفيش معاينات — أول ما زميل يبني موقع أو تطبيق أو لعبة هتظهر هنا قبل الاعتماد النهائي.';
              return;
            }
            list.innerHTML = '';
            (d.projects || []).forEach((p) => {
              const b = document.createElement('button');
              b.type = 'button'; b.className = 'btn-secondary';
              b.style.cssText = 'margin:2px;';
              b.textContent = (p.status === 'approved' ? '✅ ' : '👀 ') + p.title_ar + ' (نسخة ' + (p.version || 1) + ')';
              b.onclick = () => _z50pvOpen(p.id);
              list.appendChild(b);
            });
          } catch (_) { list.textContent = 'ما قدرتش أحمّل المعاينات دلوقتي.'; }
        }
        async function _z50pvOpen(id) {
          const view = zEl('z50-pv-view'); if (!view) return;
          try {
            const d = await (await fetch('/api/projects/one?id=' + encodeURIComponent(id))).json();
            if (!d.ok) { zToast(d.error_ar || 'ما قدرتش أفتح المعاينة.'); return; }
            const p = d.project;
            view.innerHTML = '';
            const head = document.createElement('div');
            head.style.marginBottom = '6px';
            head.innerHTML = '<strong>' + esc(p.title_ar) + '</strong> <span class="small-muted">— نسخة ' + (p.version || 1) + ' · ' + (p.status === 'approved' ? 'معتمدة نهائيًا ✅' : 'معاينة قبل النهائي 👀') + '</span>';
            view.appendChild(head);
            const fr = document.createElement('iframe');
            fr.title = 'معاينة المشروع';
            fr.setAttribute('sandbox', 'allow-scripts allow-forms');
            fr.style.cssText = 'width:100%;height:440px;border:1px solid #444;border-radius:12px;background:#fff;';
            fr.srcdoc = d.html || '';
            view.appendChild(fr);
            const row = document.createElement('div');
            row.style.cssText = 'display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;';
            row.innerHTML = '<button id="z50-pv-approve" type="button" class="btn-primary">✅ اعتماد نهائي</button>'
              + '<button id="z50-pv-edit" type="button" class="btn-secondary">✏️ تعديل قبل النهائي</button>';
            view.appendChild(row);
            const editbox = document.createElement('div');
            editbox.style.marginTop = '8px';
            view.appendChild(editbox);
            const ap = zEl('z50-pv-approve');
            if (ap) ap.onclick = async () => {
              const r = await (await fetch('/api/projects/approve', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id }) })).json();
              zToast(r.ok ? '✅ اعتمدت المعاينة نهائيًا.' : (r.error_ar || 'ما قدرتش أعتمد.'));
              _z50pvLoad();
            };
            const ed = zEl('z50-pv-edit');
            if (ed) ed.onclick = () => {
              editbox.innerHTML = '';
              const ta = document.createElement('textarea');
              ta.id = 'z50-pv-html'; ta.dir = 'ltr';
              ta.style.cssText = 'width:100%;height:180px;';
              ta.value = d.html || '';
              editbox.appendChild(ta);
              const sv = document.createElement('button');
              sv.type = 'button'; sv.className = 'btn-primary'; sv.id = 'z50-pv-save';
              sv.textContent = '💾 حفظ التعديل كنسخة جديدة';
              sv.style.marginTop = '6px';
              sv.onclick = async () => {
                const r = await (await fetch('/api/projects/revise', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id, html: ta.value || '' }) })).json();
                zToast(r.ok ? '✅ اتحفظت النسخة الجديدة — المعاينة محدّثة.' : (r.error_ar || 'ما قدرتش أحفظ.'));
                if (r.ok) { _z50pvOpen(id); _z50pvLoad(); }
              };
              editbox.appendChild(sv);
            };
          } catch (_) { zToast('ما قدرتش أفتح المعاينة دلوقتي.'); }
        }
        const pvRefresh = zEl('z50-pv-refresh');
        if (pvRefresh) pvRefresh.onclick = _z50pvLoad;
        _z50pvLoad();
        const rebBtn = zEl('z47-rebalance-btn');
        if (rebBtn) rebBtn.onclick = async () => {
          const r = await _z47post('/api/company/rebalance', {});
          zToast((r.rebalance || {}).report_ar || 'اتوزعت الأحمال.');
          _z47refreshLoad(); _z44refreshCompany();
        };
        const codeBtn = zEl('z47-dev-code-btn');
        if (codeBtn) codeBtn.onclick = async () => {
          const r = await _z47post('/api/devices/link-code', {
            ip: (zEl('z47-dev-ip') || {}).value || '',
            serial: (zEl('z47-dev-serial') || {}).value || '',
            label_ar: (zEl('z47-dev-label') || {}).value || 'جهاز جديد',
          });
          const out = zEl('z47-dev-code-out');
          if (out) out.innerHTML = r.ok
            ? '<strong style="font-size:1.1rem;">🔑 ' + esc(r.code) + '</strong> <span class="small-muted">— صالح ٥ دقايق (' + (r.expires_in_sec || 300) + ' ثانية). وصّله للجهاز وهو يأكّده تحت.</span>'
            : '<span class="small-muted">' + esc(r.error_ar || 'حصلت مشكلة.') + '</span>';
        };
        const confBtn = zEl('z47-dev-confirm-btn');
        if (confBtn) confBtn.onclick = async () => {
          const r = await _z47post('/api/devices/confirm', {
            code: (zEl('z47-dev-confirm') || {}).value || '',
            device_name: (zEl('z47-dev-name') || {}).value || '',
          });
          zToast(r.report_ar || r.error_ar || 'تم.');
          _z47refreshDevices();
        };
      }
      // Record 49 (owner): hands-free wake word — say «بقولك يا زميل» with NO
      // button and NO touch, then the next phrase is the command. The
      // browser page must stay open with mic permission (OS limits);
      // the screen-off case is covered by the server far ear (afar).
      // Record 50 (owner, strict): ONLY the secret words wake ZiMiL —
      // «بقولك يا زميل» ONLY. Anything else: total silence.
      // After the wake word he keeps collecting until ~1.5s of silence,
      // then executes; wake-word alone → «تحت أمرك» and keeps listening.
      let _z47wakeOn = false, _z47wakeRec = null, _z47wakeBuf = '', _z47wakeArmed = false, _z47wakeTimer = null;
      function _z47wakeFlush() {
        _z47wakeTimer = null;
        const txt = _z47wakeBuf.trim(); _z47wakeBuf = '';
        if (!_z47wakeOn || !txt) return;
        const m = txt.match(/^\s*(بقول\s*ل?ك\s+يا\s*زميل)(?=[\s.,!?؟،]|$)/);
        if (m) {
          const rest = txt.slice(m[0].length).trim();
          if (rest.length > 1) { _z47wakeArmed = false; _z47voiceParse(rest, zEl('z47-voice-out')); }
          else { _z47wakeArmed = true; zToast('تحت أمرك.. سامعك 👂 اؤمرني'); }
          return;
        }
        if (_z47wakeArmed) { _z47wakeArmed = false; _z47voiceParse(txt, zEl('z47-voice-out')); }
        // strict: no secret word → silence, nothing happens.
      }
      function _z47wakeStart(SR) {
        if (!_z47wakeOn) return;
        const rec = new SR(); _z47wakeRec = rec;
        rec.lang = 'ar-EG'; rec.continuous = true; rec.interimResults = false;
        rec.onresult = (ev) => {
          for (let i = ev.resultIndex; i < ev.results.length; i++) {
            if (!ev.results[i].isFinal) continue;
            const txt = ((ev.results[i][0] || {}).transcript || '').trim();
            if (!txt) continue;
            _z47wakeBuf += (_z47wakeBuf ? ' ' : '') + txt;
            if (_z47wakeTimer) clearTimeout(_z47wakeTimer);
            _z47wakeTimer = setTimeout(_z47wakeFlush, 1500);
          }
        };
        rec.onend = () => { if (_z47wakeOn) setTimeout(() => _z47wakeStart(SR), 400); };
        rec.onerror = () => { if (_z47wakeOn) setTimeout(() => _z47wakeStart(SR), 900); };
        try { rec.start(); } catch (e) { /* already running */ }
      }
      function _z47wakeToggle() {
        const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
        const btn = zEl('z47-wake-btn');
        if (!SR) { zToast('المتصفح ده مش بيدعم الاستماع المستمر — استخدم زرار الأوامر الصوتية العادي.'); return; }
        _z47wakeOn = !_z47wakeOn;
        if (btn) btn.textContent = _z47wakeOn ? '🛑 وقّف الاستماع' : '👂 اسمع يا زميل';
        if (_z47wakeOn) {
          _z47wakeBuf = ''; _z47wakeArmed = false;
          if (_z47wakeTimer) { clearTimeout(_z47wakeTimer); _z47wakeTimer = null; }
          _z47wakeStart(SR);
          zToast('سامعك دلوقتي.. قول «بقولك يا زميل» وبعدها أمرك من غير ما تلمس حاجة.');
        } else {
          _z47wakeBuf = ''; _z47wakeArmed = false;
          if (_z47wakeTimer) { clearTimeout(_z47wakeTimer); _z47wakeTimer = null; }
          try { _z47wakeRec && _z47wakeRec.stop(); } catch (e) { }
          _z47wakeRec = null;
        }
      }
      function _z47voiceCommand() {
        // Record 48 (owner): hands-free company orders — speak, and the
        // named agents walk in the 3D scene while the phone stays untouched.
        const out = zEl('z47-voice-out');
        const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!SR) {
          if (out) out.textContent = 'المتصفح ده مش بيدعم التعرف الصوتي — جرّب كروم على أندرويد، أو اكتب الأمر في خانة الطلب فوق.';
          return;
        }
        const rec = new SR();
        rec.lang = 'ar-EG'; rec.interimResults = false; rec.maxAlternatives = 1;
        if (out) out.textContent = '🎙️ سامعك… قول الأمر دلوقتي';
        rec.onresult = (ev) => {
          const text = ev.results[0][0].transcript || '';
          if (out) out.textContent = 'سمعتك: «' + text + '» — بننفّذ…';
          _z47voiceParse(text, out);
        };
        rec.onerror = () => { if (out) out.textContent = 'ما سمعتش كويس — جرّب تاني وقرّب من المايك.'; };
        try { rec.start(); } catch (_) { if (out) out.textContent = 'المايك مش جاهز دلوقتي.'; }
      }
      function _z47voiceParse(text, out) {
        const emps = ((_z44.company || {}).employees || []);
        const named = emps.filter((e) => text.includes(e.name) || text.includes(e.id));
        const t = String(text || '');
        _z45ensureViewer(() => {
          if (t.includes('مكاتبهم') || t.includes('يرجع') || t.includes('ارجع') || t.includes('رجع')) {
            (named.length ? named : emps).forEach((e) => {
              const idx = emps.indexOf(e);
              if (_z45.homes[idx]) _z45walkTo(idx, _z45.homes[idx]);
            });
            if (out) out.textContent = '🏠 رجّعتهم لمكاتبهم قدامك في المشهد.';
            return;
          }
          const toMeeting = t.includes('اجتماع') || t.includes('يجتمع') || t.includes('خش') || t.includes('ادخل');
          const toDesk = t.includes('لمكتب') || t.includes('عند مكتب') || t.includes('عند');
          if (toDesk && named.length >= 2) {
            const fromIdx = emps.indexOf(named[0]);
            const toIdx = emps.indexOf(named[named.length - 1]);
            const home = _z45.homes[toIdx];
            if (home) {
              const target = home.clone(); target.x += 16;
              _z45walkTo(fromIdx, target, () => _z45greet(fromIdx, toIdx, 'عندي طلب ليك'));
              if (out) out.textContent = '🚪 «' + named[0].name + '» ماشي لمكتب «' + named[named.length - 1].name + '» دلوقتي…';
            }
            return;
          }
          if (toMeeting) {
            const who = named.length ? named : emps;
            who.forEach((e, i) => {
              const idx = emps.indexOf(e);
              const seat = _z45seatPos(i);
              if (seat) _z45walkTo(idx, seat);
            });
            if (out) out.textContent = '🤝 بيتحركوا لغرفة الاجتماعات دلوقتي — شوفهم في المشهد.';
            return;
          }
          if (out) out.textContent = 'سمعتك لكن ما فهمتش أمر شركة واضح — قول مثلًا: «خلي (أسماء الوكلاء) يخشوا غرفة الاجتماعات».';
        });
      }
      async function _z47refreshComms() {
        try {
          const emps = ((_z44.company || {}).employees || []);
          const opts = emps.map((e) => '<option value="' + esc(e.id) + '">' + esc(e.icon || '🧑') + ' ' + esc(e.name) + '</option>').join('')
            + emps.map((e) => e.assistant_id ? '<option value="' + esc(e.assistant_id) + '">' + esc(e.icon || '🧑') + ' ' + esc(e.name) + ' (مساعد)</option>' : '').join('');
          const fS = zEl('z47-from'), tS = zEl('z47-to');
          if (fS && !fS.options.length) fS.innerHTML = opts;
          if (tS && !tS.options.length) tS.innerHTML = opts;
          const d = await (await fetch('/api/company/comms')).json();
          const log = zEl('z47-comms-log');
          if (log) log.innerHTML = ((d.comms || []).slice(0, 12).map((c) =>
            '🚪 «' + esc(c.from_name) + '» ← «' + esc(c.to_name) + '»: ' + esc(c.text_ar)).join('<br>') || 'لسه مفيش تواصل بين الوكلاء — ابعت أول وكيل لزميله فوق.');
        } catch (_) {}
      }
      async function _z47refreshLoad() {
        try {
          const d = await (await fetch('/api/company/load')).json();
          const el = zEl('z47-load-report');
          if (el && d.load) el.textContent = d.load.report_ar || '';
        } catch (_) {}
      }
      async function _z47refreshDevices() {
        try {
          const d = await (await fetch('/api/devices')).json();
          const list = zEl('z47-dev-list');
          if (list) list.innerHTML = ((d.devices || []).map((dv) =>
            '📱 <strong>' + esc(dv.label_ar || 'جهاز') + '</strong> — IPv4: ' + esc(dv.ip || '—')
            + (dv.serial ? ' • سيريال: ' + esc(dv.serial) : '')
            + (dv.online_recently ? ' • <span style="color:#4ade80;">متصل قريبًا</span>' : ' • <span class="small-muted">آخر ظهور: ' + esc(new Date((dv.last_seen_at || 0) * 1000).toLocaleString()) + '</span>')
            + '<br><span class="small-muted">تحكم عن بُعد (يوصل لما الجهاز يتصل):</span> '
            + '<button class="mini-btn" type="button" data-z47cmd="locate" data-z47dev="' + esc(dv.id) + '">📍 حدد مكانه</button> '
            + '<button class="mini-btn" type="button" data-z47cmd="camera_photo" data-z47dev="' + esc(dv.id) + '">📸 صوّر</button> '
            + '<button class="mini-btn" type="button" data-z47cmd="torch_on" data-z47dev="' + esc(dv.id) + '">🔦 الكشاف</button> '
            + '<button class="mini-btn" type="button" data-z47cmd="sound_settings" data-z47dev="' + esc(dv.id) + '">🔇 الصامت</button> '
            + '<button class="mini-btn" type="button" data-z47cmd="platform_search" data-z47dev="' + esc(dv.id) + '" data-z47plat="يوتيوب">🔎 يوتيوب</button> '
            + ' <button class="mini-btn" type="button" data-z47unlink="' + esc(dv.id) + '">فك الربط</button>').join('<br><br>')
            || '<span class="small-muted">لسه مفيش أجهزة مربوطة — اربط أول جهاز بالـIP بتاعه فوق.</span>');
          list.querySelectorAll('[data-z47cmd]').forEach((b) => {
            b.onclick = async () => {
              const kind = b.getAttribute('data-z47cmd');
              const payload = kind === 'platform_search'
                ? { platform: b.getAttribute('data-z47plat') || 'يوتيوب', query: prompt('تدوّر على إيه في ' + (b.getAttribute('data-z47plat') || 'يوتيوب') + '؟') || '' }
                : {};
              const r = await _z47post('/api/devices/command', { device_id: b.getAttribute('data-z47dev'), kind, payload });
              zToast(r.report_ar || r.error_ar || 'اتحط في الطابور.');
            };
          });
          list.querySelectorAll('[data-z47unlink]').forEach((b) => {
            b.onclick = async () => {
              const r = await _z47post('/api/devices/unlink', { device_id: b.getAttribute('data-z47unlink') });
              zToast(r.report_ar || r.error_ar || 'تم.');
              _z47refreshDevices();
            };
          });
          const pend = zEl('z47-dev-pending');
          if (pend) pend.innerHTML = ((d.pending_for_my_ip || []).length
            ? '🔔 فيه كود ربط في الانتظار لجهازك ده (' + esc((d.pending_for_my_ip[0] || {}).label_ar || '') + ') — اكتب الكود اللي وصلك فوق ودوس تأكيد.'
            : '');
        } catch (_) {}
      }
      // -- wiring -------------------------------------------------------------
      const _cOpen = zEl('btn-company-open');
      // -- Record 45: Sculta 3D living company (real GLB, click a person) --
      let _z45layout = {};  // Record 51: persisted drag-moves (viewer mm)
      const _z45 = { three: null, byEmp: {}, glbUrl: '', loopOn: false,
                     persons: {}, seatsMeet: [], seatsRest: [], tweens: [],
                     meeting: new Set(), homes: {} };
      function _z45ensure3D() {
        const anchor = zEl('company-summary');
        if (!anchor || zEl('company3d-pane')) return;
        const pane = document.createElement('div');
        pane.id = 'company3d-pane';
        pane.style.cssText = 'border:1px solid var(--border);border-radius:12px;padding:10px 12px;margin-top:10px;line-height:1.7;';
        pane.innerHTML =
          '<strong>🏢 الشركة ثلاثية الأبعاد (Sculta)</strong> — افتح المشهد ودوّره بالماوس أو اللمس، ودوس على أي موظف واقف على مكتبه عشان تشوف شكله ومهمته وحالته وتقييمه فورًا.<br>' +
          '<button id="btn-company3d-build" type="button" class="btn-primary" style="margin:4px 0;">🔨 ابنِ الشركة 3D بـ Sculta</button> ' +
          '<button id="btn-company3d-view" type="button" class="btn-secondary" style="margin:4px 0;">🎥 افتح المشهد ثلاثي الأبعاد</button><br>' +
          '<span class="small-muted">التحكم في المشهد:</span> ' +
          '<button id="z45-zoomin" type="button" class="btn-secondary">🔍 قرّب (زوم إن)</button> ' +
          '<button id="z45-zoomout" type="button" class="btn-secondary">🔎 بعّد (زوم آوت)</button> ' +
          '<button id="z45-camreset" type="button" class="btn-secondary">🎥 رجع النظرة</button> ' +
          '<button id="z45-focus" type="button" class="btn-secondary">🎯 ركّز على الموظف المختار</button><br>' +
          '<span class="small-muted">الاجتماعات والتحركات:</span> ' +
          '<button id="z45-meetall" type="button" class="btn-primary">🏛 اجمع الكل في الاجتماع</button> ' +
          '<button id="z45-meetsel" type="button" class="btn-secondary">🏛 اجمع المختار بس</button> ' +
          '<button id="z45-return" type="button" class="btn-secondary">↩ رجّع الكل لمكاتبهم</button> ' +
          '<button id="z45-tour" type="button" class="btn-secondary">🕵 جولة مراقب المكاتب</button><br>' +
          '<input id="z45-order-txt" class="field-input" type="text" placeholder="اكتب أمرك هنا (للمجتمعين أو للموظف المختار)…" style="margin-top:6px;">' +
          '<button id="z45-order-meet" type="button" class="btn-primary" style="margin-top:6px;">📣 ابعت للمجتمعين</button> ' +
          '<button id="z45-order-one" type="button" class="btn-secondary" style="margin-top:6px;">📣 ابعت للمختار</button><br>' +
          '<span class="small-muted">زيارة لمكتب زميل:</span> <select id="z45-visit-target" class="field-input" style="width:auto;display:inline-block;"></select> ' +
          '<button id="z45-visit" type="button" class="btn-secondary">🚪 ابعت المختار يروحله</button><br>' +
          '<span class="small-muted">تعديل التصميم بكلام بسيط (مثال: «كبّر المسافات» / «شيل النباتات» / «كبّر الاجتماع»):</span>' +
          '<input id="z45-design-txt" class="field-input" type="text" placeholder="اكتب تعديل التصميم…" style="margin-top:6px;">' +
          '<button id="z45-design-go" type="button" class="btn-secondary" style="margin-top:6px;">🎨 طبّق وبنِ من جديد</button><br>' +
          '<span id="company3d-note" class="small-muted">جاري فحص حالة بناء المشهد…</span>' +
          '<div class="small-muted" style="margin-top:4px;">🧪 <strong>الساند بوكس</strong> (البنفسجي) = البيئة الاختبارية: الوكيل بيروحله يجرّب شغله وانت شايفه لايف، وبيرجع مكتبه لما يخلّص. 🪑 <strong>دوسة طويلة</strong> على أي مكتب/كرسي/ترابيزة/نبات/كنبة واسحبها لمكانها الجديد — المكان بيتحفظ (المالك بس).</div>' +
          '<div id="company3d-requests" style="margin-top:8px;"></div>' +
          '<div id="company3d-harmony" class="small-muted" style="margin-top:6px;line-height:1.8;"></div>' +
          '<div id="company3d-tour" class="small-muted" style="margin-top:6px;line-height:1.8;white-space:pre-line;"></div>' +
          '<div id="company3d-viewer" style="width:100%;height:330px;border-radius:10px;overflow:hidden;background:#0b1622;display:none;"></div>' +
          '<img id="company3d-poster" alt="صورة الشركة ثلاثية الأبعاد (من Sculta)" style="width:100%;border-radius:10px;display:none;margin-top:8px;">';
        anchor.after(pane);
        const b = zEl('btn-company3d-build');
        if (b) b.onclick = _z45build;
        const v = zEl('btn-company3d-view');
        if (v) v.onclick = _z45openViewer;
        const wire = (id, fn) => { const el = zEl(id); if (el) el.onclick = fn; };
        wire('z45-zoomin', () => _z45dolly(0.72));
        wire('z45-zoomout', () => _z45dolly(1.38));
        wire('z45-camreset', _z45resetCam);
        wire('z45-focus', _z45focusSelected);
        wire('z45-meetall', () => _z45gather(null));
        wire('z45-meetsel', () => _z45gather('selected'));
        wire('z45-return', _z45returnAll);
        wire('z45-tour', _z45tour);
        wire('z45-order-meet', () => _z45sendOrder('meeting'));
        wire('z45-order-one', () => _z45sendOrder('one'));
        wire('z45-visit', _z45doVisit);
        wire('z45-design-go', _z45applyDesign);
        _z45refreshStatus();
        _z46renderRequests();
        _z46harmonySummary();
      }
      async function _z45refreshStatus() {
        const note = zEl('company3d-note');
        try {
          const d = await (await fetch('/api/company/3d/status')).json();
          const s = (d && d.company3d) || {};
          if (s.glb_url) _z45.glbUrl = s.glb_url;
          if (note) note.textContent = s.note_ar || '';
          const poster = zEl('company3d-poster');
          if (poster && s.png_url) { poster.src = s.png_url; poster.style.display = 'block'; }
        } catch (_) { if (note) note.textContent = 'ما قدرتش أفحص حالة المشهد ثلاثي الأبعاد دلوقتي.'; }
      }
      async function _z45build() {
        const note = zEl('company3d-note');
        if (note) note.textContent = '🔨 ببني الشركة ثلاثية الأبعاد بمحرك Sculta على الجهاز…';
        try {
          const d = await (await fetch('/api/company/3d/build', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
          const s = (d && d.company3d) || {};
          if (s.available) {
            if (s.glb_url) _z45.glbUrl = s.glb_url;
            zToast('🏢 الشركة ثلاثية الأبعاد جاهزة — دوس «افتح المشهد» ودور فيها حوالين الموظفين.');
            _z45refreshStatus();
            _z45openViewer();
          } else {
            if (note) note.textContent = s.error_ar || 'البناء ما كملش — جرّب تاني أو ثبّت sculta-3d (npm i -g sculta-3d).';
          }
        } catch (_) { if (note) note.textContent = 'تعذّر البناء دلوقتي — جرّب تاني.'; }
      }
      async function _z45openViewer() {
        const viewer = zEl('company3d-viewer');
        const note = zEl('company3d-note');
        if (!viewer) return;
        if (!_z45.glbUrl) await _z45refreshStatus();
        if (!_z45.glbUrl) { if (note) note.textContent = 'لسه المشهد ما اتبناش — دوس «ابنِ الشركة 3D» الأول.'; return; }
        viewer.style.display = 'block';
        try { await _z45initThree(); }
        catch (_) { viewer.style.display = 'none'; if (note) note.textContent = 'ما قدرتش أحمّل عارض ثلاثي الأبعاد (محتاج إنترنت أول مرة) — الصورة تحت من Sculta نفسه شغالة على طول.'; }
      }
      async function _z45initThree() {
        if (_z45.three) return;
        // Record 51: fresh collections per load (design rebuild resets too)
        _z45.sandboxParts = []; _z45.sandboxBenches = {}; _z45._allByName = {};
        _z45.zone = {}; _z45.placeSay = {}; _z45._homeBase = {};
        if (!document.querySelector('script[type="importmap"]')) {
          const m = document.createElement('script');
          m.type = 'importmap';
          m.textContent = JSON.stringify({ imports: {
            three: 'https://unpkg.com/three@0.160.0/build/three.module.js',
            'three/addons/': 'https://unpkg.com/three@0.160.0/examples/jsm/',
          }});
          document.head.appendChild(m);
        }
        const THREE = await import('three');
        const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
        const { OrbitControls } = await import('three/addons/controls/OrbitControls.js');
        const box = zEl('company3d-viewer');
        const renderer = new THREE.WebGLRenderer({ antialias: true });
        renderer.setSize(box.clientWidth || 800, 330);
        box.appendChild(renderer.domElement);
        const scene = new THREE.Scene();
        scene.background = new THREE.Color('#0b1622');
        const camera = new THREE.PerspectiveCamera(45, (box.clientWidth || 800) / 330, 0.1, 5000);
        camera.position.set(0, 190, 240);
        const controls = new OrbitControls(camera, renderer.domElement);
        controls.target.set(0, 10, 0);
        scene.add(new THREE.AmbientLight(0xffffff, 1.1));
        const dl = new THREE.DirectionalLight(0xffffff, 1.6);
        dl.position.set(120, 220, 140);
        scene.add(dl);
        const loader = new GLTFLoader();
        const gltf = await loader.loadAsync(_z45.glbUrl);
        gltf.scene.traverse((o) => {
          if (o.isMesh) {
            o.material = (o.material || new THREE.MeshStandardMaterial()).clone();
            // Record 51: remember every named part + its canonical spot
            // (drag-to-move bases), and paint the SANDBOX zone apart.
            if (o.name) {
              _z45._allByName[o.name] = o;
              if (!o.userData._base) o.userData._base = o.position.clone();
            }
            if (/^sandbox_/.test(o.name || '')) {
              _z45.sandboxParts.push(o);
              try {
                if (o.name === 'sandbox_pad') { o.material.color.set('#164e63'); o.material.emissive.set('#0e7490'); o.material.emissiveIntensity = 0.45; }
                else if (o.name === 'sandbox_frame' || o.name === 'sandbox_sign') { o.material.color.set('#6d28d9'); o.material.emissive.set('#7c3aed'); o.material.emissiveIntensity = 0.8; }
                else { o.material.color.set('#0f766e'); o.material.emissive.set('#14b8a6'); o.material.emissiveIntensity = 0.55; }
              } catch (_) {}
            }
            const mm = /^e(\d\d)_/.exec(o.name || '');
            if (mm) {
              (_z45.byEmp[mm[1]] = _z45.byEmp[mm[1]] || []).push(o);
            }
            // Record 47: every person is a split body+head pair (primary eNN
            // and assistant aNN) so walks can roll/bob like a cartoon.
            const pm_arm = /^([ea])(\d\d)_(armL|armR)$/.exec(o.name || '');
            if (pm_arm) { _z45._arms = _z45._arms || {}; const ak = pm_arm[1] + pm_arm[2]; _z45._arms[ak] = _z45._arms[ak] || {}; _z45._arms[ak][pm_arm[3]] = o; }
            const pm = /^([ea])(\d\d)_(body|head)$/.exec(o.name || '');
            if (pm) {
              _z45._parts = _z45._parts || {};
              const pk = pm[1] + pm[2];
              _z45._parts[pk] = _z45._parts[pk] || {};
              _z45._parts[pk][pm[3]] = o;
            }
          }
        });
        scene.add(gltf.scene);
        // Record 48: thought-bubble layer floating over the 3D scene —
        // each agent's current thinking in a tiny cartoon bubble (click
        // a bubble to open that agent's full live details).
        try {
          if (getComputedStyle(box).position === 'static') box.style.position = 'relative';
          const layer = document.createElement('div');
          layer.id = 'z45-bubbles';
          layer.style.cssText = 'position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:5;';
          box.appendChild(layer);
          _z45.layer = layer;
          _z45.bubbleEls = {};
          const _sbLabel = document.createElement('div');
          _sbLabel.id = 'z45-sandbox-label';
          _sbLabel.style.cssText = 'position:absolute;transform:translate(-50%,-120%);background:#4c1d95;color:#fff;border-radius:10px;padding:2px 10px;font-size:12px;font-weight:bold;pointer-events:none;box-shadow:0 2px 8px rgba(0,0,0,.4);white-space:nowrap;display:none;';
          _sbLabel.textContent = '🧪 الساند بوكس — البيئة الاختبارية';
          layer.appendChild(_sbLabel);
          _z45.sandboxLabelEl = _sbLabel;
        } catch (_) {}
        scene.updateMatrixWorld(true);
        // Record 46: remember every person's home spot + meeting/rest seats
        // from the REAL loaded geometry (proof against axis conventions).
        const tmpV = new THREE.Vector3();
        // Group each body+head into one walkable unit (primary keyed by
        // numeric desk idx, assistant by 'a'+idx).
        Object.entries(_z45._parts || {}).forEach(([pk, pair]) => {
          if (!pair.body) return;
          const g = new THREE.Group();
          g.name = pk + '_walker';
          pair.body.getWorldPosition(tmpV);
          g.position.copy(tmpV);
          scene.add(g);
          g.attach(pair.body);
          if (pair.head) g.attach(pair.head);
          const _arms = (_z45._arms || {})[pk] || {};
          if (_arms.armL) g.attach(_arms.armL);
          if (_arms.armR) g.attach(_arms.armR);
          const key = pk[0] === 'e' ? parseInt(pk.slice(1), 10) : pk;
          _z45.persons[key] = g;
          _z45.homes[key] = tmpV.clone();
          _z45._homeBase[key] = tmpV.clone();  // Record 51: layout base
        });
        gltf.scene.traverse((o) => {
          const sm = /^meetseat(\d+)$/.exec(o.name || '');
          const sr = /^restseat(\d+)$/.exec(o.name || '');
          if (sm) { o.getWorldPosition(tmpV); _z45.seatsMeet[parseInt(sm[1], 10)] = tmpV.clone(); }
          if (sr) { o.getWorldPosition(tmpV); _z45.seatsRest[parseInt(sr[1], 10)] = tmpV.clone(); }
        });
        // Record 51: sandbox bench spots (where agents stand to work)
        Object.entries(_z45._allByName).forEach(([nm, mesh]) => {
          const bm = /^sandbox_bench(\d)$/.exec(nm);
          if (bm) { mesh.getWorldPosition(tmpV); _z45.sandboxBenches[parseInt(bm[1], 10)] = tmpV.clone(); }
        });
        if (_z45._allByName['sandbox_sign']) {
          _z45._allByName['sandbox_sign'].getWorldPosition(tmpV);
          _z45.sandboxSignPos = tmpV.clone();
        }
        // Record 51: apply the owner's saved drag-moves (per device load)
        try {
          const ld = await (await fetch('/api/company/3d/layout')).json();
          if (ld && ld.ok) { _z45layout = ld.moves || {}; _z45applyLayout(_z45layout); }
        } catch (_) {}
        const ray = new THREE.Raycaster();
        const ptr = new THREE.Vector2();
        let downAt = 0;
        renderer.domElement.addEventListener('pointerdown', () => { downAt = Date.now(); });
        renderer.domElement.addEventListener('pointerup', (ev) => {
          if (Date.now() - downAt > 260) return; // كان سحب تدوير مش نقرة
          const r = renderer.domElement.getBoundingClientRect();
          ptr.x = ((ev.clientX - r.left) / r.width) * 2 - 1;
          ptr.y = -((ev.clientY - r.top) / r.height) * 2 + 1;
          ray.setFromCamera(ptr, camera);
          const hits = ray.intersectObjects(gltf.scene.children, true);
          for (const h of hits) {
            let o = h.object;
            while (o && !/^e\d\d_/.test(o.name || '')) o = o.parent;
            if (o) {
              const emps = ((_z44.company || {}).employees || []);
              const emp = emps[parseInt(/^e(\d\d)_/.exec(o.name)[1], 10)];
              if (emp) { _z45highlight(emp.desk); _z44selectAgent(emp.id); }
              break;
            }
          }
        });
        // Record 51: long-press drag-to-move furniture (owner only)
        let _z45drag = null, _z45pressTimer = null, _z45pressXY = null;
        const _z45floorPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
        function _z45pick(ev) {
          const r = renderer.domElement.getBoundingClientRect();
          ptr.x = ((ev.clientX - r.left) / r.width) * 2 - 1;
          ptr.y = -((ev.clientY - r.top) / r.height) * 2 + 1;
          ray.setFromCamera(ptr, camera);
          const hits = ray.intersectObjects(scene.children, true);
          for (const h of hits) { const u = _z45unitFromMesh(h.object); if (u) return u; }
          return null;
        }
        function _z45floorPt(ev) {
          const r = renderer.domElement.getBoundingClientRect();
          ptr.x = ((ev.clientX - r.left) / r.width) * 2 - 1;
          ptr.y = -((ev.clientY - r.top) / r.height) * 2 + 1;
          ray.setFromCamera(ptr, camera);
          const pt = new THREE.Vector3();
          return ray.ray.intersectPlane(_z45floorPlane, pt) ? pt : null;
        }
        renderer.domElement.addEventListener('pointerdown', (ev) => {
          if (!(typeof state !== 'undefined' && state.isOwner)) return;
          _z45pressXY = [ev.clientX, ev.clientY];
          _z45pressTimer = setTimeout(() => {
            const unit = _z45pick(ev); if (!unit) return;
            const fp = _z45floorPt(ev); if (!fp) return;
            _z45drag = { unit, startPt: fp.clone() };
            controls.enabled = false;
            try { renderer.domElement.setPointerCapture(ev.pointerId); } catch (_) {}
            zToast('🪑 بتحرّك «' + unit.label + '» — اسحبها لمكانها الجديد وسيبها هناك وهتتحفظ.');
          }, 550);
        });
        renderer.domElement.addEventListener('pointermove', (ev) => {
          if (_z45pressXY && Math.hypot(ev.clientX - _z45pressXY[0], ev.clientY - _z45pressXY[1]) > 9) {
            clearTimeout(_z45pressTimer); _z45pressTimer = null;
          }
          if (!_z45drag) return;
          const fp = _z45floorPt(ev); if (!fp) return;
          _z45applyUnit(_z45drag.unit, fp.x - _z45drag.startPt.x, fp.z - _z45drag.startPt.z);
        });
        renderer.domElement.addEventListener('pointerup', (ev) => {
          clearTimeout(_z45pressTimer); _z45pressTimer = null; _z45pressXY = null;
          if (!_z45drag) return;
          const d = _z45drag; _z45drag = null; controls.enabled = true;
          const fp = _z45floorPt(ev);
          const dx = fp ? Math.round(fp.x - d.startPt.x) : 0;
          const dz = fp ? Math.round(fp.z - d.startPt.z) : 0;
          _z45applyUnit(d.unit, dx, dz);
          _z45layout[d.unit.key] = { dx, dz };
          fetch('/api/company/3d/layout', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ moves: { [d.unit.key]: { dx, dz } } }) })
            .then(() => zToast('✅ «' + d.unit.label + '» اتحركت واتحفظ مكانها.'))
            .catch(() => zToast('⚠️ اتحركت على الشاشة بس ما قدرتش أحفظ مكانها.'));
        });
        _z45.three = { THREE, renderer, scene, camera, controls };
        _z45fillVisitTargets();
        const tick = () => {
          const modal = zEl('modal-company');
          if (modal && modal.classList.contains('open') && box.style.display !== 'none') {
            _z45stepTweens();
            _z45sway();
            _z45bubbles();
            _z45syncPlaces(performance.now());
            _z45sandboxLabelTick();
            _z45stepGreet();
            controls.update();
            renderer.render(scene, camera);
          }
          requestAnimationFrame(tick);
        };
        tick();
      }
      function _z45highlight(deskIdx) {
        const key = String(deskIdx).padStart(2, '0');
        Object.entries(_z45.byEmp).forEach(([k, meshes]) => {
          meshes.forEach((mesh) => {
            if (mesh.material && mesh.material.emissive) {
              mesh.material.emissive.set(k === key ? '#7c3aed' : '#000000');
              mesh.material.emissiveIntensity = k === key ? 0.9 : 1;
            }
          });
        });
      }
      // -- Record 51: movable units (office boxes + standalone pieces) --
      const _z45MOVABLE = /^(meettab|meetseat\d+|restsofa|restseat\d+|plant\d+|sandbox_pad|sandbox_frame|sandbox_sign|sandbox_bench\d)$/;
      function _z45unitLabel(key, name) {
        const L = { meettab: 'ترابيزة الاجتماعات', restsofa: 'كنبة الاستراحة', sandbox_pad: 'أرضية الساند بوكس', sandbox_frame: 'هيكل الساند بوكس', sandbox_sign: 'لافتة الساند بوكس' };
        if (L[name]) return L[name];
        if (/^meetseat/.test(name)) return 'كرسي اجتماع';
        if (/^restseat/.test(name)) return 'مقعد استراحة';
        if (/^plant/.test(name)) return 'نبتة';
        if (/^sandbox_bench/.test(name)) return 'منصة شغل في الساند بوكس';
        return 'قطعة الأثاث';
      }
      function _z45resolveUnit(key) {
        const om = /^o(\d\d)$/.exec(key);
        if (om) {
          const nn = om[1];
          const furniture = Object.values(_z45._allByName || {}).filter((m) =>
            new RegExp('^[ea]' + nn + '_(desk|chair|monitor|decor|trophy|deskplant|warn)$').test(m.name || ''));
          const walkers = [parseInt(nn, 10), 'a' + nn].filter((k) => _z45.persons[k]);
          return { key, label: 'مكتب ' + (parseInt(nn, 10) + 1), furniture, walkers };
        }
        const mesh = (_z45._allByName || {})[key];
        if (!mesh) return null;
        return { key, label: _z45unitLabel(key, key), furniture: [mesh], walkers: [] };
      }
      function _z45applyUnit(unit, dx, dz) {
        if (!unit) return;
        (unit.furniture || []).forEach((m) => {
          if (m.userData._base) m.position.set(m.userData._base.x + dx, m.userData._base.y, m.userData._base.z + dz);
        });
        (unit.walkers || []).forEach((k) => {
          const g = _z45.persons[k]; const base = _z45._homeBase[k]; const home = _z45.homes[k];
          if (!g || !base) return;
          g.position.set(base.x + dx, g.position.y, base.z + dz);
          if (home) home.set(base.x + dx, home.y, base.z + dz);
        });
      }
      function _z45applyLayout(moves) {
        Object.entries(moves || {}).forEach(([key, off]) => {
          const unit = _z45resolveUnit(key);
          if (unit) _z45applyUnit(unit, Number(off.dx) || 0, Number(off.dz) || 0);
        });
      }
      function _z45unitFromMesh(mesh) {
        let o = mesh; let name = '';
        while (o) {
          if (/^[ea]\d\d_/.test(o.name || '') || _z45MOVABLE.test(o.name || '')) { name = o.name; break; }
          o = o.parent;
        }
        if (!name) return null;
        const om = /^[ea](\d\d)_/.exec(name);
        if (om) return _z45resolveUnit('o' + om[1]);
        return _z45MOVABLE.test(name) ? _z45resolveUnit(name) : null;
      }
      // -- Record 51: live places — walk agents to sandbox/meeting/rest --
      function _z45sandboxSpot(profile, slot) {
        const benches = _z45.sandboxBenches || {};
        const pi = { work: 0, experiments: 1, media: 2, web: 3 }[profile];
        const base = benches[pi != null ? pi : 0] || benches[0];
        if (!base || !_z45.three) return null;
        const offs = [[0, 10], [12, 10], [-12, 10], [0, 19], [12, 19], [-12, 19], [24, 10], [-24, 10], [0, 2], [12, 2], [-12, 2]];
        const o = offs[slot % offs.length];
        return base.clone().add(new _z45.three.THREE.Vector3(o[0], 0, o[1]));
      }
      let _z45lastSync = 0;
      function _z45syncPlaces(now) {
        if (!_z45.three || now - _z45lastSync < 1200) return;
        _z45lastSync = now;
        const emps = ((_z44.company || {}).employees || []);
        if (!emps.length) return;
        _z45.zone = _z45.zone || {}; _z45.placeSay = _z45.placeSay || {};
        const slotCount = {};
        const targets = [];
        emps.forEach((e, idx) => {
          targets.push({ key: idx, place: e.place || 'desk', profile: e.place_profile || '', reason: e.place_reason_ar || '', name: e.name || '' });
          targets.push({ key: 'a' + idx, place: e.assistant_place || 'desk', profile: e.assistant_place_profile || '', reason: e.assistant_place_reason_ar || '', name: 'مساعد ' + (e.name || '') });
        });
        const slotOf = (bk) => { slotCount[bk] = (slotCount[bk] || 0) + 1; return slotCount[bk] - 1; };
        targets.forEach((tg) => {
          const cur = _z45.zone[tg.key] || 'desk';
          if (tg.place === cur) return;
          if (_z45.tweens.some((tw) => String(tw.idx) === String(tg.key))) return;
          const mesh = _z45.persons[tg.key]; if (!mesh) return;
          let target = null, sayWalk = '', sayHere = '';
          if (tg.place === 'sandbox') {
            target = _z45sandboxSpot(tg.profile, slotOf('sb:' + (tg.profile || 'work')));
            const pl = { work: 'الشغل الحقيقي', experiments: 'التجارب', media: 'الوسائط والتصميم', web: 'البحث والويب' }[tg.profile] || 'الشغل';
            sayWalk = '🧪 ' + tg.name + ' رايح الساند بوكس (' + pl + ')' + (tg.reason ? ' عشان: ' + tg.reason : '');
            sayHere = '🧪 في الساند بوكس (' + pl + '): ' + (tg.reason || 'بيجرّب شغل');
          } else if (tg.place === 'meeting') {
            target = _z45seatPos(slotOf('meet'));
            sayWalk = '🏛 ' + tg.name + ' رايح قاعة الاجتماع' + (tg.reason ? ' عشان: ' + tg.reason : '');
            sayHere = '🏛 في الاجتماع: ' + (tg.reason || 'في اجتماع');
          } else if (tg.place === 'rest') {
            const rs = _z45.seatsRest.filter(Boolean);
            target = rs.length ? (rs[slotOf('rest')] || rs[0]) : null;
            sayWalk = '🛋 ' + tg.name + ' رايح الاستراحة';
            sayHere = '🛋 بيستريح' + (tg.reason ? ': ' + tg.reason : '');
          } else {
            target = _z45.homes[tg.key];
            sayWalk = '↩ ' + tg.name + ' راجع مكتبه';
          }
          if (!target) return;
          target = target.clone(); target.y = mesh.position.y;
          _z45.zone[tg.key] = tg.place;
          _z45.placeSay[tg.key] = { text: sayWalk, until: Date.now() + 45000 };
          const hereTxt = sayHere;
          _z45walkTo(tg.key, target, () => {
            if (hereTxt) _z45.placeSay[tg.key] = { text: hereTxt, until: Date.now() + 25000 };
            else delete _z45.placeSay[tg.key];
          });
        });
      }
      function _z45sandboxLabelTick() {
        const el = _z45.sandboxLabelEl;
        if (!el || !_z45.three || !_z45.sandboxSignPos || !_z45.layer) return;
        const cam = _z45.three.camera;
        const v = _z45.sandboxSignPos.clone(); v.y += 44; v.project(cam);
        if (v.z > 1) { el.style.display = 'none'; return; }
        el.style.display = '';
        el.style.left = ((v.x * 0.5 + 0.5) * (_z45.layer.clientWidth || 800)) + 'px';
        el.style.top = ((-v.y * 0.5 + 0.5) * (_z45.layer.clientHeight || 330)) + 'px';
      }
      // -- Record 46: live control of the 3D company (walks, meeting, tour) --
      function _z45ensureViewer(fn) {
        if (!_z45.glbUrl) { _z45refreshStatus(); }
        _z45openViewer().then(() => { if (_z45.three) fn(); else zToast('افتح المشهد ثلاثي الأبعاد الأول من الزر فوق.'); }).catch(() => zToast('افتح المشهد ثلاثي الأبعاد الأول من الزر فوق.'));
      }
      function _z45dolly(f) {
        _z45ensureViewer(() => {
          const t = _z45.three; const dir = t.camera.position.clone().sub(t.controls.target);
          const len = Math.max(30, dir.length() * f);
          dir.setLength(len);
          t.camera.position.copy(t.controls.target).add(dir);
        });
      }
      function _z45resetCam() {
        _z45ensureViewer(() => {
          const t = _z45.three;
          t.controls.target.set(0, 10, 0);
          t.camera.position.set(0, 190, 240);
        });
      }
      function _z45focusSelected() {
        _z45ensureViewer(() => {
          const emps = ((_z44.company || {}).employees || []);
          const idx = emps.findIndex((e) => e.id === _z44.selectedAgent);
          const home = idx >= 0 ? _z45.homes[idx] : null;
          if (!home) { zToast('اختار موظف الأول من قايمة الأسماء.'); return; }
          const t = _z45.three;
          const cur = _z45.persons[idx] ? _z45.persons[idx].position : home;
          t.controls.target.copy(cur);
          t.camera.position.set(cur.x + 40, cur.y + 55, cur.z + 70);
        });
      }
      function _z45walkTo(idx, target, done) {
        const mesh = _z45.persons[idx];
        if (!mesh || !target) { if (done) done(); return; }
        const THREE = _z45.three.THREE;
        const from = mesh.position.clone();
        const to = target.clone();
        const dist = from.distanceTo(to);
        const dur = Math.max(700, Math.min(5200, dist * 16));
        _z45.tweens.push({ mesh, idx, from, to, start: performance.now(), dur, done });
      }
      function _z45stepTweens() {
        if (!_z45.tweens.length) return;
        const now = performance.now();
        _z45.tweens = _z45.tweens.filter((tw) => {
          const t = Math.min(1, (now - tw.start) / tw.dur);
          tw.mesh.position.lerpVectors(tw.from, tw.to, t);
          // Record 47 cartoon leg-walk: bouncy steps — body rolls side to
          // side, knees-up bob twice per stride, head counters the roll.
          const stepPh = now / 115 + (typeof tw.idx === 'number' ? tw.idx : 3);
          const roll = Math.sin(stepPh) * 0.15;
          tw.mesh.position.y = tw.from.y + (tw.to.y - tw.from.y) * t
            + Math.abs(Math.sin(stepPh)) * 1.7 + Math.sin(Math.PI * t) * 1.2;
          tw.mesh.rotation.z = roll;
          tw.mesh.rotation.x = Math.sin(stepPh * 2) * 0.06 + 0.05;
          tw.mesh.traverse((c) => {
            if (/_head$/.test(c.name || '')) c.rotation.z = -roll * 0.75;
            // Record 48: arms swing opposite to the stride (cartoon walk)
            if (/_armL$/.test(c.name || '')) c.rotation.x = Math.sin(stepPh) * 0.55;
            if (/_armR$/.test(c.name || '')) c.rotation.x = -Math.sin(stepPh) * 0.55;
          });
          if (t >= 1) {
            tw.mesh.rotation.x = 0; tw.mesh.rotation.z = 0;
            tw.mesh.traverse((c) => {
              if (/_head$/.test(c.name || '')) c.rotation.z = 0;
              if (/_arm[LR]$/.test(c.name || '')) c.rotation.x = 0;
            });
            if (tw.done) tw.done(); return false;
          }
          return true;
        });
      }
      function _z45sway() {
        const emps = ((_z44.company || {}).employees || []);
        const now = performance.now();
        emps.forEach((e, idx) => {
          const mesh = _z45.persons[idx];
          if (!mesh) return;
          const walking = _z45.tweens.some((tw) => tw.idx === idx);
          if (!walking) {
            mesh.rotation.x = e.working ? Math.sin(now / 620 + idx * 1.7) * 0.035 : 0;
            // Record 48: hands type while he works, rest when idle
            mesh.traverse((c) => {
              if (/_armL$/.test(c.name || '')) c.rotation.x = e.working ? Math.sin(now / 180 + idx) * 0.35 : 0;
              if (/_armR$/.test(c.name || '')) c.rotation.x = e.working ? -Math.sin(now / 180 + idx) * 0.35 : 0;
            });
          }
        });
        // Record 51: assistants type while inside the sandbox
        emps.forEach((e2, idx2) => {
          const am = _z45.persons['a' + idx2]; if (!am) return;
          const walkingA = _z45.tweens.some((tw) => String(tw.idx) === 'a' + idx2);
          const inSb = ((_z45.zone || {})['a' + idx2] || 'desk') === 'sandbox';
          if (!walkingA) am.traverse((c) => { if (/_arm[LR]$/.test(c.name || '')) c.rotation.x = inSb ? Math.sin(now / 180 + idx2) * 0.35 : 0; });
        });
      }
      // -- Record 48: thought bubbles + handshake greeting ---------------
      function _z45bubbles() {
        if (!_z45.layer || !_z45.three) return;
        const THREE = _z45.three.THREE;
        const cam = _z45.three.camera;
        const emps = ((_z44.company || {}).employees || []);
        const now = Date.now();
        const v = new THREE.Vector3();
        emps.forEach((e, idx) => {
          const mesh = _z45.persons[idx];
          if (!mesh) return;
          const greetForMe = _z45.greet && _z45.greet.until > now && _z45.greet.idxs.includes(idx);
          const say51 = (_z45.placeSay || {})[idx];
          const zone51 = (_z45.zone || {})[idx] || 'desk';
          if (!e.working && !greetForMe && !(say51 && say51.until > now) && zone51 === 'desk') {
            const old = _z45.bubbleEls[idx];
            if (old) old.style.display = 'none';
            return;
          }
          let b = _z45.bubbleEls[idx];
          if (!b) {
            b = document.createElement('button');
            b.type = 'button';
            b.style.cssText = 'position:absolute;transform:translate(-50%,-115%);background:#fff;color:#12324a;border:1px solid #bcd8ee;border-radius:12px;padding:2px 8px;font-size:11px;pointer-events:auto;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.35);white-space:nowrap;max-width:190px;overflow:hidden;text-overflow:ellipsis;';
            b.onclick = () => { _z45highlight(e.desk); _z44selectAgent(e.id); };
            _z45.layer.appendChild(b);
            _z45.bubbleEls[idx] = b;
          }
          let txt;
          if (greetForMe) txt = '🤝 ' + (_z45.greet.idxs[0] === idx ? _z45.greet.text : 'تمام!') .slice(0, 44);
          else if (say51 && say51.until > now) txt = String(say51.text || '').slice(0, 52);
          else txt = '💭 ' + (e.current_task || 'بيشتغل…').slice(0, 36);
          if (b._t !== txt) { b.textContent = txt; b._t = txt; }
          _z45._bv = _z45._bv || new THREE.Vector3();
          mesh.getWorldPosition(_z45._bv);
          _z45._bv.y += 30;
          _z45._bv.project(cam);
          if (_z45._bv.z > 1) { b.style.display = 'none'; return; }
          const w = _z45.layer.clientWidth || 800, h = _z45.layer.clientHeight || 330;
          b.style.display = '';
          b.style.left = ((_z45._bv.x * 0.5 + 0.5) * w) + 'px';
          b.style.top = ((-_z45._bv.y * 0.5 + 0.5) * h) + 'px';
        });
        // Record 51: assistants get reason bubbles too (sandbox etc.)
        emps.forEach((e51, idx51) => {
          const ak = 'a' + idx51;
          const mesh = _z45.persons[ak]; if (!mesh) return;
          const say = (_z45.placeSay || {})[ak];
          const zone = (_z45.zone || {})[ak] || 'desk';
          let b = _z45.bubbleEls[ak];
          let txt = '';
          if (say && say.until > now) txt = String(say.text || '').slice(0, 52);
          else if (zone === 'sandbox') txt = '🧪 في الساند بوكس';
          else if (zone !== 'desk') txt = 'في ' + (zone === 'meeting' ? 'الاجتماع' : 'الاستراحة');
          if (!txt) { if (b) b.style.display = 'none'; return; }
          if (!b) {
            b = document.createElement('button');
            b.type = 'button';
            b.style.cssText = 'position:absolute;transform:translate(-50%,-115%);background:#ecfdf5;color:#065f46;border:1px solid #6ee7b7;border-radius:12px;padding:2px 8px;font-size:11px;pointer-events:auto;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.35);white-space:nowrap;max-width:190px;overflow:hidden;text-overflow:ellipsis;';
            b.onclick = () => { _z45highlight(e51.desk); _z44selectAgent(e51.id); };
            _z45.layer.appendChild(b);
            _z45.bubbleEls[ak] = b;
          }
          if (b._t !== txt) { b.textContent = txt; b._t = txt; }
          _z45._bv = _z45._bv || new THREE.Vector3();
          mesh.getWorldPosition(_z45._bv);
          _z45._bv.y += 30;
          _z45._bv.project(cam);
          if (_z45._bv.z > 1) { b.style.display = 'none'; return; }
          const w = _z45.layer.clientWidth || 800, h = _z45.layer.clientHeight || 330;
          b.style.display = '';
          b.style.left = ((_z45._bv.x * 0.5 + 0.5) * w) + 'px';
          b.style.top = ((-_z45._bv.y * 0.5 + 0.5) * h) + 'px';
        });
      }
      function _z45greet(idxA, idxB, text) {
        // Record 48: two agents meet → both raise their hands, hop a
        // friendly handshake bounce, and their talk bubble shows the ask.
        _z45.greet = { idxs: [idxA, idxB], text: String(text || ''), until: Date.now() + 5200, bases: {} };
        [idxA, idxB].forEach((k) => {
          const m = _z45.persons[k];
          if (m) _z45.greet.bases[k] = m.position.y;
        });
      }
      function _z45stepGreet() {
        const g = _z45.greet;
        if (!g) return;
        const now = Date.now();
        g.idxs.forEach((k) => {
          const m = _z45.persons[k];
          if (!m) return;
          if (now < g.until) {
            const base = g.bases[k] != null ? g.bases[k] : m.position.y;
            m.position.y = base + Math.abs(Math.sin(now / 150)) * 2.0;
            m.traverse((c) => {
              if (/_arm[LR]$/.test(c.name || '')) c.rotation.x = -1.05;
              if (/_head$/.test(c.name || '')) c.rotation.z = Math.sin(now / 220) * 0.12;
            });
          } else {
            if (g.bases[k] != null) m.position.y = g.bases[k];
            m.traverse((c) => {
              if (/_arm[LR]$/.test(c.name || '')) c.rotation.x = 0;
              if (/_head$/.test(c.name || '')) c.rotation.z = 0;
            });
          }
        });
        if (now >= g.until) _z45.greet = null;
      }
      function _z45fillVisitTargets() {
        const sel = zEl('z45-visit-target');
        const emps = ((_z44.company || {}).employees || []);
        if (!sel || !emps.length) return;
        sel.innerHTML = emps.map((e, i) => '<option value="' + i + '">' + esc(e.icon || '🧑') + ' ' + esc(e.name) + '</option>').join('');
      }
      function _z45seatPos(i) {
        const seats = _z45.seatsMeet.filter(Boolean);
        if (seats.length && i < seats.length) return seats[i];
        if (!seats.length) return null;
        const base = seats[0];
        return base.clone().add(new _z45.three.THREE.Vector3((i - seats.length) * 14, 0, 26));
      }
      function _z45gather(mode) {
        _z45ensureViewer(() => {
          const emps = ((_z44.company || {}).employees || []);
          if (!emps.length) return;
          let who = emps.map((_, i) => i);
          if (mode === 'selected') {
            const idx = emps.findIndex((e) => e.id === _z44.selectedAgent);
            if (idx < 0) { zToast('اختار موظف الأول من قايمة الأسماء.'); return; }
            who = [idx];
          }
          _z45.meeting = new Set(who);
          who.forEach((idx, k) => {
            _z45walkTo(idx, _z45seatPos(k), () => {
              if (k === who.length - 1) zToast('🏛 الموظفون وصلوا قاعة الاجتماع ومستنيين أوامرك تحت.');
            });
          });
          _z44refreshCompany();
        });
      }
      function _z45returnAll() {
        _z45ensureViewer(() => {
          Object.keys(_z45.persons).forEach((idx) => {
            const home = _z45.homes[idx];
            const kk = /^\d+$/.test(idx) ? parseInt(idx, 10) : idx;
            if (home) _z45walkTo(kk, home);
          });
          _z45.meeting = new Set();
          zToast('↩ الكل راجع مكتبه.');
        });
      }
      async function _z45sendPlace(agentId, assistant, place, profile, reason) {
        try {
          const d = await (await fetch('/api/company/place', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ agent_id: agentId, assistant: !!assistant, place, profile: profile || '', reason_ar: String(reason || '').slice(0, 120) }) })).json();
          zToast(d.report_ar || (d.ok ? '✅ اتنقل.' : 'ما قدرتش أنقله.'));
          _z44refreshCompany();
        } catch (_) { zToast('ما قدرتش أنقل الوكيل دلوقتي.'); }
      }
      async function _z45postTask(agentId, task) {
        try {
          await fetch('/api/company/task', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ agent_id: agentId, task }) });
        } catch (_) {}
      }
      function _z45sendOrder(scope) {
        const inp = zEl('z45-order-txt');
        const txt = inp ? inp.value.trim() : '';
        const emps = ((_z44.company || {}).employees || []);
        if (!txt) { zToast('اكتب الأمر الأول في الخانة.'); return; }
        if (scope === 'meeting') {
          if (!_z45.meeting.size) { zToast('لسه مفيش اجتماع — اجمع الموظفين الأول.'); return; }
          _z45.meeting.forEach((idx) => _z45postTask(emps[idx].id, 'في الاجتماع: ' + txt));
          zToast('📣 الأمر وصل للمجتمعين (' + _z45.meeting.size + '): «' + txt + '»');
        } else {
          const sel = emps.find((e) => e.id === _z44.selectedAgent);
          if (!sel) { zToast('اختار موظف الأول من قايمة الأسماء.'); return; }
          _z45postTask(sel.id, txt);
          zToast('📣 الأمر وصل لـ«' + sel.name + '»: «' + txt + '»');
        }
        _z44refreshCompany();
      }
      function _z45doVisit() {
        _z45ensureViewer(() => {
          const emps = ((_z44.company || {}).employees || []);
          const fromIdx = emps.findIndex((e) => e.id === _z44.selectedAgent);
          const sel = zEl('z45-visit-target');
          const toIdx = sel ? parseInt(sel.value, 10) : -1;
          if (fromIdx < 0 || toIdx < 0 || toIdx === fromIdx) { zToast('اختار موظف (المُرسِل) وموظف تاني (المكتب المطلوب).'); return; }
          const home = _z45.homes[toIdx];
          if (!home) return;
          const target = home.clone(); target.z += 9;
          _z45walkTo(fromIdx, target, () => {
            _z45postTask(emps[fromIdx].id, 'عند مكتب ' + emps[toIdx].name + ' للمراجعة/التسليم');
            _z45postTask(emps[toIdx].id, 'بيستلم من ' + emps[fromIdx].name + ' عند مكتبه');
            zToast('🚪 «' + emps[fromIdx].name + '» وصل مكتب «' + emps[toIdx].name + '».');
            setTimeout(() => { const h = _z45.homes[fromIdx]; if (h) _z45walkTo(fromIdx, h); }, 2600);
          });
          _z44refreshCompany();
        });
      }
      function _z45tour() {
        _z45ensureViewer(() => {
          const emps = ((_z44.company || {}).employees || []);
          const inspIdx = emps.findIndex((e) => e.id === 'hrevaluator');
          const out = zEl('company3d-tour');
          if (inspIdx < 0) { zToast('مراقب المكاتب مش موجود في الشركة!'); return; }
          let k = 0;
          const lines = ['🕵 جولة مراقب المكاتب بدأت — بيلف على المكاتب واحد واحد…'];
          const step = () => {
            if (k >= emps.length) {
              const needs = emps.filter((e) => e.score !== null && e.score < 65);
              lines.push('📋 تقرير الجولة:');
              lines.push('• الموظفون اللي محتاجين دعم/مراجعة (تقييمهم أقل من ٦٥٪): ' +
                (needs.length ? needs.map((e) => e.name + ' (' + e.score + '%)').join('، ') : 'مفيش — الكل ماشي كويس.'));
              lines.push('• اللي شغالين دلوقتي: ' + emps.filter((e) => e.working).length + ' من ' + emps.length + '.');
              lines.push('✅ الجولة خلصت — مراقب المكاتب رجع مكتبه.');
              if (out) out.textContent = lines.join('\n');
              const h = _z45.homes[inspIdx]; if (h) _z45walkTo(inspIdx, h);
              zToast('📋 تقرير جولة مراقب المكاتب جاهز تحت المشهد.');
              return;
            }
            const idx = k; k += 1;
            if (idx === inspIdx) { step(); return; }
            const e = emps[idx];
            const home = _z45.homes[idx];
            if (!home) { step(); return; }
            const stand = home.clone(); stand.z += 10;
            _z45walkTo(inspIdx, stand, () => {
              _z44selectAgent(e.id);
              lines.push('• مكتب «' + e.name + '»: ' + (e.working ? ('شغال: ' + (e.current_task || '')) : 'جاهز على مكتبه') +
                ' — التقييم: ' + (e.score !== null ? e.score + '% (' + e.level + ')' : 'لسه بيتقيّم'));
              if (out) out.textContent = lines.join('\n');
              setTimeout(step, 900);
            });
          };
          step();
        });
      }
      async function _z45applyDesign() {
        const inp = zEl('z45-design-txt');
        const txt = inp ? inp.value.trim() : '';
        if (!txt) { zToast('اكتب تعديل التصميم الأول.'); return; }
        const note = zEl('company3d-note');
        if (note) note.textContent = '🎨 بطبّق تعديل التصميم وببني المكتب من جديد بـSculta…';
        try {
          const d = await (await fetch('/api/company/3d/design', { method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ instruction_ar: txt }) })).json();
          zToast(d.report_ar || 'تم.');
          if (note && d.report_ar) note.textContent = d.report_ar;
          _z45.three = null; _z45.persons = {}; _z45.homes = {}; _z45.seatsMeet = []; _z45.seatsRest = []; _z45.byEmp = {};
          const viewer = zEl('company3d-viewer');
          if (viewer) { viewer.innerHTML = ''; viewer.style.display = 'none'; }
          _z45refreshStatus();
        } catch (_) { zToast('تعذّر تطبيق تعديل التصميم دلوقتي.'); }
      }
      async function _z46renderRequests() {
        const box = zEl('company3d-requests');
        if (!box) return;
        try {
          const d = await (await fetch('/api/company/requests')).json();
          const reqs = (d && d.requests) || [];
          if (!reqs.length) { box.innerHTML = ''; return; }
          box.innerHTML = '<strong>📬 طلبات من الموظفين محتاجة قرارك:</strong>';
          reqs.slice(0, 6).forEach((r) => {
            const row = document.createElement('div');
            row.style.cssText = 'border:1px solid var(--border);border-radius:10px;padding:8px 10px;margin-top:6px;line-height:1.7;';
            row.innerHTML = '<strong>' + esc(r.title_ar || '') + '</strong><br><span class="small-muted">' + esc(r.detail_ar || '') + '</span><br>' +
              '<button type="button" class="btn-primary">✅ موافق — كمّل</button> ' +
              '<button type="button" class="btn-secondary">🛠 لا — عدّل</button> ' +
              '<input type="text" class="field-input" style="width:45%;display:inline-block;" placeholder="ملحوظة تصحيح (اختياري)…">';
            const btns = row.querySelectorAll('button');
            const note = row.querySelector('input');
            btns[0].onclick = () => _z46decide(r.id, true, note.value.trim());
            btns[1].onclick = () => _z46decide(r.id, false, note.value.trim());
            box.appendChild(row);
          });
        } catch (_) {}
      }
      async function _z46decide(id, approve, note) {
        try {
          const d = await (await fetch('/api/company/request/decide', { method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id, approve: !!approve, note_ar: note || '' }) })).json();
          zToast((d && d.report_ar) || (approve ? '✅ وافقنا.' : '🛠️ اتبعت التصحيح.'));
          _z46renderRequests();
          _z44refreshCompany();
        } catch (_) { zToast('تعذّر تسجيل القرار دلوقتي.'); }
      }
      async function _z46harmonySummary() {
        const box = zEl('company3d-harmony');
        if (!box) return;
        try {
          const d = await (await fetch('/api/company/harmony')).json();
          const h = (d && d.harmony) || {};
          if (!h.ok) return;
          const usage = Object.entries(h.key_usage || {}).map(([k, v]) => k + ': ' + v + ' مرة').join('، ');
          box.innerHTML = '🤝 <strong>تناغم الوكلاء:</strong> ' + h.total_agents + ' وكيلًا (' + h.primaries + ' أساسي + ' + h.assistants + ' مساعد) — ' +
            'زميل يوزّع المهام والأساسي يقود والمساعد يساعد والمراجعون يصلّحوا أخطاء بعضهم. ' +
            'مفاتيح النماذج بالتناوب الأقل استخدامًا: ' + esc(usage || 'لسه مفيش استخدام مسجل') + '.';
        } catch (_) {}
      }
      // -- Record 46: THE name place (clear fixed spot, save once, locked) --
      const _z46name = { injected: false, wasOpen: false };
      function _z46injectNameBlock() {
        const card = zEl('settings-auth-card');
        if (!card || _z46name.injected) return;
        _z46name.injected = true;
        const box = document.createElement('div');
        box.id = 'myname-box';
        box.style.cssText = 'border:1px solid var(--border);border-radius:12px;padding:10px 12px;margin:10px 0;line-height:1.7;';
        box.innerHTML =
          '<strong>👤 اسمي عند زميل</strong> — اكتب اسمك هنا بالظبط ودوس «احفظ اسمي»: زميل هيحفظه تحت حسابك هو ويناديك بيه على طول، ومش هيتلخبط باسم المالك دووز ولا باسم أي مستخدم تاني أبدًا. وتقدر تعدّله في أي وقت من نفس المكان. إنت بنفسك بس اللي تقدر تعدّله من حسابك — محدش تاني يقدر يغيره عنك.<br>' +
          '<input id="myname-input" class="field-input" type="text" placeholder="اكتب اسمك هنا…" style="margin-top:6px;">' +
          '<button id="myname-save" type="button" class="btn-primary" style="margin-top:6px;">💾 احفظ اسمي</button>' +
          '<div id="myname-state" class="small-muted" style="margin-top:6px;">جاري فحص اسمك المحفوظ…</div>';
        const row = card.querySelector('.card-row');
        if (row) row.after(box); else card.prepend(box);
        const save = zEl('myname-save');
        if (save) save.onclick = _z46saveName;
        _z46refreshName();
      }
      async function _z46refreshName() {
        const input = zEl('myname-input');
        const state = zEl('myname-state');
        const save = zEl('myname-save');
        try {
          const d = await (await fetch('/api/profile/name')).json();
          if (!d || !d.ok) { if (state) state.textContent = (d && d.error) || 'سجّل دخولك الأول عشان تحفظ اسمك.'; return; }
          if (input) {
            input.value = d.name || '';
            input.disabled = !!d.locked;
            input.placeholder = d.locked ? ('اسمك المحفوظ: ' + d.name) : 'اكتب اسمك هنا…';
          }
          if (save) save.style.display = d.locked ? 'none' : '';
          if (state) state.textContent = d.name
            ? ('✅ اسمك عند زميل دلوقتي: «' + d.name + '» — هناديك بيه؛ عدّله في أي وقت من هنا من حسابك إنت بس.')
            : 'لسه ما تحفظش اسمك عند زميل — اكتبه ودوس «احفظ اسمي».';
        } catch (_) { if (state) state.textContent = 'تعذّر فحص الاسم المحفوظ دلوقتي.'; }
      }
      async function _z46saveName() {
        const input = zEl('myname-input');
        const state = zEl('myname-state');
        const name = input ? input.value.trim() : '';
        if (name.length < 2) { if (state) state.textContent = 'اكتب اسمك الكامل الأول (حرفين على الأقل).'; return; }
        try {
          const d = await (await fetch('/api/profile/name', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name }) })).json();
          if (d && d.ok) { _z46refreshName(); zToast(d.report_ar || '✅ اتحفظ اسمك عند زميل.'); }
          else { if (state) state.textContent = (d && (d.error_ar || d.error)) || 'ما قدرتش أحفظ الاسم.'; _z46refreshName(); }
        } catch (_) { if (state) state.textContent = 'تعذّر الحفظ دلوقتي — جرّب تاني.'; }
      }
      setInterval(() => {
        const m = zEl('modal-settings');
        if (!m) return;
        const open = m.classList.contains('open');
        if (open && !_z46name.wasOpen) { _z46injectNameBlock(); _z46refreshName(); }
        _z46name.wasOpen = open;
      }, 900);
      if (_cOpen) _cOpen.onclick = () => { openZModal('modal-company'); _z47injectBlocks(); _z47refreshComms(); _z47refreshLoad(); _z47refreshDevices(); _z44refreshCompany(); _z44startCanvas(); };
      const _connOpen = zEl('btn-connections-open');
      if (_connOpen) _connOpen.onclick = () => { openZModal('modal-connections'); _z44refreshConnections(); };
      const _styleOpen = zEl('btn-style-open');
      if (_styleOpen) _styleOpen.onclick = () => { openZModal('modal-style'); _z44loadStyle(); };
      const _langBtn = zEl('btn-lang-switch');
      if (_langBtn) _langBtn.onclick = () => _z44saveStyle({ lang: _z44.prefs.lang === 'en' ? 'ar-EG' : 'en' });
      const _cRefresh = zEl('btn-company-refresh');
      if (_cRefresh) _cRefresh.onclick = () => _z44refreshCompany();
      const _cOk = zEl('btn-company-success');
      if (_cOk) _cOk.onclick = () => _z44recordResult(true);
      const _cFail = zEl('btn-company-fail');
      if (_cFail) _cFail.onclick = () => _z44recordResult(false);
      const _connRefresh = zEl('btn-connections-refresh');
      if (_connRefresh) _connRefresh.onclick = () => _z44refreshConnections();
      const _planBtn = zEl('btn-training-plan');
      if (_planBtn) _planBtn.onclick = () => _z44refreshCandidates();
      const _cv = zEl('company-canvas');
      if (_cv) _cv.addEventListener('click', (ev) => {
        const r = _cv.getBoundingClientRect();
        const sx = _cv.width / Math.max(1, r.width), sy = _cv.height / Math.max(1, r.height);
        const px = (ev.clientX - r.left) * sx, py = (ev.clientY - r.top) * sy;
        const hit = _z44.desks.find((d) => px >= d.x && px <= d.x + d.w && py >= d.y && py <= d.y + d.h);
        if (hit) _z44selectAgent(hit.id);
      });
      // when the training modal opens, also load today's candidates
      const _tOpen44 = zEl('btn-training-open');
      if (_tOpen44) _tOpen44.addEventListener('click', () => _z44refreshCandidates());
      // apply the saved style/language on boot (default = untouched)
      _z44loadStyle();
    })();
