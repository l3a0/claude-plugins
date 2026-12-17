#!/usr/bin/env python3
"""Localhost capture receiver for the kindle-highlights skill: POST /page saves a binary PNG (query ?name=...), POST /json saves JSON text (query ?name=...).
Files land in SCRATCH/pages/. Answers CORS/PNA preflights from ALLOWED_ORIGINS only.
Any other preflight or POST is refused with 403 before its body is read, including one with no Origin header, so a
manual test must send one: curl -H "Origin: https://read.amazon.com" ... Each refusal is printed to stderr, because the
page only sees "Failed to fetch".

A POST never replaces a file. A name that is already in SCRATCH/pages/ is answered 409 and the file stays as it was. An
empty or cut-short body is answered 400, and a write that fails is answered 500. Neither leaves a file under the name, so
the same name can be posted again. The page can read these three answers, and each is printed to stderr too."""
import http.server
import os
import re
import sys
from urllib.parse import urlparse, parse_qs

SCRATCH = os.getcwd()  # captures land in ./pages under the launch directory
PAGES = os.path.join(SCRATCH, "pages")
os.makedirs(PAGES, exist_ok=True)
PORT = 8931
# the notebook (read.amazon.com/notebook) and the Cloud Reader (read.amazon.com/?asin=) are the only pages that POST
# here. A text/plain POST is sent without a preflight, so the Origin check in do_POST is what stops a foreign page
# writing into PAGES. Access-Control-Allow-Origin alone only hides the response from it.
ALLOWED_ORIGINS = {"https://read.amazon.com"}


class H(http.server.BaseHTTPRequestHandler):
    def _allowed(self):
        return self.headers.get("Origin") in ALLOWED_ORIGINS

    def _refuse(self):
        sys.stderr.write("refused %s from Origin %r\n" % (self.command, self.headers.get("Origin")))
        self.send_response(403)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"origin not allowed")

    def _cors(self):
        # echo the allowlist's own string rather than the request header, so no request text reaches a response header
        origin = next(o for o in ALLOWED_ORIGINS if o == self.headers.get("Origin"))
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def _answer(self, status, text):
        if status != 200:
            sys.stderr.write("answered %d: %s\n" % (status, text))
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(text.encode())

    def do_OPTIONS(self):
        if not self._allowed():
            return self._refuse()
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_POST(self):
        if not self._allowed():
            return self._refuse()
        u = urlparse(self.path)
        q = parse_qs(u.query)
        # basename + allowlist strip any path components from the client-supplied name
        name = re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.basename((q.get("name") or ["unnamed"])[0]))
        n = int(self.headers.get("Content-Length", 0))
        # read the whole body before any answer, or the page can see a dropped connection instead of the answer
        body = self.rfile.read(n) if n > 0 else b""
        if u.path == "/page":
            out = os.path.join(PAGES, name if name.endswith(".png") else name + ".png")
        else:
            out = os.path.join(PAGES, name if name.endswith(".json") else name + ".json")
        # resolve and confirm the final path stays inside PAGES (path-injection guard)
        out = os.path.realpath(out)
        if not out.startswith(os.path.realpath(PAGES) + os.sep):
            return self._answer(400, "bad name")
        saved = os.path.basename(out)
        # a file saved from an empty or cut-short body would hold the name against the retry
        if not body or len(body) != n:
            return self._answer(400, "%s not saved: got %d of %d bytes" % (saved, len(body), n))
        if os.path.exists(out):
            return self._answer(409, "%s already exists and was kept: use a new name, or move the old file away" % saved)
        # The server handles one request at a time, so nothing it saves can take the name between the check above and the
        # rename below. A receiver killed part way leaves only the .part file, which no name can reach and a retry replaces.
        part = out + ".part"
        try:
            if os.path.lexists(part):
                os.unlink(part)
            with open(part, "xb") as f:  # "x" never follows a link, which could lead out of PAGES
                f.write(body)
            os.replace(part, out)
        except OSError as e:
            try:
                os.unlink(part)
            except OSError:
                pass
            return self._answer(500, "%s not saved: %s" % (saved, e.strerror))
        self._answer(200, "saved %s %d" % (saved, len(body)))

    def log_message(self, *a):
        pass


http.server.HTTPServer(("127.0.0.1", PORT), H).serve_forever()
