"""
inspector_widget.py — Pannello Inspector (destra).

Mostra i dettagli del sottotitolo selezionato e permette di modificarli
con controlli più comodi della tabella (spinbox per i tempi, textarea
per il testo, contatori live).

Quando l'utente conferma, emette segnali che il MainWindow userà per
creare QUndoCommand (l'Inspector stesso non tocca il model direttamente,
per evitare cicli).
"""

from __future__ import annotations
import math
from typing import Optional

from PySide6.QtCore import Qt, Signal, QEvent
from PySide6.QtGui import QFontMetrics, QTextCursor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QDoubleSpinBox,
    QPlainTextEdit, QFrame, QPushButton, QScrollArea, QComboBox, QInputDialog, QMenu
)

from core.spelling import SPELLER
from core.subtitle_layout import is_dialogue
from core.subtitle_table_model import (
    ISSUE_EMPTY, ISSUE_END_BEFORE_START, ISSUE_FAST, ISSUE_OVERLAP, ISSUE_TOO_FAST,
    ISSUE_TOO_SHORT, RowReview, SubtitleTableModel,
)
from core.transcription_config import active_readability
from core.translation import ITALIAN_LANGUAGE_NAMES
from ui import icons, theme
from ui.review_marks import ReviewHighlighter
import platform_support



def _quote(words) -> str:
    return ", ".join(f"«{w}»" for w in words)


def _num(value: float, digits: int) -> str:
    """Numero all'italiana: 0,30 invece di 0.30."""
    return f"{value:.{digits}f}".replace(".", ",")


def _limit(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def _up(seconds: float) -> float:
    """Secondi arrotondati per eccesso al centesimo: seguendo il consiglio l'avviso sparisce
    (per difetto, 0,38 s su un minimo di 0,833 lasciava la riga troppo breve)."""
    return math.ceil(seconds * 100 - 1e-9) / 100


# Parole da controllare: al massimo tre pulsanti per riga (il pannello è stretto)
_WORDS_PER_ROW = 3


def reading_advice(sub, review: RowReview, limits, next_start: Optional[float] = None) -> list:
    """Avvisi di lettura con il rimedio in numeri: (testo, token colore), uno per problema."""
    lines = []
    n = len(sub.text.strip())
    d = sub.duration
    for code in review.codes:
        if code in (ISSUE_TOO_FAST, ISSUE_FAST) and d > 0:
            limit = limits.max_cps if code == ISSUE_TOO_FAST else limits.warn_cps
            longer = _up(n / limit - d)
            while n / (d + longer) > limit:       # virgola mobile: 26 / 1,3 > 20
                longer = round(longer + 0.01, 2)
            fewer = max(1, math.ceil(n - limit * d - 1e-9))
            fix = (f"Allunga di {_num(longer, 2)} s o togli {fewer} "
                   f"{'carattere' if fewer == 1 else 'caratteri'}.")
            if code == ISSUE_TOO_FAST:
                lines.append((f"Troppo veloce: {_num(n / d, 1)} caratteri al secondo "
                              f"(massimo {_limit(limit)}). {fix}", "err"))
            else:
                lines.append((f"Veloce: {_num(n / d, 1)} caratteri al secondo "
                              f"(consigliato {_limit(limit)}). {fix}", "warn"))
        elif code == ISSUE_TOO_SHORT:
            need = limits.min_duration_s
            longer = _up(need - d)
            while d + longer < need:
                longer = round(longer + 0.01, 2)
            lines.append((f"Troppo breve: dura {_num(d, 2)} s, almeno {_limit(need)} s. "
                          f"Allunga di {_num(longer, 2)} s.", "warn"))
        elif code == ISSUE_OVERLAP and next_start is not None:
            lines.append((f"Sovrapposto: finisce {_num(_up(sub.end - next_start), 2)} s dopo "
                          "l'inizio del successivo.", "err"))
        elif code == ISSUE_END_BEFORE_START:
            lines.append(("Tempi errati: la fine è prima dell'inizio.", "err"))
        elif code == ISSUE_EMPTY:
            lines.append(("Vuoto: scrivi il testo o elimina il sottotitolo.", "err"))
    return lines


class InspectorWidget(QWidget):
    # Emessi quando l'utente modifica qualcosa
    text_committed       = Signal(int, str)       # row, new_text
    start_committed      = Signal(int, float)     # row, new_start
    end_committed        = Signal(int, float)     # row, new_end
    shift_requested      = Signal(int, float)     # row, delta_seconds (sposta start+end atomicamente)
    speakers_committed   = Signal(int, tuple)     # row, voci (una, o due per un dialogo)
    rename_requested     = Signal(str, str)       # codice della voce, nuovo nome
    listen_requested     = Signal(int)            # row: riascoltare dall'inizio

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_row: Optional[int] = None
        self._model: Optional[SubtitleTableModel] = None
        self._updating = False  # evita loop durante refresh

        self.setObjectName("inspector")
        self.setAttribute(Qt.WA_StyledBackground, True)

        # Scroll per schermi piccoli
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.NoFocus)   # contenitore: Tab va ai controlli, non qui
        outer.addWidget(scroll)

        content = QWidget()
        content.setObjectName("inspectorContent")
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        fm = self.fontMetrics()

        # ---- Header: "Sottotitolo N" + "N / tot" mono ----
        head_row = QHBoxLayout()
        self.header = QLabel("Nessuna selezione")
        self.header.setObjectName("sectionTitle")
        head_row.addWidget(self.header, 1)
        self.counter_label = QLabel("")
        self.counter_label.setObjectName("inspectorCounter")
        head_row.addWidget(self.counter_label)
        layout.addLayout(head_row)

        self._separators: list = []

        # ---- Testo: etichetta + suggerimento ⌘↵, campo 14 px, contatori ----
        text_box = QVBoxLayout()
        text_box.setSpacing(6)
        text_head = QHBoxLayout()
        text_title = QLabel("Testo")
        text_title.setObjectName("inspectorLabel")
        text_head.addWidget(text_title)
        text_head.addStretch(1)
        # Conferma testo: Ctrl+Invio, oppure uscendo dal campo
        commit_hint = QLabel(f"{platform_support.shortcut_label('Ctrl+Return')} per applicare")
        commit_hint.setObjectName("inspectorLabel")
        commit_hint.setToolTip("Applicato anche uscendo dal campo")
        text_head.addWidget(commit_hint)
        text_box.addLayout(text_head)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setObjectName("inspectorText")
        self.text_edit.setFixedHeight(max(92, fm.lineSpacing() * 4 + 24))
        self.text_edit.setPlaceholderText("Testo del sottotitolo…")
        self.text_edit.setAccessibleName("Testo del sottotitolo")
        self.text_edit.setTabChangesFocus(True)   # Tab passa al controllo successivo
        self.text_edit.textChanged.connect(self._on_text_changed_live)
        # Uscendo dal campo il testo viene confermato (mai perso in silenzio)
        self.text_edit.installEventFilter(self)
        # Parole incerte evidenziate, errori di ortografia sottolineati; tasto destro su
        # una parola sottolineata: correzioni e "Aggiungi al dizionario"
        self._highlighter = ReviewHighlighter(self.text_edit.document())
        self.text_edit.setContextMenuPolicy(Qt.CustomContextMenu)
        self.text_edit.customContextMenuRequested.connect(self._on_text_menu)
        text_box.addWidget(self.text_edit)

        # Stats testo
        stats_row = QHBoxLayout()
        self.char_count_label = QLabel("0 caratteri")
        self.char_count_label.setObjectName("inspectorStat")
        stats_row.addWidget(self.char_count_label)
        stats_row.addStretch(1)
        self.cps_label = QLabel("— CPS")
        self.cps_label.setObjectName("inspectorStat")
        stats_row.addWidget(self.cps_label)
        text_box.addLayout(stats_row)
        layout.addLayout(text_box)

        # ---- Avvisi: subito sotto il testo, che è quello che si corregge ----
        self._diag_sep = self._separator(layout)
        diag_title = QLabel("Avvisi")
        diag_title.setObjectName("inspectorLabel")
        layout.addWidget(diag_title)

        self._issues_box = QVBoxLayout()   # una riga (icona + testo) per problema
        self._issues_box.setSpacing(6)
        layout.addLayout(self._issues_box)
        self.issues_label = QLabel("—")    # stato senza problemi / nessuna selezione
        self.issues_label.setWordWrap(True)
        self.issues_label.setObjectName("muted")
        layout.addWidget(self.issues_label)
        self._issue_rows: list = []

        # Ortografia: una parola = un pulsante; clic = correzioni e "Aggiungi al dizionario"
        self._spelling_row = QWidget()
        sp_lay = QHBoxLayout(self._spelling_row)
        sp_lay.setContentsMargins(0, 0, 0, 0)
        sp_lay.setSpacing(8)
        self._spelling_icon = QLabel()
        self._spelling_icon.setFixedSize(16, 16)
        sp_lay.addWidget(self._spelling_icon, 0, Qt.AlignTop)
        sp_col = QVBoxLayout()
        sp_col.setSpacing(4)
        self._spelling_title = QLabel("Ortografia: clic su una parola per correggerla")
        self._spelling_title.setWordWrap(True)
        sp_col.addWidget(self._spelling_title)
        self._spelling_words = QVBoxLayout()
        self._spelling_words.setSpacing(4)
        sp_col.addLayout(self._spelling_words)
        sp_lay.addLayout(sp_col, 1)
        layout.addWidget(self._spelling_row)
        self.spelling_buttons: list = []
        self._spelling_lines: list = []

        # Da riascoltare: parole incerte della trascrizione e "Riascolta"
        self._listen_row = QWidget()
        li_lay = QHBoxLayout(self._listen_row)
        li_lay.setContentsMargins(0, 0, 0, 0)
        li_lay.setSpacing(8)
        self._listen_icon = QLabel()
        self._listen_icon.setFixedSize(16, 16)
        li_lay.addWidget(self._listen_icon, 0, Qt.AlignTop)
        self.listen_label = QLabel("")
        self.listen_label.setWordWrap(True)
        li_lay.addWidget(self.listen_label, 1)
        self.listen_btn = QPushButton("Riascolta")
        self.listen_btn.setObjectName("inspectorWord")
        self.listen_btn.setToolTip("Riproduci il sottotitolo dall'inizio")
        self.listen_btn.setAccessibleName("Riascolta il sottotitolo")
        icons.bind_icon(self.listen_btn, "play", "text", 12)
        self.listen_btn.clicked.connect(self._on_listen)
        self.listen_btn.setFocusPolicy(Qt.TabFocus)
        li_lay.addWidget(self.listen_btn, 0, Qt.AlignTop)
        layout.addWidget(self._listen_row)
        self._spelling_row.setVisible(False)
        self._listen_row.setVisible(False)

        # ---- Originale (solo sottotitoli tradotti): da leggere e copiare, non si modifica ----
        self._source_lang = ""
        self._source_sep = self._separator(layout)
        self.source_title = QLabel("Originale")
        self.source_title.setObjectName("inspectorLabel")
        layout.addWidget(self.source_title)
        self.source_label = QLabel("")
        self.source_label.setObjectName("inspectorSource")
        self.source_label.setWordWrap(True)
        self.source_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.source_label.setAccessibleName("Testo originale")
        layout.addWidget(self.source_label)
        self._source_widgets = (self._source_sep, self.source_title, self.source_label)

        # ---- Tempi: Inizio e Fine sulla stessa riga, poi durata e spostamenti ----
        self._separator(layout)
        times_title = QLabel("Tempi")
        times_title.setObjectName("inspectorLabel")
        layout.addWidget(times_title)
        # Inizio e Fine affiancati, ognuno con l'etichetta sopra: così la riga non è più
        # larga dei pulsanti "Sposta" anche con font grandi (sulla CI di Windows, etichette
        # di fianco: 440 px)
        times_row = QHBoxLayout()
        times_row.setContentsMargins(0, 0, 0, 0)
        times_row.setSpacing(8)

        def time_spin(label: str, accessible: str, slot) -> QDoubleSpinBox:
            lbl = QLabel(label)
            lbl.setObjectName("inspectorLabel")
            spin = QDoubleSpinBox()
            spin.setAccessibleName(accessible)
            lbl.setBuddy(spin)
            spin.setRange(0.0, 360000.0)
            spin.setDecimals(3)
            spin.setSuffix(" s")
            spin.setFixedHeight(28)
            spin.setSingleStep(0.1)
            # due campi su una riga: larghi quanto un tempo normale, non quanto il massimo
            # (360000,000 s allargava il pannello e tagliava il testo a destra)
            spin.setMinimumWidth(
                QFontMetrics(self._mono_font(13)).horizontalAdvance("0000,000 s") + 24)
            spin.editingFinished.connect(slot)
            col = QVBoxLayout()
            col.setSpacing(4)
            col.addWidget(lbl)
            col.addWidget(spin)
            times_row.addLayout(col, 1)
            return spin

        self.start_spin = time_spin("Inizio", "Inizio sottotitolo (secondi)",
                                    self._on_start_changed)
        self.end_spin = time_spin("Fine", "Fine sottotitolo (secondi)", self._on_end_changed)
        layout.addLayout(times_row)

        dur_row = QHBoxLayout()
        dur_title = QLabel("Durata")
        dur_title.setObjectName("inspectorLabel")
        dur_row.addWidget(dur_title)
        self.dur_label = QLabel("—")
        self.dur_label.setObjectName("inspectorValue")
        dur_row.addWidget(self.dur_label, 1)
        layout.addLayout(dur_row)

        # ---- Sposta inizio e fine: 4 colonne, ordine −100 −10 +10 +100 ----
        shift_box = QVBoxLayout()
        shift_box.setSpacing(6)
        shift_title = QLabel("Sposta inizio e fine")
        shift_title.setObjectName("inspectorLabel")
        shift_box.addWidget(shift_title)
        shift_grid = QGridLayout()
        shift_grid.setContentsMargins(0, 0, 0, 0)
        shift_grid.setSpacing(4)
        self._shift_buttons = []
        for i, (label, delta) in enumerate((("−100 ms", -0.1), ("−10 ms", -0.01),
                                            ("+10 ms", +0.01), ("+100 ms", +0.1))):
            b = QPushButton(label)
            b.setObjectName("inspectorShift")
            # larghezza dalle metriche del font mono: niente testo tagliato con font grandi
            b.setMinimumWidth(QFontMetrics(self._mono_font(12)).horizontalAdvance(label) + 12)
            b.setToolTip(f"Sposta inizio e fine di {label}")
            b.setAccessibleName(f"Sposta di {label}")
            b.setProperty("shiftDelta", delta)
            b.clicked.connect(self._on_shift_button)
            shift_grid.addWidget(b, 0, i)
            shift_grid.setColumnStretch(i, 1)
            self._shift_buttons.append(b)
        shift_box.addLayout(shift_grid)
        layout.addLayout(shift_box)

        # ---- Chi parla: una voce (due menu per un dialogo, una voce per riga) + nome ----
        self._separator(layout)
        who_lbl = QLabel("Chi parla")
        who_lbl.setObjectName("inspectorLabel")
        layout.addWidget(who_lbl)
        who_row = QHBoxLayout()
        who_row.setContentsMargins(0, 0, 0, 0)
        who_row.setSpacing(6)
        self.speaker_combos = []
        for k in range(2):
            combo = QComboBox()
            combo.setAccessibleName("Chi parla" if k == 0 else "Chi parla nella seconda riga")
            combo.setFixedHeight(28)
            combo.activated.connect(self._on_speaker_chosen)
            who_row.addWidget(combo, 1)
            self.speaker_combos.append(combo)
        who_lbl.setBuddy(self.speaker_combos[0])
        self.rename_btn = QPushButton("Nome…")
        self.rename_btn.setObjectName("inspectorShift")
        self.rename_btn.setToolTip("Dai un nome a questa persona (vale per tutti i sottotitoli)")
        self.rename_btn.setAccessibleName("Dai un nome alla persona")
        self.rename_btn.clicked.connect(self._on_rename)
        who_row.addWidget(self.rename_btn)
        layout.addLayout(who_row)

        layout.addStretch(1)

        # Ordine di tab: dall'alto in basso (vedi focus_chain)
        self._apply_tab_order()

        # Stato iniziale: tutto disabilitato
        self._set_enabled(False)

        self._apply_palette()
        # Metodo bound (non lambda): si auto-disconnette quando il widget viene distrutto
        theme.MANAGER.theme_changed.connect(self._on_theme_changed)
        SPELLER.notifier.changed.connect(self._update_issues)

    def focus_chain(self) -> list:
        """Campi nell'ordine di Tab, come sullo schermo: Testo → parole da correggere →
        Riascolta → Inizio → Fine → spostamenti → chi parla → Nome…"""
        return [self.text_edit, *self.spelling_buttons, self.listen_btn, self.start_spin,
                self.end_spin, *self._shift_buttons, *self.speaker_combos, self.rename_btn]

    def _apply_tab_order(self) -> None:
        """Rimette i campi in fila dopo il testo (i pulsanti delle parole si ricreano)."""
        chain = self.focus_chain()
        for a, b in zip(chain, chain[1:]):
            QWidget.setTabOrder(a, b)

    def _separator(self, layout) -> QFrame:
        """Linea sottile fra due blocchi (colore `line`, vedi _apply_palette)."""
        sep = QFrame()
        sep.setFrameShape(QFrame.NoFrame)
        sep.setFixedHeight(1)
        layout.addWidget(sep)
        self._separators.append(sep)
        return sep

    def set_source_language(self, code: str) -> None:
        """Lingua dell'originale nel titolo ("Originale · inglese"); "" = non nota."""
        self._source_lang = code or ""
        name = ITALIAN_LANGUAGE_NAMES.get(self._source_lang, self._source_lang)
        self.source_title.setText(f"Originale · {name}" if name else "Originale")

    # ---- Tema ----
    @staticmethod
    def _mono_font(px: int):
        from PySide6.QtGui import QFont
        f = QFont(platform_support.mono_font_family())
        f.setPixelSize(px)
        return f

    def _apply_palette(self):
        c = theme.c
        mono = theme.FONT_MONO
        self.setStyleSheet(
            f"QWidget#inspector, QWidget#inspectorContent {{ background: {c('panel')}; }}"
            "QScrollArea { background: transparent; border: none; }"
            "QLabel { background: transparent; border: none; }"
            f"QLabel#inspectorLabel {{ color: {c('label')}; font-size: 11px; font-weight: 500; }}"
            f"QLabel#inspectorValue {{ color: {c('text')}; font-family: {mono}; font-size: 13px; }}"
            f"QLabel#inspectorCounter {{ color: {c('dim')}; font-family: {mono}; font-size: 13px; }}"
            f"QLabel#inspectorStat {{ color: {c('dim')}; font-family: {mono}; font-size: 12px; }}"
            f"QDoubleSpinBox {{ font-family: {mono}; font-size: 13px; min-height: 26px;"
            f" padding: 0 8px; background: {c('bg')}; border: 1px solid {c('line')};"
            " border-radius: 4px; }"
            f"QDoubleSpinBox:focus {{ border-color: {c('focus')}; }}"
            f"QPushButton#inspectorShift {{ font-family: {mono}; font-size: 12px; padding: 0 4px;"
            f" color: {c('text')}; }}"
            f"QPlainTextEdit#inspectorText {{ font-size: 14px; padding: 8px 10px; }}"
            f"QLabel#inspectorSource {{ color: {c('dim')}; font-size: 13px; }}"
            f"QPushButton#inspectorWord {{ font-size: 12px; padding: 2px 8px; min-height: 22px;"
            f" color: {c('text')}; }}"
        )
        for sep in self._separators:
            sep.setStyleSheet(f"background-color: {c('line')}; border: none;")
        self._spelling_icon.setPixmap(icons.pixmap("alert", theme.qcolor("warn"), 16))
        self._spelling_title.setStyleSheet(f"color: {c('warn')};")
        self._listen_icon.setPixmap(icons.pixmap("alert", theme.qcolor("dim"), 16))
        self.listen_label.setStyleSheet(f"color: {c('dim')};")

    def _on_theme_changed(self, _name=None):
        self._apply_palette()
        self._refresh()

    # ---- Utilities UI ----
    def _set_enabled(self, on: bool):
        for w in (self.start_spin, self.end_spin, self.text_edit, *self._shift_buttons,
                  *self.speaker_combos, self.rename_btn):
            w.setEnabled(on)

    # ---- Interfaccia pubblica ----
    def bind_model(self, model: SubtitleTableModel):
        self._model = model
        model.dataChanged.connect(self._on_model_data_changed)
        model.rowsRemoved.connect(self._on_rows_changed)
        model.rowsInserted.connect(self._on_rows_changed)
        model.modelReset.connect(self._on_rows_changed)

    def show_row(self, row: Optional[int]):
        if row != self._current_row:
            # Il testo non confermato della riga precedente non va perso
            self._commit_text()
        self._current_row = row
        self._refresh()

    def _on_model_data_changed(self, top, bot, roles):
        if self._current_row is None:
            return
        if top.row() <= self._current_row <= bot.row():
            self._refresh()

    def _on_rows_changed(self, *a):
        # Se la riga corrente non esiste più, deseleziona
        if self._model is None:
            return
        total = self._model.rowCount()
        if self._current_row is None or self._current_row >= total:
            self._current_row = None
        self._refresh()

    # ---- Refresh ----
    def _refresh(self):
        if self._model is None or self._current_row is None:
            total = self._model.rowCount() if self._model else 0
            self.header.setText("Nessuna selezione")
            self.counter_label.setText(f"{total} sottotitoli")
            self._set_enabled(False)
            self._updating = True
            self.start_spin.setValue(0)
            self.end_spin.setValue(0)
            self._highlighter.set_subtitle(None)
            self.text_edit.setPlainText("")
            self._updating = False
            self.dur_label.setText("—")
            self._refresh_speakers(None)
            self.char_count_label.setText("0 caratteri")
            self.cps_label.setText("— CPS")
            self._clear_issue_rows()
            self._spelling_row.setVisible(False)
            self._listen_row.setVisible(False)
            self.issues_label.setText("—")
            self.issues_label.setVisible(True)
            self._show_source("")
            return

        sub = self._model.subtitle_at(self._current_row)
        if sub is None:
            return

        total = self._model.rowCount()
        self.header.setText(f"Sottotitolo {self._current_row + 1}")
        self.counter_label.setText(f"{self._current_row + 1} / {total}")
        self._set_enabled(True)

        self._updating = True
        self.start_spin.setValue(sub.start)
        self.end_spin.setValue(sub.end)
        self._highlighter.set_subtitle(sub)
        # Evita di spaccare il cursore se l'utente sta scrivendo
        if self.text_edit.toPlainText() != sub.text:
            cur_pos = self.text_edit.textCursor().position()
            self.text_edit.setPlainText(sub.text)
            cur = self.text_edit.textCursor()
            cur.setPosition(min(cur_pos, len(sub.text)))
            self.text_edit.setTextCursor(cur)
        self._updating = False

        self.dur_label.setText(f"{sub.duration:.2f} s")
        self._show_source(sub.source_text)
        self._refresh_speakers(sub)
        self._update_text_stats(sub.text, sub.duration)
        self._update_issues()

    def _show_source(self, text: str) -> None:
        """Originale del sottotitolo tradotto; senza originale la sezione sparisce."""
        self.source_label.setText(text or "")
        for w in self._source_widgets:
            w.setVisible(bool(text))

    # ---- Chi parla ----
    def _speaker_choices(self, sub) -> list:
        """(etichetta, codice) per i menu: nessuna, le voci usate, una persona nuova."""
        m = self._model
        used = set(m.speakers_used()) | set(sub.speakers)
        codes = sorted(used, key=lambda c: (len(c), c))
        numbers = [int(c) for c in codes if c.isdigit()]
        new = str(max(numbers, default=0) + 1)
        choices = [("Non indicata", "")] + [(m.speaker_label(c), c) for c in codes]
        choices.append((f"{m.speaker_label(new)} (nuova)", new))
        return choices

    def _refresh_speakers(self, sub) -> None:
        combos = self.speaker_combos
        self._updating = True
        try:
            for combo in combos:
                combo.clear()
            if sub is None or self._model is None:
                combos[1].hide()
                self.rename_btn.setEnabled(False)
                return
            dialogue = len(sub.speakers) == 2 or is_dialogue(sub.text)
            combos[1].setVisible(dialogue)
            choices = self._speaker_choices(sub)
            for k, combo in enumerate(combos):
                for label, code in choices:
                    combo.addItem(label, code)
                code = sub.speakers[k] if k < len(sub.speakers) else ""
                combo.setCurrentIndex(max(0, combo.findData(code)))
            self.rename_btn.setEnabled(bool(sub.speakers))
        finally:
            self._updating = False

    def _on_speaker_chosen(self, _index: int) -> None:
        if self._updating or self._current_row is None or self._model is None:
            return
        sub = self._model.subtitle_at(self._current_row)
        if sub is None:
            return
        combos = [c for c in self.speaker_combos if not c.isHidden()]
        speakers = tuple(c.currentData() for c in combos if c.currentData())
        if speakers != tuple(sub.speakers):
            self.speakers_committed.emit(self._current_row, speakers)

    def _on_rename(self, _checked: bool = False) -> None:
        if self._current_row is None or self._model is None:
            return
        sub = self._model.subtitle_at(self._current_row)
        if sub is None or not sub.speakers:
            return
        code = sub.speakers[0]
        if len(sub.speakers) > 1 and self.speaker_combos[1].hasFocus():
            code = sub.speakers[1]
        current = self._model.speaker_names().get(code, "")
        name, ok = QInputDialog.getText(
            self, "Nome della persona",
            f"Nome per «{self._model.speaker_label(code)}» (vuoto = Persona {code}):",
            text=current)
        if ok and name.strip() != current:
            self.rename_requested.emit(code, name.strip())

    def _update_text_stats(self, text: str, duration: float):
        txt = text.strip()
        n = len(txt)
        self.char_count_label.setText(f"{n} caratteri · {len(txt.split()) if txt else 0} parole")
        color = theme.c("dim")
        if duration > 0 and n > 0:
            cps = n / duration
            self.cps_label.setText(f"{cps:.1f} CPS")
            limits = active_readability()
            if cps > limits.max_cps:
                color = theme.c("err")
            elif cps > limits.warn_cps:
                color = theme.c("warn")
        else:
            self.cps_label.setText("— CPS")
        self.cps_label.setStyleSheet(f"color: {color};")

    def _clear_issue_rows(self):
        for row in self._issue_rows:
            self._issues_box.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._issue_rows = []

    def _add_issue_row(self, text: str, token: str):
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(icons.pixmap("alert", theme.qcolor(token), 16))
        icon.setFixedSize(16, 16)
        lay.addWidget(icon, 0, Qt.AlignTop)
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"color: {theme.c(token)};")
        lay.addWidget(lbl, 1)
        self._issues_box.addWidget(row)
        self._issue_rows.append(row)

    def _update_issues(self):
        if self._model is None or self._current_row is None:
            return
        self._clear_issue_rows()
        row = self._current_row
        sub = self._model.subtitle_at(row)
        if sub is None:
            return
        review = self._model.row_review(row)
        nxt = self._model.subtitle_at(row + 1)
        for text, token in reading_advice(sub, review, active_readability(),
                                          nxt.start if nxt is not None else None):
            self._add_issue_row(text, token)
        self._set_spelling_words(review.misspelled)
        self.listen_label.setText(f"Da riascoltare: {_quote(review.uncertain)}")
        self._listen_row.setVisible(bool(review.uncertain))
        clean = not (self._issue_rows or review.misspelled or review.uncertain)
        self.issues_label.setText("Nessun problema rilevato")
        self.issues_label.setStyleSheet(f"color: {theme.c('dim')};")
        self.issues_label.setVisible(clean)

    def _set_spelling_words(self, words) -> None:
        """Un pulsante per parola da controllare, a gruppi di _WORDS_PER_ROW per riga."""
        for line in self._spelling_lines:
            self._spelling_words.removeWidget(line)
            line.setParent(None)
            line.deleteLater()
        self._spelling_lines = []
        self.spelling_buttons = []
        for i in range(0, len(words), _WORDS_PER_ROW):
            line = QWidget()
            lay = QHBoxLayout(line)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            for word in words[i:i + _WORDS_PER_ROW]:
                btn = QPushButton(word)
                btn.setObjectName("inspectorWord")
                btn.setToolTip(f"Correzioni per «{word}»")
                btn.setAccessibleName(f"Correggi {word}")
                # col clic il focus resta al testo: altrimenti il testo si applicava, la riga
                # si ridisegnava e il pulsante premuto spariva (primo clic perso)
                btn.setFocusPolicy(Qt.TabFocus)
                btn.clicked.connect(lambda _=False, w=word, b=btn: self._show_word_menu(w, b))
                lay.addWidget(btn)
                self.spelling_buttons.append(btn)
            lay.addStretch(1)
            self._spelling_words.addWidget(line)
            self._spelling_lines.append(line)
        self._spelling_row.setVisible(bool(words))
        self._apply_tab_order()

    def _on_listen(self, _checked: bool = False) -> None:
        if self._current_row is not None:
            self.listen_requested.emit(self._current_row)

    def _word_span(self, word: str):
        """(inizio, fine) della prima parola sottolineata uguale a ``word``, o None."""
        text = self.text_edit.toPlainText()
        for s, e in self._highlighter.current_spans()[1]:
            if text[s:e] == word:
                return s, e
        return None

    def _word_menu(self, word: str) -> QMenu:
        """Menu delle correzioni di ``word`` (lo stesso del tasto destro sul testo)."""
        menu = QMenu(self)
        self._add_spelling_actions(menu, word, self._word_span(word), None)
        return menu

    def _show_word_menu(self, word: str, button: QPushButton) -> None:
        menu = self._word_menu(word)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()

    def _add_spelling_actions(self, menu: QMenu, word: str, span, before) -> None:
        """Correzioni di ``word`` (sostituiscono ``span``) e "Aggiungi al dizionario",
        inserite prima dell'azione ``before`` (None = in fondo)."""
        fixes = SPELLER.suggestions(word) if span is not None else []
        for fix in fixes:
            act = menu.addAction(fix)
            act.triggered.connect(lambda _=False, f=fix, sp=span: self._replace_word(sp, f))
            menu.insertAction(before, act)
        if not fixes:
            none = menu.addAction("Nessun suggerimento")
            none.setEnabled(False)
            menu.insertAction(before, none)
        add = menu.addAction(f"Aggiungi «{word}» al dizionario")
        add.triggered.connect(lambda _=False, w=word: SPELLER.add_user_word(w))
        menu.insertAction(before, add)

    # ---- Ortografia: menu del tasto destro ----
    def _misspelled_at(self, pos: int):
        """(inizio, fine) della parola sottolineata che contiene ``pos``, o None."""
        for s, e in self._highlighter.current_spans()[1]:
            if s <= pos <= e:
                return s, e
        return None

    def _on_text_menu(self, point) -> None:
        menu = self.text_edit.createStandardContextMenu(point)
        span = self._misspelled_at(self.text_edit.cursorForPosition(point).position())
        if span is not None:
            word = self.text_edit.toPlainText()[span[0]:span[1]]
            first = menu.actions()[0] if menu.actions() else None
            self._add_spelling_actions(menu, word, span, first)
            if first is not None:
                menu.insertSeparator(first)
        menu.exec(self.text_edit.mapToGlobal(point))
        menu.deleteLater()

    def _replace_word(self, span, word: str) -> None:
        """Sostituisce la parola sbagliata e conferma il testo (un passo di annullamento)."""
        cur = self.text_edit.textCursor()
        cur.setPosition(span[0])
        cur.setPosition(span[1], QTextCursor.KeepAnchor)
        cur.insertText(word)
        self._commit_text()

    # ---- Event handlers ----
    def _on_start_changed(self):
        if self._updating or self._current_row is None:
            return
        new_val = self.start_spin.value()
        self.start_committed.emit(self._current_row, float(new_val))

    def _on_end_changed(self):
        if self._updating or self._current_row is None:
            return
        new_val = self.end_spin.value()
        self.end_committed.emit(self._current_row, float(new_val))

    def _on_text_changed_live(self):
        """Aggiorna solo le stats live, il commit avviene con il bottone/shortcut."""
        if self._updating:
            return
        sub = self._model.subtitle_at(self._current_row) if (self._model and self._current_row is not None) else None
        duration = sub.duration if sub else 0.0
        text = self.text_edit.toPlainText()
        self._update_text_stats(text, duration)
        if sub is not None:
            self._follow_typed_words(text)

    def _follow_typed_words(self, text: str) -> None:
        """Parole da controllare e da riascoltare secondo il testo che si sta scrivendo (non
        ancora applicato): una parola già corretta non resta fra i pulsanti."""
        uncertain, wrong = self._highlighter.current_spans()
        words = list(dict.fromkeys(text[s:e] for s, e in wrong))
        if words != [b.text() for b in self.spelling_buttons]:
            self._set_spelling_words(words)
        self._listen_row.setVisible(bool(uncertain))
        self.issues_label.setVisible(
            not (self._issue_rows or words or uncertain))

    def has_uncommitted_text(self) -> bool:
        """True se il campo testo contiene modifiche non ancora confermate."""
        if self._model is None or self._current_row is None:
            return False
        sub = self._model.subtitle_at(self._current_row)
        return sub is not None and self.text_edit.toPlainText().strip() != sub.text

    def _commit_text(self):
        if self._current_row is None or not self.has_uncommitted_text():
            return
        new_text = self.text_edit.toPlainText().strip()
        self.text_committed.emit(self._current_row, new_text)

    def eventFilter(self, obj, event):
        if obj is self.text_edit and event.type() == QEvent.FocusOut:
            self._commit_text()
        return super().eventFilter(obj, event)

    def _on_shift_button(self, _checked: bool = False) -> None:
        b = self.sender()
        if b is not None:
            self._shift_both(float(b.property("shiftDelta")))

    def _shift_both(self, delta: float):
        if self._current_row is None or self._model is None:
            return
        sub = self._model.subtitle_at(self._current_row)
        if sub is None:
            return
        # Emette un segnale atomico: EditorPanel lo gestisce con un macro undo
        self.shift_requested.emit(self._current_row, delta)

    def keyPressEvent(self, e):
        # Cmd/Ctrl + Enter = commit testo
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and (e.modifiers() & (Qt.ControlModifier | Qt.MetaModifier)):
            self._commit_text()
            return
        super().keyPressEvent(e)
