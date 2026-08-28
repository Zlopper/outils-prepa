"""citations : saisie manuelle, recherche repliant les accents, export.

Le module n'appelle jamais le LLM. Un test le verifie structurellement, parce
que c'est le genre de regle qu'une commodite future ferait sauter.
"""

from __future__ import annotations

import ast
import sqlite3
import zipfile
from pathlib import Path

import pytest

from prepa import apkg, db
from prepa.citations import logique
from conftest import sortie

RACINE = Path(logique.__file__).parent


def _ajouter(base, **kwargs):
    defauts = {"texte": "Une citation.", "oeuvre": "Une oeuvre", "notion": "liberte"}
    return logique.ajouter(base, **(defauts | kwargs))


# --- Aucun LLM -----------------------------------------------------------

def test_le_module_nappelle_jamais_le_llm():
    """Saisie exclusivement manuelle : c'est la lecture de l'utilisateur."""
    for chemin in sorted(RACINE.rglob("*.py")):
        arbre = ast.parse(chemin.read_text(encoding="utf-8"))
        for noeud in ast.walk(arbre):
            noms = []
            if isinstance(noeud, ast.Import):
                noms = [a.name for a in noeud.names]
            elif isinstance(noeud, ast.ImportFrom):
                noms = [noeud.module or ""] + [a.name for a in noeud.names]
            assert not any("llm" in n for n in noms), f"{chemin.name} importe {noms}"


def test_aucune_dependance_reseau():
    for chemin in sorted(RACINE.rglob("*.py")):
        source = chemin.read_text(encoding="utf-8")
        for interdit in ("anthropic", "feedparser", "requests", "urllib"):
            assert interdit not in source, f"{chemin.name} mentionne {interdit}"


# --- Saisie --------------------------------------------------------------

def test_ajouter(base):
    citation = _ajouter(base, texte="L'homme est condamne a etre libre.",
                        oeuvre="L'Etre et le Neant", auteur="Sartre", page="641",
                        notion="liberte", contre="Sartre parle aussi de situation.")
    assert citation["auteur"] == "Sartre" and citation["page"] == "641"
    assert citation["contre_argument"]
    assert citation["carte_id"] is not None


def test_ajouter_cree_une_carte_validee(base):
    """Le texte a ete tape a la main : la relecture a eu lieu a la saisie."""
    citation = _ajouter(base)
    carte = db.une_ligne(base, "SELECT * FROM cartes WHERE id = ?", (citation["carte_id"],))
    assert carte["statut"] == apkg.STATUT_EXPORTABLE
    assert carte["type_carte"] == "citation"
    assert carte["valide_le"] is not None
    assert carte["guid"]


def test_le_recto_part_de_la_reference(base):
    """En dissertation on part d'une idee et on cherche quoi citer."""
    citation = _ajouter(base, texte="Le coeur a ses raisons.", oeuvre="Pensees",
                        auteur="Pascal", page="277")
    carte = db.une_ligne(base, "SELECT recto, verso FROM cartes WHERE id = ?",
                         (citation["carte_id"],))
    assert "Pascal" in carte["recto"] and "Pensees" in carte["recto"] and "277" in carte["recto"]
    assert "Le coeur a ses raisons." in carte["verso"]


def test_le_contre_argument_figure_au_verso(base):
    citation = _ajouter(base, contre="On peut lui opposer ceci.")
    carte = db.une_ligne(base, "SELECT verso FROM cartes WHERE id = ?", (citation["carte_id"],))
    assert "On peut lui opposer ceci." in carte["verso"]


@pytest.mark.parametrize("manquant,attendu", [
    ({"texte": "   "}, "texte"),
    ({"oeuvre": ""}, "oeuvre"),
    ({"notion": "  "}, "notion"),
])
def test_champs_obligatoires(base, manquant, attendu):
    with pytest.raises(logique.ErreurCitation) as capture:
        _ajouter(base, **manquant)
    assert attendu in str(capture.value)


def test_champs_vides_deviennent_nuls(base):
    citation = _ajouter(base, auteur="  ", page="", contre="   ")
    assert citation["auteur"] is None and citation["page"] is None
    assert citation["contre_argument"] is None


# --- Recherche -----------------------------------------------------------

def test_recherche_replie_les_accents(base):
    _ajouter(base, notion="liberté")
    assert len(logique.trouver(base, "liberte")) == 1
    assert len(logique.trouver(base, "LIBERTÉ")) == 1


def test_recherche_replie_les_ligatures(base):
    """« oeuvre » doit trouver « œuvre » — la raison d'etre du repli."""
    _ajouter(base, texte="Le cœur a ses raisons.", oeuvre="Œuvres complètes")
    assert len(logique.trouver(base, "oeuvres")) == 1
    assert len(logique.trouver(base, "coeur")) == 1


def test_recherche_dans_les_trois_champs(base):
    _ajouter(base, texte="un texte singulier", oeuvre="Une oeuvre", notion="liberte")
    assert len(logique.trouver(base, "singulier")) == 1     # texte
    assert len(logique.trouver(base, "oeuvre")) == 1        # oeuvre
    assert len(logique.trouver(base, "liberte")) == 1       # notion


def test_recherche_vide_refusee(base):
    with pytest.raises(logique.ErreurCitation):
        logique.trouver(base, "   ")


def test_recherche_sans_resultat(base):
    _ajouter(base)
    assert logique.trouver(base, "inexistant") == []


def test_notions_compte_les_contre_arguments(base):
    _ajouter(base, notion="liberte", contre="un contre")
    _ajouter(base, notion="liberte")
    _ajouter(base, notion="verite")
    notions = {n["notion"]: n for n in logique.notions(base)}
    assert notions["liberte"]["n"] == 2 and notions["liberte"]["avec_contre"] == 1
    assert notions["verite"]["avec_contre"] == 0


def test_lister_par_notion(base):
    _ajouter(base, notion="liberté")
    _ajouter(base, notion="verite")
    assert len(logique.lister(base)) == 2
    assert len(logique.lister(base, notion="liberte")) == 1     # accents replies


# --- Suppression ---------------------------------------------------------

def test_supprimer_emporte_la_carte(base):
    citation = _ajouter(base)
    logique.supprimer(base, citation["id"])
    assert base.execute("SELECT COUNT(*) FROM citations").fetchone()[0] == 0
    assert base.execute("SELECT COUNT(*) FROM cartes").fetchone()[0] == 0


def test_supprimer_inexistante(base):
    with pytest.raises(logique.ErreurCitation):
        logique.supprimer(base, 999)


# --- Export --------------------------------------------------------------

def _notes(chemin) -> list[tuple[str, str]]:
    import tempfile

    with zipfile.ZipFile(chemin) as archive:
        with tempfile.NamedTemporaryFile(suffix=".anki2", delete=False) as f:
            f.write(archive.read("collection.anki2"))
            temporaire = f.name
    conn = sqlite3.connect(temporaire)
    try:
        return [(g, f) for g, f in conn.execute("SELECT guid, flds FROM notes")]
    finally:
        conn.close()


def test_export(base, tmp_path):
    _ajouter(base, notion="liberte")
    _ajouter(base, notion="verite")
    cible = tmp_path / "cit.apkg"
    bilan = logique.exporter(base, "MPSI::Citations", cible)
    assert bilan["cartes"] == 2
    assert zipfile.is_zipfile(cible) and len(_notes(cible)) == 2


def test_export_restreint_a_une_notion(base, tmp_path):
    _ajouter(base, notion="liberté")
    _ajouter(base, notion="verite")
    cible = tmp_path / "cit.apkg"
    assert logique.exporter(base, "D", cible, notion="liberte")["cartes"] == 1
    assert len(_notes(cible)) == 1


def test_export_sans_citation(base, tmp_path):
    with pytest.raises(logique.ErreurCitation) as capture:
        logique.exporter(base, "D", tmp_path / "vide.apkg")
    assert "aucune citation" in str(capture.value)
    assert not (tmp_path / "vide.apkg").exists()


def test_export_passe_en_exportee(base, tmp_path):
    citation = _ajouter(base)
    logique.exporter(base, "D", tmp_path / "c.apkg")
    carte = db.une_ligne(base, "SELECT statut FROM cartes WHERE id = ?", (citation["carte_id"],))
    assert carte["statut"] == "exportee"


def test_le_verrou_sapplique_aussi_ici(base, tmp_path):
    """Une carte de citation degradee ne sort pas non plus."""
    _ajouter(base)
    base.execute("UPDATE cartes SET statut = 'brouillon'")
    with pytest.raises(logique.ErreurCitation):
        logique.exporter(base, "D", tmp_path / "c.apkg")
    assert not (tmp_path / "c.apkg").exists()


def test_reexport_garde_les_guid(base, tmp_path):
    _ajouter(base)
    logique.exporter(base, "D", tmp_path / "un.apkg")
    base.execute("UPDATE cartes SET statut = 'validee'")
    logique.exporter(base, "D", tmp_path / "deux.apkg")
    assert [g for g, _ in _notes(tmp_path / "un.apkg")] == \
           [g for g, _ in _notes(tmp_path / "deux.apkg")]


def test_deck_vide_refuse(base, tmp_path):
    _ajouter(base)
    with pytest.raises(logique.ErreurCitation) as capture:
        logique.exporter(base, "   ", tmp_path / "c.apkg")
    assert "deck" in str(capture.value)


# --- CLI -----------------------------------------------------------------

def test_cli_add_et_find(cli, base):
    resultat = cli("cit", "add", "L'homme est condamné à être libre.",
                   "--oeuvre", "L'Être et le Néant", "--auteur", "Sartre",
                   "--notion", "liberté", "--page", "641")
    assert resultat.exit_code == 0, sortie(resultat)
    assert "Sartre" in resultat.stdout
    assert "contre-argument" in resultat.stdout      # signale ce qui manque

    resultat = cli("cit", "find", "liberte")
    assert resultat.exit_code == 0
    assert "Sartre" in resultat.stdout


def test_cli_add_champ_manquant(cli, base):
    resultat = cli("cit", "add", "   ", "--oeuvre", "X", "--notion", "y")
    assert resultat.exit_code == 1
    assert "vide" in sortie(resultat)


def test_cli_ls_et_notions(cli, base):
    cli("cit", "add", "un texte", "--oeuvre", "O", "--notion", "liberte")
    assert "liberte" in cli("cit", "ls").stdout
    assert "liberte" in cli("cit", "notions").stdout


def test_cli_ls_vide(cli, base):
    assert "aucune citation" in cli("cit", "ls").stdout


def test_cli_find_sans_resultat(cli, base):
    assert "aucune citation" in cli("cit", "find", "zzz").stdout


def test_cli_export(cli, base, tmp_path):
    cli("cit", "add", "un texte", "--oeuvre", "O", "--notion", "liberte")
    cible = tmp_path / "c.apkg"
    resultat = cli("cit", "export", "-o", str(cible))
    assert resultat.exit_code == 0, sortie(resultat)
    assert cible.exists()


def test_cli_export_vide(cli, base, tmp_path):
    cible = tmp_path / "c.apkg"
    resultat = cli("cit", "export", "-o", str(cible))
    assert resultat.exit_code == 1
    assert not cible.exists()


def test_cli_rm_avec_force(cli, base):
    cli("cit", "add", "un texte", "--oeuvre", "O", "--notion", "liberte")
    resultat = cli("cit", "rm", "1", "--force")
    assert resultat.exit_code == 0
    assert base.execute("SELECT COUNT(*) FROM citations").fetchone()[0] == 0


def test_cli_rm_inexistante(cli, base):
    resultat = cli("cit", "rm", "42", "--force")
    assert resultat.exit_code == 1
    assert "aucune citation" in sortie(resultat)
