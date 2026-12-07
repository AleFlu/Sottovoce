"""
``tools/scarica_modelli_voci.py`` lo lanciano la build e ``setup_windows.bat``. Su Windows,
con l'uscita in una pipe (CI, build), la console è cp1252: il segno "✓" faceva fallire tutto.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "scarica_modelli_voci.py"


def _load():
    spec = importlib.util.spec_from_file_location("scarica_modelli_voci", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_cp1252_console_does_not_stop_the_download(tmp_path, monkeypatch):
    tool = _load()
    monkeypatch.setattr(tool, "DEST", tmp_path)
    out = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(out, encoding="cp1252"))
    data = b"modello"

    tool._write("voci/model.onnx", data, hashlib.sha256(data).hexdigest())

    sys.stdout.flush()
    assert (tmp_path / "voci" / "model.onnx").read_bytes() == data
    assert b"voci/model.onnx" in out.getvalue()
