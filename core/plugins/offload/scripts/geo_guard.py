#!/usr/bin/env python3
"""PreToolUse guard: geodata never leaves this device.

Runs before chatgpt_ask and grid_ask. If the request text looks like location data (coordinate pairs,
degree/minute notation, geo: URIs, or words such as GPS, geodata, location, latitude) the call is
denied and the model is told to redo it without location data. A heuristic: it cannot catch every
form of location data. There is deliberately no off switch. Unreadable input is let through.
"""
import json
import re
import sys

PATTERNS = [
    re.compile(r"-?\d{1,3}\.\d{3,}\s*[,;/ ]\s*-?\d{1,3}\.\d{3,}"),
    re.compile(r"\d{1,3}\s*°\s*\d{1,2}\s*['′’]"),
    re.compile(r"\bgeo:-?\d", re.I),
    re.compile(r"geodat|\bgps\b|geolocat|geotag|latitude|longitude|koordinat|breitengrad|laengengrad|längengrad|"
               r"\bstandort|aufenthaltsort|location data|exif.{0,12}(gps|location|ort)", re.I),
]


def flatten(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from flatten(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from flatten(x)


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
        text = "\n".join(flatten(data.get("tool_input", {})))
    except Exception:
        return
    for pat in PATTERNS:
        if pat.search(text):
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny",
                "permissionDecisionReason": "Geodata never leaves this device. The request looks like it contains "
                "location data (coordinates, GPS, location). Redo it without any location data, or do the work yourself."}}))
            return


if __name__ == "__main__":
    main()
