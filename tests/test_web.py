"""Le serveur : jeton, routage, fichiers statiques, et les trois vues.

Le serveur est lance pour de vrai sur un port libre, et interroge par HTTP.
Un faux serveur en memoire ne prouverait ni le jeton, ni les codes de retour,
ni le refus des chemins remontants.
"""

from __future__ import annotations

import json
import socket
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from prepa import db


def _port_libre() -> int:
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return prise.getsockname()[1]


@pytest.fixture()
def serveur_lance(base, chemin_db):
    """Un serveur reel, sur un port libre, arrete a la fin du test."""
    from prepa.web import serveur as module

    port = _port_libre()
    serveur = module.creer(port, "127.0.0.1")
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    try:
        yield {"port": port, "jeton": serveur.jeton, "base": base}
    finally:
        serveur.shutdown()
        serveur.server_close()
        fil.join(timeout=5)


def appeler(serveur_lance, chemin, corps=None, jeton=True, methode=None, brut=None):
    """Retourne (code, charge). Ne leve pas sur un code d'erreur."""
    url = f"http://127.0.0.1:{serveur_lance['port']}{chemin}"
    donnees = None
    entetes = {}
    if jeton is True:
        entetes["X-Jeton"] = serveur_lance["jeton"]
    elif isinstance(jeton, str):
        entetes["X-Jeton"] = jeton
    if corps is not None:
        donnees = json.dumps(corps).encode("utf-8")
        entetes["Content-Type"] = "application/json"
    if brut is not None:
        donnees = brut
        entetes["Content-Type"] = "application/json"
    requete = urllib.request.Request(url, data=donnees, headers=entetes,
                                     method=methode or ("POST" if donnees else "GET"))
    try:
        with urllib.request.urlopen(requete, timeout=15) as reponse:
            return reponse.status, json.loads(reponse.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        contenu = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(contenu)
        except ValueError:
            return exc.code, contenu


def lire_page(serveur_lance, chemin, jeton=True):
    url = f"http://127.0.0.1:{serveur_lance['port']}{chemin}"
    entetes = {"X-Jeton": serveur_lance["jeton"]} if jeton else {}
    requete = urllib.request.Request(url, headers=entetes)
    try:
        with urllib.request.urlopen(requete, timeout=15) as reponse:
            return reponse.status, reponse.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


# --- Jeton ----------------------------------------------------------------

@pytest.mark.parametrize("chemin", ["/", "/app.js", "/style.css", "/api/carnet",
                                    "/api/chapitres", "/api/calcul/familles"])
def test_sans_jeton_tout_est_refuse(serveur_lance, chemin):
    """La page elle-meme est protegee, pas seulement l'API."""
    code, _ = lire_page(serveur_lance, chemin, jeton=False)
    assert code == 403


def test_un_mauvais_jeton_est_refuse(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/carnet", jeton="pas-le-bon")
    assert code == 403 and "jeton" in charge["erreur"]


def test_un_jeton_partiel_est_refuse(serveur_lance):
    """La comparaison est stricte : un prefixe valide ne passe pas."""
    code, _ = appeler(serveur_lance, "/api/carnet", jeton=serveur_lance["jeton"][:-1])
    assert code == 403


def test_le_jeton_passe_aussi_par_l_url(serveur_lance):
    code, _ = lire_page(serveur_lance, f"/?jeton={serveur_lance['jeton']}", jeton=False)
    assert code == 200


def test_la_premiere_visite_pose_un_cookie_de_jeton(serveur_lance):
    """Le navigateur ne peut munir d'un en-tete ni style.css ni un rechargement.

    Le jeton arrive par l'URL une fois ; le serveur le rejoue en cookie, et
    l'accepte ensuite sans en-tete X-Jeton.
    """
    base = f"http://127.0.0.1:{serveur_lance['port']}"
    requete = urllib.request.Request(f"{base}/?jeton={serveur_lance['jeton']}")
    with urllib.request.urlopen(requete, timeout=15) as reponse:
        cookie = reponse.headers.get("Set-Cookie")
    assert cookie and cookie.startswith(f"jeton={serveur_lance['jeton']};")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie

    valeur = cookie.split(";", 1)[0]
    for chemin in ("/style.css", "/app.js", "/"):
        r = urllib.request.Request(f"{base}{chemin}", headers={"Cookie": valeur})
        with urllib.request.urlopen(r, timeout=15) as reponse:
            assert reponse.status == 200, chemin


def test_un_cookie_de_jeton_invalide_est_refuse(serveur_lance):
    base = f"http://127.0.0.1:{serveur_lance['port']}"
    r = urllib.request.Request(f"{base}/style.css", headers={"Cookie": "jeton=faux"})
    try:
        urllib.request.urlopen(r, timeout=15)
        raise AssertionError("un cookie invalide aurait du etre refuse")
    except urllib.error.HTTPError as exc:
        assert exc.code == 403


def test_un_appel_par_en_tete_ne_pose_pas_de_cookie(serveur_lance):
    """Seule la visite avec le jeton dans l'URL pose le cookie ; pas l'API,
    qui s'authentifie deja par l'en-tete X-Jeton."""
    url = f"http://127.0.0.1:{serveur_lance['port']}/api/chapitres"
    requete = urllib.request.Request(url, headers={"X-Jeton": serveur_lance["jeton"]})
    with urllib.request.urlopen(requete, timeout=15) as reponse:
        assert reponse.status == 200
        assert reponse.headers.get("Set-Cookie") is None


def test_le_fichier_de_jeton_est_en_600(serveur_lance):
    from prepa.web import serveur as module

    chemin = module.chemin_jeton()
    assert chemin.is_file()
    assert oct(chemin.stat().st_mode)[-3:] == "600"


def test_chaque_demarrage_tire_un_jeton_neuf(chemin_db, base):
    from prepa.web import serveur as module

    premier = module.ecrire_jeton()
    second = module.ecrire_jeton()
    assert premier != second and len(premier) > 20


# --- Fichiers statiques ---------------------------------------------------

def test_la_page_est_servie(serveur_lance):
    code, contenu = lire_page(serveur_lance, "/")
    assert code == 200
    assert b"<title>" in contenu and b"app.js" in contenu


@pytest.mark.parametrize("chemin", [
    "/../../../etc/passwd",
    "/../serveur.py",
    "/../api.py",
    "/./../../db.py",
    "/static/../../__init__.py",
    "//etc/passwd",
    "/%2e%2e/%2e%2e/etc/passwd",
])
def test_aucun_fichier_hors_de_static(serveur_lance, chemin):
    """Aucune route ne lit un fichier arbitraire du disque."""
    code, contenu = lire_page(serveur_lance, chemin)
    assert code == 404, f"{chemin} a renvoye {code} : {contenu[:200]!r}"


def test_le_resolveur_refuse_ce_qui_sort_de_static(tmp_path):
    """Le controle porte sur le chemin resolu, liens symboliques compris."""
    from prepa.web import serveur as module

    assert module.resoudre_statique("/index.html") is not None
    assert module.resoudre_statique("/") is not None
    for interdit in ("/../serveur.py", "/../../pyproject.toml", "/../__init__.py"):
        assert module.resoudre_statique(interdit) is None


def test_un_lien_symbolique_sortant_est_refuse(tmp_path, monkeypatch):
    from prepa.web import serveur as module

    faux_static = tmp_path / "static"
    faux_static.mkdir()
    (tmp_path / "secret.txt").write_text("mot de passe", encoding="utf-8")
    (faux_static / "piege.txt").symlink_to(tmp_path / "secret.txt")
    monkeypatch.setattr(module, "STATIQUES", faux_static)
    assert module.resoudre_statique("/piege.txt") is None


# --- Routage et erreurs ---------------------------------------------------

def test_route_inconnue(serveur_lance):
    code, _ = appeler(serveur_lance, "/api/nexiste-pas")
    assert code == 404


def test_post_sur_une_route_get(serveur_lance):
    code, _ = appeler(serveur_lance, "/api/chapitres", corps={})
    assert code == 404


def test_corps_json_invalide(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/carnet", brut=b"ceci n'est pas du json")
    assert code == 400 and "JSON" in charge["erreur"]


def test_corps_qui_nest_pas_un_objet(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/carnet", brut=b'["une", "liste"]')
    assert code == 400 and "objet" in charge["erreur"]


def test_une_erreur_metier_devient_un_400_lisible(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/carnet?chap=inexistant")
    assert code == 400
    assert "chapitre inconnu" in charge["erreur"]
    assert "Traceback" not in charge["erreur"]


def test_un_parametre_non_numerique(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/carnet?nombre=beaucoup")
    assert code == 400 and "entier" in charge["erreur"]


# --- Carnet ---------------------------------------------------------------

def _chapitre(base):
    from prepa.chapitres import logique

    return logique.ajouter(base, "maths", 7, "Suites")


def test_noter_une_erreur_puis_la_voir(serveur_lance):
    _chapitre(serveur_lance["base"])
    code, erreur = appeler(serveur_lance, "/api/carnet", corps={
        "chap": "m7", "type": "calcul", "description": "signe oublie",
        "points": 2, "contexte": "DS", "date": "2026-03-15",
    })
    assert code == 200 and erreur["id"] == 1

    code, liste = appeler(serveur_lance, "/api/carnet")
    assert code == 200 and len(liste["erreurs"]) == 1
    assert liste["erreurs"][0]["description"] == "signe oublie"
    assert liste["erreurs"][0]["chapitre"] == "m7"


def test_l_erreur_apparait_dans_les_statistiques(serveur_lance):
    """Le parcours du critere B : noter, puis voir dans les stats."""
    _chapitre(serveur_lance["base"])
    appeler(serveur_lance, "/api/carnet", corps={
        "chap": "m7", "type": "calcul", "description": "x", "points": 2,
        "contexte": "DS", "date": "2026-03-15",
    })
    code, stats = appeler(serveur_lance, "/api/carnet/stats?depuis=annee")
    assert code == 200
    assert stats["axe"] is None
    assert stats["lignes"][0]["calcul"] == 1
    assert stats["totaux"]["points"] == 2.0


def test_statistiques_par_axe(serveur_lance):
    _chapitre(serveur_lance["base"])
    appeler(serveur_lance, "/api/carnet", corps={
        "chap": "m7", "type": "calcul", "description": "x", "points": 2,
        "contexte": "DS", "date": "2026-03-15",
    })
    code, stats = appeler(serveur_lance, "/api/carnet/stats?par=type&depuis=annee")
    assert code == 200 and stats["axe"] == "type"
    assert stats["total_nb"] == 1


def test_description_vide_refusee(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/carnet", corps={
        "chap": "-", "type": "calcul", "description": "   ",
    })
    assert code == 400 and "vide" in charge["erreur"]


def test_supprimer_une_erreur(serveur_lance):
    appeler(serveur_lance, "/api/carnet", corps={
        "chap": "-", "type": "calcul", "description": "a supprimer",
    })
    code, _ = appeler(serveur_lance, "/api/carnet/supprimer", corps={"id": 1})
    assert code == 200
    _, liste = appeler(serveur_lance, "/api/carnet")
    assert liste["erreurs"] == []


def test_supprimer_une_erreur_absente(serveur_lance):
    code, _ = appeler(serveur_lance, "/api/carnet/supprimer", corps={"id": 999})
    assert code == 404


def test_options_du_formulaire(serveur_lance):
    code, options = appeler(serveur_lance, "/api/carnet/options")
    assert code == 200
    assert "calcul" in options["types"] and "DS" in options["contextes"]


# --- Colles ---------------------------------------------------------------

def test_saisir_une_colle_et_voir_les_themes(serveur_lance):
    _chapitre(serveur_lance["base"])
    for sujet, note in [("suites adjacentes", 14), ("suites adjacentes bis", 11)]:
        code, _ = appeler(serveur_lance, "/api/colles", corps={
            "colleur": "Dupont", "cible": "m7", "sujet": sujet,
            "note": note, "date": "2026-03-15",
        })
        assert code == 200
    code, themes = appeler(serveur_lance, "/api/colles/themes?depuis=annee")
    assert code == 200
    assert themes["colleurs"][0]["colleur"] == "Dupont"
    assert themes["colleurs"][0]["total"] == 2
    assert themes["colleurs"][0]["sujets"][0]["passages"] == 2


def test_colle_sans_colleur_refusee(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/colles", corps={
        "colleur": "  ", "cible": "maths", "sujet": "x",
    })
    assert code == 400 and "colleur" in charge["erreur"]


def test_colle_matiere_contredisant_le_chapitre(serveur_lance):
    """Le correctif C7 vaut aussi par HTTP."""
    _chapitre(serveur_lance["base"])
    code, charge = appeler(serveur_lance, "/api/colles", corps={
        "colleur": "Dupont", "cible": "physique", "sujet": "x", "chap": "m7",
    })
    assert code == 400 and "contredisent" in charge["erreur"]


def test_supprimer_une_colle(serveur_lance):
    appeler(serveur_lance, "/api/colles", corps={
        "colleur": "Dupont", "cible": "maths", "sujet": "x",
    })
    code, _ = appeler(serveur_lance, "/api/colles/supprimer", corps={"id": 1})
    assert code == 200


# --- Calcul ---------------------------------------------------------------

def test_un_item_est_servi_sans_session(serveur_lance):
    code, item = appeler(serveur_lance, "/api/calcul/item")
    assert code == 200
    assert item["enonce"] and item["template"] and isinstance(item["seed"], int)


def test_trois_calculs_chronometres(serveur_lance):
    """Le parcours du critere B : trois calculs de bout en bout."""
    from prepa.calcul import moteur

    resultats = []
    for numero in range(3):
        _, item = appeler(serveur_lance, "/api/calcul/item?famille=derivation")
        _, attendu = moteur.retrouver(item["template"], item["seed"])
        code, verdict = appeler(serveur_lance, "/api/calcul/reponse", corps={
            "template": item["template"], "seed": item["seed"],
            "reponse": attendu.reponse_str, "duree_ms": 1500 + numero,
        })
        assert code == 200
        resultats.append(verdict["resultat"])
    assert resultats == ["juste", "juste", "juste"]
    lignes = serveur_lance["base"].execute(
        "SELECT resultat, duree_ms FROM calcul_tentatives ORDER BY id").fetchall()
    assert [l["resultat"] for l in lignes] == ["juste", "juste", "juste"]
    assert [l["duree_ms"] for l in lignes] == [1500, 1501, 1502]


def test_une_mauvaise_reponse_donne_la_bonne(serveur_lance):
    _, item = appeler(serveur_lance, "/api/calcul/item?famille=derivation")
    code, verdict = appeler(serveur_lance, "/api/calcul/reponse", corps={
        "template": item["template"], "seed": item["seed"],
        "reponse": "n'importe quoi", "duree_ms": 900,
    })
    assert code == 200 and verdict["resultat"] == "faux" and verdict["attendu"]


def test_une_reponse_vide_passe_la_question(serveur_lance):
    _, item = appeler(serveur_lance, "/api/calcul/item")
    _, verdict = appeler(serveur_lance, "/api/calcul/reponse", corps={
        "template": item["template"], "seed": item["seed"], "reponse": "", "duree_ms": 10,
    })
    assert verdict["resultat"] == "passe"


def test_le_meme_seed_redonne_le_meme_enonce(serveur_lance):
    """Le serveur ne retient rien : l'item se regenere depuis (template, seed)."""
    _, premier = appeler(serveur_lance, "/api/calcul/item?famille=derivation&graine=42")
    _, second = appeler(serveur_lance, "/api/calcul/item?famille=derivation&graine=42")
    assert premier == second


def test_un_template_inconnu_est_refuse(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/calcul/reponse", corps={
        "template": "nexiste_pas", "seed": 1, "reponse": "x",
    })
    assert code == 400 and "inconnu" in charge["erreur"]


def test_reponse_sans_template(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/calcul/reponse", corps={"reponse": "x"})
    assert code == 400 and "requis" in charge["erreur"]


def test_les_familles_et_leurs_poids(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/calcul/familles")
    assert code == 200
    noms = {f["nom"] for f in charge["familles"]}
    assert "derivation" in noms
    assert all(f["poids"] > 0 for f in charge["familles"])


def test_une_duree_negative_est_ramenee_a_zero(serveur_lance):
    """Le chronometre vient du navigateur : on ne lui fait pas confiance."""
    _, item = appeler(serveur_lance, "/api/calcul/item")
    _, verdict = appeler(serveur_lance, "/api/calcul/reponse", corps={
        "template": item["template"], "seed": item["seed"],
        "reponse": "", "duree_ms": -5000,
    })
    assert verdict["duree_ms"] == 0


# --- CLI ------------------------------------------------------------------

def test_cli_etat_arrete(cli, base):
    resultat = cli("web", "etat")
    assert resultat.exit_code == 1
    assert "arrete" in resultat.stdout


def test_cli_arreter_quand_rien_ne_tourne(cli, base):
    resultat = cli("web", "arreter")
    assert resultat.exit_code == 0
    assert "ne tourne pas" in resultat.stdout


def test_un_pid_rescape_ne_fait_pas_croire_a_un_serveur(chemin_db, base):
    """Un arret brutal laisse un fichier de pid : il ne doit tromper personne."""
    from prepa import web

    web.chemin_pid().parent.mkdir(parents=True, exist_ok=True)
    web.chemin_pid().write_text("999999", encoding="utf-8")
    assert web.pid_actif() is None


def test_cli_installer_ecrit_le_desktop(cli, base, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "donnees"))
    resultat = cli("web", "installer")
    assert resultat.exit_code == 0

    desktop = tmp_path / ".local" / "share" / "applications" / "prepa-mpsi.desktop"
    assert desktop.is_file()
    contenu = desktop.read_text(encoding="utf-8")
    assert "Type=Application" in contenu
    assert "Terminal=false" in contenu       # aucune fenetre de terminal

    script = Path(contenu.split("Exec=")[1].splitlines()[0])
    assert script.is_file() and script.stat().st_mode & 0o111
    corps = script.read_text(encoding="utf-8")
    assert "garcon-url-handler" in corps     # ouvre dans le Chrome de ChromeOS
    assert "web demarrer" in corps           # demarre le serveur si besoin


def test_le_desktop_ne_depend_pas_de_prepa_db(cli, base, tmp_path, monkeypatch):
    """`PREPA_DB` isole une base de test ; elle ne doit pas deplacer le lanceur."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "donnees"))
    monkeypatch.setenv("PREPA_DB", str(tmp_path / "ailleurs" / "test.db"))
    cli("web", "installer")
    desktop = tmp_path / ".local" / "share" / "applications" / "prepa-mpsi.desktop"
    chemin = desktop.read_text(encoding="utf-8").split("Exec=")[1].splitlines()[0]
    assert "ailleurs" not in chemin
    assert str(tmp_path / "donnees" / "prepa") in chemin


# --- Taches longues -------------------------------------------------------

def test_une_tache_rend_la_main_tout_de_suite():
    """Le serveur ne bloque pas : il rend un identifiant et travaille derriere."""
    import time

    from prepa.web import taches

    taches.oublier_tout()
    debut = time.monotonic()
    identifiant = taches.lancer(lambda: (time.sleep(0.4), {"fait": True})[1])
    assert time.monotonic() - debut < 0.2      # la mise en route est immediate
    assert taches.etat(identifiant)["etat"] == "en_cours"

    for _ in range(60):
        etat = taches.etat(identifiant)
        if etat["etat"] != "en_cours":
            break
        time.sleep(0.05)
    assert etat["etat"] == "fini" and etat["resultat"] == {"fait": True}


def test_une_tache_qui_echoue_remonte_son_message():
    import time

    from prepa.web import taches

    taches.oublier_tout()

    def casser():
        raise ValueError("quelque chose a rate")

    identifiant = taches.lancer(casser)
    for _ in range(60):
        etat = taches.etat(identifiant)
        if etat["etat"] != "en_cours":
            break
        time.sleep(0.05)
    assert etat["etat"] == "erreur" and "quelque chose a rate" in etat["erreur"]


def test_une_tache_inconnue(serveur_lance):
    code, _ = appeler(serveur_lance, "/api/tache?id=nexiste-pas")
    assert code == 404


def test_le_serveur_repond_pendant_une_tache_longue(serveur_lance):
    """Le critere : la page reste utilisable pendant les 14 secondes d'un appel."""
    import time

    from prepa.web import taches

    taches.oublier_tout()
    taches.lancer(lambda: (time.sleep(1.5), {})[1])
    debut = time.monotonic()
    code, _ = appeler(serveur_lance, "/api/carnet")
    ecoule = time.monotonic() - debut
    assert code == 200
    assert ecoule < 1.0, f"une requete simple a mis {ecoule:.1f} s pendant la tache"


# --- Garde-fou de cout, affiche avant l'appel ----------------------------

def test_le_devis_precede_l_appel(serveur_lance):
    """Rien n'est envoye : on chiffre d'abord, en local."""
    code, devis = appeler(serveur_lance, "/api/anki/estimer",
                          corps={"texte": "des notes de cours" * 20})
    assert code == 200
    assert devis["centimes"] > 0
    assert devis["accord_requis"] is False
    assert devis["modele"] == "claude-sonnet-5"
    assert serveur_lance["base"].execute(
        "SELECT COUNT(*) FROM llm_appels").fetchone()[0] == 0


def test_le_devis_signale_le_depassement(serveur_lance):
    from prepa import llm

    taille = 1_000
    while llm.estimer_cout("x" * taille, "decouper_en_cartes") <= llm.SEUIL_CENTIMES:
        taille *= 2
    code, devis = appeler(serveur_lance, "/api/anki/estimer", corps={"texte": "x" * taille})
    assert code == 200 and devis["accord_requis"] is True
    assert devis["seuil"] == llm.SEUIL_CENTIMES


def test_le_devis_refuse_un_texte_vide(serveur_lance):
    code, _ = appeler(serveur_lance, "/api/anki/estimer", corps={"texte": "   "})
    assert code == 400


# --- Cartes ---------------------------------------------------------------

def _brouillon(base, rang=0, statut=None):
    from prepa.anki import logique

    identifiant = logique._inserer(base, f"g{rang}", None, "theoreme_demo",
                                   f"recto {rang}", f"verso {rang}", "test")
    if statut:
        logique._changer_statut(base, identifiant, statut)
    return identifiant


def test_lister_les_cartes(serveur_lance):
    _brouillon(serveur_lance["base"], 0)
    _brouillon(serveur_lance["base"], 1, "validee")
    code, charge = appeler(serveur_lance, "/api/anki")
    assert code == 200 and len(charge["cartes"]) == 2
    _, charge = appeler(serveur_lance, "/api/anki?statut=brouillon")
    assert len(charge["cartes"]) == 1


def test_compter_les_cartes(serveur_lance):
    _brouillon(serveur_lance["base"], 0)
    code, charge = appeler(serveur_lance, "/api/anki/compter")
    assert code == 200 and charge["statuts"]["brouillon"] == 1


def test_relire_une_carte_en_la_corrigeant(serveur_lance):
    """Relire, c'est pouvoir corriger : sinon on valide ce qu'on n'aurait pas ecrit."""
    _brouillon(serveur_lance["base"], 0)
    code, _ = appeler(serveur_lance, "/api/anki/decider", corps={
        "id": 1, "decision": "validee", "recto": "recto corrige", "verso": "verso corrige",
    })
    assert code == 200
    ligne = serveur_lance["base"].execute(
        "SELECT recto, verso, statut FROM cartes WHERE id = 1").fetchone()
    assert ligne["recto"] == "recto corrige" and ligne["statut"] == "validee"


def test_une_carte_absente(serveur_lance):
    code, _ = appeler(serveur_lance, "/api/anki/decider",
                      corps={"id": 999, "decision": "validee"})
    assert code == 404


# --- Anglais --------------------------------------------------------------

def test_etat_anglais_sans_flux(serveur_lance, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "vide"))
    code, charge = appeler(serveur_lance, "/api/anglais")
    assert code == 200
    assert charge["flux"] == [] and "aucun flux" in charge["probleme"]
    assert charge["semaine"].startswith("20")


# --- Citations ------------------------------------------------------------

def test_citations_par_http(serveur_lance):
    code, citation = appeler(serveur_lance, "/api/citations", corps={
        "texte": "L'homme est condamné à être libre.",
        "oeuvre": "L'Être et le Néant", "auteur": "Sartre",
        "notion": "liberté", "page": "641", "contre": "et la situation ?",
    })
    assert code == 200 and citation["id"] == 1

    code, charge = appeler(serveur_lance, "/api/citations?q=liberte")
    assert code == 200 and len(charge["citations"]) == 1     # accents replies
    assert charge["notions"][0]["avec_contre"] == 1


def test_citation_incomplete_refusee(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/citations",
                           corps={"texte": "x", "oeuvre": "", "notion": "y"})
    assert code == 400 and "oeuvre" in charge["erreur"]


def test_exporter_des_citations(serveur_lance, tmp_path):
    appeler(serveur_lance, "/api/citations", corps={
        "texte": "une citation", "oeuvre": "une oeuvre", "notion": "liberte"})
    cible = tmp_path / "cit.apkg"
    code, bilan = appeler(serveur_lance, "/api/citations/export",
                          corps={"fichier": str(cible)})
    assert code == 200 and bilan["cartes"] == 1 and cible.exists()


def test_supprimer_une_citation(serveur_lance):
    appeler(serveur_lance, "/api/citations", corps={
        "texte": "x", "oeuvre": "o", "notion": "n"})
    code, _ = appeler(serveur_lance, "/api/citations/supprimer", corps={"id": 1})
    assert code == 200
    code, _ = appeler(serveur_lance, "/api/citations/supprimer", corps={"id": 1})
    assert code == 404


# --- Documents ------------------------------------------------------------

def test_chercher_un_document(serveur_lance, tmp_path):
    from prepa.indexation import logique

    dossier = tmp_path / "docs"
    dossier.mkdir()
    (dossier / "maths_cours_01.md").write_text("suites adjacentes", encoding="utf-8")
    logique.indexer(serveur_lance["base"], dossier)

    code, charge = appeler(serveur_lance, "/api/index?requete=adjacentes")
    assert code == 200 and len(charge["resultats"]) == 1
    assert charge["resultats"][0]["matiere"] == "maths"


def test_chercher_sans_requete(serveur_lance):
    code, _ = appeler(serveur_lance, "/api/index?requete=")
    assert code == 400


def test_scanner_un_dossier_absent(serveur_lance):
    """La tache echoue proprement, sans trace."""
    import time

    code, charge = appeler(serveur_lance, "/api/index/scan",
                           corps={"dossier": "/nexiste/pas"})
    assert code == 200 and charge["tache"]
    for _ in range(60):
        _, etat = appeler(serveur_lance, f"/api/tache?id={charge['tache']}")
        if etat["etat"] != "en_cours":
            break
        time.sleep(0.05)
    assert etat["etat"] == "erreur" and "introuvable" in etat["erreur"]


# --- Cout -----------------------------------------------------------------

def test_cout_vide(serveur_lance):
    code, charge = appeler(serveur_lance, "/api/cout")
    assert code == 200 and charge["appels"] == 0


def test_cout_apres_un_appel(serveur_lance):
    from prepa import llm

    llm.journaliser("decouper_en_cartes", llm.MODELE, 1181, 750, cache_hit=False)
    code, charge = appeler(serveur_lance, "/api/cout")
    assert code == 200 and charge["appels"] == 1
    assert charge["centimes"] > 0
    # Un cumul, jamais une evolution : aucune serie temporelle dans la reponse.
    assert "historique" not in charge and "evolution" not in charge
