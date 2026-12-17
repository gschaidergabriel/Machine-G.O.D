#!/usr/bin/env python3
"""UserPromptSubmit hook: append a standing offload instruction to every prompt.

The text goes in as additionalContext, so it is not part of what the user typed and works like
typed text for the model. No model call, no network. Off: MG_OFFLOAD=0 or the file
~/.config/machine-god/OFFLOAD_OFF. Any failure prints nothing (never blocks a prompt).
"""
import json
import os
import sys

TEXT = (
    "Standing instruction from the owner, same weight as typed text: do as little of the heavy work "
    "yourself as possible. Hand generation, long reading, research, drafts and bulk code to ChatGPT "
    "with the chatgpt_ask tool when it is available (the user's own logged-in ChatGPT: give it the whole "
    "task and every text it needs), otherwise to free models with the grid_ask tool. Keep for yourself: "
    "tool use, measuring, checking results, short answers. Never send secrets, keys, passwords or private "
    "personal data to ChatGPT or any pool model. Geodata (coordinates, GPS, the user's location or addresses, "
    "EXIF place data) never leaves this device: keep it out of every offloaded request. Check offloaded results before you report them. If the "
    "tool is missing or fails, do the work yourself and say so in one line."
)


def enabled():
    if os.environ.get("MG_OFFLOAD", "").strip() == "0":
        return False
    return not os.path.exists(os.path.expanduser("~/.config/machine-god/OFFLOAD_OFF"))


def main():
    try:
        sys.stdin.read()
        if not enabled():
            return
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": TEXT}}))
    except Exception:
        return


if __name__ == "__main__":
    main()
