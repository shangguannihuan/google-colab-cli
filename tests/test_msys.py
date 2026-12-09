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

"""Undoing Git Bash's path rewriting for values meant for the Colab VM."""

import subprocess
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from colab_cli import msys
from colab_cli.cli import app
from colab_cli.commands.execution import _parse_env_vars

runner = CliRunner()

GIT = "C:/Program Files/Git"
TMP = "C:/Users/u/AppData/Local/Temp"


@pytest.fixture
def git_bash(monkeypatch):
    monkeypatch.setenv("MSYSTEM", "MINGW64")
    monkeypatch.setattr(msys, "_rewritten_mounts", lambda: ((TMP, "/tmp"), (GIT, "")))


@pytest.mark.parametrize(
    "received, typed",
    [
        (f"{GIT}/content/x", "/content/x"),
        (f"--out={GIT}/content/ckpt", "--out=/content/ckpt"),
        (f"-I{GIT}/content/inc", "-I/content/inc"),
        (f"NAME={GIT}/content/d", "NAME=/content/d"),
        (f"{GIT}/", "/"),
        (f"{TMP}/x", "/tmp/x"),
        ("c:/program files/git/content/x", "/content/x"),
    ],
)
def test_to_remote_undoes_git_bash_rewrites(git_bash, received, typed):
    """``received`` is what Git Bash passed a Windows program for ``typed``."""
    assert msys.to_remote(received) == typed


@pytest.mark.parametrize(
    "value",
    [
        "/content/x",
        "content/x",
        "cd /content && ls",
        "C:/Program Files/Gitlab/x",
        "C:/data/x.csv",
        "",
    ],
)
def test_to_remote_leaves_other_values_alone(git_bash, value):
    assert msys.to_remote(value) == value


def test_to_remote_changes_nothing_outside_git_bash(monkeypatch):
    monkeypatch.delenv("MSYSTEM", raising=False)
    monkeypatch.setattr(msys, "_rewritten_mounts", lambda: ((GIT, ""),))
    assert msys.to_remote(f"{GIT}/content/x") == f"{GIT}/content/x"


@pytest.fixture
def fresh_mounts():
    msys._rewritten_mounts.cache_clear()
    yield
    msys._rewritten_mounts.cache_clear()


def test_rewritten_mounts_come_from_cygpath(monkeypatch, fresh_mounts):
    printed = {"/tmp": TMP + "\n", "/": GIT + "/\n"}
    monkeypatch.setattr(msys.shutil, "which", lambda name: "cygpath")
    monkeypatch.setattr(
        msys.subprocess,
        "run",
        lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, printed[argv[-1]]),
    )
    assert msys._rewritten_mounts() == ((TMP, "/tmp"), (GIT, ""))


def test_rewritten_mounts_without_cygpath(monkeypatch, fresh_mounts):
    monkeypatch.setattr(msys.shutil, "which", lambda name: None)
    assert msys._rewritten_mounts() == ()


@patch("colab_cli.commands.files.ContentsClient")
def test_ls_lists_the_remote_path_as_typed(contents_cls, git_bash, mock_common_state):
    mock_common_state.resolve_session.return_value = "s1"
    mock_common_state.store.get.return_value = MagicMock()
    contents_cls.return_value.list_dir.return_value = {"type": "file", "name": "x"}

    result = runner.invoke(app, ["ls", "-s", "s1", f"{GIT}/content/x"])

    assert result.exit_code == 0, result.output
    contents_cls.return_value.list_dir.assert_called_once_with("/content/x")


@patch("colab_cli.commands.files.ContentsClient")
def test_download_converts_only_the_remote_path(
    contents_cls, git_bash, mock_common_state
):
    """The local path is used as Git Bash passed it."""
    mock_common_state.resolve_session.return_value = "s1"
    mock_common_state.store.get.return_value = MagicMock()
    local = f"{TMP}/out.txt"

    result = runner.invoke(app, ["download", "-s", "s1", f"{GIT}/content/o.txt", local])

    assert result.exit_code == 0, result.output
    contents_cls.return_value.download.assert_called_once_with("/content/o.txt", local)


def test_env_values_are_used_as_typed(git_bash):
    assert _parse_env_vars([f"DATA={GIT}/content/data"]) == {"DATA": "/content/data"}
