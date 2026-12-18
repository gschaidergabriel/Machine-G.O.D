import json
import subprocess
import tempfile
from pathlib import Path
import sys

OUTBOX_ROOT = Path("/home/immortal369/mgd/outbox")
SHORT_OUT_DIR = OUTBOX_ROOT / "youtube" / "short"
FIXED_VOICE = "am_michael"  # channel voice: same for every video, spec voice is ignored
MOTIONS = [  # animated camera move per line (zoompan expressions)
    "z='min(1+on*0.0006,1.25)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
    "z='max(1.25-on*0.0006,1.0)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
    "z=1.25:x='(iw-iw/zoom)*min(on/250,1)':y='ih/2-(ih/zoom/2)'",
    "z=1.25:x='(iw-iw/zoom)*(1-min(on/250,1))':y='(ih-ih/zoom)*min(on/250,1)'",
]


def _fx(w, h): return ("split[fa][fb];[fb]scale=%d:%d,gblur=sigma=7,scale=%d:%d," % (w // 4, h // 4, w, h) +
      "eq=brightness='-0.1+0.08*sin(2*PI*t*1.2)'[fg];[fa][fg]blend=all_mode=screen:all_opacity=0.45,"
      "hue=h='18*sin(t*1.7)':s='1.15+0.1*sin(t*2.3)',"
      "rgbashift=rh=-9:bh=9:enable='lt(mod(t,2.3),0.16)',"
      "noise=alls=9:allf=t,"
      "vignette=angle=PI/4")  # neon glow pulse, hue drift, glitch bursts, film noise, (cheap: no geq)


OUTRO_TEXT = "If this made you think, subscribe. The machine will keep talking."
_F = "fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
def outro_vf(w, h):  # animated subscribe card, geometry scaled to the format (portrait 1080x1920 or wide 1280x720)
    u = (w if h > w else 0.75 * h) / 1080.0; dy = h / 2 - 960 * u; X = lambda v: round(v * u + (w / 2 - 540 * u)); Y = lambda v: round(v * u + dy); S = lambda v: round(v * u)
    return (
        f"drawbox=x={X(140)}:y={Y(800)}:w={S(800)}:h={S(240)}:color=0xE62117@0.25:t=fill,"
        f"drawbox=x='{X(150)}-{S(8)}*sin(t*9)':y='{Y(810)}-{S(8)}*sin(t*9)':w='{S(780)}+{S(16)}*sin(t*9)':h='{S(220)}+{S(16)}*sin(t*9)':color=0xE62117:t=fill:enable='lt(t,1.6)',"
        f"drawbox=x={X(170)}:y={Y(830)}:w={S(740)}:h={S(180)}:color=0x3a3a3a:t=fill:enable='gte(t,1.6)',"
        f"drawtext={_F}:text='SUBSCRIBE':fontsize={S(96)}:fontcolor=white:x=(w-text_w)/2:y={Y(875)}:enable='lt(t,1.6)',"
        f"drawtext={_F}:text='SUBSCRIBED':fontsize={S(84)}:fontcolor=white:x=(w-text_w)/2:y={Y(880)}:enable='gte(t,1.6)',"
        f"drawtext={_F}:text='NEW VIDEOS COMING':fontsize={S(56)}:fontcolor=0xcfcfcf:x=(w-text_w)/2:y={Y(1150)}:alpha='min(t/1,1)',"
        f"drawtext={_F}:text='@GabrielGschaider':fontsize={S(52)}:fontcolor=0xff5a4d:x=(w-text_w)/2:y={Y(1250)},"
        f"drawtext={_F}:text='o':fontsize={S(150)}:fontcolor=0xffd24a:x='(w-text_w)/2+{S(60)}*sin(t*14)*gte(t,1.6)*lt(t,3.2)':y={Y(1380)}:enable='gte(t,1.6)',"
        f"fade=t=in:d=0.4")


import re as _re
def _norm(t):  # TTS-safe text: ascii punctuation, spelled-out acronyms, no emoji
    t = t.replace('\u2014', ', ').replace('\u2013', '-').replace('\u2018', "'").replace('\u2019', "'").replace('\u201c', '"').replace('\u201d', '"').replace('\u2026', '...')
    for a, b in (('LLMs', 'L L Ms'), ('LLM', 'L L M'), ('KPIs', 'K P Is'), ('KPI', 'K P I'), ('GPUs', 'G P Us'), ('CEOs', 'C E Os'), ('optimizes', 'optimises'), ('AIs', 'A Is')): t = t.replace(a, b)
    t = _re.sub(r"[^A-Za-z0-9 .,!?;:'\"()%$&+/-]", ' ', t)  # '#', '@', '*', '_' etc. break the kokoro tokenizer
    return _re.sub(r'\s+', ' ', t).strip() or '.'
def build(spec: dict) -> dict:
    if not isinstance(spec, dict) or 'lines' not in spec or 'voice' not in spec or 'out' not in spec:
        return {'ok': False, 'reason': 'Invalid spec format'}
    lines = spec['lines']
    if not isinstance(lines, list) or len(lines) < 1 or len(lines) > 45:
        return {'ok': False, 'reason': 'Lines must be 1-45'}
    import base64, time
    for k, line in enumerate(lines):
        if isinstance(line, dict) and line.get('image_b64') and 'image' not in line:   # image uploaded from the VM
            raw = base64.b64decode(line['image_b64'])
            if len(raw) > 20_000_000 or not (raw[:4] == b'\x89PNG' or raw[:3] == b'\xff\xd8\xff'):
                return {'ok': False, 'reason': 'image_b64 must be PNG/JPEG under 20 MB'}
            up = OUTBOX_ROOT / 'youtube' / 'short' / 'in'
            up.mkdir(parents=True, exist_ok=True)
            f = up / ('%d-%d.%s' % (time.time_ns(), k, 'png' if raw[:4] == b'\x89PNG' else 'jpg'))
            f.write_bytes(raw)
            line['image'] = str(f)
    for line in lines:
        if isinstance(line, dict) and line.get('video') and 'text' in line:  # animated clip (from /anim) as the visual of this line
            vp = Path(str(line['video']))
            try: vp.resolve().relative_to(OUTBOX_ROOT.resolve())
            except ValueError: return {'ok': False, 'reason': f'video {vp} must be under {OUTBOX_ROOT}'}
            if not vp.is_file() or vp.suffix.lower() != '.mp4': return {'ok': False, 'reason': f'video {vp} missing or not mp4'}
            continue
        if not isinstance(line, dict) or 'text' not in line or 'image' not in line:
            return {'ok': False, 'reason': 'Each line must have text and image'}
        if len(line['text']) > 300:
            return {'ok': False, 'reason': 'Text exceeds 300 characters'}
        img_path = Path(line['image'])
        # Validate image path is under outbox
        try:
            img_path.resolve().relative_to(OUTBOX_ROOT.resolve())
        except ValueError:
            return {'ok': False, 'reason': f'Image {img_path} must be under {OUTBOX_ROOT}'}
        if not img_path.exists() or img_path.suffix.lower() not in ['.png', '.jpg', '.jpeg']:
            return {'ok': False, 'reason': f'Image {img_path} does not exist or is not PNG/JPG'}

    wide = spec.get('format') == 'wide'; W, H = (1280, 720) if wide else (1080, 1920); FXS = _fx(W, H)
    # Force output under SHORT_OUT_DIR, basename only, .mp4 extension
    out_name = Path(spec['out']).name
    if not out_name.endswith('.mp4'):
        out_name += '.mp4'
    output_path = SHORT_OUT_DIR / out_name
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        tts_job = {'voice': FIXED_VOICE, 'speed': 1.0, 'fx': 'aresample=44100',
            'lexicon': '/home/immortal369/mgd-video/sp2/vid/lex_custom.txt',
            'outdir': str(tmpdir_path), 'items': [{'id': f'l{i}', 'text': _norm(l['text'])} for i, l in enumerate(lines)] + [{'id': 'lo', 'text': OUTRO_TEXT}]}
        (tmpdir_path / 'job.json').write_text(json.dumps(tts_job))
        
        try:
            result = subprocess.run(['/home/immortal369/mgd-video/sp2/vid/tts_venv/bin/python', '/home/immortal369/mgd-video/studio/tts_worker.py', str(tmpdir_path / 'job.json')], 
                                  capture_output=True, text=True, timeout=300)
            if result.returncode != 0:
                return {'ok': False, 'reason': 'TTS failed: ' + '\n'.join(x for x in result.stderr.splitlines() if 'OOV word' not in x)[-600:]}
        except subprocess.TimeoutExpired:
            return {'ok': False, 'reason': 'TTS worker timed out'}
        except FileNotFoundError:
            return {'ok': False, 'reason': 'TTS worker not found'}
    
        clips = []
        def ts(t): return "%d:%02d:%05.2f" % (int(t // 3600), int(t % 3600 // 60), t % 60)
        for i, line in enumerate(lines):
            wav = tmpdir_path / f'l{i}.wav'
            dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(wav)], capture_output=True, text=True).stdout.strip() or 0) + 0.35
            ev = "".join("Dialogue: 0,%s,%s,C,,0,0,0,,%s\n" % (ts(a), ts(b), str(t).replace("\n", " ").replace("{", "(")) for a, b, t in json.loads((tmpdir_path / f'l{i}.json').read_text()))
            ass = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n"
                   "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV\n"
                   f"Style: C,DejaVu Sans,{44 if wide else 64},&H00FFFFFF,&H00000000,&H80000000,1,1,4,1,2,70,70,{60 if wide else 300}\n\n[Events]\n"
                   "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" + ev)
            (tmpdir_path / f'f{i}.ass').write_text(ass)
            clip = tmpdir_path / f'c{i}.mp4'
            isv = bool(line.get('video'))
            vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=25,{FXS},fade=t=in:d=0.4,fade=t=out:st={max(dur-0.4,0):.2f}:d=0.4,subtitles={tmpdir_path}/f{i}.ass") if isv else f"scale={int(W*1.5)}:{int(H*1.5)}:force_original_aspect_ratio=increase,crop={int(W*1.5)}:{int(H*1.5)},zoompan={MOTIONS[i % len(MOTIONS)]}:d=1:s={W}x{H}:fps=25,{FXS},fade=t=in:d=0.4,fade=t=out:st={max(dur-0.4,0):.2f}:d=0.4,subtitles={tmpdir_path}/f{i}.ass"
            cmd = ['ffmpeg', '-y', '-v', 'error'] + (['-stream_loop', '-1', '-i', line['video']] if isv else ['-loop', '1', '-i', line['image']]) + [ '-i', str(wav), '-vf', vf, '-t', f'{dur:.2f}',
                   '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ar', '44100', '-shortest', str(clip)]
            try:
                subprocess.run(cmd, check=True, timeout=600, capture_output=True, text=True)
                clips.append(str(clip))
            except subprocess.CalledProcessError as e:
                return {'ok': False, 'reason': f'FFmpeg failed for clip {i}: {e.stderr[-300:]}'}
            except subprocess.TimeoutExpired:
                return {'ok': False, 'reason': f'FFmpeg timed out for clip {i}'}
        try:  # animated subscribe end card (button pulses, click, turns into SUBSCRIBED, bell rings)
            wav = tmpdir_path / 'lo.wav'
            dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(wav)], capture_output=True, text=True).stdout.strip() or 2) + 1.2
            clip = tmpdir_path / 'co.mp4'
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f'color=c=0x0b0613:s={W}x{H}:r=25:d={dur:.2f}', '-i', str(wav),
                            '-vf', outro_vf(W, H), '-t', f'{dur:.2f}', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ar', '44100', str(clip)],
                           check=True, timeout=300, capture_output=True, text=True)
            clips.append(str(clip))
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError) as e:
            pass  # end card is a bonus, never fail the video for it
        try:  # optional opening: the real Machine God desk intro (rendered once by mgd_anim into the asset library)
            op = OUTBOX_ROOT / 'assets' / 'video' / ('machine-god-intro-%s.mp4' % ('wide' if wide else 'tall'))
            if spec.get('opening') == 'intro' and op.is_file():
                oc = tmpdir_path / 'op.mp4'
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(op), '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo', '-shortest', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', '25', '-c:a', 'aac', '-ar', '44100', str(oc)], check=True, timeout=300, capture_output=True)
                clips.insert(0, str(oc))
        except Exception:
            pass
        (tmpdir_path / 'concat.txt').write_text('\n'.join(f"file '{c}'" for c in clips))
    
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = ['ffmpeg', '-y', '-f', 'concat', '-safe', '0', '-i', str(tmpdir_path / 'concat.txt'), '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(output_path)]
        try:
            subprocess.run(cmd, check=True, timeout=600)
        except subprocess.CalledProcessError as e:
            return {'ok': False, 'reason': f'Concat failed: {str(e)}'}
        except subprocess.TimeoutExpired:
            return {'ok': False, 'reason': 'Concat timed out'}
    
        try:  # music bed from the free asset library (CC0), quiet under the voice
            import random
            mus = spec.get('music')
            if not mus:
                inv = json.loads((OUTBOX_ROOT / 'assets' / 'INVENTORY.json').read_text())
                pool = [i['path'] for i in inv if i['kind'] == 'audio' and any(w in i['title'].lower() for w in ('ambient', 'drone', 'synth', 'dark', 'cinematic', 'tension', 'sci', 'future', 'loop'))]
                mus = random.choice(pool) if pool else None
            if mus and str(Path(mus).resolve()).startswith(str(OUTBOX_ROOT.resolve())):
                mixed = tmpdir_path / 'mixed.mp4'
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(output_path), '-stream_loop', '-1', '-i', mus, '-filter_complex',
                                '[1:a]volume=0.14,afade=t=in:d=1.5[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=9[a]',
                                '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-shortest', str(mixed)], check=True, timeout=300, capture_output=True, text=True)
                __import__('shutil').move(str(mixed), str(output_path)) if mixed.stat().st_size > 10000 else None
        except Exception:
            pass  # music is a bonus
        dur = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', str(output_path)],
                            capture_output=True, text=True, timeout=100)
        if dur.returncode != 0:
            return {'ok': False, 'reason': 'Failed to get video duration'}
    
        return {'ok': True, 'path': str(output_path), 'duration': round(float(dur.stdout.strip()), 3), 'bytes': output_path.stat().st_size}

if __name__ == '__main__':
    if len(sys.argv) != 2: print(json.dumps({'ok': False, 'reason': 'Usage: mgd_short.py <spec.json>'})); sys.exit(1)
    spec_path = sys.argv[1]
    if not Path(spec_path).exists(): print(json.dumps({'ok': False, 'reason': f'Spec file {spec_path} not found'})); sys.exit(1)
    print(json.dumps(build(json.load(open(spec_path)))))