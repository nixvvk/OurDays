import json,ssl,subprocess,tempfile,threading,unittest,urllib.error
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
  cls.server=ThreadingHTTPServer(('127.0.0.1',0),Health);cls.server.socket=context.wrap_socket(cls.server.socket,server_side=True);cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start();cls.port=cls.server.server_address[1]
 @classmethod
 def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.tmp.cleanup()
 def test_valid_ca_and_hostname(self):self.assertTrue(Client(f'https://localhost:{self.port}',self.ca).request('/api/health')['ok'])
 def test_untrusted_certificate_rejected(self):
  with self.assertRaises(urllib.error.URLError):Client(f'https://localhost:{self.port}').request('/api/health')
 def test_hostname_mismatch_rejected(self):
  with self.assertRaises(urllib.error.URLError):Client(f'https://127.0.0.1:{self.port}',self.ca).request('/api/health')
 def test_external_host_rejected(self):
  with self.assertRaises(ValueError):Client('https://outside.example')
if __name__=='__main__':unittest.main()
