"""No test talks to the network. conftest.py loads this into the test process and puts this folder on PYTHONPATH, so the
Python scripts the tests start load it too (Python imports sitecustomize by itself). A connection or a name lookup
outside this computer is refused and written to TESTS_NETWORK_LOG: conftest.py fails the test that tried, even when the
code under test took the refusal for an ordinary network error.

An audit hook sees every connection the socket module makes, so a test's own stand-ins for the socket functions keep
working (a server of the test's own on 127.0.0.1 too)."""
import os
import sys

LOCAL = ("127.0.0.1", "::1", "localhost", "", None)


def _guard(event, args):
    if event == "socket.connect":
        address = args[1]
        host = address[0] if isinstance(address, tuple) else None  # a path: a socket on this computer
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
        host = args[0]
    else:
        return
    host = host.decode("ascii", "replace") if isinstance(host, bytes) else host
    if host in LOCAL:
        return
    log = os.environ.get("TESTS_NETWORK_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{event} {host}\n")
    raise OSError(f"the tests have no network: {event} {host}")


sys.addaudithook(_guard)
