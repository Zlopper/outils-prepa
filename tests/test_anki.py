"""anki : proposition, validation, export — et le verrou qui tient le tout.

Le module a une seule raison d'etre : rendre impossible l'export d'une carte
que personne n'a relue. Un paquet rempli de cartes fausses generees
automatiquement est pire que pas de cartes du tout, parce qu'on les apprend par
coeur et qu'on ne s'en apercoit qu'au concours.
"""

from __future__ import annotations

import json
import sqlite3
import zipfile

import pytest

from pathlib import Path

from prepa import db, llm
from prepa.anki import logique
from conftest import sortie

RACINE_ANKI = Path(logique.__file__).parent

CARTES_LLM = {"cartes": [
    {"type_carte": "theoreme_hypotheses", "recto": "Hypotheses de Rolle ?",
     "verso": "$f$ continue sur $[a,b]$, derivable sur $]a,b[$, $f(a)=f(b)$"},
    {"type_carte": "theoreme_demo", "recto": "Demonstration du TAF ?",
     "verso": "Appliquer Rolle a $g(x) = f(x) - \\lambda x$"},
    {"type_carte": "definition_contrexemple", "recto": "Continue non derivable ?",
     "verso": "$x \\mapsto |x|$ en $0$"},
]}


class FauxBloc:
    type = "text"

    def __init__(self, texte):
        self.text = texte


class FausseReponse:
    def __init__(self, charge):
        self.content = [FauxBloc(json.dumps(charge))]
        self.stop_reason = "end_turn"
        self.stop_details = None
        self.usage = type("U", (), {"input_tokens": 200, "output_tokens": 120})()


@pytest.fixture()
def faux_llm(monkeypatch, cache_llm):
    """Remplace le reseau, garde tout le reste de llm.py (cache, journal, garde-fou)."""
    etat = {"appels": 0, "charge": CARTES_LLM}

    class Client:
        def __init__(self):
            self.messages = self

        def create(self, **kwargs):
            etat["appels"] += 1
            return FausseReponse(etat["charge"])

    monkeypatch.setattr(llm, "_client", lambda: Client())
    return etat


@pytest.fixture()
def notes(tmp_path):
    chemin = tmp_path / "cours.md"
    chemin.write_text(
        "# Theoreme de Rolle\n\nSoit $f$ continue sur $[a,b]$...\n"
        "\n## Theoreme des accroissements finis\n\nCorollaire de Rolle.\n",
        encoding="utf-8",
    )
    return chemin


def _proposer(base, notes, **kwargs):
    return logique.proposer(base, notes, **kwargs)


# --- Proposition ---------------------------------------------------------

def test_proposer_insere_des_brouillons(base, notes, faux_llm):
    cartes = _proposer(base, notes)
    assert len(cartes) == 3
    assert all(c["statut"] == "brouillon" for c in cartes)
    assert all(c["guid"] for c in cartes)
    assert len({c["guid"] for c in cartes}) == 3        # guid uniques
    assert all(c["source"] == str(notes) for c in cartes)


def test_proposer_nexporte_rien(base, notes, faux_llm, tmp_path):
    """Critere : proposer cree des brouillons et n'ecrit aucun paquet."""
    _proposer(base, notes)
    assert logique.compter(base)["brouillon"] == 3
    assert logique.compter(base)["exportee"] == 0
    assert not list(tmp_path.glob("*.apkg"))


def test_proposer_rattache_le_chapitre(base, notes, faux_llm):
    chapitre_id = base.execute(
        "INSERT INTO chapitres (matiere, numero, titre) VALUES ('maths', 7, 'Suites')"
    ).lastrowid
    cartes = _proposer(base, notes, chapitre_id=chapitre_id)
    assert all(c["chapitre_id"] == chapitre_id for c in cartes)
    assert logique.etiquette_chapitre(cartes[0]) == "m7"


def test_proposer_fichier_absent(base, faux_llm, tmp_path):
    with pytest.raises(logique.ErreurAnki) as capture:
        logique.proposer(base, tmp_path / "nexiste_pas.md")
    assert "illisible" in str(capture.value)


def test_proposer_fichier_vide(base, faux_llm, tmp_path):
    vide = tmp_path / "vide.md"
    vide.write_text("   \n")
    with pytest.raises(logique.ErreurAnki) as capture:
        logique.proposer(base, vide)
    assert "vide" in str(capture.value)


def test_proposer_deux_fois_ne_repaye_pas(base, notes, faux_llm):
    """Le cache de llm.py joue : le second passage ne coute rien."""
    _proposer(base, notes)
    _proposer(base, notes)
    assert faux_llm["appels"] == 1
    assert logique.compter(base)["brouillon"] == 6      # mais les cartes sont bien creees


def test_proposer_ecarte_un_type_inconnu(base, notes, faux_llm):
    faux_llm["charge"] = {"cartes": [
        {"type_carte": "citation", "recto": "r", "verso": "v"},       # hors des trois
        {"type_carte": "theoreme_demo", "recto": "r", "verso": "v"},
    ]}
    assert len(_proposer(base, notes)) == 1


# --- Validation ----------------------------------------------------------

class Entree:
    def __init__(self, reponses):
        self.reponses = list(reponses)

    def __call__(self, invite=""):
        if not self.reponses:
            raise EOFError
        return self.reponses.pop(0)


def test_valider_valide_rejette_passe(base, notes, faux_llm):
    _proposer(base, notes)
    bilan = logique.valider(base, entree=Entree(["v", "r", "p"]), sortie=lambda _: None)
    assert bilan == {"validee": 1, "rejetee": 1, "passe": 1, "editee": 0}
    compte = logique.compter(base)
    assert compte["validee"] == 1 and compte["rejetee"] == 1 and compte["brouillon"] == 1


def test_valider_horodate(base, notes, faux_llm):
    _proposer(base, notes)
    logique.valider(base, entree=Entree(["v"]), sortie=lambda _: None)
    ligne = db.une_ligne(base, "SELECT valide_le FROM cartes WHERE statut = 'validee'")
    assert ligne["valide_le"] is not None


def test_valider_q_arrete(base, notes, faux_llm):
    _proposer(base, notes)
    bilan = logique.valider(base, entree=Entree(["v", "q", "v"]), sortie=lambda _: None)
    assert bilan["validee"] == 1
    assert logique.compter(base)["brouillon"] == 2


def test_valider_est_reprenable(base, notes, faux_llm):
    """Une interruption ne perd rien : ce qui est decide est ecrit."""
    _proposer(base, notes)
    logique.valider(base, entree=Entree(["v", "q"]), sortie=lambda _: None)
    assert logique.compter(base) == {"brouillon": 2, "validee": 1, "rejetee": 0, "exportee": 0}
    # On relance : la boucle reprend sur les brouillons restants, pas sur la validee.
    bilan = logique.valider(base, entree=Entree(["v", "v"]), sortie=lambda _: None)
    assert bilan["validee"] == 2
    assert logique.compter(base)["brouillon"] == 0


def test_valider_entree_fermee_ne_plante_pas(base, notes, faux_llm):
    _proposer(base, notes)
    bilan = logique.valider(base, entree=Entree([]), sortie=lambda _: None)
    assert bilan == {"validee": 0, "rejetee": 0, "passe": 0, "editee": 0}
    assert logique.compter(base)["brouillon"] == 3


def test_valider_editer(base, notes, faux_llm):
    _proposer(base, notes)
    bilan = logique.valider(
        base,
        entree=Entree(["e", "recto corrige", "verso corrige", "v"]),
        sortie=lambda _: None,
    )
    assert bilan["editee"] == 1 and bilan["validee"] == 1
    ligne = db.une_ligne(base, "SELECT recto, verso FROM cartes WHERE statut = 'validee'")
    assert ligne["recto"] == "recto corrige" and ligne["verso"] == "verso corrige"


def test_editer_ne_valide_pas_d_office(base, notes, faux_llm):
    """Apres edition la carte est represente : editer n'est pas approuver."""
    _proposer(base, notes)
    logique.valider(base, entree=Entree(["e", "nouveau", "", "q"]), sortie=lambda _: None)
    ligne = db.une_ligne(base, "SELECT statut, recto, verso FROM cartes WHERE id = 1")
    assert ligne["statut"] == "brouillon"
    assert ligne["recto"] == "nouveau"
    assert ligne["verso"] == CARTES_LLM["cartes"][0]["verso"]   # inchange


def test_valider_reponse_incomprise_repropose(base, notes, faux_llm):
    _proposer(base, notes)
    lignes = []
    logique.valider(base, entree=Entree(["zzz", "v", "q"]), sortie=lignes.append)
    assert any("non comprise" in ligne for ligne in lignes)
    assert logique.compter(base)["validee"] == 1


def test_valider_restreint_au_chapitre(base, notes, faux_llm):
    chapitre_id = base.execute(
        "INSERT INTO chapitres (matiere, numero, titre) VALUES ('maths', 7, 'Suites')"
    ).lastrowid
    _proposer(base, notes, chapitre_id=chapitre_id)
    # Un autre fichier : meme contenu, le cache de llm.py resservirait la meme
    # reponse et il n'y aurait pas de « carte d'un autre chapitre » a ignorer.
    autres = notes.parent / "autre.md"
    autres.write_text("# Circuits\n\nLoi des mailles.\n", encoding="utf-8")
    faux_llm["charge"] = {"cartes": [{"type_carte": "theoreme_demo",
                                      "recto": "autre", "verso": "autre"}]}
    _proposer(base, autres)                      # sans chapitre
    assert logique.compter(base)["brouillon"] == 4
    bilan = logique.valider(base, chapitre_id=chapitre_id,
                            entree=Entree(["v"] * 5), sortie=lambda _: None)
    assert bilan["validee"] == 3                 # pas la quatrieme


# --- LE VERROU : aucun chemin n'exporte un brouillon ---------------------

def _valider_tout(base):
    base.execute("UPDATE cartes SET statut = 'validee' WHERE statut = 'brouillon'")


def test_export_de_brouillons_seuls_ne_produit_aucun_fichier(base, notes, faux_llm, tmp_path):
    """Critere : message clair, zero fichier ecrit."""
    _proposer(base, notes)
    cible = tmp_path / "sortie.apkg"
    with pytest.raises(logique.ErreurAnki) as capture:
        logique.exporter(base, "MPSI::Maths", cible)
    message = str(capture.value)
    assert "aucune carte validee" in message
    assert "valider" in message                  # dit quoi faire
    assert "3" in message                        # dit combien attendent
    assert not cible.exists()


def test_export_ignore_les_brouillons_melanges(base, notes, faux_llm, tmp_path):
    """Une seule carte validee parmi des brouillons : une seule sort."""
    _proposer(base, notes)
    base.execute("UPDATE cartes SET statut = 'validee' WHERE id = 2")
    cible = tmp_path / "sortie.apkg"
    bilan = logique.exporter(base, "MPSI::Maths", cible)
    assert bilan["cartes"] == 1
    assert _notes_du_paquet(cible) == 1
    assert logique.compter(base) == {"brouillon": 2, "validee": 0, "rejetee": 0, "exportee": 1}


def test_export_ignore_les_rejetees(base, notes, faux_llm, tmp_path):
    _proposer(base, notes)
    base.execute("UPDATE cartes SET statut = 'rejetee'")
    with pytest.raises(logique.ErreurAnki):
        logique.exporter(base, "MPSI::Maths", tmp_path / "s.apkg")


def test_la_fonction_decriture_refuse_un_brouillon_passe_directement(base, notes,
                                                                    faux_llm, tmp_path):
    """Contournement par appel direct : la seconde barriere doit tenir.

    `exporter` ne prend aucune carte en parametre, donc rien ne peut y entrer.
    Mais un appelant futur pourrait appeler `_ecrire_paquet` sans passer par
    elle : cette barriere-la refuse aussi, sans rien ecrire.
    """
    _proposer(base, notes)
    brouillons = logique.lister(base, statut="brouillon")
    cible = tmp_path / "force.apkg"
    with pytest.raises(logique.ErreurAnki) as capture:
        logique._ecrire_paquet("MPSI::Maths", brouillons, cible)
    assert "non validee" in str(capture.value)
    assert not cible.exists()


def test_la_fonction_decriture_refuse_un_melange(base, notes, faux_llm, tmp_path):
    """Une seule carte non validee suffit a faire refuser le lot entier."""
    _proposer(base, notes)
    base.execute("UPDATE cartes SET statut = 'validee' WHERE id IN (1, 2)")
    lot = logique.lister(base, statut="validee") + logique.lister(base, statut="brouillon")
    cible = tmp_path / "melange.apkg"
    with pytest.raises(logique.ErreurAnki):
        logique._ecrire_paquet("MPSI::Maths", lot, cible)
    assert not cible.exists()


def test_aucune_option_ne_force_l_export(cli, base, notes, faux_llm, tmp_path, monkeypatch):
    """Aucune combinaison d'options du CLI n'exporte un brouillon."""
    monkeypatch.setattr(llm, "_client", lambda: _client_fixe())
    cli("anki", "proposer", str(notes))
    cible = tmp_path / "cli.apkg"
    for options in (
        ["--deck", "D", "-o", str(cible)],
        ["--deck", "D", "-o", str(cible), "--chap", ""],
    ):
        resultat = cli("anki", "export", *options)
        assert resultat.exit_code == 1, sortie(resultat)
        assert not cible.exists()


def test_un_statut_forge_est_refuse_par_le_schema(base, notes, faux_llm):
    """Forger un statut hors de l'enumeration est impossible : le CHECK tient."""
    _proposer(base, notes)
    with pytest.raises(sqlite3.IntegrityError):
        base.execute("UPDATE cartes SET statut = 'exportable' WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError):
        base.execute(
            "INSERT INTO cartes (guid, type_carte, recto, verso, statut)"
            " VALUES ('g', 'theoreme_demo', 'r', 'v', 'valide')"      # faute de frappe
        )


def test_une_carte_inseree_sans_statut_est_un_brouillon(base):
    """Le defaut du schema est inoffensif : une insertion distraite n'exporte pas."""
    base.execute(
        "INSERT INTO cartes (guid, type_carte, recto, verso)"
        " VALUES ('g1', 'theoreme_demo', 'r', 'v')"
    )
    assert logique.compter(base)["brouillon"] == 1


def test_un_seul_statut_est_exportable():
    """Le verrou tient a une constante, pas a une liste qui s'allongerait."""
    assert logique.STATUT_EXPORTABLE == "validee"
    source = open(logique.__file__, encoding="utf-8").read()
    assert "statut IN (" not in source           # aucune requete a statuts multiples


# --- Export nominal ------------------------------------------------------

def _notes_du_paquet(chemin) -> int:
    """Ouvre le .apkg (un zip) et compte les notes dans la base collection."""
    import tempfile

    with zipfile.ZipFile(chemin) as archive:
        noms = archive.namelist()
        assert "collection.anki2" in noms, noms
        with tempfile.NamedTemporaryFile(suffix=".anki2", delete=False) as f:
            f.write(archive.read("collection.anki2"))
            temporaire = f.name
    conn = sqlite3.connect(temporaire)
    try:
        return conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
    finally:
        conn.close()


def test_export_produit_un_apkg_lisible(base, notes, faux_llm, tmp_path):
    """Critere : un .apkg que zipfile sait ouvrir, avec le bon nombre de notes."""
    _proposer(base, notes)
    _valider_tout(base)
    cible = tmp_path / "MPSI.apkg"
    bilan = logique.exporter(base, "MPSI::Maths", cible)
    assert bilan["cartes"] == 3
    assert cible.exists() and zipfile.is_zipfile(cible)
    assert _notes_du_paquet(cible) == 3


def test_export_passe_les_cartes_en_exportee(base, notes, faux_llm, tmp_path):
    _proposer(base, notes)
    _valider_tout(base)
    logique.exporter(base, "MPSI::Maths", tmp_path / "s.apkg")
    assert logique.compter(base)["exportee"] == 3
    assert logique.compter(base)["validee"] == 0


def test_reexport_reutilise_les_memes_guid(base, notes, faux_llm, tmp_path):
    """Critere : un second export garde les guid, donc Anki met a jour."""
    _proposer(base, notes)
    _valider_tout(base)
    avant = [c["guid"] for c in logique.lister(base, statut="validee")]
    logique.exporter(base, "MPSI::Maths", tmp_path / "un.apkg")

    # On rejoue : les cartes exportees repassent en validee, comme apres une
    # correction, et on re-exporte.
    base.execute("UPDATE cartes SET statut = 'validee' WHERE statut = 'exportee'")
    logique.exporter(base, "MPSI::Maths", tmp_path / "deux.apkg")
    apres = [c["guid"] for c in logique.lister(base, statut="exportee")]
    assert avant == apres
    assert _guids_du_paquet(tmp_path / "un.apkg") == _guids_du_paquet(tmp_path / "deux.apkg")


def _guids_du_paquet(chemin) -> set[str]:
    import tempfile

    with zipfile.ZipFile(chemin) as archive:
        with tempfile.NamedTemporaryFile(suffix=".anki2", delete=False) as f:
            f.write(archive.read("collection.anki2"))
            temporaire = f.name
    conn = sqlite3.connect(temporaire)
    try:
        return {ligne[0] for ligne in conn.execute("SELECT guid FROM notes")}
    finally:
        conn.close()


def test_export_deck_vide_refuse(base, notes, faux_llm, tmp_path):
    _proposer(base, notes)
    _valider_tout(base)
    with pytest.raises(logique.ErreurAnki) as capture:
        logique.exporter(base, "   ", tmp_path / "s.apkg")
    assert "deck" in str(capture.value)


def test_export_restreint_au_chapitre(base, notes, faux_llm, tmp_path):
    chapitre_id = base.execute(
        "INSERT INTO chapitres (matiere, numero, titre) VALUES ('maths', 7, 'Suites')"
    ).lastrowid
    _proposer(base, notes, chapitre_id=chapitre_id)
    autres = notes.parent / "autre.md"
    autres.write_text("# Circuits\n\nLoi des mailles.\n", encoding="utf-8")
    faux_llm["charge"] = {"cartes": [{"type_carte": "theoreme_demo",
                                      "recto": "autre", "verso": "autre"}]}
    _proposer(base, autres)
    _valider_tout(base)
    bilan = logique.exporter(base, "MPSI::Maths", tmp_path / "s.apkg", chapitre_id)
    assert bilan["cartes"] == 3
    assert logique.compter(base)["validee"] == 1     # la quatrieme reste


def test_id_de_deck_stable():
    from prepa import apkg

    assert apkg.id_deck("MPSI::Maths") == apkg.id_deck("MPSI::Maths")
    assert apkg.id_deck("MPSI::Maths") != apkg.id_deck("MPSI::Physique")
    assert apkg.id_deck("MPSI::Maths") > 0


# --- Lecture -------------------------------------------------------------

def test_lister_filtre(base, notes, faux_llm):
    _proposer(base, notes)
    base.execute("UPDATE cartes SET statut = 'validee' WHERE id = 1")
    assert len(logique.lister(base)) == 3
    assert len(logique.lister(base, statut="validee")) == 1
    assert len(logique.lister(base, statut="brouillon")) == 2


def test_lister_statut_inconnu(base):
    with pytest.raises(logique.ErreurAnki) as capture:
        logique.lister(base, statut="valide")
    assert "statut inconnu" in str(capture.value)


def test_compter_donne_tous_les_statuts(base):
    assert logique.compter(base) == {
        "brouillon": 0, "validee": 0, "rejetee": 0, "exportee": 0,
    }


# --- CLI -----------------------------------------------------------------

def _client_fixe():
    class Client:
        def __init__(self):
            self.messages = self

        def create(self, **kwargs):
            return FausseReponse(CARTES_LLM)

    return Client()


def test_cli_proposer_puis_ls(cli, base, notes, monkeypatch, cache_llm):
    monkeypatch.setattr(llm, "_client", lambda: _client_fixe())
    resultat = cli("anki", "proposer", str(notes))
    assert resultat.exit_code == 0, sortie(resultat)
    assert "brouillon" in resultat.stdout
    assert "valider" in resultat.stdout          # dit quoi faire ensuite

    resultat = cli("anki", "ls")
    assert resultat.exit_code == 0
    assert "brouillon" in resultat.stdout


def test_cli_proposer_sans_le_module_llm(cli, base, notes, monkeypatch):
    """llm.py supprime du disque : message actionnable, jamais une trace.

    Le CLI n'importe pas `llm` — sinon il echouerait au chargement de la
    commande, avant d'avoir pu rattraper quoi que ce soit.
    """
    import builtins

    vrai_import = builtins.__import__

    def sans_llm(nom, globals=None, locals=None, fromlist=(), level=0):
        if nom == "prepa.llm" or (nom == "prepa" and "llm" in (fromlist or ())):
            raise ImportError("prepa.llm supprime")
        return vrai_import(nom, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", sans_llm)
    resultat = cli("anki", "proposer", str(notes))
    monkeypatch.undo()
    assert resultat.exit_code == 1
    texte = sortie(resultat)
    assert "prepa.llm" in texte and "introuvable" in texte
    assert "Traceback" not in texte


def test_les_autres_commandes_anki_ignorent_llm(cli, base, notes, monkeypatch):
    """Seul `proposer` a besoin du LLM ; le reste du module s'en passe."""
    import builtins

    vrai_import = builtins.__import__

    def sans_llm(nom, globals=None, locals=None, fromlist=(), level=0):
        if nom == "prepa.llm" or (nom == "prepa" and "llm" in (fromlist or ())):
            raise ImportError("prepa.llm supprime")
        return vrai_import(nom, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", sans_llm)
    codes = [cli("anki", "ls").exit_code, cli("anki", "valider").exit_code]
    monkeypatch.undo()
    assert codes == [0, 0]


def test_le_cli_anki_nimporte_pas_llm():
    """La garantie structurelle du test precedent."""
    source = (RACINE_ANKI / "__init__.py").read_text(encoding="utf-8")
    assert "llm" not in source


def test_cli_proposer_sans_cle(cli, notes, monkeypatch, cache_llm):
    """Sans ANTHROPIC_API_KEY : message actionnable, code non nul, aucune trace."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    resultat = cli("anki", "proposer", str(notes))
    assert resultat.exit_code == 1
    texte = sortie(resultat)
    assert "ANTHROPIC_API_KEY" in texte
    assert "Traceback" not in texte


def test_cli_export_sans_validation(cli, base, notes, monkeypatch, cache_llm, tmp_path):
    monkeypatch.setattr(llm, "_client", lambda: _client_fixe())
    cli("anki", "proposer", str(notes))
    cible = tmp_path / "s.apkg"
    resultat = cli("anki", "export", "--deck", "MPSI", "-o", str(cible))
    assert resultat.exit_code == 1
    assert "aucune carte validee" in sortie(resultat)
    assert not cible.exists()


def test_cli_parcours_complet(cli, base, notes, monkeypatch, cache_llm, tmp_path):
    """Le chemin nominal, de bout en bout, par le CLI."""
    monkeypatch.setattr(llm, "_client", lambda: _client_fixe())
    cli("anki", "proposer", str(notes))
    monkeypatch.setattr("builtins.input", Entree(["v", "v", "r"]))
    resultat = cli("anki", "valider")
    assert resultat.exit_code == 0, sortie(resultat)

    cible = tmp_path / "MPSI.apkg"
    resultat = cli("anki", "export", "--deck", "MPSI::Maths", "-o", str(cible))
    assert resultat.exit_code == 0, sortie(resultat)
    assert _notes_du_paquet(cible) == 2          # la rejetee n'y est pas


def test_cli_ls_vide(cli, base):
    resultat = cli("anki", "ls")
    assert resultat.exit_code == 0
    assert "aucune carte" in resultat.stdout


def test_cli_ls_statut_inconnu(cli, base):
    resultat = cli("anki", "ls", "--statut", "nimportequoi")
    assert resultat.exit_code == 1
    assert "statut inconnu" in sortie(resultat)


def test_cli_valider_sans_brouillon(cli, base):
    resultat = cli("anki", "valider")
    assert resultat.exit_code == 0
    assert "aucun brouillon" in resultat.stdout
