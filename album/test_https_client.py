import json,ssl,sys,subprocess,tempfile,threading,unittest,urllib.error
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from hosting.agent_upload import Client
class Health(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  body=b'{"ok":true}';self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
class HTTPSClientTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);cls.root=Path(cls.tmp.name);cls.ca=cls.root/'ca.crt';key=cls.root/'ca.key'
  subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-sha256','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(cls.ca)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(cls.ca,key)
  cls.server=ThreadingHTTPServer(('127.0.0.1',0),Health);cls.server.socket=context.wrap_socket(cls.server.socket,server_side=True);cls.thread=threading.Thread(target=cls.server.serve_forever,args=(.02,),daemon=True);cls.thread.start();cls.port=cls.server.server_address[1]
 @classmethod
 def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.tmp.cleanup()
 def test_valid_ca_and_hostname(self):self.assertTrue(Client(f'https://localhost:{self.port}',self.ca).request('/api/health')['ok'])
 def test_untrusted_certificate_rejected(self):
  with self.assertRaises(urllib.error.URLError):Client(f'https://localhost:{self.port}').request('/api/health')
 def test_hostname_mismatch_rejected(self):
  with self.assertRaises(urllib.error.URLError):Client(f'https://127.0.0.1:{self.port}',self.ca).request('/api/health')
 def test_external_host_rejected(self):
  with self.assertRaises(ValueError):Client('https://outside.example')

class UploadCommandTests(unittest.TestCase):
    def test_downloaded_helper_ignores_nearby_settings(self):
        import album_config, refresh_static_frontend as r
        ROOT = Path(__file__).resolve().parent
        cfg = album_config.load(ROOT / 'fixtures/small-family.json')
        source = (ROOT / 'hosting/agent_upload.py').read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            (root / 'hosting').mkdir()
            (root / 'config').mkdir()
            (root / 'album_config.py').touch()
            tool = root / 'hosting/agent_upload.py'
            tool.write_text(r.agent_upload_for(cfg, source), encoding='utf-8')
            for name in ('family.example.json', 'family.json'):
                (root / 'config' / name).write_text(json.dumps({'server': {'url': 'http://127.0.0.1:8123'}}), encoding='utf-8')
                out = subprocess.run([sys.executable, '-B', '-c', 'import agent_upload as a;print(a.SERVER,*sorted(a.HOSTS))'],
                                     cwd=tool.parent, capture_output=True, encoding='utf-8', check=True)
                self.assertEqual(out.stdout.split(), [cfg.server_url, *cfg.server_hosts])

    def test_guide_ports(self):
        import album_config, refresh_static_frontend as r
        root = Path(__file__).resolve().parent
        raw = json.loads((root / 'fixtures/small-family.json').read_text(encoding='utf-8'))
        template = (root / 'dist/upload-guide.txt').read_text(encoding='utf-8')
        for scheme in ('http', 'https'):
            with self.subTest(scheme=scheme):
                raw['server'] = {'url': scheme+'://album.local:8134', 'host': 'album.local:8134', 'otherHosts': ['other.local']}
                guide = r.guide_for(album_config.Config(raw), template)
                self.assertIn('--server https://album.local:8134 ', guide)
                self.assertIn('Other address of the same album: '+scheme+'://other.local:8134/', guide)

    def test_mismatched_address_or_log(self):
        import os, album_config, refresh_static_frontend as r
        root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tool = Path(tmp) / 'agent_upload.py'
            cfg = album_config.load(root / 'fixtures/small-family.json')
            tool.write_text(r.agent_upload_for(cfg, (root / 'hosting/agent_upload.py').read_text(encoding='utf-8')), encoding='utf-8')
            state = Path(tmp) / 'old.json'
            original = json.dumps({'root': str(Path(tmp).resolve()), 'server': 'http://127.0.0.1:8134'})
            state.write_text(original, encoding='utf-8')
            for address, hint in [('http://outside.example', '--server'), ('http://127.0.0.1:8135', '--state')]:
                for lang, word in [('en','album'), ('uk','альбом')]:
                    with self.subTest(hint=hint,lang=lang):
                        run = subprocess.run([sys.executable,'-X','utf8',str(tool),'upload',tmp,'--state',str(state),'--server',address],
                                             env=dict(os.environ,LANGUAGE=lang),capture_output=True,encoding='utf-8',timeout=30)
                        self.assertEqual(run.returncode,1)
                        self.assertEqual(len(run.stderr.splitlines()),1)
                        self.assertIn(hint,run.stderr)
                        self.assertIn(word,run.stderr)
                        self.assertEqual(state.read_text(encoding='utf-8'),original)

    def test_upload_connection_error_identifies_the_address(self):
        import os, socket, album_config, refresh_static_frontend as r
        ROOT = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, socket.socket() as reserved:
            reserved.bind(('127.0.0.1', 0))
            server = 'http://127.0.0.1:' + str(reserved.getsockname()[1])
            reserved.close()                # nobody listens there; a Mac answers for a held port only after eight seconds
            downloaded = Path(tmp) / 'agent_upload.py'
            source = ROOT / 'hosting/agent_upload.py'
            cfg = album_config.load(ROOT / 'fixtures/small-family.json')
            downloaded.write_text(r.agent_upload_for(cfg, source.read_text(encoding='utf-8')), encoding='utf-8')
            for tool, lang, phrase in [(source, 'en', 'Cannot connect'), (downloaded, 'uk', 'Не вдалося')]:
                run = subprocess.run([sys.executable, '-X', 'utf8', str(tool), 'upload', tmp, '--server', server],
                                     env=dict(os.environ, LANGUAGE=lang), capture_output=True, encoding='utf-8', timeout=20)
                self.assertEqual(run.returncode, 1)
                self.assertEqual(len(run.stderr.splitlines()), 1)
                for part in (phrase, server, '--server'): self.assertIn(part, run.stderr)

if __name__=='__main__':unittest.main()
