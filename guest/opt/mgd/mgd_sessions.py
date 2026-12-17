#!/usr/bin/env python3
"""Named Machine God sessions for the GUI. Reads JSONL transcripts, keeps a small registry, builds argv."""
import json
import os
import re
import uuid
import time
from pathlib import Path


ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{3,}$")


def slug(cwd: str) -> str:
    """Every char that is not ASCII letter/digit becomes '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


class Sessions:
    def __init__(self, registry_path: str, projects_dir: str, cwd: str, now=None):
        self.registry_path = registry_path
        self.projects_dir = projects_dir
        self.cwd = cwd
        self._now = now or time.time
        self._slug = slug(cwd)
        self._transcript_dir = os.path.join(projects_dir, self._slug)

    def _read_registry(self):
        try:
            with open(self.registry_path, "r") as f:
                data = json.load(f)
            if not isinstance(data, dict) or data.get("v") != 1:
                return []
            entries = data.get("entries", [])
            if not isinstance(entries, list):
                return []
            valid = []
            for e in entries:
                if not isinstance(e, dict):
                    continue
                key = e.get("key")
                name = e.get("name")
                if not isinstance(key, str) or not key:
                    continue
                if not isinstance(name, str):
                    continue
                valid.append({
                    "key": key,
                    "name": name,
                    "id": e.get("id") if isinstance(e.get("id"), str) else None,
                    "created": e.get("created") if isinstance(e.get("created"), (int, float)) else 0,
                    "opened_at": e.get("opened_at") if isinstance(e.get("opened_at"), (int, float)) else None,
                    "rename": e.get("rename") if isinstance(e.get("rename"), str) else None
                })
            return valid
        except Exception:
            return []

    def _write_registry(self, entries):
        os.makedirs(os.path.dirname(self.registry_path), exist_ok=True)
        tmp = self.registry_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"v": 1, "entries": entries}, f)
        os.replace(tmp, self.registry_path)

    def _validate_name(self, name):
        if not isinstance(name, str):
            raise ValueError("name must be str")
        name = name.strip()
        if not (1 <= len(name) <= 80):
            raise ValueError("name length")
        if any(ord(c) < 0x20 for c in name):
            raise ValueError("name control char")
        if name.startswith("-"):
            raise ValueError("name starts with dash")
        return name

    def _transcript_name(self, path):
        """Extract name from transcript: last custom-title, else first user message, else default."""
        name = None
        try:
            size = os.path.getsize(path)
            read_size = min(64 * 1024, size)
            with open(path, "rb") as f:
                head_bytes = f.read(read_size)
            if size > 64 * 1024:
                with open(path, "rb") as f:
                    f.seek(max(0, size - 64 * 1024))
                    tail_bytes = f.read()
            else:
                tail_bytes = b""
            head = head_bytes.decode("utf-8", "replace")
            tail = tail_bytes.decode("utf-8", "replace")
            content = head + tail
        except Exception:
            return None

        for line in content.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            if obj.get("type") == "custom-title" and isinstance(obj.get("customTitle"), str):
                title = obj["customTitle"].strip()
                if title:
                    name = " ".join(title.split())
            elif name is None and obj.get("type") == "user":
                msg = obj.get("message")
                if isinstance(msg, dict):
                    content_val = msg.get("content")
                    if isinstance(content_val, str):
                        text = content_val.strip()
                        if text:
                            name = " ".join(text.split())
                    elif isinstance(content_val, list):
                        for block in content_val:
                            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                                text = block["text"].strip()
                                if text:
                                    name = " ".join(text.split())
                                break
        if name is None:
            return None
        if len(name) > 60:
            name = name[:60]
        return name

    def _list_transcripts(self):
        """Return list of (id, name, mtime) for valid transcript files."""
        results = []
        try:
            for entry in os.scandir(self._transcript_dir):
                if not entry.is_file() or not entry.name.endswith(".jsonl"):
                    continue
                tid = entry.name[:-6]
                if not ID_RE.match(tid):
                    continue
                try:
                    st = entry.stat()
                except Exception:
                    continue
                name = self._transcript_name(entry.path)
                if name is None:
                    name = f"Session {tid[:8]}"
                results.append((tid, name, st.st_mtime))
        except OSError:
            pass
        return results

    def _sync(self, entries, transcripts):
        """Apply binding and rename clearing. Returns True if entries were modified."""
        transcript_map = {tid: (name, mtime) for tid, name, mtime in transcripts}
        bound_transcript_ids = set()
        for e in entries:
            if e.get("id"):
                bound_transcript_ids.add(e["id"])

        changed = False

        # Binding: pending entries with opened_at bind to matching transcripts
        for e in entries:
            if e.get("id") is None and e.get("opened_at") is not None:
                target_name = e["name"]
                candidates = []
                for tid, (tname, mtime) in transcript_map.items():
                    if tid in bound_transcript_ids:
                        continue
                    if tname == target_name and mtime >= e["opened_at"] - 5:
                        candidates.append((mtime, tid))
                if candidates:
                    candidates.sort(reverse=True)
                    _, best_tid = candidates[0]
                    e["id"] = best_tid
                    bound_transcript_ids.add(best_tid)
                    changed = True

        # Clear rename field when transcript title matches
        for e in entries:
            if e.get("rename") and e.get("id") in transcript_map:
                if transcript_map[e["id"]][0] == e["rename"]:
                    e["rename"] = None
                    changed = True

        return changed

    def list(self):
        """Return list of dicts: key, id, name, updated, pending. Newest first by updated."""
        entries = self._read_registry()
        transcripts = self._list_transcripts()

        transcript_map = {tid: (name, mtime) for tid, name, mtime in transcripts}
        if self._sync(entries, transcripts):
            self._write_registry(entries)
        bound_transcript_ids = {e["id"] for e in entries if e.get("id")}   # after the sync: a transcript bound just now is listed once

        # Build output list
        out = []
        for e in entries:
            key = e["key"]
            tid = e.get("id")
            if tid and tid in transcript_map:
                name = e.get("rename") or transcript_map[tid][0]
                updated = transcript_map[tid][1]
            else:
                name = e.get("rename") or e["name"]
                updated = e.get("opened_at") or e["created"]
            pending = tid is None
            out.append({
                "key": key,
                "id": tid,
                "name": name,
                "updated": updated,
                "pending": pending
            })

        # Add unbound transcripts
        for tid, name, mtime in sorted(transcripts, key=lambda x: x[2], reverse=True):
            if tid not in bound_transcript_ids:
                out.append({
                    "key": tid,
                    "id": tid,
                    "name": name,
                    "updated": mtime,
                    "pending": False
                })

        # Sort by updated descending
        out.sort(key=lambda x: x["updated"], reverse=True)
        return out

    def create(self, name):
        """Create new registry entry with id=None, pending=True."""
        name = self._validate_name(name)
        now = self._now()
        key = uuid.uuid4().hex
        entry = {
            "key": key,
            "name": name,
            "id": None,
            "created": now,
            "opened_at": None,
            "rename": None
        }
        entries = self._read_registry()
        entries.append(entry)
        self._write_registry(entries)
        return {
            "key": key,
            "id": None,
            "name": name,
            "updated": now,
            "pending": True
        }

    def rename(self, key, name):
        """Rename registry entry or transcript."""
        name = self._validate_name(name)
        entries = self._read_registry()

        # Find entry by key
        entry = None
        for e in entries:
            if e["key"] == key:
                entry = e
                break

        if entry is None:
            # Check if key is a transcript id
            transcripts = self._list_transcripts()
            transcript_ids = {tid for tid, _, _ in transcripts}
            if key not in transcript_ids:
                raise KeyError(key)
            # Create registry entry for this transcript
            entry = {
                "key": key,
                "name": name,
                "id": key,
                "created": self._now(),
                "opened_at": None,
                "rename": name
            }
            entries.append(entry)
        else:
            if entry.get("id") is None:
                entry["name"] = name
            else:
                entry["rename"] = name
                # If transcript's own title equals rename, clear it
                transcripts = self._list_transcripts()
                for tid, tname, _ in transcripts:
                    if tid == entry["id"] and tname == name:
                        entry["rename"] = None
                        break

        self._write_registry(entries)
        # Return as list() would show it - call list() once and find the entry with matching key
        lst = self.list()
        for e in lst:
            if e["key"] == key:
                return e
        # Fallback (should not happen)
        return {"key": key, "id": entry.get("id"), "name": name, "updated": self._now(), "pending": entry.get("id") is None}

    def argv(self, key):
        """Return engine arguments. Also stores opened_at on pending entry."""
        # First check if key is a valid transcript id not in registry
        transcripts = self._list_transcripts()
        transcript_ids = {tid for tid, _, _ in transcripts}
        if key in transcript_ids:
            # Check if there's a registry entry for this key
            entries = self._read_registry()
            entry = None
            for e in entries:
                if e["key"] == key:
                    entry = e
                    break
            if entry is None:
                # No registry entry, return --resume directly
                return ["--resume", key]

        # Key not a transcript id, or has registry entry
        entries = self._read_registry()
        entry = None
        for e in entries:
            if e["key"] == key:
                entry = e
                break
        if entry is None:
            raise KeyError(key)

        changed = self._sync(entries, transcripts)   # bind first, against the previous opened_at
        if entry.get("id") is None:
            entry["opened_at"] = self._now()
        if changed or entry.get("id") is None:
            self._write_registry(entries)
        return ["--name", entry["name"]] if entry.get("id") is None else ["--resume", entry["id"]] + (["--name", entry["rename"]] if entry.get("rename") else [])


def handle(sess, method, path, body):
    """HTTP handler for session API. Never raises."""
    try:
        if method == "GET" and path == "/api/sessions":
            return 200, {"sessions": sess.list()}
        if method == "POST" and path == "/api/sessions":
            if not isinstance(body, dict):
                return 400, {"error": "bad request"}
            name = body.get("name")
            try:
                row = sess.create(name)
            except ValueError:
                return 400, {"error": "name must be 1..80 characters, no control characters, not starting with '-'"}
            return 200, {"session": row}
        if method == "POST" and path == "/api/sessions/rename":
            if not isinstance(body, dict):
                return 400, {"error": "bad request"}
            key = body.get("key")
            name = body.get("name")
            if not isinstance(key, str) or not isinstance(name, str):
                return 400, {"error": "bad request"}
            try:
                row = sess.rename(key, name)
            except ValueError:
                return 400, {"error": "name must be 1..80 characters, no control characters, not starting with '-'"}
            except KeyError:
                return 404, {"error": "unknown session"}
            return 200, {"session": row}
        return 404, {"error": "not found"}
    except Exception:
        return 500, {"error": "internal error"}


def safe_argv(sess, key):
    """Return argv list or empty list. Never raises."""
    if not isinstance(key, str) or not key:
        return []
    try:
        return sess.argv(key)
    except Exception:   # unknown key, or the registry cannot be written: the Console still starts, as a plain one
        return []


def inject(page):
    """Inject UI into HTML page. Returns unchanged page if markers not found."""
    if not isinstance(page, str):
        return page
    # Inject CSS before first </head>
    style_tag = "<style>" + UI_CSS + "</style>"
    head_end = page.find("</head>")
    if head_end != -1:
        page = page[:head_end] + style_tag + page[head_end:]
    # Inject HTML + JS before last </body>
    script_tag = UI_HTML + "<script>" + UI_JS + "</script>"
    body_end = page.rfind("</body>")
    if body_end != -1:
        page = page[:body_end] + script_tag + page[body_end:]
    return page


UI_CSS = r"""#ssp{position:absolute;top:104px;right:264px;width:min(460px,90%);background:var(--el);border:1px solid var(--deep);border-radius:3px;z-index:9;display:none;padding:8px}
body.ns #ssp{right:8px}
.ssh{display:flex;gap:6px}
#ssn{flex:1;min-width:0;background:var(--bg);border:1px solid var(--line);color:var(--text);padding:4px 8px;border-radius:3px;font:inherit;outline:none}#ssn:focus{border-color:var(--red)}
#sse{color:var(--red);font-size:12px;min-height:14px}
#ssl{max-height:56vh;overflow:auto}
.ssr{display:flex;gap:6px;align-items:center;margin:2px 0}
.ssr .m{flex:1;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ssr.cur .m{background:var(--deep)}
.ssr .t{color:var(--dim);font-size:12px;white-space:nowrap}
#ssb{margin-left:auto;align-self:center}#ssb+#sb{margin-left:0}"""


UI_HTML = r"""<div id="ssp"><div class="ssh"><input id="ssn" type="text" maxlength="80" placeholder="Name of the new session" autocomplete="off" spellcheck="false"><button id="ssc" class="term-btn">+ New session</button></div><div id="sse"></div><div id="ssl"></div></div>"""


UI_JS = r"""(function(){
const KEY="mgd.session";
var currentKey = localStorage.getItem(KEY) || "", currentName = "";
function relativeAge(sec){
    if(!sec || sec==="new") return "new";
    var n=Number(sec);
    if(isNaN(n)) return "";
    var diff=Math.floor(Date.now()/1000 - n);
    if(diff<60) return "now";
    if(diff<3600) return Math.floor(diff/60)+" min";
    if(diff<86400) return Math.floor(diff/3600)+" h";
    return Math.floor(diff/86400)+" d";
}
function renderButton(){
    var btn=document.getElementById("ssb");
    if(!btn) return;
    if(currentKey){
        var name="Session: "+(currentName||"\u2026");
        if(name.length>28) name=name.slice(0,27)+"\u2026";
        btn.textContent=name;btn.title=currentName;
    }else{
        btn.textContent="Sessions";
    }
}
function openSession(key){
    if(key) localStorage.setItem(KEY,key); else localStorage.removeItem(KEY);
    if(key!==currentKey) currentName="";
    currentKey=key;
    var panel=document.getElementById("ssp");
    if(panel) panel.style.display="none";
    var s=typeof S!=="undefined" && S.mg;   // S, msg are const in the page script: global, but not on window
    if(s){
        if(s.ws) s.ws.close();
        if(s.term) s.term.reset();
    }
    setTimeout(function(){ if(window.show) show("mg"); },150);
    load();setTimeout(load,4000);
}
function load(){
    J("/api/sessions").then(function(res){
        var err=document.getElementById("sse");
        if(err) err.textContent="";
        var list=document.getElementById("ssl");
        if(!list) return;
        while(list.firstChild) list.removeChild(list.firstChild);
        var rows=res.sessions || [];
        // New unnamed console row
        var newRow=el("div","ssr");
        var newBtn=el("button","term-btn m","New unnamed console");
        newBtn.title="New unnamed console";
        newBtn.onclick=function(){ openSession(""); };
        newRow.appendChild(newBtn);
        list.appendChild(newRow);
        // Session rows
        var foundCurrent=false;
        rows.forEach(function(row){
            var rowEl=el("div","ssr");
            if(row.key===currentKey){
                rowEl.className+=" cur";
                foundCurrent=true;currentName=row.name;
            }
            var nameBtn=el("button","term-btn m",row.name);
            nameBtn.title=row.name;
            nameBtn.onclick=function(){ openSession(row.key); };
            var age=el("span","t",row.pending?"new":relativeAge(row.updated));
            var renameBtn=el("button","term-btn","Rename");
            renameBtn.onclick=function(e){
                e.stopPropagation();
                startRename(rowEl,row.key,row.name);
            };
            rowEl.appendChild(nameBtn);
            rowEl.appendChild(age);
            rowEl.appendChild(renameBtn);
            list.appendChild(rowEl);
        });
        if(currentKey && !foundCurrent){
            localStorage.removeItem(KEY);
            currentKey="";
        }
        renderButton();
    }).catch(function(){
        var err=document.getElementById("sse");
        if(err) err.textContent="sessions unavailable";
    });
}
function startRename(rowEl,key,currentName){
    var nameBtn=rowEl.querySelector(".m");
    if(!nameBtn) return;
    var input=document.createElement("input");
    input.type="text";
    input.maxLength=80;
    input.value=currentName;
    input.className="term-btn m";
    input.style.flex="1";
    rowEl.replaceChild(input,nameBtn);
    input.focus();
    input.select();
    var done=false;
    function finish(save){
        if(done) return;
        done=true;
        if(save){
            var name=input.value.trim();
            POSTJ("/api/sessions/rename",{key:key,name:name}).then(function(res){
                var err=document.getElementById("sse");
                if(res.error){
                    if(err) err.textContent=res.error;
                }else{
                    if(err) err.textContent="";
                    load();
                    if(key===currentKey && typeof msg==="function"){
                        msg("name is applied when the session is opened next");
                    }
                }
            }).catch(function(){
                var err=document.getElementById("sse");
                if(err) err.textContent="sessions unavailable";
            });
        }else{
            load();
        }
    }
    input.addEventListener("keydown",function(e){
        if(e.key==="Enter") finish(true);
        else if(e.key==="Escape") finish(false);
    });
    input.addEventListener("blur",function(){ finish(false); });   // leaving the field cancels; only Enter renames
}
document.addEventListener("DOMContentLoaded",function(){
    var bar=document.getElementById("bar");
    var sb=document.getElementById("sb");
    if(bar && sb){
        var ssb=el("button","term-btn","Sessions");
        ssb.id="ssb";
        ssb.onclick=function(){
            var panel=document.getElementById("ssp");
            if(panel){
                var shown=panel.style.display==="block";
                panel.style.display=shown?"none":"block";
                if(!shown){
                    load();
                    var inp=document.getElementById("ssn");
                    if(inp) inp.focus();
                }
            }
        };
        var tb=document.getElementById("tbar"),mb=document.getElementById("mb");
        if(tb&&mb) tb.insertBefore(ssb,mb); else bar.insertBefore(ssb,sb);
    }
    var ssc=document.getElementById("ssc");
    var ssn=document.getElementById("ssn");
    if(ssc && ssn){
        function createSession(){
            var name=ssn.value.trim();
            if(!name) return;
            POSTJ("/api/sessions",{name:name}).then(function(res){
                var err=document.getElementById("sse");
                if(res.error){
                    if(err) err.textContent=res.error;
                }else{
                    ssn.value="";
                    if(res.session && res.session.key){
                        openSession(res.session.key);
                    }
                }
            }).catch(function(){
                var err=document.getElementById("sse");
                if(err) err.textContent="sessions unavailable";
            });
        }
        ssc.onclick=createSession;
        ssn.addEventListener("keydown",function(e){
            if(e.key==="Enter") createSession();
        });
    }
    document.addEventListener("keydown",function(e){
        if(e.key==="Escape"){
            var panel=document.getElementById("ssp");
            if(panel && panel.style.display==="block"){
                panel.style.display="none";
            }
        }
    });
    document.addEventListener("mousedown",function(e){
        var panel=document.getElementById("ssp");
        var btn=document.getElementById("ssb");
        if(panel && panel.style.display==="block" && !panel.contains(e.target) && btn && !btn.contains(e.target)){
            panel.style.display="none";
        }
    });
    load();
    renderButton();
});
})();"""