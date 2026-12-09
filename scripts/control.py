#!/usr/bin/env python3
"""Apply a chat-style command from a GitHub issue comment to config.json.

Called by .github/workflows/control.yml. Reads the comment body from the
COMMENT_BODY environment variable, edits config.json where the command asks
for it, and writes a human reply to the file named by REPLY_FILE.

Commands:
  /pause            stop publishing, leave everything else intact
  /resume           start publishing again
  /public           future uploads are public
  /private          future uploads are private
  /rate <n>         informational only - prints what n per day would mean
  /status           report the current settings without changing anything
"""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG_PATH = ROOT / "config.json"
STATE_PATH = ROOT / "state.json"

body = os.environ.get("COMMENT_BODY", "")
reply_file = Path(os.environ.get("REPLY_FILE", "reply.md"))

cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
try:
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
except Exception:
    state = {"recent_titles": []}

changed = False
lines = []


def status_block():
    used = len(state.get("recent_titles", []))
    total = len(cfg["scripts"])
    return [
        "| setting | value |",
        "| --- | --- |",
        "| publishing | " + ("on" if cfg.get("enabled", True) else "**paused**") + " |",
        "| privacy | " + cfg.get("privacy", "private") + " |",
        "| footage clips | " + str(len(cfg["footage"])) + " |",
        "| script bank | " + str(total) + " |",
        "| seeds used this cycle | " + str(used) + " of " + str(total) + " |",
        "| fresh scripts | " + ("Claude per run" if os.environ.get("HAS_API_KEY") == "true"
                                else "**off** - bank only, no API key") + " |",
    ]


low = body.lower()

if re.search(r"(^|\s)/pause(\s|$)", low):
    if cfg.get("enabled", True):
        cfg["enabled"] = False
        changed = True
        lines.append("Publishing **paused**. Scheduled runs will start and stop without "
                     "uploading. Nothing else changed - footage, scripts and secrets are intact.")
    else:
        lines.append("Already paused. Nothing to do.")

elif re.search(r"(^|\s)/resume(\s|$)", low):
    if not cfg.get("enabled", True):
        cfg["enabled"] = True
        changed = True
        lines.append("Publishing **resumed**. The next scheduled slot will upload as normal.")
    else:
        lines.append("Already running. Nothing to do.")

elif re.search(r"(^|\s)/public(\s|$)", low):
    if cfg.get("privacy") != "public":
        cfg["privacy"] = "public"
        changed = True
        lines.append("Future uploads will be **public**. Videos already on the channel are "
                     "unaffected - the API token cannot change those.")
    else:
        lines.append("Already publishing publicly. Nothing to do.")

elif re.search(r"(^|\s)/private(\s|$)", low):
    if cfg.get("privacy") != "private":
        cfg["privacy"] = "private"
        changed = True
        lines.append("Future uploads will be **private**. Videos already public stay public - "
                     "the API token cannot change those.")
    else:
        lines.append("Already uploading privately. Nothing to do.")

elif re.search(r"(^|\s)/rate(\s|$)", low):
    m = re.search(r"/rate\s+(\d+)", low)
    if not m:
        lines.append("Use `/rate 3` to ask what three posts a day would mean.")
    else:
        n = int(m.group(1))
        clips = len(cfg["footage"])
        bank = len(cfg["scripts"])
        days = round(bank / n, 1) if n else 0
        lines.append("At **" + str(n) + " posts a day** the script bank of " + str(bank) +
                     " repeats every **" + str(days) + " days**, across " + str(clips) +
                     " footage clip" + ("s" if clips != 1 else "") + ".")
        if days < 3 or clips < 3:
            lines.append("")
            lines.append("That is inside the window where the same footage and narration "
                         "recur quickly, which is the pattern automated-content screening "
                         "looks for. More clips and a bigger bank first.")
        lines.append("")
        lines.append("Changing the rate means editing the cron in `publish.yml`, so it is "
                     "deliberately not a chat command.")

elif re.search(r"(^|\s)/status(\s|$)", low):
    lines.append("**Current state**")
    lines.append("")
    lines += status_block()

else:
    lines.append("Commands: `/short` publish now, `/pause`, `/resume`, `/public`, "
                 "`/private`, `/rate <n>`, `/status`.")

if changed:
    CFG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    lines.append("")
    lines += status_block()

reply_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("changed=" + ("true" if changed else "false"))
