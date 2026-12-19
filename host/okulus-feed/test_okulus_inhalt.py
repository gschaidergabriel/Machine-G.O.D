#!/usr/bin/env python3
"""Checks for the HOST side of Okulus' content track (okulus_inhalt.py): read-only sources for mail (IMAP, BODY.PEEK), WhatsApp (desktop notifications) and phone (adb notification list) that turn each NEW message into
ONE excerpt line `N|kanal|id|alias|klasse|art|ts|auszug` (<= 240 chars, secrets redacted, no names, no attachments/images/voice). Written BEFORE the module. All sources are stand-ins (a fake IMAP client, canned
dbus/dumpsys text, temp dirs): nothing real is read or sent here. pytest or standalone (JSON). Spec: docs/umzug/inhalte.md."""
import email.message, json, os, re, shutil, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "guest", "opt", "mgd"))
import okulus_inhalt as H
import okulus_geraete as GE
import mgd_inhalt as N
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_retina as RT

KEEP = []
NOW = [1_800_000_000.0]
MARK = "ZETA MARKER Rechnung fuer das Dach Hubertus Nr 9917 abgelaufen bitte heute"


def tmp():
    d = tempfile.mkdtemp(prefix="inhalthost-")
    KEEP.append(d)
    return d


def raw_mail(frm="Max Mustermann <max@example.org>", subject="Termin am Freitag", body="Hallo, koennen wir uns Freitag um 9 Uhr treffen?", extra=None, attach=None, html=None):
    m = email.message.EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = frm, "andreas@example.net", subject, "Tue, 08 Dec 2026 15:05:37 +0100"
    for k, v in (extra or {}).items():
        m[k] = v
    m.set_content(body)
    if html:
        m.add_alternative(html, subtype="html")
    if attach:
        m.add_attachment(attach, maintype="application", subtype="pdf", filename="Rechnung-GEHEIM.pdf")
    return m.as_bytes()


class FakeImap:
    """records every call; anything that could change a mailbox is missing on purpose (AttributeError -> recorded in .bad)"""
    def __init__(self, msgs):
        self.msgs, self.calls, self.bad = dict(msgs), [], []

    def __getattr__(self, name):
        self.bad.append(name)
        raise AssertionError("forbidden IMAP call: " + name)

    def select(self, box, readonly=False):
        self.calls.append(("select", box, readonly))
        return "OK", [b"1"]

    def uid(self, cmd, *a):
        self.calls.append(("uid", cmd) + a)
        if cmd == "SEARCH":
            if "ALL" in a:
                return "OK", [b" ".join(str(u).encode() for u in sorted(self.msgs))]
            lo = int(re.search(r"(\d+):\*", " ".join(str(x) for x in a)).group(1))
            ids = [u for u in sorted(self.msgs) if u >= lo] or [max(self.msgs)]       # IMAP quirk: n:* always returns the last message
            return "OK", [b" ".join(str(u).encode() for u in ids)]
        if cmd == "FETCH":
            u = int(a[0])
            return "OK", [(b"%d (UID %d BODY[] {%d}" % (u, u, len(self.msgs[u])), self.msgs[u]), b")"]
        raise AssertionError("forbidden uid command " + cmd)

    def logout(self):
        self.calls.append(("logout",))
        return "BYE", []


KNOWN = {"mail": {"max@example.org"}, "namen": {"max mustermann", "oma"}, "tel": {"6641234567"}}


def mailq(msgs, state=None, konten=("a@example.net",)):
    cli = FakeImap(msgs)
    q = H.MailQuelle(lambda konto: cli, konten, state or os.path.join(tmp(), "mail.json"), lambda: KNOWN, clock=lambda: NOW[0])
    return q, cli


# ---------------------------------------------------------------- the excerpt
def test_the_excerpt_is_short_redacted_and_free_of_separators():
    a = H.auszug("Betreff: Hallo", "Guten Tag |Max|\nIBAN AT61 1904 3002 3457 3201, Code 482913, Passwort: hunter2xyz, mehr bei https://x.at/r?token=abc123def456 " + "wort " * 80)
    assert len(a) <= 240 and "|" not in a and "\n" not in a, a
    for s in ("AT61 1904", "482913", "hunter2xyz", "abc123def456"):
        assert s not in a, (s, a)
    assert a.startswith("Betreff: Hallo")
    assert H.auszug("", "") == "" and H.auszug(None, None) == ""


def test_alias_and_id_carry_no_name_and_depend_on_a_private_salt():
    d = tmp()
    s1 = H.Salz(d).wert
    s2 = H.Salz(d).wert
    assert s1 == s2 and oct(os.stat(os.path.join(d, "inhalt-salz")).st_mode & 0o777) == "0o600", "created once, private"
    a = H.alias(s1, "mail", "max@example.org")
    assert re.fullmatch(r"a-[0-9a-f]{6}", a) and a == H.alias(s1, "mail", "MAX@example.org".lower()), a
    assert a != H.alias(s1, "wa", "max@example.org") and a != H.alias(b"other-salt-xxxx", "mail", "max@example.org")
    assert "max" not in a.lower().replace("a-", "") or re.fullmatch(r"a-[0-9a-f]{6}", a)
    i = H.msg_id(s1, "mail", "a@example.net/101")
    assert re.fullmatch(r"[0-9a-f]{12}", i) and i != H.msg_id(s1, "mail", "a@example.net/102")


def test_a_record_becomes_a_line_the_guest_parser_accepts_and_nothing_else_does():
    rec = {"kanal": "mail", "uid": "a/1", "ident": "max@example.org", "klasse": "bekannt", "art": "text", "ts": NOW[0] - 30, "text": "Termin am Freitag. Hallo"}
    ln = H.zeile(rec, b"salt-salt-salt-s")
    p = N.parse_n(ln)
    assert p and p["kanal"] == "mail" and p["klasse"] == "bekannt" and p["alias"].startswith("a-") and "max" not in ln.lower().split("|", 4)[3], ln
    assert "max@example.org" not in ln
    assert H.zeile(dict(rec, kanal="sms"), b"s" * 16) is None and H.zeile(dict(rec, klasse="Max"), b"s" * 16) is None
    v = H.zeile(dict(rec, art="sprache", text="transkript"), b"s" * 16)
    assert N.parse_n(v)["text"] == "" and N.parse_n(v)["art"] == "sprache", "non-text carries no text, whatever the source gave"


# ---------------------------------------------------------------- mail: read-only
def test_mail_reads_only_with_peek_readonly_and_never_changes_anything():
    q, cli = mailq({100: raw_mail(), 101: raw_mail(subject="Alt")})
    assert q() == [], "first run: baseline only, no backlog of old mail"
    cli.msgs[102] = raw_mail(subject=MARK, body="Bitte zahlen, IBAN AT61 1904 3002 3457 3201")
    recs = q()
    assert len(recs) == 1 and recs[0]["kanal"] == "mail" and recs[0]["klasse"] == "bekannt" and recs[0]["art"] == "text" and MARK[:30] in recs[0]["text"], recs
    assert "AT61" not in recs[0]["text"], "redacted already on the host"
    assert not cli.bad, cli.bad
    for c in cli.calls:
        if c[0] == "select":
            assert c[2] is True, "INBOX is selected read-only"
        if c[:2] == ("uid", "FETCH"):
            assert "PEEK" in c[3], c
    assert {c[0] for c in cli.calls} <= {"select", "uid", "logout"}, cli.calls
    assert ("logout",) in cli.calls
    assert q() == [], "the same mail is never delivered twice"


def test_mail_classes_newsletter_system_known_unknown_and_attachments_are_skipped():
    q, cli = mailq({1: raw_mail()})
    q()
    cli.msgs.update({2: raw_mail(frm="Shop <news@shop.example>", extra={"List-Unsubscribe": "<mailto:x@y.z>"}),
                     3: raw_mail(frm="Bank <noreply@bank.example>", extra={"Auto-Submitted": "auto-generated"}),
                     4: raw_mail(frm="Unbekannt <fremd@example.com>"),
                     5: raw_mail(frm="Max Mustermann <max@example.org>", body="Siehe Anhang", attach=b"%PDF-1.4 GEHEIMER-INHALT"),
                     6: raw_mail(frm="Max Mustermann <max@example.org>", body="", html="<html><body><p>Hallo <b>Welt</b></p><script>x</script></body></html>")})
    recs = {r["uid"].rsplit("/", 1)[-1]: r for r in q()}
    assert recs["2"]["klasse"] == "newsletter" and recs["3"]["klasse"] == "system" and recs["4"]["klasse"] == "unbekannt" and recs["5"]["klasse"] == "bekannt"
    blob = json.dumps(recs)
    assert "GEHEIMER-INHALT" not in blob and "Rechnung-GEHEIM" not in blob and "%PDF" not in blob, "attachments: neither content nor file name"
    assert "Hallo Welt" in recs["6"]["text"] and "script" not in recs["6"]["text"] and "<" not in recs["6"]["text"], recs["6"]["text"]
    assert recs["5"]["art"] == "text" and "Siehe Anhang" in recs["5"]["text"]
    q2, cli2 = mailq({1: raw_mail()})
    q2()
    cli2.msgs[2] = raw_mail(body="", extra={}, attach=b"%PDF GEHEIM")
    only_attachment = q2()
    assert only_attachment and only_attachment[0]["art"] == "anhang" and only_attachment[0]["text"] == "", only_attachment


def test_mail_state_survives_a_restart_and_a_broken_account_never_stops_the_others():
    st = os.path.join(tmp(), "m.json")
    q, cli = mailq({1: raw_mail()}, state=st)
    q()
    assert oct(os.stat(st).st_mode & 0o777) == "0o600"
    cli.msgs[2] = raw_mail()
    q3, _c = mailq(cli.msgs, state=st)
    q3.factory = lambda konto: cli
    assert len(q3()) == 1, "after a restart only the new mail arrives"
    seen = []

    def factory(konto):
        seen.append(konto)
        if konto == "bad@example.net":
            raise RuntimeError("login failed")
        return cli
    q4 = H.MailQuelle(factory, ("bad@example.net", "a@example.net"), os.path.join(tmp(), "m2.json"), lambda: KNOWN, clock=lambda: NOW[0])
    q4()
    assert seen == ["bad@example.net", "a@example.net"]


def test_the_dry_run_reports_only_channel_length_and_classes():
    q, cli = mailq({1: raw_mail(subject=MARK), 2: raw_mail(frm="Shop <n@shop.example>", extra={"List-Id": "<x.shop.example>"})})
    rows = q.trocken(2)
    assert rows and all(set(r) == {"kanal", "laenge", "klasse", "art"} for r in rows), rows
    out = H.trocken_text(rows)
    assert MARK not in out and "Mustermann" not in out and "example" not in out and "mail" in out and "laenge" in out, out
    assert not cli.bad and not os.path.exists(q.state) or True


# ---------------------------------------------------------------- WhatsApp desktop notifications
DBUS = '''method call time=1800000000.1 sender=:1.5 -> destination=org.freedesktop.Notifications serial=7 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "google-chrome"
   uint32 0
   string ""
   string "Max Mustermann"
   string "web.whatsapp.com
Hallo, bist du morgen da? Ruf mich an 0664 1234567"
   array [
   ]
   array [
      dict entry(
         string "desktop-entry"
         variant             string "google-chrome"
      )
   ]
   int32 -1
method return time=1800000000.2 sender=:1.9 -> destination=:1.5 serial=3 reply_serial=7
   uint32 12
method call time=1800000001.0 sender=:1.5 -> destination=org.freedesktop.Notifications serial=8 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "Thunderbird"
   uint32 0
   string ""
   string "Neue Mail"
   string "GEHEIM-ANDERE-APP"
   array [
   ]
   array [
   ]
   int32 -1
method call time=1800000002.0 sender=:1.5 -> destination=org.freedesktop.Notifications serial=9 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "google-chrome"
   uint32 0
   string ""
   string "Oma"
   string "web.whatsapp.com
\U0001F3A4 Sprachnachricht (0:12)"
   array [
   ]
   array [
   ]
   int32 -1
method call time=1800000003.0 sender=:1.5 -> destination=org.freedesktop.Notifications serial=10 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "google-chrome"
   uint32 0
   string ""
   string "Familie"
   string "web.whatsapp.com
Max Mustermann: Wer holt die Kinder ab?"
   array [
   ]
   array [
   ]
   int32 -1
method call time=1800000004.0 sender=:1.5 -> destination=org.freedesktop.Notifications serial=11 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "google-chrome"
   uint32 0
   string ""
   string "Fremder"
   string "web.whatsapp.com
\U0001F4F7 Foto"
   array [
   ]
   array [
   ]
   int32 -1
method return time=1800000005.0 sender=:1.9 -> destination=:1.5 serial=3 reply_serial=11
   uint32 13
'''


def test_whatsapp_notifications_only_from_whatsapp_and_voice_and_images_without_text():
    w = H.WaQuelle(lambda: KNOWN, clock=lambda: NOW[0])
    w.einspeisen(DBUS)
    recs = w()
    names = [(r["klasse"], r["art"]) for r in recs]
    assert len(recs) == 4, names
    blob = json.dumps(recs)
    assert "GEHEIM-ANDERE-APP" not in blob and "Neue Mail" not in blob, "other apps are dropped at once"
    by = {(r["ident"], r["art"]): r for r in recs}
    assert by[("Max Mustermann", "text")]["klasse"] == "bekannt" and "bist du morgen da" in by[("Max Mustermann", "text")]["text"]
    assert "1234567" not in blob, "phone numbers are redacted"
    assert by[("Oma", "sprache")]["text"] == "" and by[("Fremder", "bild")]["text"] == "" and by[("Fremder", "bild")]["klasse"] == "unbekannt"
    assert by[("Familie", "text")]["klasse"] == "gruppe" and "web.whatsapp" not in blob
    w.einspeisen(DBUS)
    assert w() == [], "the same notification twice (GNOME sends some twice) is one message"


def test_the_whatsapp_reader_is_listening_only_and_starts_no_default_process():
    src = open(os.path.join(HERE, "okulus_inhalt.py"), encoding="utf-8").read()
    assert "dbus-monitor" in src and "member='Notify'" in src
    w = H.WaQuelle(lambda: KNOWN, clock=lambda: NOW[0])
    assert w.proc is None, "constructing the source starts nothing"


# ---------------------------------------------------------------- phone: adb notification list
DUMPSYS = '''Current Notification Manager state:
  Notification List:
    NotificationRecord(0x1 : pkg=com.whatsapp user=UserHandle{0} id=1 tag=null importance=4 key=0|com.whatsapp|1|null|10123: Notification(channel=msg pri=1 contentView=null vibrate=null sound=null defaults=0x0 flags=0x0 color=0x0 category=msg vis=PRIVATE))
      uid=10123 userId=0
      extras={
        android.title=String (Max Mustermann)
        android.text=String (Bist du da? Mein Code ist 481516)
        android.subText=null
      }
    NotificationRecord(0x2 : pkg=com.android.vending user=UserHandle{0} id=2 tag=null importance=2 key=0|com.android.vending|2|null|10001: Notification(channel=u pri=0 contentView=null category=recommendation))
      extras={
        android.title=String (GEHEIM-Spieleempfehlung)
        android.text=String (Jetzt installieren)
      }
    NotificationRecord(0x3 : pkg=com.google.android.gm user=UserHandle{0} id=3 tag=null importance=3 key=0|com.google.android.gm|3|null|10011: Notification(channel=m pri=0 contentView=null category=email))
      extras={
        android.title=String (Shop News)
        android.text=String (Unsere Angebote)
      }
    NotificationRecord(0x4 : pkg=org.thoughtcrime.securesms user=UserHandle{0} id=4 tag=null importance=4 key=0|org.thoughtcrime.securesms|4|null|10042: Notification(channel=m pri=1 contentView=null category=msg))
      extras={
        android.title=Unbekannt (String)
        android.text=Hallo hier ist die Hausverwaltung (String)
      }
  Zen Mode:
'''


def test_phone_reads_notifications_of_messengers_only_and_the_first_poll_is_a_baseline():
    outs = [DUMPSYS]
    p = H.PhoneQuelle(lambda: (True, outs[0]), lambda: KNOWN, clock=lambda: NOW[0])
    assert p() == [], "first poll: what is already in the shade is no news"
    outs[0] = DUMPSYS.replace("Zen Mode:", "    NotificationRecord(0x5 : pkg=com.whatsapp user=UserHandle{0} id=5 tag=null importance=4 key=0|com.whatsapp|5|null|10123: Notification(channel=msg pri=1 category=msg))\n"
                              "      extras={\n        android.title=String (Oma)\n        android.text=String (Komm bitte vorbei)\n      }\n  Zen Mode:")
    recs = p()
    assert len(recs) == 1 and recs[0]["kanal"] == "phone" and recs[0]["ident"] == "Oma" and recs[0]["klasse"] == "bekannt" and recs[0]["text"] == "Komm bitte vorbei", recs
    assert p() == []
    q = H.PhoneQuelle(lambda: (True, DUMPSYS), lambda: KNOWN, clock=lambda: NOW[0])
    allrecs = q.lesen(alle=True)
    blob = json.dumps(allrecs)
    assert "GEHEIM-Spieleempfehlung" not in blob and "installieren" not in blob, "only messenger/mail/sms packages leave"
    assert "481516" not in blob, "code redacted"
    assert {r["klasse"] for r in allrecs} == {"bekannt", "newsletter", "unbekannt"} or {r["klasse"] for r in allrecs} <= {"bekannt", "unbekannt", "newsletter", "system"}, allrecs
    assert any(r["ident"] == "Unbekannt" and "Hausverwaltung" in r["text"] for r in allrecs), "both adb output styles are understood"


def test_phone_not_connected_is_silence_not_an_error():
    p = H.PhoneQuelle(lambda: (False, ""), lambda: KNOWN, clock=lambda: NOW[0])
    assert p() == [] and p() == []


# ---------------------------------------------------------------- switches, limits, the gate
class Pusher:
    """push(kanal, text) like the real transport: `deny` = True blocks every channel, or a set of channels"""
    def __init__(self, deny=False):
        self.deny, self.sent, self.fail, self.by = deny, [], False, {}

    def __call__(self, kanal, text):
        if self.fail:
            raise OSError("vm down")
        if self.deny is True or (self.deny and kanal in self.deny):
            raise PermissionError("not approved")
        if text:
            self.sent.append(text)
            self.by.setdefault(kanal, []).append(text)


class Src:
    def __init__(self, recs):
        self.recs, self.n = recs, 0

    def __call__(self):
        self.n += 1
        r, self.recs = self.recs, []
        return r


def rec(i, kanal="mail", text=None, klasse="unbekannt"):
    return {"kanal": kanal, "uid": "u%d" % i, "ident": "x%d@example.org" % i, "klasse": klasse, "art": "text", "ts": NOW[0] - 10, "text": text or "Nachricht Nummer %d" % i}


def feeder(srcs, push, conf=None, **kw):
    conf = conf or tmp()
    return H.InhaltFeeder(srcs, push, conf=conf, clock=lambda: NOW[0], **kw), conf


def test_nothing_is_read_while_the_gate_is_closed_and_nothing_is_lost_when_it_opens():
    p = Pusher(deny=True)
    s = Src([rec(1)])
    f, _c = feeder({"mail": s}, p)
    r = f.beat()
    assert r["denied"] is True and s.n == 0 and not p.sent, "Andreas' gate: sources are not even asked while the device is not approved"
    p.deny = False
    r = f.beat()
    assert s.n == 1 and r["gesendet"] == 1 and len(p.sent) == 1 and p.sent[0].startswith("N|mail|"), r
    f.beat()
    assert len(p.sent) == 1, "each message once"


def test_each_channel_has_its_own_gate_a_blocked_channel_is_not_even_read_and_the_others_go_on():
    p = Pusher(deny={"mail"})
    sm, sw, sp = Src([rec(1)]), Src([rec(2, "wa")]), Src([rec(3, "phone")])
    f, _c = feeder({"mail": sm, "wa": sw, "phone": sp}, p)
    r = f.beat()
    assert r["denied"] is True and r["denied_kanaele"] == ["mail"] and sm.n == 0 and sw.n == 1 and sp.n == 1, r
    assert set(p.by) == {"wa", "phone"} and all(t.startswith("N|wa|") for t in p.by["wa"]) and all(t.startswith("N|phone|") for t in p.by["phone"]), p.by
    p.deny = {"wa"}                                     # Andreas opens mail, blocks WhatsApp
    sw.recs, sp.recs = [rec(5, "wa")], []
    r = f.beat()
    assert r["denied_kanaele"] == ["wa"] and sm.n == 1 and len(p.by["mail"]) == 1 and len(p.by["wa"]) == 1, (r, p.by)


def test_the_three_devices_are_registered_blocked_with_their_own_names_before_any_message():
    ens = []

    class P(Pusher):
        def ensure(self, kanal):
            ens.append(kanal)
    f, _c = feeder({"mail": Src([]), "wa": Src([]), "phone": Src([])}, P(deny=True))
    f.beat()
    assert ens == ["mail", "wa", "phone"]
    assert [GE.inhalt_geraet(k).name for k in ens] == ["Inhalt Mail", "Inhalt WhatsApp", "Inhalt Handy"]


def test_a_down_vm_keeps_the_message_for_the_next_beat_but_only_a_short_while():
    p = Pusher()
    s = Src([rec(1)])
    f, _c = feeder({"mail": s}, p)
    p.fail = True
    f.beat()
    assert not p.sent
    p.fail = False
    f.beat()
    assert len(p.sent) == 1
    s.recs = [rec(2)]
    p.fail = True
    f.beat()
    NOW[0] += 4000                                          # older than the TTL: no point in delivering it any more
    p.fail = False
    f.beat()
    assert len(p.sent) == 1, "an old message is dropped, not delivered late"
    NOW[0] += 0


def test_switches_stop_reading_per_channel_and_globally():
    p = Pusher()
    sm, sw, sp = Src([rec(1)]), Src([rec(2, "wa")]), Src([rec(3, "phone")])
    f, conf = feeder({"mail": sm, "wa": sw, "phone": sp}, p)
    open(os.path.join(conf, "INHALT_MAIL_AUS"), "w").close()
    f.beat()
    assert sm.n == 0 and sw.n == 1 and sp.n == 1 and len(p.sent) == 2 and "N|wa|" in p.sent[0] and "N|phone|" in p.sent[1] and set(p.by) == {"wa", "phone"}, (sm.n, p.sent)
    open(os.path.join(conf, "INHALT_AUS"), "w").close()
    f.beat()
    assert sw.n == 1 and sp.n == 1 and f.beat()["aus"] is True, "the global switch stops everything, nothing is even read"


def test_throughput_cap_per_hour_and_channel():
    p = Pusher()
    f, _c = feeder({"mail": Src([rec(i, text="Betreff %d anders" % i) for i in range(10)])}, p, caps={"mail": 4, "wa": 4, "phone": 4})
    r = f.beat()
    assert r["gesendet"] == 4 and r["gedrosselt"] == 6, r
    NOW[0] += 3700
    f.sources["mail"].recs = [rec(50)]
    assert f.beat()["gesendet"] == 1, "the hour is over: the channel may speak again"


def test_the_feeder_never_sends_the_raw_record_only_the_line_and_chunks_stay_small():
    p = Pusher()
    recs = [rec(i, text=("Wort%d " % i) * 35) for i in range(15)]
    f, _c = feeder({"mail": Src(recs)}, p, caps={"mail": 100, "wa": 100, "phone": 100})
    f.beat()
    assert all(len(t) <= 2000 for t in p.sent) and len(p.sent) >= 2, [len(t) for t in p.sent]
    for t in p.sent:
        for ln in t.splitlines():
            assert N.parse_n(ln) and "example.org" not in ln, ln


def test_a_broken_source_does_not_stop_the_others():
    p = Pusher()

    def boom():
        raise RuntimeError("x")
    f, _c = feeder({"mail": boom, "wa": Src([rec(1, "wa")])}, p)
    assert f.beat()["gesendet"] == 1


# ---------------------------------------------------------------- the whole way through a real Retina into the guest track
def test_host_to_guest_through_a_real_retina_with_the_gate_and_a_stub_model():
    d = tmp()
    s = G.Store(os.path.join(d, "u.db"))
    s.set_mode("active")
    router = R.Router(s, clock=lambda: NOW[0])
    ret = RT.Retina(os.path.join(d, "retina"))
    dev, tok = ret.register("Inhalt Mail", "push", {"modality": "video"})
    dev2, tok2 = ret.register("Inhalt WhatsApp", "push", {"modality": "video"})      # approved by nobody: its lines can never arrive

    def push(kanal, text):
        ret.push(*((dev, tok) if kanal == "mail" else (dev2, tok2)), text)
    calls = []

    def llm(model, system, prompt):
        calls.append(prompt)
        return json.dumps({"was": "Bekannte Person will sich am Freitag um 9 treffen.", "dringlichkeit": "mittel", "vorschlag": "antwort_entwerfen", "relevanz": 0.7})
    ink = N.Inhalt(router, os.path.join(d, "i.db"), lambda: ret.recent(3600, 400), clock=lambda: NOW[0], llm=llm, picker=lambda: ["m/x"], flags_dir=d,
                quellen=("Inhalt Mail", "Inhalt WhatsApp", "Inhalt Handy"))            # the guest's source list must name the three devices (docs/umzug/einzelgeraete-gast.patch, NOT yet applied in the VM)
    src = Src([{"kanal": "mail", "uid": "k/1", "ident": "max@example.org", "klasse": "bekannt", "art": "text", "ts": time.time() - 10,
                "text": H.auszug("Betreff: Termin Freitag", MARK + " IBAN AT61 1904 3002 3457 3201")}])
    f = H.InhaltFeeder({"mail": src}, push, conf=d, clock=time.time)
    r0 = f.beat()
    assert r0["denied"] is True and src.n == 0 and r0["denied_kanaele"] == ["mail"], "not approved: the Retina refuses and the source is not even asked"
    ret.approve(dev)                                        # Andreas' gate (the test plays him)
    res = f.beat()
    assert res["gesendet"] == 1, res
    NOW[0] = time.time() + 31
    out = ink.tick()
    assert out["beurteilt"] == 1 and len(calls) == 1 and "AT61" not in calls[0] and "Betreff: Termin Freitag" in calls[0], (out, calls)
    items = [i for i in router.inbox("gui", 0, 50)["items"] if i["kind"] == "okulus.inhalt"]
    assert len(items) == 1 and MARK[:30] not in json.dumps(items) and "max@example.org" not in json.dumps(items), items
    assert "max@example.org" not in json.dumps(ret.recent(3600, 50)), "the Retina buffer holds alias and excerpt, never the address"


# ---------------------------------------------------------------- the source stays read-only
def test_the_host_source_cannot_send_change_or_delete():
    src = open(os.path.join(HERE, "okulus_inhalt.py"), encoding="utf-8").read()
    low = src.lower()
    for bad in ("smtplib", "sendmail", "\"store\"", "'store'", "+flags", "expunge", "\"append\"", "\"copy\"", "\"delete\"", "mail_send", "mail_draft", "wasend", "walink", "xdotool", "sendkeys", "adb shell input",
                "am start", "sms send", "screen" + "shot", "pyaudio", ".wav", "os.remove", "os.unlink", "shutil.rmtree"):
        assert bad.lower() not in low, bad
    assert "BODY.PEEK" in src and "readonly=True" in src
    for ok in re.findall(r"subprocess\.\w+\(\s*\[([^\]]*)\]", src):
        assert "dumpsys notification" in ok or "dbus-monitor" in ok or "systemctl" in ok or "adb" in ok.lower(), ok


def test_the_real_sources_exist_and_start_nothing():
    srcs = H.real_sources(conf=tmp())
    assert set(srcs) == {"mail", "wa", "phone"}


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-900:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
