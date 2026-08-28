"""llm.py : cle absente, cache, garde-fou de cout, journal.

L'appel reseau lui-meme n'est jamais joue : un faux client est injecte a sa
place. Ce qui est teste ici, c'est tout ce qui entoure l'appel — et notamment
qu'un prompt corrige ne resserve pas les anciennes reponses.
"""

from __future__ import annotations

import json

import pytest

from prepa import db, llm
from conftest import sortie


class FauxUsage:
    input_tokens = 100
    output_tokens = 50


class FauxBloc:
    type = "text"

    def __init__(self, texte):
        self.text = texte


class FausseReponse:
    def __init__(self, charge, stop_reason="end_turn"):
        self.content = [FauxBloc(json.dumps(charge))]
        self.stop_reason = stop_reason
        self.stop_details = None
        self.usage = FauxUsage()


class FauxClient:
    """Compte les appels et rend une reponse fixe. Aucun reseau."""

    def __init__(self, charge=None, stop_reason="end_turn"):
        self.charge = charge if charge is not None else {"cartes": []}
        self.stop_reason = stop_reason
        self.appels = []
        self.messages = self

    def create(self, **kwargs):
        self.appels.append(kwargs)
        return FausseReponse(self.charge, self.stop_reason)


@pytest.fixture()
def faux(monkeypatch):
    client = FauxClient()
    monkeypatch.setattr(llm, "_client", lambda: client)
    return client


CARTES = {"cartes": [
    {"type_carte": "theoreme_hypotheses", "recto": "Rolle ?", "verso": "f continue"},
]}


# --- Absence de cle ------------------------------------------------------

def test_sans_cle_message_actionnable(monkeypatch, cache_llm, base):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(llm.LLMIndisponible) as capture:
        llm.decouper_en_cartes("des notes de cours")
    message = str(capture.value)
    assert "ANTHROPIC_API_KEY" in message
    assert "export" in message                  # dit quoi faire
    assert "config.toml" in message             # dit pourquoi pas ailleurs


def test_la_cle_ne_vient_jamais_de_la_configuration(monkeypatch, tmp_path, cache_llm, base):
    """Une cle posee dans config.toml ne doit pas etre utilisee."""
    config = tmp_path / "prepa"
    config.mkdir(parents=True)
    (config / "config.toml").write_text('[llm]\napi_key = "sk-ant-piege"\n')
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    # La configuration est bien lisible et contient bien la cle...
    assert db.lire_config()["llm"]["api_key"] == "sk-ant-piege"
    # ...et pourtant l'appel echoue, parce que llm.py ne la regarde pas.
    with pytest.raises(llm.LLMIndisponible):
        llm.decouper_en_cartes("des notes")
    source = open(llm.__file__, encoding="utf-8").read()
    assert "lire_config" not in source and "chemin_config" not in source


def test_sans_bibliotheque(monkeypatch, cache_llm, base):
    """`anthropic` absent : message actionnable, pas une ImportError nue."""
    import builtins

    vrai_import = builtins.__import__

    def refuser(nom, *args, **kwargs):
        if nom == "anthropic":
            raise ImportError("absent")
        return vrai_import(nom, *args, **kwargs)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(builtins, "__import__", refuser)
    with pytest.raises(llm.LLMIndisponible) as capture:
        llm.decouper_en_cartes("des notes")
    assert "pip install" in str(capture.value)


# --- Cache ---------------------------------------------------------------

def test_deux_appels_identiques_un_seul_reseau(faux, cache_llm, base):
    faux.charge = CARTES
    premier = llm.decouper_en_cartes("meme texte", contexte="m7")
    second = llm.decouper_en_cartes("meme texte", contexte="m7")
    assert premier == second
    assert len(faux.appels) == 1                # le second n'est pas parti


def test_le_journal_marque_le_second_appel_comme_cache(faux, cache_llm, base):
    faux.charge = CARTES
    llm.decouper_en_cartes("meme texte")
    llm.decouper_en_cartes("meme texte")
    lignes = db.lignes(base, "SELECT * FROM llm_appels ORDER BY id")
    assert len(lignes) == 2
    assert lignes[0]["cache_hit"] == 0 and lignes[1]["cache_hit"] == 1
    assert lignes[0]["tokens_in"] == 100 and lignes[0]["tokens_out"] == 50
    assert lignes[1]["tokens_in"] is None       # un cache ne consomme rien
    assert lignes[0]["modele"] == llm.MODELE


def test_un_contenu_different_rappelle(faux, cache_llm, base):
    faux.charge = CARTES
    llm.decouper_en_cartes("texte A")
    llm.decouper_en_cartes("texte B")
    assert len(faux.appels) == 2


def test_un_contexte_different_rappelle(faux, cache_llm, base):
    """Les memes notes sous deux chapitres ne donnent pas les memes cartes."""
    faux.charge = CARTES
    llm.decouper_en_cartes("meme texte", contexte="m7")
    llm.decouper_en_cartes("meme texte", contexte="m12")
    assert len(faux.appels) == 2


def test_changer_un_caractere_du_prompt_invalide_le_cache(faux, cache_llm, base, monkeypatch):
    """Le point qui compte.

    Si le texte du prompt n'entrait pas dans la cle, corriger un prompt
    resservirait silencieusement les anciennes cartes : rien ne planterait,
    rien ne signalerait quoi que ce soit, et les cartes seraient celles de la
    version fautive du prompt.
    """
    faux.charge = CARTES
    original = llm.lire_prompt("decouper_en_cartes")
    llm.decouper_en_cartes("des notes")
    assert len(faux.appels) == 1

    # Un seul caractere ajoute, rien d'autre ne bouge.
    monkeypatch.setattr(llm, "lire_prompt", lambda nom: original + ".")
    llm.decouper_en_cartes("des notes")
    assert len(faux.appels) == 2, "le prompt corrige a resservi la reponse en cache"

    # Et le prompt d'origine retrouve bien son entree de cache : la nouvelle
    # version n'a pas ecrase l'ancienne, les deux coexistent.
    monkeypatch.setattr(llm, "lire_prompt", lambda nom: original)
    llm.decouper_en_cartes("des notes")
    assert len(faux.appels) == 2


def test_la_cle_de_cache_depend_des_trois_composantes():
    base_cle = llm.cle_cache("contenu", "prompt", "modele")
    assert base_cle != llm.cle_cache("contenu!", "prompt", "modele")
    assert base_cle != llm.cle_cache("contenu", "prompt!", "modele")
    assert base_cle != llm.cle_cache("contenu", "prompt", "modele!")
    assert base_cle == llm.cle_cache("contenu", "prompt", "modele")


def test_la_cle_ne_confond_pas_deux_decoupages(faux):
    """« ab » + « c » et « a » + « bc » doivent donner des cles differentes."""
    assert llm.cle_cache("ab", "c", "m") != llm.cle_cache("a", "bc", "m")


def test_un_cache_corrompu_est_ignore(faux, cache_llm, base):
    faux.charge = CARTES
    llm.decouper_en_cartes("des notes")
    for fichier in cache_llm.glob("*.json"):
        fichier.write_text("ceci n'est pas du json")
    llm.decouper_en_cartes("des notes")
    assert len(faux.appels) == 2                # rappele sans bruit


def test_le_cache_annonce_quil_sert(faux, cache_llm, base):
    faux.charge = CARTES
    lignes = []
    llm.decouper_en_cartes("des notes", sortie=lignes.append)
    llm.decouper_en_cartes("des notes", sortie=lignes.append)
    assert any("cache" in ligne for ligne in lignes)


# --- Garde-fou de cout ---------------------------------------------------

def test_annonce_avant_envoi(faux, cache_llm, base):
    faux.charge = CARTES
    lignes = []
    llm.decouper_en_cartes("x" * 500, sortie=lignes.append)
    annonce = " ".join(lignes)
    assert llm.MODELE in annonce
    assert "500 caracteres" in annonce
    assert "centime" in annonce                 # le cout, pas seulement la taille


def _envoi_couteux() -> str:
    """Un contenu dont le cout estime depasse le seuil."""
    taille = 1_000
    while llm.estimer_cout("x" * taille, "decouper_en_cartes") <= llm.SEUIL_CENTIMES:
        taille *= 2
        assert taille < 10_000_000, "le seuil n'est jamais atteint"
    return "x" * taille


def test_au_dela_du_seuil_il_faut_dire_oui(faux, cache_llm, base):
    with pytest.raises(llm.AccordRequis) as capture:
        llm.decouper_en_cartes(_envoi_couteux())
    message = str(capture.value)
    assert "--oui" in message
    assert "centimes" in message                # le seuil parle en argent
    assert not faux.appels                      # rien n'est parti


def test_avec_oui_l_envoi_passe(faux, cache_llm, base):
    faux.charge = CARTES
    llm.decouper_en_cartes(_envoi_couteux(), oui=True)
    assert len(faux.appels) == 1


def test_un_chapitre_long_passe_sans_friction(faux, cache_llm, base):
    """30 000 caracteres, soit un tres long chapitre : aucun accord demande."""
    faux.charge = CARTES
    assert llm.estimer_cout("x" * 30_000, "decouper_en_cartes") <= llm.SEUIL_CENTIMES
    llm.decouper_en_cartes("x" * 30_000)
    assert len(faux.appels) == 1


def test_un_cache_ne_compte_pas_dans_le_garde_fou(faux, cache_llm, base):
    """Une reponse deja payee ne redemande pas d'accord : elle ne coute rien."""
    faux.charge = CARTES
    gros = _envoi_couteux()
    llm.decouper_en_cartes(gros, oui=True)
    llm.decouper_en_cartes(gros)                # sans --oui, et ca passe
    assert len(faux.appels) == 1


# --- Reponses aberrantes -------------------------------------------------

def test_contenu_vide_refuse(faux, cache_llm, base):
    with pytest.raises(llm.ReponseInutilisable):
        llm.decouper_en_cartes("   \n  ")
    assert not faux.appels


def test_refus_du_modele(monkeypatch, cache_llm, base):
    client = FauxClient(CARTES, stop_reason="refusal")
    monkeypatch.setattr(llm, "_client", lambda: client)
    with pytest.raises(llm.ReponseInutilisable) as capture:
        llm.decouper_en_cartes("des notes")
    assert "refus" in str(capture.value).lower()


def test_reponse_tronquee(monkeypatch, cache_llm, base):
    client = FauxClient(CARTES, stop_reason="max_tokens")
    monkeypatch.setattr(llm, "_client", lambda: client)
    with pytest.raises(llm.ReponseInutilisable) as capture:
        llm.decouper_en_cartes("des notes")
    assert "tronquee" in str(capture.value)


def test_json_invalide(monkeypatch, cache_llm, base):
    class Casse(FauxClient):
        def create(self, **kwargs):
            self.appels.append(kwargs)
            reponse = FausseReponse({})
            reponse.content = [FauxBloc("ceci n'est pas du json")]
            return reponse

    client = Casse()
    monkeypatch.setattr(llm, "_client", lambda: client)
    with pytest.raises(llm.ReponseInutilisable):
        llm.decouper_en_cartes("des notes")
    assert not list(cache_llm.glob("*.json")) if cache_llm.exists() else True


def test_les_cartes_vides_sont_ecartees(monkeypatch, cache_llm, base):
    charge = {"cartes": [
        {"type_carte": "theoreme_demo", "recto": "  ", "verso": "quelque chose"},
        {"type_carte": "theoreme_demo", "recto": "vraie question", "verso": "vraie reponse"},
    ]}
    client = FauxClient(charge)
    monkeypatch.setattr(llm, "_client", lambda: client)
    assert len(llm.decouper_en_cartes("des notes")) == 1


# --- Forme de l'appel ----------------------------------------------------

def test_l_appel_a_la_forme_attendue(faux, cache_llm, base):
    faux.charge = CARTES
    llm.decouper_en_cartes("des notes", contexte="m7 Suites")
    (appel,) = faux.appels
    assert appel["model"] == llm.MODELE
    assert appel["model"] == "claude-sonnet-5"
    assert appel["thinking"] == {"type": "adaptive"}
    assert appel["output_config"]["format"]["type"] == "json_schema"
    assert appel["system"] == llm.lire_prompt("decouper_en_cartes")
    assert "m7 Suites" in appel["messages"][0]["content"]
    assert "budget_tokens" not in json.dumps(appel, default=str)


def test_les_prompts_sont_des_fichiers():
    """Aucun prompt n'est ecrit dans le code Python."""
    dossier = llm.dossier_prompts()
    assert (dossier / "decouper_en_cartes.txt").is_file()
    assert (dossier / "analyser_article.txt").is_file()
    source = open(llm.__file__, encoding="utf-8").read()
    assert "Tu decoupes" not in source


def test_analyser_article(faux, cache_llm, base):
    faux.charge = {
        "vocabulaire": [{"terme": "sluggish", "traduction": "atone", "contexte": "..."}],
        "faits": [{"chiffre": "3.2", "unite": "%", "description": "inflation"}],
    }
    resultat = llm.analyser_article("an english article")
    assert resultat["vocabulaire"][0]["terme"] == "sluggish"
    assert resultat["faits"][0]["unite"] == "%"


# --- Estimation de cout --------------------------------------------------

def test_l_estimation_colle_a_la_mesure_reelle():
    """Calibree sur un appel reel : 547 caracteres, 1181 + 750 tokens, 0,99 centime."""
    reel = llm.cout_reel("claude-sonnet-5", 1181, 750)
    estime = llm.estimer_cout("x" * 547, "decouper_en_cartes", "claude-sonnet-5")
    assert abs(estime - reel) / reel < 0.15     # 15 % d'ecart au plus


def test_l_estimation_croit_avec_la_taille():
    petit = llm.estimer_cout("x" * 1_000, "decouper_en_cartes")
    grand = llm.estimer_cout("x" * 100_000, "decouper_en_cartes")
    assert grand > petit * 3


def test_l_estimation_depend_du_modele():
    contenu = "x" * 10_000
    opus = llm.estimer_cout(contenu, "decouper_en_cartes", "claude-opus-5")
    sonnet = llm.estimer_cout(contenu, "decouper_en_cartes", "claude-sonnet-5")
    haiku = llm.estimer_cout(contenu, "decouper_en_cartes", "claude-haiku-4-5")
    assert opus > sonnet > haiku


def test_un_modele_inconnu_ne_plante_pas():
    assert llm.estimer_cout("x" * 100, "decouper_en_cartes", "modele-inexistant") > 0


def test_resume_de_cout(faux, cache_llm, base):
    faux.charge = CARTES
    llm.decouper_en_cartes("des notes")
    llm.decouper_en_cartes("des notes")          # cache
    resume = llm.resume_cout(base)
    assert resume["appels"] == 2 and resume["caches"] == 1 and resume["reseau"] == 1
    assert resume["tokens_in"] == 100 and resume["tokens_out"] == 50
    assert resume["centimes"] == pytest.approx(llm.cout_reel(llm.MODELE, 100, 50))


def test_resume_de_cout_vide(base):
    resume = llm.resume_cout(base)
    assert resume["appels"] == 0 and resume["centimes"] == 0


def test_cli_cout(cli, base, faux, cache_llm):
    faux.charge = CARTES
    llm.decouper_en_cartes("des notes")
    resultat = cli("cout")
    assert resultat.exit_code == 0, sortie(resultat)
    assert "decouper_en_cartes" in resultat.stdout
    assert "centimes" in resultat.stdout


def test_cli_cout_sans_appel(cli, base):
    resultat = cli("cout")
    assert resultat.exit_code == 0
    assert "aucun appel" in resultat.stdout
