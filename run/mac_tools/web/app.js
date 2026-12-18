'use strict';
const $ = selector => document.querySelector(selector);
const all = selector => document.querySelectorAll(selector);
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function svg(tag, attrs) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}
const paths = {
  overview:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  work:'M2 6a1 1 0 0 1 1-1h6l2 2h10a1 1 0 0 1 1 1v11H2zM2 10h20',
  system:'M2 4h20v13H2zM12 17v3M8 20h8',
  refresh:'M20 9a8.5 8.5 0 0 0-14-3L3 9m0-5v5h5m-4 6a8.5 8.5 0 0 0 14 3l3-3m0 5v-5h-5',
  copy:'M8 8h12v13H8zM4 16H3V3h12v1',
  moon:'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11Z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2',
  CPU:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m14 0h3M2 15h3m14 0h3',
  Memory:'M2 6h20v11H2zM6 10v3m4-3v3m4-3v3m4-3v3M6 17v2m4-2v2m4-2v2m4-2v2',
  Disk:'M2 14l3-9h14l3 9v5H2zM2 14h20M6 16.5h.1m3 0h.1',
  Battery:'M2 6h17v12H2zM22 10v4M11 9l-2 3h3l-2 3',
  storage:'M12 2 1 8l11 6 11-6zM2 12l10 5 10-5M2 16l10 5 10-5',
  calendar:'M3 5h18v16H3zM7 3v4m10-4v4M3 10h18M7 14h1m4 0h1m3 0h1M7 17h1m4 0h1',
  papers:'M12 6C9 4 6 4 2 5v14q6-2 10 1 4-3 10-1V5c-4-1-7-1-10 1v14',
  photos:'M2 7h5l2-3h6l2 3h5v13H2zM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  git:'M6 3v12m0 0a3 3 0 1 1 0 6 3 3 0 1 1 0-6M18 9a3 3 0 1 1 0-6 3 3 0 1 1 0 6ZM18 9q0 9-9 9',
  review:'M2 14 6 4h12l4 10v6H2zM2 14h6l2 3h4l2-3h6',
  network:'M2 8q10-9 20 0M5 12q7-7 14 0M8 16q4-4 8 0M12 20h.01',
  backup:'M3 10a9 9 0 1 1 2 8M3 4v6h6m3-3v6l4 2',
  brew:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10M8 4.5l9 5',
  drift:'M3 7h5m4 0h9M3 17h9m4 0h5M8 4h4v6H8zM12 14h4v6h-4z'
};
function icon(name) {
  const node = svg('svg', {viewBox:'0 0 24 24', class:'icon', 'aria-hidden':'true', fill:'none',
    stroke:'currentColor', 'stroke-width':1.8, 'stroke-linecap':'round', 'stroke-linejoin':'round'});
  node.append(svg('path', {d:paths[name]}));
  return node;
}
for (const button of all('[data-icon]')) button.prepend(icon(button.dataset.icon));
function theme(mode) {
  document.documentElement.dataset.theme = mode;
  $('#theme').replaceChildren(icon(mode === 'dark' ? 'sun' : 'moon'));
  localStorage.theme = mode;
}
theme(localStorage.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
$('#theme').onclick = () => theme(localStorage.theme === 'dark' ? 'light' : 'dark');

let timeout;
for (const cmd of ['organize','audit','clean','health','doctor','backup','network','update','icons']) {
  const command = 'mac ' + cmd;
  const button = el('button', '', command);
  button.title = 'Copy ' + command;
  button.append(icon('copy'));
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(command);
      $('#toast').textContent = 'Copied “' + command + '”';
    } catch { $('#toast').textContent = 'Copy manually: ' + command; }
    clearTimeout(timeout);
    timeout = setTimeout(() => $('#toast').textContent = '', 2000);
  };
  $('#commands').append(button);
}

const titles = {storage:'Johnny.Decimal', calendar:'Upcoming events', papers:'Recent papers',
  photos:'Photo imports', git:'Git repositories', review:'File review', brew:'Homebrew',
  drift:'Configuration drift', network:'Network', backup:'Backups'};
const system = ['network', 'backup', 'brew', 'drift'];
const panels = {};
for (const name of Object.keys(titles)) {
  const panel = el('article');
  panel.id = name;
  panels[name] = panel;
  $('#cards').append(panel);
}
for (const button of all('nav button')) button.onclick = () => {
  const view = button.dataset.view;
  for (const tab of all('nav button')) tab.setAttribute('aria-pressed', String(tab === button));
  $('h1').textContent = button.textContent;
  document.title = 'My Mac · ' + button.textContent;
  $('#health').hidden = view === 'work';
  for (const [name, panel] of Object.entries(panels)) {
    panel.hidden = view !== 'overview' && system.includes(name) !== (view === 'system');
  }
  window.scrollTo(0, 0);
};

function resources(data) {
  const section = $('#health');
  if (!data?.gauges) {
    section.replaceChildren(el('p', 'placeholder', data?.note || 'Sampling system resources…'));
    return;
  }
  const wrap = el('div', 'gauge-wrap');
  for (const g of data.gauges) {
    const stat = el('div', 'stat');
    const info = el('div');
    info.append(el('span','',g.label), el('strong','',g.value), el('small','',g.note));
    const ring = svg('svg', {class:'ring', viewBox:'0 0 56 56', 'aria-hidden':'true'});
    const circle = {cx:28, cy:28, r:24, pathLength:100};
    ring.append(svg('circle',circle));
    if (g.percent !== null) ring.append(svg('circle',{...circle, 'stroke-dasharray':g.percent + ' 100'}));
    const glyph = icon(g.label);
    for (const [attr, value] of Object.entries({x:17, y:17, width:22, height:22})) glyph.setAttribute(attr,value);
    ring.append(glyph);
    stat.append(info,ring);
    stat.title = (g.percent === null ? '' : g.percent + '% · ') + data.rows.slice(4).map(r => r.join(' ')).join(' · ');
    wrap.append(stat);
  }
  section.replaceChildren(wrap);
  if (data.status !== 'ok') section.append(el('p','placeholder warn',data.summary));
}

const expanded = new Set();
function render(name, data) {
  if (name === 'health') return resources(data);
  const panel = panels[name];
  const head = el('div','card-head');
  const title = el('div','heading');
  title.append(icon(name),el('h2','',titles[name]));
  head.append(title);
  panel.replaceChildren(head);
  if (!data) {
    panel.append(el('p','placeholder','Checking…'));
    return;
  }
  const summary = el('span','summary ' + data.status,data.summary);
  summary.title = 'Checked ' + new Date(data.checked * 1000).toLocaleTimeString();
  head.append(summary);
  const limit = {storage:6,calendar:4,papers:3,drift:3}[name] || 5;
  const rows = expanded.has(name) ? data.rows : data.rows.slice(0,limit);
  const sizes = data.sizes || (name === 'photos' && rows.map(r => Number(r[1].replaceAll(',',''))));
  rows.forEach(([label,value],index) => {
    const row = el('div','row');
    if (name === 'calendar') {
      const [date, clock] = value.split(' · ');
      const parts = date.replaceAll(',','').split(' ');
      if (clock && parts.length === 3 && /^\d+$/.test(parts[2])) {
        const day = el('div','day');
        day.append(el('small','',parts[1]),String(Number(parts[2])));
        row.append(day);
        value = parts[0] + ' · ' + clock;
      }
    }
    row.append(el('span','',label));
    if (sizes) {
      row.classList.add('graph');
      const track = el('div','track');
      const fill = el('div','fill bar' + (index % 4));
      fill.style.width = (sizes[index] * 100 / Math.max(1,...sizes)) + '%';
      track.append(fill);
      row.append(track);
    }
    row.append(el('span','value',value));
    panel.append(row);
  });
  if (data.rows.length > limit) {
    const button = el('button','more',expanded.has(name) ? 'Show less' : 'Show all ' + data.rows.length);
    button.setAttribute('aria-expanded', String(expanded.has(name)));
    button.onclick = () => {
      if (!expanded.delete(name)) expanded.add(name);
      render(name, data);
      panel.querySelector('button').focus({preventScroll:true});
    };
    panel.append(button);
  }
  if (data.note) panel.append(el('p','note',data.note));
}

const key = location.hash.slice(1) || sessionStorage.getItem('dashboardKey');
if (location.hash) history.replaceState(null, '', '/');
if (key) sessionStorage.setItem('dashboardKey', key);
let timer, fetching = false;
const checked = {};
const refresh = $('#refresh');
const message = $('#message');
const sync = $('#sync');
function dateLabel() {
  $('#date').textContent = new Date().toLocaleDateString('en-US', {weekday:'long',month:'long',day:'numeric',year:'numeric'});
}
async function poll(force=false) {
  if (fetching || (document.hidden && !force)) return;
  clearTimeout(timer);
  fetching = true;
  dateLabel();
  let next = 15000;
  if (force) sync.textContent = 'Refreshing…';
  try {
    const response = await fetch('/api', {headers:{Authorization:'Bearer ' + key,'X-Refresh':force?'1':'0'},
      signal:AbortSignal.timeout(10000)});
    if (response.status === 401) {
      message.textContent = 'Open this private dashboard by running mac dashboard in Terminal.';
      message.hidden = false;
      $('#cards').hidden = $('#health').hidden = true;
      sync.textContent = 'Locked';
      refresh.disabled = true;
      next = 0;
      return;
    }
    if (!response.ok) throw new Error();
    const {cards,busy} = await response.json();
    for (const [name,data] of Object.entries(cards)) {
      if (checked[name] !== data.checked) render(name,data);
      checked[name] = data.checked;
    }
    message.hidden = true;
    refresh.disabled = busy.length > 0;
    sync.textContent = busy.length ? 'Checking ' + busy.length + '…' :
      'Updated ' + new Date().toLocaleTimeString([], {hour:'numeric',minute:'2-digit'});
    if (busy.length) next = 1200;
  } catch {
    sync.textContent = 'Offline';
    message.textContent = 'Showing the last available readings. Run mac dashboard to reconnect.';
    message.hidden = false;
    refresh.disabled = false;
  } finally {
    fetching = false;
    if (next) timer = setTimeout(poll,next);
  }
}
for (const name of ['health',...Object.keys(titles)]) render(name);
refresh.onclick = () => poll(true);
document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
dateLabel();
poll();
