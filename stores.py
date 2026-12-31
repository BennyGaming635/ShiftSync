from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from public_holidays import AREAS, JURISDICTIONS


def store_key(name):
    return ' '.join(name.split()).casefold()


def store_profile(settings, name):
    return settings.get('stores', {}).get(store_key(name), {})


def store_zone(settings, name, fallback=None):
    profile = store_profile(settings, name)
    return ZoneInfo(profile['zone']) if profile.get('zone') else fallback or ZoneInfo(settings['zone'])
