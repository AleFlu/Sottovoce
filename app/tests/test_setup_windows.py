"""
``packaging/windows/setup_windows.bat``: il setup per chi lavora sul codice su Windows.

cmd non accetta un'etichetta (``:nome``) dentro un blocco ``( … )``: lo script si fermava
dopo pip con ") non atteso." e saltava ffmpeg, i modelli delle voci e ``--run``.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SETUP = ROOT / "packaging" / "windows" / "setup_windows.bat"


def _code_lines(path: Path) -> list[tuple[int, str]]:
    """Righe del .bat senza i commenti REM, con il loro numero."""
    out = []
    for number, raw in enumerate(path.read_text("utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.upper().startswith("REM") or line.startswith("::"):
            continue
        out.append((number, line))
    return out


def _paren_delta(line: str) -> int:
    """Parentesi aperte meno chiuse, fuori dalle virgolette e senza quelle con ^."""
    delta, quote, escaped = 0, "", False
    for ch in line:
        if escaped:
            escaped = False
        elif ch == "^":
            escaped = True
        elif quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            delta += 1
        elif ch == ")":
            delta -= 1
    return delta


def test_no_label_inside_a_block():
    depth = 0
    for number, line in _code_lines(SETUP):
        if line.startswith(":") and depth > 0:
            raise AssertionError(f"etichetta dentro un blocco alla riga {number}: {line}")
        depth += _paren_delta(line)
        assert depth >= 0, f"parentesi chiusa in più alla riga {number}"
    assert depth == 0


def test_setup_installs_the_test_tools():
    """Senza requirements-dev.txt mancano pytest e ruff."""
    assert "requirements-dev.txt" in SETUP.read_text("utf-8")
