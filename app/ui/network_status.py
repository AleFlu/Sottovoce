"""
network_status.py — C'è internet? Per il pulsante "Cerca nomi" del glossario.

Usa ``QNetworkInformation`` (backend di sistema su macOS e Windows): "Disconnected" e
"Local" (rete senza internet) sono offline, tutto il resto online. Senza backend lo stato
è sconosciuto e vale online: gli errori della ricerca restano comunque messaggi.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)

OFFLINE_HINT = "Serve internet: scrivi i nomi a mano"


class NetworkStatus(QObject):
    """Stato della rete. ``reachability`` (per i test) dice se si è online; None → Qt."""

    changed = Signal(bool)

    def __init__(self, reachability: Optional[Callable[[], Optional[bool]]] = None,
                 parent=None):
        super().__init__(parent)
        self._online = True
        if reachability is not None:
            value = reachability()
            self._online = True if value is None else bool(value)
            return
        self._watch_qt()

    def _watch_qt(self) -> None:
        try:
            from PySide6.QtNetwork import QNetworkInformation
            if not QNetworkInformation.loadBackendByFeatures(
                    QNetworkInformation.Feature.Reachability):
                logger.info("Stato della rete non disponibile: Cerca nomi sempre attivo")
                return
            info = QNetworkInformation.instance()
        except Exception as e:   # plugin mancante nell'app compilata, Qt senza QtNetwork
            logger.info("Stato della rete non disponibile (%s): Cerca nomi sempre attivo", e)
            return
        offline = (QNetworkInformation.Reachability.Disconnected,
                   QNetworkInformation.Reachability.Local)
        self._online = info.reachability() not in offline
        info.reachabilityChanged.connect(lambda r: self.set_online(r not in offline))

    def online(self) -> bool:
        return self._online

    def set_online(self, on: bool) -> None:
        on = bool(on)
        if on != self._online:
            self._online = on
            self.changed.emit(on)


_shared: Optional[NetworkStatus] = None


def shared() -> NetworkStatus:
    """Lo stato della rete dell'app (uno per processo)."""
    global _shared
    if _shared is None:
        _shared = NetworkStatus()
    return _shared
