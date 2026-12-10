"""
qt_language.py — Testi standard di Qt in italiano.

Qt scrive da sé alcuni testi: i pulsanti Sì / No delle domande (QMessageBox.Yes | No) e il
menu del clic destro nei campi di testo (Annulla, Taglia, Incolla…). Senza le sue traduzioni
restano in inglese in un'app tutta in italiano.
"""

from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QTranslator

logger = logging.getLogger(__name__)


def install_qt_translations(app: QCoreApplication) -> Optional[QTranslator]:
    """Carica ``qtbase_it`` dalla cartella delle traduzioni di Qt (nell'app compilata la
    include PyInstaller). None se il file manca: i testi restano in inglese.

    Il traduttore è figlio dell'app: se Python lo liberasse, Qt tornerebbe all'inglese.
    """
    translator = QTranslator(app)
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if not translator.load("qtbase_it", folder):
        logger.warning("Traduzioni italiane di Qt non trovate in %s", folder)
        return None
    QCoreApplication.installTranslator(translator)
    return translator
