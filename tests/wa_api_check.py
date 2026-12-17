#!/usr/bin/env python3
"""Acceptance for the full WhatsApp gateway API (host/baileys/wa_api.mjs). Prints WA-API-PASS only if every check holds."""
import json, os, subprocess, sys
B = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "host/baileys"); bad = []
JS = """import {buildMessage, checkAllowed, ROUTES} from './wa_api.mjs';
const o = {};
o.text = buildMessage('text', {text: 'hi'});
o.reply = buildMessage('text', {text: 'yes', quoted: {key: {id: 'A1', remoteJid: 'x@s.whatsapp.net'}}});
o.react = buildMessage('reaction', {key: {id: 'A1'}, emoji: 'ok'});
o.ptt = buildMessage('voice', {buffer: Buffer.from('x')});
o.image = buildMessage('image', {buffer: Buffer.from('x'), caption: 'c'});
o.doc = buildMessage('document', {buffer: Buffer.from('x'), fileName: 'a.pdf', mimetype: 'application/pdf'});
o.poll = buildMessage('poll', {name: 'q', values: ['a', 'b']});
o.loc = buildMessage('location', {lat: 1.5, lon: 2.5});
o.edit = buildMessage('edit', {key: {id: 'A1'}, text: 'new'});
o.del = buildMessage('delete', {key: {id: 'A1'}});
o.ok = checkAllowed('a@s.whatsapp.net', ['a@s.whatsapp.net']);
o.no = checkAllowed('b@s.whatsapp.net', ['a@s.whatsapp.net']);
o.routes = ROUTES;
console.log(JSON.stringify(o));"""
try:
    r = subprocess.run(["node", "--input-type=module", "-e", JS], cwd=B, capture_output=True, text=True, timeout=30)
    o = json.loads(r.stdout.strip().splitlines()[-1])
    for k, n in (("text", "hi"), ("reply", "yes"), ("react", "text"), ("ptt", "ptt"), ("image", "caption"), ("doc", "fileName"), ("poll", "poll"), ("loc", "degreesLatitude"), ("edit", "edit"), ("del", "delete")):
        if n not in json.dumps(o.get(k)): bad.append(f"buildMessage {k} lacks {n}")
    if o["ptt"].get("ptt") is not True or "opus" not in o["ptt"].get("mimetype", ""): bad.append("voice note must be ptt true with opus mimetype")
    if o["ok"] is not True or o["no"] is not False: bad.append("allow list check wrong")
    for p in ("/status", "/send", "/inbox", "/read", "/presence", "/groups", "/media", "/contacts"):
        if p not in o["routes"]: bad.append(f"route {p} missing")
except Exception as e: bad.append(f"node run: {e!r} {locals().get('r') and r.stderr[-200:]}")
print("\n".join(bad) if bad else "WA-API-PASS"); sys.exit(1 if bad else 0)
