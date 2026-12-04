"""Run a local experiment with outbound Python sockets and git fetches disabled."""

import os
from pathlib import Path
import runpy
import sys


def no_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto"}:
        raise PermissionError(f"Outbound networking disabled: {event}")


if __name__ == "__main__":
    here=Path(__file__).resolve().parent
    name=sys.argv.pop(1)
    assert name in {"screen.py","physics.py","dp_native.py","campaign.py","figures.py","steady_only.py","single_receipt.py"}
    sys.path.insert(0,str(here))
    os.environ["GIT_NO_LAZY_FETCH"]="1"
    sys.addaudithook(no_network)
    runpy.run_path(str(here/name),run_name="__main__")
