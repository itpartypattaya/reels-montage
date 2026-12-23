"""The tests themselves: no real network and no real settings folder, whatever the order of the files."""
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

import conftest
from conftest import ADDON, ROOT, run_script

ANOTHER_COMPUTER = "192.0.2.1"  # TEST-NET-1: an address nobody has


def tried():
    """What the guard has written down, taken away: these tries were made on purpose."""
    text = conftest.NETWORK_LOG.read_text(encoding="utf-8")
    conftest.NETWORK_LOG.unlink()
    return text


def test_a_test_and_the_scripts_it_starts_have_no_network(project):
    with pytest.raises(OSError, match="no network"):
        socket.create_connection((ANOTHER_COMPUTER, 443), timeout=1)
    with pytest.raises(OSError, match="no network"):
        socket.getaddrinfo("example.com", 443)
    assert "192.0.2.1" in tried()
    code = f"import socket; socket.create_connection(({ANOTHER_COMPUTER!r}, 443), timeout=1)"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode and "no network" in r.stderr and "192.0.2.1" in tried()
    with socket.create_server(("127.0.0.1", 0)) as s:  # a test's own server on this computer still answers
        socket.create_connection(s.getsockname(), timeout=5).close()


def test_the_settings_folder_is_a_stand_in(project, monkeypatch):
    monkeypatch.syspath_prepend(str(ADDON))
    import reels_online
    assert Path.home() == conftest.HOME
    for f in (reels_online.KEYS_FILE, reels_online.CACHE, reels_online.LINKED_ADDONS):
        assert conftest.HOME in f.parents
    r = run_script("reels_online.py", "keys", "list", scripts=ADDON)
    assert str(conftest.HOME) in r.stdout


def test_another_copy_of_the_add_on_does_not_split_the_loaded_one(tmp_path):
    # review 2026-12-23: test_addon.py left the add-on's module out of sys.modules while voice_online still held it; the
    # fake service went into the new copy, and the next voice tests asked the real api.elevenlabs.io
    here = Path(__file__).parent
    order = [f"{here / 'test_voice_online.py'}::test_no_consent_no_voice_on_both_paths",
             f"{here / 'test_addon.py'}::test_online_scripts_with_home_and_relative_paths",
             f"{here / 'test_voice_online.py'}::test_a_library_voice_is_not_the_persons_own"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--basetemp", str(tmp_path / "t"),
                        *order], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0 and "3 passed" in r.stdout, r.stdout[-3000:] + r.stderr[-1000:]
