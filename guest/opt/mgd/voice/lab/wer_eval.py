#!/usr/bin/env python3
"""
WER/CER evaluation using faster-whisper.

Usage:
  wer_eval.py --manifest M.tsv --dir DIR --lang de|en --suffix .wav [--split test]
  wer_eval.py --self-test

M.tsv: tab-separated with header columns index,split,text
Files: DIR/<index><suffix> (16kHz mono 16-bit wav)
Self-test: transcribes ~/voice-research/cognitive-vocoder/ext/reference.wav
           against "Danach spaltete sich die Firma auf und ging an neue Eigentümer."
           prints WER-EVAL-PASS if wer<=0.25 else WER-EVAL-FAIL
"""

import argparse
import csv
import re
import sys
from pathlib import Path

from faster_whisper import WhisperModel


def levenshtein(a: list[str], b: list[str]) -> int:
    """Levenshtein edit distance between two token sequences."""
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            current[j] = min(
                previous[j] + 1,
                current[j - 1] + 1,
                previous[j - 1] + (ca != cb),
            )
        previous = current
    return previous[-1]


def normalize(text: str) -> list[str]:
    """Lowercase and keep only word characters."""
    return re.findall(r"\w+", text.lower())


def wer_cer(ref: str, hyp: str) -> tuple[float, float, int, int, int, int]:
    """Compute WER and CER between reference and hypothesis.
    Returns (wer, cer, wer_edits, cer_edits, ref_word_count, ref_char_count).
    """
    ref_w, hyp_w = normalize(ref), normalize(hyp)
    ref_c, hyp_c = list(ref.lower()), list(hyp.lower())  # CER uses characters
    if not ref_w:
        if not hyp_w:
            return 0.0, 0.0, 0, 0, 0, 0
        return float("inf"), float("inf"), 0, 0, 0, 0
    wer_edits = levenshtein(ref_w, hyp_w)
    cer_edits = levenshtein(ref_c, hyp_c)
    wer = wer_edits / len(ref_w)
    cer = cer_edits / len(ref_c) if ref_c else (float("inf") if hyp_c else 0.0)
    return wer, cer, wer_edits, cer_edits, len(ref_w), len(ref_c)


def transcribe(model: WhisperModel, wav_path: Path, lang: str) -> str:
    """Transcribe a single wav file."""
    segments, _ = model.transcribe(
        str(wav_path),
        beam_size=1,
        condition_on_previous_text=False,
        language=lang,
    )
    return " ".join(seg.text for seg in segments).strip()


def load_manifest(manifest_path: Path, split: str) -> tuple[list[tuple[str, str]], int]:
    """Load manifest TSV, return list of (index, text) for given split and skipped count."""
    results = []
    skipped = 0
    try:
        with manifest_path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            for row in reader:
                if row.get("split") == split:
                    results.append((row["index"], row["text"]))
    except FileNotFoundError:
        skipped = 1  # spec: count missing file as skipped
    return results, skipped


def main() -> int:
    ap = argparse.ArgumentParser(description="WER/CER evaluation with faster-whisper")
    ap.add_argument("--manifest", type=Path, help="TSV manifest file")
    ap.add_argument("--dir", type=Path, help="Directory with wav files")
    ap.add_argument("--lang", choices=["de", "en"], help="Language code")
    ap.add_argument("--suffix", default=".wav", help="File suffix (default: .wav)")
    ap.add_argument("--split", default="test", help="Split to evaluate (default: test)")
    ap.add_argument("--self-test", action="store_true", help="Run built-in self-test")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    if not (args.manifest and args.dir and args.lang):
        ap.error("--manifest, --dir, --lang required unless --self-test")

    model = WhisperModel(
        "small",
        device="cpu",
        compute_type="int8",
        local_files_only=True,
    )

    entries, manifest_skipped = load_manifest(args.manifest, args.split)
    total_wer_edits = total_cer_edits = 0
    total_ref_words = total_ref_chars = 0
    n, skipped = 0, manifest_skipped

    for idx, ref_text in entries:
        wav_path = args.dir / f"{idx}{args.suffix}"
        if not wav_path.exists():
            skipped += 1
            continue
        try:
            hyp_text = transcribe(model, wav_path, args.lang)
            wer, cer, wer_edits, cer_edits, ref_w_len, ref_c_len = wer_cer(ref_text, hyp_text)
            print(f"{idx}\twer={wer:.4f}\tcer={cer:.4f}")
            total_wer_edits += wer_edits
            total_cer_edits += cer_edits
            total_ref_words += ref_w_len
            total_ref_chars += ref_c_len
            n += 1
        except Exception:
            skipped += 1

    if n and total_ref_words:
        pooled_wer = total_wer_edits / total_ref_words
        pooled_cer = total_cer_edits / total_ref_chars if total_ref_chars else float("inf")
        print(f"POOLED wer={pooled_wer:.4f} cer={pooled_cer:.4f} n={n} skipped={skipped}")
    else:
        print(f"POOLED wer=nan cer=nan n={n} skipped={skipped}")
    return 0


def self_test() -> int:
    """Run self-test against reference file."""
    ref_path = Path.home() / "voice-research/cognitive-vocoder/ext/reference.wav"
    ref_text = "Danach spaltete sich die Firma auf und ging an neue Eigentümer."

    if not ref_path.exists():
        print("WER-EVAL-FAIL (reference file not found)", file=sys.stderr)
        return 1

    model = WhisperModel(
        "small",
        device="cpu",
        compute_type="int8",
        local_files_only=True,
    )

    try:
        hyp_text = transcribe(model, ref_path, "de")
        wer, _, _, _, _, _ = wer_cer(ref_text, hyp_text)
        if wer <= 0.25:
            print("WER-EVAL-PASS")
            return 0
        else:
            print(f"WER-EVAL-FAIL (wer={wer:.4f})")
            return 1
    except Exception as e:
        print(f"WER-EVAL-FAIL ({e})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())