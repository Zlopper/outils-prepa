"""anglais : flux, digest, vocabulaire non represente, fiche markdown.

Le reseau n'est jamais atteint : `feedparser.parse` et le client LLM sont
remplaces. Ce qui est teste, c'est tout ce qui les entoure.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from prepa import db, llm
from prepa.anglais import logique
from conftest import sortie


class FauxBloc:
    type = "text"

    def __init__(self, texte):
        self.text = texte


class FausseReponse:
    def __init__(self, charge):
        self.content = [FauxBloc(json.dumps(charge))]
        self.stop_reason = "end_turn"
        self.stop_details = None
        self.usage = type("U", (), {"input_tokens": 1100, "output_tokens": 2000})()


ANALYSE = {
    "vocabulaire": [
        {"terme": "lawsuit", "traduction": "action en justice", "contexte": "a lawsuit against"},
        {"terme": "pending", "traduction": "en instance", "contexte": "action is pending"},
    ],
    "faits": [{"chiffre": "3.2", "unite": "%", "description": "inflation annuelle"}],
}

TEXTE_LONG = "Some english prose about a lawsuit that is pending. " * 12   # > TEXTE_MINIMUM


def _entree(titre, lien, resume=TEXTE_LONG, publie="Fri, 28 Aug 2026 04:00:48 GMT"):
    return {"title": titre, "link": lien, "summary": resume, "published": publie}


class FauxFlux:
    def __init__(self, titre, entrees):
        self.feed = {"title": titre}
        self.entries = entrees


@pytest.fixture()
def faux_reseau(monkeypatch, cache_llm):
    """Remplace feedparser et le client LLM. Garde tout le reste de llm.py."""
    etat = {"appels": 0, "analyse": ANALYSE, "flux": {}}

    class Client:
        def __init__(self):
            self.messages = self

        def create(self, **kwargs):
            etat["appels"] += 1
            return FausseReponse(etat["analyse"])

    monkeypatch.setattr(llm, "_client", lambda: Client())

    faux_module = type("M", (), {
        "parse": staticmethod(lambda url: etat["flux"].get(url, FauxFlux(url, []))),
    })
    monkeypatch.setattr(logique, "_feedparser", lambda: faux_module)
    return etat


@pytest.fixture()
def config(tmp_path, monkeypatch):
    dossier = tmp_path / "conf" / "prepa"
    dossier.mkdir(parents=True)
    (dossier / "config.toml").write_text(
        '[anglais]\nflux = ["https://a.example/rss", "https://b.example/rss"]\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "conf"))
    return dossier / "config.toml"


def _peupler(etat, a=2, b=2):
    etat["flux"]["https://a.example/rss"] = FauxFlux(
        "Source A", [_entree(f"Titre A{i}", f"https://a.example/{i}") for i in range(a)])
    etat["flux"]["https://b.example/rss"] = FauxFlux(
        "Source B", [_entree(f"Titre B{i}", f"https://b.example/{i}") for i in range(b)])


# --- Semaine et configuration -------------------------------------------

def test_semaine_courante():
    assert logique.semaine_courante(date(2026, 9, 15)) == "2026-W38"
    assert logique.semaine_courante(date(2026, 1, 1)) == "2026-W01"


def test_flux_absents(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with pytest.raises(logique.ErreurAnglais) as capture:
        logique.flux_configures()
    message = str(capture.value)
    assert "aucun flux configure" in message
    assert "config.toml" in message and "[anglais]" in message


def test_flux_mal_formes(tmp_path, monkeypatch):
    dossier = tmp_path / "prepa"
    dossier.mkdir()
    (dossier / "config.toml").write_text('[anglais]\nflux = 3\n', encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with pytest.raises(logique.ErreurAnglais) as capture:
        logique.flux_configures()
    assert "liste d'URL" in str(capture.value)


def test_les_flux_ne_sont_jamais_en_dur():
    """Une URL peut figurer dans un message d'exemple, jamais comme valeur.

    On cherche donc une URL *utilisee* — element de liste, membre de tuple,
    valeur affectee — et non toute chaine contenant `http`.
    """
    import ast

    arbre = ast.parse(open(logique.__file__, encoding="utf-8").read())
    for noeud in ast.walk(arbre):
        if isinstance(noeud, (ast.List, ast.Tuple, ast.Set)):
            for element in noeud.elts:
                if isinstance(element, ast.Constant) and isinstance(element.value, str):
                    assert not element.value.startswith("http"), element.value
        if isinstance(noeud, ast.Assign) and isinstance(noeud.value, ast.Constant):
            if isinstance(noeud.value.value, str):
                assert not noeud.value.value.startswith("http"), noeud.value.value


def test_flux_lus_depuis_la_configuration(config):
    assert logique.flux_configures() == ["https://a.example/rss", "https://b.example/rss"]


# --- Recuperation --------------------------------------------------------

def test_recuperation_alterne_les_sources(base, faux_reseau, config):
    """Un flux prolixe ne doit pas fournir les trois articles de la semaine."""
    _peupler(faux_reseau, a=5, b=5)
    articles = logique.recuperer(base, logique.flux_configures(), 3)
    assert [a["source"] for a in articles] == ["Source A", "Source B", "Source A"]


def test_un_article_deja_traite_est_ignore(base, faux_reseau, config):
    _peupler(faux_reseau)
    digest_id = logique._creer_digest(base, "2026-W01")
    logique._inserer_article(base, digest_id, "t", "https://a.example/0", "S", None, "r", [])
    articles = logique.recuperer(base, logique.flux_configures(), 3)
    assert "https://a.example/0" not in [a["url"] for a in articles]


def test_un_resume_trop_court_est_ecarte(base, faux_reseau, config):
    """Un flux RSS ne livre pas l'article : trois phrases n'ont rien a extraire."""
    faux_reseau["flux"]["https://a.example/rss"] = FauxFlux("Source A", [
        _entree("Court", "https://a.example/court", resume="Deux mots."),
        _entree("Long", "https://a.example/long"),
    ])
    faux_reseau["flux"]["https://b.example/rss"] = FauxFlux("Source B", [])
    articles = logique.recuperer(base, logique.flux_configures(), 3)
    assert [a["url"] for a in articles] == ["https://a.example/long"]


def test_les_balises_html_sont_retirees(base, faux_reseau, config):
    contenu = "<p>Some <b>english</b> prose about a lawsuit. </p>" * 14
    faux_reseau["flux"]["https://a.example/rss"] = FauxFlux(
        "A", [_entree("T", "https://a.example/1", resume=contenu)])
    faux_reseau["flux"]["https://b.example/rss"] = FauxFlux("B", [])
    (article,) = logique.recuperer(base, logique.flux_configures(), 1)
    assert "<p>" not in article["texte"] and "<b>" not in article["texte"]
    assert "english" in article["texte"]


def test_les_entites_html_sont_decodees(base, faux_reseau, config):
    contenu = "The company&#8217;s lawsuit &amp; its consequences are pending. " * 8
    faux_reseau["flux"]["https://a.example/rss"] = FauxFlux(
        "A", [_entree("T", "https://a.example/1", resume=contenu)])
    faux_reseau["flux"]["https://b.example/rss"] = FauxFlux("B", [])
    (article,) = logique.recuperer(base, logique.flux_configures(), 1)
    assert "&amp;" not in article["texte"] and "&" in article["texte"]


def test_une_entree_sans_lien_est_ignoree(base, faux_reseau, config):
    faux_reseau["flux"]["https://a.example/rss"] = FauxFlux("A", [
        {"title": "sans lien", "summary": TEXTE_LONG},
        _entree("avec lien", "https://a.example/ok"),
    ])
    faux_reseau["flux"]["https://b.example/rss"] = FauxFlux("B", [])
    articles = logique.recuperer(base, logique.flux_configures(), 3)
    assert [a["url"] for a in articles] == ["https://a.example/ok"]


# --- Digest --------------------------------------------------------------

def test_digest_complet(base, faux_reseau, config, tmp_path):
    _peupler(faux_reseau)
    bilan = logique.produire(base, "2026-W38", 2, dossier=tmp_path)
    assert bilan["semaine"] == "2026-W38"
    assert len(bilan["articles"]) == 2
    assert bilan["mots"] == 2 and bilan["faits"] == 2
    assert base.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 2


def test_les_cartes_naissent_en_brouillon(base, faux_reseau, config, tmp_path):
    """Meme cycle que les cartes du module anki, meme verrou."""
    _peupler(faux_reseau)
    logique.produire(base, "2026-W38", 1, dossier=tmp_path)
    statuts = {l["statut"] for l in db.lignes(base, "SELECT statut FROM cartes")}
    assert statuts == {"brouillon"}
    assert db.une_ligne(base, "SELECT type_carte FROM cartes")["type_carte"] == "vocabulaire"


def test_le_digest_nexporte_aucun_paquet(base, faux_reseau, config, tmp_path):
    _peupler(faux_reseau)
    logique.produire(base, "2026-W38", 2, dossier=tmp_path)
    assert not list(tmp_path.glob("*.apkg"))


def test_un_mot_deja_vu_nest_pas_represente(base, faux_reseau, config, tmp_path):
    """La raison d'etre d'un digest hebdomadaire : ne pas rabacher."""
    _peupler(faux_reseau, a=4, b=4)
    premier = logique.produire(base, "2026-W38", 1, dossier=tmp_path)
    assert premier["mots"] == 2 and premier["deja_vus"] == 0

    second = logique.produire(base, "2026-W39", 1, dossier=tmp_path)
    assert second["mots"] == 0 and second["deja_vus"] == 2
    assert base.execute("SELECT COUNT(*) FROM vocabulaire").fetchone()[0] == 2


def test_un_mot_ne_se_repete_pas_dans_un_meme_digest(base, faux_reseau, config, tmp_path):
    """Deux articles du meme digest qui donnent le meme mot : une seule entree."""
    _peupler(faux_reseau, a=4, b=4)
    bilan = logique.produire(base, "2026-W38", 2, dossier=tmp_path)
    assert bilan["mots"] == 2 and bilan["deja_vus"] == 2
    assert base.execute("SELECT COUNT(*) FROM vocabulaire").fetchone()[0] == 2


def test_la_casse_ne_cree_pas_de_doublon(base, faux_reseau, config, tmp_path):
    """« Sluggish » et « sluggish » sont le meme mot."""
    _peupler(faux_reseau, a=4, b=4)
    logique.produire(base, "2026-W38", 1, dossier=tmp_path)
    faux_reseau["analyse"] = {"vocabulaire": [
        {"terme": "LAWSUIT", "traduction": "x", "contexte": "y"},
        {"terme": "Pending", "traduction": "x", "contexte": "y"},
    ], "faits": []}
    bilan = logique.produire(base, "2026-W39", 1, dossier=tmp_path)
    assert bilan["mots"] == 0 and bilan["deja_vus"] == 2


def test_un_digest_deja_produit_est_refuse(base, faux_reseau, config, tmp_path):
    _peupler(faux_reseau, a=4, b=4)
    logique.produire(base, "2026-W38", 1, dossier=tmp_path)
    with pytest.raises(logique.ErreurAnglais) as capture:
        logique.produire(base, "2026-W38", 1, dossier=tmp_path)
    assert "existe deja" in str(capture.value)


def test_aucun_article_exploitable(base, faux_reseau, config, tmp_path):
    with pytest.raises(logique.ErreurAnglais) as capture:
        logique.produire(base, "2026-W38", 3, dossier=tmp_path)
    message = str(capture.value)
    assert "aucun article inedit" in message
    assert "RSS" in message                     # explique pourquoi
    assert base.execute("SELECT COUNT(*) FROM digests").fetchone()[0] == 0


def test_les_erreurs_du_llm_ressortent_en_erreur_du_module(base, faux_reseau, config,
                                                           tmp_path, monkeypatch):
    """Le CLI ne connait que `ErreurAnglais` : la traduction se fait ici."""
    _peupler(faux_reseau)

    def indisponible():
        raise llm.LLMIndisponible("ANTHROPIC_API_KEY n'est pas definie")

    monkeypatch.setattr(llm, "_client", indisponible)
    with pytest.raises(logique.ErreurAnglais) as capture:
        logique.produire(base, "2026-W38", 1, dossier=tmp_path)
    assert "ANTHROPIC_API_KEY" in str(capture.value)


def test_un_accord_requis_ressort_aussi_en_erreur_du_module(base, faux_reseau, config,
                                                            tmp_path):
    """Un article enorme doit dire `--oui`, pas remonter une exception du LLM."""
    enorme = "Some english prose about a lawsuit that is pending. " * 6_000
    faux_reseau["flux"]["https://a.example/rss"] = FauxFlux(
        "A", [_entree("Enorme", "https://a.example/gros", resume=enorme)])
    faux_reseau["flux"]["https://b.example/rss"] = FauxFlux("B", [])
    with pytest.raises(logique.ErreurAnglais) as capture:
        logique.produire(base, "2026-W38", 1, dossier=tmp_path)
    assert "--oui" in str(capture.value)


def test_le_cache_du_llm_joue(base, faux_reseau, config, tmp_path):
    """Deux articles au texte identique ne sont analyses qu'une fois."""
    meme = TEXTE_LONG
    faux_reseau["flux"]["https://a.example/rss"] = FauxFlux("A", [
        _entree("Un", "https://a.example/1", resume=meme),
        _entree("Deux", "https://a.example/2", resume=meme),
    ])
    faux_reseau["flux"]["https://b.example/rss"] = FauxFlux("B", [])
    logique.produire(base, "2026-W38", 2, dossier=tmp_path)
    assert faux_reseau["appels"] == 1


# --- Fiche ---------------------------------------------------------------

def test_la_fiche_est_ecrite(base, faux_reseau, config, tmp_path):
    _peupler(faux_reseau)
    bilan = logique.produire(base, "2026-W38", 2, dossier=tmp_path)
    fiche = tmp_path / "digest-2026-W38.md"
    assert fiche.exists() and bilan["fiche"] == str(fiche)
    texte = fiche.read_text(encoding="utf-8")
    assert "# Digest — semaine 2026-W38" in texte
    assert "Titre A0" in texte
    assert "lawsuit" in texte and "action en justice" in texte
    assert "3.2 %" in texte and "inflation annuelle" in texte
    assert "https://a.example/0" in texte


def test_la_fiche_cite_le_contexte(base, faux_reseau, config, tmp_path):
    _peupler(faux_reseau)
    logique.produire(base, "2026-W38", 1, dossier=tmp_path)
    texte = (tmp_path / "digest-2026-W38.md").read_text(encoding="utf-8")
    assert "> a lawsuit against" in texte


def test_la_fiche_se_refait_sans_rappeler_le_modele(base, faux_reseau, config, tmp_path):
    _peupler(faux_reseau)
    logique.produire(base, "2026-W38", 2, dossier=tmp_path)
    avant = faux_reseau["appels"]
    autre = tmp_path / "ailleurs"
    chemin = logique.ecrire_fiche(base, 1, "2026-W38", autre)
    assert chemin.exists()
    assert faux_reseau["appels"] == avant       # rien n'est reparti sur le reseau


def test_digest_de(base, faux_reseau, config, tmp_path):
    _peupler(faux_reseau)
    logique.produire(base, "2026-W38", 1, dossier=tmp_path)
    assert logique.digest_de(base, "2026-W38")["semaine"] == "2026-W38"
    assert logique.digest_de(base, "2026-W01") is None


def test_la_semaine_est_validee_par_le_schema(base):
    import sqlite3

    with pytest.raises(sqlite3.IntegrityError):
        base.execute("INSERT INTO digests (semaine) VALUES ('septembre')")
    with pytest.raises(sqlite3.IntegrityError):
        base.execute("INSERT INTO digests (semaine) VALUES ('2026-38')")


# --- CLI -----------------------------------------------------------------

def test_cli_digest(cli, base, faux_reseau, config, tmp_path):
    _peupler(faux_reseau)
    resultat = cli("anglais", "digest", "--semaine", "2026-W38", "-n", "2",
                   "-o", str(tmp_path))
    assert resultat.exit_code == 0, sortie(resultat)
    assert "2 article(s)" in resultat.stdout
    assert "brouillon" in resultat.stdout
    assert "valider" in resultat.stdout          # dit quoi faire ensuite


def test_cli_digest_sans_flux(cli, base, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "vide"))
    resultat = cli("anglais", "digest")
    assert resultat.exit_code == 1
    assert "aucun flux configure" in sortie(resultat)


def test_cli_ls_et_vocab(cli, base, faux_reseau, config, tmp_path):
    _peupler(faux_reseau)
    cli("anglais", "digest", "--semaine", "2026-W38", "-n", "1", "-o", str(tmp_path))
    assert "2026-W38" in cli("anglais", "ls").stdout
    assert "lawsuit" in cli("anglais", "vocab").stdout


def test_cli_ls_vide(cli, base):
    assert "aucun digest" in cli("anglais", "ls").stdout


def test_cli_vocab_vide(cli, base):
    assert "aucun vocabulaire" in cli("anglais", "vocab").stdout


def test_cli_fiche_semaine_inconnue(cli, base):
    resultat = cli("anglais", "fiche", "2026-W01")
    assert resultat.exit_code == 1
    assert "aucun digest" in sortie(resultat)
