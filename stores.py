from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from public_holidays import AREAS, JURISDICTIONS


def store_key(name):
    return ' '.join(name.split()).casefold()


def store_profile(settings, name):
    return settings.get('stores', {}).get(store_key(name), {})


def store_zone(settings, name, fallback=None):
    profile = store_profile(settings, name)
    return ZoneInfo(profile['zone']) if profile.get('zone') else fallback or ZoneInfo(settings['zone'])


def validate_store(name, payload):
    if not isinstance(name, str) or not store_key(name) or len(name) > 240:
        raise ValueError('Enter the store name exactly as it appears on your roster.')
    if not isinstance(payload, dict):
        raise ValueError('The store profile is invalid.')
    address = payload.get('address', '')
    code = payload.get('jurisdiction', '')
    zone = payload.get('zone', '')
    areas = payload.get('holiday_areas', [])
    if not isinstance(address, str) or len(address) > 300:
        raise ValueError('Enter a store address of up to 300 characters.')
    if not isinstance(code, str) or (code and code not in JURISDICTIONS):
        raise ValueError('Choose a valid work state or territory.')
    if not isinstance(areas, list) or any(area not in AREAS.get(code, []) for area in areas):
        raise ValueError('Choose local areas for the selected state or territory.')
    if not isinstance(zone, str) or len(zone) > 80:
        raise ValueError('Enter an IANA time zone such as Australia/Adelaide.')
    if zone:
        try:
            ZoneInfo(zone)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError('Enter an IANA time zone such as Australia/Adelaide.') from None
    return {'name': name.strip(), 'address': address.strip(), 'jurisdiction': code,
            'zone': zone or (JURISDICTIONS[code][1] if code else ''), 'holiday_areas': list(dict.fromkeys(areas))}


def store_holiday_settings(settings, name):
    profile = store_profile(settings, name)
    if not profile.get('jurisdiction'):
        return settings
    return {**settings, 'jurisdiction': profile['jurisdiction'],
            'holiday_areas': profile['holiday_areas'], 'holiday': ''}
