from base64 import b64decode
import csv
from collections import Counter
import hashlib
import hmac
import secrets
import io
import json
import os
import re
import time
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import urlopen
from forecast import forecast_week
from feature_flags import feature_flags
from secure_transport import AccountRequired, Vault, account_available, endpoint as secure_endpoint, sign_in_account
from secure_vault import fingerprint, new_recovery_key
from secure_reconcile import reconcile as reconcile_secure_snapshot
from portable_backup import MAX_BYTES, seal, unseal
from network_policy import https_url, open_https
from uuid import uuid4
from zoneinfo import ZoneInfo

from icalendar import Calendar, Event
from private_store import read_private, write_private
from worked import worked_time, validate_breaks, worked_entry, worked_roster
from punches import match_punches, read_week
from stores import store_key, store_profile, store_zone, validate_store
from holiday_refresh import fetch_published_years
from pay_preview import preview as money_preview
from payslips import compare_payslip, validate_payslip
from myjob_session import session_message, sign_in_required
from updates import CHANNELS, download_update, RELEASES, VERSION, check_release
from workbook_setup import create_tracker, tracker_path
from public_holidays import AREAS, JURISDICTIONS, active_holidays, covered_years, custom_holidays, use_official_updates
from roster_state import combo_notes, duration, item_day, pay_breakdown, reconcile, shift_breaks, upcoming_combo_reminders

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('SHIFTSYNC_HOME', ROOT / '.local'))
DATA.mkdir(parents=True, exist_ok=True)
BOOK = Path.home() / 'Downloads' / 'Ben Budget and Pay Tracker.xlsx'
PORT = int(os.environ.get('SHIFTSYNC_PORT', '8765'))
ORIGIN = f'http://127.0.0.1:{PORT}'
NATIVE_TOKEN = os.environ.get('SHIFTSYNC_NATIVE_TOKEN', '')
SESSION_TOKEN = os.environ.get('SHIFTSYNC_SESSION_TOKEN') or secrets.token_urlsafe(32)
LIMIT = 1024 * 1024
DEFAULT = dict(display_name='', update_channel='beta' if '-beta.' in VERSION else 'reg', url='https://myrestaurant.mcdonalds.com.au/',
               feed='', zone='Australia/Adelaide', interval=30, holiday='', jurisdiction='SA', holiday_areas=[],
               excel=False, calendar=False, name='Work Shifts', meal_minutes=30, long_shift='two_rests',
               alerts=True, work_review_reminders=True, onboarded=False, combo_reminders=True, combo_lead=30, holiday_refresh=True,
               roster_page='', punches_page='', stores={}, tracker_file='', country='AU', country_profiles={},
               nz_observation='observed')
COUNTRY_OPTIONS = {
    'AU': dict(url=DEFAULT['url'], zone='Australia/Adelaide', jurisdiction='SA', name='Work Shifts'),
    'NZ': dict(url='https://myrestaurant.mcdonalds.co.nz/', zone='Pacific/Auckland', jurisdiction='NZ', name='Work Shifts NZ'),
}
PROFILE_FIELDS = ('url', 'zone', 'jurisdiction', 'name', 'holiday_areas', 'holiday', 'feed', 'excel',
                  'calendar', 'tracker_file', 'stores', 'roster_page', 'punches_page', 'nz_observation')
state_path = DATA / 'settings.dpapi'
holiday_path = DATA / 'official-holidays.dpapi'
apple_path = DATA / 'apple.dpapi'
update_token_path = DATA / 'github-updates.dpapi'
update_token = read_private(update_token_path, '')
saved_settings = read_private(state_path, {}, DATA / 'settings.json')
settings = DEFAULT | {key: value for key, value in saved_settings.items() if key in DEFAULT}


def load_country_data(country):
    root = DATA if country == 'AU' else DATA / 'nz'
    root.mkdir(exist_ok=True)
    roster = root / 'roster.dpapi'
    state = read_private(roster, None)
    if state is None:
        old_shifts = root / 'shifts.dpapi'
        state = dict(shifts=read_private(old_shifts, [], root / 'shifts.json'), cancelled={},
                     alerts=[], overrides={}, weeks=[], owner=uuid4().hex)
        write_private(roster, state)
        old_shifts.unlink(missing_ok=True)
    log = root / 'history.dpapi'
    payslip = root / 'payslips.dpapi'
    reminder = root / 'combo-reminders.dpapi'
    return (roster, state, state['shifts'], log, read_private(log, dict(entries=[], successes={}, results={})),
            payslip, read_private(payslip, {}), reminder, read_private(reminder, {}))


roster_path, roster_state, shifts, history_path, history, payslips_path, payslips, reminded_path, reminded = load_country_data(settings['country'])
holiday_cache = read_private(holiday_path, {})
use_official_updates(holiday_cache)
apple = read_private(apple_path, None)
next_poll = 0
next_holiday_check = 0
holiday_worker = ThreadPoolExecutor(max_workers=1)
holiday_job = None
secure_connection_path = DATA / 'securesync.dpapi'
secure_account_path = DATA / 'securesync-account.dpapi'
secure_account_token = read_private(secure_account_path, '')
secure_account_job = None
secure_account_required = False
secure_account_probe = None
secure_account_rollout = {}
secure_account_probe_next = 0
secure_prompt_path = DATA / 'securesync-upgrade-reminder.dpapi'
secure_prompt = read_private(secure_prompt_path, {})
secure_connection = read_private(secure_connection_path, {})
secure_worker = ThreadPoolExecutor(max_workers=1)
secure_job = None
secure_next_check = 0
secure_change_generation = 0
secure_message = ''
secure_conflict = ''
update_worker = ThreadPoolExecutor(max_workers=1)
update_job = None
update_check_channel = None
update_result = {}
update_progress = {}
update_download = None
update_stage = None
next_update_check = 0
stop_server = False


def zone():
    return ZoneInfo(settings['zone'])


BACKUP_EXCLUDE = {'url', 'feed', 'roster_page', 'punches_page', 'country_profiles'}


def backup_payload():
    def public_settings(state):
        return {key: value for key, value in state.items() if key in DEFAULT and key not in BACKUP_EXCLUDE}

    profiles = {country: public_settings(profile) for country, profile in settings['country_profiles'].items()
                if country in COUNTRY_OPTIONS}
    countries = {}
    for country in COUNTRY_OPTIONS:
        _, roster, _, _, log, _, slips, _, _ = load_country_data(country)
        countries[country] = {'roster': roster, 'history': log, 'payslips': slips}
    return {'format': 1, 'settings': public_settings(settings), 'profiles': profiles, 'countries': countries}


def restore_backup(payload, *, preserve_device=False):
    global settings, roster_path, roster_state, shifts, history_path, history
    global payslips_path, payslips, reminded_path, reminded, next_poll
    restored = payload.get('settings')
    if not isinstance(restored, dict) or not isinstance(payload.get('countries'), dict):
        raise ValueError('The backup settings could not be validated.')
    local_fields = {'url', 'feed', 'roster_page', 'punches_page', 'excel', 'calendar', 'tracker_file'}
    local_profiles = {**settings['country_profiles'], settings['country']: settings}
    if preserve_device:
        local = local_profiles.get(restored.get('country'), {})
        restored = restored | {key: local[key] for key in local_fields if key in local}
        restored |= {key: settings[key] for key in ('onboarded', 'update_channel')}
    country = restored.get('country')
    if country not in COUNTRY_OPTIONS or not isinstance(payload.get('profiles'), dict):
        raise ValueError('The backup has an invalid country profile.')
    profiles = {}
    for key in COUNTRY_OPTIONS:
        values = payload['profiles'].get(key, {})
        if not isinstance(values, dict):
            raise ValueError('The backup has an invalid country profile.')
        profiles[key] = {field: value for field, value in values.items()
                         if field in PROFILE_FIELDS and field not in BACKUP_EXCLUDE}
        profiles[key].update(excel=False, calendar=False)
        if preserve_device:
            profile = local_profiles.get(key, {})
            profiles[key].update({field: profile[field] for field in local_fields if field in profile})
    restored = DEFAULT | COUNTRY_OPTIONS[country] | {
        key: value for key, value in restored.items() if key in DEFAULT and key not in BACKUP_EXCLUDE
    } | {'country_profiles': profiles, 'calendar': False, 'excel': False}
    if preserve_device:
        local = local_profiles.get(country, {})
        restored.update({key: local[key] for key in local_fields if key in local})
    ZoneInfo(restored['zone'])
    if restored['jurisdiction'] not in JURISDICTIONS:
        raise ValueError('The backup has an unknown holiday jurisdiction.')
    pending = [(state_path, restored)]
    for key in COUNTRY_OPTIONS:
        data = payload['countries'].get(key)
        if not isinstance(data, dict):
            raise ValueError('The backup is missing a country profile.')
        roster, log, slips = (data.get(name) for name in ('roster', 'history', 'payslips'))
        if (not all(isinstance(value, dict) for value in (roster, log, slips))
                or not isinstance(roster.get('shifts'), list) or not isinstance(roster.get('owner'), str)
                or not {'cancelled', 'alerts', 'overrides', 'weeks'} <= roster.keys()
                or not {'entries', 'successes', 'results'} <= log.keys()):
            raise ValueError('The backup data could not be validated.')
        paths = load_country_data(key)
        if preserve_device:
            roster = roster | {'break_timer': paths[1].get('break_timer')}
            log = paths[4]
        pending.extend(((paths[0], roster), (paths[3], log), (paths[5], slips)))
    previous = [(path, read_private(path, None)) for path, _ in pending]
    write_private(DATA / 'pre-restore.dpapi', [dict(path=str(path.relative_to(DATA)), data=old) for path, old in previous])
    try:
        for path, value in pending:
            write_private(path, value)
        loaded = load_country_data(country)
    except Exception:
        for path, value in previous:
            if value is None:
                path.unlink(missing_ok=True)
            else:
                write_private(path, value)
        raise
    settings = restored
    roster_path, roster_state, shifts, history_path, history, payslips_path, payslips, reminded_path, reminded = loaded
    next_poll = 0
    if not preserve_device:
        schedule_secure_sync()


def schedule_secure_sync():
    global secure_next_check, secure_change_generation
    if secure_connection:
        secure_change_generation += 1
        secure_next_check = time.monotonic()


def save_synced(path, value):
    write_private(path, value)
    schedule_secure_sync()


def secure_payload():
    payload = backup_payload()
    private_fields = ('excel', 'calendar', 'tracker_file', 'update_channel', 'onboarded')
    for profile in [payload['settings'], *payload['profiles'].values()]:
        for key in private_fields:
            profile.pop(key, None)
    for country in payload['countries'].values():
        country['history'] = {'entries': [], 'results': {}, 'successes': {}}
        country['roster'].pop('break_timer', None)
    # The restore path can initialize an unused country profile. Keep the
    # exported representation stable so this does not trigger a second upload.
    payload['profiles'] = {name: data for name, data in payload['profiles'].items()
                           if data and name != payload['settings']['country']}
    return payload


def secure_status():
    return {'linked': bool(secure_connection), 'syncing': secure_job is not None,
            'last_sync': secure_connection.get('last_sync'),
            'conflict': secure_conflict, 'message': secure_message, 'account_required': secure_account_required,
            'account_signing_in': secure_account_job is not None,
            'account_available': bool(secure_account_rollout),
            'account_deadline': secure_account_rollout.get('deadline'),
            'account_days_remaining': secure_account_rollout.get('days'),
            'account_cutover_live': secure_account_rollout.get('required', False),
            'account_prompt_seen_today': secure_prompt == {
                'deadline': secure_account_rollout.get('deadline'), 'day': datetime.now().astimezone().date().isoformat()},
            'account_signed_in': bool(secure_account_token)}


def secure_vault(key):
    address = secure_endpoint()
    if not feature_flags(secure_sync_available=bool(address))['secure_sync']:
        raise ValueError('SecureSync is not available in this build. Local backup is available in Settings.')
    return Vault(address, key, secure_account_token)


def save_secure_connection(key, revision, baseline):
    global secure_connection, secure_next_check
    updated = {'key': key, 'endpoint': secure_endpoint(), 'revision': revision,
               'baseline': baseline, 'last_sync': datetime.now(timezone.utc).isoformat()}
    write_private(secure_connection_path, updated)
    secure_connection = updated
    secure_next_check = time.monotonic() + 300


def start_secure_check(preference='auto'):
    global secure_job, secure_next_check
    if secure_job is not None or not secure_connection:
        return
    if secure_connection['endpoint'] != secure_endpoint():
        raise ValueError('SecureSync is linked to a different server. Disconnect before using this service.')
    vault = secure_vault(secure_connection['key'])
    payload = secure_payload()
    secure_job = (secure_worker.submit(reconcile_secure_snapshot, vault, dict(secure_connection), payload, preference),
                  fingerprint(payload), secure_change_generation)
    secure_next_check = time.monotonic() + 300


def finish_secure_check():
    global secure_job, secure_message, secure_conflict, secure_next_check, secure_account_required
    if secure_job is None or not secure_job[0].done():
        return
    (job, before, generation), secure_job = secure_job, None
    try:
        result = job.result()
        if result.get('conflict'):
            secure_message = ''
            secure_conflict = result['conflict']
            return
        incoming = result.get('incoming')
        if incoming is not None:
            if fingerprint(secure_payload()) != before:
                secure_conflict = 'This PC changed while downloading. Choose which copy to keep.'
                return
            restore_backup(incoming, preserve_device=True)
        save_secure_connection(secure_connection['key'], result['revision'], result['baseline'])
        secure_conflict = ''
        secure_message = 'Encrypted snapshot synced.'
        secure_account_required = False
        if generation != secure_change_generation:
            secure_next_check = time.monotonic()
    except (OSError, KeyError, TypeError, ValueError) as error:
        if isinstance(error, AccountRequired):
            secure_account_required = True
        secure_next_check = time.monotonic() + 60
        secure_message = str(error) if isinstance(error, ValueError) else 'SecureSync could not save this device’s data.'


def finish_secure_account():
    global secure_account_job, secure_account_token, secure_account_required, secure_message
    global secure_account_probe, secure_account_rollout, secure_account_probe_next
    if secure_account_probe is not None and secure_account_probe.done():
        status = secure_account_probe.result()
        if status:
            secure_account_rollout = status
        secure_account_probe = None
    if secure_account_probe is None and secure_account_job is None and time.monotonic() >= secure_account_probe_next:
        secure_account_probe = secure_worker.submit(account_available, secure_endpoint())
        secure_account_probe_next = time.monotonic() + 300
    if secure_account_job is None or not secure_account_job.done():
        return
    job, secure_account_job = secure_account_job, None
    try:
        token = job.result()
        write_private(secure_account_path, token)
        secure_account_token = token
        secure_account_required = False
        secure_message = 'Account signed in.'
        schedule_secure_sync()
    except (OSError, ValueError, KeyError, TypeError):
        secure_message = 'Clerk sign-in did not complete. Verify account setup and retry.'


def secure_action(payload):
    global secure_connection, secure_message, secure_conflict, secure_account_job, secure_account_token, secure_account_required
    global secure_prompt
    action = payload.get('action')
    if action == 'account-notice-seen':
        deadline = secure_account_rollout.get('deadline')
        if deadline and payload.get('deadline') == deadline:
            secure_prompt = {'deadline': deadline, 'day': datetime.now().astimezone().date().isoformat()}
            write_private(secure_prompt_path, secure_prompt)
        return {}
    if action == 'account':
        if secure_account_job is not None or secure_job is not None:
            raise ValueError('Wait for the current SecureSync action to finish.')
        address = secure_endpoint()
        if not address:
            raise ValueError('SecureSync is not available on this device.')
        key = secure_connection.get('key') or str(payload.get('key', '')).strip()
        vault = secure_vault(key) if key else None
        secure_account_job = secure_worker.submit(sign_in_account, address, vault.access if vault else None)
        secure_message = 'Complete account sign-in in your browser.'
        return {}
    if action == 'disconnect':
        if secure_job is not None or secure_account_job is not None:
            raise ValueError('Wait for the current sync to finish before disconnecting.')
        secure_connection_path.unlink(missing_ok=True)
        secure_account_path.unlink(missing_ok=True)
        secure_account_token, secure_account_required = '', False
        secure_connection, secure_message, secure_conflict = {}, '', ''
        return {}
    if action == 'reveal' and secure_connection:
        return {'recovery_key': secure_connection['key']}
    if action in ('sync', 'local', 'remote') and secure_connection:
        start_secure_check('auto' if action == 'sync' else action)
        return {}
    if action not in ('create', 'join') or secure_connection:
        raise ValueError('Disconnect this device before linking another vault.')
    if action == 'join' and payload.get('replace') is not True:
        raise ValueError('Confirm replacement of the Shift Sync data on this device.')
    key = new_recovery_key() if action == 'create' else str(payload.get('key', '')).strip()
    vault = secure_vault(key)
    if action == 'create':
        snapshot = secure_payload()
        revision = vault.upload(snapshot)
        save_secure_connection(key, revision, fingerprint(snapshot))
        return {'recovery_key': key}
    remote = vault.fetch()
    if remote is None:
        raise ValueError('No SecureSync vault was found for that recovery key.')
    restore_backup(remote.content, preserve_device=True)
    save_secure_connection(key, remote.revision, fingerprint(remote.content))
    return {}


def switch_country(country):
    global settings, roster_path, roster_state, shifts, history_path, history
    global payslips_path, payslips, reminded_path, reminded, next_poll
    if country not in COUNTRY_OPTIONS:
        raise ValueError('Choose Australia or New Zealand.')
    old = settings['country']
    if old == country:
        return
    profiles = settings['country_profiles'] | {old: {key: settings[key] for key in PROFILE_FIELDS}}
    updated = (settings | {key: DEFAULT[key] for key in PROFILE_FIELDS}
               | COUNTRY_OPTIONS[country] | profiles.get(country, {})
               | {'country': country, 'country_profiles': profiles})
    data = load_country_data(country)
    save_synced(state_path, updated)
    settings = updated
    roster_path, roster_state, shifts, history_path, history, payslips_path, payslips, reminded_path, reminded = data
    next_poll = time.monotonic()


def local_datetime(day, value, tz=None):
    value = value.strip()
    for pattern in ('%H:%M', '%I:%M %p', '%I:%M%p', '%I%p'):
        try:
            return datetime.combine(day, datetime.strptime(value, pattern).time(), tz or zone())
        except ValueError:
            continue
    raise ValueError(f'Unrecognised shift time: {value}')


def local_date(value):
    value = ' '.join(value.strip().split())
    for pattern in ('%Y-%m-%d', '%d/%m/%Y', '%d/%m/%y', '%a %d/%m/%Y', '%A %d/%b/%Y',
                    '%A %d/%m/%Y', '%a, %d %b %Y', '%d %b %Y', '%A %d %B %Y'):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    raise ValueError(f'Unrecognised shift date: {value}. The date must include the year.')


def shift(begin, end, key='', title='Work shift', location='', unpaid=None, notes=''):
    begin = (begin.replace(tzinfo=zone()) if begin.tzinfo is None else begin).astimezone(timezone.utc)
    end = (end.replace(tzinfo=zone()) if end.tzinfo is None else end).astimezone(timezone.utc)
    minutes = (end - begin).total_seconds() / 60
    if minutes <= 0 or minutes > 24 * 60 or minutes % 1:
        raise ValueError('A shift must span between 1 and 1,440 whole minutes.')
    if unpaid is not None and not 0 <= unpaid < minutes:
        raise ValueError('Unpaid break minutes must be shorter than the shift.')
    uid = shift_id(key or begin.isoformat())
    return dict(uid=uid, begin=begin.isoformat(), end=end.isoformat(),
                title=title or 'Work shift', location=location, unpaid=unpaid, notes=notes)


def shift_id(key):
    return hashlib.sha256(key.encode()).hexdigest()[:32] + '@local-shift-sync'


def from_rows(rows):
    result = []
    for row in rows:
        day = local_date(row['date'])
        tz = store_zone(settings, row.get('location') or '')
        begin = local_datetime(day, row['start'], tz)
        end = local_datetime(day, row['end'], tz)
        if end <= begin:
            end += timedelta(days=1)
        minutes = (row.get('break_minutes') or '').strip()
        result.append(shift(begin, end, row.get('id', ''), row.get('title', ''),
                            row.get('location', ''), int(minutes) if minutes else None,
                            row.get('notes') or ''))
    return result


def from_ics(data):
    result = []
    cancelled = set()
    for event in Calendar.from_ical(data).walk('VEVENT'):
        if str(event.get('STATUS', '')).upper() == 'CANCELLED':
            if event.get('UID') and not event.get('RECURRENCE-ID'):
                cancelled.add(shift_id(str(event['UID'])))
            continue
        if event.get('RRULE') or event.get('RECURRENCE-ID'):
            raise ValueError('The roster feed must list each shift as a separate event.')
        begin = event.decoded('DTSTART')
        if not isinstance(begin, datetime):
            raise ValueError('The roster feed contains an all-day event. Use a shift-only feed.')
        end = event.decoded('DTEND') if 'DTEND' in event else begin + event.decoded('DURATION')
        result.append(shift(begin, end, str(event.get('UID', '')), str(event.get('SUMMARY', '')),
                            str(event.get('LOCATION', '')), notes=str(event.get('DESCRIPTION', ''))))
    return result, cancelled


ROSTER_DATE = r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) \d{1,2}/[A-Za-z]{3}/\d{4}'
ROSTER_TIME = r'\d{1,2}:\d{2}\s*[AP]M'
ROSTER_HEADING = r'(?im)^\s*My Roster\s*$'
ROSTER_SHIFT = re.compile(
    rf'(?im)^(?P<day>{ROSTER_DATE})\n'
    rf'(?P<location>[^\n]+)\n'
    rf'Start\s+(?P<start>{ROSTER_TIME})\s+(?P<start_day>{ROSTER_DATE})\s+'
    rf'Finish\s+(?P<end>{ROSTER_TIME})\s+(?P<end_day>{ROSTER_DATE})$'
)


def parse_myjob(text):
    text = '\n'.join(' '.join(line.split()) for line in text.splitlines() if line.strip())
    if not re.search(ROSTER_HEADING, text):
        raise ValueError('Open My Roster in the MyJob pop-up.')
    records = []
    matches = list(ROSTER_SHIFT.finditer(text))
    for index, match in enumerate(matches):
        day = local_date(match['start_day'])
        if day != local_date(match['day']):
            raise ValueError('MyJob shows conflicting shift dates. Check the roster before syncing.')
        tz = store_zone(settings, match['location'])
        begin = local_datetime(day, match['start'], tz)
        end = local_datetime(local_date(match['end_day']), match['end'], tz)
        stop = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = re.split(r'(?im)^Roster period from\b', text[match.end():stop], maxsplit=1)[0]
        lines = [line for line in block.splitlines() if line and
                 not re.match(r'(?i)^(?:Today$|Initially viewed\b)', line)]
        notes = '\n'.join(lines)
        meals = re.findall(r'(?im)^(?:Unpaid (?:meal )?break|Meal break)\s*:?\s*(\d+)\s*(?:minutes?|mins?)\b', notes)
        rests = re.findall(r'(?im)^(?:Paid (?:rest )?break|Rest break)\s*:?\s*(\d+)\s*(?:minutes?|mins?)\b', notes)
        item = shift(begin, end, location=match['location'],
                     unpaid=sum(map(int, meals)) if meals else None, notes=notes)
        if meals:
            item['meal_lengths'] = list(map(int, meals))
        if rests:
            item['rest_lengths'] = list(map(int, rests))
        records.append(item)
    counts = [int(match.group(1) or 0) for match in re.finditer(
        r'rostered on\s+(\d+)\s+shifts?\s+this week|not been rostered(?: on any shifts)? this week',
        text, re.IGNORECASE)]
    starts = re.findall(rf'(?im)^Start\s+{ROSTER_TIME}\b', text)
    if len(records) != len(starts) or (counts and len(records) != sum(counts)):
        raise ValueError('Some MyJob shifts could not be read. The previous roster is still available.')
    periods = [(local_date(a), local_date(b)) for a, b in re.findall(
        rf'Roster period from ({ROSTER_DATE}) to ({ROSTER_DATE})', text, re.IGNORECASE)]
    verified = bool(periods) and len(periods) == len(counts)
    for first, final in periods:
        if first.weekday() != 0 or final != first + timedelta(days=6):
            verified = False
    if verified and any(not any(first <= item_day(item, store_zone(settings, item['location'])) <= final
                                for first, final in periods)
                        for item in records):
        raise ValueError('Some shift dates fall outside the published roster periods.')
    if verified:
        for (first, final), count in zip(periods, counts):
            if sum(first <= item_day(item, store_zone(settings, item['location'])) <= final
                   for item in records) != count:
                raise ValueError('A published roster week is incomplete. The previous roster is still available.')
    if not records and not verified:
        raise ValueError('No shifts were found on My Roster. The previous roster is still available.')
    return records, {first.isoformat() for first, _ in periods} if verified else set()


def roster():
    if settings['feed']:
        with open_https(settings['feed'], timeout=15) as response:
            data = response.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError('The shift feed exceeds 1 MB.')
        return from_ics(data)
    raise ValueError('Open MyJob from the Shift Sync desktop window to sync a signed-in roster.')


def week_of(day):
    return (day - timedelta(days=day.weekday())).isoformat()


def save_roster(updated):
    global roster_state, shifts
    save_synced(roster_path, updated)
    roster_state, shifts = updated, updated['shifts']


def set_shifts(items, source, *, weeks=(), cancelled=()):
    if not items and not weeks and not cancelled:
        raise ValueError('The source returned zero shifts without a confirmed roster week.')
    tz = zone()
    active, removed, changes = reconcile(
        shifts, items, source,
        lambda item: week_of(item_day(item, store_zone(settings, item['location'], tz))) in weeks,
        cancelled, tz,
    )
    today = datetime.now(tz).date()
    pending = {uid: item for uid, item in roster_state['cancelled'].items()
               if item_day(item, tz) >= today - timedelta(days=90)}
    pending.update((item['uid'], item) for item in removed)
    for item in active:
        pending.pop(item['uid'], None)
    timestamp = datetime.now(timezone.utc).isoformat()
    alerts = [dict(id=uuid4().hex, kind=kind, detail=detail, time=timestamp, read=False)
              for kind, detail in changes]
    pay_weeks_seen = sorted(set(roster_state['weeks']) | set(weeks))[-100:]
    save_roster({**roster_state, 'shifts': active, 'cancelled': pending, 'weeks': pay_weeks_seen,
                 'alerts': (alerts + roster_state['alerts'])[:100]})
    return len(changes)


def calendar_data(items, combos=None):
    if combos is None:
        combos = combo_notes(items, zone())
    cal = Calendar()
    cal.add('prodid', '-//Shift Sync//Work Roster//EN')
    cal.add('version', '2.0')
    for item in items:
        event = Event()
        event.add('uid', item['uid'])
        event.add('url', 'shiftsync://shift?' + urlencode({'id': item['uid']}))
        event.add('X-SHIFT-SYNC-MANAGED', roster_state['owner'])
        event.add('dtstamp', datetime.now(timezone.utc))
        event.add('dtstart', datetime.fromisoformat(item['begin']))
        event.add('dtend', datetime.fromisoformat(item['end']))
        event.add('summary', item['title'])
        profile = store_profile(settings, item['location'])
        address = profile.get('address')
        if item['location'] or address:
            event.add('location', ', '.join(part for part in (item['location'], address) if part))
        lines = [line for line in item.get('notes', '').splitlines()
                 if line.strip().casefold() != 'synced by shiftsync']
        if item['uid'] in combos:
            lines.append(combos[item['uid']])
        lines.append('synced by ShiftSync')
        event.add('description', '\n'.join(lines))
        cal.add_component(event)
    return cal


def pay_weeks():
    effective, breaks = worked_roster(shifts, pay_actuals()[0], roster_state['overrides'])
    weeks = set(roster_state['weeks']) | {
        week_of(item_day(item, store_zone(settings, item['location']))) for item in shifts
    }
    current = pay_breakdown(effective, settings, breaks, zone(), weeks)
    return dict(sorted((current | {week: record['hours'] for week, record in
                    roster_state.get('closed_pay_weeks', {}).items()}).items()))


def pay_actuals():
    weeks = roster_state.get('punch_weeks', {})
    decisions = roster_state.get('punch_assignments', {})
    ids = {item['uid'] for item in shifts}
    assigned, remaining = {}, {}
    for week, entries in weeks.items():
        remaining[week] = []
        for entry in entries:
            original = entry['shift']['uid']
            target = decisions.get(original)
            if target == original or target in ids:
                assigned[target] = {**entry, 'shift': {**entry['shift'], 'uid': target}}
            else:
                remaining[week].append(entry)
    matched, review = match_punches(remaining, [item for item in shifts if item['uid'] not in assigned],
                                   lambda name: store_zone(settings, name))
    return matched | assigned | roster_state.get('worked', {}), review


def resolve_punch(payload):
    original = payload['punch']
    actual, review = pay_actuals()
    entry = next((entry for entry in review if entry['shift']['uid'] == original), None)
    if entry is None:
        raise ValueError('This punch is no longer awaiting review.')
    target = payload.get('target') or original
    if target != original and (target in actual or not any(item['uid'] == target for item in shifts)):
        raise ValueError('Choose a rostered shift without worked hours.')
    assignments = roster_state.get('punch_assignments', {}) | {original: target}
    save_roster({**roster_state, 'punch_assignments': assignments})


def record_unrostered(payload):
    location = payload.get('location', '').strip()
    if not location or len(location) > 240:
        raise ValueError('Enter the store for this shift.')
    tz = store_zone(settings, location)
    start = worked_time(payload.get('begin'), tz)
    end = worked_time(payload.get('end'), tz)
    item = shift(start, end, key=uuid4().hex, title='Unrostered work', location=location)
    entry = worked_entry(item, payload, tz)
    entries = roster_state.get('worked', {}) | {item['uid']: entry}
    worked_roster(shifts, pay_actuals()[0] | entries, roster_state['overrides'])
    save_roster({**roster_state, 'worked': entries})


def close_pay_week(week):
    closed = roster_state.get('closed_pay_weeks', {})
    if week in closed:
        return
    if date.fromisoformat(week) + timedelta(days=7) > datetime.now(zone()).date():
        raise ValueError('Closeout is available after the pay week ends.')
    hours = pay_weeks().get(week)
    if hours is None:
        raise ValueError('There are no hours to close for this week.')
    amount = money_preview(workbook_path(), {week: hours}).get(week, {})
    if 'wages' not in amount:
        raise ValueError('Save your workbook rates before closing this week.')
    snapshot = {'hours': hours, 'amount': amount, 'payslip': payslips.get(week),
                'saved': datetime.now(timezone.utc).isoformat()}
    save_roster({**roster_state, 'closed_pay_weeks': closed | {week: snapshot}})


def save_punches(payload):
    week, entries, incomplete = read_week(payload['week'], payload['rows'], shift, local_datetime,
                                          lambda name: store_zone(settings, name))
    issues = roster_state.get('incomplete_punches', {}) | {week: incomplete}
    weeks = dict(roster_state.get('punch_weeks', {}))
    if incomplete:
        previous = {entry['shift']['uid']: entry for entry in weeks.get(week, [])}
        previous.update((entry['shift']['uid'], entry) for entry in entries)
        weeks[week] = list(previous.values())
    else:
        weeks[week] = entries
    save_roster({**roster_state, 'punch_weeks': weeks, 'incomplete_punches': issues})
    page = payload.get('url', '')
    if valid_portal(page):
        updated = {**settings, 'punches_page': page}
        save_synced(state_path, updated)
        settings.update(updated)
    summary = f'Imported {len(entries)} punches for the week of {week}.'
    if incomplete:
        summary += f' {incomplete} incomplete entries were skipped.'
    return summary

def workbook_path():
    default = BOOK if settings['country'] == 'AU' else BOOK.with_name('Shift Sync Weekly Pay NZ.xlsx')
    return tracker_path(default, settings['tracker_file'])


def setup_workbook(choice):
    nz = settings['country'] == 'NZ'
    if choice == 'simple':
        if not settings['tracker_file'] or not workbook_path().is_file():
            path = create_tracker(BOOK.parent, ROOT / 'templates' / ('weekly-pay-nz.xlsx' if nz else 'weekly-pay.xlsx'),
                                  'Shift Sync Weekly Pay NZ' if nz else 'Shift Sync Weekly Pay')
        else:
            path = workbook_path()
        updated = {**settings, 'tracker_file': path.name}
    elif choice == 'existing':
        if nz or not BOOK.is_file():
            raise ValueError('The existing Downloads pay tracker was not found. You can create a simple tracker instead.')
        updated = {**settings, 'tracker_file': ''}
    else:
        raise ValueError('Choose the existing tracker or create a simple workbook.')
    save_synced(state_path, updated)
    settings.update(updated)


def write_excel(*, preview=False, expected=None):
    if os.environ.get('SHIFTSYNC_WINUI_PREVIEW') == '1':
        raise ValueError('Excel writes are available from the original Shift Sync desktop app.')

    from excel_sync import write_weekly_pay

    weeks = pay_weeks()
    if not weeks:
        raise ValueError('Load your roster first.')
    return write_weekly_pay(workbook_path(), {week: entry['inputs'] for week, entry in weeks.items()},
                            preview=preview, expected=expected)


def same_event(first, second, *, include_notes=True):
    keys = ('DTSTART', 'DTEND', 'SUMMARY', 'LOCATION')
    if include_notes:
        keys += ('DESCRIPTION',)
    return all(first.get(key) == second.get(key) for key in keys)


def tagged_shift(component):
    return any(line.strip().casefold() == 'synced by shiftsync'
               for line in str(component.get('DESCRIPTION', '')).splitlines())


def calendar_shift_id(component):
    try:
        url = urlparse(str(component.get('URL', '')))
    except ValueError:
        return None
    if url.scheme == 'shiftsync' and url.netloc == 'shift':
        ids = parse_qs(url.query).get('id', [])
        if len(ids) == 1:
            return ids[0]
    return None


def overlaps_shift(component, begin, end, tz):
    start = component.decoded('DTSTART', None)
    finish = component.decoded('DTEND', None)
    duration = component.decoded('DURATION', None)
    if isinstance(start, datetime) and finish is None and isinstance(duration, timedelta):
        finish = start + duration
    if not isinstance(start, datetime) or not isinstance(finish, datetime):
        return False
    if start.tzinfo is None:
        start = start.replace(tzinfo=tz)
    if finish.tzinfo is None:
        finish = finish.replace(tzinfo=tz)
    return start < end and begin < finish


def push_calendar(credentials=None, *, check_only=False, preview=False, expected=None):
    try:
        from icloud import icloud_calendar
    except ImportError:
        raise ValueError('This installation is missing its iCloud Calendar component. Update Shift Sync using the latest installer.') from None
    credentials = credentials or apple
    if not credentials:
        raise ValueError('Connect Apple Calendar with an app-specific password first.')
    if not shifts and not roster_state['cancelled'] and not check_only:
        raise ValueError('Load your roster first.')
    with icloud_calendar(credentials, settings['name']) as cal:
        if check_only:
            return 'Apple Calendar connected. The sign-in is saved on this PC.'
        existing = [(event, event.icalendar_component) for event in cal.events()]

        def matches(uid):
            return [(event, component) for event, component in existing
                    if str(component.get('UID')) == uid
                    or (tagged_shift(component) and calendar_shift_id(component) == uid)]

        def owned(component):
            marker = str(component.get('X-SHIFT-SYNC-MANAGED', ''))
            return marker == roster_state['owner'] or (not marker and tagged_shift(component))

        plan, changes = [], []
        combos = combo_notes(shifts, zone())

        def add(action, item, detail, event=None, payload=None):
            tz = store_zone(settings, item['location'])
            local = datetime.fromisoformat(item['begin']).astimezone(tz)
            fingerprint = hashlib.sha256()
            if event:
                fingerprint.update(event.icalendar_component.to_ical())
            if payload:
                proposed = Calendar.from_ical(payload).walk('VEVENT')[0]
                del proposed['DTSTAMP']
                fingerprint.update(proposed.to_ical())
            plan.append(dict(action=action, item=item['location'] or item['title'],
                             detail=f'{local:%d %b %H:%M} · {detail}', uid=item['uid'],
                             revision=fingerprint.hexdigest()))
            changes.append((action, event, payload))

        for item in shifts:
            candidates = matches(item['uid'])
            if len(candidates) > 1 or (candidates and candidates[0][0] is None):
                add('Skip', item, 'Multiple calendar events match this shift', candidates[0][0])
                continue
            current, component = candidates[0] if candidates else (None, None)
            if current is not None and not owned(component):
                add('Skip', item, 'Calendar event ownership could not be confirmed', current)
                continue
            begin = datetime.fromisoformat(item['begin'])
            end = datetime.fromisoformat(item['end'])
            tz = store_zone(settings, item['location'])
            collision = next(((event, other) for event, other in existing
                              if (current is None or event is not current)
                              and (tagged_shift(other) or owned(other))
                              and overlaps_shift(other, begin, end, tz)), None)
            if collision is not None:
                add('Skip', item, 'Overlaps an existing Shift Sync calendar event', collision[0])
                continue
            new = calendar_data([item], combos)
            proposed = new.walk('VEVENT')[0]
            if current is None:
                add('Add', item, 'Create calendar event', payload=new.to_ical().decode())
                # Include new events while planning, so copies within one roster cannot overlap.
                existing.append((None, proposed))
                continue
            if (same_event(component, proposed) and calendar_shift_id(component) == item['uid']
                    and str(component.get('X-SHIFT-SYNC-MANAGED', '')) == roster_state['owner']):
                continue
            # An EventKit-created event can have a different CalDAV UID. Keep it when updating.
            proposed['UID'] = component['UID']
            if 'SEQUENCE' in component:
                proposed.add('sequence', component['SEQUENCE'])
            add('Update', item, 'Replace roster time or details', current, new.to_ical().decode())
            existing = [(event, proposed if event is current else other) for event, other in existing]
        for uid, item in roster_state['cancelled'].items():
            if any(shift['uid'] == uid for shift in shifts):
                continue
            candidates = matches(uid)
            if not candidates:
                continue
            if len(candidates) > 1:
                add('Skip', item, 'Multiple calendar events match this shift', candidates[0][0])
                continue
            current, component = candidates[0]
            if not owned(component):
                add('Skip', item, 'Calendar event ownership could not be confirmed', current)
                continue
            add('Remove', item, 'Remove cancelled shift', current)

        if preview:
            return plan
        if expected is not None and expected != plan:
            raise ValueError('The calendar or roster changed. Preview the sync again.')
        for action, event, payload in changes:
            if action == 'Update':
                event.data = payload
                event.save(no_create=True)
            elif action == 'Add':
                cal.save_event(payload, no_overwrite=True)
            elif action == 'Remove':
                event.delete()
    counts = Counter(row['action'] for row in plan)
    summary = f"{counts['Add']} added, {counts['Update']} updated, {counts['Remove']} removed."
    if counts['Skip']:
        summary += f" {counts['Skip']} skipped. See the sync preview for the reasons."
    return summary


def record(destination, message, success):
    global history
    timestamp = datetime.now(timezone.utc).isoformat()
    entries = [dict(destination=destination, message=message, success=success, time=timestamp)]
    successes = {**history['successes'], **({destination: timestamp} if success else {})}
    updated = dict(history, entries=(entries + history['entries'])[:100], successes=successes,
                   results={**history['results'], destination: message})
    if destination == 'roster' and success:
        updated['myjob_sign_in'] = False
    write_private(history_path, updated)
    history = updated


def start_holiday_refresh():
    global holiday_job, next_holiday_check
    if holiday_job is not None or settings['country'] != 'AU':
        return
    year = datetime.now(zone()).year
    holiday_job = holiday_worker.submit(fetch_published_years, (year, year + 1))
    next_holiday_check = time.monotonic() + 86400


def holiday_minutes():
    try:
        return {week: values['inputs'][3] for week, values in pay_weeks().items()}
    except ValueError:
        return {}


def finish_holiday_refresh():
    global holiday_cache, holiday_job
    if holiday_job is None or not holiday_job.done():
        return
    job, holiday_job = holiday_job, None
    try:
        found, unavailable = job.result()
        if settings['country'] != 'AU':
            if found:
                sources = holiday_cache | found
                write_private(holiday_path, sources)
                use_official_updates(sources)
                holiday_cache = sources
            return
        if not found:
            record('holidays', 'No official dates could be refreshed. Saved dates are still in use.', False)
            return
        before = {(r['date'], r['start'], r['end'], r['name']) for r in active_holidays(settings)}
        previous_pay = holiday_minutes()
        sources = holiday_cache | found
        write_private(holiday_path, sources)
        use_official_updates(sources)
        holiday_cache = sources
        after = {(r['date'], r['start'], r['end'], r['name']) for r in active_holidays(settings)}
        revised_pay = holiday_minutes()
        dates = sorted({item[0] for item in before ^ after})
        affected = [(week, revised_pay.get(week, 0) - previous_pay.get(week, 0))
                    for week in sorted(previous_pay.keys() | revised_pay.keys())
                    if previous_pay.get(week, 0) != revised_pay.get(week, 0)]
        statewide = [key for key in found if key.isnumeric()]
        regional = sorted({key.split('-')[0] for key in found if '-' in key})
        summary = 'Checked published calendars.'
        if statewide:
            summary += ' Fair Work: ' + ', '.join(statewide) + '.'
        if regional:
            summary += ' Local dates: ' + ', '.join(regional) + '.'
        summary += f' {len(dates)} holiday dates changed for your selection.'
        if unavailable:
            summary += ' No verified update for ' + ', '.join(map(str, unavailable)) + '.'
        if dates or affected:
            detail = 'Changed dates: ' + ', '.join(dates[:8]) if dates else 'A store holiday was updated'
            if len(dates) > 8:
                detail += f' and {len(dates) - 8} more'
            if affected:
                detail += '. Estimated holiday pay time: ' + ', '.join(
                    f'{week} ({change:+d} min)' for week, change in affected[:8])
            alert = dict(id=uuid4().hex, kind='Public holiday', detail=detail,
                         time=datetime.now(timezone.utc).isoformat(), read=False)
            save_roster({**roster_state, 'alerts': ([alert] + roster_state['alerts'])[:100]})
        record('holidays', summary, True)
    except (OSError, ValueError):
        record('holidays', 'Could not apply official dates. Review the saved calendar.', False)


def start_update_check():
    global update_job, next_update_check, update_check_channel
    if update_job is not None or update_download is not None or update_stage is not None:
        return
    update_check_channel = settings['update_channel']
    update_job = update_worker.submit(check_release, update_check_channel)
    next_update_check = time.monotonic() + 21600


def finish_update_check():
    global update_job, update_result
    if update_job is None or not update_job.done():
        return
    job, update_job = update_job, None
    if update_check_channel != settings['update_channel']:
        return
    try:
        update_result = job.result()
    except ValueError as error:
        update_result = {'message': str(error)}
    except Exception:
        update_result = {'message': 'GitHub returned release information Shift Sync could not read.'}


def set_update_progress(progress):
    global update_progress
    update_progress = progress


def finish_update_download():
    global update_download, update_stage
    if update_download is None or not update_download.done():
        return
    job, update_download = update_download, None
    try:
        update_stage = job.result()
        set_update_progress({'phase': 'ready', 'percent': 100})
    except ValueError as error:
        set_update_progress({'phase': 'failed', 'message': str(error)})
    except Exception:
        set_update_progress({'phase': 'failed', 'message': 'Could not prepare the update. Retry or use the full installer.'})


def claim_combo_reminders():
    global reminded
    if not settings['combo_reminders']:
        return []
    now = datetime.now(timezone.utc)
    ready = upcoming_combo_reminders(shifts, zone(), now, settings['combo_lead'], reminded)
    if not ready:
        return []
    oldest = (now - timedelta(days=14)).isoformat()
    updated = {uid: timestamp for uid, timestamp in reminded.items() if timestamp >= oldest}
    updated.update((entry['id'], now.isoformat()) for entry in ready)
    write_private(reminded_path, updated)
    reminded = updated
    return ready


def save_roster_page(url):
    if not valid_portal(url):
        return
    if settings['roster_page'] != url:
        updated = {**settings, 'roster_page': url}
        save_synced(state_path, updated)
        settings.update(updated)


def valid_portal(url):
    page = urlparse(url)
    return page.scheme == 'https' and page.hostname in ('myrestaurant.mcdonalds.com.au', 'myrestaurant.mcdonalds.co.nz') and not (
        page.username or page.password or page.port not in (None, 443))


def run_destination(destination, action, *, raise_on_failure=False):
    try:
        message = action()
    except Exception as error:
        fallback = {'excel': 'Excel could not save the tracker. Close it and retry.',
                    'calendar': 'iCloud could not sync. Check access and reconnect.',
                    'punches': 'MyJob time punches could not be read. Check the week and try again.',
                    'roster': 'MyJob could not sync. Check the feed or sign-in.'}
        message = str(error) if isinstance(error, ValueError) else fallback[destination]
        record(destination, message, False)
        if raise_on_failure:
            raise ValueError(message) from error
        return
    record(destination, message, True)
    return True


def update_outputs():
    for key, action in [('excel', write_excel), ('calendar', push_calendar)]:
        if settings[key]:
            run_destination(key, action)


def save_myjob(raw):
    items, weeks = parse_myjob(raw)
    changes = set_shifts(items, 'myjob', weeks=weeks)
    return f'MyJob returned {len(items)} shifts. {changes} changes found.'


def import_roster(raw):
    raw = raw.lstrip('\ufeff').strip()
    if re.search(ROSTER_HEADING, raw):
        return save_myjob(raw)
    if raw.startswith('BEGIN:VCALENDAR'):
        items, cancelled = from_ics(raw)
    else:
        rows = csv.DictReader(io.StringIO(raw))
        if not {'date', 'start', 'end'}.issubset(rows.fieldnames or []):
            raise ValueError('CSV headers must include date,start,end.')
        items, cancelled = from_rows(rows), set()
    changes = set_shifts(items, 'import', cancelled=cancelled)
    return f'Imported {len(items)} shifts. {changes} changes found.'


def pull(*, manual=False):
    global next_poll
    next_poll = time.monotonic() + settings['interval'] * 60
    def pull_feed():
        items, cancelled = roster()
        source = 'feed:' + hashlib.sha256(settings['feed'].encode()).hexdigest()
        changes = set_shifts(items, source, cancelled=cancelled)
        return f'Feed returned {len(items)} shifts. {changes} changes found.'

    if run_destination('roster', pull_feed, raise_on_failure=manual):
        update_outputs()


def save_store(name, profile):
    stores = dict(settings['stores'])
    if profile is None:
        stores.pop(store_key(name), None)
    else:
        valid = validate_store(name, profile)
        if valid['jurisdiction'] and (valid['jurisdiction'] == 'NZ') != (settings['country'] == 'NZ'):
            raise ValueError('Choose a local holiday region within the current country profile.')
        stores[store_key(name)] = valid
    updated = {**settings, 'stores': stores}
    save_synced(state_path, updated)
    settings.update(updated)


def save_payslip(week, payload):
    if week in roster_state.get('closed_pay_weeks', {}):
        raise ValueError('This pay week has already been closed.')
    updated = dict(payslips)
    if payload is None:
        updated.pop(week, None)
    else:
        updated[week] = validate_payslip(week, payload)
    save_synced(payslips_path, updated)
    payslips.clear()
    payslips.update(updated)


def break_timer_status(now=None):
    now = now or datetime.now(timezone.utc)
    active = roster_state.get('break_timer')
    if active:
        return {'active': True, 'available': True, 'uid': active['uid'], 'begin': active['begin']}
    matches = [item['uid'] for item in shifts if
               datetime.fromisoformat(item['begin']) <= now < datetime.fromisoformat(item['end'])]
    return {'active': False, 'available': len(matches) == 1, 'uid': matches[0] if len(matches) == 1 else None}


def operate_break_timer(action, now=None):
    now = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    timer = break_timer_status(now)
    if action == 'start' and not timer['active'] and timer['available']:
        save_roster({**roster_state, 'break_timer': {'uid': timer['uid'], 'begin': now.isoformat()}})
    elif action == 'end' and timer['active']:
        if now <= datetime.fromisoformat(timer['begin']):
            raise ValueError('End the break after at least one minute has elapsed.')
        pending = dict(roster_state.get('pending_breaks', {}))
        items = pending.get(timer['uid'], [])
        if len(items) >= 12:
            raise ValueError('Review the saved breaks for this shift before adding another.')
        pending[timer['uid']] = items + [{'begin': timer['begin'], 'end': now.isoformat()}]
        save_roster({**roster_state, 'break_timer': None, 'pending_breaks': pending})
    elif action == 'cancel' and timer['active']:
        save_roster({**roster_state, 'break_timer': None})
    else:
        raise ValueError('The timer needs a single current rostered shift to start.')
    return break_timer_status(now)


def claim_work_review_reminder(now=None):
    if not settings['work_review_reminders']:
        return None
    now = now or datetime.now(timezone.utc)
    actuals, _ = pay_actuals()
    waiting = roster_state.get('pending_breaks', {})
    active = roster_state.get('break_timer') or {}
    sent = roster_state.get('work_review_sent', {})
    for item in sorted(shifts, key=lambda row: row['end'], reverse=True):
        uid = item['uid']
        actual = actuals.get(uid)
        end = datetime.fromisoformat(actual['shift']['end'] if actual else item['end'])
        age = now - end
        if uid in sent or not timedelta(minutes=15) <= age <= timedelta(hours=24):
            continue
        message = ('The break timer is still running.' if active.get('uid') == uid else
                   'Review your timed breaks.' if waiting.get(uid) else
                   'Check your clock-in and clock-out.' if not actual else '')
        if not message:
            continue
        current = {key: value for key, value in sent.items()
                   if datetime.fromisoformat(value) >= now - timedelta(days=7)}
        save_roster({**roster_state, 'work_review_sent': current | {uid: now.isoformat()}})
        return {'uid': uid, 'message': message}
    return None


def source_labels(uid, actual):
    manual = roster_state.get('worked', {}).get(uid)
    if manual is not None:
        return (manual.get('clock_source', 'Entered by you'), 'Entered by you')
    if actual is not None:
        return ('MyJob', 'Estimated from MyJob duration' if actual['breaks'] else 'No break duration in MyJob')
    return ('Roster estimate', 'Roster estimate')


def worked_card(entry):
    if entry is None:
        return None
    item = entry['shift']
    timezone_at_store = store_zone(settings, item['location'])
    begin = datetime.fromisoformat(item['begin'])
    return {
        'begin': begin.astimezone(timezone_at_store).isoformat(),
        'end': datetime.fromisoformat(item['end']).astimezone(timezone_at_store).isoformat(),
        'breaks': entry['breaks'],
        'clock_breaks': [{
            'begin': (begin + timedelta(minutes=interval['after'])).astimezone(timezone_at_store).isoformat(),
            'end': (begin + timedelta(minutes=interval['after'] + interval['minutes'])).astimezone(timezone_at_store).isoformat(),
            'paid': interval['paid'],
        } for interval in entry['breaks']],
    }


def status():
    try:
        weeks = pay_weeks()
        pay_error = ''
    except ValueError as error:
        weeks = {week: row['hours'] for week, row in roster_state.get('closed_pay_weeks', {}).items()}
        pay_error = str(error)
    public = {key: value for key, value in settings.items() if key not in ('roster_page', 'punches_page', 'country_profiles')}
    public['feed'] = ''
    cards = []
    combos = combo_notes(shifts, zone())
    actuals, punch_review = pay_actuals()
    flags = feature_flags(secure_sync_available=bool(secure_endpoint()))
    forecast = None
    if flags['forecast']:
        try:
            week, combined, forecast = forecast_week(shifts, actuals, settings, roster_state['overrides'],
                                                       zone(), datetime.now(timezone.utc))
            estimate = money_preview(workbook_path(), {week: combined}).get(week, {}) if any(combined['inputs']) else {}
            forecast.update(estimate=estimate.get('gross'), note=estimate.get('missing', ''))
        except ValueError as error:
            forecast = {'note': str(error)}
    display_shifts = {item['uid']: item for item in shifts}
    for uid, entry in actuals.items():
        if uid not in display_shifts:
            display_shifts[uid] = {**entry['shift'], 'retired': True}
    pending = roster_state.get('pending_breaks', {})
    for item in sorted(display_shifts.values(), key=lambda entry: entry['begin']):
        breaks, label = shift_breaks(item, settings, roster_state['overrides'])
        uid = item['uid']
        actual = actuals.get(uid)
        clock_source, break_source = source_labels(uid, actual)
        zone_at_store = store_zone(settings, item['location'])
        recorded = [{key: datetime.fromisoformat(interval[key]).astimezone(zone_at_store).isoformat()
                     for key in ('begin', 'end')} for interval in pending.get(uid, [])]
        cards.append({**item, 'clock_source': clock_source, 'break_source': break_source,
                      'pending_breaks': recorded,
                      'break_timer_active': (roster_state.get('break_timer') or {}).get('uid') == uid, **{k: datetime.fromisoformat(item[k]).astimezone(store_zone(settings, item['location'])).isoformat()
                                 for k in ('begin', 'end')},
                      'breaks': breaks, 'break_label': label, 'duration': duration(item),
                      'combo': combos.get(item['uid'], ''),
                      'worked': worked_card(actuals.get(item['uid'])),
                      'punch': item['uid'] in actuals and item['uid'] not in roster_state.get('worked', {})})
    closed = roster_state.get('closed_pay_weeks', {})
    amounts = money_preview(workbook_path(), weeks) | {week: row['amount'] for week, row in closed.items()}
    compared = {week: entry for week, entry in payslips.items() if week not in closed}
    compared.update({week: row['payslip'] for week, row in closed.items() if row['payslip'] is not None})
    reconciliation = {week: compare_payslip(amounts.get(week), entry) for week, entry in compared.items()}
    return dict(app='Shift Sync', features=flags, secure_sync=secure_status(), forecast=forecast, updates={**update_result, 'progress': update_progress, 'checking': update_job is not None, 'connected': bool(update_token),
                         'current': VERSION, 'home': RELEASES, 'channel': settings['update_channel']}, reconciliation=reconciliation, settings=public, feed_saved=bool(settings['feed']), connected=apple is not None,
                shifts=cards, weeks=weeks, pay_amounts=amounts, pay_error=pay_error, results=history['results'],
                successes=history['successes'], history=history['entries'], alerts=roster_state['alerts'],
                currency='NZD' if settings['country'] == 'NZ' else 'AUD',
                workbook=workbook_path().name, workbook_ready=workbook_path().is_file(),
                holidays=active_holidays(settings), holiday_years=covered_years(settings['jurisdiction']),
                holiday_regions=AREAS, jurisdictions={key: value for key, value in JURISDICTIONS.items()
                                                     if (key == 'NZ') == (settings['country'] == 'NZ')},
                closed_pay_weeks={week: row['saved'] for week, row in closed.items()},
                incomplete_punches={week: count for week, count in roster_state.get('incomplete_punches', {}).items() if count},
                punches=sum(len(entries) for entries in roster_state.get('punch_weeks', {}).values()),
                punch_review=[{**worked_card(entry), 'location': entry['shift']['location'], 'uid': entry['shift']['uid']} for entry in punch_review],
                holiday_refreshing=holiday_job is not None, myjob_sign_in=history.get('myjob_sign_in', False))


def shift_estimate(uid):
    actuals, _ = pay_actuals()
    item = next((item for item in shifts if item['uid'] == uid), None)
    if item is None and uid in actuals:
        item = actuals[uid]['shift']
    if item is None:
        raise ValueError('This shift is no longer available.')
    effective, breaks = worked_roster([item], {uid: actuals[uid]} if uid in actuals else {},
                                     roster_state['overrides'])
    weeks = pay_breakdown(effective, settings, breaks, zone(), set())
    amounts = money_preview(workbook_path(), weeks)
    if not amounts or any('wages' not in row for row in amounts.values()):
        return {'message': 'Save your workbook rates to estimate this shift.'}
    return {'wages': sum(row['wages'] for row in amounts.values())}


def set_worked(uid, payload, *, confirm_breaks=False):
    entries = dict(roster_state.get('worked', {}))
    item = next((item for item in shifts if item['uid'] == uid), None)
    if item is None:
        actuals, _ = pay_actuals()
        if uid in actuals:
            item = actuals[uid]['shift']
    if item is None:
        raise ValueError('This shift is no longer available.')
    if payload is None:
        entries.pop(uid, None)
    else:
        entries[uid] = worked_entry(item, payload, store_zone(settings, item['location']))
        if confirm_breaks:
            actuals, _ = pay_actuals()
            original = actuals.get(uid)
            baseline = original['shift'] if original else item
            if any(entries[uid]['shift'][key] != baseline[key] for key in ('begin', 'end')):
                raise ValueError('The shift times changed. Reopen Log breaks to review them.')
            entries[uid]['clock_source'] = source_labels(uid, original)[0]
    worked_roster(shifts, entries, roster_state['overrides'])
    updated = {**roster_state, 'worked': entries}
    if confirm_breaks:
        waiting = dict(roster_state.get('pending_breaks', {}))
        waiting.pop(uid, None)
        updated['pending_breaks'] = waiting
    save_roster(updated)


def set_breaks(uid, entries):
    item = next((item for item in shifts if item['uid'] == uid), None)
    if item is None:
        raise ValueError('This shift is no longer in your roster.')
    overrides = dict(roster_state['overrides'])
    if entries is None:
        overrides.pop(uid, None)
    else:
        overrides[uid] = validate_breaks(entries, duration(item))
    save_roster({**roster_state, 'overrides': overrides})


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, kind, code=200, **headers):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        for key, value in headers.items():
            self.send_header(key.replace('_', '-'), value)
        self.end_headers()
        self.wfile.write(body)

    def json(self, data, code=200):
        self.reply(json.dumps(data).encode(), 'application/json', code)

    def valid_host(self):
        return self.headers.get('Host') == f'127.0.0.1:{PORT}'

    def native_access(self):
        value = self.headers.get('X-ShiftSync-Native', '')
        return self.valid_host() and NATIVE_TOKEN and value.isascii() and hmac.compare_digest(value, NATIVE_TOKEN)

    def session_access(self):
        value = self.headers.get('X-ShiftSync-Session', '')
        return value.isascii() and hmac.compare_digest(value, SESSION_TOKEN)

    def do_GET(self):
        if not self.valid_host():
            self.json({'error': 'Open the app using its localhost address.'}, 403)
        elif self.path == '/':
            self.reply((ROOT / 'index.html').read_bytes(), 'text/html; charset=utf-8')
        elif self.path in ('/ui.js', '/today.js'):
            self.reply((ROOT / self.path[1:]).read_bytes(), 'text/javascript; charset=utf-8')
        elif self.path in ('/status', '/shifts.ics') and not self.session_access():
            self.json({'error': 'Open Shift Sync from the desktop app or the link printed at startup.'}, 403)
        elif self.path == '/health':
            self.json({'app': 'Shift Sync'})
        elif self.path == '/status':
            self.json(status())
        elif self.path == '/native/status' and self.native_access():
            self.json(dict(successes=history['successes'], results=history['results'],
                           interval=settings['interval'], feed=bool(settings['feed']),
                           roster_page=settings['roster_page'], punches_page=settings['punches_page'],
                           portal=settings['url'], alerts=settings['alerts'], break_timer=break_timer_status(),
                           workbook_path=str(workbook_path()),
                           myjob_sign_in=history.get('myjob_sign_in', False),
                           changes=[{'id': alert['id'], 'kind': alert['kind']}
                                    for alert in roster_state['alerts'] if not alert['read']]))
        elif self.path == '/shifts.ics':
            self.reply(calendar_data(shifts).to_ical(), 'text/calendar',
                       Content_Disposition='attachment; filename="work-shifts.ics"')
        else:
            self.json({'error': 'Unknown page.'}, 404)

    def do_POST(self):
        global update_download, update_stage, next_update_check
        global settings, apple, next_poll, next_holiday_check, stop_server, update_token, update_result
        native = self.path.startswith('/native/')
        if (not self.valid_host() or
                (native and not self.native_access()) or (not native and (self.headers.get('Origin') != ORIGIN or not self.session_access()))):
            self.json({'error': 'Open the app using its localhost address.'}, 403)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            limit = MAX_BYTES * 4 // 3 + 4096 if self.path == '/restore-backup' else LIMIT
            if not 0 < size <= limit:
                raise ValueError('The submitted data is missing or exceeds the size limit.')
            payload = json.loads(self.rfile.read(size))
            if self.path == '/secure-sync':
                result = secure_action(payload)
                self.json({'secure_sync': secure_status(), **result})
                return
            if self.path == '/export-backup':
                encrypted = seal(backup_payload(), payload.get('passphrase'))
                self.reply(encrypted, 'application/octet-stream',
                           Content_Disposition='attachment; filename="ShiftSync-backup.shiftbackup"')
                return
            if self.path == '/restore-backup':
                restore_backup(unseal(b64decode(payload['data'], validate=True), payload.get('passphrase')))
                self.json(status())
                return
            elif self.path == '/shift-estimate':
                self.json(shift_estimate(payload['uid']))
                return
            if self.path == '/native/update-stage':
                if update_stage is None:
                    raise ValueError('Download and verify an update first.')
                self.json({'stage': str(update_stage)})
                return
            if self.path == '/native/update-download':
                if not update_result.get('patch'):
                    raise ValueError('No incremental update is available for this version.')
                if update_job is None and update_download is None and update_stage is None:
                    set_update_progress({'phase': 'downloading', 'percent': 0})
                    update_download = update_worker.submit(download_update, DATA, update_result, set_update_progress)
                self.json({'ok': True})
                return
            if self.path == '/native/stop':
                stop_server = True
                self.json(dict(ok=True))
                return
            if self.path in ('/native/punches', '/desktop-punches'):
                run_destination('punches', lambda: save_punches(payload), raise_on_failure=True)
                if settings['excel']:
                    run_destination('excel', write_excel)
                self.json(status())
                return
            if self.path == '/native/break-timer':
                self.json(operate_break_timer(payload.get('action')))
                return
            if self.path == '/native/reminders':
                self.json(dict(reminders=claim_combo_reminders(), review=claim_work_review_reminder()))
                return
            if self.path == '/native/roster':
                def receive_roster():
                    message = save_myjob(payload['roster'])
                    save_roster_page(payload.get('url', ''))
                    return message

                before = len(roster_state['alerts'])
                first = roster_state['alerts'][0]['id'] if before else None
                run_destination('roster', receive_roster, raise_on_failure=True)
                update_outputs()
                alerts = roster_state['alerts']
                count = next((i for i, alert in enumerate(alerts) if alert['id'] == first), len(alerts))
                self.json(dict(changes=count if settings['alerts'] else 0))
                return
            if self.path == '/native/pull':
                pull(manual=True)
                self.json(dict(ok=True))
                return
            if self.path == '/native/roster-error':
                needed = sign_in_required(history.get('myjob_sign_in', False), payload.get('sign_in', False))
                last = history['entries'][0] if history['entries'] else {}
                if last.get('message') != session_message(needed) or history.get('myjob_sign_in') != needed:
                    history['myjob_sign_in'] = needed
                    record('roster', session_message(needed), False)
                self.json(dict(ok=True))
                return
            if self.path == '/settings':
                updated = settings | {k: v for k, v in payload.items() if k in DEFAULT and k not in (
                    'roster_page', 'punches_page', 'stores', 'tracker_file', 'country', 'country_profiles', 'update_channel')}
                name = updated['display_name']
                if not isinstance(name, str) or len(name.strip()) > 50 or any(ord(char) < 32 for char in name):
                    raise ValueError('Enter a name of up to 50 characters.')
                updated['display_name'] = name.strip()
                if not updated['feed'] and not payload.get('clear_feed'):
                    updated['feed'] = settings['feed']
                if not valid_portal(updated['url']):
                    raise ValueError('Enter an HTTPS MyJob page on the Australian or New Zealand McDonald’s portal.')
                if updated['feed'] and not https_url(updated['feed']):
                    raise ValueError('Use an HTTPS or webcal shift feed URL.')
                ZoneInfo(updated['zone'])
                custom_holidays(updated['holiday'])
                code = updated['jurisdiction']
                if (code == 'NZ') != (updated['country'] == 'NZ') or updated['nz_observation'] not in ('actual', 'observed'):
                    raise ValueError('Choose a holiday region and observance for the selected country.')
                areas = updated['holiday_areas']
                if code not in JURISDICTIONS or not isinstance(areas, list) or any(area not in AREAS[code] for area in areas):
                    raise ValueError('Choose a valid state or territory and its local holiday areas.')
                if not 5 <= updated['interval'] <= 1440:
                    raise ValueError('The sync interval must be between 5 and 1,440 minutes.')
                if type(updated['meal_minutes']) is not int or not 30 <= updated['meal_minutes'] <= 60:
                    raise ValueError('Default meal breaks must be between 30 and 60 minutes.')
                if updated['long_shift'] not in ('two_rests', 'two_meals'):
                    raise ValueError('Select a break pattern for shifts of 9 hours or more.')
                if type(updated['combo_lead']) is not int or not 5 <= updated['combo_lead'] <= 240:
                    raise ValueError('Set the combo reminder 5 to 240 minutes before the shift.')
                if updated['holiday_refresh'] and not settings['holiday_refresh']:
                    next_holiday_check = 0
                save_synced(state_path, updated)
                settings = updated
                next_poll = time.monotonic() + updated['interval'] * 60
            elif self.path == '/desktop-roster':
                run_destination('roster', lambda: save_myjob(payload['roster']), raise_on_failure=True)
                save_roster_page(payload.get('url', ''))
                update_outputs()
            elif self.path == '/pull':
                pull(manual=True)
            elif self.path == '/import':
                run_destination('roster', lambda: import_roster(payload['data']), raise_on_failure=True)
                update_outputs()
            elif self.path == '/sync-preview':
                destination = payload.get('destination')
                operation = {'calendar': push_calendar, 'excel': write_excel}.get(destination)
                if operation is None:
                    raise ValueError('Choose Calendar or Excel.')
                self.json({'plan': operation(preview=True)})
                return
            elif self.path == '/excel':
                run_destination('excel', lambda: write_excel(expected=payload.get('plan')), raise_on_failure=True)
            elif self.path == '/apple':
                email = payload.get('email', '').strip()
                password = payload.get('password', '').strip()
                if not email or not password:
                    raise ValueError('Enter your Apple Account email and an app-specific password.')
                credentials = (email, password)
                push_calendar(credentials, check_only=True)
                try:
                    write_private(apple_path, credentials)
                except Exception:
                    raise ValueError('iCloud signed in, but Windows could not save the connection. Check that Shift Sync can write to its local data folder, then try again.') from None
                apple = credentials
            elif self.path == '/forget-apple':
                apple_path.unlink(missing_ok=True)
                apple = None
            elif self.path == '/calendar':
                run_destination('calendar', lambda: push_calendar(expected=payload.get('plan')), raise_on_failure=True)
            elif self.path == '/store':
                save_store(payload['name'], payload.get('profile'))
            elif self.path == '/close-pay-week':
                close_pay_week(payload['week'])
            elif self.path == '/resolve-punch':
                resolve_punch(payload)
            elif self.path == '/unrostered':
                record_unrostered(payload)
            elif self.path == '/payslip':
                save_payslip(payload['week'], payload.get('actual'))
            elif self.path == '/worked':
                set_worked(payload['uid'], payload.get('actual'), confirm_breaks=payload.get('confirm_breaks') is True)
            elif self.path == '/breaks':
                set_breaks(payload['uid'], payload['entries'])
            elif self.path == '/read-alerts':
                save_roster({**roster_state, 'alerts': [{**alert, 'read': True}
                                                       for alert in roster_state['alerts']]})
            elif self.path == '/roster-error':
                record('roster', 'The MyJob window could not refresh. Check your sign-in and open My Roster.', False)
            elif self.path == '/setup-workbook':
                setup_workbook(payload.get('choice'))
            elif self.path == '/country':
                switch_country(payload.get('country'))
            elif self.path == '/update-channel':
                channel = payload.get('channel')
                if channel not in CHANNELS:
                    raise ValueError('Choose Regular or Beta.')
                if channel != settings['update_channel']:
                    if update_download is not None or update_stage is not None:
                        raise ValueError('Close Shift Sync to discard the downloaded update before switching channels.')
                    updated = settings | {'update_channel': channel}
                    save_synced(state_path, updated)
                    settings = updated
                    update_result = {}
                    set_update_progress({})
                    next_update_check = 0
                    start_update_check()
            elif self.path == '/check-updates':
                start_update_check()
            elif self.path == '/update-token':
                token = payload.get('token', '').strip()
                if token and (len(token) > 255 or not token.startswith('github_pat_') or not token.isascii() or any(c.isspace() for c in token)):
                    raise ValueError('Use a fine-grained GitHub token with Contents: read for ShiftSync.')
                if token:
                    write_private(update_token_path, token)
                else:
                    update_token_path.unlink(missing_ok=True)
                update_token = token
                update_result = {}
                start_update_check()
            elif self.path == '/refresh-holidays':
                start_holiday_refresh()
            else:
                raise ValueError('Unknown action.')
            self.json(status())
        except Exception as error:
            message = str(error) if isinstance(error, ValueError) else 'The action failed. Check the source, connection or application and retry.'
            self.json({'error': message}, 400)

    def log_message(self, *_):
        pass


if __name__ == '__main__':
    try:
        server = HTTPServer(('127.0.0.1', PORT), Handler)
    except OSError:
        with urlopen(f'{ORIGIN}/health', timeout=2) as response:
            existing = json.load(response)
        if existing.get('app') != 'Shift Sync' and (existing.get('workbook') != BOOK.name or 'feed_saved' not in existing):
            raise RuntimeError(f'Port {PORT} is in use by another app.')
        if '--desktop' in os.sys.argv:
            print('Shift Sync is already running. Use its existing window or close it before relaunching.')
        raise SystemExit(0)
    server.timeout = 2
    if not NATIVE_TOKEN:
        print(f'Shift Sync is running at {ORIGIN}/#session={SESSION_TOKEN}. Keep this window open.', flush=True)
    desktop = None
    if '--desktop' in os.sys.argv:
        desktop = subprocess.Popen([str(DATA / 'desktop' / 'ShiftSyncDesktop.exe')],
                                   env=os.environ | {'SHIFTSYNC_SESSION_TOKEN': SESSION_TOKEN})
    last_holiday_success = history['successes'].get('holidays')
    if last_holiday_success:
        elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(last_holiday_success)).total_seconds()
        next_holiday_check = time.monotonic() + max(0, 86400 - elapsed)
    while not stop_server and (desktop is None or desktop.poll() is None):
        server.handle_request()
        if settings['holiday_refresh'] and time.monotonic() >= next_holiday_check:
            start_holiday_refresh()
        finish_holiday_refresh()
        if time.monotonic() >= next_update_check:
            start_update_check()
        finish_update_check()
        finish_update_download()
        if secure_connection and time.monotonic() >= secure_next_check and not (secure_conflict or secure_account_required or secure_account_job):
            try:
                start_secure_check()
            except ValueError:
                secure_next_check = time.monotonic() + 300
        finish_secure_check()
        finish_secure_account()
        if settings['feed'] and time.monotonic() >= next_poll:
            try:
                pull()
            except OSError:
                print('Could not save scheduled sync results to disk.', flush=True)
    server.server_close()






