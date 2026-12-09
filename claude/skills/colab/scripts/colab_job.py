#!/usr/bin/env python3
"""Detached background jobs on a Colab session.

`colab exec` gives up after 30 s without output and an agent's shell call is
capped at ~10 minutes, so training runs, big downloads and other long jobs
must not run in the foreground. This helper launches a command on the VM as a
detached process (it survives the `colab exec` call that started it, writes
its own log and exit code under /content/.colab_jobs/) and lets you poll it.

Every operation is a single `colab exec` call; command text is passed through
`--env`, never spliced into Python source.

Usage:
  colab_job.py start  -s SESSION [-j JOB] [--cwd DIR] [--upload LOCAL[:REMOTE]]... -- CMD...
  colab_job.py status -s SESSION -j JOB [--tail N]
  colab_job.py wait   -s SESSION -j JOB [--timeout SEC] [--interval SEC] [--tail N]
  colab_job.py logs   -s SESSION -j JOB [--tail N | --offset BYTES]
  colab_job.py list   -s SESSION
  colab_job.py kill   -s SESSION -j JOB

Exit codes: 0 ok / job succeeded, job's own code if it failed, 124 still
running when `wait` timed out, 3 job lost (died without exit code),
4 unknown job, 2 usage or colab CLI error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid

MARK = "__COLABJOB__"
TAIL_MARK = "__COLABJOB_TAIL__"

REMOTE = r'''
import json, os, signal, subprocess, time
D = "/content/.colab_jobs"
os.makedirs(D, exist_ok=True)
op = os.environ["CJ_OP"]
job = os.environ.get("CJ_JOB", "")
n_tail = int(os.environ.get("CJ_TAIL", "0") or 0)
offset = os.environ.get("CJ_OFFSET", "")

def paths(j):
    return {k: f"{D}/{j}.{k}" for k in ("json", "log", "exit")}

def info(j):
    p = paths(j)
    if not os.path.exists(p["json"]):
        return {"job": j, "state": "missing"}
    with open(p["json"]) as f:
        meta = json.load(f)
    code = None
    if os.path.exists(p["exit"]):
        with open(p["exit"]) as f:
            raw = f.read().strip()
        code = int(raw) if raw.lstrip("-").isdigit() else -1
        state = "succeeded" if code == 0 else "failed"
        end = os.path.getmtime(p["exit"])
    else:
        alive = False
        try:
            with open(f"/proc/{meta['pid']}/stat") as f:
                alive = f.read().rsplit(")", 1)[-1].split()[0] != "Z"
        except OSError:
            pass
        state = "running" if alive else "lost"
        end = time.time()
    meta.update(job=j, state=state, exit_code=code,
                elapsed_s=round(end - meta["started"]),
                log_bytes=os.path.getsize(p["log"]) if os.path.exists(p["log"]) else 0)
    return meta

def tail(j, n):
    p = paths(j)["log"]
    if n <= 0 or not os.path.exists(p):
        return None
    with open(p, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 262144))
        data = f.read().decode("utf-8", "replace").replace("\r", "\n")
    return [l for l in data.split("\n") if l.strip()][-n:]

def from_offset(j, off):
    p = paths(j)["log"]
    if not os.path.exists(p):
        return None, 0
    with open(p, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        start = min(max(off, size - 262144), size)
        f.seek(start)
        return f.read().decode("utf-8", "replace"), size

text = None
if op == "start":
    p = paths(job)
    if os.path.exists(p["json"]) and info(job)["state"] == "running":
        out = {"job": job, "error": "already running"}
    else:
        for k in ("exit", "log"):
            if os.path.exists(p[k]):
                os.remove(p[k])
        env = dict(os.environ, CJ_EXITF=p["exit"], PYTHONUNBUFFERED="1")
        script = ('{ cd "$CJ_CWD" && eval "$CJ_CMD"; }; rc=$?; '
                  'echo $rc > "$CJ_EXITF.tmp" && mv "$CJ_EXITF.tmp" "$CJ_EXITF"')
        with open(p["log"], "ab") as log:
            proc = subprocess.Popen(["bash", "-c", script], stdout=log,
                                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    start_new_session=True, env=env)
        with open(p["json"], "w") as f:
            json.dump({"pid": proc.pid, "cmd": os.environ["CJ_CMD"],
                       "cwd": os.environ["CJ_CWD"], "started": time.time(),
                       "log": p["log"]}, f)
        time.sleep(1.0)
        out = info(job)
elif op == "status":
    out = info(job)
    text = tail(job, n_tail)
elif op == "logs":
    out = info(job)
    if offset:
        chunk, out["next_offset"] = from_offset(job, int(offset))
        text = chunk.split("\n") if chunk else None
    else:
        text = tail(job, n_tail or 50)
elif op == "list":
    jobs = sorted(f[:-5] for f in os.listdir(D) if f.endswith(".json"))
    out = {"jobs": [info(j) for j in jobs]}
elif op == "kill":
    out = info(job)
    if out.get("state") == "running":
        try:
            os.killpg(out["pid"], signal.SIGTERM)
            for _ in range(20):
                time.sleep(0.5)
                if info(job)["state"] != "running":
                    break
            else:
                os.killpg(out["pid"], signal.SIGKILL)
        except ProcessLookupError:
            pass
        if not os.path.exists(paths(job)["exit"]):
            with open(paths(job)["exit"], "w") as f:
                f.write("143")
        out = info(job)
else:
    out = {"error": f"unknown op {op}"}
print("''' + MARK + r'''" + json.dumps(out, ensure_ascii=False))
if text is not None:
    print("''' + TAIL_MARK + r'''")
    print("\n".join(text))
'''


def _colab_base(args) -> list[str]:
    exe = os.environ.get("COLAB_BIN") or shutil.which("colab") or "colab"
    base = [exe]
    if args.config:
        base += ["--config", args.config]
    if args.auth:
        base += ["--auth", args.auth]
    return base


def _remote(args, op: str, **env: str) -> tuple[dict, str | None]:
    cmd = _colab_base(args) + ["exec", "-s", args.session, "--timeout", "120"]
    cmd += ["--env", f"CJ_OP={op}"]
    for k, v in env.items():
        cmd += ["--env", f"{k}={v}"]
    proc = subprocess.run(
        cmd, input=REMOTE, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    out = proc.stdout
    if MARK not in out:
        sys.stderr.write(out + proc.stderr)
        if "To authorize colab-cli" in out + proc.stderr:
            sys.stderr.write(
                "\n[colab_job] Not signed in. Ask the user to run `colab sessions` "
                "in their own terminal and complete the Google sign-in.\n"
            )
        sys.exit(2)
    after = out.split(MARK, 1)[1]
    line, _, rest = after.partition("\n")
    data = json.loads(line)
    text = None
    if TAIL_MARK in rest:
        text = rest.split(TAIL_MARK, 1)[1].lstrip("\n").rstrip("\n")
    return data, text


def _emit(data: dict, text: str | None) -> None:
    print(json.dumps(data, ensure_ascii=False))
    if text is not None:
        print("---- log ----")
        print(text)


def _exit_for(data: dict) -> int:
    state = data.get("state")
    if data.get("error"):
        return 2
    if state == "succeeded":
        return 0
    if state == "failed":
        code = data.get("exit_code") or 1
        return code if 0 < code < 256 else 1
    if state == "running":
        return 0
    if state == "lost":
        return 3
    return 4


def cmd_start(args) -> int:
    if not args.command or args.command == ["--"]:
        print("colab_job.py start: missing command after --", file=sys.stderr)
        return 2
    mounts = _git_bash_mounts()
    for spec in args.upload or []:
        if mounts and ";" in spec:
            local, sep, remote = spec.partition(";")
            remote = remote.replace("\\", "/")
        elif _looks_like_drive(spec):
            local, sep, remote = _split_drive(spec)
        else:
            local, sep, remote = spec.partition(":")
        if sep:
            remote = _to_remote(remote, mounts)
        else:
            remote = "/content/" + os.path.basename(local.replace("\\", "/"))
        r = subprocess.run(_colab_base(args) + ["upload", "-s", args.session, local, remote])
        if r.returncode != 0:
            print(f"[colab_job] upload failed: {spec}", file=sys.stderr)
            return 2
    job = args.job or time.strftime("job-%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    command = args.command[1:] if args.command[0] == "--" else args.command
    command = [_to_remote(a, mounts) for a in command]
    line = command[0] if len(command) == 1 else _bash_join(command)
    cwd = _to_remote(args.cwd, mounts)
    data, text = _remote(args, "start", CJ_JOB=job, CJ_CMD=line, CJ_CWD=cwd)
    _emit(data, text)
    if data.get("state") in ("failed", "lost"):
        return _exit_for(data)
    return 2 if data.get("error") else 0


def _looks_like_drive(spec: str) -> bool:
    return len(spec) > 2 and spec[1] == ":" and spec[0].isalpha() and spec[2] in "\\/"


def _split_drive(spec: str) -> tuple[str, str, str]:
    local, sep, remote = spec[2:].partition(":")
    return spec[:2] + local, sep, remote


def _git_bash_mounts() -> list[tuple[str, str]]:
    """(Windows path, POSIX path) of the mounts Git Bash expands, if it ran us.

    Git Bash rewrites arguments that look like POSIX paths before it starts a
    Windows program such as python: `/content/x` arrives as
    `C:/Program Files/Git/content/x`, and `LOCAL:/content/x` as a Windows
    path list, with `;` between the two. Paths on the VM never
    name a drive, so values meant for the VM get the rewriting undone, as
    colab_cli/msys.py does for the colab CLI.
    """
    cygpath = shutil.which("cygpath") if os.environ.get("MSYSTEM") else None
    if not cygpath:
        return []
    mounts = []
    for posix in ("/tmp", "/"):
        try:
            out = subprocess.run([cygpath, "-m", posix], capture_output=True,
                                 text=True, timeout=10, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        if out.strip().rstrip("/"):
            mounts.append((out.strip().rstrip("/"), posix.rstrip("/")))
    return mounts


def _to_remote(value: str, mounts: list[tuple[str, str]]) -> str:
    for windows, posix in mounts:
        prefix = re.escape(windows)
        value = re.sub(prefix + "(?=/)", lambda _: posix, value, flags=re.I)
        value = re.sub(prefix + "$", lambda _: posix or "/", value, flags=re.I)
    return value


def _bash_join(argv: list[str]) -> str:
    return " ".join("'" + a.replace("'", "'\"'\"'") + "'" for a in argv)


def cmd_status(args) -> int:
    data, text = _remote(args, "status", CJ_JOB=args.job, CJ_TAIL=str(args.tail))
    _emit(data, text)
    return _exit_for(data)


def cmd_wait(args) -> int:
    deadline = time.monotonic() + args.timeout
    while True:
        data, _ = _remote(args, "status", CJ_JOB=args.job, CJ_TAIL="0")
        state = data.get("state")
        if state != "running":
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sys.stderr.write(f"[colab_job] {args.job}: running {data.get('elapsed_s')}s\n")
        sys.stderr.flush()
        time.sleep(min(args.interval, max(remaining, 1)))
    data, text = _remote(args, "status", CJ_JOB=args.job, CJ_TAIL=str(args.tail))
    _emit(data, text)
    if data.get("state") == "running":
        return 124
    return _exit_for(data)


def cmd_logs(args) -> int:
    env = {"CJ_JOB": args.job, "CJ_TAIL": str(args.tail)}
    if args.offset is not None:
        env["CJ_OFFSET"] = str(args.offset)
    data, text = _remote(args, "logs", **env)
    _emit(data, text)
    return 0 if data.get("state") != "missing" else 4


def cmd_list(args) -> int:
    data, _ = _remote(args, "list")
    for j in data.get("jobs", []):
        print(json.dumps(j, ensure_ascii=False))
    if not data.get("jobs"):
        print("[colab_job] no jobs on this session")
    return 0


def cmd_kill(args) -> int:
    data, _ = _remote(args, "kill", CJ_JOB=args.job)
    _emit(data, None)
    return 0 if data.get("state") in ("failed", "succeeded", "lost") else _exit_for(data)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-s", "--session", required=True)
    common.add_argument("--config", help="colab --config (isolated session state)")
    common.add_argument("--auth", choices=["oauth2", "adc"])

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="op", required=True)

    p = sub.add_parser("start", parents=[common])
    p.add_argument("-j", "--job")
    p.add_argument("--cwd", default="/content")
    p.add_argument("--upload", action="append", metavar="LOCAL[:REMOTE]")
    p.add_argument("command", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_start)

    p = sub.add_parser("status", parents=[common])
    p.add_argument("-j", "--job", required=True)
    p.add_argument("--tail", type=int, default=20)
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("wait", parents=[common])
    p.add_argument("-j", "--job", required=True)
    p.add_argument("--timeout", type=float, default=540, help="seconds (default 540, under the 10-min tool cap)")
    p.add_argument("--interval", type=float, default=30)
    p.add_argument("--tail", type=int, default=30)
    p.set_defaults(fn=cmd_wait)

    p = sub.add_parser("logs", parents=[common])
    p.add_argument("-j", "--job", required=True)
    p.add_argument("--tail", type=int, default=50)
    p.add_argument("--offset", type=int, help="return log bytes from this offset (use next_offset)")
    p.set_defaults(fn=cmd_logs)

    p = sub.add_parser("list", parents=[common])
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("kill", parents=[common])
    p.add_argument("-j", "--job", required=True)
    p.set_defaults(fn=cmd_kill)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
