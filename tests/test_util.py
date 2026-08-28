"""Parsing des dates et des durees : c'est ce qui rend la saisie rapide."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from prepa import util
from prepa.util import ErreurSaisie, parse_date, parse_duree, sans_accents, tableau

AUJOURDHUI = date(2026, 9, 15)


@pytest.fixture(autouse=True)
def date_figee(monkeypatch):
    monkeypatch.setattr(util, "aujourdhui", lambda: AUJOURDHUI)


@pytest.mark.parametrize(
    "saisie,attendu",
    [
        ("2026-09-15", date(2026, 9, 15)),
        ("2026-9-5", date(2026, 9, 5)),
        ("15/09", date(2026, 9, 15)),
        ("1/9", date(2026, 9, 1)),
        ("15/09/2025", date(2025, 9, 15)),
        ("15/09/25", date(2025, 9, 15)),
        ("hier", date(2026, 9, 14)),
        ("aujourdhui", AUJOURDHUI),
        ("aujourd'hui", AUJOURDHUI),
        ("AUJ", AUJOURDHUI),
        ("avant-hier", date(2026, 9, 13)),
        ("demain", date(2026, 9, 16)),
        (None, AUJOURDHUI),
        ("", AUJOURDHUI),
    ],
)
def test_parse_date(saisie, attendu):
    assert parse_date(saisie) == attendu


def test_jjmm_trop_dans_le_futur_bascule_sur_lannee_precedente():
    """Le carnet enregistre du passe : une date « JJ/MM » a venir bascule d'un an."""
    assert parse_date("15/09") == date(2026, 9, 15)           # aujourd'hui
    assert parse_date("01/06") == date(2026, 6, 1)            # passe recent
    assert parse_date("30/09") == date(2026, 9, 30)           # 15 jours : tolere
    assert parse_date("15/12") == date(2025, 12, 15)          # 3 mois : annee precedente


def test_jjmm_bascule(monkeypatch):
    monkeypatch.setattr(util, "aujourdhui", lambda: date(2027, 1, 10))
    assert parse_date("15/09") == date(2026, 9, 15)


@pytest.mark.parametrize("saisie", ["32/01", "2026-13-01", "n'importe quoi", "12-2026"])
def test_parse_date_invalide(saisie):
    with pytest.raises(ErreurSaisie):
        parse_date(saisie)


@pytest.mark.parametrize(
    "saisie,attendu",
    [
        ("30j", AUJOURDHUI - timedelta(days=30)),
        ("6s", AUJOURDHUI - timedelta(weeks=6)),
        ("3m", date(2026, 6, 15)),
        ("2a", date(2024, 9, 15)),
        ("annee", date(2025, 9, 15)),
        ("2026-01-01", date(2026, 1, 1)),
        ("tout", date.min),
        (None, date.min),
        ("", date.min),
    ],
)
def test_parse_duree(saisie, attendu):
    assert parse_duree(saisie) == attendu


def test_parse_duree_fin_de_mois(monkeypatch):
    monkeypatch.setattr(util, "aujourdhui", lambda: date(2026, 3, 31))
    assert parse_duree("1m") == date(2026, 2, 28)


def test_parse_duree_invalide():
    with pytest.raises(ErreurSaisie):
        parse_duree("bientot")


def test_sans_accents():
    assert sans_accents("Suites numériques élémentaires") == "Suites numeriques elementaires"
    assert sans_accents("Théorème") == "Theoreme"
    assert sans_accents("ascii") == "ascii"


def test_resoudre_prefixe():
    valeurs = ["calcul", "redaction", "methode", "cours", "etourderie"]
    assert util.resoudre_prefixe("calc", valeurs, "type") == "calcul"
    assert util.resoudre_prefixe("COURS", valeurs, "type") == "cours"
    with pytest.raises(ErreurSaisie, match="ambigue"):
        util.resoudre_prefixe("c", valeurs, "type")
    with pytest.raises(ErreurSaisie, match="inconnue"):
        util.resoudre_prefixe("zz", valeurs, "type")


def test_tableau_aligne_et_reste_grepable():
    sortie = tableau(["id", "chap", "description"], [[1, "m7", "signe oublie"], [12, "p3", "x"]], {0})
    lignes = sortie.splitlines()
    assert lignes[0].startswith("id")
    assert " 1  m7" in lignes[1]      # colonne numerique alignee a droite
    assert "|" not in sortie and "+" not in sortie   # pas de bordures
    assert all(not ligne.endswith(" ") for ligne in lignes)


# --- C6 : plus aucun message de la stdlib en anglais.

@pytest.mark.parametrize(
    "saisie,attendu",
    [
        ("32/13", "le mois doit aller de 1 a 12"),
        ("2026-13-01", "le mois doit aller de 1 a 12"),
        ("31/02", "ce mois-la compte 28 jours"),
        ("2027-02-30", "ce mois-la compte 28 jours"),
        ("31/04", "ce mois-la compte 30 jours"),
    ],
)
def test_message_de_date_en_francais(saisie, attendu):
    with pytest.raises(ErreurSaisie) as capture:
        parse_date(saisie)
    message = str(capture.value)
    assert attendu in message
    assert "must be" not in message and "invalid" not in message


def test_aucun_message_anglais_de_la_stdlib(monkeypatch):
    """Le detecteur : aucun message d'erreur de saisie ne doit contenir d'anglais."""
    anglais = ["must be", "invalid literal", "does not match", "out of range", "unconverted"]
    for saisie in ["32/13", "31/02", "n'importe quoi", "12-2026", "2026-02-30", "0/0"]:
        try:
            parse_date(saisie)
        except ErreurSaisie as exc:
            assert not any(motif in str(exc) for motif in anglais), saisie


def test_confirmer(monkeypatch):
    for reponse, attendu in [("o", True), ("oui", True), ("O", True), ("y", True), ("yes", True),
                             ("n", False), ("non", False), ("", False), ("peut-etre", False)]:
        monkeypatch.setattr("builtins.input", lambda invite="", r=reponse: r)
        assert util.confirmer("supprimer ?") is attendu, reponse


def test_confirmer_sur_entree_fermee(monkeypatch):
    """Dans un pipeline, l'absence de reponse vaut un refus : on ne supprime pas."""
    def _leve(invite=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", _leve)
    assert util.confirmer("supprimer ?") is False


def test_sans_accents_replie_les_ligatures():
    """Les ligatures ne sont pas des accents composes : NFD seul ne suffisait pas."""
    assert sans_accents("œuvre") == "oeuvre"
    assert sans_accents("Œdipe") == "OEdipe"
    assert sans_accents("ex æquo") == "ex aequo"
    assert sans_accents("Ægypte") == "AEgypte"
    assert sans_accents("cœur naïf et théorème") == "coeur naif et theoreme"
