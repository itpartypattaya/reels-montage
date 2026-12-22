"""The 2026-12-22 review of the online add-on and the release check: each test is the case that went wrong.
No network: the resolver, the services and the server are stand-ins on this computer."""
import email.message
import http.client
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import urllib.error
import urllib.request
import urllib.response
from types import SimpleNamespace

import pytest

from conftest import ADDON, write_json
from test_plan import plan_project
from test_release_check import CHECK
from test_review_2026_12_19_addon import gen, read, server  # noqa: F401
from test_translate_online import KEY, run as translate, shaped, tr  # noqa: F401


# --- paid generation: what was sent and what was not --------------------------------------------------------------------

def new_insert(i):
    return {"id": i, "kind": "broll", "source": "generated", "status": "pending", "dur": 3, "gen": {"engine": "model", "seconds": 4}}


@pytest.fixture
def paid(gen, tmp_path, monkeypatch):
    """Three inserts with a yes to the price; -> (genfootage, the plan file, run)."""
    monkeypatch.delenv("REELS_OFFLINE", raising=False)
    plan = write_json(tmp_path / "visual_plan.json", {"inserts": [new_insert(i) for i in ("b01", "b02", "b03")]})
    return gen, plan, lambda: gen.cmd_run(SimpleNamespace(edit="4821", yes=True))


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.parametrize("cause", ["no such name", "refused"])
def test_a_request_that_never_left_does_not_block_the_inserts(paid, monkeypatch, cause):
    # the Wi-Fi dropped after the yes: nothing reached the service, so the same command works when it is back
    gen, plan, run = paid
    port = closed_port()

    def resolve(*a, **k):
        if cause == "no such name":
            raise socket.gaierror(11001, "getaddrinfo failed")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    run()
    for i in read(plan)["inserts"]:
        assert "job" not in i["gen"], i
        assert i["status"] == "pending" and "nothing was charged" in i["fallback"], i
    sent = []
    monkeypatch.setattr(gen, "fal_submit", lambda *a: sent.append(a) or {
        "request_id": f"r{len(sent)}", "status_url": "https://queue.fal.run/s", "response_url": "https://queue.fal.run/r"})
    monkeypatch.setattr(gen, "finish_job", lambda *a: None)
    run()
    assert len(sent) == 3 and [i["gen"]["job"]["request_id"] for i in read(plan)["inserts"]] == ["r1", "r2", "r3"]


@pytest.mark.parametrize("ex", [
    TimeoutError("timed out"), ConnectionResetError("reset"), ConnectionRefusedError("refused while reading the answer"),
    http.client.RemoteDisconnected("closed without response"), urllib.error.URLError(TimeoutError("timed out")),
    urllib.error.URLError(ConnectionResetError("reset")), urllib.error.HTTPError("https://queue.fal.run/x", 502, "Bad Gateway", {}, None)],
    ids=lambda ex: type(ex).__name__)  # pytest asks the error for a name, and Python 3.9 stops on an HTTPError without a body
def test_a_request_that_may_have_arrived_stays_maybe_paid(paid, monkeypatch, ex):
    gen, plan, run = paid
    calls = []
    monkeypatch.setattr(gen, "open_url", lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(ex))
    run()
    assert [i["gen"]["job"]["state"] for i in read(plan)["inserts"]] == ["unknown"] * 3
    run()
    assert len(calls) == 3  # never sent twice


def test_a_refused_connection_after_a_redirect_stays_maybe_paid(paid, monkeypatch):
    # the first address took the request and pointed elsewhere; the second refusing proves nothing about the first
    gen, plan, run = paid
    seen = []

    def https_open(self, req):
        seen.append(req.full_url)
        if req.full_url.endswith("/moved"):
            raise urllib.error.URLError(ConnectionRefusedError("refused"))
        headers = email.message.Message()
        headers["Location"] = "https://queue.fal.run/moved"
        r = urllib.response.addinfourl(io.BytesIO(b""), headers, req.full_url, 302)
        r.msg = "Found"
        return r
    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", https_open)
    run()
    assert len(seen) == 3 and not any(u.endswith("/moved") for u in seen), seen  # the order went to its own address only
    assert [i["gen"]["job"]["state"] for i in read(plan)["inserts"]] == ["unknown"] * 3


def test_the_number_of_a_paid_order_is_shown_when_the_plan_cannot_be_written(paid, monkeypatch, capsys):
    # the plan was broken by a hand edit while the order was being sent: the order is paid, its number must not vanish
    gen, plan, run = paid
    job = {"request_id": "req-4821", "status_url": "https://queue.fal.run/x/status", "response_url": "https://queue.fal.run/x"}

    def submit(*a):
        plan.write_text(plan.read_text(encoding="utf-8")[:-20], encoding="utf-8")
        return job
    monkeypatch.setattr(gen, "fal_submit", submit)
    with pytest.raises(json.JSONDecodeError):
        run()
    said = capsys.readouterr()
    assert all(v in said.out + said.err for v in ("b01", *job.values()))


# --- the paid stock clip ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("page", [b"<html>expired</html>", b"\r\n<!DOCTYPE html><p>later</p>", b'{"message": "try later"}'])
def test_a_page_instead_of_the_paid_clip_is_not_kept(tr, tmp_path, monkeypatch, page):
    # code 200 and a page: it was saved as the clip and every later pick took it; the paid link was gone
    import stock
    clip = b"\x00\x00\x00\x18ftypmp42" + b"x" * 40
    asked, bodies = [], [page, clip]
    monkeypatch.setattr(stock, "http_json", lambda url, **k: asked.append(url) or {"data": {"url": "https://cdn.test/a.mp4"}})

    def download(url, dest, **k):
        dest.write_bytes(bodies.pop(0))
        return dest
    monkeypatch.setattr(stock, "download", download)
    p = next(x for x in stock.PROVIDERS if x.name == "magnific")
    c = {"provider": "magnific", "id": "77"}
    with pytest.raises(RuntimeError, match="magnific-77.link"):
        p.fetch(c, tmp_path)
    assert not (tmp_path / "magnific-77.mp4").exists()
    assert p.fetch(c, tmp_path).read_bytes() == clip
    assert len(asked) == 1 and not (tmp_path / "magnific-77.link").exists()  # one paid link for both tries


# --- a paid translation cut off -----------------------------------------------------------------------------------------

def test_a_translation_cut_off_keeps_its_whole_phrases(tr, project, monkeypatch, capsys):
    # the model reached its length limit: the phrases before the cut are paid for and stay, the next run asks for the rest
    e = plan_project(project)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    asked = []

    def post(u, body, h, t, a):
        ids = [p["id"] for p in json.loads(json.loads(body)["messages"][0]["content"])["phrases"]]
        asked.append(ids)
        whole = json.dumps({"phrases": [{"id": i, "text": f'Ja {{"{i}"}}.'} for i in ids]})
        return shaped("anthropic", whole if len(asked) > 1 else whole[:whole.index(ids[2]) + 20])
    monkeypatch.setattr(tr, "post", post)
    assert translate(tr, "--provider", "anthropic", "--yes") == 2
    doc = read(e / "subs" / "de.json")
    ids = asked[0]
    assert {p["id"]: p["text"] for p in doc["phrases"] if p["text"]} == {i: f'Ja {{"{i}"}}.' for i in ids[:2]}
    assert "cut off" in capsys.readouterr().err
    translate(tr, "--provider", "anthropic", "--yes")
    assert asked[1] == ids[2:]


# --- the server cut-out: a Python with Pillow -----------------------------------------------------------------------------

@pytest.fixture
def box(server, project, tmp_path, monkeypatch):
    """The server: its shell is this computer's sh with a home of its own; install(path) puts rembg or a Python there."""
    home, path = tmp_path / "home", tmp_path / "bin"

    def install(where, body):
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8", newline="\n")
        where.chmod(0o755)
    install(path / "free", "echo 'Mem: 16000 1 1 1 1 15000'")
    install(path / "df", "echo head; echo '/dev/x 90000 1 80000 1% /tmp'")
    env = {**os.environ, "HOME": home.as_posix(), "PATH": str(path) + os.pathsep + os.environ["PATH"]}

    def ssh(cmd, check=True, timeout=3600, stdin=None):
        return subprocess.run([shutil.which("sh"), "-c", cmd], capture_output=True, text=True, env=env, input=stdin)
    monkeypatch.setattr(server, "ssh", ssh)
    for name in ("REMBG", "REMBG_NAME", "PY"):
        monkeypatch.setattr(server, name, getattr(server, name))
    monkeypatch.setattr(server.shutil, "which", lambda tool, _w=shutil.which: _w(tool) or tool)  # scp is not used here
    monkeypatch.delenv("REELS_OFFLINE", raising=False)
    write_json(project / "it-reelsmaker.json", {"matte": {"server_rembg": "~/.local/bin/rembg"}})
    server.configure(SimpleNamespace(host="box", rembg=None))
    install(home / ".local" / "bin" / "rembg", "exit 0")
    return SimpleNamespace(server=server, install=install, home=home, path=path, ssh=ssh)


PILLOW, NO_PILLOW = "echo pillow", "echo 'No module named PIL' >&2; exit 1"
needs_sh = pytest.mark.skipif(not shutil.which("sh"), reason="needs a POSIX shell")


@needs_sh
def test_rembg_in_the_users_bin_folder_uses_the_systems_python(box):
    # pip install --user: rembg in ~/.local/bin with no python beside it; the whole cut-out ran and then was thrown away
    box.install(box.path / "python3", PILLOW)
    assert box.server.server_ok(100) is None
    assert box.ssh(f"{box.server.PY} - out").stdout.strip() == "pillow"  # the last step of the cut-out can run


@needs_sh
def test_the_python_of_rembgs_venv_is_kept(box):
    box.install(box.path / "python3", NO_PILLOW)
    box.install(box.home / ".local" / "bin" / "python", PILLOW)
    assert box.server.server_ok(100) is None
    assert box.ssh(f"{box.server.PY} - out").stdout.strip() == "pillow"


@needs_sh
def test_no_python_with_pillow_is_said_before_the_frames_are_sent(box):
    box.install(box.path / "python3", NO_PILLOW)
    why = box.server.server_ok(100)
    assert why and "Pillow" in why and "matte.server_python" in why


# --- the release check --------------------------------------------------------------------------------------------------

def test_a_new_file_is_checked_for_private_terms_before_git_add(tmp_path, monkeypatch):
    # the check runs before the commit, when a new file is not in git yet: it said 0 errors and the name was published
    spec = importlib.util.spec_from_file_location("check_release_new_files", CHECK)
    cr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cr)
    root = tmp_path / "repo"
    (root / "tests").mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True)  # noqa: E731
    git("init")
    (root / ".gitignore").write_text("build/\n", encoding="utf-8")
    git("add", ".gitignore")
    (root / ".git" / "info").mkdir(exist_ok=True)
    (root / ".git" / "info" / "exclude").write_text("NOTES.md\n", encoding="utf-8")
    (root / "build").mkdir()
    for f in ("tests/new.py", "tests/Acmebrand.txt", "build/out.txt", "NOTES.md"):  # the last two stay on this computer
        (root / f).write_text("made for " + ("AcmeBrand" if "Acme" not in f else "nobody"), encoding="utf-8")
    monkeypatch.setattr(cr, "ROOT", root)
    cr.check_repo_terms(["AcmeBrand"])
    assert sorted(cr.errors) == ["tests/Acmebrand.txt: private term 'AcmeBrand' in the file name",
                                 "tests/new.py: private term 'AcmeBrand'"]
