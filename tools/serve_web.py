#!/usr/bin/env python3
"""Serve the web export (or the browser mirror preview) with the headers
Godot's web build likes: cross-origin isolation + correct .wasm MIME type.

Usage:
    python3 tools/serve_web.py [port] [root]

With no root argument it serves web_export/ when a Godot web export exists
there, otherwise the repository root (the mirror preview at /index.html).
Binds 0.0.0.0 so it also works behind a preview proxy.
"""
import functools
import http.server
import mimetypes
import os
import sys

mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("application/octet-stream", ".pck")


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        super().end_headers()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if len(sys.argv) > 2:
        root = sys.argv[2]
    elif os.path.isfile(os.path.join(repo_root, "web_export", "index.html")):
        root = os.path.join(repo_root, "web_export")
    else:
        root = repo_root
    handler = functools.partial(Handler, directory=root)
    server = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
    print(f"Serving {root} at http://0.0.0.0:{port}/  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
