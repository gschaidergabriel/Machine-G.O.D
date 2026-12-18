#!/usr/bin/env python3
"""Android workstation kit (host side, stdlib only): app templates and the one-click "Setup everything" runner.

Setup.run() checks every part of the workstation in order and repairs what is missing without asking again
(the click on the button is the consent): disk, KVM, JDK, command-line tools, SDK licenses, platform-tools,
build-tools, platform, emulator, system image, the virtual phone (AVD), Gradle, optional toolchains, templates.
Each step has a live status the page polls: wait -> check -> ok | fixing -> fixed | fail | warn.
No sudo, nothing is deleted outside the workstation's own tmp folders.
"""
import os, re, shutil, subprocess, threading, time

# ---------------------------------------------------------------- templates
AGP = "9.5.3"
KOTLIN = "2.2.10"   # the Compose compiler plugin must match the Kotlin that AGP 9 ships built in


def _gradle_root(name, extra_plugins=""):
    return {
        "settings.gradle": "pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }\n"
                           "dependencyResolutionManagement { repositories { google(); mavenCentral() } }\n"
                           f'rootProject.name = "{name}"\ninclude ":app"\n',
        "build.gradle": f"plugins {{\n    id 'com.android.application' version '{AGP}' apply false\n{extra_plugins}}}\n",
        "gradle.properties": "org.gradle.jvmargs=-Xmx2g\nandroid.useAndroidX=true\n",
    }


def _manifest(label, theme="@android:style/Theme.Material.NoActionBar", extra="", orient=""):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n' + extra +
            f'  <application android:label="{label}" android:theme="{theme}">\n'
            f'    <activity android:name=".MainActivity" android:exported="true"{orient}>\n'
            '      <intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter>\n'
            '    </activity>\n  </application>\n</manifest>\n')


def _app_gradle(pkg, plugins="", android_extra="", deps=""):
    return (f"plugins {{\n    id 'com.android.application'\n{plugins}}}\n"
            f"android {{\n    namespace '{pkg}'\n    compileSdk 36\n"
            f"    defaultConfig {{\n        applicationId '{pkg}'\n        minSdk 26\n        targetSdk 36\n        versionCode 1\n        versionName '1.0'\n    }}\n"
            f"{android_extra}}}\n" + (f"dependencies {{\n{deps}}}\n" if deps else ""))


def t_compose(name, pkg):
    p = pkg.replace(".", "/")
    f = _gradle_root(name, f"    id 'org.jetbrains.kotlin.plugin.compose' version '{KOTLIN}' apply false\n")
    f["app/build.gradle"] = _app_gradle(
        pkg, "    id 'org.jetbrains.kotlin.plugin.compose'\n", "    buildFeatures { compose true }\n",
        "    implementation platform('androidx.compose:compose-bom:2025.10.01')\n"
        "    implementation 'androidx.activity:activity-compose:1.11.0'\n"
        "    implementation 'androidx.compose.material3:material3'\n"
        "    implementation 'androidx.compose.ui:ui'\n")
    f["app/src/main/AndroidManifest.xml"] = _manifest(name)
    f[f"app/src/main/java/{p}/MainActivity.kt"] = (
        f"package {pkg}\n\nimport android.os.Bundle\nimport androidx.activity.ComponentActivity\nimport androidx.activity.compose.setContent\n"
        "import androidx.compose.foundation.layout.*\nimport androidx.compose.material3.*\nimport androidx.compose.runtime.*\n"
        "import androidx.compose.ui.Alignment\nimport androidx.compose.ui.Modifier\nimport androidx.compose.ui.unit.dp\n\n"
        "class MainActivity : ComponentActivity() {\n    override fun onCreate(savedInstanceState: Bundle?) {\n        super.onCreate(savedInstanceState)\n"
        "        setContent { MaterialTheme(colorScheme = darkColorScheme()) { App() } }\n    }\n}\n\n"
        "@Composable\nfun App() {\n    var n by remember { mutableIntStateOf(0) }\n"
        "    Surface(Modifier.fillMaxSize()) {\n        Column(Modifier.padding(24.dp), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {\n"
        f'            Text("{name}", style = MaterialTheme.typography.headlineMedium)\n'
        "            Spacer(Modifier.height(16.dp))\n            Button(onClick = { n++ }) { Text(\"Tapped $n times\") }\n        }\n    }\n}\n")
    return f


def t_web(name, pkg):
    p = pkg.replace(".", "/")
    f = _gradle_root(name)
    f["app/build.gradle"] = _app_gradle(pkg)
    f["app/src/main/AndroidManifest.xml"] = _manifest(name, extra='  <uses-permission android:name="android.permission.INTERNET"/>\n')
    f[f"app/src/main/java/{p}/MainActivity.java"] = (
        f"package {pkg};\n\nimport android.app.Activity;\nimport android.os.Bundle;\nimport android.webkit.WebSettings;\nimport android.webkit.WebView;\nimport android.webkit.WebViewClient;\n\n"
        "/** PWA shell: the web app in app/src/main/assets/www runs offline in a WebView; edit the HTML/JS, rebuild, done. */\n"
        "public class MainActivity extends Activity {\n    private WebView web;\n    @Override protected void onCreate(Bundle b) {\n        super.onCreate(b);\n"
        "        web = new WebView(this);\n        WebSettings s = web.getSettings();\n        s.setJavaScriptEnabled(true);\n        s.setDomStorageEnabled(true);\n"
        "        web.setWebViewClient(new WebViewClient());\n        web.loadUrl(\"file:///android_asset/www/index.html\");\n        setContentView(web);\n    }\n"
        "    @Override public void onBackPressed() { if (web.canGoBack()) web.goBack(); else super.onBackPressed(); }\n}\n")
    f["app/src/main/assets/www/index.html"] = (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{name}</title><link rel="manifest" href="manifest.json"><style>body{{font:18px system-ui;background:#111;color:#eee;display:grid;place-items:center;height:100vh;margin:0}}'
        f'button{{font:inherit;padding:12px 20px;border-radius:12px;border:0;background:#7a4dff;color:#fff}}</style></head>'
        f'<body><main><h1>{name}</h1><button id="b">Tap</button><p id="o"></p></main><script src="app.js"></script></body></html>\n')
    f["app/src/main/assets/www/app.js"] = ('let n = 0; document.getElementById("b").onclick = () => { document.getElementById("o").textContent = "Tapped " + (++n) + " times"; };\n'
                                           'if ("serviceWorker" in navigator && location.protocol.startsWith("http")) navigator.serviceWorker.register("sw.js");\n')
    f["app/src/main/assets/www/manifest.json"] = ('{"name": "%s", "short_name": "%s", "start_url": "index.html", "display": "standalone", '
                                                  '"background_color": "#111111", "theme_color": "#7a4dff"}\n' % (name, name[:12]))
    f["app/src/main/assets/www/sw.js"] = 'self.addEventListener("fetch", () => {});  // add offline caching here when served over https\n'
    return f


def t_game(name, pkg):
    p = pkg.replace(".", "/")
    f = _gradle_root(name)
    f["app/build.gradle"] = _app_gradle(pkg)
    f["app/src/main/AndroidManifest.xml"] = _manifest(name, orient=' android:screenOrientation="sensorLandscape"')
    f[f"app/src/main/java/{p}/MainActivity.java"] = (
        f"package {pkg};\n\nimport android.app.Activity;\nimport android.os.Bundle;\n\n"
        "public class MainActivity extends Activity {\n    private GameView game;\n"
        "    @Override protected void onCreate(Bundle b) { super.onCreate(b); game = new GameView(this); setContentView(game); }\n"
        "    @Override protected void onResume() { super.onResume(); game.resume(); }\n"
        "    @Override protected void onPause() { game.pause(); super.onPause(); }\n}\n")
    f[f"app/src/main/java/{p}/GameView.java"] = (
        f"package {pkg};\n\nimport android.content.Context;\nimport android.graphics.*;\nimport android.view.*;\n\n"
        "/** Minimal 2D game loop on a SurfaceView (no engine, builds offline): a ball you steer by touching the screen. */\n"
        "public class GameView extends SurfaceView implements Runnable {\n    private Thread loop; private volatile boolean running;\n"
        "    private float x = 200, y = 200, vx = 6, vy = 4, tx = -1, ty = -1; private int score;\n    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);\n"
        "    public GameView(Context c) { super(c); }\n"
        "    public void resume() { running = true; loop = new Thread(this); loop.start(); }\n"
        "    public void pause() { running = false; try { if (loop != null) loop.join(); } catch (InterruptedException ignored) { } }\n"
        "    @Override public boolean onTouchEvent(MotionEvent e) { tx = e.getX(); ty = e.getY(); if (e.getAction() == MotionEvent.ACTION_DOWN) score++; return true; }\n"
        "    @Override public void run() {\n        SurfaceHolder h = getHolder();\n        while (running) {\n"
        "            if (!h.getSurface().isValid()) continue;\n            Canvas c = h.lockCanvas(); int w = c.getWidth(), ht = c.getHeight();\n"
        "            if (tx >= 0) { vx += (tx - x) * 0.002f; vy += (ty - y) * 0.002f; }\n            x += vx; y += vy;\n"
        "            if (x < 40 || x > w - 40) vx = -vx; if (y < 40 || y > ht - 40) vy = -vy;\n"
        "            c.drawColor(Color.rgb(12, 12, 20)); p.setColor(Color.rgb(122, 77, 255)); c.drawCircle(x, y, 40, p);\n"
        "            p.setColor(Color.WHITE); p.setTextSize(48); c.drawText(\"Score \" + score, 32, 72, p);\n"
        "            h.unlockCanvasAndPost(c);\n            try { Thread.sleep(16); } catch (InterruptedException ignored) { }\n        }\n    }\n}\n")
    return f


def t_flutter(name, pkg):
    slug = re.sub(r"[^a-z0-9_]", "_", name.lower()).strip("_") or "app"
    return {
        "pubspec.yaml": f"name: {slug}\ndescription: {name}\npublish_to: none\nversion: 1.0.0+1\nenvironment:\n  sdk: '>=3.4.0 <4.0.0'\n"
                        "dependencies:\n  flutter:\n    sdk: flutter\nflutter:\n  uses-material-design: true\n",
        "lib/main.dart": ("import 'package:flutter/material.dart';\n\nvoid main() => runApp(const App());\n\n"
                          "class App extends StatefulWidget {\n  const App({super.key});\n  @override\n  State<App> createState() => _AppState();\n}\n\n"
                          "class _AppState extends State<App> {\n  int n = 0;\n  @override\n  Widget build(BuildContext context) => MaterialApp(\n"
                          "        theme: ThemeData.dark(useMaterial3: true),\n        home: Scaffold(\n"
                          f"          appBar: AppBar(title: const Text('{name}')),\n"
                          "          body: Center(child: FilledButton(onPressed: () => setState(() => n++), child: Text('Tapped $n times'))),\n        ),\n      );\n}\n"),
        "README.md": f"# {name} (Flutter)\n\nNeeds the Flutter SDK (`flutter` on PATH). First run inside this folder:\n\n"
                     f"    flutter create --org {pkg.rsplit('.', 1)[0]} --platforms android .\n    flutter run\n\n"
                     "`flutter create .` adds the android/ folder around the lib/ and pubspec.yaml that are already here.\n",
    }


def t_reactnative(name, pkg):
    comp = re.sub(r"[^A-Za-z0-9]", "", name.title()) or "App"
    return {
        "App.tsx": ("import React, {useState} from 'react';\nimport {Button, SafeAreaView, StyleSheet, Text} from 'react-native';\n\n"
                    "export default function App() {\n  const [n, setN] = useState(0);\n  return (\n    <SafeAreaView style={s.root}>\n"
                    f"      <Text style={{s.h}}>{name}</Text>\n"
                    "      <Button title={`Tapped ${n} times`} onPress={() => setN(n + 1)} />\n    </SafeAreaView>\n  );\n}\n\n"
                    "const s = StyleSheet.create({root: {flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: '#111'}, h: {color: '#eee', fontSize: 28, marginBottom: 16}});\n"),
        "README.md": f"# {name} (React Native)\n\nNeeds Node.js (`node`, `npx`). Create the native project once next to this file, then copy App.tsx in:\n\n"
                     f"    npx @react-native-community/cli init {comp} --directory app\n    cp App.tsx app/App.tsx\n"
                     "    cd app && npx react-native run-android\n\nThe Android SDK and the running virtual phone of this workstation are used automatically "
                     "(ANDROID_HOME is set by the workstation).\n",
    }


TEMPLATES = [
    {"id": "compose", "name": "Native app (Kotlin + Jetpack Compose)", "kind": "native", "toolchain": "", "make": t_compose},
    {"id": "web", "name": "Web app / PWA (HTML + JS in a WebView)", "kind": "web", "toolchain": "", "make": t_web},
    {"id": "game", "name": "2D game (game loop on a SurfaceView)", "kind": "game", "toolchain": "", "make": t_game},
    {"id": "flutter", "name": "Flutter app (Dart)", "kind": "cross", "toolchain": "flutter", "make": t_flutter},
    {"id": "reactnative", "name": "React Native app (TypeScript)", "kind": "cross", "toolchain": "node", "make": t_reactnative},
]


def flutter_bin(root):
    p = os.path.join(str(root), "flutter", "bin", "flutter")
    return p if os.path.exists(p) else shutil.which("flutter")


def toolchain_ok(tc, root):
    if not tc:
        return True
    if tc == "flutter":
        return bool(flutter_bin(root))
    return bool(shutil.which(tc))


def templates(root):
    return [{k: t[k] for k in ("id", "name", "kind", "toolchain")} | {"ready": toolchain_ok(t["toolchain"], root),
            "buildable": not t["toolchain"]} for t in TEMPLATES]


def render(tid, name):
    t = next((t for t in TEMPLATES if t["id"] == tid), None)
    if not t:
        raise ValueError("unknown template")
    name = re.sub(r"[^\w .-]", "", str(name)).strip()[:40] or "My app"
    slug = re.sub(r"[^a-z0-9]+", "", name.lower())[:24] or "app"
    if slug[0].isdigit():
        slug = "app" + slug
    return slug, t["make"](name, "dev.mgd." + slug)


def create_project(ws, tid, name, sid=None):
    slug, files = render(tid, name)
    base = ws.project_dir(sid)
    d, i = base / slug, 2
    while d.exists():
        d, i = base / f"{slug}{i}", i + 1
    for rel, text in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    ws.welt.emit("project_new", template=tid, project=d.name)
    pkg = "dev.mgd." + slug if tid in ("compose", "web", "game") else ""
    return {"ok": True, "project": d.name, "template": tid, "package": pkg, "files": sorted(files)}


# ---------------------------------------------------------------- setup everything
def _runs(cmd, env, timeout=60):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return r.returncode == 0, (r.stdout + r.stderr).strip().splitlines()[:1]
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, [type(e).__name__]


class Setup:
    """One run at a time. state() is what the page shows; run() starts the worker thread and returns at once."""
    OPTIONAL = {"kvm", "node", "flutter"}   # missing = warn, never a failed setup (no sudo, no unasked 1 GB SDKs)

    def __init__(self, ws):
        self.ws, self.lock, self.thread = ws, threading.Lock(), None
        self.steps, self.started, self.finished, self.result = [], None, None, None

    def plan(self):
        ws, L, sdk = self.ws, self.ws.links(), self.ws.sdk()
        env = ws.env()
        s = [("disk", "Free disk space", self._disk, None),
             ("kvm", "KVM acceleration (/dev/kvm)", self._kvm, None),
             ("jdk", "Java JDK " + str(L["jdk"].get("version", "")), lambda: _runs([str(ws.root / "jdk/bin/java"), "-version"], env), ws.fix_jdk),
             ("cmdline", "Android command-line tools", lambda: ((sdk / "cmdline-tools/latest/bin/sdkmanager").exists(), []), ws.fix_cmdline),
             ("licenses", "Android SDK licenses", lambda: ((sdk / "licenses/android-sdk-license").exists(), []), ws.fix_licenses)]
        labels = {"platform-tools": "platform-tools (adb)", "emulator": "Android emulator"}
        for pkg in L["sdk_packages"]:
            chk = lambda p=pkg: ((sdk / p.replace(";", "/")).exists(), [])
            if pkg == "platform-tools":
                chk = lambda: _runs([str(sdk / "platform-tools/adb"), "version"], env)
            elif pkg == "emulator":
                chk = lambda: _runs([str(sdk / "emulator/emulator"), "-version"], env)
            s.append(("sdk:" + pkg, labels.get(pkg, pkg), chk, lambda p=pkg: ws.fix_sdk([p])))
        s += [("avd", "Virtual phone (AVD " + ws.avd_name() + ")", lambda: ((ws.avd_home / (ws.avd_name() + ".ini")).exists(), []), ws.fix_avd),
              ("gradle", "Gradle " + str(L["gradle"].get("version", "")), lambda: _runs([str(ws.root / "gradle/bin/gradle"), "--version", "-q"], env, 120), ws.fix_gradle),
              ("node", "Node.js (React Native, optional)", lambda: (bool(shutil.which("node")), [shutil.which("node") or "not installed"]), None),
              ("flutter", "Flutter SDK (Flutter apps, optional)", lambda: (bool(flutter_bin(ws.root)), [flutter_bin(ws.root) or "not installed: Flutter templates are created, building them needs the Flutter SDK"]), None),
              ("templates", "App templates (native, web/PWA, game, Flutter, React Native)", self._templates, None)]
        return s

    def _disk(self):
        st = self.ws.status()
        free, need = st["free_bytes"], st["need_bytes"]
        return free > need * 1.5 + (2 << 30), [f"{free / 2**30:.1f} GB free, {need / 2**30:.1f} GB still to download"]

    @staticmethod
    def _kvm():
        ok = os.path.exists("/dev/kvm") and os.access("/dev/kvm", os.R_OK | os.W_OK)
        return ok, ["ok" if ok else "no access: the owner runs `sudo usermod -aG kvm $USER` once and logs in again (the phone is slow without it)"]

    @staticmethod
    def _templates():
        n = sum(1 for t in TEMPLATES if render(t["id"], "Check")[1])
        return n == len(TEMPLATES), [f"{n} templates"]

    def state(self):
        with self.lock:
            return {"running": bool(self.thread and self.thread.is_alive()), "started": self.started, "finished": self.finished,
                    "result": self.result, "steps": [dict(x) for x in self.steps]}

    def run(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return {"note": "setup already running"}
            plan = self.plan()
            self.steps = [{"id": i, "label": lab, "status": "wait", "detail": ""} for i, lab, _, _ in plan]
            self.started, self.finished, self.result = round(time.time(), 1), None, None
            self.thread = threading.Thread(target=self._work, args=(plan,), daemon=True)
            self.thread.start()
        return {"note": "started"}

    def _set(self, i, **kw):
        with self.lock:
            self.steps[i].update(kw)

    def _work(self, plan):
        ws, failed, no_disk = self.ws, [], False
        ws.say("say", "Setup everything: checking every part of the workstation and repairing what is missing.")
        for i, (sid, label, check, fix) in enumerate(plan):
            self._set(i, status="check")
            try:
                ok, detail = check()
            except Exception as e:
                ok, detail = False, [f"{type(e).__name__}: {str(e)[:120]}"]
            if ok:
                self._set(i, status="ok", detail=" ".join(detail)[:200])
                continue
            if sid in self.OPTIONAL:
                self._set(i, status="warn", detail=" ".join(detail)[:200])
                continue
            if fix is None or no_disk:
                self._set(i, status="fail", detail=("skipped: not enough free disk" if no_disk and fix else " ".join(detail))[:200])
                failed.append(label)
                no_disk = no_disk or sid == "disk"
                continue
            self._set(i, status="fixing", detail="installing ...")
            ws.on_progress = lambda text, i=i: self._set(i, detail=text[:160])
            ws.installing = True
            try:
                fix()
                ok, detail = check()
            except Exception as e:
                ok, detail = False, [f"{type(e).__name__}: {str(e)[:160]}"]
            finally:
                ws.installing, ws.on_progress = False, None
            self._set(i, status="fixed" if ok else "fail", detail=" ".join(detail)[:200])
            if not ok:
                failed.append(label)
        for t in ws.root.glob("tmp-*"):
            shutil.rmtree(t, ignore_errors=True)
        with self.lock:
            self.finished, self.result = round(time.time(), 1), ("ok" if not failed else "failed")
        ws.welt.emit("setup_all", result=self.result, failed=failed[:5])
        ws.say("done" if not failed else "error", "Setup everything: all parts are ready." if not failed
               else "Setup everything: still broken: " + ", ".join(failed) + ". Click again to retry; finished parts are kept.")
