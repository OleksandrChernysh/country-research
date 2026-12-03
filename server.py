#!/usr/bin/env python3
"""Local web server for the Country Research interactive map."""

import glob
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
COUNTRIES_DIR = os.path.join(ROOT, "countries")
OUTPUT_DIR = os.path.join(ROOT, "output")
WEB_DIR = os.path.join(ROOT, "web")


def load_json(path: str, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build_countries_payload() -> dict:
    rankings = load_json(os.path.join(OUTPUT_DIR, "rankings.json"), {})
    ai_ranks = load_json(os.path.join(OUTPUT_DIR, "ai_rankings.json"), {})

    countries = []
    for path in sorted(glob.glob(os.path.join(COUNTRIES_DIR, "*.json"))):
        data = load_json(path, {})
        code = data.get("code")
        if not code:
            continue

        r = rankings.get(code, {})
        auto_rank = r.get("auto_rank", 999)
        auto_score = r.get("auto_score", 0)
        ai_rank = ai_ranks.get(code)
        combined_metric = 0.5 * auto_rank + 0.5 * (ai_rank if isinstance(ai_rank, int) else 999)

        data["auto_rank"] = auto_rank
        data["auto_score"] = auto_score
        data["score_breakdown"] = r.get("score_breakdown", {})
        data["eligible"] = r.get("eligible", True)
        data["ineligible_reasons"] = r.get("ineligible_reasons", [])
        data["ai_rank"] = ai_rank
        data["_combined_metric"] = combined_metric
        countries.append(data)

    countries.sort(key=lambda c: (c["_combined_metric"], -c["auto_score"], c["code"]))
    for idx, c in enumerate(countries, 1):
        c["final_rank"] = idx
        c.pop("_combined_metric", None)

    return {
        "total": len(countries),
        "top3_codes": [c["code"] for c in countries[:3]],
        "countries": countries,
    }


class MapRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        req_path = parsed.path

        if req_path == "/api/countries":
            payload = build_countries_payload()
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if req_path == "/":
            req_path = "/index.html"

        rel_path = req_path.lstrip("/")
        target = os.path.realpath(os.path.join(WEB_DIR, rel_path))
        if not target.startswith(os.path.realpath(WEB_DIR) + os.sep) or not os.path.isfile(target):
            self.send_error(404, "Not Found")
            return

        mime, _ = mimetypes.guess_type(target)
        with open(target, "rb") as fh:
            body = fh.read()

        self.send_response(200)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        sys.stderr.write(f"[http] {self.address_string()} - {format % args}\n")


def main():
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "127.0.0.1")
    server = ThreadingHTTPServer((host, port), MapRequestHandler)
    print(f"Country Research Map running at http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.server_close()


if __name__ == "__main__":
    main()
