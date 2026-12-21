/* Renders one card per tool call: name, arguments, live state and a readable result. */
(function () {
  'use strict';
  const { h, icon } = window.TM;

  const META = {
    calculator: { icon: 'calculator' }, weather: { icon: 'cloud-sun' }, tasks: { icon: 'check2-square' },
    reminders: { icon: 'alarm' }, currency: { icon: 'currency-exchange' }, datetime: { icon: 'calendar3' },
    notes: { icon: 'journal-text' }, search: { icon: 'globe2' }, unknown: { icon: 'question-circle' },
  };
  const CATEGORY_OF = {
    calculate: 'calculator', percentage: 'calculator', get_weather: 'weather', convert_currency: 'currency',
    web_search: 'search', get_current_datetime: 'datetime', date_difference: 'datetime', get_weekday: 'datetime',
    days_until: 'datetime', add_to_date: 'datetime',
  };
  function categoryOf(name) {
    if (CATEGORY_OF[name]) return CATEGORY_OF[name];
    if (name.includes('task')) return 'tasks';
    if (name.includes('reminder')) return 'reminders';
    if (name.includes('note')) return 'notes';
    return 'unknown';
  }
  const LABELS = {
    calculate: 'Calculator', percentage: 'Percentage', get_weather: 'Weather', convert_currency: 'Currency',
    web_search: 'Web search', get_current_datetime: 'Date & time', date_difference: 'Date difference',
    get_weekday: 'Weekday', days_until: 'Days until', add_to_date: 'Add days', create_task: 'Create task',
    list_tasks: 'List tasks', update_task: 'Update task', complete_task: 'Complete task', delete_task: 'Delete task',
    create_reminder: 'Create reminder', list_reminders: 'List reminders', update_reminder: 'Update reminder',
    delete_reminder: 'Delete reminder', create_note: 'Create note', search_notes: 'Search notes', read_note: 'Read note',
    update_note: 'Update note', delete_note: 'Delete note',
  };
  const fmt = (n, d = 2) => (typeof n === 'number' ? n.toLocaleString('en-IN', { maximumFractionDigits: d }) : n);

  function taskRow(t) {
    return h('li', {}, h('span', { class: 'id' }, '#' + t.id),
      h('span', { class: 'title' + (t.status === 'completed' ? ' done' : '') }, t.title),
      t.due_date ? h('span', { class: 'meta' }, icon('calendar-event'), ' ', t.due_date) : null,
      t.status === 'completed' ? h('span', { class: 'pill ok' }, icon('check2'), 'Done') : h('span', { class: 'pill ' + t.priority }, t.priority));
  }
  function reminderRow(r) {
    return h('li', {}, h('span', { class: 'id' }, '#' + r.id), h('span', { class: 'title' }, r.title),
      h('span', { class: 'meta' }, icon('alarm'), ' ', r.weekday.slice(0, 3) + ' ' + r.remind_at));
  }
  function noteRow(n) {
    return h('li', {}, h('span', { class: 'id' }, '#' + n.id),
      h('span', { class: 'title' }, h('div', {}, n.title), n.preview || n.content ? h('div', { class: 'tool-muted', style: 'font-size:12.5px' }, n.preview || n.content) : null),
      n.tags && n.tags.length ? h('span', { class: 'meta' }, n.tags.map((t) => '#' + t).join(' ')) : null);
  }
  function listOrEmpty(items, row, empty) {
    return items.length ? h('ul', { class: 'item-list' }, items.map(row)) : h('div', { class: 'tool-muted' }, empty);
  }
  function kvMini(obj) {
    return h('div', { class: 'kv-mini' }, Object.entries(obj).filter(([, v]) => v !== null && v !== undefined)
      .map(([k, v]) => h('span', {}, h('b', {}, k + ': '), String(v))));
  }

  const RENDER = {
    calculate: (d) => h('div', {}, h('div', { class: 'tool-muted mono' }, d.expression), h('div', { class: 'big-result' }, '= ' + fmt(d.result, 10))),
    percentage: (d) => h('div', {}, h('div', { class: 'tool-muted' }, d.explanation),
      h('div', { class: 'big-result' }, d.result_percent !== undefined ? fmt(d.result_percent, 4) + '%' : fmt(d.result, 4),
        d.direction ? h('small', {}, ' ' + d.direction) : null, d.change !== undefined ? h('small', {}, ` (change ${fmt(d.change, 4)})`) : null)),
    get_weather: (d) => h('div', {},
      h('div', { class: 'wx' },
        h('div', { class: 'wx-temp' }, Math.round(d.current.temperature_c) + '°'),
        h('div', {}, h('div', { class: 'wx-cond' }, d.current.condition), h('div', { class: 'wx-loc' }, d.location),
          h('div', { class: 'wx-meta' },
            h('span', {}, icon('thermometer-half'), ` Feels ${Math.round(d.current.feels_like_c)}°`),
            h('span', {}, icon('droplet'), ` ${d.current.humidity_percent}%`),
            h('span', {}, icon('wind'), ` ${d.current.wind_kmh} km/h`)))),
      h('div', { class: 'wx-days' }, d.forecast.map((f) => h('div', { class: 'wx-day' },
        h('b', {}, new Date(f.date + 'T00:00').toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric' })),
        `${Math.round(f.max_c)}° / ${Math.round(f.min_c)}°`, h('div', { class: 'tool-muted' }, f.condition),
        f.rain_chance_percent !== null ? h('div', { class: 'tool-muted' }, `Rain ${f.rain_chance_percent}%`) : null)))),
    convert_currency: (d) => h('div', {},
      h('div', { class: 'big-result' }, `${fmt(d.amount)} ${d.from} = ${fmt(d.converted)} ${d.to}`),
      h('div', { class: 'kv-mini' }, h('span', {}, `1 ${d.from} = ${fmt(d.rate, 6)} ${d.to}`), h('span', {}, `1 ${d.to} = ${fmt(d.inverse_rate, 6)} ${d.from}`),
        h('span', {}, 'Updated ' + (d.rates_updated || '').replace(' +0000', ' UTC')))),
    list_tasks: (d) => listOrEmpty(d.tasks, taskRow, 'No tasks match.'),
    create_task: (d) => h('ul', { class: 'item-list' }, taskRow(d.created)),
    update_task: (d) => h('ul', { class: 'item-list' }, taskRow(d.updated)),
    complete_task: (d) => h('ul', { class: 'item-list' }, taskRow(d.completed || d.task)),
    delete_task: (d) => h('div', {}, icon('trash3'), ` Deleted task #${d.deleted.id} “${d.deleted.title}”`),
    list_reminders: (d) => listOrEmpty(d.reminders, reminderRow, 'No upcoming reminders.'),
    create_reminder: (d) => h('ul', { class: 'item-list' }, reminderRow(d.created)),
    update_reminder: (d) => h('ul', { class: 'item-list' }, reminderRow(d.updated)),
    delete_reminder: (d) => h('div', {}, icon('trash3'), ` Removed reminder #${d.deleted.id} “${d.deleted.title}”`),
    search_notes: (d) => listOrEmpty(d.notes, noteRow, 'No notes found.'),
    create_note: (d) => h('ul', { class: 'item-list' }, noteRow(d.created)),
    update_note: (d) => h('ul', { class: 'item-list' }, noteRow(d.updated)),
    read_note: (d) => h('div', {}, h('b', {}, d.note.title), h('div', { style: 'white-space:pre-wrap;margin-top:6px' }, d.note.content)),
    delete_note: (d) => h('div', {}, icon('trash3'), ` Deleted note #${d.deleted.id} “${d.deleted.title}”`),
    web_search: (d) => h('div', {},
      d.results.length ? h('ul', { class: 'search-results' }, d.results.map((r) => h('li', {},
        h('a', { href: r.url, target: '_blank', rel: 'noopener noreferrer' }, r.title), h('div', { class: 'url' }, r.url), h('p', {}, r.snippet))))
        : h('div', { class: 'tool-muted' }, 'No results.'),
      h('div', { class: 'tool-muted', style: 'font-size:12px;margin-top:8px' }, 'Source: ' + d.provider)),
    get_current_datetime: (d) => h('div', {}, h('div', { class: 'big-result' }, d.time_12h, h('small', {}, ` ${d.weekday}, ${d.date}`)), kvMini({ timezone: d.timezone, offset: d.utc_offset })),
    date_difference: (d) => h('div', {}, h('div', { class: 'big-result' }, fmt(d.days, 0) + ' days'), kvMini({ from: d.start_date, to: d.end_date, weeks: d.whole_weeks_and_days, months: d.whole_months, years: d.years })),
    get_weekday: (d) => h('div', { class: 'big-result' }, d.weekday, h('small', {}, ' ' + d.date)),
    days_until: (d) => h('div', {}, h('div', { class: 'big-result' }, fmt(Math.abs(d.days), 0) + (Math.abs(d.days) === 1 ? ' day' : ' days'), h('small', {}, ' ' + (d.days < 0 ? 'ago' : d.days === 0 ? 'today' : 'to go'))), kvMini({ target: `${d.target_weekday}, ${d.target_date}`, today: d.today })),
    add_to_date: (d) => h('div', { class: 'big-result' }, d.result_date, h('small', {}, ' ' + d.weekday)),
  };

  function create(call) {
    const cat = call.category && call.category !== 'unknown' ? call.category : categoryOf(call.name);
    const card = h('div', { class: 'tool-card', dataset: { callId: call.id } },
      h('div', { class: 'tool-head' },
        h('span', { class: 't-ico' }, icon((META[cat] || META.unknown).icon)),
        h('span', { class: 't-name' }, call.label || LABELS[call.name] || call.name),
        h('span', { class: 't-fn mono' }, call.name + '()'),
        h('span', { class: 't-state' }, h('span', { class: 'spinner' }), 'Running')),
      h('div', { class: 'tool-body' }, h('span', { class: 'tool-muted' }, 'Working…')));
    const args = call.arguments || {};
    if (Object.keys(args).length) {
      card.append(h('details', { class: 'tool-args' }, h('summary', {}, 'Arguments sent by the model'), h('pre', {}, JSON.stringify(args, null, 2))));
    }
    return card;
  }

  function setState(card, kind, text, ms) {
    const st = card.querySelector('.t-state');
    st.className = 't-state ' + kind;
    const ico = { ok: 'check-circle-fill', err: 'x-circle-fill', wait: 'shield-exclamation', cancel: 'slash-circle' }[kind];
    st.replaceChildren(icon(ico), text + (ms ? ` · ${ms} ms` : ''));
  }

  function fill(card, result) {
    const body = card.querySelector('.tool-body');
    if (result.cancelled) {
      setState(card, 'cancel', 'Cancelled');
      body.replaceChildren(h('span', { class: 'tool-muted' }, 'Not run. ' + (result.error || '')));
      return;
    }
    if (!result.ok) {
      setState(card, 'err', 'Failed', result.duration_ms);
      body.replaceChildren(h('div', { class: 'tool-error' }, icon('exclamation-circle'), h('span', {}, result.error || 'The tool failed.')));
      return;
    }
    setState(card, 'ok', 'Done', result.duration_ms);
    const render = RENDER[card.querySelector('.t-fn').textContent.replace('()', '')];
    try {
      body.replaceChildren(render ? render(result.data) : h('pre', { class: 'mb-0' }, JSON.stringify(result.data, null, 2)));
    } catch (e) {
      body.replaceChildren(h('pre', { class: 'mb-0' }, JSON.stringify(result.data, null, 2)));
    }
  }

  function awaiting(card) {
    setState(card, 'wait', 'Needs your confirmation');
    card.querySelector('.tool-body').replaceChildren(h('span', { class: 'tool-muted' }, 'Waiting for you to confirm or cancel below.'));
  }

  window.ToolCards = { create, fill, awaiting, categoryOf, LABELS };
})();
