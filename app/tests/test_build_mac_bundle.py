"""
``packaging/macos/build_mac.py``: l'Info.plist dell'app compilata. PyInstaller la scrive
con la versione "0.0.0" e firma l'app ad-hoc; se poi la si cambia senza rifirmare,
macOS considera l'app manomessa ("è danneggiata" se scaricata dal browser).
"""

from __future__ import annotations

import importlib.util
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "packaging" / "macos" / "build_mac.py"


def _load():
    spec = importlib.util.spec_from_file_location("build_mac", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_app(tmp_path: Path) -> Path:
    """Un bundle minimo come lo lascia PyInstaller: versione 0.0.0, firma ad-hoc."""
    app = tmp_path / "Sottovoce.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    shutil.copy("/usr/bin/true", app / "Contents" / "MacOS" / "Sottovoce")
    with open(app / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleExecutable": "Sottovoce", "CFBundleIdentifier": "it.videoSRT.app",
                       "CFBundleShortVersionString": "0.0.0", "CFBundleVersion": "0.0.0",
                       "CFBundlePackageType": "APPL"}, f)
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True,
                   capture_output=True)
    return app


@pytest.mark.skipif(sys.platform != "darwin" or shutil.which("codesign") is None,
                    reason="solo macOS")
def test_the_app_shows_its_version_and_keeps_a_valid_signature(tmp_path, monkeypatch):
    build_mac = _load()
    app = _fake_app(tmp_path)

    build_mac._patch_info_plist(app)
    build_mac._seal_adhoc(app)

    with open(app / "Contents" / "Info.plist", "rb") as f:
        info = plistlib.load(f)
    assert info["CFBundleShortVersionString"] == build_mac.APP_VERSION
    assert info["CFBundleVersion"] == build_mac.APP_VERSION
    check = subprocess.run(["codesign", "--verify", "--strict", str(app)],
                           capture_output=True, text=True)
    assert check.returncode == 0, check.stderr
