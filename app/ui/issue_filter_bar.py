"""
issue_filter_bar.py — Barra sopra la tabella dei sottotitoli: quanti avvisi ci sono per tipo
(lettura, ortografia, da riascoltare), filtro per tipo e ‹ › per passare da un problema
all'altro. Solo vista: i conteggi li calcola la timeline dal modello.
"""

from __future__ import annotations

from typing import Dict

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QToolButton, QWidget

from core.subtitle_table_model import FAMILY_LISTEN, FAMILY_READING, FAMILY_SPELLING
from ui import theme

# Etichetta e colore del pallino di ogni famiglia: gli stessi della tabella (lettura in
# rosso come gli errori, ortografia gialla, parole incerte grigie)
_FAMILY_LABELS = {FAMILY_READING: "Lettura", FAMILY_SPELLING: "Ortografia",
                  FAMILY_LISTEN: "Da riascoltare"}
_FAMILY_TOKENS = {FAMILY_READING: "err", FAMILY_SPELLING: "warn", FAMILY_LISTEN: "dim"}
_DOT = 6


def _dot_icon(token: str) -> QIcon:
    """Pallino del colore ``token`` (come nella cella Testo)."""
    dpr = 2.0
    size = _DOT + 2
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    p.setBrush(theme.qcolor(token))
    p.drawEllipse(QRectF(1, 1, _DOT, _DOT))
    p.end()
    return QIcon(pix)


class IssueFilterBar(QWidget):
    """Chip "Tutti / Lettura / Ortografia / Da riascoltare" con i conteggi, e ‹ ›."""

    filter_changed = Signal(str)     # "" = tutti, altrimenti una famiglia
    step_requested = Signal(int)     # -1 problema precedente, +1 successivo

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("issueFilterBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(2)

        self._last_filter = ""
        self._counts: Dict[str, int] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._family_of: Dict[QToolButton, str] = {}

        def chip(family: str) -> QToolButton:
            btn = QToolButton(self)
            btn.setCheckable(True)
            btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            btn.setFocusPolicy(Qt.TabFocus)
            self._group.addButton(btn)
            self._family_of[btn] = family
            btn.clicked.connect(lambda _=False, b=btn: self._on_chip(b))
            lay.addWidget(btn)
            return btn

        self.btn_all = chip("")
        self.btn_all.setChecked(True)
        self.btn_reading = chip(FAMILY_READING)
        self.btn_spelling = chip(FAMILY_SPELLING)
        self.btn_listen = chip(FAMILY_LISTEN)
        self.btn_all.setToolTip("Tutti i sottotitoli")
        self.btn_reading.setToolTip("Tempi e velocità di lettura: troppo veloce, troppo breve, "
                                    "sovrapposto, vuoto")
        self.btn_spelling.setToolTip("Parole che il dizionario non conosce")
        self.btn_listen.setToolTip("Parole di cui la trascrizione non è sicura: riascoltale")
        lay.addStretch(1)

        self.btn_prev = QToolButton(self)
        self.btn_prev.setText("‹")
        self.btn_prev.setToolTip("Problema precedente")
        self.btn_prev.setAccessibleName("Problema precedente")
        self.btn_next = QToolButton(self)
        self.btn_next.setText("›")
        self.btn_next.setToolTip("Problema successivo")
        self.btn_next.setAccessibleName("Problema successivo")
        for btn, step in ((self.btn_prev, -1), (self.btn_next, +1)):
            btn.setFocusPolicy(Qt.TabFocus)
            btn.clicked.connect(lambda _=False, s=step: self.step_requested.emit(s))
            lay.addWidget(btn)

        self.set_counts(0, {})
        self._apply_icons()
        theme.MANAGER.theme_changed.connect(self._apply_icons)

    # ---- API ----

    def focus_chain(self) -> list:
        """Pulsanti nell'ordine di Tab: i quattro filtri, poi ‹ ›."""
        return [self.btn_all, self.btn_reading, self.btn_spelling, self.btn_listen,
                self.btn_prev, self.btn_next]

    def current_filter(self) -> str:
        btn = self._group.checkedButton()
        return self._family_of.get(btn, "") if btn is not None else ""

    def set_filter(self, family: str) -> None:
        """Seleziona il chip di ``family`` senza emettere filter_changed."""
        for btn, fam in self._family_of.items():
            if fam == family:
                btn.setChecked(True)
                self._last_filter = family
                self._update_steps()
                return

    def set_counts(self, total: int, counts: Dict[str, int]) -> None:
        self.btn_all.setText(f"Tutti {total}")
        self._counts = {f: int(counts.get(f, 0)) for f in _FAMILY_LABELS}
        for btn, family in self._family_of.items():
            if not family:
                continue
            n = self._counts[family]
            btn.setText(f"{_FAMILY_LABELS[family]} {n}")
            # a 0 grigio, ma il filtro attivo resta cliccabile (per tornare a "Tutti")
            btn.setEnabled(n > 0 or btn.isChecked())
        self._update_steps()

    def _update_steps(self) -> None:
        """‹ › attive solo se c'è un problema da raggiungere: del tipo filtrato, o di uno
        qualunque con "Tutti"."""
        family = self.current_filter()
        n = self._counts.get(family, 0) if family else sum(self._counts.values())
        self.btn_prev.setEnabled(n > 0)
        self.btn_next.setEnabled(n > 0)

    # ---- interni ----

    def _on_chip(self, btn: QToolButton) -> None:
        family = self._family_of[btn]
        if family and family == self._last_filter:
            # secondo clic sul filtro attivo: di nuovo tutti
            self.btn_all.setChecked(True)
            family = ""
        self._last_filter = family
        self._update_steps()
        self.filter_changed.emit(family)

    def _apply_icons(self, *_):
        for btn, family in self._family_of.items():
            if family:
                btn.setIcon(_dot_icon(_FAMILY_TOKENS[family]))
