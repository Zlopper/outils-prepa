"""Carnet : saisie, abreviations, et verification independante des statistiques."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

import pytest

from prepa.carnet import CONTEXTES, TYPES
from conftest import sortie

CHAPITRES = [("maths", 3), ("maths", 7), ("physique", 2), ("chimie", 1), ("info", 1)]


def _jeu_de_test() -> list[tuple[str, str, str, float, str]]:
    """30 erreurs deterministes reparties sur 5 chapitres et 5 types."""
    entrees = []
    for i in range(30):
        matiere, numero = CHAPITRES[i % 5]
        entrees.append(
            (
                f"{matiere[0]}{numero}",
                TYPES[(i * 3) % 5],
                CONTEXTES[i % 6],
                float((i % 4) * 0.5),
                (date.today() - timedelta(days=i * 2)).isoformat(),
            )
        )
    return entrees


@pytest.fixture()
def carnet_rempli(cli):
    for matiere, numero in CHAPITRES:
        cli("chap", "add", matiere, str(numero), f"Chapitre {matiere} {numero}")
    entrees = _jeu_de_test()
    for reference, type_erreur, contexte, points, jour in entrees:
        resultat = cli(
            "carnet", "add", reference, type_erreur, f"erreur {jour}",
            "-p", str(points), "-c", contexte, "-d", jour,
        )
        assert resultat.exit_code == 0, sortie(resultat)
    return entrees


def test_add_minimal(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    resultat = cli("carnet", "add", "m7", "calc", "signe oublie en IPP", "-p", "2")
    assert resultat.exit_code == 0
    ligne = base.execute("SELECT * FROM erreurs").fetchone()
    assert ligne["type_erreur"] == "calcul"
    assert ligne["contexte"] == "autre"          # defaut agressif
    assert ligne["points_perdus"] == 2
    assert ligne["date"] == date.today().isoformat()   # defaut agressif


def test_abreviations(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    for saisie, attendu in [("calc", "calcul"), ("red", "redaction"), ("meth", "methode"),
                            ("cours", "cours"), ("etou", "etourderie")]:
        assert cli("carnet", "add", "m7", saisie, "x").exit_code == 0
        assert base.execute("SELECT type_erreur FROM erreurs ORDER BY id DESC").fetchone()[0] == attendu
    for saisie, attendu in [("ds", "DS"), ("dm", "DM"), ("col", "colle"), ("tp", "TP")]:
        assert cli("carnet", "add", "m7", "calc", "x", "-c", saisie).exit_code == 0
        assert base.execute("SELECT contexte FROM erreurs ORDER BY id DESC").fetchone()[0] == attendu


def test_type_invalide_liste_les_valides(cli):
    cli("chap", "add", "maths", "7", "Suites")
    resultat = cli("carnet", "add", "m7", "xyz", "peu importe")
    assert resultat.exit_code != 0
    texte = sortie(resultat)
    for type_valide in TYPES:
        assert type_valide in texte


def test_type_ambigu_refuse(cli):
    cli("chap", "add", "maths", "7", "Suites")
    resultat = cli("carnet", "add", "m7", "c", "calcul ou cours ?")
    assert resultat.exit_code != 0
    assert "ambigue" in sortie(resultat)


def test_sans_chapitre(cli, base):
    assert cli("carnet", "add", "-", "calc", "vue d'ensemble").exit_code == 0
    assert base.execute("SELECT chapitre_id FROM erreurs").fetchone()[0] is None


def test_erreur_survit_a_la_suppression_du_chapitre(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    cli("carnet", "add", "m7", "calc", "signe oublie")
    cli("chap", "rm", "m7", "--force")
    resultat = cli("carnet", "ls")
    assert resultat.exit_code == 0
    assert "signe oublie" in resultat.stdout
    assert cli("carnet", "stats").exit_code == 0


def test_ls_filtres(cli, carnet_rempli):
    total = cli("carnet", "ls", "-n", "0")
    assert len(total.stdout.strip().splitlines()) == 31   # entete + 30 lignes
    par_type = cli("carnet", "ls", "-n", "0", "--type", "calc")
    lignes = par_type.stdout.strip().splitlines()[1:]
    assert lignes and all(" calcul " in ligne for ligne in lignes)
    limite = cli("carnet", "ls", "-n", "5")
    assert len(limite.stdout.strip().splitlines()) == 6


def test_ls_depuis(cli, carnet_rempli):
    resultat = cli("carnet", "ls", "-n", "0", "--depuis", "10j")
    attendu = sum(
        1 for _, _, _, _, jour in carnet_rempli
        if date.fromisoformat(jour) >= date.today() - timedelta(days=10)
    )
    assert len(resultat.stdout.strip().splitlines()) == attendu + 1


def test_stats_croisees_totaux(cli, carnet_rempli):
    """Les totaux du tableau sont compares a un calcul independant du SQL."""
    resultat = cli("carnet", "stats", "--depuis", "90j")
    assert resultat.exit_code == 0

    comptes: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    points: dict[str, float] = defaultdict(float)
    for reference, type_erreur, _, valeur, _ in carnet_rempli:
        nom_type = next(t for t in TYPES if t.startswith(type_erreur))
        comptes[reference][nom_type] += 1
        points[reference] += valeur

    lignes = resultat.stdout.strip().splitlines()
    entetes = lignes[0].split()
    colonnes_types = entetes[2:-2]
    lues: dict[str, list[str]] = {}
    for ligne in lignes[1:]:
        morceaux = ligne.split()
        lues[morceaux[0]] = morceaux

    assert set(lues) == set(comptes) | {"TOTAL"}
    for reference, cellules in lues.items():
        if reference == "TOTAL":
            continue
        valeurs = cellules[-(len(colonnes_types) + 2):]
        for index, abrege in enumerate(colonnes_types):
            nom_type = next(t for t in TYPES if t.startswith(abrege))
            assert int(valeurs[index]) == comptes[reference][nom_type], (reference, nom_type)
        assert int(valeurs[-2]) == sum(comptes[reference].values())   # total de la ligne
        assert float(valeurs[-1]) == pytest.approx(points[reference])

    # Totaux par colonne.
    total = lues["TOTAL"][-(len(colonnes_types) + 2):]
    for index, abrege in enumerate(colonnes_types):
        nom_type = next(t for t in TYPES if t.startswith(abrege))
        assert int(total[index]) == sum(c[nom_type] for c in comptes.values())
    assert int(total[-2]) == 30
    assert float(total[-1]) == pytest.approx(sum(points.values()))


def test_stats_tri_par_points_decroissants(cli, carnet_rempli):
    lignes = cli("carnet", "stats", "--depuis", "90j").stdout.strip().splitlines()[1:-1]
    valeurs = [float(ligne.split()[-1]) for ligne in lignes]
    assert valeurs == sorted(valeurs, reverse=True)


def test_stats_par_axe(cli, carnet_rempli):
    for axe in ["chapitre", "type", "matiere", "contexte"]:
        resultat = cli("carnet", "stats", "--par", axe)
        assert resultat.exit_code == 0, sortie(resultat)
        lignes = resultat.stdout.strip().splitlines()
        assert lignes[-1].startswith("TOTAL")
        assert int(lignes[-1].split()[-2]) == 30
    par_type = cli("carnet", "stats", "--par", "type").stdout
    assert len(par_type.strip().splitlines()) == 7   # entete + 5 types + total


def test_stats_vide(cli):
    resultat = cli("carnet", "stats")
    assert resultat.exit_code == 0
    assert "aucune erreur" in resultat.stdout


# --- Suppression d'une ligne mal saisie (C3).

def test_ls_affiche_lid_en_premiere_colonne(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    cli("carnet", "add", "m7", "calc", "une erreur")
    lignes = cli("carnet", "ls").stdout.strip().splitlines()
    assert lignes[0].split()[0] == "id"
    assert lignes[1].split()[0] == "1"


def test_rm_force(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    cli("carnet", "add", "m7", "calc", "faute de frappe")
    cli("carnet", "add", "m7", "red", "a garder")
    resultat = cli("carnet", "rm", "1", "--force")
    assert resultat.exit_code == 0
    restantes = base.execute("SELECT description FROM erreurs").fetchall()
    assert [l["description"] for l in restantes] == ["a garder"]


def test_rm_confirme(cli, base, monkeypatch):
    cli("chap", "add", "maths", "7", "Suites")
    cli("carnet", "add", "m7", "calc", "faute de frappe")
    monkeypatch.setattr("builtins.input", lambda invite="": "o")
    resultat = cli("carnet", "rm", "1")
    assert resultat.exit_code == 0
    assert "faute de frappe" in resultat.stdout      # la ligne est montree avant
    assert base.execute("SELECT COUNT(*) FROM erreurs").fetchone()[0] == 0


def test_rm_refuse(cli, base, monkeypatch):
    cli("chap", "add", "maths", "7", "Suites")
    cli("carnet", "add", "m7", "calc", "faute de frappe")
    monkeypatch.setattr("builtins.input", lambda invite="": "n")
    resultat = cli("carnet", "rm", "1")
    assert resultat.exit_code == 1
    assert base.execute("SELECT COUNT(*) FROM erreurs").fetchone()[0] == 1


def test_rm_id_inexistant(cli, base):
    resultat = cli("carnet", "rm", "404", "--force")
    assert resultat.exit_code == 1
    assert "404" in sortie(resultat)


def test_rm_id_non_entier(cli):
    assert cli("carnet", "rm", "abc").exit_code != 0
