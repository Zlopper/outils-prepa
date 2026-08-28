"""Moteur : ponderation deterministe, boucle chronometree, persistance."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from prepa.calcul import moteur
from prepa.calcul.base import GenerateurSeme
from prepa.calcul.registre import charger, familles
from conftest import sortie


def _tentative(conn, famille="derivation", resultat="juste", duree_ms=5000, jours=0):
    conn.execute(
        "INSERT INTO calcul_tentatives"
        " (famille, template_cle, seed, enonce, reponse_attendue, resultat, duree_ms, date)"
        " VALUES (?, 'x', 1, 'e', 'r', ?, ?, ?)",
        (famille, resultat, duree_ms, (date.today() - timedelta(days=jours)).isoformat()),
    )


# --- Ponderation ---------------------------------------------------------

def test_poids_dune_famille_jamais_tiree():
    """Jamais vue : poids de base plus le bonus d'oubli."""
    assert moteur.poids(None) == pytest.approx(1.0 + moteur.BONUS_OUBLI)


def test_poids_sans_erreur_ni_lenteur(base):
    _tentative(base, resultat="juste")
    stats = moteur.statistiques_familles(base)["derivation"]
    assert moteur.poids(stats) == pytest.approx(1.0)


def test_poids_croit_avec_le_taux_derreur(base):
    for _ in range(3):
        _tentative(base, famille="derivation", resultat="faux")
    _tentative(base, famille="derivation", resultat="juste")
    stats = moteur.statistiques_familles(base)["derivation"]
    # 3 fautes sur 4 : 1 + 3 x 0,75
    assert stats["taux_erreur"] == pytest.approx(0.75)
    assert moteur.poids(stats) == pytest.approx(1.0 + 3 * 0.75)


def test_une_question_passee_compte_comme_une_erreur(base):
    _tentative(base, resultat="passe")
    _tentative(base, resultat="juste")
    stats = moteur.statistiques_familles(base)["derivation"]
    assert stats["taux_erreur"] == pytest.approx(0.5)


def test_le_temps_dune_question_passee_ne_compte_pas(base):
    _tentative(base, resultat="passe", duree_ms=10)
    _tentative(base, resultat="juste", duree_ms=8000)
    stats = moteur.statistiques_familles(base)["derivation"]
    assert stats["mediane"] == 8000


def test_poids_croit_avec_la_lenteur(base):
    for _ in range(3):
        _tentative(base, famille="derivation", duree_ms=9000)
        _tentative(base, famille="complexes", duree_ms=3000)
    stats = moteur.statistiques_familles(base)
    lente = moteur.poids(stats["derivation"])
    rapide = moteur.poids(stats["complexes"])
    assert lente > rapide
    # mediane globale = 6000 ; 9000/6000 - 1 = 0,5 ; 1 + 2 x 0,5 = 2
    assert lente == pytest.approx(2.0)
    assert rapide == pytest.approx(1.0)      # plus rapide que la mediane : aucun malus


def test_bonus_doubli(base):
    _tentative(base, jours=moteur.OUBLI_JOURS + 1)
    stats = moteur.statistiques_familles(base)["derivation"]
    assert moteur.poids(stats) == pytest.approx(1.0 + moteur.BONUS_OUBLI)


def test_pas_de_bonus_si_recemment_tiree(base):
    _tentative(base, jours=moteur.OUBLI_JOURS - 1)
    stats = moteur.statistiques_familles(base)["derivation"]
    assert moteur.poids(stats) == pytest.approx(1.0)


def test_plancher_strictement_positif(base):
    """Aucune famille ne peut disparaitre du tirage."""
    for nom in familles():
        assert moteur.poids(moteur.statistiques_familles(base).get(nom)) >= moteur.PLANCHER


def test_fenetre_de_trente_jours(base):
    _tentative(base, resultat="faux", jours=moteur.FENETRE_JOURS + 5)
    stats = moteur.statistiques_familles(base)
    assert stats["derivation"]["total"] == 0        # hors fenetre
    assert stats["derivation"]["derniere"] is not None


def test_poids_familles_couvre_tout_le_registre(base):
    poids = moteur.poids_familles(base, sorted(familles()))
    assert set(poids) == set(familles())
    assert all(valeur > 0 for valeur in poids.values())


# --- Tirage --------------------------------------------------------------

def test_tirage_respecte_les_poids():
    import random

    groupes = {"a": [charger()["derivee_polynome"]], "b": [charger()["limite"]]}
    rng = random.Random(7)
    tires = [moteur.tirer_template(groupes, {"a": 9.0, "b": 1.0}, rng).famille for _ in range(400)]
    assert 0.75 < tires.count("derivation") / 400 < 0.98


def test_tirage_reproductible():
    import random

    groupes = familles()
    poids = {nom: 1.0 for nom in groupes}
    premier = [moteur.tirer_template(groupes, poids, random.Random(3)).cle for _ in range(5)]
    second = [moteur.tirer_template(groupes, poids, random.Random(3)).cle for _ in range(5)]
    assert premier == second


# --- Boucle et persistance ----------------------------------------------

class Entree:
    """Repond a la place de l'utilisateur, dans l'ordre."""

    def __init__(self, reponses):
        self.reponses = list(reponses)

    def __call__(self, invite=""):
        if not self.reponses:
            raise EOFError
        return self.reponses.pop(0)


def test_session_enregistre_chaque_question(base):
    lignes = []
    bilan = moteur.session(
        nombre=3, template="derivee_polynome", graine=1,
        entree=Entree(["?", "n'importe quoi", "?"]), sortie=lignes.append,
    )
    assert bilan["passe"] == 2 and bilan["faux"] == 1
    tentatives = base.execute("SELECT * FROM calcul_tentatives ORDER BY id").fetchall()
    assert len(tentatives) == 3
    assert [t["resultat"] for t in tentatives] == ["passe", "faux", "passe"]
    assert all(t["famille"] == "derivation" for t in tentatives)
    assert all(t["duree_ms"] >= 0 for t in tentatives)
    assert all(t["enonce"] and t["reponse_attendue"] for t in tentatives)


def test_session_bonne_reponse(base):
    template = charger()["derivee_polynome"]
    lignes = []
    # On rejoue la meme graine que la session pour connaitre la reponse attendue.
    import random

    rng = random.Random(42)
    moteur.tirer_template({"derivation": [template]}, {"derivation": 1.0}, rng)
    item = template.generer(GenerateurSeme(rng.randint(0, moteur.GRAINE_MAX)))

    bilan = moteur.session(
        nombre=1, template="derivee_polynome", graine=42,
        entree=Entree([item.reponse_str]), sortie=lignes.append,
    )
    assert bilan["juste"] == 1
    ligne = base.execute("SELECT * FROM calcul_tentatives").fetchone()
    assert ligne["resultat"] == "juste"
    assert ligne["reponse_donnee"] == item.reponse_str


def test_session_q_arrete(base):
    lignes = []
    bilan = moteur.session(
        nombre=5, template="limite", graine=1,
        entree=Entree(["?", "q", "?"]), sortie=lignes.append,
    )
    assert sum(bilan.values()) == 1
    assert base.execute("SELECT COUNT(*) FROM calcul_tentatives").fetchone()[0] == 1


def test_session_entree_fermee(base):
    """Un pipeline sans entree s'arrete proprement, sans exception."""
    lignes = []
    moteur.session(nombre=5, template="limite", graine=1, entree=Entree([]), sortie=lignes.append)
    assert base.execute("SELECT COUNT(*) FROM calcul_tentatives").fetchone()[0] == 0


def test_session_meme_graine_memes_questions(base):
    premier, second = [], []
    moteur.session(nombre=4, graine=99, entree=Entree(["?"] * 4), sortie=premier.append)
    moteur.session(nombre=4, graine=99, entree=Entree(["?"] * 4), sortie=second.append)
    assert premier == second


def test_session_famille_inconnue(base):
    with pytest.raises(moteur.ErreurCalcul):
        moteur.session(nombre=1, famille="inexistante", entree=Entree([]), sortie=lambda _: None)


def test_session_template_inconnu(base):
    with pytest.raises(moteur.ErreurCalcul):
        moteur.session(nombre=1, template="inexistant", entree=Entree([]), sortie=lambda _: None)


def test_session_nombre_invalide(base):
    with pytest.raises(moteur.ErreurCalcul):
        moteur.session(nombre=0, entree=Entree([]), sortie=lambda _: None)


# --- CLI -----------------------------------------------------------------

def test_cli_familles(cli):
    resultat = cli("calcul", "familles")
    assert resultat.exit_code == 0, sortie(resultat)
    assert "poids" in resultat.stdout
    for nom in familles():
        assert nom in resultat.stdout


def test_cli_familles_detail(cli):
    resultat = cli("calcul", "familles", "--detail")
    assert resultat.exit_code == 0
    for cle in charger():
        assert cle in resultat.stdout


def test_cli_template_inconnu(cli):
    resultat = cli("calcul", "entrainer", "--template", "nexiste_pas")
    assert resultat.exit_code == 1
    assert "inconnu" in sortie(resultat)


def test_cli_entrainer(cli, base, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda invite="": "?")
    resultat = cli("calcul", "entrainer", "-n", "2", "--template", "limite", "--seed", "5")
    assert resultat.exit_code == 0, sortie(resultat)
    assert base.execute("SELECT COUNT(*) FROM calcul_tentatives").fetchone()[0] == 2


# --- Plafond du chronometrage --------------------------------------------

def test_une_duree_absurde_est_plafonnee():
    """Chromebook referme au milieu d'une serie : 30 minutes deviennent 5."""
    assert moteur.borner_duree(30 * 60 * 1000) == moteur.DUREE_MAX_MS
    assert moteur.DUREE_MAX_MS == 5 * 60 * 1000


def test_une_duree_negative_devient_zero():
    assert moteur.borner_duree(-5000) == 0


def test_une_duree_illisible_devient_zero():
    for valeur in (None, "beaucoup", [], object()):
        assert moteur.borner_duree(valeur) == 0


def test_une_duree_plausible_passe_intacte():
    assert moteur.borner_duree(7_400) == 7_400
    assert moteur.borner_duree(moteur.DUREE_MAX_MS) == moteur.DUREE_MAX_MS


def test_le_plafond_est_applique_a_l_enregistrement(base):
    """La borne vaut a la reception, pas seulement en theorie."""
    item = moteur.proposer(base, famille="derivation", graine=3)
    moteur.corriger(base, item["template"], item["seed"], "?", 30 * 60 * 1000)
    ligne = base.execute("SELECT duree_ms FROM calcul_tentatives").fetchone()
    assert ligne["duree_ms"] == moteur.DUREE_MAX_MS


def test_un_abandon_ne_fausse_pas_la_mediane(base):
    """Trois reponses rapides et un abandon : la mediane reste rapide."""
    for duree in (3_000, 4_000, 5_000, 30 * 60 * 1000):
        item = moteur.proposer(base, famille="derivation")
        moteur.corriger(base, item["template"], item["seed"], "faux", duree)
    stats = moteur.statistiques_familles(base)["derivation"]
    assert stats["mediane"] == 4_500        # sans plafond, l'abandon la tirerait
