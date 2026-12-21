/* Chat page: sends messages, reads the NDJSON event stream, draws activity, tool cards and confirmations. */
(function () {
  'use strict';
  const { h, icon, api, toast } = window.TM;

  const scroll = document.getElementById('chatScroll');
  const column = document.getElementById('chatColumn');
  const emptyState = document.getElementById('emptyState');
  const input = document.getElementById('messageInput');
  const sendBtn = document.getElementById('sendBtn');
  const form = document.getElementById('composer');
  const titleEl = document.getElementById('chatTitle');
  const deleteBtn = document.getElementById('deleteChatBtn');

  let conversationId = null;
  let busy = false;

  marked.setOptions({ gfm: true, breaks: true });
  DOMPurify.addHook('afterSanitizeAttributes', (node) => {
    if (node.tagName === 'A') { node.setAttribute('target', '_blank'); node.setAttribute('rel', 'noopener noreferrer'); }
  });
  const markdown = (text) => {
    const div = h('div', { class: 'content' });
    div.innerHTML = DOMPurify.sanitize(marked.parse(text || ''), { FORBID_TAGS: ['style', 'img', 'iframe', 'form', 'input'] });
    return div;
  };

  const nearBottom = () => scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 160;
  const toBottom = (force) => { if (force || nearBottom()) scroll.scrollTop = scroll.scrollHeight; };

  function setConversation(conv) {
    conversationId = conv ? conv.id : null;
    window.TM.activeConversationId = conversationId;
    titleEl.textContent = conv ? conv.title : 'New chat';
    deleteBtn.hidden = !conv;
    const url = conv ? '/?c=' + conv.id : '/';
    if (location.pathname + location.search !== url) history.replaceState(null, '', url);
    window.TM.renderHistory();
  }

  function clearChat() {
    column.replaceChildren(emptyState);
    emptyState.hidden = false;
  }

  function addUser(text) {
    emptyState.hidden = true;
    column.append(h('div', { class: 'msg msg-user' }, h('div', { class: 'bubble' }, text)));
    toBottom(true);
  }

  // One assistant turn: avatar + activity trace + tool cards + final text.
  function newAssistant() {
    emptyState.hidden = true;
    const steps = h('ol', { class: 'steps' });
    const summaryText = h('span', {}, 'Working…');
    const activity = h('div', { class: 'activity' },
      h('button', { type: 'button', class: 'activity-summary', onclick: () => activity.classList.toggle('collapsed') },
        icon('activity'), summaryText, h('i', { class: 'bi bi-chevron-down chev' })), steps);
    const tools = h('div', { class: 'tools' });
    const typing = h('div', { class: 'typing', 'aria-label': 'Assistant is typing' }, h('span'), h('span'), h('span'));
    const body = h('div', { class: 'body' }, activity, tools, typing);
    const el = h('div', { class: 'msg msg-ai' }, h('div', { class: 'avatar' }, icon('stars')), body);
    column.append(el);
    toBottom(true);

    const cards = {};
    let current = null;
    let toolCount = 0;
    const started = performance.now();

    function finishStep(kind = 'done') {
      if (!current) return;
      current.className = 'step ' + kind;
      current.querySelector('.ico').replaceChildren(icon(kind === 'fail' ? 'x-circle-fill' : kind === 'wait' ? 'pause-circle-fill' : 'check-circle-fill'));
      current = null;
    }
    function step(text) {
      finishStep();
      current = h('li', { class: 'step running' }, h('span', { class: 'ico' }, h('span', { class: 'spinner' })), h('span', {}, text));
      steps.append(current);
      summaryText.textContent = text + '…';
      toBottom();
    }
    function close(summary, kind = 'done') {
      finishStep(kind);
      typing.remove();
      const secs = ((performance.now() - started) / 1000).toFixed(1);
      summaryText.textContent = summary || (toolCount ? `Used ${toolCount} tool${toolCount > 1 ? 's' : ''} · ${secs}s` : `Answered directly · ${secs}s`);
      if (kind === 'done') activity.classList.add('collapsed');
    }
    return {
      el, body,
      status(ev) { step(ev.text); },
      toolCall(ev) {
        toolCount += 1;
        const card = window.ToolCards.create(ev);
        cards[ev.id] = card;
        tools.append(card);
        toBottom();
      },
      toolResult(ev) {
        let card = cards[ev.id];
        if (!card) { card = window.ToolCards.create({ id: ev.id, name: ev.name }); cards[ev.id] = card; tools.append(card); }
        window.ToolCards.fill(card, ev);
        if (current && !ev.ok && !ev.cancelled) current.className = 'step fail';
        toBottom();
      },
      confirmation(ev) {
        ev.actions.forEach((a) => {
          const card = cards[a.id];
          if (card) window.ToolCards.awaiting(card);
        });
        step('Waiting for your confirmation');
        close('Waiting for your confirmation', 'wait');
        body.append(confirmCard(ev.actions));
        toBottom(true);
      },
      message(ev) {
        close();
        body.append(markdown(ev.content));
        toBottom();
      },
      error(ev) {
        close('Stopped', 'fail');
        body.append(errorBox(ev.message, ev.kind));
        toBottom(true);
      },
      finishIfOpen() { if (typing.isConnected) close(); },
    };
  }

  function errorBox(message, kind) {
    const extra = kind === 'missing_key' ? h('div', { class: 'tool-muted', style: 'font-size:13px;margin-top:4px' },
      'Copy .env.example to .env, set GROQ_API_KEY (free at console.groq.com), then restart the app.') : null;
    return h('div', { class: 'error-box' }, icon('exclamation-octagon'), h('div', {}, h('div', {}, message), extra));
  }

  function confirmCard(actions) {
    const card = h('div', { class: 'confirm-card', role: 'group', 'aria-label': 'Confirmation required' },
      h('h4', {}, icon('shield-exclamation'), actions.length > 1 ? 'Confirm these actions' : 'Confirm this action'),
      h('ul', {}, actions.map((a) => h('li', {}, a.summary))),
      h('div', { class: 'confirm-actions' },
        h('button', { type: 'button', class: 'btn btn-sm btn-danger', onclick: () => resolve(card, true) }, icon('check2'), ' Confirm'),
        h('button', { type: 'button', class: 'btn btn-sm btn-light', onclick: () => resolve(card, false) }, 'Cancel')));
    return card;
  }

  async function resolve(card, approve) {
    if (busy) return;
    card.classList.add('resolved');
    card.append(h('div', { class: 'tool-muted', style: 'font-size:13px' }, approve ? 'You confirmed.' : 'You cancelled.'));
    await run('/api/chat/confirm', { conversation_id: conversationId, approve });
  }

  async function readStream(res, onEvent) {
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (line) onEvent(JSON.parse(line));
      }
    }
    if (buf.trim()) onEvent(JSON.parse(buf));
  }

  async function run(url, payload) {
    busy = true;
    updateSend();
    const turn = newAssistant();
    try {
      const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      if (!res.ok) {
        let msg = `Request failed (HTTP ${res.status})`;
        try { msg = (await res.json()).error || msg; } catch (e) { /* keep default */ }
        turn.error({ message: msg, kind: res.status === 429 ? 'rate_limit' : 'http' });
        if (res.status === 429) toast(msg, 'warning');
        return;
      }
      await readStream(res, (ev) => {
        switch (ev.type) {
          case 'conversation': if (ev.conversation.id !== conversationId) { setConversation(ev.conversation); } break;
          case 'status': turn.status(ev); break;
          case 'tool_call': turn.toolCall(ev); break;
          case 'tool_result': turn.toolResult(ev); break;
          case 'confirmation': turn.confirmation(ev); break;
          case 'message': turn.message(ev); break;
          case 'error': turn.error(ev); toast(ev.message, 'error', 'Assistant error'); break;
          default: break;
        }
      });
      turn.finishIfOpen();
    } catch (e) {
      turn.error({ message: 'Connection lost: ' + e.message });
      toast('Connection to the server was lost.', 'error');
    } finally {
      busy = false;
      updateSend();
      window.TM.loadHistory();
      input.focus();
    }
  }

  function send(text) {
    text = text.trim();
    if (!text || busy) return;
    addUser(text);
    input.value = '';
    autosize();
    run('/api/chat', { message: text, conversation_id: conversationId });
  }

  // Redraw a saved conversation from the server.
  async function open(id) {
    if (busy) return;
    try {
      const data = await api('/api/conversations/' + id);
      clearChat();
      emptyState.hidden = true;
      setConversation(data.conversation);
      for (const m of data.messages) {
        if (m.role === 'user') { addUser(m.content); continue; }
        const turn = newAssistant();
        for (const t of m.tools) {
          turn.toolCall({ id: t.id, name: t.name, arguments: t.arguments });
          if (t.result) {
            const cancelled = !t.result.ok && /declined|did not confirm/i.test(t.result.error || '');
            turn.toolResult({ id: t.id, name: t.name, ok: t.result.ok, data: t.result.result, error: t.result.error, cancelled });
          }
        }
        if (m.content) turn.message({ content: m.content });
        else turn.finishIfOpen();
      }
      if (data.pending.length) {
        const turn = column.querySelector('.msg-ai:last-of-type .body');
        data.pending.forEach((p) => { const card = column.querySelector(`[data-call-id="${CSS.escape(p.id)}"]`); if (card) window.ToolCards.awaiting(card); });
        (turn || column).append(confirmCard(data.pending));
      }
      toBottom(true);
    } catch (e) {
      toast(e.message, 'error');
      setConversation(null);
      clearChat();
    }
  }

  function autosize() {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 200) + 'px';
    updateSend();
  }
  function updateSend() { sendBtn.disabled = busy || !input.value.trim(); }

  form.addEventListener('submit', (e) => { e.preventDefault(); send(input.value); });
  input.addEventListener('input', autosize);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(input.value); }
  });
  document.getElementById('suggestions').addEventListener('click', (e) => {
    const b = e.target.closest('[data-prompt]');
    if (b) send(b.dataset.prompt);
  });
  document.getElementById('newChatBtn').addEventListener('click', (e) => {
    e.preventDefault();
    if (busy) return;
    setConversation(null);
    clearChat();
    window.TM.closeSidebar();
    input.focus();
  });
  deleteBtn.addEventListener('click', () => { if (conversationId) window.TM.deleteConversation(conversationId); });
  document.addEventListener('tm:conversation-deleted', (e) => {
    if (e.detail === conversationId) { setConversation(null); clearChat(); }
  });
  document.addEventListener('tm:health', (e) => {
    document.querySelector('#modelPill span').textContent = e.detail.model;
  });

  window.TM.onOpenConversation = open;
  const startId = Number(new URLSearchParams(location.search).get('c'));
  if (startId) open(startId);
  input.focus();
})();
