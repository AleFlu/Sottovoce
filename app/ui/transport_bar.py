"""
transport_bar.py — Barra di controllo del player audio/video.

Contiene:
  - Pulsanti play/pausa e stop (icone di ui.icons)
  - Timecode corrente / totale
  - Slider di posizione (click = salto alla posizione cliccata, trascinamento, tastiera)
  - Slider volume
  - Selettore velocità con pulsanti − / + (scala RATE_STEPS, sincronizzata anche con J/K/L)
  - Toggle "loop sul sottotitolo selezionato" (gestito da SubtitleTimeline.set_loop)

Si interfaccia con AudioPlayer tramite metodi diretti e ricevendo i suoi segnali.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QLayout, QSlider, QStyle, QStyleOptionSlider,
    QComboBox, QToolButton, QFrame, QSizePolicy
)

from core.audio_player import AudioPlayer
from ui import icons, theme
from ui.widgets import PROP_ARROWS_SEEK
import platform_support

# Altezza della barra (mockup)
_BAR_HEIGHT = 46
# Suggerimento dei tasti di scorrimento (riposo)
_JKL_IDLE = "J K L"

# Scala delle velocità: la combo e i tasti J/L (in riproduzione) la percorrono a passi
RATE_STEPS = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)


def step_rate(rate: float, direction: int) -> float:
    """Velocità successiva (+1) o precedente (−1) nella scala RATE_STEPS."""
    if direction > 0:
        higher = [r for r in RATE_STEPS if r > rate + 1e-6]
        return higher[0] if higher else RATE_STEPS[-1]
    lower = [r for r in RATE_STEPS if r < rate - 1e-6]
    return lower[-1] if lower else RATE_STEPS[0]


def _rate_label(rate: float) -> str:
    return f"{rate:g}×"


def _ms_to_label(ms: int) -> str:
    """Formatta i millisecondi come HH:MM:SS.mmm (standard NLE)."""
    total_ms = max(0, ms)
    mmm = total_ms % 1000
    total_s = total_ms // 1000
    secs = total_s % 60
    total_m = total_s // 60
    mins = total_m % 60
    hrs = total_m // 60
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}.{mmm:03d}"
    return f"{mins:02d}:{secs:02d}.{mmm:03d}"


def _ms_to_full_label(ms: int) -> str:
    """Formatta i millisecondi come HH:MM:SS.mmm (sempre con le ore, come nel mockup)."""
    total_ms = max(0, ms)
    total_s = total_ms // 1000
    return (f"{total_s // 3600:02d}:{(total_s // 60) % 60:02d}:{total_s % 60:02d}"
            f".{total_ms % 1000:03d}")


# Maniglie del taglio: presa larga verso l'interno, distanza per afferrarle, pezzo minimo
_GRIP_W = 8
_GRIP_H = 14
_GRAB_PX = 9
_MIN_TRIM_MS = 500


class _SeekSlider(QSlider):
    """Slider che salta direttamente alla posizione cliccata (non a passi di pagina), con
    le due maniglie del taglio all'esportazione: di partenza ai due estremi (tutto il
    video); trascinate scelgono il pezzo da tenere, fuori dal quale la barra è scura.

    Segnali: ``trim_moved(ms)`` durante il trascinamento di una maniglia,
    ``trim_released(inizio_ms, fine_ms o None)`` al rilascio (None = fino alla fine)."""

    trim_moved = Signal(int)
    trim_released = Signal(int, object)

    def __init__(self, *args):
        super().__init__(*args)
        self._duration_ms = 0
        self._trim_start = 0
        self._trim_end: int | None = None
        self._grabbed: str = ""          # "start" | "end" durante il trascinamento
        self.setMouseTracking(True)

    # ── Taglio ────────────────────────────────────────────────────────────────

    def set_duration(self, ms: int) -> None:
        self._duration_ms = max(0, int(ms))
        self.update()

    def set_trim(self, start_ms: int, end_ms: int | None) -> None:
        self._trim_start = max(0, int(start_ms))
        self._trim_end = None if end_ms is None else int(end_ms)
        self.update()

    def trim(self) -> tuple:
        return (self._trim_start, self._trim_end)

    def _end_ms(self) -> int:
        return self._duration_ms if self._trim_end is None else self._trim_end

    def _span(self) -> tuple:
        """(x iniziale, larghezza utile) del binario, come il marcatore della posizione."""
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        groove = self.style().subControlRect(QStyle.CC_Slider, opt, QStyle.SC_SliderGroove, self)
        handle = self.style().subControlRect(QStyle.CC_Slider, opt, QStyle.SC_SliderHandle, self)
        return groove.x() + handle.width() / 2, max(1, groove.width() - handle.width())

    def x_for_ms(self, ms: float) -> float:
        x0, span = self._span()
        if self._duration_ms <= 0:
            return x0
        return x0 + span * min(1.0, max(0.0, ms / self._duration_ms))

    def ms_for_x(self, x: float) -> int:
        x0, span = self._span()
        return round(min(1.0, max(0.0, (x - x0) / span)) * self._duration_ms)

    def _handle_at(self, x: float) -> str:
        """La maniglia sotto ``x`` ("start", "end" o "")."""
        if self._duration_ms <= 0 or not self.isEnabled():
            return ""
        xs, xe = self.x_for_ms(self._trim_start), self.x_for_ms(self._end_ms())
        # la presa sta verso l'interno: [ per l'inizio, ] per la fine
        near_s = xs - _GRAB_PX <= x <= xs + _GRIP_W + _GRAB_PX / 2
        near_e = xe - _GRIP_W - _GRAB_PX / 2 <= x <= xe + _GRAB_PX
        if near_s and near_e:
            return "start" if x <= (xs + xe) / 2 else "end"
        return "start" if near_s else "end" if near_e else ""

    def _move_grabbed(self, x: float) -> None:
        ms = self.ms_for_x(x)
        if self._grabbed == "start":
            limit = self._end_ms() - _MIN_TRIM_MS
            self._trim_start = max(0, min(ms, limit))
            shown = self._trim_start
        else:
            limit = self._trim_start + _MIN_TRIM_MS
            end = min(self._duration_ms, max(ms, limit))
            self._trim_end = None if end >= self._duration_ms else end
            shown = self._end_ms()
        self.update()
        self.trim_moved.emit(shown)

    # ── Mouse ─────────────────────────────────────────────────────────────────

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            grabbed = self._handle_at(event.position().x())
            if grabbed:
                self._grabbed = grabbed
                self._move_grabbed(event.position().x())
                event.accept()
                return
        if event.button() == Qt.LeftButton and self.maximum() > self.minimum():
            opt = QStyleOptionSlider()
            self.initStyleOption(opt)
            handle = self.style().subControlRect(
                QStyle.CC_Slider, opt, QStyle.SC_SliderHandle, self
            )
            if not handle.contains(event.position().toPoint()):
                groove = self.style().subControlRect(
                    QStyle.CC_Slider, opt, QStyle.SC_SliderGroove, self
                )
                span = max(1, groove.width() - handle.width())
                x = int(event.position().x()) - groove.x() - handle.width() // 2
                value = QStyle.sliderValueFromPosition(
                    self.minimum(), self.maximum(), x, span, opt.upsideDown
                )
                self.setValue(value)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._grabbed:
            self._move_grabbed(event.position().x())
            event.accept()
            return
        if not event.buttons():
            near = self._handle_at(event.position().x())
            self.setCursor(Qt.SizeHorCursor if near else Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._grabbed and event.button() == Qt.LeftButton:
            self._move_grabbed(event.position().x())
            self._grabbed = ""
            self.trim_released.emit(self._trim_start, self._trim_end)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # ── Disegno ───────────────────────────────────────────────────────────────

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._duration_ms <= 0:
            return
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing, True)
            h = self.height()
            xs, xe = self.x_for_ms(self._trim_start), self.x_for_ms(self._end_ms())
            x0, span = self._span()
            shade = theme.qcolor("panel")
            shade.setAlpha(190)
            if xs > x0:
                p.fillRect(QRectF(0, 0, xs, h), shade)
            if xe < x0 + span:
                p.fillRect(QRectF(xe, 0, self.width() - xe, h), shade)
            color = theme.qcolor("acc" if self.isEnabled() else "faint")
            top = (h - _GRIP_H) / 2
            for x, inward in ((xs, 1), (xe, -1)):
                p.fillRect(QRectF(x - 1, 0, 2, h), color)
                grip = QRectF(x if inward > 0 else x - _GRIP_W, top, _GRIP_W, _GRIP_H)
                p.setPen(Qt.NoPen)
                p.setBrush(color)
                p.drawRoundedRect(grip, 2, 2)
        finally:
            p.end()


class TransportBar(QWidget):
    """
    Widget barra trasporto (46 px, su `panel`): si aggancia ad un AudioPlayer
    esistente tramite `bind_player(player)`.

    Segnali:
        loop_toggled(bool)      — l'utente ha attivato/disattivato il loop
    """

    loop_toggled = Signal(bool)
    fullscreen_requested = Signal()
    tall_timeline_toggled = Signal(bool)   # timeline grande per regolare i tempi
    # taglio all'esportazione scelto con le maniglie: (inizio s, fine s o None = fino alla fine)
    trim_changed = Signal(float, object)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("transportBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self._player: AudioPlayer | None = None
        self._duration_ms: int = 0
        self._dragging_seek: bool = False   # l'utente sta trascinando lo slider
        self._syncing: bool = False         # aggiornamento programmatico dello slider

        self._jkl_timer = QTimer(self)
        self._jkl_timer.setSingleShot(True)
        self._jkl_timer.setInterval(600)
        self._jkl_timer.timeout.connect(self._jkl_reset)

        self._build_ui()
        self._apply_palette()
        # Metodo bound (non lambda): si auto-disconnette quando il widget viene distrutto
        theme.MANAGER.theme_changed.connect(self._apply_palette)

    # ----------------------------------------------------------------
    # Costruzione UI
    # ----------------------------------------------------------------

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(6)
        layout.setSizeConstraint(QLayout.SetNoConstraint)

        # --- Play / Pausa (primario, quadrato 36x28) ---
        self.btn_play = QToolButton()
        self.btn_play.setObjectName("transportPlay")
        self._play_icon = icons.bind_icon(self.btn_play, "play", "acc_ink")
        self.btn_play.setToolTip("Riproduci  (Spazio)")
        self.btn_play.setAccessibleName("Riproduci")
        self.btn_play.setFixedSize(36, 28)
        self.btn_play.clicked.connect(self._on_play_clicked)
        layout.addWidget(self.btn_play)

        # --- Stop (secondario, 32x28) ---
        self.btn_stop = QToolButton()
        self.btn_stop.setObjectName("transportStop")
        icons.bind_icon(self.btn_stop, "stop", "text")
        self.btn_stop.setToolTip("Ferma")
        self.btn_stop.setAccessibleName("Ferma")
        self.btn_stop.setFixedSize(32, 28)
        self.btn_stop.clicked.connect(self._on_stop_clicked)
        layout.addWidget(self.btn_stop)

        layout.addSpacing(10)

        # --- Timecode corrente (grande, mono) + durata ---
        mono = QFont(platform_support.mono_font_family())
        mono.setPixelSize(20)
        mono.setWeight(QFont.Medium)
        tc_w = QFontMetrics(mono).horizontalAdvance("00:00:00.000") + 4
        self.label_pos = QLabel(_ms_to_full_label(0))
        self.label_pos.setObjectName("timecode")
        self.label_pos.setFont(mono)
        self.label_pos.setMinimumWidth(tc_w)
        self.label_pos.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.label_pos.setAccessibleName("Posizione corrente")
        layout.addWidget(self.label_pos)

        self.label_dur = QLabel("/ " + _ms_to_full_label(0))
        self.label_dur.setObjectName("timecodeTotal")
        self.label_dur.setAccessibleName("Durata totale")
        layout.addWidget(self.label_dur)

        # --- Slider seek (linea da 2 px + marcatore 2x14) ---
        self.seek_slider = _SeekSlider(Qt.Horizontal)
        self.seek_slider.setRange(0, 1000)
        self.seek_slider.setValue(0)
        self.seek_slider.setSingleStep(5)
        self.seek_slider.setPageStep(50)
        self.seek_slider.setFixedHeight(20)
        self.seek_slider.setToolTip(
            "Posizione: clicca o trascina per spostarti  ·  ←/→ ±1 s")
        self.seek_slider.setAccessibleName("Posizione di riproduzione")
        self.seek_slider.setAccessibleDescription(
            "Clic o trascinamento per spostarti. Frecce sinistra/destra: ±1 secondo; "
            "Pagina su/giù: ±5%; Home/Fine: inizio/fine.")
        # ←/→ sono il seek ±1 s dell'editor (stesso passo ovunque), non il passo dello slider
        self.seek_slider.setProperty(PROP_ARROWS_SEEK, True)
        self.seek_slider.setFocusPolicy(Qt.StrongFocus)
        self.seek_slider.setObjectName("seekSlider")
        self.seek_slider.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.seek_slider.sliderPressed.connect(self._on_seek_pressed)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        # click sul binario e tastiera: valueChanged fuori da un trascinamento
        self.seek_slider.valueChanged.connect(self._on_seek_value_changed)
        self.seek_slider.trim_moved.connect(self._on_trim_moved)
        self.seek_slider.trim_released.connect(self._on_trim_released)
        layout.addSpacing(10)
        layout.addWidget(self.seek_slider, 1)
        layout.addSpacing(10)

        # --- Volume: icona (nome accessibile al posto della scritta "Vol") + slider 84 px ---
        self._lbl_vol = QLabel()
        self._lbl_vol.setFixedSize(16, 16)
        self._lbl_vol.setToolTip("Volume")
        self._lbl_vol.setAccessibleName("Volume")
        layout.addWidget(self._lbl_vol)

        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setObjectName("volumeSlider")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.setFixedSize(84, 20)
        self.volume_slider.setToolTip("Volume")
        self.volume_slider.setAccessibleName("Volume")
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        layout.addWidget(self.volume_slider)

        layout.addWidget(_make_separator())

        # --- Velocità ---
        self.rate_combo = QComboBox()
        self.rate_combo.setObjectName("rateCombo")
        for value in RATE_STEPS:
            self.rate_combo.addItem(_rate_label(value), value)
        self.rate_combo.setCurrentIndex(RATE_STEPS.index(1.0))
        self.rate_combo.setToolTip("Velocità di riproduzione")
        self.rate_combo.setAccessibleName("Velocità di riproduzione")
        self.rate_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.rate_combo.currentIndexChanged.connect(self._on_rate_changed)
        # pulsanti − / + ai lati della combo: un passo della scala per clic
        self.btn_slower = self._rate_button("transportSlower", "minus", "Più lento", -1)
        self.btn_faster = self._rate_button("transportFaster", "plus", "Più veloce", +1)
        layout.addWidget(self.btn_slower)
        layout.addWidget(self.rate_combo)
        layout.addWidget(self.btn_faster)

        # --- Toggle loop ---
        self.btn_loop = QToolButton()
        self.btn_loop.setObjectName("transportLoop")
        self._loop_icon = icons.bind_icon(self.btn_loop, "loop", "dim")
        self.btn_loop.setToolTip("Ripeti il sottotitolo selezionato")
        self.btn_loop.setAccessibleName("Ripeti il sottotitolo selezionato")
        self.btn_loop.setCheckable(True)
        self.btn_loop.setFixedSize(32, 28)
        self.btn_loop.toggled.connect(self.loop_toggled)
        self.btn_loop.toggled.connect(self._on_loop_toggled)
        layout.addWidget(self.btn_loop)

        # --- Schermo intero (video con sottotitoli) ---
        self.btn_fullscreen = QToolButton()
        self.btn_fullscreen.setObjectName("transportFullscreen")
        self._fs_icon = icons.bind_icon(self.btn_fullscreen, "fullscreen", "dim")
        self.btn_fullscreen.setToolTip("Video a schermo intero con i sottotitoli (Esc per uscire)")
        self.btn_fullscreen.setAccessibleName("Video a schermo intero")
        self.btn_fullscreen.setFixedSize(32, 28)
        self.btn_fullscreen.setEnabled(False)
        self.btn_fullscreen.clicked.connect(self.fullscreen_requested)
        layout.addWidget(self.btn_fullscreen)

        # --- Timeline grande (monitor sopra, forma d'onda a tutta larghezza) ---
        self.btn_tall = QToolButton()
        self.btn_tall.setObjectName("transportTall")
        self._tall_icon = icons.bind_icon(self.btn_tall, "timeline", "dim")
        tip = ("Timeline grande: forma d'onda a tutta larghezza per regolare i tempi "
               f"({platform_support.shortcut_label('Ctrl+Shift+E')})")
        self.btn_tall.setToolTip(tip)
        self.btn_tall.setAccessibleName("Timeline grande")
        self.btn_tall.setCheckable(True)
        self.btn_tall.setFixedSize(32, 28)
        self.btn_tall.toggled.connect(self.tall_timeline_toggled)
        self.btn_tall.toggled.connect(self._on_tall_toggled)
        layout.addWidget(self.btn_tall)

        # --- Indicatore JKL ---
        self._jkl_lbl = QLabel(_JKL_IDLE)
        self._jkl_lbl.setObjectName("jklIndicator")
        self._jkl_lbl.setToolTip(
            "J: indietro di 2 s (in riproduzione: più lento)\n"
            "K: pausa e velocità 1×\n"
            "L: riproduci (in riproduzione: più veloce)"
        )
        layout.addSpacing(6)
        layout.addWidget(self._jkl_lbl)

        # dopo il layout: il layout imposterebbe da sé l'altezza minima del widget
        self.setFixedHeight(_BAR_HEIGHT)

        # Stato iniziale disabilitato (nessun file caricato)
        self._set_enabled(False)

    def _rate_button(self, name: str, icon: str, label: str, direction: int) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName(name)
        icons.bind_icon(btn, icon, "dim")   # il legame è figlio del pulsante
        btn.setToolTip(f"{label} (in riproduzione anche {'L' if direction > 0 else 'J'})")
        btn.setAccessibleName(label)
        btn.setFixedSize(26, 28)
        btn.clicked.connect(lambda: self._step_rate(direction))
        return btn

    def _step_rate(self, direction: int) -> None:
        """Sposta la velocità di un passo: la combo segue (e imposta il player)."""
        current = self.rate_combo.currentData() or 1.0
        idx = self.rate_combo.findData(step_rate(float(current), direction))
        if idx >= 0:
            self.rate_combo.setCurrentIndex(idx)

    def focus_chain(self) -> list:
        """Controlli nell'ordine di Tab (sinistra → destra)."""
        return [self.btn_play, self.btn_stop, self.seek_slider, self.volume_slider,
                self.btn_slower, self.rate_combo, self.btn_faster, self.btn_loop,
                self.btn_fullscreen, self.btn_tall]

    # ----------------------------------------------------------------
    # Tema
    # ----------------------------------------------------------------

    def _apply_palette(self, _name=None):
        c = theme.c
        self.setStyleSheet(
            f"QWidget#transportBar {{ background: {c('panel')};"
            f" border-bottom: 1px solid {c('line')}; }}"
            "QWidget#transportBar QLabel { background: transparent; border: none; }"
            "QWidget#transportBar QSlider { background: transparent; border: none; }"
            f"QFrame#transportSep {{ background: {c('line')}; border: none; }}"
            # slider di posizione: linea da 2 px, parte suonata in accento, marcatore 2x14
            "QSlider#seekSlider::groove:horizontal {"
            f" height: 2px; background: {c('line')}; border: none; border-radius: 0; }}"
            "QSlider#seekSlider::sub-page:horizontal {"
            f" background: {c('acc')}; height: 2px; border-radius: 0; }}"
            "QSlider#seekSlider::add-page:horizontal {"
            f" background: {c('line')}; height: 2px; border-radius: 0; }}"
            "QSlider#seekSlider::handle:horizontal {"
            f" background: {c('acc')}; width: 2px; height: 14px; margin: -6px 0; border-radius: 0; }}"
            "QSlider#seekSlider::handle:horizontal:disabled { background: " + c('faint') + "; }"
            # volume: linea da 2 px, livello in `dim`, marcatore 2x12 in `text`
            "QSlider#volumeSlider::groove:horizontal {"
            f" height: 2px; background: {c('line')}; border: none; border-radius: 0; }}"
            "QSlider#volumeSlider::sub-page:horizontal {"
            f" background: {c('dim')}; height: 2px; border-radius: 0; }}"
            "QSlider#volumeSlider::add-page:horizontal {"
            f" background: {c('line')}; height: 2px; border-radius: 0; }}"
            "QSlider#volumeSlider::handle:horizontal {"
            f" background: {c('text')}; width: 2px; height: 12px; margin: -5px 0; border-radius: 0; }}"
            # play primario, stop e loop
            f"QToolButton#transportPlay {{ background: {c('acc_fill')}; color: {c('acc_ink')};"
            " border: 1px solid transparent; border-radius: 4px; padding: 0; }"
            f"QToolButton#transportPlay:hover {{ background: {c('acc_fill_h')}; }}"
            f"QToolButton#transportPlay:disabled {{ background: {c('raise')}; }}"
            f"QToolButton#transportStop {{ background: transparent; border: 1px solid {c('line')};"
            " border-radius: 4px; padding: 0; }"
            f"QToolButton#transportStop:hover {{ background: {c('raise')};"
            f" border-color: {c('line_2')}; }}"
            f"QToolButton#transportStop:disabled {{ border-color: {c('line')}; }}"
            "QToolButton#transportLoop { background: transparent; border: 1px solid transparent;"
            " border-radius: 4px; padding: 0; }"
            f"QToolButton#transportLoop:hover {{ background: {c('raise')}; }}"
            f"QToolButton#transportLoop:checked {{ background: {c('raise')};"
            f" border: 1px solid {c('acc')}; }}"
            + theme.focus_rule_on_accent("QToolButton#transportPlay", 4)
            + theme.focus_rule("QToolButton#transportStop", 4)
            + theme.focus_rule("QToolButton#transportLoop", 4)
            + "QToolButton#transportFullscreen { background: transparent;"
            " border: 1px solid transparent; border-radius: 4px; padding: 0; }"
            + f"QToolButton#transportFullscreen:hover {{ background: {c('raise')}; }}"
            + theme.focus_rule("QToolButton#transportFullscreen", 4)
            # timeline grande: come il loop (attiva = sfondo rialzato e bordo in accento)
            + "QToolButton#transportTall { background: transparent;"
            " border: 1px solid transparent; border-radius: 4px; padding: 0; }"
            + f"QToolButton#transportTall:hover {{ background: {c('raise')}; }}"
            + f"QToolButton#transportTall:checked {{ background: {c('raise')};"
            f" border: 1px solid {c('acc')}; }}"
            + theme.focus_rule("QToolButton#transportTall", 4)
            + "".join(
                f"QToolButton#{n} {{ background: transparent;"
                " border: 1px solid transparent; border-radius: 4px; padding: 0; }"
                f"QToolButton#{n}:hover {{ background: {c('raise')}; }}"
                + theme.focus_rule(f"QToolButton#{n}", 4)
                for n in ("transportSlower", "transportFaster"))
            # velocità: mono, bordo di 1 px
            + f"QComboBox#rateCombo {{ background: transparent; color: {c('text')};"
            f" border: 1px solid {c('line')}; border-radius: 4px; padding: 0 4px 0 9px;"
            f" min-height: 26px; font-family: {theme.FONT_MONO}; font-size: 13px; }}"
            f"QComboBox#rateCombo:hover {{ background: {c('raise')}; border-color: {c('line_2')}; }}"
            f"QComboBox#rateCombo:focus {{ border-color: {c('focus')}; }}"
            # anello di focus degli slider (lo stile della barra toglie quello globale)
            f"QWidget#transportBar QSlider:focus {{ border: 1px solid {c('focus')};"
            " border-radius: 3px; }"
        )
        self.label_pos.setStyleSheet(
            f"color: {c('text')}; letter-spacing: 0.2px; font-family: {theme.FONT_MONO};"
            " font-size: 20px; font-weight: 500; background: transparent;"
        )
        self.label_dur.setStyleSheet(
            f"font-family: {theme.FONT_MONO}; font-size: 12px; color: {c('dim')};"
            " background: transparent; padding-top: 3px; padding-left: 4px;"
        )
        self._lbl_vol.setPixmap(icons.pixmap("volume", theme.qcolor("dim"), 16))
        self._jkl_reset()

    # ----------------------------------------------------------------
    # Binding con AudioPlayer
    # ----------------------------------------------------------------

    def bind_player(self, player: AudioPlayer) -> None:
        """Aggancia questo widget a un'istanza AudioPlayer."""
        if self._player is not None:
            self._player.position_changed.disconnect(self._on_position_changed)
            self._player.duration_changed.disconnect(self._on_duration_changed)
            self._player.state_changed.disconnect(self._on_state_changed)
            self._player.source_ready.disconnect(self._on_source_ready)
            self._player.rate_changed.disconnect(self.sync_rate)

        self._player = player
        player.position_changed.connect(self._on_position_changed)
        player.duration_changed.connect(self._on_duration_changed)
        player.state_changed.connect(self._on_state_changed)
        player.source_ready.connect(self._on_source_ready)
        player.rate_changed.connect(self.sync_rate)

    # ----------------------------------------------------------------
    # Slot dal player
    # ----------------------------------------------------------------

    @Slot(int)
    def _on_position_changed(self, ms: int):
        if not self._dragging_seek:
            self.label_pos.setText(_ms_to_full_label(ms))
            if self._duration_ms > 0:
                self._syncing = True
                self.seek_slider.setValue(round(ms * 1000 / self._duration_ms))
                self._syncing = False

    @Slot(int)
    def _on_duration_changed(self, ms: int):
        self._duration_ms = ms
        self.seek_slider.set_duration(ms)
        self.label_dur.setText("/ " + _ms_to_full_label(ms))

    @Slot(str)
    def _on_state_changed(self, state: str):
        if state == "playing":
            self._play_icon.set_icon("pause")
            self.btn_play.setToolTip("Pausa  (Spazio)")
            self.btn_play.setAccessibleName("Pausa")
        else:
            self._play_icon.set_icon("play")
            self.btn_play.setToolTip("Riproduci  (Spazio)")
            self.btn_play.setAccessibleName("Riproduci")

    @Slot()
    def _on_source_ready(self):
        self._set_enabled(True)

    @Slot(float)
    def sync_rate(self, rate: float):
        """Allinea la combo alla velocità effettiva del player (anche da J/K/L)."""
        idx = self.rate_combo.findData(rate)
        if idx < 0:
            # velocità fuori scala: la mostra comunque, senza mentire all'utente
            self.rate_combo.addItem(_rate_label(rate), rate)
            idx = self.rate_combo.count() - 1
        if idx != self.rate_combo.currentIndex():
            self.rate_combo.blockSignals(True)
            self.rate_combo.setCurrentIndex(idx)
            self.rate_combo.blockSignals(False)

    # ----------------------------------------------------------------
    # Slot dai controlli
    # ----------------------------------------------------------------

    def _on_play_clicked(self):
        if self._player:
            self._player.toggle_play_pause()

    def _on_stop_clicked(self):
        if self._player:
            self._player.stop()

    def _value_to_ms(self, value: int) -> int:
        # arrotondato (non troncato): valore → ms → valore torna identico, lo slider
        # non "scivola" indietro di un passo a ogni seek da tastiera
        return round(value * self._duration_ms / 1000)

    def _on_seek_pressed(self):
        self._dragging_seek = True

    def _on_seek_moved(self, value: int):
        if self._duration_ms > 0:
            self.label_pos.setText(_ms_to_full_label(self._value_to_ms(value)))

    def _on_seek_released(self):
        self._dragging_seek = False
        if self._player and self._duration_ms > 0:
            self._player.seek(self._value_to_ms(self.seek_slider.value()))

    def _on_seek_value_changed(self, value: int):
        """Click sul binario o tasti freccia: seek immediato (il trascinamento seeka al rilascio)."""
        if self._syncing or self._dragging_seek or self.seek_slider.isSliderDown():
            return
        if self._player and self._duration_ms > 0:
            ms = self._value_to_ms(value)
            self.label_pos.setText(_ms_to_full_label(ms))
            self._player.seek(ms)

    def _on_volume_changed(self, value: int):
        if self._player:
            self._player.set_volume(value / 100.0)

    def _on_rate_changed(self, index: int):
        if self._player:
            rate = self.rate_combo.itemData(index)
            if rate:
                self._player.set_rate(float(rate))

    # ----------------------------------------------------------------
    # Helpers
    # ----------------------------------------------------------------

    def set_trim(self, start: float, end: float | None) -> None:
        """Mostra il taglio del progetto sulle maniglie (secondi; fine None = fino alla fine)."""
        self.seek_slider.set_trim(round(start * 1000), None if end is None else round(end * 1000))

    def _on_trim_moved(self, ms: int) -> None:
        # si vede il fotogramma dove si taglia
        if self._player:
            self._player.seek(ms)

    def _on_trim_released(self, start_ms: int, end_ms) -> None:
        self.trim_changed.emit(start_ms / 1000, None if end_ms is None else end_ms / 1000)

    def set_fullscreen_available(self, available: bool) -> None:
        """Il pulsante schermo intero è attivo solo con un video nel monitor."""
        self.btn_fullscreen.setEnabled(available)

    def _set_enabled(self, enabled: bool):
        for w in (self.btn_play, self.btn_stop, self.seek_slider, self.btn_loop,
                  self.btn_slower, self.btn_faster):
            w.setEnabled(enabled)

    def set_tall_checked(self, on: bool) -> None:
        """Allinea il pulsante alla modalità (cambiata dal menu o ripristinata)."""
        if self.btn_tall.isChecked() != on:
            self.btn_tall.blockSignals(True)
            self.btn_tall.setChecked(on)
            self.btn_tall.blockSignals(False)
            self._on_tall_toggled(on)

    def _on_tall_toggled(self, checked: bool) -> None:
        self._tall_icon.set_icon("timeline", "text" if checked else "dim")

    def _on_loop_toggled(self, checked: bool) -> None:
        """Il loop attivo si vede: icona piena di contrasto + sfondo rialzato e bordo."""
        self._loop_icon.set_icon("loop", "text" if checked else "dim")

    def set_jkl_key(self, key: str):
        """
        Evidenzia il tasto JKL attivo nell'indicatore.
        key: "J" | "K" | "L" | "" (nessuno)
        """
        key = key.upper()
        c = theme.c
        parts = []
        for k in ("J", "K", "L"):
            if k == key:
                parts.append(f'<span style="color:{c("text")};font-weight:600;">{k}</span>')
            else:
                parts.append(f'<span style="color:{c("label")};">{k}</span>')
        self._jkl_lbl.setTextFormat(Qt.RichText)
        self._jkl_lbl.setText(" ".join(parts))

        # Reset automatico dopo 600 ms (timer figlio: muore con la barra)
        if key:
            self._jkl_timer.start()

    def _jkl_reset(self):
        self._jkl_lbl.setTextFormat(Qt.PlainText)
        self._jkl_lbl.setText(_JKL_IDLE)
        self._jkl_lbl.setStyleSheet(
            f"font-family: {theme.FONT_MONO}; font-size: 11px;"
            f" color: {theme.c('label')}; background: transparent;"
        )


def _make_separator() -> QFrame:
    sep = QFrame()
    sep.setFrameShape(QFrame.NoFrame)
    sep.setFixedSize(1, 18)
    sep.setObjectName("transportSep")   # colore dal foglio di stile della barra (segue il tema)
    return sep
