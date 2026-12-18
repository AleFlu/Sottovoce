"""
test_name_search_dialog.py — Finestra "Cerca nomi" e pulsante accanto al glossario della Home:
ricerca all'apertura, caselle non spuntate, messaggi (nessuna pagina, nessun nome, errore),
finestra chiusa durante la ricerca, pulsante grigio senza rete, nomi aggiunti dopo quelli
scritti a mano. Ricerche finte: mai la rete vera.
"""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from core import name_search
from core.name_search import NameSearchError, PageHit
from ui import home_widget, network_status
from ui.name_search_dialog import NameSearchDialog
from ui.network_status import NetworkStatus


def _wait_until(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            raise AssertionError("condizione non raggiunta")
        QApplication.processEvents()
        time.sleep(0.01)


def _online():
    return NetworkStatus(lambda: True)


def test_dialog_does_not_search_on_open(app):
    """Il titolo viene dal nome del file (può contenere nomi di persone): niente va in rete
    finché l'utente non lo vede e preme Cerca."""
    called = []
    d = NameSearchDialog("Matrimonio Giulia e Marco", "it", _online(),
                         search=lambda t, l: called.append(t) or [], names=lambda p, l: [])
    for _ in range(5):
        QApplication.processEvents()
    assert called == [] and "Cerca" in d.status_lbl.text()


def test_dialog_search_lists_unchecked_names(app):
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: [PageHit("Dune (film 2021)", "")],
                         names=lambda p, l: ["Paul Atreides", "Arrakis"])
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 2)
    assert d.page_combo.currentText() == "Dune (film 2021)"
    assert d.chosen_names() == [] and not d.add_btn.isEnabled()
    d.names_list.item(1).setCheckState(Qt.Checked)
    assert d.chosen_names() == ["Arrakis"] and d.add_btn.isEnabled()


def test_dialog_other_page_reloads_names(app):
    asked = []

    def names(page, lang):
        asked.append(page)
        return [page.split()[0] + "Nome"]
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: [PageHit("Dune (film 2021)", ""),
                                              PageHit("Dune (romanzo)", "")],
                         names=names)
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 1)
    d.page_combo.setCurrentIndex(1)
    _wait_until(lambda: asked[-1] == "Dune (romanzo)" and d.names_list.count() == 1)


def test_dialog_empty_title_does_not_search(app):
    called = []
    d = NameSearchDialog("", "it", _online(),
                         search=lambda t, l: called.append(t) or [], names=lambda p, l: [])
    for _ in range(5):
        QApplication.processEvents()
    assert called == [] and d.title_edit.text() == ""


def test_dialog_no_pages_message(app):
    d = NameSearchDialog("VID 20240501", "it", _online(),
                         search=lambda t, l: [], names=lambda p, l: [])
    d.search_btn.click()
    _wait_until(lambda: "Nessuna pagina trovata" in d.status_lbl.text())
    assert d.search_btn.isEnabled()


def test_dialog_error_message_and_retry(app):
    def boom(t, l):
        raise NameSearchError("Wikipedia non risponde. Controlla la connessione.")
    d = NameSearchDialog("Dune", "it", _online(), search=boom, names=lambda p, l: [])
    d.search_btn.click()
    _wait_until(lambda: "non risponde" in d.status_lbl.text())
    assert d.search_btn.isEnabled()


def test_dialog_no_names_message(app):
    d = NameSearchDialog("Dune", "ja", _online(),
                         search=lambda t, l: [PageHit("デューン", "")], names=lambda p, l: [])
    d.search_btn.click()
    _wait_until(lambda: "Nessun nome trovato" in d.status_lbl.text())


def test_dialog_closed_while_searching_ignores_late_result(app):
    gate = threading.Event()
    names_called = []

    def slow(t, l):
        gate.wait(5)
        return [PageHit("Dune", "")]
    d = NameSearchDialog("Dune", "it", _online(), search=slow,
                         names=lambda p, l: names_called.append(p) or ["Leto"])
    d.search_btn.click()
    d.reject()
    d.deleteLater()
    QApplication.processEvents()
    gate.set()
    _wait_until(lambda: not name_search._RUNNING)
    for _ in range(5):
        QApplication.processEvents()
    assert names_called == []


def test_return_after_ticking_adds_instead_of_searching_again(app):
    from PySide6.QtTest import QTest
    searches = []
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: searches.append(t) or [PageHit("Dune", "")],
                         names=lambda p, l: ["Paul Atreides", "Arrakis"])
    d.show()
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 2)
    d.names_list.item(0).setCheckState(Qt.Checked)
    d.names_list.setFocus()
    QTest.keyClick(d.names_list, Qt.Key_Return)
    assert searches == ["Dune"]
    assert d.result() == QDialog.Accepted and d.chosen_names() == ["Paul Atreides"]


def test_return_in_title_field_searches_without_closing(app):
    from PySide6.QtTest import QTest
    searches = []
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: searches.append(t) or [PageHit("Dune", "")],
                         names=lambda p, l: ["Paul Atreides"])
    d.show()
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 1)
    d.names_list.item(0).setCheckState(Qt.Checked)
    d.title_edit.setFocus()
    d.title_edit.setText("Dune Messiah")
    QTest.keyClick(d.title_edit, Qt.Key_Return)
    _wait_until(lambda: searches == ["Dune", "Dune Messiah"])
    assert d.isVisible() and d.result() != QDialog.Accepted


def test_dialog_goes_offline(app):
    net = _online()
    d = NameSearchDialog("", "it", net, search=lambda t, l: [], names=lambda p, l: [])
    net.set_online(False)
    assert not d.search_btn.isEnabled()
    assert d.status_lbl.text() == "Serve internet: scrivi i nomi a mano"


def test_network_status_signal_only_on_change(app):
    net = NetworkStatus(lambda: True)
    seen = []
    net.changed.connect(seen.append)
    net.set_online(True)
    net.set_online(False)
    net.set_online(False)
    assert seen == [False] and not net.online()


def test_home_button_disabled_offline(app, monkeypatch):
    net = NetworkStatus(lambda: False)
    monkeypatch.setattr(network_status, "shared", lambda: net)
    home = home_widget.HomeWidget()
    assert not home.name_search_btn.isEnabled()
    assert home.name_search_btn.toolTip() == "Serve internet: scrivi i nomi a mano"
    net.set_online(True)
    assert home.name_search_btn.isEnabled()
    assert home.name_search_btn.toolTip() != "Serve internet: scrivi i nomi a mano"


def test_home_adds_chosen_names_after_typed_glossary(app, monkeypatch):
    monkeypatch.setattr(network_status, "shared", _online)

    class FakeDialog:
        args = None

        def __init__(self, title, lang, network, parent=None):
            FakeDialog.args = (title, lang)

        def exec(self):
            return QDialog.Accepted

        def chosen_names(self):
            return ["Usul", "rossi"]

        def search_title(self):
            return "Dune"
    monkeypatch.setattr(home_widget, "NameSearchDialog", FakeDialog)
    home = home_widget.HomeWidget()
    home._source_path = "/x/Dune.Part.Two.2024.1080p.mkv"
    home.lang_combo.setCurrentIndex(home.lang_combo.findData("en"))
    home.glossary_edit.setText("Rossi, Harkonnen")
    home._open_name_search()
    assert FakeDialog.args == ("Dune Part Two", "en")
    assert home.glossary_edit.text() == "Rossi, Harkonnen, Usul"


def test_home_cancelled_dialog_leaves_glossary(app, monkeypatch):
    monkeypatch.setattr(network_status, "shared", _online)

    class FakeDialog:
        def __init__(self, *a, **k):
            pass

        def exec(self):
            return QDialog.Rejected

        def chosen_names(self):
            return ["Usul"]
    monkeypatch.setattr(home_widget, "NameSearchDialog", FakeDialog)
    home = home_widget.HomeWidget()
    home.glossary_edit.setText("Rossi")
    home._open_name_search()
    assert home.glossary_edit.text() == "Rossi"


def _listed_dialog():
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: [PageHit("Dune", "")],
                         names=lambda p, l: ["Paul Atreides", "Arrakis"])
    d.show()
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 2)
    return d


def test_click_anywhere_on_the_row_ticks_the_name(app):
    from PySide6.QtTest import QTest
    d = _listed_dialog()
    rect = d.names_list.visualItemRect(d.names_list.item(1))
    where = rect.center() + type(rect.center())(rect.width() // 4, 0)   # sul testo, a destra
    QTest.mouseClick(d.names_list.viewport(), Qt.LeftButton, Qt.NoModifier, where)
    assert d.chosen_names() == ["Arrakis"]
    QTest.mouseClick(d.names_list.viewport(), Qt.LeftButton, Qt.NoModifier, where)
    assert d.chosen_names() == []


def test_space_ticks_the_current_name(app):
    from PySide6.QtTest import QTest
    d = _listed_dialog()
    d.names_list.setFocus()
    d.names_list.setCurrentRow(0)
    QTest.keyClick(d.names_list, Qt.Key_Space)
    assert d.chosen_names() == ["Paul Atreides"]
    QTest.keyClick(d.names_list, Qt.Key_Space)
    assert d.chosen_names() == []


def test_click_on_the_box_still_ticks_once(app):
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    d = _listed_dialog()
    rect = d.names_list.visualItemRect(d.names_list.item(0))
    box = QPoint(rect.left() + 10, rect.center().y())
    QTest.mouseClick(d.names_list.viewport(), Qt.LeftButton, Qt.NoModifier, box)
    assert d.chosen_names() == ["Paul Atreides"]


def test_select_all_button(app):
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: [PageHit("Dune", "")],
                         names=lambda p, l: ["Paul Atreides", "Arrakis"])
    assert not d.select_all_btn.isEnabled()          # niente nomi ancora
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 2)
    assert d.select_all_btn.isEnabled() and d.select_all_btn.text() == "Seleziona tutti"
    d.select_all_btn.click()
    assert d.chosen_names() == ["Paul Atreides", "Arrakis"]
    assert d.select_all_btn.text() == "Deseleziona tutti" and d.add_btn.isEnabled()
    d.select_all_btn.click()
    assert d.chosen_names() == [] and d.select_all_btn.text() == "Seleziona tutti"
    d.names_list.item(0).setCheckState(Qt.Checked)        # uno solo: si può ancora selezionare tutto
    assert d.select_all_btn.text() == "Seleziona tutti"


# ── I nomi trovati valgono per il loro video ─────────────────────────────────
# (nomi di altri film nel glossario: trascrizione fino a 4 volte più lenta)

def _home_with_search(monkeypatch):
    """Home e funzione che simula una ricerca: titolo cercato e nomi spuntati."""
    monkeypatch.setattr(network_status, "shared", _online)
    answer = {}

    class FakeDialog:
        def __init__(self, *a, **k):
            pass

        def exec(self):
            return QDialog.Accepted

        def chosen_names(self):
            return answer["names"]

        def search_title(self):
            return answer["title"]
    monkeypatch.setattr(home_widget, "NameSearchDialog", FakeDialog)
    home = home_widget.HomeWidget()

    def search(title, *names):
        answer.update(title=title, names=list(names))
        home._open_name_search()
    return home, search


def _clips(tmp_path, *names):
    out = []
    for name in names:
        (tmp_path / name).write_bytes(b"x" * 10)
        out.append(str(tmp_path / name))
    return out


def test_found_names_leave_with_their_video(app, monkeypatch, tmp_path):
    dune, potter = _clips(tmp_path, "Dune.mp4", "Harry Potter.mp4")
    home, search = _home_with_search(monkeypatch)
    home._on_file_selected(dune)
    home.glossary_edit.setText("Rossi, Usul")
    search("Dune", "Usul", "Arrakis")
    home._on_file_selected(dune)                       # lo stesso video: restano
    assert home.glossary_edit.text() == "Rossi, Usul, Arrakis"
    home._on_file_selected(potter)
    assert home.glossary_edit.text() == "Rossi, Usul"  # scritti a mano: restano
    assert home.glossary_note.full_text() == "Tolto 1 nome del video precedente"


def test_names_searched_before_choosing_the_file_stay(app, monkeypatch, tmp_path):
    dune, potter = _clips(tmp_path, "Dune.mp4", "Harry Potter.mp4")
    home, search = _home_with_search(monkeypatch)
    home.glossary_edit.setText("")
    search("Dune", "Usul")
    home._on_file_selected(dune)
    assert home.glossary_edit.text() == "Usul"
    home._on_file_selected(potter)
    assert home.glossary_edit.text() == ""


def test_new_search_replaces_only_another_title(app, monkeypatch):
    home, search = _home_with_search(monkeypatch)
    home.glossary_edit.setText("Rossi")
    search("Dune", "Usul")
    search("dune", "Arrakis")                          # stesso film: si aggiungono
    assert home.glossary_edit.text() == "Rossi, Usul, Arrakis"
    search("Harry Potter", "Hagrid")
    assert home.glossary_edit.text() == "Rossi, Hagrid"


def test_found_names_are_remembered_after_a_restart(app, monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    from ui.prefs import read_found_names, write_found_names
    dune, potter = _clips(tmp_path, "Dune.mp4", "Harry Potter.mp4")
    home, search = _home_with_search(monkeypatch)
    home._on_file_selected(dune)
    home.glossary_edit.setText("Rossi")
    search("Dune", "Usul")
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    write_found_names(settings, home.found_names())
    again = home_widget.HomeWidget()
    again.glossary_edit.setText("Rossi, Usul")
    again.set_found_names(read_found_names(settings))
    again._on_file_selected(potter)
    assert again.glossary_edit.text() == "Rossi"
    settings.setValue("glossary_found_names", "{rotto")
    assert read_found_names(settings).names == ()


def test_long_glossary_warns_it_is_slow(app):
    home = home_widget.HomeWidget()
    assert home.glossary_note.isHidden()               # i predefiniti non avvisano
    home.glossary_edit.setText(", ".join(f"nome{i}" for i in range(16)))
    assert not home.glossary_note.isHidden()
    assert home.glossary_note.full_text() == "16 termini: trascrizione più lenta"
    home.glossary_edit.setText("Rossi")
    assert home.glossary_note.isHidden()


def test_dialog_search_title_is_the_one_in_the_field(app):
    dlg = NameSearchDialog("Dune", "it", _online())
    dlg.title_edit.setText("  Dune   2 ")
    assert dlg.search_title() == "Dune 2"


def test_window_remembers_found_names_and_import_forgets_them(app, monkeypatch, tmp_path):
    """Una finestra nuova sa quali nomi vengono da "Cerca nomi"; una configurazione importata
    porta il suo glossario, che al cambio di video non si tocca."""
    from dataclasses import replace

    import platform_support
    from PySide6.QtCore import QSettings

    from core.transcription_config import DecodingOptions, TranscriptionConfig
    from ui.main_window import MainWindow
    from ui.prefs import FoundNames, read_found_names, write_config, write_found_names
    monkeypatch.setattr(platform_support, "app_cache_dir", lambda: tmp_path)
    dune, potter = _clips(tmp_path, "Dune.mp4", "Harry Potter.mp4")
    settings = QSettings("VideoSRT", "v2")
    config = replace(TranscriptionConfig(), decoding=DecodingOptions(glossary=("Rossi", "Usul")))
    write_config(settings, config)
    write_found_names(settings, FoundNames(("Usul",), "Dune", dune))
    win = MainWindow(ffmpeg_ok=True, model_ok=False)
    home = win._projects[0].home
    home._on_file_selected(potter)
    assert home.glossary_edit.text() == "Rossi"
    home.set_found_names(FoundNames(("Usul",), "Dune", dune))
    win._apply_config_everywhere(config, "dune")
    home._on_file_selected(potter)
    assert home.glossary_edit.text() == "Rossi, Usul"
    assert read_found_names(QSettings("VideoSRT", "v2")).names == ()
    win._projects[0].teardown()
    win.deleteLater()
