"""THROWAWAY PROTOTYPE: serve three local coaching workflow variants."""

from __future__ import annotations

import argparse
import http.server
import os
import socketserver
import threading
import webbrowser
from pathlib import Path


ROOT = Path(__file__).resolve().parent


class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()

    os.chdir(ROOT)
    url = f"http://127.0.0.1:{args.port}/prototype.html?variant=A"
    if not args.no_open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    with ReusableTCPServer(("127.0.0.1", args.port), http.server.SimpleHTTPRequestHandler) as server:
        print(f"Local coaching workflow prototype: {url}", flush=True)
        print("Press Ctrl-C to stop.", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
