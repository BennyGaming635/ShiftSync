'use strict';

const list = document.querySelector('#release-list');
const status = document.querySelector('#release-status');
const controls = [...document.querySelectorAll('[data-channel]')];
const date = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });
let releases = [];
let selected = 'all';
let loaded = false;
let failed = false;

function link(text, href) {
  const anchor = document.createElement('a');
  anchor.className = 'button';
  anchor.textContent = text;
  anchor.href = href;
  return anchor;
}
function render() {
  if (!loaded || failed) return;
  const visible = releases.filter(item => selected === 'all' || item.channel === selected);
  const shown = visible.slice(0, 12);
  status.textContent = shown.length ? (visible.length > shown.length ? 'Showing ' + shown.length + ' recent releases' :
    shown.length + (shown.length === 1 ? ' release' : ' releases')) : 'No releases in this channel.';
  list.replaceChildren(...shown.map(item => {
    const row = document.createElement('li');
    const copy = document.createElement('div');
    const title = document.createElement('h3');
    const detail = document.createElement('p');
    title.textContent = item.version;
    detail.textContent = (item.channel === 'beta' ? 'Beta' : 'Regular') + ' · ' + date.format(new Date(item.published));
    copy.append(title, detail);
    const actions = document.createElement('div');
    actions.className = 'actions';
    actions.append(link('Release notes', item.notes));
    if (item.installer) actions.append(link('Installer', item.installer));
    row.append(copy, actions);
    return row;
  }));
}
for (const control of controls) {
  control.addEventListener('click', () => {
    selected = control.dataset.channel;
    for (const filter of controls) filter.setAttribute('aria-pressed', String(filter === control));
    render();
  });
}
fetch('/api/releases').then(response => {
  if (!response.ok) throw new Error('Release feed unavailable');
  return response.json();
}).then(result => {
  if (!Array.isArray(result.releases)) throw new Error('Release feed unavailable');
  releases = result.releases;
  loaded = true;
  render();
}).catch(() => {
  failed = true;
  status.replaceChildren('The tracker is temporarily unavailable. ',
    link('View releases on GitHub', 'https://github.com/BennyGaming635/ShiftSync/releases'));
});
