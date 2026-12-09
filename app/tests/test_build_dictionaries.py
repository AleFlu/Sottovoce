"""
Dizionari del controllo ortografico nell'app compilata: le sei lingue del glossario
(it, en, es, fr, de, pt), così "Cerca nomi" scarta le parole comuni anche nelle pagine
inglesi o spagnole.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(rel: str):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(path.stem + "_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("script", ["packaging/macos/build_mac.py",
                                    "packaging/windows/build_windows.py"])
def test_spelling_dictionaries_all_languages(script):
    mod = _load(script)
    assert mod.SPELLING_LANGUAGES == ("it", "en", "es", "fr", "de", "pt")
    paths = mod.spelling_dictionaries()
    assert [p.name for p in paths] == [f"{lang}.json.gz" for lang in mod.SPELLING_LANGUAGES]
    assert all(p.is_file() for p in paths)
