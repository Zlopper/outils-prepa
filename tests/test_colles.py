"""Colles : saisie, regroupement des sujets, limites assumees de la normalisation."""

from __future__ import annotations

from prepa.colles import normaliser_sujet
from conftest import sortie


def test_add_minimal(cli, base):
    cli("chap", "add", "maths", "7", "Suites adjacentes")
    resultat = cli("colles", "add", "Dupont", "maths", "suites adjacentes", "--chap", "m7", "-n", "14")
    assert resultat.exit_code == 0, sortie(resultat)
    ligne = base.execute("SELECT * FROM colles").fetchone()
    assert ligne["colleur"] == "Dupont"
    assert ligne["matiere"] == "maths"
    assert ligne["note"] == 14
    assert ligne["chapitre_id"] is not None


def test_note_hors_bornes_refusee(cli):
    resultat = cli("colles", "add", "Dupont", "maths", "sujet", "-n", "22")
    assert resultat.exit_code != 0
    assert "0 et 20" in sortie(resultat)


def test_sans_note_ni_chapitre(cli, base):
    assert cli("colles", "add", "Martin", "physique", "lentilles minces").exit_code == 0
    ligne = base.execute("SELECT * FROM colles").fetchone()
    assert ligne["note"] is None and ligne["chapitre_id"] is None


def test_normalisation_rapproche_les_formulations():
    assert normaliser_sujet("Suites adjacentes") == normaliser_sujet("suites adjacentes !")
    assert normaliser_sujet("Les suites adjacentes") == normaliser_sujet("suites adjacentes")
    assert normaliser_sujet("Théorème de Rolle") == normaliser_sujet("theoreme de rolle")
    assert normaliser_sujet("suites adjacentes") != normaliser_sujet("nombres complexes")


def test_themes_regroupe_par_chapitre(cli):
    """Trois formulations differentes du meme chapitre comptent pour un theme."""
    cli("chap", "add", "maths", "7", "Suites adjacentes")
    for sujet, jour in [
        ("Suites adjacentes", "2026-05-12"),
        ("convergence de deux suites", "2026-05-19"),
        ("theoreme des segments emboites", "2026-05-26"),
    ]:
        cli("colles", "add", "Dupont", "maths", sujet, "--chap", "m7", "-d", jour)
    resultat = cli("colles", "themes", "--colleur", "Dupont", "--depuis", "tout")
    assert resultat.exit_code == 0, sortie(resultat)
    assert "3 passages" in resultat.stdout
    assert "m7 Suites adjacentes" in resultat.stdout


def test_themes_regroupe_par_texte_sans_chapitre(cli):
    for sujet in ["Suites adjacentes", "suites adjacentes !", "Les suites adjacentes"]:
        cli("colles", "add", "Dupont", "maths", sujet)
    resultat = cli("colles", "themes", "--depuis", "tout")
    assert "3 passages" in resultat.stdout


def test_themes_moyenne_et_derniere_date(cli):
    cli("chap", "add", "maths", "7", "Suites")
    cli("colles", "add", "Dupont", "maths", "a", "--chap", "m7", "-n", "12", "-d", "2026-05-12")
    cli("colles", "add", "Dupont", "maths", "b", "--chap", "m7", "-n", "14", "-d", "2026-05-19")
    cli("colles", "add", "Dupont", "maths", "c", "--chap", "m7", "-d", "2026-05-26")
    ligne = [
        l for l in cli("colles", "themes", "--depuis", "tout").stdout.splitlines()
        if l.strip().startswith("3 passages")
    ][0]
    assert "13.0" in ligne          # moyenne des notes renseignees seulement
    assert "2026-05-26" in ligne    # date du dernier passage


def test_themes_separe_les_colleurs(cli):
    cli("colles", "add", "Dupont", "maths", "suites")
    cli("colles", "add", "Martin", "physique", "optique")
    resultat = cli("colles", "themes", "--depuis", "tout")
    assert "Dupont" in resultat.stdout and "Martin" in resultat.stdout
    filtre = cli("colles", "themes", "--colleur", "Dupont", "--depuis", "tout")
    assert "Martin" not in filtre.stdout


def test_themes_filtre_matiere(cli):
    cli("colles", "add", "Dupont", "maths", "suites")
    cli("colles", "add", "Dupont", "physique", "optique")
    resultat = cli("colles", "themes", "--matiere", "phys", "--depuis", "tout")
    assert "optique" in resultat.stdout and "suites" not in resultat.stdout


def test_limite_assumee_de_la_normalisation():
    """Deux formulations eloignees ne se regroupent pas : documente dans le README."""
    assert normaliser_sujet("optique : lentilles minces") != normaliser_sujet("lentilles minces")


def test_colle_survit_a_la_suppression_du_chapitre(cli):
    cli("chap", "add", "maths", "7", "Suites")
    cli("colles", "add", "Dupont", "maths", "suites adjacentes", "--chap", "m7")
    cli("chap", "rm", "m7", "--force")
    resultat = cli("colles", "themes", "--depuis", "tout")
    assert resultat.exit_code == 0
    assert "suites adjacentes" in resultat.stdout


# --- C4 : le second positionnel accepte une matiere ou un chapitre.

def test_add_matiere_deduite_du_chapitre(cli, base):
    cli("chap", "add", "maths", "7", "Suites adjacentes")
    resultat = cli("colles", "add", "Dupont", "m7", "suites adjacentes", "-n", "14")
    assert resultat.exit_code == 0, sortie(resultat)
    ligne = base.execute("SELECT * FROM colles").fetchone()
    assert ligne["matiere"] == "maths"
    assert ligne["chapitre_id"] is not None


def test_add_forme_historique_inchangee(cli, base):
    cli("chap", "add", "maths", "7", "Suites adjacentes")
    resultat = cli("colles", "add", "Dupont", "maths", "suites", "--chap", "m7")
    assert resultat.exit_code == 0, sortie(resultat)
    ligne = base.execute("SELECT * FROM colles").fetchone()
    assert ligne["matiere"] == "maths" and ligne["chapitre_id"] is not None


def test_add_matiere_seule_sans_chapitre(cli, base):
    resultat = cli("colles", "add", "Martin", "physique", "lentilles")
    assert resultat.exit_code == 0
    ligne = base.execute("SELECT * FROM colles").fetchone()
    assert ligne["matiere"] == "physique" and ligne["chapitre_id"] is None


def test_add_chapitre_par_titre(cli, base):
    cli("chap", "add", "physique", "2", "Circuits electriques")
    resultat = cli("colles", "add", "Martin", "circuits", "loi des mailles")
    assert resultat.exit_code == 0, sortie(resultat)
    ligne = base.execute("SELECT * FROM colles").fetchone()
    assert ligne["matiere"] == "physique" and ligne["chapitre_id"] is not None


def test_add_chapitre_positionnel_et_chap_identiques(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    resultat = cli("colles", "add", "Dupont", "m7", "sujet", "--chap", "m7")
    assert resultat.exit_code == 0, sortie(resultat)
    assert base.execute("SELECT COUNT(*) FROM colles").fetchone()[0] == 1


def test_add_chapitres_divergents_refuses(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    cli("chap", "add", "physique", "2", "Circuits")
    resultat = cli("colles", "add", "Dupont", "m7", "sujet", "--chap", "p2")
    assert resultat.exit_code == 1
    assert "m7" in sortie(resultat) and "p2" in sortie(resultat)
    assert base.execute("SELECT COUNT(*) FROM colles").fetchone()[0] == 0


def test_add_matiere_contredisant_le_chapitre_refusee(cli, base):
    """`colles add Dupont physique "..." --chap m7` : une colle de physique ne se
    rattache pas a un chapitre de maths. Rien ne rapproche les deux arguments,
    il faut les confronter explicitement."""
    cli("chap", "add", "maths", "7", "Suites")
    resultat = cli("colles", "add", "Dupont", "physique", "sujet", "--chap", "m7")
    assert resultat.exit_code == 1
    texte = sortie(resultat)
    assert "physique" in texte and "maths" in texte     # les deux matieres sont nommees
    assert base.execute("SELECT COUNT(*) FROM colles").fetchone()[0] == 0


def test_add_matiere_accordee_au_chapitre_acceptee(cli, base):
    """La meme forme reste permise quand les deux s'accordent."""
    cli("chap", "add", "maths", "7", "Suites")
    resultat = cli("colles", "add", "Dupont", "maths", "sujet", "--chap", "m7")
    assert resultat.exit_code == 0, sortie(resultat)
    ligne = base.execute("SELECT matiere, chapitre_id FROM colles").fetchone()
    assert ligne["matiere"] == "maths" and ligne["chapitre_id"] is not None


def test_add_second_argument_inconnu(cli):
    resultat = cli("colles", "add", "Dupont", "zzz", "sujet")
    assert resultat.exit_code == 1
    assert "ni une matiere ni un chapitre" in sortie(resultat)


def test_matiere_prime_sur_un_titre_de_chapitre_homonyme(cli, base):
    """`maths` reste une matiere, meme si un chapitre s'appelle « Outils maths »."""
    cli("chap", "add", "maths", "1", "Outils maths")
    resultat = cli("colles", "add", "Dupont", "maths", "un sujet")
    assert resultat.exit_code == 0, sortie(resultat)
    ligne = base.execute("SELECT * FROM colles").fetchone()
    assert ligne["matiere"] == "maths"
    assert ligne["chapitre_id"] is None      # aucun rattachement silencieux


def test_add_reference_ambigue_refusee(cli, base):
    cli("chap", "add", "maths", "3", "Suites numeriques")
    cli("chap", "add", "maths", "7", "Suites adjacentes")
    resultat = cli("colles", "add", "Dupont", "suites", "un sujet")
    assert resultat.exit_code == 1
    assert "ambigue" in sortie(resultat)


# --- C3 : suppression.

def test_ls_affiche_lid_en_premiere_colonne(cli):
    cli("colles", "add", "Dupont", "maths", "suites")
    lignes = cli("colles", "ls").stdout.strip().splitlines()
    assert lignes[0].split()[0] == "id"
    assert lignes[1].split()[0] == "1"


def test_rm_force(cli, base):
    cli("colles", "add", "Dupont", "maths", "a supprimer")
    cli("colles", "add", "Dupont", "maths", "a garder")
    assert cli("colles", "rm", "1", "--force").exit_code == 0
    assert [l["sujet"] for l in base.execute("SELECT sujet FROM colles")] == ["a garder"]


def test_rm_confirme_et_refuse(cli, base, monkeypatch):
    cli("colles", "add", "Dupont", "maths", "faute de frappe")
    monkeypatch.setattr("builtins.input", lambda invite="": "n")
    assert cli("colles", "rm", "1").exit_code == 1
    assert base.execute("SELECT COUNT(*) FROM colles").fetchone()[0] == 1
    monkeypatch.setattr("builtins.input", lambda invite="": "oui")
    resultat = cli("colles", "rm", "1")
    assert resultat.exit_code == 0
    assert "faute de frappe" in resultat.stdout
    assert base.execute("SELECT COUNT(*) FROM colles").fetchone()[0] == 0


def test_rm_id_inexistant(cli):
    resultat = cli("colles", "rm", "404", "--force")
    assert resultat.exit_code == 1
    assert "404" in sortie(resultat)
