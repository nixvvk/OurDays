"""Only the managed local proxy needs a temporary upstream during a stopped copy."""
from contextlib import contextmanager
import http.server
import threading


class Maintenance(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(2)

    def log_message(self, *args):
        pass

    def unavailable(self):
        body = b'{"error":"Album maintenance"}'
        self.send_response(503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Retry-After", "10")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_POST = do_HEAD = unavailable


@contextmanager
def local_pause(config):
    if not config.get("proxy_url") or config["https"] or not config["this_computer_only"]:
        yield
        return
    # The supervisor has acknowledged the previous listener is closed.
    with http.server.ThreadingHTTPServer(("127.0.0.1", config["port"]), Maintenance) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()
