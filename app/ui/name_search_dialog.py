"""
name_search_dialog.py — Finestra "Cerca nomi": titolo del film → pagine di Wikipedia →
nomi propri da spuntare, da aggiungere al glossario. La ricerca parte solo da Cerca (o Invio
nel campo): mai all'apertura. Invio altrove = "Aggiungi al glossario".

Ogni ricerca gira in un thread (``core.name_search.start_call``). Un contatore scarta i
risultati di una ricerca superata da una più recente, e quelli che arrivano a finestra già
chiusa. Senza internet il pulsante Cerca è disattivato e lo dice.
"""

from __future__ import annotations

from typing import Callable, List, Sequence

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout,
)

from shiboken6 import isValid

from core.name_search import PageHit, page_names, search_pages, start_call
from ui import theme
from ui.network_status import OFFLINE_HINT, NetworkStatus

SearchFn = Callable[[str, str], Sequence[PageHit]]
NamesFn = Callable[[str, str], Sequence[str]]


class NameSearchDialog(QDialog):
    """Cerca i nomi di un film su Wikipedia; ``chosen_names()`` dà quelli spuntati."""

    def __init__(self, title: str, lang: str, network: NetworkStatus, parent=None, *,
                 search: SearchFn = search_pages, names: NamesFn = page_names):
        super().__init__(parent)
        self._lang = lang
        self._network = network
        self._search_fn = search
        self._names_fn = names
        self._gen = 0              # ricerca attuale: i risultati vecchi si scartano
        self._busy = False
        self._closed = False
        self._hits: List[PageHit] = []

        self.setWindowTitle("Cerca nomi")
        self.setModal(True)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        body = QVBoxLayout()
        body.setContentsMargins(14, 14, 14, 14)
        body.setSpacing(10)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.title_edit = QLineEdit(title)
        self.title_edit.setAccessibleName("Titolo da cercare")
        self.title_edit.setPlaceholderText("Titolo del film o della serie")
        self.title_edit.returnPressed.connect(self._search)
        row.addWidget(self.title_edit, 1)
        self.search_btn = QPushButton("Cerca")
        self.search_btn.setAutoDefault(False)     # Invio nel campo cerca; altrove aggiunge
        self.search_btn.clicked.connect(self._search)
        row.addWidget(self.search_btn)
        body.addLayout(row)

        self.page_combo = QComboBox()
        self.page_combo.setAccessibleName("Pagina di Wikipedia")
        self.page_combo.currentIndexChanged.connect(self._load_names)
        body.addWidget(self.page_combo)

        self.names_list = QListWidget()
        self.names_list.setAccessibleName("Nomi trovati")
        self.names_list.setMinimumHeight(220)
        self.names_list.itemChanged.connect(self._update_add)
        # un clic su tutta la riga spunta il nome, non solo sul quadratino; Spazio pure
        self.names_list.itemClicked.connect(self._toggle)
        self.names_list.installEventFilter(self)
        body.addWidget(self.names_list, 1)

        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("nameStatus")
        self.status_lbl.setWordWrap(True)
        body.addWidget(self.status_lbl)
        root.addLayout(body, 1)

        self._footer = QFrame()
        self._footer.setObjectName("nameFooter")
        btn_row = QHBoxLayout(self._footer)
        btn_row.setContentsMargins(14, 10, 14, 10)
        btn_row.setSpacing(8)
        self.select_all_btn = QPushButton("Seleziona tutti")
        self.select_all_btn.setAutoDefault(False)
        self.select_all_btn.clicked.connect(self._toggle_all)
        btn_row.addWidget(self.select_all_btn)
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Annulla")
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)
        self.add_btn = QPushButton("Aggiungi al glossario")
        self.add_btn.setObjectName("primary")
        self.add_btn.setDefault(True)
        self.add_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.add_btn)
        root.addWidget(self._footer)

        self._apply_palette()
        theme.MANAGER.theme_changed.connect(self._apply_palette)
        network.changed.connect(self._on_network)
        self._update_add()
        self._sync_search_btn()
        # Nessuna ricerca all'apertura: il titolo viene dal nome del file (può contenere nomi
        # di persone) e va in rete solo dopo che l'utente l'ha visto e ha premuto Cerca
        if not network.online():
            self.status_lbl.setText(OFFLINE_HINT)
        elif title.strip():
            self.status_lbl.setText("Controlla il titolo e premi Cerca.")
        else:
            self.status_lbl.setText("Scrivi il titolo del film o della serie e premi Cerca.")
        self.title_edit.setFocus()

    # ── Stato ────────────────────────────────────────────────────────────────

    def _apply_palette(self, _name=None) -> None:
        c = theme.c
        self.setStyleSheet(
            f"QDialog {{ background: {c('panel')}; }}"
            f"QLabel#nameStatus {{ background: transparent; color: {c('dim')};"
            " font-size: 12px; }"
            f"QFrame#nameFooter {{ background: {c('panel')}; border: none;"
            f" border-top: 1px solid {c('line')}; }}"
            "QPushButton { min-height: 26px; }"
            "QPushButton#primary { min-height: 26px; padding: 0 12px; }"
        )

    def _sync_search_btn(self) -> None:
        self.search_btn.setEnabled(self._network.online() and not self._busy)

    def _update_add(self, *_):
        chosen = len(self.chosen_names())
        total = self.names_list.count()
        self.add_btn.setEnabled(chosen > 0)
        self.select_all_btn.setEnabled(total > 0)
        self.select_all_btn.setText("Deseleziona tutti" if total and chosen == total
                                    else "Seleziona tutti")

    def _toggle_all(self) -> None:
        """Spunta tutti i nomi; se sono già tutti spuntati, li toglie tutti."""
        total = self.names_list.count()
        state = Qt.Unchecked if total and len(self.chosen_names()) == total else Qt.Checked
        self.names_list.blockSignals(True)
        for i in range(total):
            self.names_list.item(i).setCheckState(state)
        self.names_list.blockSignals(False)
        self._update_add()

    def _on_network(self, online: bool) -> None:
        if self._closed:
            return
        self._sync_search_btn()
        if not online:
            self.status_lbl.setText(OFFLINE_HINT)

    def _stale(self, gen: int) -> bool:
        # chiusa, distrutta (anche senza passare da done) o superata da una ricerca nuova
        return self._closed or not isValid(self) or gen != self._gen

    def keyPressEvent(self, event):  # noqa: N802 (override Qt)
        # Invio nel campo del titolo cerca (returnPressed) e basta: non preme anche
        # "Aggiungi al glossario", il pulsante predefinito della finestra
        if (event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and self.focusWidget() is self.title_edit):
            event.accept()
            return
        super().keyPressEvent(event)

    def done(self, result: int) -> None:  # noqa: D401 — override Qt
        self._closed = True
        super().done(result)

    # ── Ricerca ──────────────────────────────────────────────────────────────

    def _search(self) -> None:
        if not self._network.online():
            self.status_lbl.setText(OFFLINE_HINT)
            return
        title = self.search_title()
        if not title:
            self.status_lbl.setText("Scrivi il titolo del film o della serie.")
            return
        self._gen += 1
        gen = self._gen
        self._busy = True
        self._sync_search_btn()
        self._hits = []
        self.page_combo.blockSignals(True)
        self.page_combo.clear()
        self.page_combo.blockSignals(False)
        self.names_list.clear()
        self._update_add()
        self.status_lbl.setText("Cerco su Wikipedia…")
        search, lang = self._search_fn, self._lang
        start_call(lambda: list(search(title, lang)),
                   lambda hits: self._on_pages(gen, title, hits),
                   lambda msg: self._on_failed(gen, msg))

    def _on_pages(self, gen: int, title: str, hits: List[PageHit]) -> None:
        if self._stale(gen):
            return
        self._busy = False
        self._sync_search_btn()
        if not hits:
            self.status_lbl.setText(f"Nessuna pagina trovata per «{title}». Prova un altro "
                                    "titolo o scrivi i nomi a mano.")
            return
        self._hits = list(hits)
        self.page_combo.blockSignals(True)
        for i, hit in enumerate(self._hits):
            self.page_combo.addItem(hit.title)
            if hit.snippet:
                self.page_combo.setItemData(i, hit.snippet, Qt.ToolTipRole)
        self.page_combo.setCurrentIndex(0)
        self.page_combo.blockSignals(False)
        self._load_names()

    def _load_names(self, *_):
        idx = self.page_combo.currentIndex()
        if self._closed or not (0 <= idx < len(self._hits)):
            return
        self._gen += 1
        gen = self._gen
        page = self._hits[idx].title
        self._busy = True
        self._sync_search_btn()
        self.names_list.clear()
        self._update_add()
        self.status_lbl.setText("Cerco i nomi nella pagina…")
        names, lang = self._names_fn, self._lang
        start_call(lambda: list(names(page, lang)),
                   lambda found: self._on_names(gen, found),
                   lambda msg: self._on_failed(gen, msg))

    def _on_names(self, gen: int, names: List[str]) -> None:
        if self._stale(gen):
            return
        self._busy = False
        self._sync_search_btn()
        self.names_list.blockSignals(True)
        for name in names:
            item = QListWidgetItem(name)
            # senza ItemIsUserCheckable: la spunta la cambia solo _toggle (riga o Spazio),
            # così il clic sul quadratino non la cambia due volte
            item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            self.names_list.addItem(item)
        self.names_list.blockSignals(False)
        self._update_add()
        if names:
            self.status_lbl.setText(f"{len(names)} nomi trovati: spunta quelli da aggiungere.")
        else:
            self.status_lbl.setText("Nessun nome trovato in questa pagina.")

    def _toggle(self, item: QListWidgetItem) -> None:
        item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)

    def eventFilter(self, obj, event):  # noqa: N802 (override Qt)
        if (obj is self.names_list and event.type() == QEvent.KeyPress
                and event.key() == Qt.Key_Space and self.names_list.currentItem() is not None):
            self._toggle(self.names_list.currentItem())
            return True
        return super().eventFilter(obj, event)

    def _on_failed(self, gen: int, message: str) -> None:
        if self._stale(gen):
            return
        self._busy = False
        self._sync_search_btn()
        self.status_lbl.setText(message)

    def search_title(self) -> str:
        """Il titolo scritto nella finestra."""
        return " ".join(self.title_edit.text().split())

    def chosen_names(self) -> List[str]:
        """I nomi spuntati, nell'ordine dell'elenco."""
        return [self.names_list.item(i).text() for i in range(self.names_list.count())
                if self.names_list.item(i).checkState() == Qt.Checked]
