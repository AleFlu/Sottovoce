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
# (con la maiuscola); la riga può continuare con la descrizione, anche lunga
_CAST_RE = re.compile(
    r"^(?P<left>[^\W\d_][\w'’.\-]*(?: [^\W\d_][\w'’.\-]*){0,3})"
    r"(?:\s*:\s*| as | come | como | comme | als )(?P<right>.+)$")
# "Luke Skywalker, interpretato da Mark Hamill": l'attore dopo queste parole si toglie
_ACTOR_RE = re.compile(
    r"\b(?:interpretat[oaie]|doppiat[oaie]|played|portrayed|voiced|interpretad[oa]s?|"
    r"interprétée?s?|incarnée?s?|gespielt|dargestellt|dublad[oa]s?|vivid[oa]s?)"
    r"\s+(?:da|by|por|par|von)\s+", re.IGNORECASE)
# Particelle dentro i nomi degli attori ("Benicio del Toro", "Ludwig van Beethoven")
_NAME_PARTICLES = frozenset({"de", "del", "della", "di", "da", "van", "von", "der", "den",
                             "le", "la", "du", "dos", "das", "y"})
_ACTOR_MAX_WORDS = 6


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
    """Le sezioni della storia (``STORY_SECTIONS``, con le sottosezioni) di un testo di
    Wikipedia con i titoli ``== … ==``; senza sezioni della storia, tutto. L'introduzione
    resta fuori: parla di regista, attori e produzione ("un cast corale che include…")."""
    kept: List[str] = []
    keep = False            # l'introduzione, prima del primo titolo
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
    m = _CAST_RE.match(line)
    if (not m or not all(w[0].isupper() for w in m.group("left").split())
            or not m.group("right").lstrip()[:1].isupper()):
        return None
    return m.group("right")


def _drop_actors(line: str) -> str:
    """Toglie il nome dell'attore dopo "interpretato da", "played by"…"""
    out: List[str] = []
    pos = 0
    for m in _ACTOR_RE.finditer(line):
        if m.start() < pos:
            continue
        out.append(line[pos:m.end()])
        end = m.end()
        for _ in range(_ACTOR_MAX_WORDS):
            w = _WORD_RE.match(line, end)
            if not w or not (w.group()[0].isupper() or w.group().lower() in _NAME_PARTICLES):
                break
            end = w.end()
            while end < len(line) and line[end] == " ":
                end += 1
        out.append(" ")
        pos = end
    out.append(line[pos:])
    return "".join(out)


def _strip_elision(word: str) -> str:
    if word[-2:].lower() in ("'s", "’s"):       # possessivo inglese: "Anakin's" → "Anakin"
        word = word[:-2]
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
        line = _drop_actors(raw.strip())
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
        # le parole del dizionario separano i nomi: "Sith Lord Count Dooku" → "Sith",
        # "Dooku"; "Cavalieri Jedi" → "Jedi" (i termini del film non restano attaccati)
        for part in _split_known(words, known):
            phrase = " ".join(part)
            key = phrase.casefold()
            counts[key] = counts.get(key, 0) + 1
            shown.setdefault(key, phrase)
            order.setdefault(key, len(order))
    # un termine attaccato a un nome già visto da solo si stacca: "Jedi Obi-Wan Kenobi" →
    # "Jedi" + "Obi-Wan Kenobi" (quando il dizionario non conosce "Jedi"). Solo se il nome
    # già visto è di almeno due parole: "Paul" da solo non stacca "Paul Atreides".
    # Si stacca anche una parola vista da sola più spesso del nome lungo, se ne resta un
    # nome di almeno due parole: "Gesserit Margot Fenring" → "Gesserit" + "Margot Fenring"
    # (in italiano "Bene" è nel dizionario e di "Bene Gesserit" resta "Gesserit")
    for key in sorted((k for k in counts if k.count(" ") >= 2), key=lambda k: -len(k)):
        if key not in counts:
            continue
        words = key.split(" ")
        for cut in range(1, len(words)):
            head, tail = " ".join(words[:cut]), " ".join(words[cut:])
            frequent_head = (" " not in head and " " in tail
                             and counts.get(head, 0) > counts[key])
            if (" " in tail and tail in counts) or (" " in head and head in counts) \
                    or frequent_head:
                n = counts.pop(key)
                for piece, shown_piece in ((head, shown[key].split(" ", cut)[:cut]),
                                           (tail, shown[key].split(" ", cut)[cut:])):
                    counts[piece] = counts.get(piece, 0) + n
                    shown.setdefault(piece, " ".join(shown_piece))
                    order.setdefault(piece, order[key])
                break
    # una parola sola contenuta in un nome più lungo confluisce nel più frequente di questi
    for key in [k for k in counts if " " not in k]:
        holders = [k for k in counts if " " in k and key in k.split(" ")]
        if holders:
            best = min(holders, key=lambda k: (-counts[k], order[k]))
            counts[best] += counts.pop(key)
    ranked = sorted(counts, key=lambda k: (-counts[k], order[k]))
    return [shown[k] for k in ranked[:limit]]


def _split_known(words: List[str], known: Optional[Callable[[str], bool]]) -> List[List[str]]:
    """I tratti di ``words`` fatti di parole che il dizionario non conosce."""
    if known is None:
        return [words] if words else []
    parts: List[List[str]] = [[]]
    for w in words:
        if known(w):
            parts.append([])
        else:
            parts[-1].append(w)
    return [p for p in parts if p]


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
