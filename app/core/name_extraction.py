"""
name_extraction.py — Nomi propri per il glossario ("Cerca nomi"), senza modelli.

Dal testo di una pagina di Wikipedia (``story_text`` tiene l'introduzione, la trama e il
cast) ``extract_names`` prende le parole con l'iniziale maiuscola fuori da inizio frase,
unisce quelle vicine in un nome solo ("Paul Atreides"), scarta le parole che il dizionario
della lingua conosce ("Imperatore") e ordina per frequenza. Nelle righe del cast ("Timothée
Chalamet as Paul Atreides", "Zendaya: Chani") tiene il personaggio e non l'attore. Un po' di
rumore resta: l'utente sceglie i nomi con le caselle.

``title_from_filename`` propone il titolo da cercare partendo dal nome del file.
"""

from __future__ import annotations

import datetime
import functools
import logging
import os
import re
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

MAX_NAMES = 30

# Sezioni con i nomi della storia (titoli di Wikipedia, confronto con l'inizio del titolo)
STORY_SECTIONS: Tuple[str, ...] = (
    "trama", "personaggi", "interpreti", "cast",
    "plot", "synopsis", "premise", "characters",
    "argumento", "sinopsis", "reparto", "personajes",
    "résumé", "distribution", "personnages",
    "handlung", "besetzung", "figuren",
    "sinopse", "enredo", "elenco", "personagens",
)

# Tag dei nomi dei file dei film: da qui in poi non è più titolo
_FILE_TAGS = frozenset({
    "4k", "x264", "x265", "h264", "h265", "hevc", "bluray", "bdrip", "brrip", "webrip",
    "web-dl", "web", "hdr", "ita", "eng", "sub", "subs", "multi", "aac", "ac3", "dts",
})
_YEAR_RE = re.compile(r"(19|20)\d\d")
_RESOLUTION_RE = re.compile(r"\d{3,4}p")
_EPISODE_RE = re.compile(r"s\d{1,2}e\d{1,3}")
# Nomi dati dalle fotocamere, dai telefoni e dalle app ("VID_20240501_1234", "DSC00042"):
# non sono titoli, e niente di loro deve finire in una ricerca
_CAMERA_RE = re.compile(
    r"(vid|img|pxl|dsc|dscn|dscf|mvi|gx|gh|gopr|dji|mov|rec|trim|whatsapp|screenshot|"
    r"screen|snapchat|signal|telegram)\d*", re.IGNORECASE)
_MANY_DIGITS = 5            # una parola con tante cifre è una data o un contatore
_BRACKETS_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)")

_HEADER_RE = re.compile(r"^(=+)\s*(.+?)\s*\1\s*$")
_WORD_RE = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*")
_SENTENCE_END = ".!?…"
# Elisioni iniziali da togliere ("L'Imperatore" → "Imperatore"); "Muad'Dib" resta intero
_ELISIONS = frozenset({
    "l", "d", "c", "s", "n", "m", "t", "j", "un", "qu",
    "dell", "all", "dall", "nell", "sull", "coll", "quell", "bell",
})
# Riga del cast: 1–4 parole (l'attore), poi ":" o "as/come/como/comme/als", poi il personaggio
_CAST_RE = re.compile(
    r"^(?P<left>[^\W\d_][\w'’.\-]*(?: [^\W\d_][\w'’.\-]*){0,3})"
    r"(?:\s*:\s*| as | come | como | comme | als )(?P<right>.+)$")
_CAST_MAX_CHARS = 120


def title_from_filename(path: str) -> str:
    """Titolo da cercare dal nome del file: senza estensione, parentesi, anno, risoluzione
    e tag ("Dune.Part.Two.2024.1080p.WEB-DL.ITA.mkv" → "Dune Part Two"); vuoto per i nomi
    delle fotocamere ("VID_20240501_1234.mp4")."""
    stem = os.path.splitext(os.path.basename(path or ""))[0]
    stem = _BRACKETS_RE.sub(" ", stem).replace(".", " ").replace("_", " ")
    tokens = stem.split()
    if tokens and _CAMERA_RE.fullmatch(tokens[0]):
        return ""
    words: List[str] = []
    for word in tokens:
        low = word.lower()
        if (_RESOLUTION_RE.fullmatch(low) or _EPISODE_RE.fullmatch(low) or low in _FILE_TAGS
                or sum(ch.isdigit() for ch in low) >= _MANY_DIGITS
                or (words and _is_release_year(low))):
            break
        words.append(word)
    return " ".join(words)


def _is_release_year(word: str) -> bool:
    """Un anno d'uscita (fino all'anno prossimo): "2049" di Blade Runner è titolo."""
    return bool(_YEAR_RE.fullmatch(word)) and int(word) <= datetime.date.today().year + 1


def story_text(extract: str) -> str:
    """L'introduzione e le sezioni della storia (``STORY_SECTIONS``, con le sottosezioni) di
    un testo di Wikipedia con i titoli ``== … ==``; senza sezioni della storia, tutto."""
    kept: List[str] = []
    keep = True             # l'introduzione, prima del primo titolo
    found = False
    for line in extract.splitlines():
        header = _HEADER_RE.match(line.strip())
        if header:
            if len(header.group(1)) <= 2:
                title = header.group(2).casefold()
                keep = any(title.startswith(s) for s in STORY_SECTIONS)
                found = found or keep
            continue
        if keep:
            kept.append(line)
    return "\n".join(kept).strip() if found else extract


def _cast_character(line: str) -> Optional[str]:
    """Il personaggio di una riga del cast ("Zendaya: Chani" → "Chani"), None se non lo è."""
    if len(line) > _CAST_MAX_CHARS:
        return None
    m = _CAST_RE.match(line)
    if not m or not all(w[0].isupper() for w in m.group("left").split()):
        return None
    return m.group("right")


def _strip_elision(word: str) -> str:
    for i, ch in enumerate(word):
        if ch in "'’":
            return word[i + 1:] if word[:i].lower() in _ELISIONS else word
    return word


def _is_candidate(word: str) -> bool:
    return len(word) >= 2 and word[0].isupper() and not word.isupper()


def _runs(text: str) -> List[Tuple[List[str], bool]]:
    """Gruppi di parole maiuscole consecutive (separate da un solo spazio), ognuno con
    l'indicazione se il primo è a inizio frase."""
    runs: List[Tuple[List[str], bool]] = []
    for raw in text.splitlines():
        line = raw.strip()
        character = _cast_character(line)
        mid_start = character is not None
        if character is not None:
            line = character
        current: List[str] = []
        current_initial = False
        prev_end = 0
        first = True
        for m in _WORD_RE.finditer(line):
            gap = line[prev_end:m.start()]
            initial = (first and not mid_start) or any(c in _SENTENCE_END for c in gap)
            word = _strip_elision(m.group())
            joined = bool(current) and gap == " "
            if current and not joined:
                runs.append((current, current_initial))
                current = []
            if _is_candidate(word):
                if not current:
                    current_initial = initial
                current.append(word)
            elif current:
                runs.append((current, current_initial))
                current = []
            prev_end = m.end()
            first = False
        if current:
            runs.append((current, current_initial))
    return runs


def extract_names(text: str, known: Optional[Callable[[str], bool]] = None,
                  limit: int = MAX_NAMES) -> List[str]:
    """Nomi propri di ``text``, i più frequenti prima (al massimo ``limit``). ``known`` dice
    se una parola è nel dizionario della lingua (None: nessun dizionario)."""
    runs = _runs(text)
    mid_words = {w for words, initial in runs for w in (words[1:] if initial else words)}
    counts: Dict[str, int] = {}
    shown: Dict[str, str] = {}
    order: Dict[str, int] = {}
    for words, initial in runs:
        if initial:
            head = words[0]
            keep = head in mid_words or (len(words) >= 2 and known is not None
                                         and not known(head))
            if not keep:
                words = words[1:]
        if not words or (known is not None and all(known(w) for w in words)):
            continue
        phrase = " ".join(words)
        key = phrase.casefold()
        counts[key] = counts.get(key, 0) + 1
        shown.setdefault(key, phrase)
        order.setdefault(key, len(order))
    # una parola sola contenuta in un nome più lungo confluisce nel più frequente di questi
    for key in [k for k in counts if " " not in k]:
        holders = [k for k in counts if " " in k and key in k.split(" ")]
        if holders:
            best = min(holders, key=lambda k: (-counts[k], order[k]))
            counts[best] += counts.pop(key)
    ranked = sorted(counts, key=lambda k: (-counts[k], order[k]))
    return [shown[k] for k in ranked[:limit]]


@functools.lru_cache(maxsize=None)
def known_words(lang: str) -> Optional[Callable[[str], bool]]:
    """Le parole del dizionario ``pyspellchecker`` della lingua; None se manca."""
    try:
        from spellchecker import SpellChecker
        checker = SpellChecker(language=lang)
    except Exception as e:   # dizionario non incluso o lingua senza dizionario
        logger.info("Nessun dizionario per %r: nomi solo per frequenza (%s)", lang, e)
        return None
    return lambda word: word.lower() in checker
