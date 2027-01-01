const DAY_MS = 86400000;
const dateKey = value => new Date(value).toISOString().slice(0,10);
const dateValue = day => Date.parse(day + 'T00:00:00Z');
function workWeek(day) {
  const time = dateValue(day);
  return dateKey(time - ((new Date(time).getUTCDay()+6)%7)*DAY_MS);
}
function todayAtWork() {
  const parts = new Intl.DateTimeFormat('en', {timeZone:current.settings.zone,
    year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
  const fields = Object.fromEntries(parts.map(part => [part.type,part.value]));
  return [fields.year,fields.month,fields.day].join('-');
}
function latestSyncFailures() {
  const latest = new Map();
  for (const row of current.history)
    if (!latest.has(row.destination)) latest.set(row.destination,row);
  return [...latest.values()].filter(row => !row.success);
}
function renderToday() {
  const next = current.shifts.find(shift => !shift.retired && Date.parse(shift.end)>Date.now());
  put('todayDate', new Intl.DateTimeFormat(undefined,{dateStyle:'full',timeZone:current.settings.zone}).format(new Date()));
  el('shiftStamp').hidden = !next;
  if (next) {
    const date = new Date(dateValue(next.begin.slice(0,10)));
    put('shiftStampWeekday', new Intl.DateTimeFormat(undefined,{weekday:'short',timeZone:'UTC'}).format(date));
    put('shiftStampDay',date.getUTCDate());
  }
  put('nextShift', next ? next.begin.slice(11,16)+'–'+next.end.slice(11,16) : 'No upcoming shifts');
  put('todayStore', next?.location || (next ? next.title : 'Import your roster to see your next shift.'));
  put('todayCombo', next?.combo || '');
  el('todayCombo').hidden = !next?.combo;
  el('todayDetails').hidden = !next;
  el('todayDetails').onclick = () => openShiftPanel(next);
  el('todayConnect').hidden = Boolean(next);
  const store = next?.location?.trim().replace(/\s+/g,' ').toLowerCase();
  const address = current.settings.stores[store]?.address || next?.location;
  el('todayDirections').hidden = !address;
  if (address) el('todayDirections').href = 'https://maps.apple.com/?daddr='+encodeURIComponent(address);
  const name = current.settings.display_name;
  const hour = Number(new Intl.DateTimeFormat('en',{timeZone:current.settings.zone,hour:'2-digit',hourCycle:'h23'}).format(new Date()));
  const greeting = hour < 5 ? 'Hi' : hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  put('scheduleTitle',name && current.features?.greeting ? greeting+', '+name : 'Schedule');
  el('forecastSummary').hidden = !current.features?.forecast;
  const forecast = current.forecast || {};
  put('todayPay',forecast.estimate == null ? forecast.note || 'No forecast yet' : currency(forecast.estimate)+' estimated gross');
  const details = forecast.worked_minutes == null ? [] : [
    (forecast.worked_minutes/60).toFixed(1)+' h worked',
    (forecast.scheduled_minutes/60).toFixed(1)+' h upcoming'
  ];
  if (forecast.unconfirmed_shifts) details.push(forecast.unconfirmed_shifts+' past '+(forecast.unconfirmed_shifts===1?'shift':'shifts')+' to review');
  put('forecastBreakdown',details.join(' · '));
  const issues = latestSyncFailures();
  put('todayStatus', current.myjob_sign_in ? 'MyJob sign-in needed' : issues.length ?
    issues.length + (issues.length === 1 ? ' sync issue' : ' sync issues') : 'No sync issues');
  if (window.shiftSyncRevolution === true) put('revolutionBannerText', el('todayStatus').textContent);
}

let displayedWeek = '';
let renderedWeek = '';
const timelineMinute = (stamp, day) => (Date.parse(stamp.slice(0,16)+'Z')-dateValue(day))/60000;
function weekTrack(shifts, day, actual) {
  const lane = document.createElement('div');
  lane.className = 'week-lane';
  const name = document.createElement('small');
  name.textContent = actual ? 'Worked' : 'Rostered';
  const track = document.createElement('div');
  track.className = 'week-track';
  for (const shift of shifts) {
    if (!actual && shift.retired) continue;
    const time = actual ? shift.worked : shift;
    if (!time) continue;
    const start = timelineMinute(time.begin,day);
    const left = Math.max(0,start);
    const right = Math.min(1440,timelineMinute(time.end,day));
    if (right<=left) continue;
    const bar = button(time.begin.slice(11,16)+'–'+time.end.slice(11,16),()=>openShiftPanel(shift));
    bar.setAttribute('aria-label',name.textContent+' '+shift.location+' '+bar.textContent);
    bar.classList.toggle('actual',actual);
    bar.classList.toggle('late',actual && Date.parse(time.end)>Date.parse(shift.end));
    bar.classList.toggle('needs-punch',!actual && !shift.worked && Date.parse(shift.end)<Date.now());
    bar.style.left = left/14.4+'%';
    bar.style.width = (right-left)/14.4+'%';
    for (const entry of time.breaks.filter(entry=>!entry.paid)) {
      const from = Math.max(left,start+entry.after);
      const to = Math.min(right,start+entry.after+entry.minutes);
      if (to<=from) continue;
      const mark = document.createElement('span');
      mark.className = 'unpaid-span';
      mark.style.left = 100*(from-left)/(right-left)+'%';
      mark.style.width = 100*(to-from)/(right-left)+'%';
      bar.append(mark);
    }
    track.append(bar);
  }
  lane.append(name,track);
  return lane;
}
function renderWeek() {
  const start = displayedWeek || workWeek(todayAtWork());
  const monday = dateValue(start);
  const shifts = current.shifts.filter(shift => [shift,shift.worked].some(time => time &&
    time.begin.slice(0,10)<dateKey(monday+7*DAY_MS) && time.end.slice(0,10)>=start));
  const signature = JSON.stringify([start,shifts]);
  if (signature===renderedWeek) return;
  renderedWeek=signature;
  const dates = new Intl.DateTimeFormat(undefined,{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
  put('weekLabel',dates.formatRange(new Date(monday),new Date(monday+6*DAY_MS)));
  const rows=[];
  for (let i=0; i<7; i++) {
    const day=dateKey(monday+i*DAY_MS);
    const row=document.createElement('div');
    row.className='week-day';
    row.classList.toggle('current-day',day===todayAtWork());
    const heading=document.createElement('strong');
    heading.className='week-date';
    heading.textContent=new Intl.DateTimeFormat(undefined,{weekday:'short',day:'numeric',timeZone:'UTC'}).format(new Date(dateValue(day)));
    const lanes=document.createElement('div');
    lanes.append(weekTrack(shifts,day,false),weekTrack(shifts,day,true));
    row.append(heading,lanes);
    rows.push(row);
  }
  el('weekGrid').replaceChildren(...rows);
}
function changeWeek(offset) {
  const start=displayedWeek || workWeek(todayAtWork());
  displayedWeek=offset ? dateKey(dateValue(start)+offset*7*DAY_MS) : '';
  renderWeek();
}
let inspectedShift;
function breaksText(entries) {
  return entries.length ? entries.map(entry=>entry.minutes+' min '+(entry.paid?'paid':'unpaid')).join(' · ') : 'No breaks recorded';
}
async function openShiftPanel(shift) {
  inspectedShift=shift.uid;
  put('shiftPanelTitle',shift.title);
  put('shiftPanelStore',shift.location);
  put('shiftPanelRoster',shiftTime(shift.begin)+' to '+shiftTime(shift.end));
  put('shiftPanelBreaks',breaksText(shift.breaks));
  put('shiftPanelWorked',shift.worked ? shiftTime(shift.worked.begin)+' to '+shiftTime(shift.worked.end) : 'No worked times recorded');
  const logged = shift.worked?.clock_breaks || [];
  const workedBreaks = shift.punch ? breaksText(shift.worked.breaks) :
    logged.map(entry=>entry.begin.slice(11,16)+'–'+entry.end.slice(11,16)+' '+(entry.paid?'paid':'unpaid')).join(' · ');
  put('shiftPanelClockSource','Time source · '+shift.clock_source);
  put('shiftPanelWorkedBreaks',shift.worked ? workedBreaks || 'No breaks recorded' : '');
  const pending = shift.pending_breaks.length;
  put('shiftPanelBreakSource', shift.break_timer_active ? 'Break timer running · end it in the tray' :
    pending ? pending+' timed '+(pending===1?'break':'breaks')+' awaiting review' : 'Break source · '+shift.break_source);
  put('shiftPanelNotes',[shift.combo,shift.notes].filter(Boolean).join('\n'));
  put('shiftPanelPay','Checking workbook rates…');
  el('shiftPanelEditBreak').hidden=Boolean(shift.retired);
  el('shiftPanelEditBreak').onclick=()=>{el('shiftPanel').close();editBreak(shift);};
  el('shiftPanelEditWorked').onclick=()=>{el('shiftPanel').close();editWorked(shift);};
  el('shiftPanelLogBreaks').hidden=Date.parse((shift.worked || shift).end)>Date.now();
  el('shiftPanelLogBreaks').onclick=()=>{el('shiftPanel').close();logActualBreaks(shift);};
  el('shiftPanel').showModal();
  try {
    const response=await localRequest('/shift-estimate',{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({uid:shift.uid})
    });
    const pay=await response.json();
    if(inspectedShift===shift.uid) put('shiftPanelPay',pay.wages==null ? pay.message || pay.error :
      currency(pay.wages)+' estimated wages before allowances and deductions');
  } catch {
    if(inspectedShift===shift.uid) put('shiftPanelPay','Shift estimate unavailable.');
  }
}

let breakLogShift;
function actualBreakRow(entry = {}) {
  const row = document.createElement('div');
  row.className = 'break-row';
  for (const [name,label] of [['begin','Break start'],['end','Break end']]) {
    const wrapper = document.createElement('label');
    wrapper.textContent = label;
    const field = document.createElement('input');
    field.type = 'datetime-local';
    field.name = name;
    field.required = true;
    field.value = entry[name]?.slice(0,16) || '';
    wrapper.append(field);
    row.append(wrapper);
  }
  const type = document.createElement('label');
  type.textContent = 'Break type';
  const select = document.createElement('select');
  select.name = 'paid';
  select.required = true;
  if (entry.timed) {
    const unknown = new Option('Choose type','',true,true);
    unknown.disabled = true;
    select.add(unknown);
  }
  select.add(new Option('Unpaid meal','false',false,!entry.paid && !entry.timed));
  select.add(new Option('Paid rest','true',false,Boolean(entry.paid)));
  type.append(select);
  row.append(type,button('Remove',()=>row.remove()));
  el('actualBreakRows').append(row);
}
function logActualBreaks(shift) {
  breakLogShift = shift;
  const hours = shift.worked || shift;
  const clockSource = shift.worked ? 'Worked shift' : 'Using rostered start and finish';
  put('actualBreakShift',clockSource+' · '+shiftTime(hours.begin)+' to '+shiftTime(hours.end));
  const recorded = shift.punch ? shift.worked.breaks.reduce((minutes,entry)=>minutes+entry.minutes,0) : 0;
  put('actualBreakNote',recorded ? 'MyJob supplied '+recorded+' break minutes. Enter the times you took each break.' :
    'Enter the start and finish of each break you took.');
  put('actualBreakError','');
  el('actualBreakRows').replaceChildren();
  const logged = shift.punch ? [] : shift.worked?.clock_breaks || [];
  const entries = [...logged,...shift.pending_breaks.map(entry=>({...entry,timed:true}))];
  if (shift.pending_breaks.length)
    put('actualBreakNote','Check the timed breaks and choose Paid rest or Unpaid meal before saving.');
  if (entries.length) entries.forEach(actualBreakRow);
  else actualBreakRow();
  el('actualBreakDialog').showModal();
}
