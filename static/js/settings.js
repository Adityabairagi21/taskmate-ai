/* Settings: model choice, key status, tool list, clear history. */
(function () {
  'use strict';
  const { h, api, toast, confirmDialog } = window.TM;
  const select = document.getElementById('modelSelect');

  async function load() {
    try {
      const [s, m, t] = await Promise.all([api('/api/settings'), api('/api/settings/models'), api('/api/tools')]);
      const keyState = document.getElementById('keyState');
      keyState.className = 'badge-state ' + (s.llm_configured ? 'ok' : 'bad');
      keyState.textContent = s.llm_configured ? 'Configured' : 'Missing';

      const models = Array.from(new Set([s.model, ...m.models]));
      select.replaceChildren(...models.map((x) => h('option', { value: x, selected: x === s.model }, x + (x === s.default_model ? ' (default)' : ''))));
      document.getElementById('modelSource').textContent = m.source === 'groq' ? 'List loaded live from Groq.' : 'List from GROQ_MODELS in .env.';

      document.getElementById('toolGrid').replaceChildren(...t.tools.map((x) => h('div', { class: 'tool-tile' },
        h('b', {}, x.label), ' ', h('span', { class: 'mono tool-muted', style: 'font-size:11.5px' }, x.name),
        x.requires_confirmation ? h('span', { class: 'pill high', style: 'margin-left:6px' }, 'asks first') : null,
        h('p', {}, x.description))));

      const info = { Timezone: s.timezone, 'Web search': s.search_provider, 'Rate limit': `${s.rate_limit_per_minute} chat requests / minute`,
        'Max tool rounds': `${s.max_tool_rounds} per message`, Tools: `${t.tools.length} functions` };
      document.getElementById('systemInfo').replaceChildren(...Object.entries(info).flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]));
    } catch (e) { toast(e.message, 'error'); }
  }

  document.getElementById('saveModel').addEventListener('click', async () => {
    try {
      const r = await api('/api/settings', { method: 'POST', body: { model: select.value } });
      toast(`New messages will use ${r.model}.`, 'success', 'Model saved');
    } catch (e) { toast(e.message, 'error'); }
  });

  document.getElementById('clearAll').addEventListener('click', async () => {
    const ok = await confirmDialog({ title: 'Clear all conversations?', body: 'Every chat and its messages will be deleted. Tasks, notes, reminders and the tool log are kept.', okText: 'Clear history' });
    if (!ok) return;
    try {
      const r = await api('/api/conversations', { method: 'DELETE' });
      toast(`${r.deleted} conversation(s) deleted.`, 'success');
      window.TM.loadHistory();
    } catch (e) { toast(e.message, 'error'); }
  });

  load();
})();
