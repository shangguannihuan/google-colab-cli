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

import os
import sys
from unittest.mock import MagicMock

import keyring
import keyring.backends.null
import pytest
import typer

from colab_cli.auth import AuthProvider


@pytest.fixture(autouse=True, scope="session")
def _isolate_home(tmp_path_factory):
    """Keep tests out of the real ~/.config/colab-cli.

    Every CLI invocation runs `setup_logging`, which appends to
    ~/.config/colab-cli/colab.log; without this, a test run writes tens of MB
    of mocked traffic into the developer's real log. Session-scoped because
    state stores resolve their paths once and cache them.
    """
    home = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("HOME", str(home))
        mp.setenv("USERPROFILE", str(home))
        yield


@pytest.fixture(autouse=True)
def _prompt_toolkit_dummy_output():
    """On Windows, prompt_toolkit needs a real console screen buffer.

    Under pytest stdout is captured, so constructing a PromptSession raises
    NoConsoleScreenBufferError. Give it a DummyOutput instead.
    """
    if sys.platform != "win32":
        yield
        return
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    with create_pipe_input() as pipe_input:
        with create_app_session(input=pipe_input, output=DummyOutput()):
            yield


def pytest_configure():
    """Permanently disable the host OS keyring for the pytest process."""
    os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
    keyring.set_keyring(keyring.backends.null.Keyring())


@pytest.fixture(autouse=True)
def block_real_browser(monkeypatch):
    """Never launch the host browser during unit tests.

    On Linux CI `webbrowser.open` silently fails, but on Windows/macOS it opens
    real tabs for any test that reaches a browser-opening path unmocked.
    """
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: False)


@pytest.fixture(autouse=True)
def _outside_git_bash(monkeypatch):
    """Run as from PowerShell even under Git Bash: no MSYS path rewriting.

    colab_cli.msys reverses Git Bash's rewriting only when MSYSTEM is set;
    tests that need it set it themselves.
    """
    monkeypatch.delenv("MSYSTEM", raising=False)


@pytest.fixture(autouse=True)
def mock_common_state(mocker):
    # Patch the state singleton in common.py
    mock_state = mocker.patch("colab_cli.common.state")

    # Setup standard mocks for properties
    mock_state.store = MagicMock()
    mock_state.client = MagicMock()
    mock_state.history = MagicMock()
    mock_state.auth_provider = AuthProvider.OAUTH2
    mock_state.config_path = None

    # Token refresh is covered in test_common.py; elsewhere just read the store.
    def get_session(name, ignore_missing_session=False):
        s = mock_state.store.get(name)
        if not s and not ignore_missing_session:
            typer.echo(f"[colab] Session '{name}' not found.")
            raise typer.Exit(1)
        return s

    mock_state.get_session.side_effect = get_session

    # Default behavior for sync_sessions
    mock_state.sync_sessions.return_value = ({}, [])

    # Global patch for ColabRuntime to prevent network calls
    # We patch it in the modules where it is imported and used
    mocker.patch("colab_cli.commands.session.ColabRuntime")
    mocker.patch("colab_cli.commands.execution.ColabRuntime")
    mocker.patch("colab_cli.commands.automation.ColabRuntime")
    mocker.patch("colab_cli.commands.run.ColabRuntime")

    return mock_state
