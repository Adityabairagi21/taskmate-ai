/* Shared helpers: DOM builder, API calls, toasts, theme, sidebar, history list, reminder alerts. */
(function () {
  'use strict';

  // Build DOM safely: text always goes through textContent, never innerHTML.
  function h(tag, attrs, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const c of children.flat()) {
      if (c === null || c === undefined || c === false) continue;
      el.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return el;
  }
  const icon = (name) => h('i', { class: 'bi bi-' + name, 'aria-hidden': 'true' });

  async function api(url, options = {}) {
    const opts = { headers: { 'Content-Type': 'application/json' }, ...options };
    if (opts.body && typeof opts.body !== 'string') opts.body = JSON.stringify(opts.body);
    let res;
    try { res = await fetch(url, opts); } catch (e) { throw new Error('Cannot reach the TaskMate server. Is it running?'); }
    let data = null;
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (!res.ok) throw new Error((data && data.error) || `Request failed (HTTP ${res.status})`);
    return data;
  }

  function toast(message, kind = 'info', title) {
    const icons = { info: 'info-circle', success: 'check-circle', error: 'exclamation-octagon', warning: 'exclamation-triangle', reminder: 'alarm' };
    const colors = { info: 'var(--accent-text)', success: 'var(--good)', error: 'var(--bad)', warning: 'var(--warn)', reminder: 'var(--accent-text)' };
    const el = h('div', { class: 'toast', role: kind === 'error' ? 'alert' : 'status', 'aria-live': 'polite' },
      h('div', { class: 'toast-body d-flex gap-2 align-items-start' },
        h('i', { class: 'bi bi-' + icons[kind], style: `color:${colors[kind]};font-size:17px` }),
        h('div', { class: 'flex-grow-1' }, title ? h('div', { class: 'fw-semibold' }, title) : null, h('div', {}, message)),
        h('button', { type: 'button', class: 'btn-close btn-sm', 'data-bs-dismiss': 'toast', 'aria-label': 'Close' })));
    document.getElementById('toastArea').append(el);
    const t = new bootstrap.Toast(el, { delay: kind === 'reminder' ? 15000 : 5000 });
    el.addEventListener('hidden.bs.toast', () => el.remove());
    t.show();
  }

  function confirmDialog({ title, body, okText = 'Delete' }) {
    return new Promise((resolve) => {
      const modalEl = document.getElementById('confirmModal');
      document.getElementById('confirmModalTitle').textContent = title;
      document.getElementById('confirmModalBody').textContent = body;
      const ok = document.getElementById('confirmModalOk');
      ok.textContent = okText;
      const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
      let answered = false;
      const onOk = () => { answered = true; modal.hide(); resolve(true); };
      ok.addEventListener('click', onOk, { once: true });
      modalEl.addEventListener('hidden.bs.modal', () => { ok.removeEventListener('click', onOk); if (!answered) resolve(false); }, { once: true });
      modal.show();
    });
  }

  // Theme
  function applyThemeLabel() {
    const dark = document.documentElement.getAttribute('data-bs-theme') === 'dark';
    const btn = document.getElementById('themeToggle');
    if (btn) btn.replaceChildren(icon(dark ? 'sun' : 'moon-stars'), h('span', {}, dark ? 'Light mode' : 'Dark mode'));
    document.querySelectorAll('[data-theme-set]').forEach((b) => b.classList.toggle('active', b.dataset.themeSet === (dark ? 'dark' : 'light')));
  }
  function setTheme(t) {
    document.documentElement.setAttribute('data-bs-theme', t);
    localStorage.setItem('tm-theme', t);
    applyThemeLabel();
    document.dispatchEvent(new CustomEvent('tm:theme', { detail: t }));
  }

  // Sidebar (mobile)
  function openSidebar() { document.body.classList.add('sidebar-open'); }
  function closeSidebar() { document.body.classList.remove('sidebar-open'); }

  // History list
  let historyCache = [];
  async function loadHistory() {
    try {
      const data = await api('/api/conversations');
      historyCache = data.conversations;
      renderHistory();
    } catch (e) {
      document.getElementById('historyList').replaceChildren(h('div', { class: 'history-empty' }, e.message));
    }
  }
  function renderHistory() {
    const list = document.getElementById('historyList');
    const q = (document.getElementById('historySearch').value || '').toLowerCase();
    const items = historyCache.filter((c) => !q || c.title.toLowerCase().includes(q));
    if (!items.length) {
      list.replaceChildren(h('div', { class: 'history-empty' }, q ? 'No chats match.' : 'No conversations yet.'));
      return;
    }
    const active = window.TM.activeConversationId;
    list.replaceChildren(...items.map((c) => h('a', {
      class: 'history-item' + (c.id === active ? ' active' : ''), href: '/?c=' + c.id, role: 'listitem', dataset: { id: c.id }, title: c.title,
    }, icon('chat-left-text'), h('span', {}, c.title),
      h('button', { class: 'del', type: 'button', 'aria-label': 'Delete conversation', title: 'Delete', dataset: { del: c.id } }, icon('trash3')))));
  }
  async function deleteConversation(id) {
    const conv = historyCache.find((c) => c.id === id);
    const ok = await confirmDialog({ title: 'Delete this conversation?', body: `“${conv ? conv.title : 'Conversation'}” and its messages will be removed. Tasks, notes and reminders stay.` });
    if (!ok) return false;
    try {
      await api('/api/conversations/' + id, { method: 'DELETE' });
      toast('Conversation deleted.', 'success');
      await loadHistory();
      document.dispatchEvent(new CustomEvent('tm:conversation-deleted', { detail: id }));
      return true;
    } catch (e) { toast(e.message, 'error'); return false; }
  }

  async function loadStatus() {
    const line = document.getElementById('statusLine');
    try {
      const s = await api('/api/health');
      line.className = 'status-line ' + (s.llm_configured ? 'ok' : 'bad');
      line.replaceChildren(h('span', { class: 'dot' }), h('span', {}, s.llm_configured ? `Groq connected · ${s.tools} tools` : 'Groq key missing (.env)'));
      document.dispatchEvent(new CustomEvent('tm:health', { detail: s }));
    } catch (e) {
      line.className = 'status-line bad';
      line.replaceChildren(h('span', { class: 'dot' }), h('span', {}, 'Server offline'));
    }
  }

  async function pollReminders() {
    try {
      const data = await api('/api/reminders/due');
      for (const r of data.reminders) {
        toast(r.notes || `Scheduled for ${r.remind_at}`, 'reminder', '⏰ ' + r.title);
        if ('Notification' in window && Notification.permission === 'granted') {
          new Notification('TaskMate reminder', { body: r.title });
        }
      }
    } catch (e) { /* offline: try again next tick */ }
  }

  document.addEventListener('DOMContentLoaded', () => {
    applyThemeLabel();
    document.getElementById('themeToggle').addEventListener('click', () =>
      setTheme(document.documentElement.getAttribute('data-bs-theme') === 'dark' ? 'light' : 'dark'));
    document.querySelectorAll('[data-theme-set]').forEach((b) => b.addEventListener('click', () => setTheme(b.dataset.themeSet)));
    document.querySelectorAll('[data-open-sidebar]').forEach((b) => b.addEventListener('click', openSidebar));
    document.getElementById('sidebarClose').addEventListener('click', closeSidebar);
    document.getElementById('sidebarBackdrop').addEventListener('click', closeSidebar);
    document.getElementById('historySearch').addEventListener('input', renderHistory);
    document.getElementById('historyList').addEventListener('click', (e) => {
      const del = e.target.closest('[data-del]');
      if (del) { e.preventDefault(); e.stopPropagation(); deleteConversation(Number(del.dataset.del)); return; }
      const item = e.target.closest('.history-item');
      if (item && window.TM.onOpenConversation) { e.preventDefault(); closeSidebar(); window.TM.onOpenConversation(Number(item.dataset.id)); }
    });
    loadHistory();
    loadStatus();
    pollReminders();
    setInterval(pollReminders, 30000);
  });

  window.TM = { h, icon, api, toast, confirmDialog, loadHistory, renderHistory, deleteConversation, setTheme, closeSidebar, activeConversationId: null, onOpenConversation: null };
})();
