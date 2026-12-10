"""TestFlight for Photo Drop: make the internal group (all builds) and add ONE tester by email.

Adds only the email given (default: the owner's TestFlight Apple ID). Adding an existing
betaTester id to a new app's group returns 409, so the tester is created by email with the
group relationship (memory: testflight-internal-tester-409-create-by-email). Idempotent.

    python3 scripts/asc_testflight.py            # group + owner as tester, then state
    python3 scripts/asc_testflight.py --status   # builds + tester state only
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".claude/skills/app-store-upload/scripts"))
from asc_query import token, get  # noqa: E402

API = "https://api.appstoreconnect.apple.com"
APP_ID = "6845398382"                       # Photo Drop (au.com.alienwebdesign.photodrop)
GROUP = "Internal"
TESTER = {"email": "angus.lewington@icloud.com", "firstName": "Angus", "lastName": "Lewington"}


def post(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + token(),
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def status():
    builds = get("/v1/builds?filter[app]=%s&sort=-uploadedDate&limit=5" % APP_ID).get("data", [])
    for b in builds:
        a = b["attributes"]
        print("build", a.get("version"), a.get("processingState"), "uploaded", (a.get("uploadedDate") or "")[:19],
              "encryption", a.get("usesNonExemptEncryption"))
    if not builds:
        print("no builds yet")
    for t in get("/v1/betaTesters?filter[apps]=%s&limit=20" % APP_ID).get("data", []):
        a = t["attributes"]
        print("tester", a.get("email"), "state", a.get("state"))


if "--status" not in sys.argv:
    groups = get("/v1/apps/%s/betaGroups?limit=20" % APP_ID).get("data", [])
    g = next((x for x in groups if x["attributes"]["name"] == GROUP), None)
    if g:
        gid = g["id"]
        print("group exists", gid)
    else:
        code, d = post("/v1/betaGroups", {"data": {"type": "betaGroups", "attributes": {
            "name": GROUP, "isInternalGroup": True, "hasAccessToAllBuilds": True},
            "relationships": {"app": {"data": {"type": "apps", "id": APP_ID}}}}})
        if code != 201:
            sys.exit("group: HTTP %s %s" % (code, json.dumps(d.get("errors", d))[:400]))
        gid = d["data"]["id"]
        print("group created", gid)
    have = [t["attributes"].get("email") for t in get("/v1/betaGroups/%s/betaTesters?limit=50" % gid).get("data", [])]
    if TESTER["email"] in have:
        print("tester already in group", TESTER["email"])
    else:
        code, d = post("/v1/betaTesters", {"data": {"type": "betaTesters", "attributes": TESTER,
                       "relationships": {"betaGroups": {"data": [{"type": "betaGroups", "id": gid}]}}}})
        print("tester add", TESTER["email"], "HTTP", code,
              "" if code == 201 else json.dumps(d.get("errors", d))[:300])
status()
