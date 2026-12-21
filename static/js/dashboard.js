/* Dashboard: KPI tiles, two Chart.js charts (with table views) and activity lists. */
(function () {
  'use strict';
  const { h, icon, api, toast } = window.TM;
  const CAT_ICON = { calculator: 'calculator', weather: 'cloud-sun', tasks: 'check2-square', reminders: 'alarm',
    currency: 'currency-exchange', datetime: 'calendar3', notes: 'journal-text', search: 'globe2' };
  let charts = [];
  let last = null;

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  function chartDefaults() {
    Chart.defaults.font.family = 'Inter, system-ui, sans-serif';
    Chart.defaults.font.size = 12;
    Chart.defaults.color = css('--text-2');
    Chart.defaults.borderColor = css('--border');
  }

  function tooltip() {
    return {
      backgroundColor: css('--surface'), titleColor: css('--text'), bodyColor: css('--text-2'),
      borderColor: css('--border-strong'), borderWidth: 1, padding: 10, displayColors: false,
    };
  }

  function drawCharts(d) {
    charts.forEach((c) => c.destroy());
    charts = [];
    chartDefaults();
    const series = css('--series-1');
    const grid = { color: css('--border'), drawTicks: false };

    const labels = d.daily.map((x) => new Date(x.date + 'T00:00').toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric' }));
    charts.push(new Chart(document.getElementById('dailyChart'), {
      type: 'line',
      data: { labels, datasets: [{ label: 'Tool calls', data: d.daily.map((x) => x.count), borderColor: series, backgroundColor: series,
        borderWidth: 2, pointRadius: 4, pointHoverRadius: 6, pointBorderColor: css('--surface'), pointBorderWidth: 2, cubicInterpolationMode: 'monotone' }] },
      options: {
        maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
        plugins: { legend: { display: false }, tooltip: { ...tooltip(), callbacks: { label: (c) => `${c.parsed.y} tool call${c.parsed.y === 1 ? '' : 's'}` } } },
        scales: { x: { grid: { display: false } }, y: { beginAtZero: true, ticks: { precision: 0, padding: 8 }, grid, border: { display: false } } },
      },
    }));

    const top = d.tool_usage.slice(0, 8);
    document.getElementById('toolEmpty').hidden = top.length > 0;
    document.getElementById('toolChart').parentElement.hidden = top.length === 0;
    if (top.length) {
      charts.push(new Chart(document.getElementById('toolChart'), {
        type: 'bar',
        data: { labels: top.map((t) => t.label), datasets: [{ label: 'Calls', data: top.map((t) => t.count), backgroundColor: series,
          borderRadius: { topRight: 4, bottomRight: 4 }, borderSkipped: 'start', barThickness: 14, maxBarThickness: 16 }] },
        options: {
          indexAxis: 'y', maintainAspectRatio: false,
          plugins: { legend: { display: false }, tooltip: { ...tooltip(), callbacks: { label: (c) => `${c.parsed.x} call${c.parsed.x === 1 ? '' : 's'}` } } },
          scales: { x: { beginAtZero: true, ticks: { precision: 0 }, grid, border: { display: false } }, y: { grid: { display: false } } },
        },
      }));
    }

    fillTable('dailyTable', ['Day', 'Tool calls'], d.daily.map((x, i) => [labels[i], x.count]));
    fillTable('toolTable', ['Tool', 'Calls'], d.tool_usage.map((t) => [t.label, t.count]));
  }

  function fillTable(id, head, rows) {
    document.getElementById(id).replaceChildren(
      h('thead', {}, h('tr', {}, head.map((x, i) => h('th', { class: i ? 'num' : '' }, x)))),
      h('tbody', {}, rows.length ? rows.map((r) => h('tr', {}, r.map((v, i) => h('td', { class: i ? 'num' : '' }, v))))
        : h('tr', {}, h('td', { colspan: 2, class: 'tool-muted' }, 'No data yet.'))));
  }

  function list(id, items, row, empty) {
    const ul = document.getElementById(id);
    ul.replaceChildren(...(items.length ? items.map(row) : [h('li', { class: 'empty' }, empty)]));
  }

  function render(d) {
    last = d;
    const t = d.totals;
    document.querySelectorAll('[data-k]').forEach((el) => {
      const k = el.dataset.k;
      el.textContent = k === 'tool_success_rate' ? (t.tools_executed ? `${t.tool_success_rate}% succeeded` : '') : t[k].toLocaleString('en-IN');
    });
    drawCharts(d);
    list('recentActivity', d.recent_activity, (a) => h('li', {},
      h('span', { class: 'a-ico' }, icon(CAT_ICON[a.category] || 'tools')),
      h('div', { class: 'a-main' }, h('div', {}, a.label), h('div', { class: 'a-sub' }, `${a.at.replace('T', ' ')} · ${a.duration_ms} ms`)),
      a.success ? h('span', { class: 'pill ok' }, icon('check2'), 'OK') : h('span', { class: 'pill high', title: a.error || '' }, icon('x'), 'Failed')),
    'Nothing yet. Tool runs from the chat appear here.');
    list('pendingTasks', d.pending_tasks, (x) => h('li', {},
      h('span', { class: 'a-ico' }, icon('circle')),
      h('div', { class: 'a-main' }, h('div', {}, x.title), h('div', { class: 'a-sub' }, x.due_date ? 'Due ' + x.due_date : 'No due date')),
      h('span', { class: 'pill ' + x.priority }, x.priority)), 'No pending tasks.');
    list('upcomingReminders', d.upcoming_reminders, (r) => h('li', {},
      h('span', { class: 'a-ico' }, icon('alarm')),
      h('div', { class: 'a-main' }, h('div', {}, r.title), h('div', { class: 'a-sub' }, `${r.weekday}, ${r.remind_at}`))), 'No upcoming reminders.');
  }

  async function load() {
    try { render(await api('/api/dashboard/stats')); } catch (e) { toast(e.message, 'error'); }
  }

  document.getElementById('refreshBtn').addEventListener('click', load);
  document.querySelectorAll('[data-table-toggle]').forEach((b) => b.addEventListener('click', () => {
    const t = document.getElementById(b.dataset.tableToggle);
    t.hidden = !t.hidden;
    b.textContent = t.hidden ? 'Table' : 'Hide table';
  }));
  document.addEventListener('tm:theme', () => { if (last) drawCharts(last); });
  load();
})();
