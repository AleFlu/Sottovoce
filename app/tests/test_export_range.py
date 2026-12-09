"""Taglio all'esportazione: sottotitoli e parole dentro l'intervallo, spostati a 0."""
from __future__ import annotations

import pytest

from core.export_range import is_trimmed, trim_subtitles
from core.subtitle_model import Subtitle


def _sub(a, b, text="ciao", words=()):
    return Subtitle(a, b, text, words=tuple(words))


def test_inside_subtitles_are_shifted_to_the_new_start():
    out = trim_subtitles([_sub(15.0, 17.0)], 12.0, 60.0)
    assert [(s.start, s.end) for s in out] == [pytest.approx((3.0, 5.0))]


def test_outside_subtitles_are_dropped():
    subs = [_sub(1.0, 3.0, "prima"), _sub(20.0, 22.0, "dentro"), _sub(70.0, 72.0, "dopo")]
    assert [s.text for s in trim_subtitles(subs, 12.0, 60.0)] == ["dentro"]


def test_subtitles_across_the_edges_are_cut():
    subs = [_sub(10.0, 14.0, "inizio"), _sub(58.0, 63.0, "fine")]
    out = trim_subtitles(subs, 12.0, 60.0)
    assert [(s.start, s.end) for s in out] == [pytest.approx((0.0, 2.0)),
                                              pytest.approx((46.0, 48.0))]


def test_a_sliver_left_after_the_cut_is_dropped():
    out = trim_subtitles([_sub(10.0, 12.1, "quasi fuori")], 12.0, 60.0)
    assert out == []


def test_without_an_end_it_goes_to_the_end_of_the_video():
    out = trim_subtitles([_sub(500.0, 502.0)], 12.0, None)
    assert [(s.start, s.end) for s in out] == [pytest.approx((488.0, 490.0))]


def test_words_are_shifted_and_cut():
    words = [(10.0, 11.5, "uno"), (12.5, 13.0, "due"), (59.5, 61.0, "tre")]
    sub = _sub(10.0, 61.0, "uno due tre", words)
    (out,) = trim_subtitles([sub], 12.0, 60.0)
    # "uno" finisce prima del taglio; "tre" viene accorciata alla fine
    assert [w[2] for w in out.words] == ["due", "tre"]
    assert [w[:2] for w in out.words] == [pytest.approx((0.5, 1.0)), pytest.approx((47.5, 48.0))]


def test_the_originals_are_not_touched():
    sub = _sub(15.0, 17.0)
    trim_subtitles([sub], 12.0, 60.0)
    assert (sub.start, sub.end) == (15.0, 17.0)


def test_no_trim_returns_the_same_subtitles():
    subs = [_sub(15.0, 17.0)]
    assert trim_subtitles(subs, 0.0, None) == subs
    assert not is_trimmed(0.0, None) and is_trimmed(0.5, None) and is_trimmed(0.0, 10.0)


def test_trim_command_undo_and_redo():
    from core.undo_commands import TrimCommand
    seen = []
    cmd = TrimCommand(lambda r: seen.append(r), (0.0, None), (12.0, 60.0))
    cmd.redo()
    cmd.undo()
    assert seen == [(12.0, 60.0), (0.0, None)]
