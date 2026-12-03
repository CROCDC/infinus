"""PreToolUse(Bash) guard: deny a `git commit` whose message credits an AI.

The owner's own machine has the same guard globally; this copy travels with the
repo so a cloud session, which never sees that machine, gets it too. Python
rather than jq because python3 is on every machine that runs this repo, and a
guard that exits quietly when its parser is missing guards nothing.
"""

import json
import os
import re
import sys

# Command position only (start, or after ; & | ( ), so text that merely
# mentions git commit passes. `git -C <path> commit` counts, commit-graph not.
COMMIT = re.compile(r"(^|[;&|(])\s*git +(-C +\S+ +)?commit([^-a-zA-Z]|$)", re.M)
MESSAGE_FILE = re.compile(r"(?:-F|--file)[= ]+([^\s;&|]+)")
# Bare "claude" is not matched, so commits touching CLAUDE.md still pass.
ATTRIBUTION = re.compile(
    r"co-authored-by|anthropic|claude[ -]?(code|session|opus|sonnet|haiku|fable)"
    r"|generated (with|by)|\U0001F916", re.I)


def main() -> None:
    try:
        command = json.load(sys.stdin).get("tool_input", {}).get("command") or ""
    except ValueError:
        return
    if not COMMIT.search(command):
        return

    text = command
    found = MESSAGE_FILE.search(command)
    if found and found.group(1) != "-":
        path = os.path.expanduser(found.group(1))
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as handle:
                text += "\n" + handle.read()

    if ATTRIBUTION.search(text):
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                "Commit message credits an AI (Co-Authored-By / Claude-Session "
                "/ Anthropic / Generated with). Not allowed in this repo: redo "
                "the commit with a clean message, no trailers, no mention."),
        }}, sys.stdout)


main()
