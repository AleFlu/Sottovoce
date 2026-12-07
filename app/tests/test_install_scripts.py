"""
Comandi di installazione in una riga (``install/macos.sh``, ``install/windows.ps1``):
scaricano lo zip della release (``.github/workflows/build.yml``, job ``release``) e lo
mettono al suo posto. Qui si servono da un piccolo server locale, come farebbe GitHub.
"""

from __future__ import annotations

import functools
import http.server
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MAC = ROOT / "install" / "macos.sh"
WIN = ROOT / "install" / "windows.ps1"
BUILD = ROOT / ".github" / "workflows" / "build.yml"


def _asset(script: Path) -> str:
    match = re.search(r"releases/latest/download/([\w.-]+\.zip)", script.read_text("utf-8"))
    assert match, f"{script.name}: manca l'indirizzo della release"
    return match.group(1)


def test_installers_download_the_files_the_release_publishes():
    release = BUILD.read_text("utf-8").split("\n  release:", 1)[1]
    for script in (MAC, WIN):
        assert _asset(script) in release, f"{script.name}: {_asset(script)} non è nella release"


@pytest.fixture
def serve(tmp_path):
    """Serve la cartella `tmp_path/www` su localhost; restituisce l'indirizzo base."""
    www = tmp_path / "www"
    www.mkdir()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(www))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield www, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.mark.skipif(sys.platform != "darwin" or platform.machine() != "arm64",
                    reason="l'app pronta è per i Mac con Apple Silicon")
def test_macos_installer_puts_the_app_in_place(tmp_path, serve):
    www, base = serve
    app = tmp_path / "build" / "Sottovoce.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "MacOS" / "Sottovoce").write_text("#!/bin/sh\n")
    subprocess.run(["ditto", "-c", "-k", "--keepParent", str(app), str(www / "app.zip")],
                   check=True)
    dest = tmp_path / "Applicazioni"
    old = dest / "Sottovoce.app" / "vecchio"
    old.parent.mkdir(parents=True)
    old.write_text("versione precedente")

    env = dict(os.environ, SOTTOVOCE_URL=f"{base}/app.zip", SOTTOVOCE_DIR=str(dest),
               SOTTOVOCE_NO_OPEN="1")
    # come con `curl … | bash`: lo script arriva da stdin
    result = subprocess.run(["bash"], input=MAC.read_text("utf-8"), env=env, text=True,
                            capture_output=True, timeout=60)

    assert result.returncode == 0, result.stderr
    assert (dest / "Sottovoce.app" / "Contents" / "MacOS" / "Sottovoce").exists()
    assert not old.exists(), "la versione precedente deve essere sostituita"
    quarantine = subprocess.run(["xattr", "-p", "com.apple.quarantine",
                                 str(dest / "Sottovoce.app")], capture_output=True)
    assert quarantine.returncode != 0, "l'app non deve restare in quarantena"


@pytest.mark.skipif(sys.platform != "win32" or shutil.which("powershell") is None,
                    reason="solo Windows")
def test_windows_installer_puts_the_app_in_place(tmp_path, serve):
    www, base = serve
    with zipfile.ZipFile(www / "app.zip", "w") as z:
        z.writestr("Sottovoce.exe", "finto")
        z.writestr("_internal/base_library.zip", "finto")
    dest = tmp_path / "Programs" / "Sottovoce"
    dest.mkdir(parents=True)
    (dest / "vecchio.dll").write_text("versione precedente")

    env = dict(os.environ, SOTTOVOCE_URL=f"{base}/app.zip", SOTTOVOCE_DIR=str(dest),
               SOTTOVOCE_NO_OPEN="1")
    # come con `irm … | iex`: il testo dello script passa da Invoke-Expression
    command = f"Get-Content -Raw -Encoding UTF8 '{WIN}' | Invoke-Expression"
    result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                             "-Command", command], env=env, text=True,
                            capture_output=True, timeout=120)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (dest / "Sottovoce.exe").exists(), result.stdout + result.stderr
    assert (dest / "_internal" / "base_library.zip").exists()
    assert not (dest / "vecchio.dll").exists(), "la versione precedente deve essere sostituita"
