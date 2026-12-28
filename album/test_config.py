"""The family settings file: it loads, bad files are refused, and it says the same as the code it will replace."""
import copy, datetime as dt, json, re, subprocess, sys, tempfile, unittest, unittest.mock
from pathlib import Path
import album_config

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'hosting'))


class LoadTests(unittest.TestCase):
    def setUp(self): self.example = json.loads((ROOT / 'fixtures/small-family.json').read_text(encoding='utf-8'))
    def broken(self, change):
        data = copy.deepcopy(self.example); change(data)
        with self.assertRaises(album_config.ConfigError): album_config.Config(data)

    def test_example_and_family_files_load(self):
        self.assertEqual(album_config.load(ROOT / 'config/family.example.json').member_ids(), ['anna', 'ben', 'mia', 'leo', 'zoe'])
        cfg = album_config.load(ROOT / 'fixtures/small-family.json')
        self.assertEqual(cfg.member_ids(), ['anna', 'ben', 'mia'])
        self.assertEqual(cfg.member_of('  ANNA smith '), 'anna')
        self.assertIsNone(cfg.member_of('stranger'))
        self.assertEqual(cfg.members[0]['born'], dt.date(1985, 4, 12))
        self.assertEqual(cfg.home_on(dt.date(2020, 1, 1))['id'], 'bristol')
        album_config.load()

    def test_names_fall_back_to_the_source_language(self):
        data = copy.deepcopy(self.example); data['site']['languages'] = ['en', 'uk']
        self.assertEqual(album_config.Config(data).member_names('uk')['anna'], 'Anna')

    def test_pages_never_get_homes_or_the_server_address(self):
        public = json.dumps(album_config.load().public(), ensure_ascii=False)
        self.assertEqual(set(album_config.load().public()), {'site', 'members'})
        for secret in ('lat', 'lon', '192.168', 'server', 'homes'): self.assertNotIn(secret, public)

    def test_bad_files_are_refused(self):
        self.broken(lambda d: d.pop('members'))
        self.broken(lambda d: d['members'].append(dict(d['members'][0])))            # same id twice
        self.broken(lambda d: d['members'][1]['aliases'].append('anna'))             # alias of two people
        self.broken(lambda d: d['members'][0].update(id='Anna Smith'))
        self.broken(lambda d: d['members'][0].update(born='12.04.1985'))
        self.broken(lambda d: d['members'][0]['name'].update(en='<b>Anna</b>'))
        self.broken(lambda d: d['members'][0]['name'].update(en='Anna\nSmith'))
        self.broken(lambda d: d['members'][0]['name'].update(en='Anna\x00Smith'))
        self.broken(lambda d: d['members'][0]['aliases'].append('Anna\x1fSmith'))
        self.broken(lambda d: d['members'][0]['aliases'].append('<script>alert(1)</script>'))
        quoted = copy.deepcopy(self.example)
        quoted['members'][0]['name']['en'] = 'Anna "A"'
        quoted['members'][0]['aliases'].append('Anna "A"')
        self.assertEqual(album_config.Config(quoted).member_names('en')['anna'], 'Anna "A"')
        self.broken(lambda d: d['site'].update(sourceLanguage='fr'))
        self.broken(lambda d: d['site']['title'].update(de='Unsere Tage'))           # not a site language
        self.broken(lambda d: d['homes'][0].update(lat=120))
        self.broken(lambda d: d['homes'].append({**d['homes'][0], 'id': 'second'}))  # overlapping homes
        self.broken(lambda d: d['grouping'].update(awayKm='far'))
        self.broken(lambda d: d['grouping'].update(surprise=1))
        self.broken(lambda d: d['server'].update(url='album.local/'))

    def test_missing_file_says_what_to_do(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, self.assertRaisesRegex(album_config.ConfigError, 'family.example.json'):
            album_config.load(Path(tmp) / 'family.json')


class UploadServiceTests(unittest.TestCase):
    """The upload service takes the family from the settings file the site build writes into the web root."""
    def test_service_reads_the_family_from_the_web_root(self):
        from family_rules import FAMILY_FILE, FamilyRules
        cfg = album_config.load(ROOT / 'fixtures/small-family.json')
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            (Path(tmp) / FAMILY_FILE).write_text(json.dumps(cfg.service()), encoding='utf-8')
            rules = FamilyRules.read(tmp)
            self.assertEqual(rules.path, Path(tmp) / FAMILY_FILE)
            self.assertEqual(rules.members, {'anna': 'Anna', 'ben': 'Ben', 'mia': 'Mia'})
            self.assertEqual(rules.aliases['anna smith'], 'anna')
            self.assertEqual(rules.family({'people': ['Benjamin Smith', 'Stranger'], 'selections': ['ME']}), ['anna', 'ben'])
            self.assertEqual(rules.coast_km, 25)

    def test_service_view_of_this_family_matches_the_old_code(self):
        from family_rules import FAMILY_FILE, FamilyRules
        cfg = album_config.load()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            (Path(tmp) / FAMILY_FILE).write_text(json.dumps(cfg.service(), ensure_ascii=False), encoding='utf-8')
            rules = FamilyRules.read(tmp)
        self.assertEqual(rules.members, {'anna': 'Anna', 'ben': 'Ben', 'mia': 'Mia', 'leo': 'Leo', 'zoe': 'Zoe'})
        self.assertEqual(rules.aliases, {'я': 'anna', 'ганна': 'anna', 'anna': 'anna', 'hanna': 'anna', 'бен': 'ben', 'бенджамін сміт': 'ben', 'бенджамін коваль': 'ben',
                                         'ben': 'ben', 'мія': 'mia', 'mia': 'mia', 'mimi': 'mia', 'лео': 'leo', 'leo': 'leo', 'зої': 'zoe', 'зої сміт': 'zoe', 'zoe': 'zoe'})
        self.assertEqual(set(cfg.service()), {'site', 'members', 'grouping', 'hosts'})
        self.assertNotIn('lat', json.dumps(cfg.service()))

    def test_service_answers_only_to_the_names_in_the_settings(self):
        import shared_edits
        cfg = album_config.load(ROOT / 'fixtures/small-family.json')
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            (Path(tmp) / 'family-settings.json').write_text(json.dumps(cfg.service()), encoding='utf-8')
            self.assertEqual(shared_edits.family_hosts(tmp), {'album.local', 'localhost', '127.0.0.1'})
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # a checkout: this family's own settings
            self.assertEqual(shared_edits.family_hosts(tmp), {'album.local', 'album', '192.168.0.10', 'localhost', '127.0.0.1'})

    def test_without_any_settings_the_service_refuses_to_start(self):
        import family_rules
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, unittest.mock.patch.object(family_rules, '__file__', str(Path(tmp) / 'app' / 'family_rules.py')):
            with self.assertRaisesRegex(RuntimeError, 'Family settings not found'): family_rules.FamilyRules.read(Path(tmp) / 'site')


class PagesTests(unittest.TestCase):
    """The page scripts that name family members are written from the settings file by build_locales.py."""
    def sources(self): return (ROOT / 'dist/family-filter.js').read_text(encoding='utf-8'), (ROOT / 'dist/locale.js').read_text(encoding='utf-8')

    def members(self, filter_js):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            (Path(tmp) / 'f.js').write_text(filter_js, encoding='utf-8')
            out = subprocess.run(['node', '-e', "const f=require('./f.js');console.log(JSON.stringify(f.members.map(m=>({id:m.id,label:m.label,aliases:m.aliases}))))"], cwd=tmp, capture_output=True, text=True, encoding='utf-8', errors='replace', check=True).stdout
        return json.loads(out)

    def test_committed_scripts_are_what_the_settings_file_generates(self):
        import build_locales
        self.assertEqual(build_locales.family_sources(album_config.load(), *self.sources()), self.sources(),
                         'run python3 build_locales.py and commit dist/family-filter.js and dist/locale.js')

    def test_another_family_is_written_into_the_scripts(self):
        import build_locales
        data = json.loads((ROOT / 'fixtures/small-family.json').read_text(encoding='utf-8'))
        data['members'][1]['name']['en'] = "Ben O'Neil"; data['members'][1]['aliases'].append("O'Neil \\ Ben")
        filter_js, locale_js = build_locales.family_sources(album_config.Config(data), *self.sources())
        self.assertEqual(self.members(filter_js), [{'id': 'anna', 'label': 'Anna', 'aliases': ['Anna', 'Anna Smith', 'Me']},
                                                   {'id': 'ben', 'label': "Ben O'Neil", 'aliases': ['Ben', 'Benjamin Smith', "O'Neil \\ Ben"]},
                                                   {'id': 'mia', 'label': 'Mia', 'aliases': ['Mia']}])
        self.assertIn("const names={anna:['Anna','Anna'],ben:['Ben O\\'Neil','Ben O\\'Neil'],mia:['Mia','Mia']};", locale_js)
        for name in ('Ганна', 'Бен', 'Hanna', 'zoe'): self.assertNotIn(name, filter_js + locale_js)

    def test_festive_switch_comes_from_the_settings_file(self):
        self.assertIn('family.festive', (ROOT / 'refresh_static_frontend.py').read_text(encoding='utf-8'))
        self.assertFalse((ROOT / 'data/site-settings.json').exists())


class ScriptsTests(unittest.TestCase):
    """The scripts run on a computer take homes, distances, members and the server from the settings file."""
    def test_grouping_scripts_use_the_settings(self):
        import plan_regroup, regroup_home_places
        cfg = album_config.load()
        self.assertEqual((plan_regroup.AWAY_KM, plan_regroup.BRIDGE_KM, plan_regroup.BASE), (60, 300, 'http://192.168.0.10'))
        self.assertEqual(plan_regroup.home(dt.date(2018, 6, 1))[2:], (51.45, -2.59))
        self.assertEqual(plan_regroup.home(dt.date(2024, 6, 1))[2:], (41.15, -8.61))
        self.assertIsNone(plan_regroup.home(dt.date(2019, 8, 1)))
        self.assertEqual([h[:3] for h in regroup_home_places.HOMES], [('bristol', 'Bristol', 'Bristol and surroundings, United Kingdom'), ('porto', 'Porto', 'Porto and surroundings, Portugal')])
        self.assertEqual(regroup_home_places.H['Host'], 'album.local')

    def test_packaging_accepts_preview_tags_with_up_to_three_numbers(self):
        # Preview 4.3.1 needs three numbers. Anything else, including a leading zero or a fourth number, is refused.
        script = (ROOT.parent / 'scripts' / 'package-preview.sh').read_text(encoding='utf-8')
        rule = re.search(r'elif \[\[ "\$1" =~ (\S+) \]\]; then', script)[1]
        accepted = ['v0.1.0-preview.4', 'v0.1.0-preview.4.3', 'v0.1.0-preview.4.3.1', 'v0.1.0-preview.12.10.2']
        refused = ['v0.1.0-preview.4.3.1.1', 'v0.1.0-preview.4.03', 'v0.1.0-preview.0', 'v0.1.0-preview.4.0', 'v0.1.0-preview.4.3.',
                   'v0.1.0-preview.4.3.1 ', 'v0.1.1-preview.4', 'v0.1.0-preview.4.3.1-rc', '--rehearse', 'v0.1.0-preview.4.3.x']
        self.assertEqual([t for t in accepted if not re.search(rule, t)], [])
        self.assertEqual([t for t in refused if re.search(rule, t)], [])
        self.assertIn('v0.1.0-preview.N.M.P', script)
        # The Mac build number is the part after "preview.", so 4.3.1 for Preview 4.3.1.
        self.assertIn('== "${label#v0.1.0-preview.}" ]]', script)

    def test_published_upload_helper_carries_the_familys_server(self):
        import refresh_static_frontend as r
        source = (ROOT / 'hosting/agent_upload.py').read_text(encoding='utf-8')
        self.assertIn("SERVER,HOSTS='http://album.local',{'album.local'}\n", source)  # a neutral default; no family's address
        for name in ('192.168', "'album'", 'ben'): self.assertNotIn(name, source)
        cfg = album_config.load(ROOT / 'fixtures/small-family.json'); text = r.agent_upload_for(cfg, source)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            (Path(tmp) / 'tool').mkdir(); (Path(tmp) / 'tool/agent_upload.py').write_text(text, encoding='utf-8')
            out = subprocess.run([sys.executable, '-X', 'utf8', '-c', "import agent_upload as a;print(a.SERVER,sorted(a.HOSTS));a.Client('http://album.local')\ntry:a.Client('http://192.168.0.10')\nexcept ValueError:print('refused')"],
                                 cwd=Path(tmp) / 'tool', capture_output=True, text=True, encoding='utf-8', errors='replace', check=True).stdout
        self.assertEqual(out.split('\n')[:2], ["http://album.local ['album.local']", 'refused'])
        self.assertIn("SERVER,HOSTS='http://192.168.0.10',{'192.168.0.10','album','album.local'}\n", r.agent_upload_for(album_config.load(), source))

    def test_built_pages_ship_every_local_script_and_stylesheet(self):
        import hashlib, refresh_static_frontend as r
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
                unittest.mock.patch.object(r, 'OUT', Path(tmp)), unittest.mock.patch('build_locales.build'):
            (r.OUT / 'assets').mkdir()
            r.frontend('/assets/book.json')
            for name in ('admin.html', 'admin-uk.html', 'index.html', 'uk.html', 'tv.html', 'upload.html', 'upload-uk.html'):
                source = (ROOT / 'dist' / name).read_text(encoding='utf-8')
                built = (r.OUT / name).read_text(encoding='utf-8')
                for asset in re.findall(r'(?:src|href)="/([^/"]+\.(?:css|js))"', source):
                    with self.subTest(page=name, asset=asset):
                        data = (ROOT / 'dist' / asset).read_bytes()
                        url = '/assets/' + hashlib.sha256(data).hexdigest()[:24] + Path(asset).suffix
                        self.assertIn('"' + url + '"', built)
                        self.assertEqual((r.OUT / url[1:]).read_bytes(), data)

    def test_guides_on_the_site_are_filled_in_for_the_family(self):
        import refresh_static_frontend as r
        cfg = album_config.load()
        for name in ('upload-guide.txt', 'https-guide.txt'):
            source = (ROOT / 'dist' / name).read_text(encoding='utf-8')
            self.assertIn('{{album}}', source); self.assertNotIn('192.168', source); self.assertNotIn('{{', r.guide_for(cfg, source))
        guide = r.guide_for(cfg, (ROOT / 'dist/upload-guide.txt').read_text(encoding='utf-8'))
        for line in ('Album: http://album.local/\n', 'Other address of the same album: http://192.168.0.10/\n', 'anna = Anna / Я / Ганна / Hanna.\n',
                     'one folder per family member ID (anna, ben, mia, leo, zoe)', 'members:["anna","ben"]', '--server https://album.local --ca-file'):
            self.assertIn(line, guide)
        with self.assertRaises(KeyError): r.guide_for(cfg, 'Open {{nothing}}')

    def test_a_familys_own_place_names_add_to_the_shared_list(self):
        import build_locales
        self.assertFalse(build_locales.FAMILY_TERMS.exists(), 'config/album.tsv is one family\'s file; the tests run without it')
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            own = Path(tmp) / 'album.tsv'; own.write_text('Seaside village\tСело біля моря\nPorto\tПорту!\n', encoding='utf-8')
            with unittest.mock.patch.object(build_locales, 'FAMILY_TERMS', own): pairs, months = build_locales.album_terms()
        self.assertEqual((pairs['Seaside village'], pairs['Porto'], months['April'][0]), ('Село біля моря', 'Порту!', 'Квітень'))
        self.assertNotIn('Seaside village', build_locales.album_terms()[0])

    def test_upload_helper_in_a_checkout_uses_this_familys_server(self):
        import agent_upload
        self.assertEqual((agent_upload.SERVER, agent_upload.HOSTS), ('http://192.168.0.10', {'192.168.0.10', 'album.local', 'album'}))
        with self.assertRaises(ValueError): agent_upload.Client('http://outside.example')


class SiteSettingsTests(unittest.TestCase):
    """The album's name, caption, upload note, decoration and members reach pages two ways that must agree:
    written into the built pages by the site build, and served live by the album service."""
    def test_page_sources_name_no_family(self):
        import build_locales as b
        _, admin_translated = b.admin_scripts(ROOT / 'dist')
        for path in [*(ROOT / 'dist').glob('*.html'), ROOT / 'dist/app.js', ROOT / 'dist/event-shoot.js', ROOT / 'dist/upload.js', ROOT / 'dist/upload-shoot.js', *(ROOT / 'dist' / f'{s}.js' for s in admin_translated), ROOT / 'dist/album-download.js', ROOT / 'dist/tv-video.js', ROOT / 'dist/tv.js',
                     ROOT / 'hosting/shared_edits.py', ROOT / 'hosting/edit_rules.py', ROOT / 'hosting/store.py', ROOT / 'hosting/archive.py', ROOT / 'hosting/face_positions.py', ROOT / 'hosting/people_review.py', ROOT / 'hosting/uploads.py', ROOT / 'hosting/photo_prints.py', ROOT / 'hosting/trip_rules.py', ROOT / 'hosting/upload_hints.py', ROOT / 'hosting/scenes.py', ROOT / 'hosting/agent_upload.py']:
            text = path.read_text(encoding='utf-8').lower()
            for name in ('smith', 'сміт', 'ганна', 'hanna', 'лео', 'mimi', '192.168'): self.assertNotIn(name, text, path.name)

    def test_build_writes_the_familys_texts_into_pages(self):
        import refresh_static_frontend as r
        cfg = album_config.load()
        en = r.site_texts((ROOT / 'dist/index.html').read_text(encoding='utf-8'), cfg, 'en')
        self.assertIn('<title data-site-title="{name} · {Caption}">Our Days · Smith family album</title>', en)
        self.assertIn('aria-label="Our Days, home"><span class="brand-icon" data-site="icon">o.</span><span data-site="name">our days</span><span class="brand-caption" data-site="caption">Smith family album</span>', en)
        uk = r.site_texts((ROOT / 'dist/upload-uk.html').read_text(encoding='utf-8'), cfg, 'uk')
        self.assertIn('>Додати фотографії · Наші дні</title>', uk)
        self.assertIn('<span data-site="uploadNote">Анна — мама, Лео — син.</span>', uk)

    def test_another_familys_texts_are_escaped(self):
        import refresh_static_frontend as r
        data = json.loads((ROOT / 'fixtures/small-family.json').read_text(encoding='utf-8'))
        data['site'].update(title={'en': 'Tom & Ann'}, caption={'en': 'the "Smith" album'})
        en = r.site_texts((ROOT / 'dist/index.html').read_text(encoding='utf-8'), album_config.Config(data), 'en')
        self.assertIn('>Tom &amp; Ann · The &quot;Smith&quot; album</title>', en)
        self.assertIn('aria-label="Tom &amp; Ann, home"', en)
        self.assertIn('<span data-site="name">tom &amp; ann</span><span class="brand-caption" data-site="caption">the "Smith" album</span>', en)
        self.assertNotIn('our days', en.split('</header>')[0].lower())

    def test_browser_script_fills_pages_the_same_way(self):
        cfg = album_config.load()
        script = "const s=require('./dist/site-settings.js');const cfg=JSON.parse(process.argv[1]);const out={};for(const l of ['ru','en','uk']){const t=s.texts(cfg,l);out[l]=[s.fill('{name} · {Caption}',t),t.lower,t.icon,t.caption,t.uploadNote]}console.log(JSON.stringify(out))"
        out = json.loads(subprocess.run(['node', '-e', script, json.dumps(cfg.public())], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', check=True).stdout)
        self.assertEqual(out['en'], ['Our Days · Smith family album', 'our days', 'o.', 'Smith family album', 'Anna is Mum; Leo is her son.'])
        self.assertEqual(out['uk'], ['Наші дні · Альбом родини Сміт', 'наші дні', 'н.', 'альбом родини Сміт', 'Анна — мама, Лео — син.'])
        self.assertEqual(out['ru'][0], out['en'][0])  # a language the album does not have falls back to its main one

    def test_service_serves_current_settings_and_admin_changes_win(self):
        import shared_edits
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = shared_edits.Store(tmp, Path(tmp) / 'db.sqlite3')
            self.assertEqual(store.site_settings(), {**album_config.load().public()})
            store.set_setting('site.caption', {'ru': 'наш альбом'}); store.set_setting('site.festive', False)
            self.assertEqual(shared_edits.Store(tmp, Path(tmp) / 'db.sqlite3').site_settings()['site']['caption'], {'ru': 'наш альбом'})
            self.assertFalse(store.site_settings()['site']['festive'])
            with self.assertRaises(ValueError): store.set_setting('server.url', 'http://elsewhere')
            self.assertNotIn('lat', json.dumps(store.site_settings()))

    def test_settings_script_is_served_to_pages(self):
        import shared_edits, threading, urllib.request
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp); (root / 'assets').mkdir(); (root / 'index.html').write_text('<html data-album-url="/assets/index.json">', encoding='utf-8'); (root / 'assets/index.json').write_text(json.dumps({'years': []}), encoding='utf-8')
            server = shared_edits.serve(tmp, Path(tmp) / 'db.sqlite3', port=0); thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True); thread.start()
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{server.server_address[1]}/api/settings.js') as response:
                    body = response.read().decode(); kind = response.headers['Content-Type']
            finally: server.shutdown(); server.server_close(); thread.join()
        self.assertTrue(kind.startswith('text/javascript'))
        self.assertTrue(body.startswith('window.AlbumSettings={') and body.endswith(';\n'))
        self.assertEqual(json.loads(body[len('window.AlbumSettings='):-2]), album_config.load().public())

    def test_live_members_replace_the_built_in_list(self):
        script = "global.window={AlbumSettings:{site:{sourceLanguage:'en'},members:[{id:'anna',name:{en:'Anna'},aliases:['Anna','Me']}]}};const f=require('./dist/family-filter.js');console.log(JSON.stringify([f.all(),[...f.people({people:['anna']})]]))"
        out = subprocess.run(['node', '-e', script], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', check=True).stdout
        self.assertEqual(json.loads(out), [['anna'], ['anna']])


class UkrainianPagesTests(unittest.TestCase):
    """English pages are the sources; the Ukrainian copies are written from them with locales/uk.tsv."""
    def test_code_inside_text_is_left_alone(self):
        import build_locales as b
        pairs = {'event': 'подія', 'Add photos': 'Додати фото', 'photos': 'фото', 'Delete': 'Видалити'}
        js = "const t=n=>Locale.count(n,'event');el.innerHTML=`<button class=\"event-card\" data-event=\"${id}\">Add photos</button> ${n} photos`;$('#event-dialog').close();api('/api/uploads/events');const re=/photos/;// Delete nothing\nlabel.textContent='Delete'"
        out = b.translate(js, pairs, b.js_text(js))
        self.assertEqual(out, js.replace('>Add photos<', '>Додати фото<').replace('} photos`', '} фото`').replace("textContent='Delete'", "textContent='Видалити'"))
        html = '<a class="event-link" href="/photos" title="Add photos" data-event="1">Add photos</a><script src="/photos.js"></script>'
        self.assertEqual(b.translate(html, pairs, b.html_text(html)), html.replace('title="Add photos"', 'title="Додати фото"').replace('>Add photos<', '>Додати фото<'))

    def test_ukrainian_copies_are_up_to_date_and_every_translation_is_used(self):
        import build_locales as b
        before = {p: p.read_text(encoding='utf-8') for p in (ROOT / 'dist').iterdir() if p.suffix in ('.html', '.js')}
        unused = b.build()
        self.assertEqual([p.name for p, text in before.items() if p.read_text(encoding='utf-8') != text], [], 'run python3 build_locales.py and commit the result')
        self.assertEqual(unused, [], 'a translation list has pairs no page uses')

    def test_ukrainian_pages_show_no_english_interface_text(self):
        import build_locales as b
        page = (ROOT / 'dist/uk.html').read_text(encoding='utf-8'); self.assertIn('<html lang="uk">', page); self.assertIn('src="/app.uk.js"', page)
        for english in ('Add photos', 'Search the album', 'Who is in the photo'):
            if english in (ROOT / 'dist/index.html').read_text(encoding='utf-8'): self.assertNotIn(english, page)
        _, admin_translated = b.admin_scripts(ROOT / 'dist')
        sources = ''.join((ROOT / 'dist' / n).read_text(encoding='utf-8') for n in ('index.html', 'app.js', 'upload.html', 'upload.js', 'admin.html', *(f'{s}.js' for s in admin_translated)))
        # Two Ukrainian texts belong in the English sources: the language's own name in the picker, text a script picks by language, and the Ukrainian year suffix stripped from Intl dates.
        sources = re.sub(r"Locale\.lang==='uk'\?'[^']*'", '', sources.replace('Українська', '').replace(r"/\s*р\.$/", ''))
        self.assertNotRegex(sources, '[А-Яа-яЁёІіЇїЄєҐґ]')

    def test_admin_page_has_a_ukrainian_copy_with_its_own_links(self):
        import build_locales as b
        _, admin_translated = b.admin_scripts(ROOT / 'dist')
        page = (ROOT / 'dist/admin-uk.html').read_text(encoding='utf-8')
        script = '\n'.join((ROOT / 'dist' / f'{s}.uk.js').read_text(encoding='utf-8') for s in admin_translated)
        self.assertIn('<html lang="uk">', page); self.assertIn('href="/uk.html"', page)
        for s in admin_translated: self.assertIn(f'src="/{s}.uk.js"', page)
        self.assertIn('href="/admin-uk.html"', (ROOT / 'dist/uk.html').read_text(encoding='utf-8'))
        for english in ('Sign in', 'Album settings', 'Activity log'): self.assertNotIn('>' + english + '<', page)
        for code in ("'#admin-login'", "'/api/admin/accounts/password'", "data-act=\"restore-event\"", "Locale.count(n,'photo')", "f.elements.password"): self.assertIn(code, script)


class ServiceMessagesTests(unittest.TestCase):
    """The service speaks English; locales/messages.tsv gives every message its Ukrainian wording for Ukrainian pages."""
    SOURCES = ('hosting/shared_edits.py', 'hosting/versions.py', 'hosting/edit_rules.py', 'hosting/store.py', 'hosting/archive.py',
               'hosting/face_positions.py', 'hosting/people_review.py',
               'hosting/uploads.py', 'hosting/photo_prints.py', 'hosting/trip_rules.py', 'hosting/upload_hints.py', 'hosting/scenes.py', 'hosting/recognition_results.py', 'hosting/trip_places.py',
               'hosting/home_refs.py', 'hosting/highlights.py', 'hosting/music.py', 'hosting/highlight_video.py', 'hosting/videos.py', 'hosting/video_people.py')
    # Words the document check looks for inside photographed documents.
    ALLOWED = ('паспорт', 'фамилия', 'дата рождения', 'счет на оплату', 'посадочный', 'рейс', 'пациент', 'диагноз',
               'прізвище', 'ім’я', 'имя', 'счёт на оплату', 'громадянство', 'дата народження', 'рахунок', 'номер рахунку',
               'квитанція', 'податок', 'посадковий', 'пасажир', 'пацієнт', 'діагноз', 'лабораторія',
               'знімок екран[ау]', 'скриншот', 'сповіщення', 'уведомления', 'понеділок', 'вівторок',
               'середа', 'четвер', 'п’ятниця', 'субота', 'неділя')

    def messages(self):
        found = set()
        for name in self.SOURCES:
            text = (ROOT / name).read_text(encoding='utf-8')
            for m in re.finditer(r"""(?:raise \w+\(|'error':|'reason':|'notice':|\['reason'\]=|message=|REMOVED_REASON = |index_error=)(f?)('(?:[^'\\\\]|\\\\.)*'|"(?:[^"\\\\]|\\\\.)*")""", text):
                value = eval(m[2])
                found.add(re.sub(r'\{[^{}]*\}', '{}', value) if m[1] else value)
        return found

    def test_a_new_album_refuses_a_home_at_the_placeholder_coordinates(self):
        import json, os, tempfile
        raw = json.loads((ROOT / 'fixtures/small-family.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'family.json')
            for lat, lon, fits in [(0, 0, False), (0.0, -0.0, False), (0, 13, True), (51, 0, True)]:
                raw['homes'][0].update(lat=lat, lon=lon)
                with open(path, 'w', encoding='utf-8') as out: json.dump(raw, out)
                album_config.load(path)     # an album that is there already still starts
                if fits: album_config.load(path, new=True)
                else:
                    with self.assertRaisesRegex(album_config.ConfigError, '0,0'): album_config.load(path, new=True)

    def test_every_service_message_has_a_ukrainian_wording(self):
        import build_locales as b
        listed = b.ukrainian('messages.tsv'); found = self.messages()
        # Start-up and set-up errors go to the service log and the installer, never to a page.
        internal = {'', 'Album manifest missing', 'Focus: x and y are numbers from 0 to 1', 'Family settings not found: expected ', 'Family settings: no server names (server.url, server.host)', '{}: no family members',
                    # The homes-set command on the server:
                    'Expected a family settings file', 'Homes: expected a list', 'Homes: each home needs lat and lon', 'Homes: dates look like 2019-09-01, or null for no limit', 'grouping.awayKm: expected a number of kilometres', 'grouping.bridgeKm: expected a number of kilometres', 'grouping.weeklyHomeGroups: expected true or false',
                    # The archive-fold command on the server:
                    'The album files hold the same event or photo twice', 'The album files of the first archive are not there', 'The album would not come out the same: nothing was changed', 'The album did not come out the same after the change: it was taken back'}
        self.assertGreater(len(found), 90)
        self.assertEqual(sorted(found - set(listed) - internal), [], 'add these messages to locales/messages.tsv')
        for english, ukrainian in listed.items(): self.assertEqual(english.count('{}'), ukrainian.count('{}'), english)

    def test_service_code_holds_no_russian_messages(self):
        for name in (*self.SOURCES, 'hosting/agent_upload.py'):
            text = (ROOT / name).read_text(encoding='utf-8')
            for word in self.ALLOWED: text = text.replace("'" + word + "'", '')
            self.assertNotRegex(text, '[А-Яа-яЁё]', name)


class MapFileTests(unittest.TestCase):
    def test_site_build_ships_the_english_map_of_countries(self):
        source = (ROOT / 'refresh_static_frontend.py').read_text(encoding='utf-8')
        self.assertIn("shutil.copy2(ROOT/'dist/world.json',OUT/'world.json')", source)
        names = [f['properties']['name'] for f in json.loads((ROOT / 'dist/world.json').read_text(encoding='utf-8'))['features']]
        self.assertIn('Portugal', names); self.assertEqual(len(names), len(set(names)))
        for name in names: self.assertNotRegex(name, '[А-Яа-яЁё]')

    def test_ukrainian_only_member_name_is_valid_and_never_empty(self):
        import build_locales as b
        data = json.loads(album_config.EXAMPLE.read_text(encoding='utf-8'))
        data['members'] = [{'id': 'maya', 'name': {'uk': 'Майя'}, 'aliases': ['Майя'], 'group': 'family'},
                           {'id': 'anna', 'name': {'en': 'Anna', 'uk': 'Анна'}, 'aliases': ['Anna'], 'group': 'family'}]
        cfg = album_config.Config(data)
        self.assertEqual(cfg.member_names('en'), {'maya': 'Майя', 'anna': 'Anna'})
        self.assertEqual(cfg.member_names('uk'), {'maya': 'Майя', 'anna': 'Анна'})
        flt, loc = b.family_sources(cfg, (ROOT / 'dist/family-filter.js').read_text(encoding='utf-8'),
                                    (ROOT / 'dist/locale.js').read_text(encoding='utf-8'))
        self.assertIn("label:'Майя'", flt); self.assertIn("maya:['Майя','Майя']", loc)
        data['members'][0]['name'] = {}
        with self.assertRaises(album_config.ConfigError): album_config.Config(data)


if __name__ == '__main__': unittest.main()
