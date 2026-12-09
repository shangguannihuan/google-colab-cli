---
name: colab
description: Control Google Colab cloud runtimes (CPU/GPU T4 L4 A100 H100/TPU) from this Windows machine through the `colab` CLI — provision a VM, run local scripts or notebooks on it, run long training jobs in the background and poll them, move files, and shut it down. Use whenever the user wants to use Colab, a cloud GPU/TPU, "Colab 算力", train or fine-tune a model, run something too heavy for this PC, or asks about running Colab sessions, compute units or jobs.
---

# Colab control (Windows)

`colab` is installed on this machine from the Windows port at
the `windows-port` branch (install: `uv tool install --force <checkout>`). A **session** is a live
Jupyter kernel on a rented Colab VM. `colab new` allocates it (GPU/TPU burn
compute units), `colab stop` releases it. Kernel state (imports, variables)
persists across `colab exec` calls on the same session. Remote working
directory is `/content`.

Commands may print `[colab] A new version of Colab CLI is available ... Run
'uv tool install -U google-colab-cli'` (on stdout). Ignore it, and never run
that or `colab update --install`: it replaces this Windows port with the
PyPI build. To update, merge upstream into the `windows-port` checkout and
reinstall it with `uv tool install --force <checkout>`.

Full official reference: run `colab skill` (long; read the relevant part only
when something below doesn't cover it). `colab help <cmd>` for flags.

Helper scripts live next to this file:
- `scripts/colab_job.py` — detached background jobs on the VM (start / wait / logs / kill).
- `scripts/session_guard.py` — hook that reminds about sessions left running.

Run them with `python "<skill dir>/scripts/colab_job.py" ...`.

## Rules

1. **Cost gate.** Before `colab new`/`colab run` with `--gpu`/`--tpu`, or
   `--high-mem`, tell the user which accelerator and ask, unless they already
   asked for that accelerator in this conversation. CPU sessions don't need
   asking. If unsure about budget, run `colab usage` first and report it.
2. **Always name sessions**: `-s <name>` on every command. Never rely on the
   auto-generated name.
3. **Look before you allocate**: at the start of Colab work run
   `colab sessions` — reuse a live session instead of creating a new one.
4. **Clean up**: `colab stop -s <name>` when the work is done, and say so.
   If you leave a session running on purpose (job still training), tell the
   user its name and that it's billing.
5. **Never run interactively**: no bare `colab repl`, bare `colab ssh`,
   `colab auth`, or `colab drivemount` — they wait for a human and hang the
   tool. Hand those to the user (`! colab drivemount -s <name>` in the prompt,
   or their own terminal).
6. **Never foreground anything long.** `colab exec` fails after 30 s with no
   output (`--timeout`), and a tool call is capped at 10 min. Anything that may
   exceed ~5 min goes through `colab_job.py` (see below).

## Sign-in

If any command prints `To authorize colab-cli, visit this URL`, the user isn't
signed in and the command will hang/fail waiting for a pasted code. Stop and
ask the user to run `colab sessions` in **their own** PowerShell window and
complete the Google sign-in (the token is then kept in Windows Credential
Manager). Do not try to complete OAuth yourself. `colab whoami` (hidden
command) shows the active account and scopes once signed in.

## Choosing how to run code

| Need | Use |
|---|---|
| Quick snippet / inspect state (< 30 s per silent stretch) | write code to a scratch `.py`, `colab exec -s S -f file.py` |
| Slow but bounded step (pip install, dataset download, a few minutes) | `colab exec -s S -f file.py --timeout 0`, or `colab install -s S pkg...` |
| Self-contained script, fresh VM, auto teardown, < ~8 min | `colab run --gpu T4 script.py args...` (stdout = script output, stderr = `[colab]` chatter) |
| Training / anything long or of unknown length | `colab_job.py start` + `wait` |
| Shell command on the VM | `colab ssh -s S -- "nvidia-smi"` (add `</dev/null` in Bash); fallback `!cmd` lines via `colab exec` |
| Run a notebook | `colab exec -s S -f nb.ipynb` → writes `nb_output.ipynb` locally |

Windows specifics:
- **Prefer `-f file.py` over piping.** Write code to a file in the scratchpad
  and pass it; this avoids PowerShell/Bash quoting and `!` history expansion.
  Files are read as UTF-8, so Chinese text is fine.
- Piped output from `colab` is UTF-8 on this port.
- Git Bash rewrites arguments that start with `/` into Windows paths before
  any Windows program sees them (`/content/x` arrives as
  `C:/Program Files/Git/content/x`). `colab` and `colab_job.py` undo that for
  everything bound for the VM (remote paths, `--env` values, `run`, `ssh --`
  and job arguments, `--cwd`, `--upload LOCAL:REMOTE`), so the examples here
  work as written in the Bash tool; local paths may be relative, `C:/...` or
  `/c/...`. Other Windows programs (plain `python -c`, etc.) still get the
  rewritten form. In PowerShell, pipe with `Get-Content file.py | colab exec
  -s S` only if you must.
- Pass untrusted values with `--env NAME=VALUE` and read `os.environ` on the VM —
  never interpolate them into code or shell lines.

`colab exec` exit status follows CPython: uncaught exception → 1,
`sys.exit(N)` → N. Check it.

## Long jobs (`colab_job.py`)

```bash
J="python $HOME/.claude/skills/colab/scripts/colab_job.py"

# upload a local script (default remote path /content/<basename>) and start it detached
$J start -s gpu1 -j train1 --upload ./train.py -- python train.py --epochs 3
# block up to 9 min, then print state + log tail; exit 124 = still running
$J wait -s gpu1 -j train1 --timeout 540 --tail 30
# incremental log: pass the previous next_offset to get only new output
$J logs -s gpu1 -j train1 --offset 0
$J status -s gpu1 -j train1 --tail 20
$J list -s gpu1
$J kill -s gpu1 -j train1
```

- Each line of output starts with a JSON summary:
  `{"job", "state": running|succeeded|failed|lost|missing, "exit_code", "elapsed_s", "log_bytes", ...}`.
- Jobs run under `bash -c` in `--cwd` (default `/content`) with
  `PYTHONUNBUFFERED=1`; the log is `/content/.colab_jobs/<job>.log`.
- For multi-hour jobs: start it, then run `wait` with `run_in_background: true`
  in the Bash tool, or loop `wait` calls; report progress from the log tail
  between waits rather than going silent. Write checkpoints to `/content`
  (or Drive, if the user mounted it) — a VM can be reclaimed.
- `lost` = process died without writing an exit code (VM restarted, OOM-kill):
  read `logs`, then decide whether to rerun.
- Jobs survive `colab restart-kernel` but not `colab stop`.

## Files

- `colab upload -s S LOCAL /content/REMOTE`, `colab download -s S /content/REMOTE LOCAL`.
- `colab ls -s S /content/dir`, `colab rm -s S /content/path`.
- Bring results back **before** `colab stop` — everything on the VM is deleted.
- Big outputs: zip on the VM first (`colab ssh -s S -- "cd /content && zip -qr out.zip out"`).

## Typical GPU workflow

```bash
colab sessions                                   # anything already running?
colab new -s gpu1 --gpu T4                       # after user OK'd T4
colab ssh -s gpu1 -- "nvidia-smi --query-gpu=name,memory.total --format=csv" </dev/null
colab install -s gpu1 -r requirements.txt
$J start -s gpu1 -j train1 --upload ./train.py -- python train.py
$J wait  -s gpu1 -j train1                       # repeat until not 124
colab download -s gpu1 /content/model.pt ./model.pt
colab stop -s gpu1
```

## Errors & recovery

| Symptom | Action |
|---|---|
| `Backend rejected accelerator 'X'` (HTTP 400) on `colab new --gpu X` | No quota/entitlement for X. Tell the user; offer `--gpu T4` or CPU. |
| `Backend returned HTTP 503 while allocating X` (or 502/504) on `colab new --gpu X`, after a few minutes of retries | Usually no free capacity for X right now: H100, G4 and A100 come from a shared pool. Not a quota problem, and nothing was allocated or billed. The message's Terms of Service hint only applies to an account that has never started a runtime. Retry later or offer the user another GPU. |
| 401/403 | Auth/scopes. `colab whoami`; ask the user to sign in again (`colab logout`, then `colab sessions`). Never "fix" with `colab auth` (that's VM-side GCP creds). |
| "Session not found" / 404 | VM was reclaimed. `colab sessions`, then `colab new`; jobs and files on it are gone. |
| Kernel wedged / exec timeout | `colab restart-kernel -s S` (keeps VM and files). |
| ssh 429 / `no SSH public key found` | `colab ssh` needs `~/.ssh/id_<type>.pub` (e.g. `id_ed25519`) or `--identity PATH`; creating a key is the user's call. Meanwhile fall back to `!cmd` lines in a file run via `colab exec -f`. |
| Something unclear | `colab log -s S -n 20` (structured event history), `colab status -s S`. |

Isolate parallel experiments with the global flag `colab --config <path> ...`
(separate session-state file); pass the same `--config` to `colab_job.py`.
