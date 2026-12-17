#!/bin/sh
# per language: dump every test sentence (model + baseline), make reference wavs from the PCM, then WER/CER for the three conditions with Whisper small
set -e
PY=$HOME/omega-voice/venv/bin/python
WER=/home/immortal369/repos/github_all/entityos-mgd/guest/opt/mgd/voice/lab/wer_eval.py
for L in ext:de en:en; do
  d=${L%%:*}; lang=${L##*:}; cd $HOME/voice-research/cognitive-vocoder/$d
  rm -rf dump && mkdir dump
  DUMP_DIR=$PWD/dump ./target/release/speechpilot eval > eval_dump.log
  for idx in $(awk -F'\t' 'NR>1 && $2=="test"{print $1}' manifest.tsv); do
    ffmpeg -nostdin -v error -y -f s16le -ar 16000 -ac 1 -i data/$idx.pcm dump/${idx}_reference.wav
  done
  for cond in reference baseline model; do
    echo "== $lang $cond"
    $PY $WER --manifest manifest.tsv --dir dump --lang $lang --suffix _$cond.wav --split test 2>&1 | grep -v pkg_res | tail -1
  done
done
