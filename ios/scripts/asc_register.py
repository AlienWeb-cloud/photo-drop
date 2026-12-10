"""Register Photo Drop's two bundle IDs with App Groups switched on (App Store Connect API).

Idempotent: an identifier that already exists is left as is. Uses the owner's ASC API key
through ~/.claude/skills/app-store-upload/scripts/asc_query.py (never prints key material).

    python3 scripts/asc_register.py
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".claude/skills/app-store-upload/scripts"))
from asc_query import token, get  # noqa: E402

API = "https://api.appstoreconnect.apple.com"
IDS = [("au.com.alienwebdesign.photodrop", "Photo Drop"),
       ("au.com.alienwebdesign.photodrop.share", "Photo Drop Share")]


def post(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + token(),
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


for ident, name in IDS:
    found = get("/v1/bundleIds?filter[identifier]=%s&limit=5" % ident).get("data", [])
    found = [b for b in found if b["attributes"]["identifier"] == ident]
    if found:
        bid = found[0]["id"]
        print("exists  ", ident, bid)
    else:
        code, d = post("/v1/bundleIds", {"data": {"type": "bundleIds", "attributes": {
            "identifier": ident, "name": name, "platform": "IOS"}}})
        if code != 201:
            sys.exit("bundleId %s: HTTP %s %s" % (ident, code, json.dumps(d.get("errors", d))[:400]))
        bid = d["data"]["id"]
        print("created ", ident, bid)
    caps = get("/v1/bundleIds/%s/bundleIdCapabilities" % bid).get("data", [])
    if any(c["attributes"]["capabilityType"] == "APP_GROUPS" for c in caps):
        print("        APP_GROUPS already on")
        continue
    code, d = post("/v1/bundleIdCapabilities", {"data": {
        "type": "bundleIdCapabilities", "attributes": {"capabilityType": "APP_GROUPS"},
        "relationships": {"bundleId": {"data": {"type": "bundleIds", "id": bid}}}}})
    print("        APP_GROUPS", "on" if code == 201 else "HTTP %s %s" % (code, json.dumps(d.get("errors", d))[:300]))
