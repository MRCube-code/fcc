#!/usr/bin/env python3
"""Passive check of the security headers and cookies of ONE page you own or may test.

    python3 headers.py URL [--json]

Sends a single GET request, reads the response headers, and reports what is missing or weak
(CSP, HSTS, nosniff, framing, referrer policy, cookie flags, version leaks, CORS wildcard).
Does not crawl, fuzz or send payloads. Only http and https URLs are accepted.
Python 3.9 or newer, standard library only.
"""

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url):
    opener = urllib.request.build_opener(NoRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": "fcc-headers-check/1"})
    try:
        response = opener.open(request, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    return response.status if hasattr(response, "status") else response.code, response.headers


def check(url, status, headers):
    https = urllib.parse.urlparse(url).scheme == "https"
    get = lambda name: headers.get(name)  # noqa: E731
    issues = []

    def add(severity, what, fix):
        issues.append({"severity": severity, "what": what, "fix": fix})

    csp = get("Content-Security-Policy")
    if not csp:
        add("med", "no Content-Security-Policy", "add a CSP, start with default-src 'self'")
    else:
        if re.search(r"script-src[^;]*'unsafe-inline'|default-src[^;]*'unsafe-inline'", csp) and "nonce-" not in csp:
            add("med", "CSP allows 'unsafe-inline' scripts", "use nonces or hashes")
        if re.search(r"(script|default)-src[^;]*\*", csp):
            add("med", "CSP allows scripts from any host (*)", "list the hosts you need")
    if https and not get("Strict-Transport-Security"):
        add("med", "no Strict-Transport-Security on https", "Strict-Transport-Security: max-age=31536000; includeSubDomains")
    if (get("X-Content-Type-Options") or "").lower() != "nosniff":
        add("low", "X-Content-Type-Options: nosniff missing", "add the header")
    if not get("X-Frame-Options") and not (csp and "frame-ancestors" in csp):
        add("med", "page can be framed (clickjacking)", "X-Frame-Options: DENY or CSP frame-ancestors")
    if not get("Referrer-Policy"):
        add("low", "no Referrer-Policy", "Referrer-Policy: strict-origin-when-cross-origin")
    if not get("Permissions-Policy"):
        add("low", "no Permissions-Policy", "disable features you do not use (camera, microphone, geolocation)")
    server = get("Server") or ""
    if re.search(r"\d+\.\d+", server) or get("X-Powered-By"):
        add("low", "server software/version disclosed ({})".format(server or get("X-Powered-By")), "hide Server and X-Powered-By")
    if get("Access-Control-Allow-Origin") == "*" and (get("Access-Control-Allow-Credentials") or "").lower() == "true":
        add("high", "CORS: wildcard origin with credentials", "echo only trusted origins")
    for cookie in headers.get_all("Set-Cookie") or []:
        name = cookie.split("=", 1)[0].strip()
        # attributes only: a cookie named "secure_id" is not thereby Secure
        flags = {part.split("=", 1)[0].strip().lower() for part in cookie.split(";")[1:]}
        if https and "secure" not in flags:
            add("med", "cookie {} lacks Secure".format(name), "add Secure")
        if "httponly" not in flags:
            add("med", "cookie {} lacks HttpOnly".format(name), "add HttpOnly unless scripts must read it")
        if "samesite" not in flags:
            add("low", "cookie {} lacks SameSite".format(name), "add SameSite=Lax or Strict")
    return issues


def main(argv):
    args = [a for a in argv if a != "--json"]
    if len(args) != 1:
        print("usage: headers.py URL [--json]", file=sys.stderr)
        return 2
    url = args[0]
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        print("only http:// and https:// URLs are accepted", file=sys.stderr)
        return 2
    try:
        status, headers = fetch(url)
    except (OSError, ValueError) as error:
        print("could not fetch {}: {}".format(url, error), file=sys.stderr)
        return 1
    issues = check(url, status, headers)
    if "--json" in argv:
        print(json.dumps({"url": url, "status": status, "issues": issues}, indent=2))
    else:
        print("{}  HTTP {}  (one GET, nothing else sent)".format(url, status))
        for item in issues:
            print("{:<4} {}  -> {}".format(item["severity"].upper(), item["what"], item["fix"]))
        if not issues:
            print("no header problems found")
    return 1 if any(i["severity"] == "high" for i in issues) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
