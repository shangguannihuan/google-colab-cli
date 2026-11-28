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

"""Regression tests for Windows-specific behavior."""

import io
import json
from unittest.mock import patch

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError
from typer.testing import CliRunner

from colab_cli import auth, auto_update, cli
from colab_cli.cli import app

runner = CliRunner()


class _LimitedKeyring(KeyringBackend):
    """In-memory keyring that mimics Windows Credential Manager's size cap."""

    priority = 1
    MAX_CHARS = 1280

    def __init__(self):
        super().__init__()
        self.store = {}

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        if len(password) > self.MAX_CHARS:
            raise OSError(1783, "CredWrite", "The stub received bad data")
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.store:
            raise PasswordDeleteError("not found")
        del self.store[(service, username)]


@pytest.fixture
def limited_keyring(monkeypatch):
    kr = _LimitedKeyring()
    keyring.set_keyring(kr)
    monkeypatch.setattr(auth, "_is_size_limited", lambda backend: True)
    return kr


def _token(size: int) -> str:
    return json.dumps({"token": "x" * size, "refresh_token": "r"})


def test_long_token_round_trips_through_chunks(limited_keyring):
    token = _token(5000)
    auth._save_token_to_keyring(token)

    header = limited_keyring.store[(auth.KEYRING_SERVICE_NAME, auth.KEYRING_USERNAME)]
    assert header.startswith(auth._CHUNK_HEADER_PREFIX)
    assert all(
        len(v) <= _LimitedKeyring.MAX_CHARS for v in limited_keyring.store.values()
    )
    assert auth._get_token_from_keyring() == token


def test_short_token_uses_single_entry(limited_keyring):
    token = _token(100)
    auth._save_token_to_keyring(token)
    assert limited_keyring.store == {
        (auth.KEYRING_SERVICE_NAME, auth.KEYRING_USERNAME): token
    }
    assert auth._get_token_from_keyring() == token


def test_shrinking_token_removes_stale_chunks(limited_keyring):
    auth._save_token_to_keyring(_token(5000))
    auth._save_token_to_keyring(_token(100))
    assert list(limited_keyring.store) == [
        (auth.KEYRING_SERVICE_NAME, auth.KEYRING_USERNAME)
    ]


def test_missing_chunk_reads_as_no_token(limited_keyring):
    auth._save_token_to_keyring(_token(5000))
    del limited_keyring.store[(auth.KEYRING_SERVICE_NAME, auth._chunk_username(1))]
    assert auth._get_token_from_keyring() is None


def test_delete_removes_all_chunks(limited_keyring):
    auth._save_token_to_keyring(_token(5000))
    assert auth._delete_token_from_keyring() is True
    assert limited_keyring.store == {}


def test_no_chunking_for_unlimited_backends(limited_keyring, monkeypatch):
    monkeypatch.setattr(auth, "_is_size_limited", lambda backend: False)
    with pytest.raises(OSError):
        auth._save_token_to_keyring(_token(5000))


@patch("colab_cli.commands.files.ContentsClient")
@patch("click.edit")
def test_edit_temp_file_is_writable_while_editing(
    mock_edit, mock_contents_class, mock_common_state
):
    """The temp file must be openable by name (download + external editor)."""
    mock_common_state.resolve_session.return_value = "s1"

    def fake_download(remote, local):
        with open(local, "w", encoding="utf-8") as f:
            f.write("old")

    mock_contents_class.return_value.download.side_effect = fake_download

    def fake_edit(filename, **kwargs):
        assert filename.endswith(".py")
        with open(filename, "w", encoding="utf-8") as f:
            f.write("new")

    mock_edit.side_effect = fake_edit
    result = runner.invoke(app, ["edit", "-s", "s1", "train.py"])
    assert result.exit_code == 0, result.output
    mock_contents_class.return_value.upload.assert_called_once()


def test_exec_reads_utf8_script(mock_common_state, tmp_path, mocker):
    script = tmp_path / "s.py"
    script.write_bytes("print('你好 🚀')\n".encode("utf-8"))
    mock_common_state.resolve_session.return_value = "s1"
    rt = mocker.patch("colab_cli.commands.execution.ColabRuntime")
    rt.return_value.execute_code.return_value = []

    result = runner.invoke(app, ["exec", "-s", "s1", "-f", str(script)])
    assert result.exit_code == 0, result.output
    sent = [c.args[0] for c in rt.return_value.execute_code.call_args_list]
    assert any("你好 🚀" in code for code in sent)


def test_windows_stdio_reconfigured_to_utf8_when_piped(monkeypatch):
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    monkeypatch.setattr(cli, "_python_utf8_mode", lambda: False)
    raw = io.BytesIO()
    fake = io.TextIOWrapper(raw, encoding="cp936")
    monkeypatch.setattr("sys.stdout", fake)
    monkeypatch.setattr("sys.stderr", io.TextIOWrapper(io.BytesIO(), encoding="cp936"))

    cli._configure_windows_stdio()
    fake.write("🚀")
    fake.flush()
    assert raw.getvalue() == "🚀".encode("utf-8")


def test_install_command_detects_uv_on_windows_path(monkeypatch):
    monkeypatch.setattr(
        "sys.executable",
        r"C:\Users\me\AppData\Roaming\uv\tools\google-colab-cli\Scripts\python.exe",
    )
    assert auto_update._get_install_command().startswith("uv tool install")


def test_win_vault_backend_is_detected():
    win = pytest.importorskip("keyring.backends.Windows")
    if not win.WinVaultKeyring.viable:
        pytest.skip("Windows Credential Manager not available")
    assert auth._is_size_limited(win.WinVaultKeyring())
    assert not auth._is_size_limited(_LimitedKeyring())
