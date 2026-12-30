"""Local previews only. Serve a signed feed and its DMGs until the app closes stdin."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import re
import secrets
import shutil
import stat
import sys
import threading


class Updates(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self.path.partition("?")[0]
        prefix = self.server.prefix
        name = path[len(prefix):]
        if (self.headers.get("Host") != self.server.host or "Origin" in self.headers
                or not path.startswith(prefix) or not re.fullmatch(
                    r"appcast\.xml|mdview-[0-9]+\.[0-9]+\.[0-9]+-arm64\.dmg", name)):
            return self.send_error(404)
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.server.directory)
        except OSError:
            return self.send_error(404)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(fd)
            feed = name == "appcast.xml"
            if not stat.S_ISREG(info.st_mode) or (feed and info.st_size > 65536):
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", "application/xml" if feed else "application/octet-stream")
            self.send_header("Content-Length", str(info.st_size))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                try:
                    shutil.copyfileobj(source, self.wfile)
                except (BrokenPipeError, ConnectionResetError):
                    pass


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Updates) as server:
        server.directory = os.open(sys.argv[1], os.O_DIRECTORY | os.O_RDONLY)
        server.host = "127.0.0.1:%d" % server.server_port
        server.prefix = "/" + secrets.token_urlsafe(32) + "/"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print("http://" + server.host + server.prefix + "appcast.xml", flush=True)
        sys.stdin.buffer.read(1)
        server.shutdown()
        os.close(server.directory)
