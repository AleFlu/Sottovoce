"""
spelling.py — Controllo ortografico italiano e parole incerte per l'editor.

Due aiuti alla revisione, che non toccano la trascrizione:

- **Parole incerte**: le parole che Whisper ha scritto con probabilità bassa (salvate nel
  sottotitolo in ``Subtitle.uncertain``). Si evidenziano solo finché il testo è quello
  della trascrizione (``Subtitle.asr_text``): appena lo si modifica il sottotitolo conta
  come rivisto, e l'annullamento le fa tornare senza stato da ripristinare.
- **Ortografia**: dizionario italiano di ``pyspellchecker`` (una lista di frequenze senza
  morfologia: da solo segnava ~4% di parole giuste come "civica" o "potenziare"). Per
  questo le parole della trascrizione originale del sottotitolo sono considerate giuste
  (Whisper non sbaglia l'ortografia: sbaglia parole vere, e per quelle ci sono le parole
  incerte); il controllo trova quindi soprattutto i refusi scritti a mano. Un SRT
  importato (senza trascrizione) è controllato tutto. Si ignorano i nomi propri
  (maiuscola fuori da inizio frase), le sigle, le parole elise ("cos'", "l'") e quelle di
  una lettera. Le parole aggiunte dall'utente stanno in QSettings (``USER_WORDS_KEY``);
  quelle del glossario di ogni Home aperta (``Speller.set_glossary``) valgono finché la
  Home esiste, così "Muad'Dib" o "Fedaykin" scritti a mano non sono errori; una parola quasi
  uguale a un termine ("Uzul" con "Usul") è segnata anche se l'ha scritta Whisper, e il
  termine è il primo suggerimento.

Se ``pyspellchecker`` manca (ambiente vecchio) il controllo ortografico è spento e le
parole incerte funzionano lo stesso.
"""

from __future__ import annotations

import logging
import re
import weakref
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple

from PySide6.QtCore import QObject, QSettings, Signal

from core.subtitle_layout import fold_word, uncertain_tokens  # noqa: F401 (riesportata)
from core.transcription_config import DEFAULT_GLOSSARY
from core.subtitle_model import is_unedited

logger = logging.getLogger(__name__)

Span = Tuple[int, int]

USER_WORDS_KEY = "spelling/user_words"
_WORD_RE = re.compile(r"[^\W\d_]+")
_APOSTROPHES = "'’"
_SENTENCE_END = ".!?…"
# Parole tronche con l'apostrofo finale ("un po'", "mo'", "di'")
_TRUNCATED = frozenset({"po", "mo", "di", "fa", "sta", "va", "da", "be", "to", "pie"})
# Parole comuni che il dizionario di frequenze non ha
_EXTRA_WORDS = frozenset({
    "online", "offline", "ok", "okay", "smartphone", "social", "web", "email", "mail",
    "app", "chat", "post", "link", "video", "podcast", "reel", "reels", "streaming",
    "ricarica", "ricariche", "preavviso", "civica", "civico", "civiche", "civici",
})
_CACHE_MAX = 4096
_LOOKALIKE_MIN = 4        # parole più corte: troppe somiglianze per caso
# Parole del glossario predefinito: comuni, una parola simile è quasi sempre un'altra parola
_DEFAULT_GLOSSARY_WORDS = frozenset(
    m.group().lower() for term in DEFAULT_GLOSSARY for m in _WORD_RE.finditer(term))


def _distance(a: str, b: str) -> int:
    """Lettere da cambiare, aggiungere, togliere o scambiare per passare da ``a`` a ``b``."""
    prev2: List[int] = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


def word_spans(text: str) -> List[Span]:
    """Posizioni delle parole (solo lettere) nel testo."""
    return [m.span() for m in _WORD_RE.finditer(text)]


def uncertain_spans(text: str, uncertain: Sequence[str], asr_text: str) -> List[Span]:
    """Posizioni delle parole incerte, solo finché il testo non è stato modificato."""
    if not uncertain or not is_unedited(text, asr_text):
        return []
    wanted = set(uncertain)
    return [(s, e) for s, e in word_spans(text) if fold_word(text[s:e]) in wanted]


def _sentence_start(text: str, pos: int) -> bool:
    """True se la parola in ``pos`` apre il testo o una frase."""
    i = pos - 1
    while i >= 0 and (text[i].isspace() or text[i] in "\"«“'’(-—"):
        i -= 1
    return i < 0 or text[i] in _SENTENCE_END


def _candidates(text: str) -> List[Tuple[int, int, str, bool]]:
    """Parole da controllare: ``(inizio, fine, forma minuscola, nome proprio)``. I nomi
    propri si confrontano solo col glossario."""
    out = []
    for s, e in word_spans(text):
        word = text[s:e]
        nxt = text[e] if e < len(text) else ""
        if nxt in _APOSTROPHES:
            after = text[e + 1] if e + 1 < len(text) else ""
            if after.isalpha() or word.lower() in _TRUNCATED:
                continue                       # "cos'è", "l'orecchio", "un po'"
        if len(word) < 2 or any(c.isupper() for c in word[1:]):
            continue                           # "è", "LLM", "iPhone"
        proper = word[0].isupper() and not _sentence_start(text, s)
        out.append((s, e, word.lower(), proper))
    return out


class _Notifier(QObject):
    changed = Signal()        # parole dell'utente cambiate: ridisegnare gli evidenziatori


class Speller:
    """Dizionario italiano (caricato alla prima richiesta) + parole dell'utente."""

    def __init__(self, user_words: Optional[Iterable[str]] = None):
        self.notifier = _Notifier()
        self._checker = None
        self._loaded = False
        self._user: Optional[Set[str]] = (
            {w.lower() for w in user_words} if user_words is not None else None)
        self._cache: Dict[Tuple[str, str], Tuple[Span, ...]] = {}
        # parole del glossario di ogni Home (minuscola → come scritta nel glossario):
        # sparisce da solo quando la Home viene distrutta
        self._glossaries: "weakref.WeakKeyDictionary[object, Dict[str, str]]" = (
            weakref.WeakKeyDictionary())

    # ---- Dizionario ----
    def _load(self):
        if self._loaded:
            return self._checker
        self._loaded = True
        try:
            from spellchecker import SpellChecker
            self._checker = SpellChecker(language="it", distance=1)
        except Exception as e:   # libreria o dizionario mancanti: controllo spento
            logger.warning("Controllo ortografico non disponibile: %s", e)
            self._checker = None
        return self._checker

    @property
    def available(self) -> bool:
        return self._load() is not None

    def user_words(self) -> Set[str]:
        if self._user is None:
            raw = QSettings("VideoSRT", "v2").value(USER_WORDS_KEY, [])
            if isinstance(raw, str):
                raw = [raw]
            self._user = {str(w).lower() for w in (raw or [])}
        return self._user

    def add_user_word(self, word: str) -> None:
        """Aggiunge la parola al dizionario dell'utente (ricordata tra le sessioni)."""
        words = self.user_words()
        w = word.strip().lower()
        if not w or w in words:
            return
        words.add(w)
        QSettings("VideoSRT", "v2").setValue(USER_WORDS_KEY, sorted(words))
        self._cache.clear()
        self.notifier.changed.emit()

    def set_glossary(self, owner: object, terms: Iterable[str]) -> None:
        """Le parole dei termini di ``owner`` (una Home) contano come giuste."""
        words = {m.group().lower(): m.group() for term in terms
                 for m in _WORD_RE.finditer(term)}
        if self._glossaries.get(owner, {}) == words:
            return
        if owner not in self._glossaries:
            weakref.finalize(owner, self._cache.clear)     # Home chiusa: risultati vecchi
        self._glossaries[owner] = words
        self._cache.clear()
        self.notifier.changed.emit()

    def _in_glossary(self, word: str) -> bool:
        return any(word in words for words in self._glossaries.values())

    def glossary_lookalikes(self, word: str) -> List[str]:
        """Parole del glossario quasi uguali a ``word`` ("Uzul" → "Usul"), le più vicine
        prima. Al massimo una lettera diversa, due da 8 lettere in su."""
        low = word.lower()
        if len(low) < _LOOKALIKE_MIN:
            return []
        limit = 1 if len(low) < 8 else 2
        found: Dict[str, int] = {}
        for words in list(self._glossaries.values()):
            for key, original in words.items():
                if key != low and abs(len(key) - len(low)) <= limit:
                    dist = _distance(low, key)
                    if dist <= limit:
                        found[original] = min(dist, found.get(original, dist))
        return sorted(found, key=lambda w: (found[w], w))

    def _looks_like_glossary(self, word: str) -> bool:
        """Parola di Whisper che è quasi un termine del glossario ("Uzul" con "Usul"): non
        una sua forma ("Usuls") né simile a un termine del glossario predefinito."""
        for term in self.glossary_lookalikes(word):
            t = term.lower()
            if t not in _DEFAULT_GLOSSARY_WORDS and not (t.startswith(word)
                                                       or word.startswith(t)):
                return True
        return False

    def is_known(self, word: str) -> bool:
        w = word.lower()
        checker = self._load()
        if checker is None:
            return True
        return (w in _EXTRA_WORDS or w in self.user_words() or self._in_glossary(w)
                or w in checker)

    # ---- Controllo ----
    def misspelled_spans(self, text: str, asr_text: str = "") -> Tuple[Span, ...]:
        """Parole sconosciute del testo; quelle della trascrizione originale sono buone."""
        key = (text, asr_text)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        if self._load() is None or not text.strip():
            spans: Tuple[Span, ...] = ()
        else:
            trusted: FrozenSet[str] = frozenset(
                m.group().lower() for m in _WORD_RE.finditer(asr_text))
            spans = tuple((s, e) for s, e, w, proper in _candidates(text)
                          if not self.is_known(w)
                          and (self._looks_like_glossary(w)
                               or not (proper or w in trusted)))
        if len(self._cache) >= _CACHE_MAX:
            self._cache.clear()
        self._cache[key] = spans
        return spans

    def suggestions(self, word: str, limit: int = 5) -> List[str]:
        """Correzioni possibili, le più frequenti prima, con la maiuscola dell'originale."""
        checker = self._load()
        if checker is None or not word:
            return []
        low = word.lower()
        found = checker.candidates(low) or set()
        found.discard(low)
        if not found and len(low) > 5:
            found = set(checker.edit_distance_2(low)) - {low}
        ranked = sorted(found, key=lambda w: (-checker.word_usage_frequency(w), w))
        if word[0].isupper():
            ranked = [w[:1].upper() + w[1:] for w in ranked]
        # prima i termini del glossario, scritti come nel glossario
        glossary = self.glossary_lookalikes(word)
        folded = {g.lower() for g in glossary}
        return (glossary + [w for w in ranked if w.lower() not in folded])[:limit]


SPELLER = Speller()
