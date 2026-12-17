#!/usr/bin/env python3
"""Refresh host/android/links.json (latest JDK, cmdline-tools, Gradle, Android Gradle Plugin) from the vendors' own metadata.

  update_android_links.py --in host/android/links.json [--out FILE] [--offline FIXTURE_DIR]
  update_android_links.py --selftest

Fail-safe: if ANY component cannot be resolved, nothing is written and the exit code is 1. Other keys are kept as they are.
Offline mode reads the fixtures (repository2-3.xml, adoptium_location.txt, adoptium.sha256.txt, gradle_current.json,
gradle.sha256.txt, agp_metadata.xml) from a directory instead of the network.
"""
import argparse, datetime, json, math, os, re, sys, tempfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

SRC = {"repo": "https://dl.google.com/android/repository/repository2-3.xml",
       "jdk": "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jdk/hotspot/normal/eclipse",
       "gradle": "https://services.gradle.org/versions/current",
       "agp": "https://dl.google.com/dl/android/maven2/com/android/tools/build/gradle/maven-metadata.xml"}
FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "android"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "mgd-android-links/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode()


def redirect_location(url):
    try:
        urllib.request.build_opener(NoRedirect).open(urllib.request.Request(url, method="HEAD", headers={"User-Agent": "mgd-android-links/1"}), timeout=30)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
            return e.headers["Location"]
        raise
    raise RuntimeError("adoptium did not redirect")


class Source:
    def __init__(self, offline=None):
        self.dir = Path(offline) if offline else None

    def get(self, key, name, url):
        if self.dir:
            return (self.dir / name).read_text()
        return fetch(url)

    def adoptium_location(self):
        if self.dir:
            return (self.dir / "adoptium_location.txt").read_text().strip()
        return redirect_location(SRC["jdk"])


def semver_key(v):
    return tuple(int(x) for x in v.split("."))


def resolve(src, old):
    out = {}
    root = ET.fromstring(src.get("repo", "repository2-3.xml", SRC["repo"]))
    pkg = next(p for p in root.iter("remotePackage") if p.get("path") == "cmdline-tools;latest")
    arch = next(a for a in pkg.iter("archive") if a.findtext("host-os") == "linux")
    c = arch.find("complete")
    fn = c.findtext("url").strip()
    out["cmdline_tools"] = {**old.get("cmdline_tools", {}), "version": re.search(r"-(\d+)_latest", fn).group(1),
                            "mb": math.ceil(int(c.findtext("size")) / 1048576), "url": "https://dl.google.com/android/repository/" + fn,
                            "sha1": c.findtext("checksum").strip()}
    loc = src.adoptium_location()
    jf = loc.rsplit("/", 1)[1]
    sums = src.get("jdk", "adoptium.sha256.txt", loc + ".sha256.txt").split()
    ver = re.search(r"hotspot_([\d.]+)_\d+\.tar\.gz", jf).group(1)
    out["jdk"] = {**old.get("jdk", {}), "version": ver, "url": loc, "sha256": sums[0]}
    g = json.loads(src.get("gradle", "gradle_current.json", SRC["gradle"]))
    gsha = src.get("gradle", "gradle.sha256.txt", g["checksumUrl"]).split()[0]
    out["gradle"] = {**old.get("gradle", {}), "version": g["version"], "url": g["downloadUrl"], "sha256": gsha}
    vers = [v.text.strip() for v in ET.fromstring(src.get("agp", "agp_metadata.xml", SRC["agp"])).iter("version")]
    stable = [v for v in vers if re.fullmatch(r"\d+\.\d+\.\d+", v)]
    out["agp"] = {**old.get("agp", {}), "version": max(stable, key=semver_key)}
    for k, v in out.items():
        assert v.get("version") and (v.get("url", "https://x").startswith("https://")), k
        assert re.fullmatch(r"[0-9a-f]{40}", v["sha1"]) if k == "cmdline_tools" else True, k
        assert re.fullmatch(r"[0-9a-f]{64}", v["sha256"]) if k in ("jdk", "gradle") else True, k
    return out


def run(inp, outp, offline):
    old = json.loads(Path(inp).read_text())
    new = {**old, **resolve(Source(offline), old), "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    outp = Path(outp)
    fd, tmp = tempfile.mkstemp(dir=outp.parent, prefix=".links-")
    with os.fdopen(fd, "w") as f:
        json.dump(new, f, indent=1)
        f.write("\n")
    os.replace(tmp, outp)
    return new


def selftest():
    base = Path(__file__).resolve().parent.parent / "host" / "android" / "links.json"
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "out.json"
        new = run(base, out, FIXTURES)
        assert json.loads(out.read_text()) == new and new["agp"]["version"] == "9.5.3" and new["sdk_packages"], "resolve"
        (Path(d) / "empty").mkdir()
        bad = Path(d) / "bad.json"
        try:
            run(base, bad, Path(d) / "empty")
            raise SystemExit("fail-safe broken: empty fixtures did not fail")
        except (OSError, ET.ParseError, StopIteration, KeyError, AssertionError, ValueError):
            pass
        assert not bad.exists(), "fail-safe wrote output"
    print("LINKS_SELFTEST_OK")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--in", dest="inp")
    ap.add_argument("--out")
    ap.add_argument("--offline")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.inp:
        ap.error("--in is required")
    try:
        new = run(a.inp, a.out or a.inp, a.offline)
    except Exception as e:
        print("links NOT updated (%s: %s); the old file is unchanged" % (type(e).__name__, str(e)[:200]), file=sys.stderr)
        return 1
    print("links updated: jdk %s, cmdline-tools %s, gradle %s, agp %s" % (new["jdk"]["version"], new["cmdline_tools"]["version"], new["gradle"]["version"], new["agp"]["version"]))
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
