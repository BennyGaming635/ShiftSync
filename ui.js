'use strict';

const el = id => document.getElementById(id);
const put = (id, value) => { el(id).textContent = value; };
const desktop = window.chrome?.webview;
const revolution = window.shiftSyncRevolution === true;
if (revolution) {
  document.documentElement.classList.add('revolution');
  if (window.shiftSyncNativeNavigation) {
    document.documentElement.classList.add('native-navigation');
    const dashboard = el('dashboard');
    new MutationObserver(() => desktop.postMessage({action:'navigation-visible',visible:!dashboard.hidden}))
      .observe(dashboard,{attributes:true,attributeFilter:['hidden']});
  }
  el('revolutionBanner').hidden = false;
}
el('revolutionActivity').onclick = () => showView('activity');
const sessionFromLink = new URLSearchParams(location.hash.slice(1)).get('session');
if (sessionFromLink) {
  sessionStorage.setItem('shiftSyncSession', sessionFromLink);
  history.replaceState(null, '', location.pathname);
}
function localRequest(path, options = {}) {
  const headers = new Headers(options.headers);
  const session = sessionStorage.getItem('shiftSyncSession');
  if (session) headers.set('X-ShiftSync-Session', session);
  return fetch(path, {...options, headers});
}
el('downloadCalendar').onclick = async event => {
  event.preventDefault();
  const response = await localRequest('/shifts.ics');
  if (!response.ok) { message('Calendar export is unavailable. Reopen Shift Sync.', true); return; }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = 'work-shifts.ics';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
const form = el('settingsForm');
if (revolution) el('settingsView').append(form);
const destinations = {roster:'MyJob roster', punches:'MyJob punches', calendar:'Apple Calendar', excel:'Excel', holidays:'Public holidays'};
const views = ['roster','punch','pay','activity'];
const dateFormat = new Intl.DateTimeFormat(undefined, {dateStyle:'medium', timeStyle:'short'});
const shiftTime = timestamp => timestamp.slice(0, 10) + ' ' + timestamp.slice(11, 16);
const at = value => value ? dateFormat.format(new Date(value)) : 'No successful sync yet';
const hours = value => value ? (value / 60).toFixed(2) : '–';
let current, busy = false, pulling = false, rosterReady = false, nextPull = 0;
let setupOpen = false, step = 0, breakShift, workedShift;
let requestVersion = 0;
let holidayAreas = [];

function message(text, error = false) {
  for (const id of ['message', 'setupMessage']) {
    put(id, text);
    el(id).classList.toggle('error', error);
  }
}
function makeRows(id, entries) {
  const body = el(id).tBodies[0];
  body.replaceChildren(...entries.map(values => {
    const row = document.createElement('tr');
    for (const value of values) {
      const cell = row.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    }
    return row;
  }));
}
function currency(value) {
  const code = current.currency || 'AUD';
  return new Intl.NumberFormat(code === 'NZD' ? 'en-NZ' : 'en-AU', {style:'currency', currency:code}).format(value / 100);
}
function renderUpdates(update) {
  if (!update) return;
  const selector = el('updateChannel');
  if (!selector.disabled && update.channel) selector.value = update.channel;
  put('versionStatus', 'Installed ' + update.current + ' · ' + (update.channel === 'beta' ? 'Beta' : 'Regular') + '. ' + (update.checking ? 'Checking GitHub…' :
      update.message || (update.available ? update.version + ' is available.' :
      update.version ? 'You have the latest release.' : 'Check GitHub for the latest release.')));
  put('releaseNotes', update.available ? update.notes || '' : '');
  el('releaseLink').hidden = !update.home;
  el('releaseLink').href = update.release || update.home;
  el('installUpdate').hidden = !update.available;
  el('checkUpdates').disabled = update.checking;
  el('forgetUpdateToken').hidden = !update.connected;
  renderUpdateSheet(update);
}
function renderUpdateSheet(update) {
  if (!el('updateDialog').open) return;
  const progress = update.progress || {};
  const active = ['downloading', 'verifying'].includes(progress.phase);
  const ready = progress.phase === 'ready';
  const incremental = Boolean(window.shiftSyncInstalled && update.patch);
  put('updateVersion', 'Shift Sync ' + (update.version || ''));
  const notes = update.notes || 'See the GitHub release for details.';
  const panel = el('updateNotes');
  if (panel.dataset.source !== notes) {
    panel.dataset.source = notes;
    panel.replaceChildren(...notes.split('\n').filter(line => line.trim()).map(line => {
      const heading = /^#{1,6}\s+/.test(line);
      const bullet = /^\s*[-*]\s+/.test(line);
      const item = document.createElement(heading ? 'h4' : 'p');
      item.className = bullet ? 'update-note-item' : '';
      item.textContent = line.replace(/^#{1,6}\s+|^\s*[-*]\s+/g, '');
      return item;
    }));
  }
  el('updateProgress').hidden = !active && !ready;
  el('updateProgress').value = progress.percent || 0;
  const eta = progress.eta == null ? 'Estimating time remaining…' :
    progress.eta < 60 ? 'About ' + progress.eta + ' seconds remaining' :
      'About ' + Math.ceil(progress.eta / 60) + ' minutes remaining';
  const status = {
    downloading: (progress.percent || 0) + '% downloaded · ' + eta,
    verifying: 'Verifying the downloaded files…',
    ready: 'Download verified. Shift Sync will close briefly to apply the update.',
    failed: progress.message
  };
  put('updateState', status[progress.phase] || update.message || (update.returning ?
    'Run the regular installer to leave Beta.' : incremental ?
    (update.patch.size / 1048576).toFixed(1) + ' MB · Only changed files will be installed.' :
    'This version needs the full installer.'));
  el('fullInstaller').hidden = !update.installer;
  if (update.installer) el('fullInstaller').href = update.installer;
  el('performUpdate').hidden = !incremental;
  el('performUpdate').disabled = active;
  put('performUpdate', ready ? 'Install and restart' : 'Download update');
}
el('installUpdate').onclick = () => {
  el('updateDialog').showModal();
  renderUpdateSheet(current.updates);
};
el('performUpdate').onclick = () => {
  const ready = current.updates.progress?.phase === 'ready';
  el('performUpdate').disabled = true;
  put('updateState', ready ? 'Opening the update helper…' : 'Starting download…');
  desktop?.postMessage({action:ready ? 'apply-update' : 'download-update'});
};
el('updateChannel').onchange = async event => {
  const selector = event.target;
  selector.disabled = true;
  await post('update-channel', {channel:selector.value}, 'Update channel saved.', 'updateError');
  selector.disabled = false;
  selector.value = current.updates.channel;
};
el('checkUpdates').onclick = () => post('check-updates', {}, '', 'updateError');
el('forgetUpdateToken').onclick = () => post('update-token', {token:''}, 'Old update token removed.', 'updateError');
desktop?.addEventListener('message', event => {
  if (event.data.update_refresh) refresh();
  if (event.data.update_error) {
    put('updateState', event.data.update_error);
    el('performUpdate').disabled = false;
  }
});
setInterval(() => { if (el('updateDialog').open || el('secureSyncDialog').open) refresh(); }, 1000);

function renderAmounts() {
  const weeks = [...new Set([...Object.keys(current.pay_amounts || {}), ...Object.keys(current.reconciliation || {})])].sort().reverse();
  const selector = el('amountWeek');
  const selected = weeks.includes(selector.value) ? selector.value : weeks[0];
  renderCloseWeek(selected);
  selector.replaceChildren(...weeks.map(week => new Option(week, week, false, week === selected)));
  const amount = current.pay_amounts?.[selected];
  el('amountTable').hidden = !amount || Boolean(amount.missing);
  put('amountStatus', amount?.missing || (amount ? 'Rates effective ' + amount.rate_week + '. Overtime remains a manual Excel adjustment.' : 'Refresh the roster to estimate pay.'));
  renderPayslip(selected);
  if (!amount || amount.missing) return;
  makeRows('amountTable', [...Object.entries(amount.categories), ['Allowances',amount.allowances],
    ['Gross estimate', amount.gross],['Deductions',amount.deductions],['Net estimate',amount.net]]
    .map(([name, value]) => [name, currency(value)]));
}
const payslipLabels = {ordinary:'Ordinary wages',penalties:'Penalty wages',allowances:'Allowances',deductions:'Deductions',net:'Net pay'};
function renderPayslip(week) {
  const result = current.reconciliation?.[week];
  el('payslipTable').hidden = !result?.comparisons.length;
  put('openPayslip', result ? 'Edit payslip' : 'Enter payslip');
  if (!result) {
    put('payslipStatus', 'Enter actual pay for this week to compare it with the estimate.');
    return;
  }
  if (!result.comparisons.length) {
    put('payslipStatus', 'Received ' + currency(result.actual.net) + '. A workbook estimate is needed to calculate the difference.');
    return;
  }
  makeRows('payslipTable', result.comparisons.map(row => [
    payslipLabels[row.key], currency(row.estimate), row.actual === null ? '–' : currency(row.actual),
    row.difference === null ? '–' : currency(row.difference)
  ]));
  put('payslipStatus', result.residual === null ? 'Enter all components to explain the net difference.' :
      result.residual ? 'Unexplained net difference ' + currency(result.residual) : 'The entered components explain the net difference.');
}
el('amountWeek').onchange = renderAmounts;
let reviewPunch, closeWeekChoice;
function openPunchReview(punch) {
  reviewPunch = punch;
  const options = current.shifts.filter(shift => !shift.retired && !shift.worked &&
    shift.begin.slice(0,10) === punch.begin.slice(0,10));
  el('resolvePunchTarget').replaceChildren(new Option('Record as unrostered work',''),
    ...options.map(shift => new Option(shift.location + ' · ' + shiftTime(shift.begin), shift.uid)));
  put('resolvePunchInfo', punch.location + ' · ' + shiftTime(punch.begin) + ' to ' + shiftTime(punch.end));
  put('resolvePunchError','');
  el('resolvePunchDialog').showModal();
}
el('savePunchDecision').onclick = async () => {
  if (await post('resolve-punch',{punch:reviewPunch.uid,target:el('resolvePunchTarget').value},
      'Worked hours saved.','resolvePunchError')) el('resolvePunchDialog').close();
};
function renderReviewInbox() {
  const entries = [];
  for (const [week,count] of Object.entries(current.incomplete_punches || {}))
    entries.push(item('Incomplete punches', count + ' entries for the week of ' + week + '. Check MyJob for missing clock times.'));
  for (const shift of current.shifts.filter(shift => shift.pending_breaks.length || shift.break_timer_active)) {
    const label = shift.break_timer_active ? 'Break timer running' : 'Timed breaks need review';
    const row = item(label,shift.location+' · '+shiftTime(shift.begin));
    row.append(button('Open shift',()=>openShiftPanel(shift)));
    entries.push(row);
  }
  for (const shift of current.shifts.filter(shift => !shift.retired && !shift.worked &&
        !shift.pending_breaks.length && !shift.break_timer_active &&
        Date.parse(shift.end)<Date.now() && shift.begin.slice(0,10)>=dateKey(Date.now()-14*DAY_MS)).slice(-12)) {
    const row = item('Missing worked times',shift.location+' · '+shiftTime(shift.begin));
    row.append(button('Enter times',()=>editWorked(shift)));
    entries.push(row);
  }
  for (const failure of latestSyncFailures()) entries.push(item(destinations[failure.destination] || failure.destination,failure.message,failure.time));
  for (const alert of current.alerts.filter(alert=>!alert.read).slice(0,8)) entries.push(item(alert.kind,alert.detail,alert.time));
  el('reviewItems').replaceChildren(...entries);
}
function renderCloseWeek(week) {
  const snapshot = current.closed_pay_weeks?.[week];
  const eligible = week && dateValue(todayAtWork()) >= dateValue(week) + 7 * DAY_MS;
  el('openCloseWeek').hidden = Boolean(snapshot) || !eligible;
  el('openPayslip').disabled = Boolean(snapshot);
  put('closeWeekStatus',snapshot ? 'Snapshot saved ' + at(snapshot) : eligible ? 'This week can be closed.' : '');
}
el('openCloseWeek').onclick = () => {
  closeWeekChoice = el('amountWeek').value;
  put('closeWeekInfo','Week starting ' + closeWeekChoice);
  put('closeWeekError','');
  el('closeWeekDialog').showModal();
};
el('confirmCloseWeek').onclick = async () => {
  if (await post('close-pay-week',{week:closeWeekChoice},'Pay week closed.','closeWeekError'))
    el('closeWeekDialog').close();
};


function holidayTime(minutes) {
  return String(Math.floor(minutes / 60)).padStart(2, '0') + ':' + String(minutes % 60).padStart(2, '0');
}
function renderHolidays() {
  if (!current) return;
  const region = current.settings.jurisdiction;
  const years = [...new Set([...current.holiday_years, ...current.holidays.map(row => row.date.slice(0, 4))])].sort();
  const field = el('holidayYear');
  const now = new Date().getFullYear().toString();
  const selected = years.includes(field.value) ? field.value : years.includes(now) ? now : years.at(-1);
  field.replaceChildren(...years.map(year => new Option(year, year, false, year === selected)));
  const list = current.holidays.filter(row => row.date.startsWith(selected));
  put('holidayPlace', region);
  put('holidayRange', current.jurisdictions[region][0] + ' · published ' + current.holiday_years.join('–'));
  makeRows('holidayTable', list.map(row => [
    row.date, row.name + (row.tentative ? ' (subject to change)' : ''), row.start === 0 && row.end === 1440 ? 'All day' :
      holidayTime(row.start) + '–' + holidayTime(row.end), row.area || 'Across jurisdiction'
  ]));
  put('holidayNote', region === 'VIC' && selected === '2027' && !list.some(row => row.name.includes('AFL Grand Final'))
    ? 'The 2027 AFL Grand Final holiday date is pending.'
    : list.length ? '' : 'No holidays in the selected year.');
  const outside = current.shifts.some(shift => !current.holiday_years.includes(shift.begin.slice(0, 4)) ||
                                              !current.holiday_years.includes(shift.end.slice(0, 4)));
  put('holidayCoverage', outside ? 'Some shifts are outside the bundled holiday calendar. Review those dates before writing to Excel.' : '');
}
el('holidayYear').onchange = renderHolidays;

function button(text, action) {
  const control = document.createElement('button');
  control.type = 'button';
  control.textContent = text;
  control.onclick = action;
  return control;
}
function item(title, detail, date, highlight = false) {
  const row = document.createElement('div');
  row.className = 'list-item';
  const label = document.createElement('strong');
  label.textContent = title;
  row.append(label, document.createTextNode(detail));
  if (highlight) {
    const marker = document.createElement('span');
    marker.className = 'badge';
    marker.textContent = 'New';
    row.append(' ', marker);
  }
  const meta = document.createElement('p');
  meta.textContent = at(date);
  row.append(meta);
  return row;
}
function breakLabel(shift) {
  if (!shift.breaks) return 'Needs review';
  if (!shift.breaks.length) return 'None';
  return shift.breaks.map(entry => entry.minutes + ' min ' + (entry.paid ? 'paid' : 'unpaid')).join(', ');
}
function shiftDetails(shift) {
  const content = document.createElement('div');
  content.append(shift.location || shift.title);
  if (shift.combo) {
    const combo = document.createElement('span');
    combo.className = 'shift-meta';
    combo.textContent = shift.combo;
    content.append(combo);
  }
  if (shift.notes) {
    const details = document.createElement('details');
    details.className = 'shift-details';
    const summary = document.createElement('summary');
    summary.textContent = 'Shift notes';
    const notes = document.createElement('div');
    notes.textContent = shift.notes;
    details.append(summary, notes);
    content.append(details);
  }
  if (shift.worked) {
    const actual = document.createElement('span');
    actual.className = 'shift-meta';
    actual.textContent = (shift.punch ? 'MyJob punch ' : 'Worked ') + shiftTime(shift.worked.begin) + ' – ' + shift.worked.end.slice(11,16);
    content.append(actual);
  }
  return content;
}
function render(data) {
  const previous = current;
  current = data;
  if (!previous && !data.settings.onboarded) openSetup();

  if (previous && data.settings.alerts && !window.shiftSyncInstalled) {
    const known = new Set(previous.alerts.map(alert => alert.id));
    const added = data.alerts.filter(alert => !alert.read && !known.has(alert.id));
    if (added.length) {
      desktop?.postMessage({action:'notify', count:added.length});
    }
  }
  renderToday();
  if (!el('rosterView').hidden) renderWeek();
  put('rosterStatus', data.results.roster || 'Connect MyJob to load your shifts.');
  put('punchStatus', data.results.punches || 'Import your clock-in and clock-out times from MyJob.');
  put('punchReview', data.punch_review.length ? 'Review these unmatched punches against your roster before exporting pay.' :
      (data.punches ? data.punches + ' complete punches saved. Manual edits take priority.' : ''));
  el('punchTable').hidden = !data.punch_review.length;
  makeRows('punchTable', data.punch_review.map(p => [p.location, shiftTime(p.begin), shiftTime(p.end),
    button('Review', () => openPunchReview(p))]));
  renderReviewInbox();
  el('myjobSignIn').hidden = !data.myjob_sign_in;
  put('calendarStatus', data.connected ? data.results.calendar || 'Connected' : 'Connect a dedicated iCloud calendar.');
  put('excelStatus', data.workbook + ' in Downloads' + (data.results.excel ? ' · ' + data.results.excel : ''));
  put('payCurrency', 'Estimates in ' + data.currency + ' from your workbook’s saved rates and inputs.');
  el('setupExistingWorkbook').hidden = data.settings.country === 'NZ';
  el('refreshHolidays').hidden = data.settings.country === 'NZ';
  put('setupWorkbookStatus', data.workbook_ready ? 'Current tracker: ' + data.workbook : 'No tracker is ready. Create a simple workbook or keep the existing one when available.');
  el('setupOpenWorkbook').disabled = !data.workbook_ready || !desktop;
  el('openPayWorkbook').disabled = !data.workbook_ready || !desktop;
  renderHolidays();
  renderAmounts();
  renderUpdates(data.updates);
  renderSecureSync(data.secure_sync, data.features?.secure_sync);
  put('holidayUpdate', data.settings.country === 'NZ' ? 'Includes published New Zealand holidays for 2026 and 2027.' : data.holiday_refreshing ? 'Checking Fair Work for published dates…' :
    data.results.holidays || 'Fair Work dates are checked daily when enabled.');
  el('refreshHolidays').disabled = data.holiday_refreshing;
  put('calendarName', data.settings.name);
  put('feedStatus', data.feed_saved ? 'A private feed is saved.' : 'No private feed saved.');
  put('setupCalendar', data.connected ? 'Apple Calendar connected.' : 'You can connect now or later.');
  put('setupRoster', data.successes.roster ? data.results.roster : 'Sign in, open My Roster, then select Import this page.');
  el('forgetApple').hidden = !data.connected;
  el('empty').hidden = data.shifts.length > 0;
  el('shiftTable').hidden = !data.shifts.length;
  makeRows('shiftTable', data.shifts.map(shift => {
    const details = button('Details', () => openShiftPanel(shift));
    details.setAttribute('aria-label', 'Shift details for ' + shiftTime(shift.begin));
    return [shiftDetails(shift), shiftTime(shift.begin), shiftTime(shift.end), breakLabel(shift), details];
  }));
  const weeks = Object.entries(data.weeks).reverse();
  el('payTable').hidden = !weeks.length;
  put('payEmpty', data.pay_error || (weeks.length ? '' : 'Refresh your roster to preview pay.'));
  makeRows('payTable', weeks.map(([week, values]) => {
    const categories = values.inputs.slice(0, 6);
    return [week, ...categories.map(hours), hours(values.paid_break), hours(values.unpaid),
            hours(categories.reduce((sum, value) => sum + value, 0))];
  }));
  const unread = data.alerts.filter(alert => !alert.read).length;
  el('unread').hidden = !unread;
  put('unread', unread);
  el('readAlerts').disabled = !unread;
  el('noAlerts').hidden = !!data.alerts.length;
  el('noHistory').hidden = !!data.history.length;
  el('alertsList').replaceChildren(...data.alerts.map(alert => item(alert.kind, alert.detail, alert.time, !alert.read)));
  const historyRow = row =>
    item(destinations[row.destination], (row.success ? '' : 'Failed · ') + row.message, row.time);
  el('historyList').replaceChildren(...data.history.map(historyRow));
  if (revolution) {
    const recent = el('revolutionRecent');
    recent.replaceChildren(...data.history.slice(0, 3).map(historyRow));
    if (!data.history.length) recent.textContent = 'No sync attempts recorded yet.';
  }
  el('successes').replaceChildren(...Object.entries(destinations).map(([key, label]) =>
    item(label, '', data.successes[key])));
}
async function post(path, data = {}, success = '', errorId = '') {
  if (busy) return false;
  busy = true;
  requestVersion++;
  if (errorId) put(errorId, '');
  message('Working…');
  try {
    const response = await localRequest('/' + path, {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error);
    render(result);
    message(success);
    return true;
  } catch (error) {
    message(error.message, true);
    if (errorId) put(errorId, error.message);
    if (path === 'desktop-roster') desktop?.postMessage({action:'error', text:error.message});
    return false;
  } finally {
    busy = false;
  }
}

const setupPages = [
  ['✓', 'Welcome', 'Welcome to Shift Sync', 'Bring your roster, calendar, and pay tracker together.'],
  ['◎', 'Country', 'Where do you work?', 'Choose the country for this MyJob profile.'],
  ['◷', 'MyJob', 'Connect MyJob', 'Import your roster and time punches from the built-in MyJob window.'],
  ['Ⅱ', 'Breaks', 'Set up break estimates', 'Review the defaults used until you log the breaks you worked.'],
  ['▤', 'Excel', 'Choose an Excel tracker', 'Create a simple tracker or use an available workbook.'],
  ['↔', 'Sync', 'Choose what to sync', 'Select the destinations you want Shift Sync to update automatically.'],
  ['✓', 'Review', 'Review your setup', 'You can return to any step before finishing.']
];
function setupReview() {
  const rows = [
    ['Country', current.settings.country === 'NZ' ? 'New Zealand' : 'Australia'],
    ['MyJob roster', current.successes.roster ? 'Imported' : 'Connect or import later'],
    ['Excel', current.workbook_ready ? (el('setupAutoExcel').checked ? 'Automatic updates on' : 'Ready for manual updates') : 'Set up later'],
    ['Apple Calendar', current.connected ? (el('setupAutoCalendar').checked ? 'Automatic sync on' : 'Connected for manual sync') : 'Connect later']
  ];
  el('setupReview').replaceChildren(...rows.flatMap(([label, value]) => {
    const term = document.createElement('dt');
    const detail = document.createElement('dd');
    term.textContent = label;
    detail.textContent = value;
    return [term, detail];
  }));
}
function showStep(index) {
  step = index;
  const [icon, , title, summary] = setupPages[index];
  put('setupIcon', icon);
  put('setupTitle', title);
  put('setupSummary', summary);
  put('setupMessage', '');
  for (const pane of document.querySelectorAll('[data-step]')) pane.hidden = Number(pane.dataset.step) !== index;
  el('setupBack').disabled = index === 0;
  put('setupNext', index === setupPages.length - 1 ? 'Finish setup' : 'Continue');
  put('setupStepCount', 'Step ' + (index + 1) + ' of ' + setupPages.length);
  el('setupProgress').replaceChildren(...setupPages.map(([symbol, label], position) => {
    const item = document.createElement('li');
    const marker = document.createElement('span');
    marker.setAttribute('aria-hidden', 'true');
    marker.textContent = position < index ? '✓' : symbol;
    item.append(marker, label);
    if (position === index) item.setAttribute('aria-current', 'step');
    return item;
  }));
  if (index === 6) setupReview();
  el('setupTitle').focus();
}
function fillSetupSettings() {
  const settings = current.settings;
  const nz = settings.country === 'NZ';
  document.querySelector('[name="setupCountry"][value="' + settings.country + '"]').checked = true;
  el('setupAuBreaks').hidden = nz;
  el('setupNzBreaks').hidden = !nz;
  el('setupMeal').value = settings.meal_minutes;
  el('setupLong').value = settings.long_shift;
  el('setupNzObservation').value = settings.nz_observation;
  el('setupAutoCalendar').checked = settings.calendar;
  el('setupAutoExcel').checked = settings.excel;
}
function openSetup() {
  setupOpen = true;
  el('settingsDialog').close();
  el('setup').hidden = false;
  el('dashboard').hidden = true;
  fillSetupSettings();
  el('setupName').value = current.settings.display_name;
  showStep(0);
}
el('setupBack').onclick = () => { if (!busy) showStep(Math.max(0, step - 1)); };
el('setupNext').onclick = async () => {
  if (busy) return;
  if (step === 1) {
    const country = document.querySelector('[name="setupCountry"]:checked').value;
    if (country !== current.settings.country) {
      if (!await post('country', {country}, 'Country selected.')) return;
      fillSetupSettings();
    }
  }
  if (step === 3 && current.settings.country === 'AU' && !el('setupMeal').reportValidity()) return;
  if (step < setupPages.length - 1) { showStep(step + 1); return; }
  if (await post('settings', {
    onboarded:true, display_name:el('setupName').value, meal_minutes:Number(el('setupMeal').value),
    long_shift:el('setupLong').value, nz_observation:el('setupNzObservation').value,
    calendar:el('setupAutoCalendar').checked, excel:el('setupAutoExcel').checked
  }, 'Setup complete.')) {
    setupOpen = false;
    el('setup').hidden = true;
    el('dashboard').hidden = false;
    el('settingsButton').focus();
  }
};

function showView(view) {
  const settings = view === 'settings';
  el('settingsView').hidden = !settings;
  if (settings) el('settingsButton').setAttribute('aria-current', 'page');
  else el('settingsButton').removeAttribute('aria-current');
  for (const name of views) {
    el(name + 'View').hidden = name !== view;
    const tab = document.querySelector('[data-view="' + name + '"]');
    if (name === view) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  }
  if (view === 'roster' && current) renderWeek();
  if (window.shiftSyncNativeNavigation) desktop.postMessage({action:'navigation-selection',view});
}
for (const control of document.querySelectorAll('[data-view]')) {
  control.onclick = () => showView(control.dataset.view);
}
for (const control of document.querySelectorAll('[data-close]')) {
  control.onclick = () => el(control.dataset.close).close();
}
el('settingsButton').onclick = () => {
  if (!current || (revolution && !el('settingsView').hidden)) return;
  form.elements.jurisdiction.replaceChildren(...Object.entries(current.jurisdictions)
    .map(([code, info]) => new Option(info[0], code)));
  for (const [key, value] of Object.entries(current.settings)) {
    const field = form.elements.namedItem(key);
    if (!field) continue;
    if (field.type === 'checkbox') field.checked = value;
    else field.value = value;
  }
  el('holidayRefreshOption').hidden = current.settings.country === 'NZ';
  el('nzObservationOption').hidden = current.settings.country !== 'NZ';
  form.elements.clear_feed.checked = false;
  holidayAreas = [...current.settings.holiday_areas];
  renderHolidayAreas();
  put('settingsError','');
  if (revolution) {
    showView('settings');
    el('settingsTitle').focus();
  } else {
    el('settingsDialog').showModal();
  }
};
function renderHolidayAreas() {
  const choices = current.holiday_regions[form.elements.jurisdiction.value];
  el('holidayAreaOptions').hidden = !choices.length;
  el('holidayAreaInput').value = '';
  put('holidayAreaError', '');
  el('holidayAreaChoices').replaceChildren(...choices.map(area => new Option(area, area)));
  el('holidayAreaList').replaceChildren(...holidayAreas.map(area => {
    const remove = button(area + ' ×', () => {
      holidayAreas = holidayAreas.filter(selected => selected !== area);
      renderHolidayAreas();
    });
    remove.setAttribute('aria-label', 'Remove ' + area);
    return remove;
  }));
}
form.elements.jurisdiction.onchange = () => {
  holidayAreas = [];
  form.elements.zone.value = current.jurisdictions[form.elements.jurisdiction.value][1];
  renderHolidayAreas();
};
el('addHolidayArea').onclick = () => {
  const area = el('holidayAreaInput').value.trim();
  if (!current.holiday_regions[form.elements.jurisdiction.value].includes(area)) {
    put('holidayAreaError', 'Choose an area from the list.');
    return;
  }
  if (!holidayAreas.includes(area)) holidayAreas.push(area);
  renderHolidayAreas();
};
form.onsubmit = async event => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(form));
  for (const key of ['excel','calendar','clear_feed','alerts','work_review_reminders','combo_reminders','holiday_refresh']) values[key] = form.elements[key].checked;
  values.interval = Number(values.interval);
  values.combo_lead = Number(values.combo_lead);
  values.meal_minutes = Number(values.meal_minutes);
  values.holiday_areas = holidayAreas;
  values.feed = values.clear_feed ? '' : values.feed.trim().replace(/^webcal:/i, 'https:');
  if (await post('settings', values, 'Settings saved.', 'settingsError')) {
    nextPull = Date.now() + current.settings.interval * 60000;
    el('settingsDialog').close();
  }
};


let lastAccountPrompt = "";
function renderSecureSync(sync, available) {
  if (!sync) return;
  el('secureAccount').hidden = !available;
  el('secureAccount').disabled = sync.account_signing_in || sync.syncing;
  const required = sync.account_required || (sync.account_cutover_live && !sync.account_signed_in);
  const deadline = sync.account_deadline;
  const days = sync.account_days_remaining;
  const offerUpgrade = sync.linked && deadline && !sync.account_signed_in && Number.isInteger(days) && days > 0;
  const reminder = el('secureAccountUpgradeNotice');
  reminder.hidden = !offerUpgrade && !required;
  if (required) reminder.textContent = 'SecureSync upgrade required. Sign in and link your recovery key to resume syncing.';
  else if (offerUpgrade) {
    const date = new Intl.DateTimeFormat(undefined, {dateStyle:'medium', timeStyle:'short'}).format(new Date(deadline));
    reminder.textContent = days + (days === 1 ? ' day' : ' days') + ' until SecureSync requires an account. Upgrade by ' + date + '.';
  }
  const localDay = new Date().toDateString();
  const promptKey = required ? 'required' : deadline + ':' + localDay;
  if ((required || (offerUpgrade && !sync.account_prompt_seen_today)) && lastAccountPrompt !== promptKey &&
      !document.querySelector('dialog[open]')) {
    lastAccountPrompt = promptKey;
    el('secureSyncDialog').showModal();
    if (!required) localRequest('/secure-sync', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action:'account-notice-seen',deadline})
    }).catch(() => {});
  }
  el('secureSetup').hidden = sync.linked || !available;
  el('secureLinked').hidden = !sync.linked;
  el('secureConflict').hidden = !sync.conflict;
  put('secureConflictText',sync.conflict || '');
  put('secureLastSync',sync.last_sync ? 'Last synced '+at(sync.last_sync) : '');
  for (const id of ['secureCheck','secureReveal','secureDisconnect','secureUseLocal','secureUseRemote'])
    el(id).disabled = sync.syncing;
  if (!available) el('secureCheck').disabled = true;
  put('secureStatusMessage',!available ? 'SecureSync is unavailable in this build. Local backup is available.' :
    sync.syncing ? 'Syncing encrypted snapshot…' : sync.message || '');
}
el('secureAccount').onclick = () => runSecureAction('account');
el('openSecureSync').onclick = () => {
  el('settingsDialog').close();
  renderSecureSync(current.secure_sync,current.features?.secure_sync);
  el('secureSyncDialog').showModal();
};
function clearSecureFields() {
  el('secureJoinKey').value = '';
  el('secureReplace').checked = false;
  el('secureConflictConfirm').checked = false;
  el('secureKey').value = '';
  el('secureKeyPanel').hidden = true;
}
el('secureSyncDialog').addEventListener('close', clearSecureFields);
el('secureLocalBackup').onclick = () => {el('secureSyncDialog').close();el('openBackups').click();};
async function runSecureAction(action) {
  if (busy) return;
  if (['local','remote'].includes(action) && !el('secureConflictConfirm').checked) {
    put('secureStatusMessage','Confirm which copy you want to replace.');
    return;
  }
  const data = {action};
  if (action === 'account') data.key = el('secureJoinKey').value;
  if (action === 'join') {
    data.key = el('secureJoinKey').value;
    data.replace = el('secureReplace').checked;
  }
  busy = true;
  requestVersion++;
  put('secureStatusMessage','Working…');
  try {
    const response = await localRequest('/secure-sync', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error);
    renderSecureSync(result.secure_sync,current.features?.secure_sync);
    if (action === 'disconnect') clearSecureFields();
    if (action === 'join') {
      el('secureJoinKey').value = '';
      el('secureReplace').checked = false;
    }
    if (result.recovery_key && el('secureSyncDialog').open) {
      el('secureKey').value = result.recovery_key;
      el('secureKeyPanel').hidden = false;
      el('secureKey').select();
    }
    if (['local','remote'].includes(action)) el('secureConflictConfirm').checked = false;
  } catch(error) {
    put('secureStatusMessage',error.message);
    return;
  } finally { busy = false; }
  await refresh();
}
for (const [id,action] of Object.entries({secureCreate:'create',secureJoin:'join',secureCheck:'sync',
    secureReveal:'reveal',secureDisconnect:'disconnect',secureUseLocal:'local',secureUseRemote:'remote'})) {
  el(id).onclick = () => runSecureAction(action);
}
el('secureCopyKey').onclick = async () => {
  try {
    await navigator.clipboard.writeText(el('secureKey').value);
    put('secureStatusMessage','Recovery key copied.');
  } catch {
    el('secureKey').select();
    put('secureStatusMessage','Select and copy your recovery key.');
  }
};
el('openBackups').onclick = () => {
  el('settingsDialog').close();
  el('backupPassphrase').value = '';
  el('backupFile').value = '';
  el('confirmRestore').checked = false;
  put('backupStatus','');
  el('backupDialog').showModal();
};
el('backupDialog').addEventListener('close', () => {el('backupPassphrase').value = '';});
async function runBackup(restore) {
  if (busy || !el('backupPassphrase').reportValidity()) return;
  const passphrase = el('backupPassphrase').value;
  const file = el('backupFile').files[0];
  if (restore && (!file || !el('confirmRestore').checked || file.size > 8*1024*1024)) {
    put('backupStatus','Choose a backup under 8 MB and confirm replacement.');
    return;
  }
  busy = true;
  requestVersion++;
  el('backupRestore').disabled = el('backupExport').disabled = true;
  put('backupStatus',restore ? 'Restoring…' : 'Encrypting…');
  try {
    const payload = {passphrase};
    if (restore) {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let text = '';
      for (let offset=0; offset<bytes.length; offset+=8192)
        text += String.fromCharCode(...bytes.subarray(offset,offset+8192));
      payload.data = btoa(text);
    }
    const response = await localRequest(restore ? '/restore-backup' : '/export-backup', {
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)
    });
    if (!response.ok) throw Error((await response.json()).error);
    if (restore) {
      render(await response.json());
      displayedWeek = '';
      showView('roster');
      put('backupStatus','Backup restored. Automatic destination sync is paused.');
      el('confirmRestore').checked = false;
      el('backupFile').value = '';
    } else {
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'ShiftSync-' + todayAtWork() + '.shiftbackup';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url),1000);
      put('backupStatus','Encrypted backup downloaded.');
    }
    el('backupPassphrase').value = '';
  } catch(error) {
    put('backupStatus',error.message);
  } finally {
    busy = false;
    el('backupRestore').disabled = el('backupExport').disabled = false;
  }
}
el('backupExport').onclick = () => runBackup(false);
el('backupRestore').onclick = () => runBackup(true);
el('restartSetup').onclick = openSetup;
el('changeCountry').onclick = () => {openSetup(); showStep(1);};
el('switchTracker').onclick = () => {openSetup(); showStep(4);};
el('setupExistingWorkbook').onclick = () => post('setup-workbook', {choice:'existing'}, 'Existing tracker selected.');
el('setupSimpleWorkbook').onclick = () => post('setup-workbook', {choice:'simple'}, 'Simple tracker ready in Downloads.');
function openWorkbook() { desktop?.postMessage({action:'open-workbook'}); }
el('setupOpenWorkbook').onclick = openWorkbook;
el('openPayWorkbook').onclick = openWorkbook;

function showApple() {
  put('appleError','');
  el('appleDialog').showModal();
}
el('calendarConnect').onclick = showApple;
el('setupApple').onclick = showApple;
el('appleForm').onsubmit = async event => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(event.currentTarget));
  event.currentTarget.elements.password.value = '';
  if (await post('apple', values, 'Apple sign-in saved.', 'appleError')) el('appleDialog').close();
};
el('forgetApple').onclick = () => {
  el('forgetDialog').returnValue = '';
  el('forgetDialog').showModal();
};
el('forgetDialog').onclose = async () => {
  if (el('forgetDialog').returnValue === 'forget' &&
      await post('forget-apple', {}, 'Saved Apple sign-in removed.', 'appleError')) el('appleDialog').close();
};

function openPortal() {
  if (!desktop) { message('Start Shift Sync from its Windows launcher to open MyJob.', true); return; }
  if (current) desktop.postMessage({action:'show', url:current.settings.url});
}
el('portal').onclick = openPortal;
el('todayConnect').onclick = openPortal;
el('todayPayLink').onclick = () => showView('pay');
el('todayActivity').onclick = () => showView('activity');
el('weekBack').onclick = () => changeWeek(-1);
el('weekNow').onclick = () => changeWeek(0);
el('weekForward').onclick = () => changeWeek(1);
el('reopenMyJob').onclick = openPortal;
el('setupPortal').onclick = openPortal;
el('openPunches').onclick = () => {
  if (!desktop) {message('Open the installed Windows app to read MyJob punches.', true); return;}
  desktop.postMessage({action:'show-punches', url:current.settings.url});
};
el('schedulePunches').onclick = el('openPunches').onclick;
function pullRoster() {
  if (busy || pulling || !current) return;
  if (current.feed_saved) {
    post('pull', {}, 'Roster refreshed.');
  } else if (desktop) {
    pulling = true;
    nextPull = Date.now() + current.settings.interval * 60000;
    message('Refreshing MyJob…');
    desktop.postMessage({action:'pull'});
  } else {
    message('Start Shift Sync from its Windows launcher to open MyJob.', true);
  }
}
el('pull').onclick = pullRoster;
desktop?.addEventListener('message', async ({data}) => {
  if (data.open_view) {
    if (data.open_view === 'settings') el('settingsButton').click();
    else if (views.includes(data.open_view)) showView(data.open_view);
    return;
  }
  if (data.review_shift || data.break_timer_updated) {
    await refresh();
    if (data.review_shift) {
      const shift = current?.shifts.find(item=>item.uid===data.review_shift);
      if (shift && !el('shiftPanel').open) openShiftPanel(shift);
      else if (!shift && current) showView('punch');
    }
    return;
  }
  if (data.punches_synced) {await refresh(); message('MyJob time punches synced.'); return;}
  if (data.punches) {
    if (await post('desktop-punches', data.punches, 'MyJob time punches synced.'))
      desktop.postMessage({action:'accepted'});
    return;
  }
  if (typeof data.startup === 'boolean') {
    el('startupOption').hidden = false;
    el('startWithWindows').checked = data.startup;
    return;
  }
  pulling = false;
  if (data.synced) {
    await refresh();
    message('MyJob status refreshed.');
    return;
  }
  if (data.error) {
    if (!window.shiftSyncInstalled) await post('roster-error');
    message(data.error, true);
    desktop.postMessage({action:'error', text:data.error});
    return;
  }
  if (typeof data.roster !== 'string') return;
  if (await post('desktop-roster', {roster:data.roster, url:data.url}, 'MyJob roster synced.')) {
    rosterReady = true;
    nextPull = Date.now() + current.settings.interval * 60000;
    desktop.postMessage({action:'accepted'});
  }
});
let pendingSync;
async function previewSync(destination) {
  if (busy) return;
  pendingSync = null;
  el('syncPreviewTable').hidden = true;
  el('confirmSyncPreview').disabled = true;
  put('syncPreviewTitle', destinations[destination] + ' preview');
  put('syncPreviewStatus', 'Checking for changes…');
  el('syncPreviewDialog').showModal();
  busy = true;
  requestVersion++;
  try {
    const response = await localRequest('/sync-preview', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({destination})
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error);
    pendingSync = {destination, plan:result.plan};
    makeRows('syncPreviewTable', result.plan.map(row => [row.action,row.item,row.detail]));
    el('syncPreviewTable').hidden = !result.plan.length;
    const count = result.plan.filter(row => row.action !== 'Skip').length;
    put('syncPreviewStatus', count ? count + (count === 1 ? ' change ready.' : ' changes ready.') : 'No changes to apply.');
    el('confirmSyncPreview').disabled = !count;
  } catch(error) {
    put('syncPreviewStatus',error.message);
  } finally { busy = false; }
}
el('confirmSyncPreview').onclick = async () => {
  if (!pendingSync) return;
  el('confirmSyncPreview').disabled = true;
  if (await post(pendingSync.destination,{plan:pendingSync.plan},'Sync finished.','syncPreviewStatus'))
    el('syncPreviewDialog').close();
};
el('excelButton').onclick = () => previewSync('excel');
el('calendarButton').onclick = () => previewSync('calendar');
el('readAlerts').onclick = () => post('read-alerts', {}, 'Roster alerts marked as read.');
el('refreshHolidays').onclick = () => post('refresh-holidays', {}, 'Checking official holiday dates.');
el('startWithWindows').onchange = event => desktop?.postMessage({action:'startup', enabled:event.currentTarget.checked});
if (window.shiftSyncInstalled) desktop?.postMessage({action:'startup-status'});
el('importOpen').onclick = () => {
  el('settingsDialog').close();
  put('importError','');
  el('importDialog').showModal();
};
el('importButton').onclick = async () => {
  const file = el('file').files[0];
  if (file && file.size > 1024 * 1024) { put('importError','Select a file smaller than 1 MB.'); return; }
  if (await post('import', {data:file ? await file.text() : el('importText').value}, 'Roster imported.', 'importError')) {
    el('file').value = '';
    el('importText').value = '';
    el('importDialog').close();
  }
};

function breakRow(entry, target = "breakRows", maximum = breakShift.duration) {
  const row = document.createElement('div');
  row.className = 'break-row';
  for (const [key, label, minimum] of [['after','Minutes after start',0],['minutes','Duration (minutes)',1]]) {
    const wrapper = document.createElement('label');
    wrapper.textContent = label;
    const input = document.createElement('input');
    input.type = 'number';
    input.name = key;
    input.min = minimum;
    input.max = maximum;
    input.required = true;
    input.value = entry[key];
    wrapper.append(input);
    row.append(wrapper);
  }
  const type = document.createElement('label');
  type.textContent = 'Break type';
  const choice = document.createElement('select');
  choice.name = 'paid';
  choice.add(new Option('Unpaid', 'false', false, !entry.paid));
  choice.add(new Option('Paid', 'true', false, entry.paid));
  type.append(choice);
  row.append(type, button('Remove', () => row.remove()));
  el(target).append(row);
}
function editBreak(shift) {
  breakShift = shift;
  put('breakShift', shiftTime(shift.begin) + ' to ' + shiftTime(shift.end) + ' · ' + shift.break_label);
  put('breakError','');
  el('breakRows').replaceChildren();
  for (const entry of shift.breaks || []) breakRow(entry);
  el('breakDialog').showModal();
}
el('addBreak').onclick = () => {
  if (el('breakRows').children.length < 12) breakRow({after:'',minutes:'',paid:false});
};
async function saveBreaks(entries) {
  if (await post('breaks', {uid:breakShift.uid, entries}, 'Breaks saved.', 'breakError')) el('breakDialog').close();
}
el('resetBreak').onclick = () => saveBreaks(null);
el('breakForm').onsubmit = event => {
  event.preventDefault();
  const entries = Array.from(el('breakRows').children, row => ({
    after:Number(row.querySelector('[name=after]').value),
    minutes:Number(row.querySelector('[name=minutes]').value),
    paid:row.querySelector('[name=paid]').value === 'true'
  }));
  saveBreaks(entries);
};

function fillPayslip(form, week) {
  const actual = current.reconciliation?.[week]?.actual;
  for (const key of Object.keys(payslipLabels)) {
    const value = actual?.[key];
    form.elements[key].value = value == null ? '' : (value / 100).toFixed(2);
  }
  form.elements.paid_on.value = actual?.paid_on || '';
  el('removePayslip').hidden = !actual;
}
el('openPayslip').onclick = () => {
  const form = el('payslipForm');
  form.elements.week.value = el('amountWeek').value;
  fillPayslip(form, form.elements.week.value);
  put('payslipError','');
  el('payslipDialog').showModal();
};
el('payslipForm').elements.week.onchange = event => fillPayslip(el('payslipForm'), event.currentTarget.value);
async function savePayslip(week, actual) {
  if (await post('payslip', {week, actual}, actual ? 'Payslip saved.' : 'Payslip cleared.', 'payslipError')) {
    el('amountWeek').value = week;
    renderAmounts();
    el('payslipDialog').close();
  }
}
el('payslipForm').onsubmit = event => {
  event.preventDefault();
  const {week, ...actual} = Object.fromEntries(new FormData(event.currentTarget));
  savePayslip(week, actual);
};
el('removePayslip').onclick = () => {
  if (window.confirm('Clear this locally saved payslip?'))
    savePayslip(el('payslipForm').elements.week.value, null);
};

function storeOptions(selected = []) {
  const form = el('storeForm');
  const areas = current.holiday_regions[form.elements.jurisdiction.value] || [];
  form.elements.areas.replaceChildren(...areas.map(area => new Option(area, area, false, selected.includes(area))));
}
function openStore(name = '') {
  el('settingsDialog').close();
  const form = el('storeForm');
  const fallback = Object.values(current.settings.stores)[0]?.name;
  name ||= fallback || '';
  const profile = current.settings.stores[name.trim().replace(/\s+/g,' ').toLowerCase()] || {};
  form.elements.name.value = name;
  form.elements.address.value = profile.address || '';
  form.elements.zone.value = profile.zone || '';
  form.elements.jurisdiction.replaceChildren(new Option('Use default work region',''),
    ...Object.entries(current.jurisdictions).map(([code, info]) => new Option(info[0], code)));
  form.elements.jurisdiction.value = profile.jurisdiction || '';
  storeOptions(profile.holiday_areas || []);
  el('removeStore').hidden = !profile.name;
  put('storeError','');
  el('storeDialog').showModal();
}
el('storesOpen').onclick = () => openStore();
el('storeForm').elements.jurisdiction.onchange = () => storeOptions();
el('storeForm').onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const { name, address, zone, jurisdiction } = Object.fromEntries(new FormData(form));
  const holiday_areas = Array.from(form.elements.areas.selectedOptions, option => option.value);
  if (await post('store', {name, profile:{address, zone, jurisdiction, holiday_areas}}, 'Store saved.', 'storeError'))
    el('storeDialog').close();
};
el('removeStore').onclick = async () => {
  if (await post('store', {name:el('storeForm').elements.name.value, profile:null}, 'Store defaults restored.', 'storeError'))
    el('storeDialog').close();
};

function editWorked(shift) {
  workedShift = shift;
  const actual = shift?.worked || shift;
  const form = el('workedForm');
  form.elements.begin.value = actual?.begin.slice(0,16) || '';
  form.elements.end.value = actual?.end.slice(0,16) || '';
  el('workedLocation').hidden = Boolean(shift);
  el('workedStore').required = !shift;
  el('workedStore').value = '';
  put('workedScheduled', shift ? 'Scheduled ' + shiftTime(shift.begin) + ' to ' + shiftTime(shift.end) : 'Record work that was not on your roster.');
  put('workedError', '');
  el('workedBreakRows').replaceChildren();
  for (const entry of actual?.breaks || []) breakRow(entry, 'workedBreakRows', 1440);
  el('resetWorked').hidden = !shift?.worked || !!shift.punch;
  el('workedDialog').showModal();
}
el('addUnrostered').onclick = () => editWorked(null);
el('addWorkedBreak').onclick = () => {
  if (el('workedBreakRows').children.length < 12) breakRow({after:'', minutes:'', paid:false}, 'workedBreakRows', 1440);
};
async function saveWorked(actual) {
  const path = workedShift ? 'worked' : 'unrostered';
  const data = workedShift ? {uid:workedShift.uid,actual} : {...actual,location:el('workedStore').value};
  if (await post(path, data, 'Worked hours saved. Review them in Pay.', 'workedError')) el('workedDialog').close();
}
el('resetWorked').onclick = () => saveWorked(null);
el('workedForm').onsubmit = event => {
  event.preventDefault();
  const time = event.currentTarget.elements;
  const entries = Array.from(el('workedBreakRows').children, row => ({
    after:Number(row.querySelector('[name=after]').value),
    minutes:Number(row.querySelector('[name=minutes]').value),
    paid:row.querySelector('[name=paid]').value === 'true'
  }));
  saveWorked({begin:time.begin.value, end:time.end.value, entries});
};

async function refresh() {
  if (busy) return;
  const version = requestVersion;
  try {
    const res = await localRequest('/status');
    if (!res.ok) throw Error('Shift Sync is unavailable.');
    const result = await res.json();
    if (busy || version !== requestVersion) return;
    render(result);
    if (!setupOpen) el('dashboard').hidden = false;
  } catch (error) {
    el('dashboard').hidden = false;
    message(error.message, true);
  }
}
refresh();
setInterval(() => {
  refresh();
  if (!window.shiftSyncInstalled && rosterReady && current && !current.feed_saved && Date.now() >= nextPull) pullRoster();
}, 10000);

el('addActualBreak').onclick = () => {
  if (el('actualBreakRows').children.length < 12) actualBreakRow();
};
el('actualBreakForm').onsubmit = async event => {
  event.preventDefault();
  const hours = breakLogShift.worked || breakLogShift;
  const clock_breaks = Array.from(el('actualBreakRows').children, row => ({
    begin:row.querySelector('[name=begin]').value,
    end:row.querySelector('[name=end]').value,
    paid:row.querySelector('[name=paid]').value === 'true'
  }));
  const actual = {begin:hours.begin.slice(0,16),end:hours.end.slice(0,16),clock_breaks};
  if (await post('worked',{uid:breakLogShift.uid,actual,confirm_breaks:true},'Actual breaks saved.','actualBreakError')) {
    el('actualBreakDialog').close();
    const refreshed = current.shifts.find(shift => shift.uid === breakLogShift.uid);
    if (refreshed) openShiftPanel(refreshed);
  }
};
