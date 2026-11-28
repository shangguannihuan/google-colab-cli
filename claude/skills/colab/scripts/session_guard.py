#!/usr/bin/env python3
"""Claude Code hook: surface Colab sessions that are still allocated.

Reads the CLI's local session file only (no network, no auth), so it is fast
and never prompts.

  session_guard.py start  SessionStart: tell Claude which sessions exist.
  session_guard.py stop   Stop: show the user a reminder that VMs are billing.

Prints nothing when no session is recorded. Session file:
$COLAB_SESSIONS_FILE, else ~/.config/colab-cli/sessions.json.
"""

import json
import os
import sys


def _sessions() -> list[dict]:
    path = os.environ.get("COLAB_SESSIONS_FILE") or os.path.expanduser(
        "~/.config/colab-cli/sessions.json"
    )
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    return [v for v in data.values() if isinstance(v, dict)]


def _describe(s: dict) -> str:
    acc = s.get("accelerator") or "NONE"
    label = "CPU" if acc in ("NONE", "") else acc
    busy = f", running {s['running']}" if s.get("running") else ""
    return f"{s.get('name', '?')} ({label}{busy})"


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "stop"
    try:
        sys.stdin.read()
    except Exception:
        pass
    sessions = _sessions()
    if not sessions:
        return 0
    names = ", ".join(_describe(s) for s in sessions)
    paid = [s for s in sessions if (s.get("accelerator") or "NONE") != "NONE"]
    if mode == "start":
        out = {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": (
                    f"Colab CLI has {len(sessions)} locally recorded session(s): {names}. "
                    "They may still be allocated and billing; verify with `colab sessions` "
                    "before creating new ones, and stop the ones no longer needed."
                ),
            }
        }
    else:
        if not paid:
            return 0
        out = {
            "systemMessage": (
                f"Colab: {len(paid)} accelerator session(s) still allocated: "
                f"{', '.join(_describe(s) for s in paid)} - burning compute units. "
                "Stop with `colab stop -s <name>` when done."
            )
        }
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
