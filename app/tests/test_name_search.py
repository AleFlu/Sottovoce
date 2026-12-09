"""
test_name_search.py — "Cerca nomi" su Wikipedia: indirizzi chiesti, risposte lette, errori
di rete e risposte strane trasformati in un messaggio, lavoro in un thread. Mai la rete vera.
"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.parse

import pytest
from PySide6.QtWidgets import QApplication

from core import name_search
from core.name_search import (NameSearchError, PageHit, page_names, search_pages,
                              start_call, wiki_language)


def _fake(responses):
    """Fetch finto: url → bytes o eccezione; registra gli indirizzi chiesti."""
    asked = []

    def fetch(url):
        asked.append(url)
        r = responses(url)
        if isinstance(r, BaseException):
            raise r
        return r
    fetch.asked = asked
    return fetch


def _wait_until(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            raise AssertionError("condizione non raggiunta")
        QApplication.processEvents()
        time.sleep(0.01)


def test_wiki_language():
    assert wiki_language("en") == "en"
    assert wiki_language("auto") == "it" and wiki_language("mul") == "it"
    assert wiki_language(None) == "it" and wiki_language("") == "it"


def test_search_pages_parses_hits_and_strips_html():
    body = json.dumps({"query": {"search": [
        {"title": "Dune - Parte due",
         "snippet": "film del <span class=\"searchmatch\">2024</span>"}]}}).encode()
    fetch = _fake(lambda url: body)
    hits = search_pages("Dune Part Two", "it", fetch)
    assert hits == [PageHit("Dune - Parte due", "film del 2024")]
    q = urllib.parse.urlparse(fetch.asked[0])
    assert q.netloc == "it.wikipedia.org"
    assert urllib.parse.parse_qs(q.query)["srsearch"] == ["Dune Part Two"]


def test_search_pages_empty_title_asks_nothing():
    fetch = _fake(lambda url: b"")
    assert search_pages("  ", "it", fetch) == [] and fetch.asked == []


def test_page_names_uses_story_sections():
    extract = ("== Trama ==\nArrakis brucia. Poi Paul Atreides va su Arrakis e Paul vince.\n"
               "== Produzione ==\nLa Warner Bros produce.\n")
    body = json.dumps({"query": {"pages": [{"title": "Dune", "extract": extract}]}}).encode()
    fetch = _fake(lambda url: body)
    assert page_names("Dune", "it", fetch)[:2] == ["Arrakis", "Paul Atreides"]
    q = urllib.parse.parse_qs(urllib.parse.urlparse(fetch.asked[0]).query)
    assert q["titles"] == ["Dune"] and q["prop"] == ["extracts"]


@pytest.mark.parametrize("error", [
    urllib.error.URLError("no route"), TimeoutError(), socket.timeout(), ConnectionResetError(),
    urllib.error.HTTPError("u", 503, "x", {}, None), urllib.error.HTTPError("u", 429, "x", {}, None),
])
def test_network_errors_become_name_search_error(error):
    with pytest.raises(NameSearchError, match="Wikipedia non risponde"):
        search_pages("Dune", "it", _fake(lambda url: error))


@pytest.mark.parametrize("body", [
    b"<html>login wi-fi</html>", b"{}", b'{"query": {"pages": [{"missing": true}]}}',
    b'{"query": {"search": "x"}}',
])
def test_bad_answers_become_name_search_error(body):
    with pytest.raises(NameSearchError, match="Risposta di Wikipedia non valida"):
        page_names("Dune", "it", _fake(lambda url: body))
    if b"search" in body:
        with pytest.raises(NameSearchError, match="Risposta di Wikipedia non valida"):
            search_pages("Dune", "it", _fake(lambda url: body))


def test_background_call_emits_done_and_failed(app):
    got = []
    start_call(lambda: 42, got.append, got.append)

    def boom():
        raise NameSearchError("rete giù")
    start_call(boom, got.append, got.append)
    _wait_until(lambda: len(got) == 2)
    assert sorted(map(str, got)) == ["42", "rete giù"]
    _wait_until(lambda: not name_search._RUNNING)


def test_background_call_unexpected_exception_is_failed_message(app):
    got = []
    start_call(lambda: 1 / 0, got.append, got.append)
    _wait_until(lambda: got)
    assert got[0].startswith("Ricerca non riuscita")
    _wait_until(lambda: not name_search._RUNNING)


def test_background_call_delivers_in_main_thread(app):
    import threading
    where = []
    start_call(lambda: 1, lambda _r: where.append(threading.current_thread()), where.append)
    _wait_until(lambda: where)
    assert where == [threading.main_thread()]
    _wait_until(lambda: not name_search._RUNNING)
