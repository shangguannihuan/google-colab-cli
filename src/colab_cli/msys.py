# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Undo Git Bash's path rewriting in arguments meant for the Colab VM.

Before it starts a Windows program, Git for Windows' bash (MSYS2) rewrites
arguments that look like POSIX paths: ``/content/x`` arrives as
``C:/Program Files/Git/content/x``, ``--out=/content/x`` as
``--out=C:/Program Files/Git/content/x``, and ``/tmp/x`` as a path in the
Windows temp directory. That is right for local paths and wrong for paths on
the VM, which never name a Windows drive, so values meant for the VM go
through ``to_remote``.
"""

import functools
import os
import re
import shutil
import subprocess
from typing import Tuple


def to_remote(value: str) -> str:
    """Return ``value`` with Git Bash's path rewriting undone.

    Outside Git Bash (no ``MSYSTEM`` in the environment), and for values it
    did not rewrite, ``value`` comes back unchanged.
    """
    if not value or not os.environ.get("MSYSTEM"):
        return value
    for windows, posix in _rewritten_mounts():
        prefix = re.escape(windows)
        value = re.sub(prefix + "(?=/)", lambda _: posix, value, flags=re.I)
        value = re.sub(prefix + "$", lambda _: posix or "/", value, flags=re.I)
    return value


@functools.lru_cache(maxsize=1)
def _rewritten_mounts() -> Tuple[Tuple[str, str], ...]:
    """(Windows path, POSIX path) of the mounts Git Bash expands: /tmp and /."""
    cygpath = shutil.which("cygpath")
    if not cygpath:
        return ()
    mounts = []
    for posix in ("/tmp", "/"):
        try:
            windows = subprocess.run(
                [cygpath, "-m", posix],
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        if windows.rstrip("/"):
            mounts.append((windows.rstrip("/"), posix.rstrip("/")))
    return tuple(mounts)
