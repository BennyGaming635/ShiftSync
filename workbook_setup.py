from pathlib import Path


FILENAME = 'Shift Sync Weekly Pay.xlsx'


def tracker_path(default, choice):
    if not choice:
        return default
    name = Path(choice)
    if name.name != choice or name.suffix.lower() != '.xlsx':
        return default
    return default.parent / name
