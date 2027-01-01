#!/usr/bin/env python3
"""egress-proxy.py - default-deny allowlist forward proxy for office agents.
Skill: office-agent-sandbox. Stdlib only. HTTP forwarding + CONNECT tunneling.
Usage: egress-proxy.py --allow allow.txt [--listen 127.0.0.1] [--port 8899] [--allow-private]
allow.txt: one host per line; 'api.example.com' exact, or '*.example.com' for
subdomains only (the apex must be listed exactly).
Default-deny; SSRF guard rejects private/loopback targets unless --allow-private.
"""
import argparse, http.client, ipaddress, select, socket, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ALLOW_EXACT, ALLOW_SUFFIX, ALLOW_PRIVATE = set(), set(), False

def load(path):
    for line in open(path):
        line = line.strip().lower()
        if not line or line.startswith("#"):
            continue
        if line.startswith("*."):
            ALLOW_SUFFIX.add(line[2:])
        else:
            ALLOW_EXACT.add(line)

def host_allowed(host):
    h = host.lower().rstrip(".")
    if h in ALLOW_EXACT:
        return True
    # '*.example.com' is subdomain-only: matching the apex too would widen a
    # default-deny allowlist beyond what the operator listed.
    return any(h.endswith("." + b) for b in ALLOW_SUFFIX)

def target_ok(host, port):
    if not host_allowed(host):
        return False, "not in allowlist"
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError:
        return False, "dns failure"
    if not ALLOW_PRIVATE:
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False, "private/loopback target (use --allow-private for lab tests)"
    return True, "ok"

HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
       "proxy-connection", "te", "trailer", "transfer-encoding", "upgrade"}

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.command, fmt % args))
    def deny(self, why):
        sys.stderr.write("DENY %s (%s)\n" % (self.path, why))
        self.send_error(403, "egress denied: " + why)
    def do_CONNECT(self):
        host, _, port = self.path.rpartition(":")
        ok, why = target_ok(host, int(port or 443))
        if not ok:
            return self.deny(why)
        try:
            up = socket.create_connection((host, int(port or 443)), timeout=15)
        except OSError as e:
            return self.send_error(502, str(e))
        self.send_response(200, "Connection established")
        self.end_headers()
        sys.stderr.write("ALLOW CONNECT %s\n" % self.path)
        down = self.connection
        def pump(a, b):
            try:
                while True:
                    r, _, _ = select.select([a, b], [], [], 120)
                    if not r:
                        break
                    for s in r:
                        data = s.recv(65536)
                        if not data:
                            return
                        (b if s is a else a).sendall(data)
            except OSError:
                pass
            finally:
                for s in (a, b):
                    try: s.shutdown(socket.SHUT_RDWR)
                    except OSError: pass
        t = threading.Thread(target=pump, args=(down, up), daemon=True)
        t.start(); t.join()
        up.close(); self.close_connection = True
    def _forward(self):
        u = urlsplit(self.path)
        if u.scheme != "http" or not u.hostname:
            return self.send_error(400, "absolute http URI required")
        port = u.port or 80
        ok, why = target_ok(u.hostname, port)
        if not ok:
            return self.deny(why)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        hdrs = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        try:
            c = http.client.HTTPConnection(u.hostname, port, timeout=15)
            c.request(self.command, u.path or "/", body=body, headers=hdrs)
            r = c.getresponse()
            data = r.read()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in HOP and k.lower() != "content-length":
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            sys.stderr.write("ALLOW %s %s\n" % (self.command, self.path))
            c.close()
        except OSError as e:
            self.send_error(502, str(e))
    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = _forward

def main():
    global ALLOW_PRIVATE
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow", required=True)
    ap.add_argument("--listen", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8899)
    ap.add_argument("--allow-private", action="store_true")
    a = ap.parse_args()
    load(a.allow); ALLOW_PRIVATE = a.allow_private
    srv = ThreadingHTTPServer((a.listen, a.port), Handler)
    srv.daemon_threads = True
    sys.stderr.write("egress-proxy listening %s:%d allow=%d exact %d suffix\n"
                     % (a.listen, a.port, len(ALLOW_EXACT), len(ALLOW_SUFFIX)))
    srv.serve_forever()

if __name__ == "__main__":
    main()
