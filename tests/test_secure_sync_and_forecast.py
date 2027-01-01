from datetime import datetime, timedelta, timezone
from unittest import TestCase
from zoneinfo import ZoneInfo

from forecast import forecast_week
from secure_reconcile import reconcile
from secure_transport import RevisionConflict, Snapshot, UNCHANGED
from secure_vault import fingerprint, material, new_recovery_key, open_snapshot, seal_snapshot


class ForecastTests(TestCase):
    def test_prefers_actual_shifts_and_reflects_roster_cancellation(self):
        zone = ZoneInfo('Australia/Adelaide')
        now = datetime(2026, 12, 30, 12, tzinfo=zone)
        settings = {'zone':'Australia/Adelaide','jurisdiction':'SA','long_shift':'two_rests','meal_minutes':30}

        def shift(uid, day, start, end):
            def wall(hour):
                return now.replace(day=day,hour=hour).astimezone(timezone.utc).isoformat()
            return {'uid':uid,'begin':wall(start),'end':wall(end),'location':'Fixture Store'}

        roster = [shift('done', 29, 14, 18), shift('future', 31, 10, 13), shift('unknown', 28, 10, 12)]
        actual = {'done': {'shift':shift('done',29,14,17),'breaks':[]}}
        _, _, result = forecast_week(roster, actual, settings, {}, zone, now)
        self.assertEqual(result, dict(worked_minutes=180, scheduled_minutes=180, unconfirmed_shifts=1))
        _, _, cancelled = forecast_week([roster[0], roster[2]], actual, settings, {}, zone, now)
        self.assertEqual(cancelled['scheduled_minutes'], 0)


class SecureSyncTests(TestCase):
    def test_ciphertext_rejects_wrong_key_and_tampering(self):
        encryption, access = material(new_recovery_key())
        other, _ = material(new_recovery_key())
        data = {'format': 1, 'name': 'test-person'}
        snapshot = seal_snapshot(data,encryption)
        self.assertNotIn(b'test-person',snapshot)
        self.assertEqual(open_snapshot(snapshot,encryption),data)
        self.assertEqual(len(access),43)
        with self.assertRaises(ValueError):
            open_snapshot(snapshot,other)
        with self.assertRaises(ValueError):
            open_snapshot(snapshot[:-1]+bytes([snapshot[-1]^1]),encryption)

    def test_two_devices_conflict_without_overwriting(self):
        original = {'format':1,'content':'original'}
        local = {'format':1,'content':'local'}
        online = {'format':1,'content':'online'}
        baseline = {'baseline':fingerprint(original),'revision':'"v1"'}

        class Vault:
            def __init__(self, value):
                self.value = value
                self.writes = 0
            def fetch(self, revision):
                return self.value
            def upload(self, payload, revision):
                self.writes += 1
                return '"v3"'

        vault = Vault(Snapshot('"v2"',online))
        self.assertIn('conflict',reconcile(vault,baseline,local))
        self.assertEqual(vault.writes,0)
        self.assertEqual(reconcile(vault,baseline,original)['incoming'],online)
        vault.value = UNCHANGED
        self.assertEqual(reconcile(vault,baseline,local)['revision'],'"v3"')
        self.assertEqual(vault.writes,1)

    def test_write_conflict_stops_reconciliation(self):
        class Vault:
            def fetch(self, revision):
                return UNCHANGED
            def upload(self, payload, revision):
                raise RevisionConflict('online changed')
        self.assertEqual(reconcile(Vault(), {'baseline':'previous','revision':'"v1"'}, {'format':1}),
                         {'conflict':'online changed'})
