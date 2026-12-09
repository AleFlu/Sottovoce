"""
name_search.py — "Cerca nomi": pagine di Wikipedia per un titolo e nomi propri della pagina.

A Wikipedia va solo il titolo cercato. Ogni problema (rete assente o lenta, risposta HTTP
d'errore, pagina HTML di un portale Wi-Fi al posto del JSON, pagina mancante) diventa
``NameSearchError`` con un messaggio per l'utente. La rete si usa solo da un thread
(``start_call``): la finestra non si blocca mai, e i risultati tornano nel thread della UI.
"""

from __future__ import annotations

import html
import http.client
import json
import logging
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Set

from PySide6.QtCore import QThread, Signal, Slot

from core.constants import MIXED_LANGUAGE
from core.name_extraction import extract_names, known_words, story_text
from core.transcription_config import AUTO_LANGUAGE

logger = logging.getLogger(__name__)

Fetch = Callable[[str], bytes]

TIMEOUT_S = 8.0
USER_AGENT = "Sottovoce (https://github.com/AleFlu/Sottovoce)"
MAX_PAGES = 3

NO_ANSWER = ("Wikipedia non risponde. Controlla la connessione e riprova, oppure scrivi i "
             "nomi a mano.")
BAD_ANSWER = "Risposta di Wikipedia non valida. Riprova più tardi o scrivi i nomi a mano."

_TAG_RE = re.compile(r"<[^>]+>")
_LANG_RE = re.compile(r"[a-z]{2,3}")


class NameSearchError(Exception):
    """Ricerca non riuscita; il messaggio è per l'utente."""


@dataclass(frozen=True)
class PageHit:
    title: str
    snippet: str


def https_context() -> ssl.SSLContext:
    """Contesto TLS con i certificati del sistema (truststore: Portachiavi di macOS, archivio
    di Windows). Il Python compilato con l'OpenSSL di Homebrew li cerca in /opt/homebrew, che
    su un Mac senza Homebrew non c'è: ogni richiesta fallirebbe. Senza truststore (Python
    3.9) resta il contesto predefinito."""
    try:
        import truststore
    except ImportError:
        return ssl.create_default_context()
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def default_fetch(url: str) -> bytes:
    """GET con timeout e User-Agent generico (niente dati dell'utente)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S, context=https_context()) as resp:
        return resp.read()


def wiki_language(video_language: Optional[str]) -> str:
    """La Wikipedia in cui cercare: la lingua del video, italiano se automatica o mista."""
    code = (video_language or "").strip().lower()
    if not _LANG_RE.fullmatch(code) or code in (AUTO_LANGUAGE, MIXED_LANGUAGE):
        return "it"
    return code


def _api(lang: str, params: dict, fetch: Fetch) -> Any:
    query = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    url = f"https://{lang}.wikipedia.org/w/api.php?{query}"
    try:
        raw = fetch(url)
    # URLError, HTTPError, timeout, reset sono OSError; IncompleteRead e simili (Wi-Fi che
    # cade a metà risposta) sono HTTPException
    except (OSError, ValueError, http.client.HTTPException) as e:
        logger.info("Wikipedia non raggiungibile: %s", e)
        raise NameSearchError(NO_ANSWER) from e
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        logger.info("Risposta di Wikipedia non JSON (%d byte)", len(raw))
        raise NameSearchError(BAD_ANSWER) from e


def search_pages(title: str, lang: str, fetch: Fetch = default_fetch) -> List[PageHit]:
    """Le prime pagine (al massimo ``MAX_PAGES``) per ``title``; titolo vuoto → nessuna
    richiesta."""
    title = " ".join(title.split())
    if not title:
        return []
    data = _api(lang, {"action": "query", "list": "search", "srsearch": title,
                       "srlimit": str(MAX_PAGES), "srprop": "snippet"}, fetch)
    try:
        found = data["query"]["search"]
        hits = [PageHit(str(r["title"]), html.unescape(_TAG_RE.sub("", str(r.get("snippet", "")))))
                for r in found]
    except (KeyError, TypeError) as e:
        raise NameSearchError(BAD_ANSWER) from e
    return hits[:MAX_PAGES]


def page_names(page_title: str, lang: str, fetch: Fetch = default_fetch) -> List[str]:
    """I nomi propri della pagina ``page_title`` (trama e cast), i più frequenti prima."""
    data = _api(lang, {"action": "query", "prop": "extracts", "explaintext": "1",
                       "exsectionformat": "wiki", "redirects": "1", "titles": page_title},
                fetch)
    try:
        page = data["query"]["pages"][0]
        if page.get("missing") or page.get("invalid"):
            raise NameSearchError(BAD_ANSWER)
        extract = str(page["extract"])
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        raise NameSearchError(BAD_ANSWER) from e
    return extract_names(story_text(extract), known=known_words(lang))


# ── Lavoro in un thread ───────────────────────────────────────────────────────

# Le chiamate in corso restano vive qui finché il thread non è finito: una finestra chiusa
# a metà ricerca non distrugge un QThread che sta ancora girando.
_RUNNING: Set["BackgroundCall"] = set()


def has_running_calls() -> bool:
    """True se una ricerca è ancora in corso (all'uscita dall'app si esce subito)."""
    return any(call.isRunning() for call in list(_RUNNING))


class BackgroundCall(QThread):
    """Esegue ``fn`` in un thread. ``done(risultato)`` o ``failed(messaggio)`` arrivano nel
    thread della UI; nessuna eccezione esce dal thread."""

    done = Signal(object)
    failed = Signal(str)
    _result = Signal(bool, object)

    def __init__(self, fn: Callable[[], object], parent=None):
        super().__init__(parent)
        self._fn = fn
        # l'oggetto QThread vive nel thread della UI: il segnale emesso da run() arriva
        # qui in coda, e done/failed partono nel thread della UI
        self._result.connect(self._deliver)

    def run(self) -> None:  # noqa: D401 — override QThread
        try:
            value = self._fn()
        except NameSearchError as e:
            self._result.emit(False, str(e))
        except Exception as e:
            logger.exception("Ricerca dei nomi non riuscita")
            self._result.emit(False, f"Ricerca non riuscita: {e}")
        else:
            self._result.emit(True, value)

    @Slot()
    def _finish(self) -> None:
        _RUNNING.discard(self)
        self.deleteLater()

    @Slot(bool, object)
    def _deliver(self, ok: bool, value: object) -> None:
        if ok:
            self.done.emit(value)
        else:
            self.failed.emit(str(value))


def start_call(fn: Callable[[], object], on_done: Callable[[object], None],
               on_failed: Callable[[str], None]) -> BackgroundCall:
    """Avvia ``fn`` in un thread; ``on_done``/``on_failed`` sono collegati prima dell'avvio
    (un thread velocissimo non perde il risultato)."""
    call = BackgroundCall(fn)
    call.done.connect(on_done)
    call.failed.connect(on_failed)
    call.finished.connect(call._finish)      # slot dell'oggetto: nel thread della UI
    _RUNNING.add(call)
    call.start()
    return call
