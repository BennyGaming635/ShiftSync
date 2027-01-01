from contextlib import nullcontext
from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch

from icalendar import Calendar, Event

import app


def shift(uid, begin="09:00", end="12:00"):
    return dict(uid=uid, title="Work shift", location="Example store",
                begin=f"2027-01-04T{begin}:00+00:00", end=f"2027-01-04T{end}:00+00:00")


def calendar_event(item, *, tagged=True, shift_id=None):
    component = Event()
    component.add("uid", item["uid"])
    component.add("summary", item["title"])
    component.add("dtstart", datetime.fromisoformat(item["begin"]))
    component.add("dtend", datetime.fromisoformat(item["end"]))
    if tagged:
        component.add("description", "Roster notes\n  Synced by ShiftSync  ")
    if shift_id:
        component.add("url", f"shiftsync://shift?id={shift_id}")
    return Mock(icalendar_component=component)


class CalendarCollisionTests(TestCase):
    def sync(self, shifts, events, *, preview=False, cancelled=None):
        calendar = Mock()
        calendar.events.return_value = events
        with patch("icloud.icloud_calendar", return_value=nullcontext(calendar)), patch.multiple(
            app, shifts=shifts, roster_state={"owner": "test-owner", "cancelled": cancelled or {}},
            settings={"name": "Work", "zone": "Australia/Adelaide", "stores": {}},
        ):
            return calendar, app.push_calendar({"email": "test@example.com"}, preview=preview)

    def test_skips_overlapping_legacy_shift_but_allows_adjacent_and_untagged_events(self):
        tagged = calendar_event(shift("legacy", "08:00", "10:00"))
        untagged = calendar_event(shift("personal", "10:00", "12:00"), tagged=False)
        roster = [shift("overlap"), shift("adjacent", "10:00", "12:00")]
        calendar, preview = self.sync(roster, [tagged, untagged], preview=True)
        self.assertEqual([row["action"] for row in preview], ["Skip", "Add"])
        self.assertIn("Overlaps", preview[0]["detail"])
        calendar.save_event.assert_not_called()

    def test_updates_mac_event_using_shared_id_and_preserves_its_caldav_uid(self):
        existing = calendar_event(shift("apple-generated"), shift_id="roster-shift")
        calendar, result = self.sync([shift("roster-shift", "09:00", "13:00")], [existing])
        existing.save.assert_called_once_with(no_create=True)
        written = Calendar.from_ical(existing.data).walk("VEVENT")[0]
        self.assertEqual(str(written["UID"]), "apple-generated")
        self.assertEqual(str(written["URL"]), "shiftsync://shift?id=roster-shift")
        self.assertIn("1 updated", result)
        calendar.save_event.assert_not_called()

    def test_blocks_move_into_other_tagged_shift(self):
        changing = calendar_event(shift("changing", "06:00", "08:00"))
        blocker = calendar_event(shift("blocker", "10:00", "13:00"))
        calendar, result = self.sync([shift("changing")], [changing, blocker])
        changing.save.assert_not_called()
        calendar.save_event.assert_not_called()
        self.assertIn("1 skipped", result)

    def test_never_deletes_untagged_legacy_event(self):
        item = shift("matching-id")
        untagged = calendar_event(item, tagged=False)
        self.sync([], [untagged], cancelled={item["uid"]: item})
        untagged.delete.assert_not_called()

    def test_detects_overlaps_within_a_single_sync(self):
        _, preview = self.sync([shift("first"), shift("second")], [], preview=True)
        self.assertEqual([row["action"] for row in preview], ["Add", "Skip"])
