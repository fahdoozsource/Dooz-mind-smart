/* ZiMiL v2.8.4 Hub Frontend (`ui/v250-hub.js`) — clean, zero-dependency, RTL Arabic. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  async function api(url, opts = {}) {
    const res = await fetch(url, { headers: { 'Content-Type': 'application/json' }, ...opts });
    return res.json();
  }

  document.querySelectorAll('.tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach((b) => b.classList.toggle('active', b === btn));
      document.querySelectorAll('.pane').forEach((p) => p.classList.toggle('hidden', p.id !== 'pane-' + btn.dataset.tab));
      const t = btn.dataset.tab;
      if (t === 'matrix') loadMatrices();
      if (t === 'hyp') loadHypotheses();
      if (t === 'rem') loadReminders();
      if (t === 'ws') { loadWorkspaces(); loadFlashcards(); }
      if (t === 'health') loadHealth();
    });
  });

  // #1 Weighted Decision Matrix
  async function loadMatrices() {
    const d = await api('/api/decision/matrix');
    const el = $('mx-list');
    if (!d.ok || !d.items?.length) { el.innerHTML = '<span class="muted">لسه مفيش مقارنات محفوظة.</span>'; return; }
    el.innerHTML = d.items.map((m) => `
      <div class="item">
        <div><strong>${esc(m.title)}</strong><div class="muted">${esc(m.summary || '')}</div></div>
        <button class="btn bad" data-del-mx="${m.id}">حذف</button>
      </div>`).join('');
    el.querySelectorAll('[data-del-mx]').forEach((b) => b.onclick = async () => { await api('/api/decision/matrix?id=' + b.dataset.delMx, { method: 'DELETE' }); loadMatrices(); });
  }
  $('btn-mx-run').onclick = async () => {
    const criteria = $('mx-crit').value.split('\n').map((l) => l.trim()).filter(Boolean).map((l) => {
      const [name, w] = l.split(':');
      return { name: (name || '').trim(), weight: Number(w || 1) };
    });
    const options = $('mx-opts').value.split('\n').map((l) => l.trim()).filter(Boolean).map((l) => {
      const [name, rest] = l.split('|');
      const scores = {};
      (rest || '').split(',').forEach((kv) => {
        const [k, v] = kv.split('=');
        if (k) scores[k.trim()] = Number(v || 5);
      });
      return { name: (name || '').trim(), scores };
    });
    const d = await api('/api/decision/matrix', { method: 'POST', body: JSON.stringify({ title: $('mx-title').value, criteria, options }) });
    $('mx-out').innerHTML = d.ok
      ? `<div class="pill ok">${esc(d.summary)}</div>` + (d.ranked || []).map((r, i) => `<div class="item"><span>#${i + 1} <strong>${esc(r.name)}</strong></span><span class="pill">${r.total}/10</span></div>`).join('')
      : `<div class="pill bad">${esc(d.error)}</div>`;
    if (d.ok) loadMatrices();
  };

  // #2 Hypothesis Log
  async function loadHypotheses() {
    const d = await api('/api/hypotheses');
    if (!d.ok) return;
    const c = d.calibration || {};
    $('hy-cal-box').innerHTML = `<h3>مقياس صدق توقعاتك</h3>
      <div class="row3">
        <div><div class="kpi">${c.resolved_count || 0}</div><div class="muted">فرضيات مراجعة</div></div>
        <div><div class="kpi">${c.hit_rate_pct ?? '—'}%</div><div class="muted">نسبة النجاح الفعلية</div></div>
        <div><div class="kpi">${c.brier_accuracy_pct ?? '—'}%</div><div class="muted">دقة المعايرة</div></div>
      </div><div class="muted" style="margin-top:6px;">${esc(c.bias_note || '')}</div>`;
    const el = $('hy-list');
    el.innerHTML = (d.items || []).map((h) => `
      <div class="item">
        <div>
          <strong>${esc(h.statement)}</strong>
          <div class="muted">ثقة: ${h.confidence_pct}% ${h.review_date ? '• مراجعة: ' + esc(h.review_date) : ''} ${h.status === 'resolved' ? '• <span class="pill ok">' + esc(h.outcome) + '</span>' : ''}</div>
        </div>
        <div style="display:flex;gap:4px;flex-wrap:wrap;">
          ${h.status === 'open' ? `<button class="btn ok" data-res="${h.id}:hit">صح ✓</button><button class="btn sec" data-res="${h.id}:partial">جزئي</button><button class="btn bad" data-res="${h.id}:miss">غلط ✕</button>` : ''}
        </div>
      </div>`).join('') || '<span class="muted">مفيش فرضيات لسه.</span>';
    el.querySelectorAll('[data-res]').forEach((b) => b.onclick = async () => {
      const [id, outcome] = b.dataset.res.split(':');
      await api('/api/hypotheses/resolve', { method: 'POST', body: JSON.stringify({ id: Number(id), outcome }) });
      loadHypotheses();
    });
  }
  $('btn-hy-add').onclick = async () => {
    const d = await api('/api/hypotheses', {
      method: 'POST',
      body: JSON.stringify({ statement: $('hy-stmt').value, reason: $('hy-reason').value, confidence_pct: Number($('hy-conf').value || 70), review_date: $('hy-date').value }),
    });
    if (d.ok) { $('hy-stmt').value = ''; $('hy-reason').value = ''; loadHypotheses(); }
  };

  // #10 Synced Reminders
  async function loadReminders() {
    const d = await api('/api/reminders/sync');
    if (!d.ok) return;
    $('rm-ver').textContent = 'v' + (d.sync_version || 0);
    const el = $('rm-list');
    el.innerHTML = (d.items || []).map((r) => `
      <div class="item">
        <div>
          <strong style="${r.status === 'done' ? 'text-decoration:line-through;opacity:.6;' : ''}">${esc(r.title)}</strong>
          <div class="muted">${esc(r.due_date)} ${esc(r.due_time)} ${r.amount ? '• ' + esc(r.amount) : ''} • <span class="pill">v${r.version}</span> • <span class="pill">${esc(r.source_channel)}</span></div>
        </div>
        <div style="display:flex;gap:6px;">
          ${r.status !== 'done' ? `<button class="btn ok" data-rm-done="${esc(r.uid)}" data-rm-v="${r.version}">تم ✓</button>` : ''}
          <button class="btn bad" data-rm-del="${esc(r.uid)}">حذف</button>
        </div>
      </div>`).join('') || '<span class="muted">لا توجد تذكيرات بعد.</span>';
    el.querySelectorAll('[data-rm-done]').forEach((b) => b.onclick = async () => {
      await api('/api/reminders', { method: 'POST', body: JSON.stringify({ uid: b.dataset.rmDone, status: 'done', expected_version: Number(b.dataset.rmV), source_channel: 'web' }) });
      loadReminders();
    });
    el.querySelectorAll('[data-rm-del]').forEach((b) => b.onclick = async () => {
      await api('/api/reminders?uid=' + encodeURIComponent(b.dataset.rmDel), { method: 'DELETE' });
      loadReminders();
    });
  }
  $('btn-rm-add').onclick = async () => {
    const d = await api('/api/reminders', {
      method: 'POST',
      body: JSON.stringify({ title: $('rm-title').value, due_date: $('rm-date').value, due_time: $('rm-time').value, amount: $('rm-amt').value, category: $('rm-cat').value, source_channel: 'web' }),
    });
    if (d.ok) { $('rm-title').value = ''; $('rm-amt').value = ''; loadReminders(); }
  };
  $('btn-rm-alerts').onclick = async () => {
    const d = await api('/api/reminders/alerts');
    $('rm-alerts').innerHTML = (d.alerts || []).length
      ? d.alerts.map((a) => `<div class="pill warn">${esc(a.message)}</div>`).join(' ')
      : '<span class="pill ok">مفيش فواتير أو مواعيد قريبة في الـ 3 أيام الجاية!</span>';
  };
  // v2.4.2: Real browser/PWA local notifications (deduped in localStorage, 5-min gentle poll)
  function notifyDueAlerts() {
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    api('/api/reminders/alerts').then((d) => {
      const seen = JSON.parse(localStorage.getItem('zimil_seen_alerts') || '{}');
      (d.alerts || []).forEach((a) => {
        const key = a.uid + ':' + a.stage;
        if (!seen[key]) {
          seen[key] = Date.now();
          new Notification('ZiMiL تذكير', { body: a.message });
        }
      });
      localStorage.setItem('zimil_seen_alerts', JSON.stringify(seen));
    }).catch(() => {});
  }
  if ($('btn-rm-notif')) {
    $('btn-rm-notif').onclick = async () => {
      if (!('Notification' in window)) { $('rm-alerts').innerHTML = '<span class="pill warn">المتصفح لا يدعم إشعارات الويب.</span>'; return; }
      const perm = await Notification.requestPermission();
      $('rm-alerts').innerHTML = perm === 'granted'
        ? '<span class="pill ok">تم تفعيل إشعارات التذكيرات على جهازك! ✓</span>'
        : '<span class="pill warn">لم يتم السماح بالإشعارات — يمكنك تفعيلها من إعدادات المتصفح.</span>';
      if (perm === 'granted') notifyDueAlerts();
    };
  }
  setInterval(notifyDueAlerts, 300000);

  // v2.4.2: Hybrid BM25 Search + Smart Task Router + Live SSE Stream + Self-Eval Rubric
  if ($('btn-sr-run')) {
    $('btn-sr-run').onclick = async () => {
      const d = await api('/api/search/all?q=' + encodeURIComponent($('sr-q').value));
      $('sr-out').innerHTML = (d.items || []).length
        ? d.items.map((x) => `<div class="item"><div><span class="pill">${esc(x.label)}</span> <strong>${esc(x.title)}</strong><div class="muted">${esc(x.snippet)}</div></div><span class="pill ok">${x.score}</span></div>`).join('')
        : '<span class="muted">مفيش نتائج مطابقة في أدواتك المحلية.</span>';
    };
  }
  if ($('btn-rt-plan')) {
    $('btn-rt-plan').onclick = async () => {
      const d = await api('/api/router/plan?q=' + encodeURIComponent($('rt-q').value));
      $('rt-out').innerHTML = `<div class="pill ok">المهمة: ${esc(d.task_label)} • الأنسب: <strong>${esc(d.primary)}</strong></div><div class="muted" style="margin-top:6px;">${esc(d.reason)}</div>`;
    };
  }
  if ($('btn-rt-stream')) {
    $('btn-rt-stream').onclick = async () => {
      const out = $('rt-out');
      out.innerHTML = '<div class="muted">جاري التوجيه والبث...</div>';
      try {
        const resp = await fetch('/api/chat/stream', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message: $('rt-q').value }),
        });
        const reader = resp.body.getReader();
        const dec = new TextDecoder();
        let buf = '', txt = '', evHtml = '';
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          const parts = buf.split('\n\n');
          buf = parts.pop() || '';
          for (const blk of parts) {
            const em = blk.match(/^event:\s*(\S+)/m), dm = blk.match(/^data:\s*(.+)$/m);
            if (!em || !dm) continue;
            const p = JSON.parse(dm[1]);
            if (em[1] === 'delta') { txt += p.text || ''; out.innerHTML = `<div class="item" style="white-space:pre-wrap;">${esc(txt)}</div>${evHtml}`; }
            if (em[1] === 'eval') {
              evHtml = `<div style="margin-top:6px;"><span class="pill ${p.score >= 80 ? 'ok' : 'warn'}">تقييم ذاتي: ${p.score}/100 (${esc(p.grade)})</span></div>`;
              out.innerHTML = `<div class="item" style="white-space:pre-wrap;">${esc(txt)}</div>${evHtml}`;
            }
          }
        }
      } catch (e) { out.innerHTML = `<span class="pill bad">${esc(String(e))}</span>`; }
    };
  }

  // #8 Workspaces + #9 Flashcards
  async function loadWorkspaces() {
    const d = await api('/api/workspaces');
    const el = $('ws-list');
    el.innerHTML = (d.items || []).map((w) => `<button class="tab ${w.is_active ? 'active' : ''}" data-ws="${w.id}">${esc(w.name)}</button>`).join('');
    el.querySelectorAll('[data-ws]').forEach((b) => b.onclick = async () => {
      await api('/api/workspaces/activate', { method: 'POST', body: JSON.stringify({ id: Number(b.dataset.ws) }) });
      loadWorkspaces();
    });
  }
  $('btn-ws-add').onclick = async () => {
    const d = await api('/api/workspaces', { method: 'POST', body: JSON.stringify({ name: $('ws-name').value, description: $('ws-desc').value }) });
    if (d.ok) { $('ws-name').value = ''; $('ws-desc').value = ''; loadWorkspaces(); }
  };
  async function loadFlashcards() {
    const d = await api('/api/flashcards');
    const el = $('fc-list');
    el.innerHTML = `<div class="muted" style="margin-bottom:6px;">مستحق الآن للمراجعة: <strong>${d.due_count || 0}</strong> من ${d.total_count || 0}</div>` +
      (d.items || []).map((f) => `
        <div class="item">
          <div><strong>${esc(f.front)}</strong><div class="muted">${esc(f.back)} • كل ${f.interval_days} يوم</div></div>
          <div style="display:flex;gap:4px;flex-wrap:wrap;">
            <button class="btn bad" data-fc="${f.id}:again">أعد</button>
            <button class="btn ok" data-fc="${f.id}:good">تمام ✓</button>
            <button class="btn sec" data-fc="${f.id}:easy">سهل</button>
          </div>
        </div>`).join('');
    el.querySelectorAll('[data-fc]').forEach((b) => b.onclick = async () => {
      const [id, quality] = b.dataset.fc.split(':');
      await api('/api/flashcards/review', { method: 'POST', body: JSON.stringify({ id: Number(id), quality }) });
      loadFlashcards();
    });
  }
  $('btn-fc-add').onclick = async () => {
    const d = await api('/api/flashcards', { method: 'POST', body: JSON.stringify({ front: $('fc-front').value, back: $('fc-back').value }) });
    if (d.ok) { $('fc-front').value = ''; $('fc-back').value = ''; loadFlashcards(); }
  };

  // #7 Action Plan + #11 Digest
  $('btn-ap-run').onclick = async () => {
    const d = await api('/api/action-plan', { method: 'POST', body: JSON.stringify({ text: $('ap-txt').value }) });
    $('ap-out').innerHTML = d.ok
      ? (d.tasks || []).map((t) => `<div class="item"><span class="pill warn">${esc(t.priority)}</span><span style="flex:1;">${esc(t.task)}</span></div>`).join('') +
        (d.dates?.length ? `<div class="muted" style="margin-top:6px;">📅 المواعيد: ${esc(d.dates.join('، '))}</div>` : '')
      : `<div class="pill bad">${esc(d.error)}</div>`;
  };
  $('btn-dg-run').onclick = async () => {
    const d = await api('/api/digest', { method: 'POST', body: JSON.stringify({ url: $('dg-url').value, text: $('dg-txt').value }) });
    $('dg-out').innerHTML = d.ok
      ? `<div class="pill ok">${esc(d.core_idea)}</div>` + (d.bullets || []).map((b) => `<div class="item">${esc(b)}</div>`).join('')
      : `<div class="pill bad">${esc(d.error)}</div>`;
  };

  // #12 Provider Health + Clear Telegram Bot Link
  async function loadHealth() {
    const d = await api('/api/providers/health');
    if (!d.ok) return;
    $('tg-banner').innerHTML = `
      <div>
        <strong>البوت:</strong> ${d.telegram_link ? `<a href="${esc(d.telegram_link)}" target="_blank">${esc(d.telegram_link)}</a>` : '<span class="muted">شغّل dooz tg-link أو dooz tg-hook لعرض الرابط</span>'}
        <div class="muted">وضع النفق: <strong>${d.tunnel_mode === 'named_tunnel' ? 'ثابت (Named Tunnel)' : 'مجاني تلقائي (trycloudflare.com)'}</strong> • سر الحماية: ${d.telegram_secret_set ? 'مفعل ✓' : 'غير مفعل'}</div>
      </div>
      <span class="pill ${d.telegram_configured ? 'ok' : 'warn'}">${d.telegram_configured ? 'التوكن جاهز' : 'ناقص توكن'}</span>`;
    $('ph-list').innerHTML = (d.providers || []).map((p) => {
      const cls = p.health === 'healthy' ? 'ok' : (p.health === 'rate_limited' || p.health === 'slow' ? 'warn' : (p.health === 'error' ? 'bad' : ''));
      return `<div class="item">
        <div><strong>${esc(p.provider)}</strong> <div class="muted">${esc(p.note)}</div></div>
        <div><span class="pill ${cls}">${esc(p.health)}</span> <span class="pill">اليوم: ${p.calls}</span> <span class="pill">${p.avg_ms}ms</span></div>
      </div>`;
    }).join('');
  }

  // v2.4.2: Agent Arena (Ranks, Fair 3-Strike Probation, Tool Approval Queue & Termux Error Explainer)
  async function loadArena() {
    const d = await api('/api/arena/board');
    if (!d.ok) { $('ar-board').innerHTML = `<span class="pill warn">${esc(d.error || 'للمالك فقط')}</span>`; return; }
    $('ar-board').innerHTML = (d.board || []).map((b) =>
      `<div class="item"><div>${esc(b.rank_icon)} <strong>${esc(b.name)}</strong> <span class="pill">${esc(b.rank)}</span> ` +
      `${b.probation ? '<span class="pill bad">تحت المراقبة</span>' : ''} ` +
      `<div class="muted">${b.points} نقطة • مكافآت ${b.total_rewards} • أخطاء متتالية ${b.consecutive_errors}/3</div></div>` +
      `<div style="display:flex;gap:4px;flex-wrap:wrap;">` +
      `<button class="btn sec" onclick="window._arAct('${esc(b.agent_id)}','reward')">+مكافأة</button>` +
      `<button class="btn sec" onclick="window._arAct('${esc(b.agent_id)}','saver_badge')">⚡توفير</button>` +
      `<button class="btn sec" onclick="window._arAct('${esc(b.agent_id)}','pardon')">عفو</button></div></div>`
    ).join('');
    $('ar-events').innerHTML = (d.events || []).slice(0, 8).map((e) =>
      `<div class="item"><div><strong>${esc(e.name)}</strong> <span class="pill">${esc(e.action)}</span> ${esc(e.reason)}</div><span class="pill">${e.delta >= 0 ? '+' + e.delta : e.delta}</span></div>`
    ).join('') || '<span class="muted">لا توجد أحداث مسجلة بعد.</span>';
    $('ar-tools').innerHTML = (d.tool_requests || []).map((q) =>
      `<div class="item"><div><strong>${esc(q.tool_name)}</strong> <span class="pill">${esc(q.status)}</span><div class="muted">${esc(q.why)}</div>${q.install_cmd ? `<code>${esc(q.install_cmd)}</code>` : ''}</div>` +
      (q.status === 'pending' ? `<div style="display:flex;gap:4px;"><button class="btn" onclick="window._arTool(${q.id},true)">موافق</button><button class="btn sec" onclick="window._arTool(${q.id},false)">رفض</button></div>` : '') +
      `</div>`
    ).join('') || '<span class="muted">لا توجد طلبات أدوات معلّقة حالياً.</span>';
  }
  window._arAct = async (id, act) => {
    const reason = act === 'pardon' ? 'عفو يدوي من المالك' : (act === 'saver_badge' ? 'توفير ممتاز للتوكن والبطارية' : 'أداء ممتاز وموثّق');
    await api('/api/arena/action', { method: 'POST', body: JSON.stringify({ agent_id: id, action: act, reason }) });
    loadArena();
  };
  window._arTool = async (id, ok) => {
    await api('/api/tools/decide', { method: 'POST', body: JSON.stringify({ id, approve: ok }) });
    loadArena();
  };
  if ($('btn-ar-load')) $('btn-ar-load').onclick = loadArena;
  if ($('btn-tx-explain')) {
    $('btn-tx-explain').onclick = async () => {
      const d = await api('/api/termux/explain', { method: 'POST', body: JSON.stringify({ error: $('tx-err').value }) });
      $('tx-out').innerHTML = `<div class="item"><div><strong>الغلط فين:</strong> ${esc(d.where)}<div class="muted">${esc(d.why)}</div><div style="margin-top:6px;">${(d.steps || []).map((s) => `• ${esc(s)}`).join('<br/>')}</div></div></div>`;
    };
  }
  if ($('btn-cl-prev')) {
    $('btn-cl-prev').onclick = async () => {
      const d = await api('/api/cleanup/preview');
      $('cl-out').textContent = d.message || d.error || '';
    };
  }
  if ($('btn-cl-go')) {
    $('btn-cl-go').onclick = async () => {
      if (!confirm('متأكد تمسح الملفات المؤقتة بعد حفظ ملخص معلوماتها في الذاكرة الأوفلاين؟')) return;
      const d = await api('/api/cleanup/execute', { method: 'POST', body: JSON.stringify({ confirmed: true }) });
      $('cl-out').textContent = d.ok ? `تم التنظيف بأمان: اتمسح ${d.deleted} ملف (${d.freed_kb} KB) بعد حفظ الملخص.` : (d.error || '');
    };
  }
  if ($('btn-uc-run')) {
    $('btn-uc-run').onclick = async () => {
      const d = await api('/api/command', { method: 'POST', body: JSON.stringify({ command: $('uc-cmd').value, channel: 'web' }) });
      $('uc-out').innerHTML = `<div class="item" style="white-space:pre-wrap;">${esc(d.reply || d.error || '')}</div>`;
    };
  }
  if ($('btn-tr-load')) {
    $('btn-tr-load').onclick = async () => {
      $('tr-out').textContent = 'جاري جلب الترندات وتحليل نية البحث...';
      const d = await api(`/api/trends?geo=${encodeURIComponent($('tr-geo').value)}&mode=${encodeURIComponent($('tr-mode').value)}`);
      if (!d.ok) { $('tr-out').textContent = d.error || 'تعذر التحميل.'; return; }
      const list = (d.trends || []).map((t, i) =>
        `<div class="item"><div><strong>${i + 1}. ${esc(t.title)}</strong><div class="muted">${esc(t.traffic)} • ${esc(t.intent_label)}</div></div></div>`
      ).join('') || `<div class="muted">${esc(d.note || 'لا توجد بيانات')}</div>`;
      const dom = d.analysis && d.analysis.dominant_intent ? `<div class="pill" style="margin-bottom:6px;">النية السائدة: ${esc(d.analysis.dominant_intent)} (${esc(d.source_status)})</div>` : '';
      $('tr-out').innerHTML = dom + list;
    };
  }
  if ($('btn-wk-test')) {
    $('btn-wk-test').onclick = async () => {
      const d = await api('/api/wake/check', { method: 'POST', body: JSON.stringify({ text: $('wk-txt').value }) });
      const badge = d.should_reply ? `<span class="pill">هيرد (${esc(d.mode)})</span>` : '<span class="pill warn">هيفضل ساكت (مش موجه ليه)</span>';
      $('wk-out').innerHTML = `<div class="item"><div>${badge} ${d.ack_reply ? `<strong>${esc(d.ack_reply)}</strong>` : ''}<div class="muted">الثقة: ${Math.round((d.confidence || 0) * 100)}% • ${(d.reasons || []).map(esc).join(' | ')}</div></div></div>`;
    };
  }
  if ($('btn-trd-scan')) {
    $('btn-trd-scan').onclick = async () => {
      const d = await api('/api/tools/radar');
      if (!d.ok) { $('trd-out').innerHTML = `<span class="pill warn">${esc(d.error || 'للمالك فقط')}</span>`; return; }
      const all = d.tools || [];
      const pending = all.filter((t) => t.status !== 'installed');
      const installed = all.filter((t) => t.status === 'installed');
      const head = `<div class="pill" style="margin-bottom:6px;">مثبّت (مخفي): ${d.installed_count} • ناقص: ${d.missing_count} • APK مستقبلي: ${d.apk_planned_count}</div>` +
        (d.missing_count ? `<div class="item"><div><strong>أمر تثبيت الناقص كله بمرة واحدة:</strong><br/><code dir="ltr">${esc(d.combined_install_cmd)}</code></div></div>` : '');
      const cardFn = (t, i) => {
        const isApk = t.status === 'apk_planned';
        const b = isApk ? '📦 داخل APK فقط (CI)' : '⬜ غير مثبّت';
        const safeCmd = String(t.install_cmd || '').replace(/'/g, "\\'");
        const guide = isApk
          ? 'تُبنى هذه الأداة تلقائياً على GitHub Actions داخل تطبيق ZiMiL.apk (مش داخل Termux لتوفير مساحتك وبطاريتك!).'
          : 'لتثبيتها بأمان على Termux: اضغط «نسخ الأمر» والصقه في Termux واضغط Enter — لا يتم التثبيت بصمت من المتصفح.';
        return `<div class="item"><div><strong>${b} ${esc(t.name)}</strong> <span class="pill">${esc(t.source)}</span><div class="muted">${esc(t.why)}<br/>بديل مجاني: ${esc(t.free_alt)}</div><div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;"><button class="btn sec" type="button" onclick="const g=document.getElementById('trd-g-${i}');g.style.display=g.style.display==='none'?'block':'none';">📖 طريقة التفعيل بالتفصيل</button>${!isApk ? `<button class="btn" type="button" onclick="navigator.clipboard?.writeText('${safeCmd}').then(()=>alert('تم نسخ الأمر! الصقه في Termux'))">📋 نسخ الأمر</button>` : ''}</div><div id="trd-g-${i}" class="muted" style="display:none;margin-top:6px;">${esc(guide)}<br/><code dir="ltr">${esc(t.install_cmd)}</code></div></div></div>`;
      };
      const pendingHtml = pending.length ? pending.map(cardFn).join('') : '<div class="pill ok">✅ ممتاز! كل الأدوات المتاحة مثبّتة بالفعل.</div>';
      const doneHtml = installed.length ? `<details style="margin-top:8px;"><summary class="muted" style="cursor:pointer;">✅ أدوات مثبّتة بالفعل ومخفية من القائمة (${installed.length})</summary><div class="muted" style="margin-top:6px;">${installed.map((x) => '• ' + esc(x.name)).join('<br/>')}</div></details>` : '';
      $('trd-out').innerHTML = head + pendingHtml + doneHtml;
    };
  }
  if ($('btn-ad-gen')) {
    $('btn-ad-gen').onclick = async () => {
      const d = await api('/api/ads/generate', { method: 'POST', body: JSON.stringify({ product: $('ad-prod').value, platform: $('ad-plat').value, goal: $('ad-goal').value }) });
      if (!d.ok) { $('ad-out').textContent = d.error || ''; return; }
      $('ad-out').innerHTML = `<div class="item" style="white-space:pre-wrap;"><div><strong>📣 ${esc(d.product)} (${esc(d.platform)} | ${esc(d.ratio)})</strong>\n\n<strong>الهوك:</strong> ${esc(d.hooks[0])}\n\n<strong>النص القصير:</strong>\n${esc(d.short_copy)}\n\n<strong>السياسات:</strong> ${esc(d.compliance.note)}\n\n<strong>برومبت توليد الصورة (FLUX.1):</strong>\n<code>${esc(d.image_prompt_for_rassam)}</code></div></div>`;
    };
  }
  if ($('btn-sc-test')) {
    $('btn-sc-test').onclick = async () => {
      const d = await api('/api/security/check', { method: 'POST', body: JSON.stringify({ text: $('sc-txt').value, simulate_public: true, user_id: 'sim_guest' }) });
      $('sc-out').innerHTML = `<div class="item"><div><span class="pill ${d.blocked ? 'bad' : ''}">${d.blocked ? 'تم الصدّ (' + esc(d.category) + ')' : 'سليم'}</span> خطر: ${d.risk_score}%<div class="muted">${esc(d.reply || 'الرسالة طبيعية وآمنة.')}</div></div></div>`;
    };
  }
  if ($('btn-sc-log')) {
    $('btn-sc-log').onclick = async () => {
      const d = await api('/api/security/log');
      $('sc-out').innerHTML = (d.events || []).map((e) => `<div class="item"><div>[${esc(e.action)}] <strong>${esc(e.category)}</strong> (${e.risk_score}%) — ${esc(e.snippet)}</div></div>`).join('') || '<span class="muted">لا توجد محاولات مسجّلة.</span>';
    };
  }
  if ($('btn-kn-search')) {
    $('btn-kn-search').onclick = async () => {
      const d = await api(`/api/knowledge/search?q=${encodeURIComponent($('kn-q').value)}`);
      $('kn-out').innerHTML = (d.hits || []).map((h) => `<div class="item"><div><strong>${esc(h.topic)}</strong>: ${esc(h.claim)}<div class="muted">ثقة ${Math.round(h.confidence * 100)}% • ${esc(h.source || 'محلي')} • ${esc(h.date)}</div></div></div>`).join('') || '<span class="muted">لا توجد معلومات موثّقة مطابقة محلياً.</span>';
    };
  }
  if ($('btn-kn-conf')) {
    $('btn-kn-conf').onclick = async () => {
      const d = await api('/api/knowledge/conflicts');
      $('kn-out').innerHTML = (d.conflicts || []).map((c) => `<div class="item"><div><strong>${esc(c.topic)}</strong>: ${esc(c.resolution)}<div class="muted">قديم: ${esc(c.old_claim)} ← جديد: ${esc(c.new_claim)}</div></div></div>`).join('') || '<span class="muted">لا توجد تعارضات مسجّلة.</span>';
    };
  }
  if ($('btn-kn-pend')) {
    $('btn-kn-pend').onclick = async () => {
      const d = await api('/api/knowledge/pending');
      $('kn-out').innerHTML = (d.pending || []).map((p) =>
        `<div class="item"><div><strong>${esc(p.topic)}</strong> <span class="pill warn">${p.combined_percent}% (ينتظر موافقتك)</span><div class="muted">${esc(p.claim)}</div></div>` +
        `<div style="display:flex;gap:4px;"><button class="btn ok" onclick="window._knDec(${p.id},true)">موافقة</button><button class="btn bad" onclick="window._knDec(${p.id},false)">رفض</button></div></div>`
      ).join('') || '<span class="muted">لا توجد معلومات معلّقة تحت 90%.</span>';
    };
  }
  if ($('btn-kn-src')) {
    $('btn-kn-src').onclick = async () => {
      const d = await api('/api/knowledge/sources');
      const rows = Object.values(d.categories || {}).map((c) => `<span class="pill">${esc(c.label)} (${c.count} | ثقة ${c.score}%)</span>`).join(' ');
      $('kn-out').innerHTML = `<div class="item"><div><strong>إجمالي النطاقات المصنفة: ${d.total_domains}</strong><div style="margin-top:6px;">${rows}</div></div></div>`;
    };
  }
  window._knDec = async (id, ok) => {
    await api('/api/knowledge/decide', { method: 'POST', body: JSON.stringify({ id, approve: ok }) });
    if ($('btn-kn-pend')) $('btn-kn-pend').click();
  };
  if ($('btn-ba-plan')) {
    $('btn-ba-plan').onclick = async () => {
      const d = await api('/api/builder/architect', { method: 'POST', body: JSON.stringify({ target: $('ba-tgt').value, goal: $('ba-goal').value }) });
      if (!d.ok) return;
      $('ba-out').innerHTML = `<div class="item"><div><strong>🏗️ ${esc(d.label)}</strong> <span class="pill">${esc(d.free_hosting)}</span><div class="muted">التقنيات: ${(d.recommended_stack || []).map(esc).join(' • ')}<br/>أدوات ناقصة: ${(d.missing_bins || []).length ? (d.missing_bins || []).map(esc).join(', ') : 'كل الأساسيات متوفرة ✅'}<br/>${esc(d.device_note)}</div></div></div>`;
    };
  }
  if ($('btn-ba-req')) {
    $('btn-ba-req').onclick = async () => {
      const d = await api('/api/builder/request-tools', { method: 'POST', body: JSON.stringify({ target: $('ba-tgt').value }) });
      $('ba-out').innerHTML = `<div class="item"><div><span class="pill ok">تم إرسال ${d.queued_count || 0} طلب أداة</span><div class="muted">${esc(d.note || d.error || '')}</div></div></div>`;
      if (typeof loadArena === 'function') loadArena();
    };
  }
  if ($('btn-bd-go')) {
    $('btn-bd-go').onclick = async () => {
      const d = await api('/api/build/create', { method: 'POST', body: JSON.stringify({ kind: $('bd-kind').value, title: $('bd-title').value, description: $('bd-desc').value }) });
      if (!d.ok) { $('bd-out').textContent = d.error || ''; return; }
      $('bd-out').innerHTML = `<div class="item"><div><strong>🚀 ${esc(d.kind_label)}: ${esc(d.title)}</strong><div class="muted">${esc(d.team)} • ${d.bytes} بايت</div></div><a class="btn" href="${esc(d.download_url)}" style="text-decoration:none;margin:0;">⬇️ تنزيل وتشغيل</a></div>`;
    };
  }
  async function loadTermuxInbox() {
    if (!$('tx-inbox')) return;
    const d = await api('/api/termux/inbox');
    if (!d.ok) { $('tx-inbox').innerHTML = `<span class="pill warn">${esc(d.error || 'للمالك فقط')}</span>`; return; }
    $('tx-inbox').innerHTML = (d.errors || []).map((e) =>
      `<div class="item"><div><strong>#${e.id} ${esc(e.where)}</strong> <span class="pill">${esc(e.importance_label)}</span><div class="muted">${esc(e.why)}</div><code>${esc(e.fix_cmd)}</code></div>` +
      `<div style="display:flex;gap:4px;flex-wrap:wrap;"><button class="btn sec" onclick="navigator.clipboard?.writeText(${JSON.stringify(e.fix_cmd)})">نسخ الحل</button><button class="btn ok" onclick="window._txRes(${e.id},'resolved')">تم الحل</button><button class="btn bad" onclick="window._txRes(${e.id},'dismissed')">إلغاء</button></div></div>`
    ).join('') || '<span class="pill ok">✅ لا توجد أخطاء مفتوحة من Termux!</span>';
  }
  window._txRes = async (id, st) => {
    await api('/api/termux/resolve', { method: 'POST', body: JSON.stringify({ id, status: st }) });
    loadTermuxInbox();
  };
  if ($('btn-tx-inbox')) $('btn-tx-inbox').onclick = loadTermuxInbox;
  if ($('btn-tx-explain')) {
    $('btn-tx-explain').onclick = async () => {
      const d = await api('/api/termux/log', { method: 'POST', body: JSON.stringify({ command: 'manual', error: $('tx-err').value }) });
      $('tx-out').innerHTML = `<div class="item"><div><strong>${esc(d.where)}</strong> <span class="pill">${esc(d.importance_label)}</span><div class="muted">${esc(d.why)}</div><code>${esc(d.fix_cmd)}</code></div></div>`;
      loadTermuxInbox();
    };
  }
  if ($('btn-dt-go') || $('btn-dt-ai')) {
    const runThink = async (useAi) => {
      $('dt-out').textContent = 'جاري التفكير والتحليل متعدد الزوايا...';
      const d = await api('/api/think', { method: 'POST', body: JSON.stringify({ question: $('dt-q').value, use_llm: useAi }) });
      if (!d.ok) { $('dt-out').textContent = d.error || ''; return; }
      const subs = (d.sub_questions || []).map((s) => `• ${esc(s)}`).join('<br/>');
      const rsk = (d.risks_and_checks || []).map((r) => `• ${esc(r)}`).join('<br/>');
      const pths = (d.paths || []).map((p) => `• <strong>${esc(p.name)}:</strong> ${esc(p.desc)}`).join('<br/>');
      $('dt-out').innerHTML = `<div class="item" style="white-space:pre-wrap;"><div><span class="pill ok">ثقة ${Math.round((d.confidence || 0) * 100)}%</span> ${d.api_saved ? '<span class="pill ok">0 API (ذاكرة محلية)</span>' : ''}<div class="muted" style="margin-top:6px;"><strong>الأسئلة الفرعية:</strong><br/>${subs}<br/><br/><strong>المخاطر والفحوصات:</strong><br/>${rsk}<br/><br/><strong>مساران:</strong><br/>${pths}${d.synthesis ? '<br/><br/><strong>خلاصة AI:</strong><br/>' + esc(d.synthesis) : ''}</div></div></div>`;
    };
    if ($('btn-dt-go')) $('btn-dt-go').onclick = () => runThink(false);
    if ($('btn-dt-ai')) $('btn-dt-ai').onclick = () => runThink(true);
  }
  async function loadApkBanner() {
    const d = await api('/api/apk/latest?client_version=2.8.4');
    if (!d.ok) return;
    if ($('apk-ver')) $('apk-ver').textContent = 'v' + d.latest_version;
    if ($('apk-dl-btn')) $('apk-dl-btn').href = d.download_url;
    if ($('nav-apk-link')) $('nav-apk-link').href = d.download_url;
    if ($('apk-act-btn')) $('apk-act-btn').href = d.actions_build_url;
    if (d.update_available && $('apk-note')) {
      $('apk-note').textContent = '🎉 تحديث جديد متاح! ' + (d.whats_new || []).slice(0, 2).join(' • ');
    }
  }

  loadApkBanner();
  loadMatrices();
})();

  (function initDailyGoals() {
    const dailyGoalsOut = document.getElementById('daily-goals-out');
    if (!dailyGoalsOut) return;
    fetch('/api/goals/daily', { headers: { 'Content-Type': 'application/json' } })
      .then((response) => response.json())
      .then((d) => {
        if (!d || !d.ok) {
          dailyGoalsOut.textContent = (d && d.error) || 'تعذر تحميل الأولويات اليومية.';
          return;
        }
        const priorities = Array.isArray(d.priorities) ? d.priorities : [];
        if (!priorities.length) {
          dailyGoalsOut.textContent = 'لا توجد أولويات يومية محفوظة حالياً.';
          return;
        }
        const fragment = document.createDocumentFragment();
        priorities.forEach((p) => {
          const item = document.createElement('div');
          item.className = 'item';
          const content = document.createElement('div');
          const title = document.createElement('strong');
          title.textContent = '[' + String(p.kind ?? '') + '] ' + String(p.title ?? '');
          const detail = document.createElement('div');
          detail.className = 'muted';
          detail.textContent = String(p.detail ?? '');
          content.append(title, detail);
          item.append(content);
          fragment.append(item);
        });
        dailyGoalsOut.replaceChildren(fragment);
      })
      .catch(() => {
        dailyGoalsOut.textContent = 'تعذر الاتصال بخدمة الأولويات اليومية. حاول مرة أخرى.';
      });
  })();

  // v2.4.7: Clean 4-Tab Hub Grouping (replaces crowded 8-pill wrap!)
  (function initFourTabs() {
    const bar = document.getElementById('hub-4tabs');
    if (!bar) return;
    const GROUPS = {
      arena: ['pane-arena'],
      learn: ['pane-smart', 'pane-digest', 'pane-ws'],
      plan: ['pane-matrix', 'pane-hyp'],
      sys: ['pane-rem', 'pane-health'],
    };
    const showGroup = (g) => {
      const keep = new Set(GROUPS[g] || GROUPS.arena);
      bar.querySelectorAll('[data-group]').forEach((b) => b.classList.toggle('active', b.dataset.group === g));
      document.querySelectorAll('section.pane').forEach((sec) => sec.classList.toggle('hidden', !keep.has(sec.id)));
    };
    bar.querySelectorAll('[data-group]').forEach((b) => { b.onclick = () => showGroup(b.dataset.group); });
    showGroup('arena');
  })();
