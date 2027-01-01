"""This week's worked hours and expected hours from the saved roster."""

from datetime import datetime, timedelta

from roster_state import pay_breakdown


def forecast_week(shifts, actuals, settings, overrides, zone, now):
    today = now.astimezone(zone).date()
    week_start = today - timedelta(days=today.weekday())
    week = week_start.isoformat()
    worked = [entry['shift'] for entry in actuals.values()
              if datetime.fromisoformat(entry['shift']['end']) <= now]
    remaining = [shift for shift in shifts if shift['uid'] not in actuals
                 and datetime.fromisoformat(shift['end']) > now]
    breaks = overrides | {uid: entry['breaks'] for uid, entry in actuals.items()}
    earned = pay_breakdown(worked, settings, breaks, zone, {week})[week]
    scheduled = pay_breakdown(remaining, settings, breaks, zone, {week})[week]
    combined = {'inputs': [a + b for a, b in zip(earned['inputs'], scheduled['inputs'])]}
    missing = sum(week_start <= datetime.fromisoformat(shift['begin']).astimezone(zone).date()
                  <= week_start + timedelta(days=6) and datetime.fromisoformat(shift['end']) <= now
                  and shift['uid'] not in actuals for shift in shifts)
    return week, combined, {'worked_minutes': sum(earned['inputs'][:6]),
                            'scheduled_minutes': sum(scheduled['inputs'][:6]),
                            'unconfirmed_shifts': missing}
