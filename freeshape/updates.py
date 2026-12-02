"""Is there a newer FreeShape? Asks GitHub for the latest release's version number. Nothing is downloaded or installed,
and the request carries nothing about you, your computer or your designs beyond what any web request does.

Standard library only (no Qt), so it can run on a background thread."""
from __future__ import annotations

import json
import os
import re

API = "https://api.github.com/repos/richiewillmott/FreeShape/releases/latest"
RELEASES = "https://github.com/richiewillmott/FreeShape/releases"      # the only page ever opened, whatever comes back
_CA_FILES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")


def parse_version(text):
    """(2, 7, 0) from "v2.7.0" or "2.7", or None if it isn't a plain release number (a beta, say)."""
    m = re.fullmatch(r"v?(\d{1,6}(?:\.\d{1,6}){0,3})", str(text or "").strip())
    if not m:
        return None
    nums = [int(n) for n in m.group(1).split(".")]
    return tuple(nums + [0] * (4 - len(nums)))


def is_newer(latest, current):
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


def _context():
    import ssl
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats().get("x509_ca"):
        # a packaged app's Python may not know where this system keeps its certificates
        for path in _CA_FILES:
            if os.path.exists(path):
                ctx.load_verify_locations(path)
                break
    return ctx


def latest_version(timeout=6.0):
    """The latest release's version, like "2.8.0". Raises OSError or ValueError if it can't be found out."""
    from urllib.request import Request, urlopen
    req = Request(API, headers={"User-Agent": "FreeShape", "Accept": "application/vnd.github+json"})
    with urlopen(req, timeout=timeout, context=_context()) as r:
        data = json.loads(r.read(1_000_000).decode("utf-8"))
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if parse_version(tag) is None:
        raise ValueError("no release number in GitHub's answer")
    return str(tag).strip().lstrip("v")
