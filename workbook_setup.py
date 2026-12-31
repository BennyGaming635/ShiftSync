from pathlib import Path


FILENAME = 'Shift Sync Weekly Pay.xlsx'


def tracker_path(default, choice):
    if not choice:
        return default
    name = Path(choice)
    if name.name != choice or name.suffix.lower() != '.xlsx':
        return default
    return default.parent / name


def create_tracker(directory, template, stem='Shift Sync Weekly Pay'):
    directory.mkdir(parents=True, exist_ok=True)
    content = template.read_bytes()
    for index in range(1, 1000):
        name = f'{stem}.xlsx' if index == 1 else f'{stem} ({index}).xlsx'
        target = directory / name
        try:
            with target.open('xb') as file:
                try:
                    file.write(content)
                except OSError:
                    file.close()
                    target.unlink(missing_ok=True)
                    raise
        except FileExistsError:
            continue
        return target
    raise ValueError('Too many Shift Sync trackers already exist in Downloads.')
