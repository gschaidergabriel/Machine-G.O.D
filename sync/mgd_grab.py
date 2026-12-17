#!/usr/bin/python3
"""One-shot grab of THIS machine's own screen through the ScreenCast portal (GNOME Wayland), for the Desk's Ctrl+Z.
Used by mgd_shot.py when no feed socket exists. Prints "W H\\n" + raw BGRA to stdout, nothing touches the disk but the portal restore token.
The first run shows the system's own "share screen" dialog once (the owner must click it); the token (mode 600) makes later runs silent.
Off switch: file ~/.local/share/mgd/SHOT_OFF. Exit codes: 0 ok, 3 declined, 4 switched off, 1 other.
"""
import os, sys, uuid
from pathlib import Path
import gi
gi.require_version("Gio", "2.0"); gi.require_version("GLib", "2.0"); gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst

HOME = Path(os.environ.get("MGD_SHOT_HOME", "~/.local/share/mgd")).expanduser()
TOKEN, OFF = HOME / "shot_restore_token", HOME / "SHOT_OFF"
PORTAL = ("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop")
SC = "org.freedesktop.portal.ScreenCast"


def request(conn, method, build, wait=120):
    token = "mgdshot_" + uuid.uuid4().hex[:12]
    path = "/org/freedesktop/portal/desktop/request/%s/%s" % (conn.get_unique_name()[1:].replace(".", "_"), token)
    loop, out = GLib.MainLoop(), {}
    def on(c, s, p, i, sig, params):
        out["r"] = params.unpack(); loop.quit()
    sub = conn.signal_subscribe(PORTAL[0], "org.freedesktop.portal.Request", "Response", path, None, Gio.DBusSignalFlags.NONE, on)
    GLib.timeout_add_seconds(wait, loop.quit)
    try:
        conn.call_sync(PORTAL[0], PORTAL[1], SC, method, build(token), GLib.VariantType("(o)"), Gio.DBusCallFlags.NONE, -1, None)
        loop.run()
    finally:
        conn.signal_unsubscribe(sub)
    return out.get("r", (99, {}))


def main():
    if OFF.exists():
        return 4
    conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    code, res = request(conn, "CreateSession", lambda t: GLib.Variant("(a{sv})", ({"handle_token": GLib.Variant("s", t), "session_handle_token": GLib.Variant("s", "mgdshot_" + uuid.uuid4().hex[:12])},)))
    if code:
        return 1
    session = res["session_handle"]
    saved = TOKEN.read_text().strip() if TOKEN.exists() else None
    def select(t):
        o = {"handle_token": GLib.Variant("s", t), "types": GLib.Variant("u", 1), "multiple": GLib.Variant("b", False), "cursor_mode": GLib.Variant("u", 1), "persist_mode": GLib.Variant("u", 2)}
        if saved:
            o["restore_token"] = GLib.Variant("s", saved)
        return GLib.Variant("(oa{sv})", (session, o))
    if request(conn, "SelectSources", select)[0]:
        return 1
    code, res = request(conn, "Start", lambda t: GLib.Variant("(osa{sv})", (session, "", {"handle_token": GLib.Variant("s", t)})))
    if code == 1:
        return 3
    if code:
        return 1
    if res.get("restore_token"):
        HOME.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd = os.open(TOKEN, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); os.write(fd, res["restore_token"].encode()); os.close(fd)
    node = res["streams"][0][0]
    ret, fds = conn.call_with_unix_fd_list_sync(PORTAL[0], PORTAL[1], SC, "OpenPipeWireRemote", GLib.Variant("(oa{sv})", (session, {})), GLib.VariantType("(h)"), Gio.DBusCallFlags.NONE, -1, None, None)
    Gst.init(None)
    pipe = Gst.parse_launch("pipewiresrc fd=%d path=%d always-copy=true ! videoconvert ! video/x-raw,format=BGRA ! appsink name=s max-buffers=1 drop=true sync=false" % (fds.get(ret.unpack()[0]), node))
    sink = pipe.get_by_name("s")
    pipe.set_state(Gst.State.PLAYING)
    sample = sink.emit("try-pull-sample", 8 * Gst.SECOND)
    status = 1
    if sample:
        st = sample.get_caps().get_structure(0); w, h = st.get_value("width"), st.get_value("height")
        raw = sample.get_buffer().extract_dup(0, sample.get_buffer().get_size()); stride = len(raw) // h
        if stride != 4 * w:
            raw = b"".join(raw[y * stride:y * stride + 4 * w] for y in range(h))
        sys.stdout.buffer.write(b"%d %d\n" % (w, h) + raw); sys.stdout.buffer.flush(); status = 0
    pipe.set_state(Gst.State.NULL)
    try:
        conn.call_sync(PORTAL[0], session, "org.freedesktop.portal.Session", "Close", None, None, Gio.DBusCallFlags.NONE, -1, None)
    except GLib.Error:
        pass
    return status


if __name__ == "__main__":
    sys.exit(main())
