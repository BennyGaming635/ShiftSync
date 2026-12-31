from datetime import datetime
import re
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from lxml import etree, html

from public_holidays import FAIR_WORK, JURISDICTIONS


FAIR_WORK_HOST = 'www.fairwork.gov.au'
HEADINGS = {JURISDICTIONS[code][0]: code for code in FAIR_WORK}
REGIONAL = {
    'NSW': ('www.nsw.gov.au', '/about-nsw/public-holidays/local-public-holidays'),
    'QLD': ('www.qld.gov.au', '/recreation/travel/holidays/show'),
}
NSW_AREAS = {
    'Walcha Cup': 'Walcha', 'Kangaroo Valley Show': 'Kangaroo Valley', 'Albury Gold Cup': 'Albury',
    'Maclean Show': 'Iluka, Maclean and Yamba', 'Yeoval Show': 'Designated Yeoval area',
    'Nyngan Show': 'Bogan', 'Coonamble Show': 'Coonamble', 'Scone Cup': 'Designated Upper Hunter localities',
    'Ramornie Race Day': 'Designated Grafton area', 'Grafton Cup': 'Designated Grafton area',
    'Trundle Show': 'Designated Trundle area', 'Peak Hill Show': 'Designated Peak Hill area',
    'Parkes Show': 'Designated Parkes area', 'West Wyalong Show': 'Bland',
    'Muswellbrook Mayors Cup Race Day': 'Muswellbrook', 'Jacaranda Festival': 'Designated Grafton area',
}
DATED = re.compile(r'\d{1,2}\s+[A-Za-z]+\s+20\d{2}')
CLOCK = re.compile(r'midday|midnight|\d{1,2}(?:(?::|\.)\d{2})?\s*[ap]m', re.IGNORECASE)


def read_fair_work(document, year):
    page = html.fromstring(document.decode('utf-8-sig'))
    rows_by_state = {}
    for header in page.xpath('//h2'):
        code = HEADINGS.get(' '.join(header.text_content().split()))
        if not code:
            continue
        listing = header.getnext()
        if listing is None or listing.tag != 'ul':
            raise ValueError('Fair Work changed the format of its holiday list.')
        rows = []
        for line in listing.xpath('./li'):
            label = ' '.join(line.text_content().split())
            if label.startswith('Subject to AFL schedule'):
                continue
            match = re.fullmatch(r'\w+ (\d{1,2} \w+): (.+)', label)
            if not match:
                raise ValueError('A published holiday date could not be read.')
            day, name = match.groups()
            name = name.rstrip('*')
            if code == 'QLD' and name.startswith('Royal Queensland Show'):
                continue
            if code == 'TAS' and name.startswith(('Royal Hobart', 'Recreation Day', 'Easter Tuesday')):
                continue
            timing = re.search(r'\s+\(from (\d+)\s*pm to midnight\)$', name, re.IGNORECASE)
            if timing:
                start = (int(timing[1]) + 12) * 60
                name = name[:timing.start()]
            else:
                start = 0
                # Unknown qualifiers must not turn a local or part-day event into a full-day holiday.
                if 'some regional areas' in name and code in ('VIC', 'WA'):
                    name = name.split(' (', 1)[0]
                elif any(word in name.casefold() for word in ('only', 'midnight', 'part-day', 'region')):
                    raise ValueError('A published holiday needs its hours or locality reviewed.')
            if not 0 <= start < 1440:
                raise ValueError('A published holiday has invalid hours.')
            day = datetime.strptime(f'{day} {year}', '%d %B %Y').date().isoformat()
            rows.append(dict(jurisdiction=code, date=day, name=name, start=start, end=1440))
        if code in rows_by_state or len(rows) < 9 or len({(r['date'], r['name']) for r in rows}) != len(rows):
            raise ValueError('The official holiday list appears incomplete.')
        rows_by_state[code] = rows
    if rows_by_state.keys() != FAIR_WORK:
        raise ValueError('The official holiday list does not cover all eight jurisdictions.')
    return [row for rows in rows_by_state.values() for row in rows]


def clock_minutes(label):
    if label.casefold() in ('midday', 'midnight'):
        return 720 if label.casefold() == 'midday' else 1440
    hour, minute, meridian = re.fullmatch(r'(\d{1,2})(?:[:.](\d{2}))?\s*([ap])m', label.lower()).groups()
    return (int(hour) % 12 + 12 * (meridian == 'p')) * 60 + int(minute or 0)


def read_regional(document, code, years):
    page = html.fromstring(document.decode('utf-8-sig'))
    updates = {}
    for table in page.xpath('//table'):
        lines = [[' '.join(cell.text_content().split()) for cell in row.xpath('./th|./td')]
                 for row in table.xpath('.//tr')]
        if len(lines) < 2 or len(lines[0]) != 3 or len(lines[1]) != 3:
            continue
        header = lines[0]
        if header[1].casefold() != ('locality' if code == 'NSW' else 'district'):
            continue
        match = DATED.search(lines[1][0])
        if not match:
            continue
        year = datetime.strptime(match[0], '%d %B %Y').year
        if year not in years:
            continue
        rows = []
        for timing, area, name in lines[1:]:
            match = DATED.search(timing)
            if not match or not area or not name:
                raise ValueError('A regional holiday declaration is incomplete.')
            day = datetime.strptime(match[0], '%d %B %Y').date()
            if day.year != year:
                raise ValueError('A regional holiday did not match its published year.')
            clocks = CLOCK.findall(timing)
            if code == 'NSW' and not clocks and 'full-day' not in timing.lower():
                raise ValueError('A regional holiday has unverified hours.')
            start = clock_minutes(clocks[0]) if clocks else 0
            end = clock_minutes(clocks[1]) if len(clocks) == 2 else 1440
            if len(clocks) > 2 or not 0 <= start < end <= 1440:
                raise ValueError('A regional holiday has invalid hours.')
            rows.append(dict(jurisdiction=code, date=day.isoformat(), name=name, start=start, end=end,
                             area=NSW_AREAS.get(name, area) if code == 'NSW' else area))
        updates[f'{code}-{year}'] = rows
    return updates


def download(host, path):
    request = Request('https://' + host + path, headers={'User-Agent': 'ShiftSync/1.1'})
    with urlopen(request, timeout=10) as response:
        target = urlparse(response.geturl())
        if target.scheme != 'https' or target.hostname != host or target.path.rstrip('/') != path:
            raise ValueError('An official calendar redirected unexpectedly.')
        page = response.read(2_000_001)
        if len(page) > 2_000_000:
            raise ValueError('Official holiday page exceeds the size limit.')
    return page


def fetch_published_years(years):
    found, unavailable = {}, []
    for year in years:
        path = f'/employment-conditions/public-holidays/{year}-public-holidays'
        try:
            found[str(year)] = read_fair_work(download(FAIR_WORK_HOST, path), year)
        except (OSError, ValueError, etree.LxmlError):
            unavailable.append(year)
    for code, (host, path) in REGIONAL.items():
        try:
            found.update(read_regional(download(host, path), code, years))
        except (OSError, ValueError, etree.LxmlError):
            unavailable.append(f'{code} local dates')
    return found, unavailable
