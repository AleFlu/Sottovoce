"""
test_name_extraction.py — Nomi propri per il glossario ("Cerca nomi"): titolo dal nome del
file, sezioni della trama e del cast, estrazione senza modello, dizionari delle lingue.
"""

from __future__ import annotations

import pytest

from core.name_extraction import (MAX_NAMES, extract_names, known_words, story_text,
                                  title_from_filename)


@pytest.mark.parametrize("path,title", [
    ("/x/Dune.Part.Two.2024.1080p.WEB-DL.ITA.ENG.mkv", "Dune Part Two"),
    ("il_padrino (1972) [BDRip].mp4", "il padrino"),
    ("Oppenheimer.2023.2160p.x265.HDR.mkv", "Oppenheimer"),
    ("intervista.mp4", "intervista"),
    ("", ""),
    # nomi delle fotocamere e dei telefoni: nessun titolo
    ("VID_20240501_1234.mp4", ""),
    ("IMG_1234.MOV", ""),
    ("PXL_20240501_123456789.mp4", ""),
    ("DSC00042.MP4", ""),
    ("Registrazione schermo 2024-05-01 alle 10.30.00.mov", "Registrazione schermo"),
    # un anno che è il titolo, o un numero dentro il titolo
    ("2001.A.Space.Odyssey.1968.mkv", "2001 A Space Odyssey"),
    ("1917.2019.mkv", "1917"),
    ("Blade Runner 2049 (2017).mkv", "Blade Runner 2049"),
    ("The.Office.S03E04.720p.mkv", "The Office"),
])
def test_title_from_filename(path, title):
    assert title_from_filename(path) == title


PLOT = ("== Trama ==\nPaul Atreides arriva su Arrakis con la madre Jessica. "
        "Su Arrakis i Fremen chiamano Paul con il nome Usul. Il giovane Paul impara "
        "dai Fremen. L'Imperatore teme Paul.\n"
        "== Produzione ==\nLa Warner Bros produce il film a Budapest.\n")


def test_story_text_keeps_story_sections_only():
    t = story_text(PLOT)
    assert "Arrakis" in t and "Warner" not in t


def test_story_text_without_known_sections_is_whole_text():
    assert story_text("Solo testo senza sezioni.") == "Solo testo senza sezioni."


def test_extract_names_frequency_and_phrases():
    names = extract_names(story_text(PLOT),
                          known=lambda w: w.lower() in {"imperatore", "il", "su", "l"})
    assert names[:3] == ["Paul Atreides", "Arrakis", "Fremen"]
    assert "Usul" in names and "Jessica" in names
    assert "Paul" not in names            # confluito in "Paul Atreides"
    assert "Imperatore" not in names      # parola del dizionario
    assert "Su" not in names and "Il" not in names   # inizio frase


def test_extract_names_cast_line_keeps_character_not_actor():
    text = "== Cast ==\nTimothée Chalamet as Paul Atreides\nZendaya: Chani\n"
    names = extract_names(story_text(text))
    assert "Paul Atreides" in names and "Chani" in names
    assert not any("Chalamet" in n or "Zendaya" in n for n in names)


def test_extract_names_skips_acronyms_and_single_letters():
    assert extract_names("Lo dice la NASA e poi A parla con Leto.") == ["Leto"]


def test_extract_names_keeps_inner_apostrophes_and_hyphens():
    names = extract_names("Lo chiamano Muad'Dib e poi arriva Shai-Hulud.")
    assert names == ["Muad'Dib", "Shai-Hulud"]


def test_extract_names_limit():
    text = " ".join(f"e poi Nome{chr(65 + i % 26)}{chr(97 + i // 26)}" for i in range(60))
    assert len(extract_names(text)) == MAX_NAMES


def test_extract_names_no_capitals_is_empty():
    assert extract_names("ポールはアラキスに行く。") == []


def test_known_words_missing_dictionary_is_none():
    assert known_words("ja") is None
    en = known_words("en")
    assert en is not None and en("emperor") and not en("atreides")


# ── Termini del mondo del film, non solo nomi di persona (Sith, Jedi, Arrakis) ──

EN_KNOWN = {"lord", "master", "count", "the", "a", "jedi"}


def _en(word):
    return word.lower() in EN_KNOWN


def test_terms_are_split_from_titles_and_names():
    text = ("The Sith Lord Count Dooku fights. Then Jedi Master Obi-Wan Kenobi arrives. "
            "Later the Sith attack and Kenobi runs.")
    names = extract_names(text, known=lambda w: w.lower() in {"lord", "master", "count",
                                                              "the", "then", "later"})
    assert "Sith" in names and "Jedi" in names
    assert "Obi-Wan Kenobi" in names and "Dooku" in names
    assert not any(n.startswith(("Sith ", "Jedi ")) for n in names)


def test_italian_title_word_does_not_hide_the_term():
    text = "Arrivano i Cavalieri Jedi. Luke parla con i Cavalieri Jedi e poi con Yoda."
    names = extract_names(text, known=lambda w: w.lower() in {"cavalieri", "arrivano"})
    assert names[0] == "Jedi" and "Cavalieri Jedi" not in names


def test_italian_cast_line_with_interpretato_da_drops_the_actor():
    text = ("== Personaggi ==\n"
            "Luke Skywalker, interpretato da Mark Hamill: Un giovane adulto cresciuto dagli "
            "zii su Tatooine, che sogna qualcosa di più della sua vita attuale.\n"
            "Governatore Tarkin, interpretato da Peter Cushing: Il comandante della Morte Nera.\n")
    names = extract_names(story_text(text), known=lambda w: w.lower() in {"governatore", "un", "il"})
    assert "Luke Skywalker" in names and "Tatooine" in names and "Tarkin" in names
    assert not any("Hamill" in n or "Cushing" in n for n in names)


def test_long_english_cast_line_drops_the_actor():
    text = ("== Cast ==\n"
            "Ewan McGregor as Obi-Wan Kenobi, a Jedi Master, general of the Galactic Republic "
            "and Anakin's best friend and mentor, who leads the clone army in the Outer Rim "
            "sieges.\n")
    names = extract_names(story_text(text), known=_en)
    assert "Obi-Wan Kenobi" in names
    assert not any("McGregor" in n for n in names)


def test_english_possessive_is_the_name():
    names = extract_names("He saved Anakin's life, and later Anakin fell.", known=_en)
    assert names == ["Anakin"]


def test_story_text_skips_the_introduction_when_there_is_a_plot():
    text = ("Il film ha un cast corale che include Timothée Chalamet e Zendaya.\n"
            "== Trama ==\nPaul arriva su Arrakis.\n")
    t = story_text(text)
    assert "Arrakis" in t and "Chalamet" not in t


def test_term_before_a_known_name_is_split_off():
    text = ("Il maestro Jedi Obi-Wan Kenobi arriva. Poi Obi-Wan Kenobi parla con Yoda e i "
            "Jedi. Obi-Wan Kenobi scappa.")
    names = extract_names(text, known=lambda w: w.lower() in {"il", "maestro", "poi", "arriva"})
    assert "Jedi" in names and "Obi-Wan Kenobi" in names
    assert "Jedi Obi-Wan Kenobi" not in names


def test_frequent_term_before_a_name_seen_once_is_split_off():
    """Wikipedia italiana di Dune - Parte due: "bene" è nel dizionario, quindi resta
    "Gesserit", attaccato una volta sola a "Margot Fenring": usciva "Gesserit Margot
    Fenring" come un nome solo."""
    text = ("Le Bene Gesserit guidano i Fremen. Paul usa le abilità Bene Gesserit. "
            "Su Giedi arriva la Bene Gesserit Margot Fenring, che mette alla prova Feyd. "
            "Le profezie Bene Gesserit convertono i Fremen.")
    known = {"le", "bene", "guidano", "paul", "usa", "su", "giedi", "arriva", "la", "che",
             "mette", "alla", "prova", "profezie", "convertono", "i"}
    names = extract_names(text, known=lambda w: w.lower() in known)
    assert "Margot Fenring" in names
    assert "Gesserit Margot Fenring" not in names


def test_full_name_is_not_cut_after_a_frequent_first_name():
    """Il nome resta intero se dopo il taglio resterebbe una parola sola."""
    text = "Paul parte. Poi Paul combatte. Arriva Paul Atreides. Ecco Paul e Chani."
    names = extract_names(text, known=lambda w: w.lower() in {"parte", "poi", "combatte",
                                                               "arriva", "ecco"})
    assert "Paul Atreides" in names
