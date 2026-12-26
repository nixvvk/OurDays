"""Build album/locales/places.json.gz, the offline gazetteer that names trips by city, island or region.

Source: GeoNames (https://www.geonames.org), CC BY 4.0. Download into an empty folder, from
https://download.geonames.org/export/dump/: cities15000.zip, admin1CodesASCII.txt and alternateNamesV2.zip.
Then run:  python3 -I scripts/build-places.py <that folder>
Or re-apply the curated spelling overrides to the shipped gazetteer:
           python3 -I scripts/build-places.py --patch

Only names and coordinates of public places go into the file: cities with at least 15 000 people, their
first-level regions, and a short hand-made list of large islands that share a region with other islands.
Ukrainian names come from GeoNames alternate names tagged "uk", plus a small curated override list following
current Ukrainian orthography (2019 rules) and official Ukrainian romanisation (KMU Resolution No. 55).
The output is deterministic.
"""
import csv, gzip, io, json, re, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'album' / 'locales' / 'places.json.gz'
# Large islands that share a first-level region with other islands, so the region alone would not name them.
# Boxes are approximate: [south, west, north, east] in degrees. A trip is named after an island only when every
# located photo is inside the box and the nearest gazetteer city is in the island's country.
ISLANDS = [
    ('ES', 'Mallorca', 'Мальорка', [39.25, 2.30, 39.97, 3.48]),
    ('ES', 'Menorca', 'Менорка', [39.79, 3.79, 40.10, 4.33]),
    ('ES', 'Ibiza', 'Ібіца', [38.82, 1.15, 39.12, 1.65]),
    ('ES', 'Formentera', 'Форментера', [38.64, 1.36, 38.75, 1.59]),
    ('ES', 'Tenerife', 'Тенерифе', [27.99, -16.93, 28.60, -16.11]),
    ('ES', 'Gran Canaria', 'Гран-Канарія', [27.73, -15.84, 28.19, -15.35]),
    ('ES', 'Lanzarote', 'Лансароте', [28.83, -13.88, 29.25, -13.40]),
    ('ES', 'Fuerteventura', 'Фуертевентура', [28.04, -14.53, 28.76, -13.82]),
    ('ES', 'La Palma', 'Ла-Пальма', [28.45, -18.01, 28.86, -17.71]),
    ('GR', 'Rhodes', 'Родос', [35.87, 27.68, 36.47, 28.25]),
    ('GR', 'Kos', 'Кос', [36.67, 26.95, 36.91, 27.37]),
    ('GR', 'Corfu', 'Корфу', [39.36, 19.63, 39.83, 20.13]),
    ('GR', 'Santorini', 'Санторіні', [36.33, 25.33, 36.48, 25.49]),
    ('GR', 'Zakynthos', 'Закінф', [37.64, 20.61, 37.95, 21.00]),
    ('GR', 'Mykonos', 'Міконос', [37.40, 25.30, 37.50, 25.47]),
    ('GR', 'Naxos', 'Наксос', [36.95, 25.35, 37.20, 25.60]),
    ('GR', 'Paros', 'Парос', [36.98, 25.08, 37.15, 25.28]),
    ('GR', 'Lesbos', 'Лесбос', [38.95, 25.83, 39.40, 26.62]),
    ('GR', 'Samos', 'Самос', [37.63, 26.55, 37.82, 27.08]),
    ('GR', 'Chios', 'Хіос', [38.15, 25.83, 38.62, 26.17]),
    ('US', 'Oahu', 'Оаху', [21.25, -158.29, 21.72, -157.64]),
    ('US', 'Maui', 'Мауї', [20.57, -156.70, 21.04, -155.97]),
    ('US', 'Kauai', 'Кауаї', [21.86, -159.80, 22.24, -159.28]),
    ('US', 'Hawaii Island', 'Гаваї (острів)', [18.90, -156.07, 20.28, -154.80]),
    ('TH', 'Ko Samui', 'Самуї', [9.40, 99.90, 9.60, 100.10]),
]

# Official Ukrainian romanisation (KMU Resolution No. 55) for Ukrainian cities where GeoNames uses older forms.
CITY_EN_OVERRIDES = {
    ('UA', 'Zaporizhzhya'): 'Zaporizhzhia',
    ('UA', 'Mykolayiv'): 'Mykolaiv',
    ('UA', 'Vinnytsya'): 'Vinnytsia',
    ('UA', 'Kryvyy Rih'): 'Kryvyi Rih',
    ('UA', 'Makiyivka'): 'Makiivka',
    ('UA', 'Kamyanske'): 'Kamianske',
    ('UA', 'Kamyanets-Podilskyi'): 'Kamianets-Podilskyi',
    ('UA', 'Yevpatoriya'): 'Yevpatoriia',
    ('UA', 'Berdyansk'): 'Berdiansk',
    ('UA', 'Yenakiyeve'): 'Yenakiieve',
    ('UA', 'Oleksandriya'): 'Oleksandriia',
    ('UA', 'Izmayil'): 'Izmail',
    ('UA', 'Feodosiya'): 'Feodosiia',
    ('UA', 'Kostyantynivka'): 'Kostiantynivka',
    ('UA', 'Chornomors’k'): 'Chornomorsk',
    ('UA', 'Zvyahel'): 'Zviahel',
    ('UA', 'Izyum'): 'Izium',
    ('UA', 'Dzhankoy'): 'Dzhankoi',
    ('UA', 'Mohyliv-Podilskyy'): 'Mohyliv-Podilskyi',
    ('UA', "Novoyavorivs'k"): 'Novoiavorivsk',
}

# Curated Ukrainian names (2019 orthography) keyed by (country_code, English_name) so same-name cities in
# different countries keep distinct spellings (e.g. PT Lagos -> Лагуш vs NG Lagos -> Лагос).
CITY_UK_OVERRIDES = {
    # Capitals, major European & Mediterranean cities missing or misspelled in GeoNames "uk"
    ('BE', 'Brussels'): 'Брюссель',
    ('CH', 'Geneva'): 'Женева',
    ('CZ', 'Ostrava'): 'Острава',
    ('DE', 'Frankfurt am Main'): 'Франкфурт-на-Майні',
    ('DE', 'Freiburg'): 'Фрайбург',
    ('DE', 'Halle (Saale)'): 'Галле',
    ('DE', 'Potsdam'): 'Потсдам',
    ('DK', 'Århus'): 'Орхус',
    ('EG', 'Giza'): 'Гіза',
    ('EG', 'Port Said'): 'Порт-Саїд',
    ('ES', 'Donostia / San Sebastián'): 'Сан-Себастьян',
    ('ES', 'Gasteiz / Vitoria'): 'Віторія-Гастейс',
    ('ES', 'Las Palmas de Gran Canaria'): 'Лас-Пальмас-де-Гран-Канарія',
    ('ES', 'Murcia'): 'Мурсія',
    ('ES', 'Palma'): 'Пальма',
    ('FI', 'Espoo'): 'Еспоо',
    ('FR', 'Nantes'): 'Нант',
    ('GB', 'Kingston upon Hull'): 'Кінгстон-апон-Галл',
    ('GB', 'Luton'): 'Лутон',
    ('GB', 'Nottingham'): 'Ноттінгем',
    ('GB', 'Reading'): 'Редінг',
    ('GR', 'Chaniá'): 'Ханья',
    ('GR', 'Pátra'): 'Патри',
    ('HU', 'Szeged'): 'Сегед',
    ('IT', 'Bologna'): 'Болонья',
    ('IT', 'Brescia'): 'Брешія',
    ('IT', 'Catania'): 'Катанія',
    ('IT', 'Genoa'): 'Генуя',
    ('IT', 'Livorno'): 'Ліворно',
    ('IT', 'Messina'): 'Мессіна',
    ('IT', 'Modena'): 'Модена',
    ('IT', 'Padua'): 'Падуя',
    ('IT', 'Palermo'): 'Палермо',
    ('IT', 'Parma'): 'Парма',
    ('IT', 'Verona'): 'Верона',
    ('JP', 'Yokohama'): 'Йокогама',
    ('LT', 'Klaipėda'): 'Клайпеда',
    ('MA', 'Marrakesh'): 'Марракеш',
    ('MD', 'Chisinau'): 'Кишинів',
    ('NL', 'The Hague'): 'Гаага',
    ('NO', 'Stavanger'): 'Ставангер',
    ('PT', 'Aveiro'): 'Авейру',
    ('PT', 'Braga'): 'Брага',
    ('PT', 'Coimbra'): 'Коїмбра',
    ('PT', 'Faro'): 'Фару',
    ('PT', 'Lagos'): 'Лагуш',
    ('PT', 'Leiria'): 'Лейрія',
    ('PT', 'Lisbon'): 'Лісабон',
    ('PT', 'Viseu'): 'Візеу',
    ('PT', 'Évora'): 'Евора',
    ('RO', 'Braşov'): 'Брашов',
    ('RO', 'Timişoara'): 'Тімішоара',
    ('RS', 'Belgrade'): 'Белград',
    ('RS', 'Niš'): 'Ниш',
    ('SE', 'Malmö'): 'Мальме',
    ('TR', 'İzmir'): 'Ізмір',
    ('US', 'Paris'): 'Перис',
    # Ukrainian cities missing, outdated, or corrupted in GeoNames "uk"
    ('UA', 'Alchevsk'): 'Алчевськ',
    ('UA', 'Chystyakove'): 'Чистякове',
    ('UA', 'Dovzhansk'): 'Довжанськ',
    ('UA', 'Khrustalnyi'): 'Хрустальний',
    ('UA', 'Kovel'): 'Ковель',
    ('UA', 'Lutsk'): 'Луцьк',
    ('UA', 'Novovolynsk'): 'Нововолинськ',
    ('UA', 'Pokrovsk'): 'Покровськ',
    ('UA', 'Sheptytskyi'): 'Шептицький',
    ('UA', 'Siverskodonetsk'): 'Сіверськодонецьк',
}

# Ukrainian oblasts where GeoNames tagged a Latin string as "uk" or capitalised "Область".
REGION_UK_OVERRIDES = {
    'UA.02': 'Чернігівська область',
    'UA.05': 'Донецька область',
    'UA.07': 'Харківська область',
    'UA.14': 'Луганська область',
    'UA.15': 'Львівська область',
    'UA.21': 'Сумська область',
}

RUSSIAN = re.compile('[\u044b\u044d\u044a\u0451\u042b\u042d\u042a\u0401]')  # letters Ukrainian does not use
CYRILLIC = re.compile('[\u0400-\u04ff]')
APOSTROPHE = re.compile("['\u02bc`]")


def clean_uk(name):
    """Keep only Cyrillic Ukrainian names, drop combining stress marks, and unify apostrophes to U+2019."""
    text = APOSTROPHE.sub('\u2019', str(name or '').replace('\u0301', '').strip())
    if not text or RUSSIAN.search(text) or not CYRILLIC.search(text):
        return ''
    return text


def apply_overrides(data):
    """Apply curated English/Ukrainian spelling fixes and cleanups deterministically."""
    cities = []
    for c in data['cities']:
        en, ua, lat, lon, cc, admin1, pop = c
        en = CITY_EN_OVERRIDES.get((cc, en), en)
        ua = CITY_UK_OVERRIDES.get((cc, en), clean_uk(ua))
        cities.append([en, ua, lat, lon, cc, admin1, pop])
    cities.sort(key=lambda c: (c[4], c[5], -c[6], c[0], c[2], c[3]))
    regions = {}
    for code, pair in sorted(data['regions'].items()):
        en, ua = pair[0], pair[1]
        if code in REGION_UK_OVERRIDES:
            ua = REGION_UK_OVERRIDES[code]
        else:
            ua = clean_uk(ua)
            if code.startswith('UA.') and ua.endswith(' Область'):
                ua = ua[:-8] + ' область'
        regions[code] = [en, ua]
    return dict(
        source=data.get('source', 'GeoNames, https://www.geonames.org, CC BY 4.0'),
        cities=cities,
        regions=regions,
        islands=[dict(country=cc, name=en, uk=ua, box=box) for cc, en, ua, box in ISLANDS],
    )


def write_gazetteer(data):
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode()
    with open(OUT, 'wb') as out, gzip.GzipFile(fileobj=out, mode='wb', mtime=0, filename='') as z:
        z.write(raw)
    print(f'{len(data["cities"])} cities, {len(data["regions"])} regions, {len(data["islands"])} islands, '
          f'{sum(1 for c in data["cities"] if c[1])} Ukrainian city names, {OUT.stat().st_size} bytes')


def main(arg):
    if arg == '--patch':
        with gzip.open(OUT, 'rb') as f:
            data = json.load(f)
        write_gazetteer(apply_overrides(data))
        return
    folder = Path(arg)
    cities = []
    with zipfile.ZipFile(folder / 'cities15000.zip') as z:
        with z.open('cities15000.txt') as f:
            for row in csv.reader(io.TextIOWrapper(f, encoding='utf-8'), delimiter='\t', quoting=csv.QUOTE_NONE):
                gid, name, lat, lon, fcode, cc, admin1, pop = row[0], row[1], row[4], row[5], row[7], row[8], row[10], row[14]
                if fcode in ('PPLX', 'PPLH', 'PPLQ', 'PPLW'):
                    continue  # city sections and abandoned or historical places
                cities.append([int(gid), name, round(float(lat), 4), round(float(lon), 4), cc, admin1, int(pop)])
    regions = {}
    for line in (folder / 'admin1CodesASCII.txt').read_text(encoding='utf-8').splitlines():
        code, name, _, gid = line.split('\t')
        regions[code] = [int(gid), name]
    wanted = {c[0] for c in cities} | {r[0] for r in regions.values()}
    uk = {}
    with zipfile.ZipFile(folder / 'alternateNamesV2.zip') as z:
        with z.open('alternateNamesV2.txt') as f:
            for line in io.TextIOWrapper(f, encoding='utf-8'):
                cells = line.rstrip('\n').split('\t')
                if len(cells) < 8 or cells[2] != 'uk':
                    continue
                gid = int(cells[1])
                cleaned = clean_uk(cells[3])
                if gid not in wanted or cells[6] == '1' or cells[7] == '1' or not cleaned:
                    continue  # colloquial, historic, Latin or not Ukrainian spelling
                rank = (cells[4] != '1', cells[5] == '1', len(cleaned), cleaned)
                if gid not in uk or rank < uk[gid][0]:
                    uk[gid] = (rank, cleaned)
    name_uk = lambda gid, en: uk[gid][1] if gid in uk and uk[gid][1] != en else ''
    data = dict(
        source='GeoNames, https://www.geonames.org, CC BY 4.0',
        cities=[[c[1], name_uk(c[0], c[1]), c[2], c[3], c[4], c[5], c[6]] for c in cities],
        regions={k: [v[1], name_uk(v[0], v[1])] for k, v in sorted(regions.items())},
        islands=[dict(country=cc, name=en, uk=ua, box=box) for cc, en, ua, box in ISLANDS],
    )
    write_gazetteer(apply_overrides(data))


if __name__ == '__main__':
    main(sys.argv[1])
