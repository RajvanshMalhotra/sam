#!/usr/bin/env python3
"""Log Sam in to your Swiggy account once (phone + OTP in the browser), then copy the token to the HPC.

    python3 scripts/swiggy_login.py            # log in, save server/var/swiggy_token.json, copy it to the HPC
    python3 scripts/swiggy_login.py --no-copy  # log in and keep the token on this Mac only

Swiggy's MCP lets unapproved apps log in with a localhost redirect, so this has to run on your Mac, not the
HPC. The token lasts 5 days; the server refreshes it by itself after that. Undo: delete the token file, or
log out of "Sam co-passenger (dev)" in the Swiggy app's connected devices.
"""
import base64
import hashlib
import http.server
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

BASE = "https://mcp.swiggy.com"
PORT = 8765
REDIRECT = f"http://localhost:{PORT}/callback"
ROOT = Path(__file__).resolve().parents[1]
TOKEN = ROOT / "server" / "var" / "swiggy_token.json"


def post_json(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read())


def main() -> None:
    client = post_json(f"{BASE}/auth/register", {
        "client_name": "Sam co-passenger (dev)", "redirect_uris": [REDIRECT], "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "scope": "mcp:tools"})
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got: dict = {}

    class Callback(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            ok = q.get("state", [""])[0] == state and "code" in q
            if ok:
                got["code"] = q["code"][0]
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(("<h2>Sam is connected to Swiggy. You can close this tab.</h2>" if ok
                              else "<h2>Login didn't complete. Run the script again.</h2>").encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", PORT), Callback)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"{BASE}/auth/authorize?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client["client_id"], "redirect_uri": REDIRECT, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "scope": "mcp:tools"})
    print("Opening Swiggy login in your browser. If it doesn't open, paste this:\n" + url)
    webbrowser.open(url)
    deadline = time.time() + 300
    while "code" not in got and time.time() < deadline:
        time.sleep(0.5)
    server.shutdown()
    if "code" not in got:
        sys.exit("No login within 5 minutes.")

    token = post_json(f"{BASE}/auth/token", {"grant_type": "authorization_code", "code": got["code"],
                                              "code_verifier": verifier, "redirect_uri": REDIRECT,
                                              "client_id": client["client_id"]})
    TOKEN.parent.mkdir(parents=True, exist_ok=True)
    TOKEN.write_text(json.dumps({"access_token": token["access_token"], "refresh_token": token.get("refresh_token", ""),
                                 "client_id": client["client_id"],
                                 "expires_at": time.time() + token.get("expires_in", 3600)}))
    os.chmod(TOKEN, 0o600)
    print(f"Saved {TOKEN.relative_to(ROOT)} (valid {token.get('expires_in', 0) // 86400} days, refreshed automatically).")
    if "--no-copy" in sys.argv:
        return
    env = dict(line.split("=", 1) for line in (ROOT / "scripts/hpc.env").read_text().split()
               if "=" in line and not line.startswith("#"))
    dest = f"{env['HPC_USER']}@{env['HPC_HOST']}:{env['HPC_DIR']}/server/var/swiggy_token.json"
    subprocess.run(["scp", "-q", "-P", env.get("HPC_PORT", "22"), "-i", os.path.expanduser(env["HPC_KEY"]),
                    str(TOKEN), dest], check=True)
    print("Copied to the HPC. Sam's food search now uses Swiggy (no restart needed).")


if __name__ == "__main__":
    main()
