"""Taglio all'esportazione: solo il pezzo di video fra ``start`` e ``end``.

Il progetto resta intero (trascrizione e ``.v2srt``); ogni esportazione (file di
sottotitoli e video) prende i sottotitoli tagliati e spostati in modo che il pezzo inizi a 0.
"""
from __future__ import annotations

from dataclasses import replace
from typing import List, Optional, Sequence, Tuple

from core.subtitle_model import Subtitle, WordTiming
from core.timing_edit import MIN_DURATION_S

# Distanza minima fra inizio e fine del taglio (secondi)
MIN_LENGTH_S = 0.5


def is_trimmed(start: float, end: Optional[float]) -> bool:
    """True se il taglio toglie qualcosa (inizio dopo 0 o una fine data)."""
    return start > 0 or end is not None


def _cut_words(words: Sequence[WordTiming], start: float,
               end: float) -> Tuple[WordTiming, ...]:
    out = []
    for a, b, text in words:
        a, b = max(a, start), min(b, end)
        if b > a or (b == a and start <= a <= end):
            out.append((round(a - start, 3), round(b - start, 3), text))
    return tuple(out)


def trim_subtitles(subs: Sequence[Subtitle], start: float,
                   end: Optional[float]) -> List[Subtitle]:
    """Copie dei sottotitoli dentro ``start``–``end`` (``end`` None = fino alla fine), con
    tempi e parole tagliati ai bordi e spostati di −``start``. Un sottotitolo che dopo il
    taglio resta più corto di ``MIN_DURATION_S`` si toglie. Senza taglio: la stessa lista."""
    if not is_trimmed(start, end):
        return list(subs)
    stop = float("inf") if end is None else end
    out: List[Subtitle] = []
    for sub in subs:
        a, b = max(sub.start, start), min(sub.end, stop)
        if b - a < MIN_DURATION_S:
            continue
        out.append(replace(
            sub, start=round(a - start, 3), end=round(b - start, 3),
            words=_cut_words(sub.words, start, stop),
            source_words=_cut_words(sub.source_words, start, stop)))
    return out
