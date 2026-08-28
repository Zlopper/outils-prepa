"""Les garde-fous sont-ils branches ?

Un test de garde qui n'a jamais echoue n'a pas ete prouve fonctionnel. Celui
d'architecture est reste vert plusieurs phases durant alors qu'il ne verifiait
plus rien : il reparsait la source deux fois et comparait des identites de
noeuds appartenant a deux arbres differents, si bien que sa condition etait
toujours fausse.

Chaque test ici construit deliberement une infraction et exige que le
verificateur la rejette. Ils protegent les verificateurs, pas le code.
"""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent


# --- Le verificateur d'architecture ---------------------------------------

def _copier_projet(destination: Path) -> Path:
    """Copie le projet dans un arbre jetable ou l'on peut casser ce qu'on veut."""
    shutil.copytree(
        RACINE, destination,
        ignore=shutil.ignore_patterns(
            ".venv", ".git", "__pycache__", "*.pyc", "build", "*.egg-info",
            ".pytest_cache", "*.db", "*.db-wal", "*.db-shm",
        ),
    )
    return destination


def _lancer_architecture(projet: Path, motif: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_architecture.py", "-q", "-k", motif,
         "-p", "no:cacheprovider"],
        capture_output=True, text=True, cwd=projet, timeout=300,
    )


@pytest.fixture(scope="module")
def projet_jetable(tmp_path_factory):
    return _copier_projet(tmp_path_factory.mktemp("garde") / "projet")


def test_le_verificateur_passe_sur_le_projet_intact(projet_jetable):
    """Point de reference : sans infraction, il doit etre vert."""
    resultat = _lancer_architecture(projet_jetable, "affiche or sql")
    assert resultat.returncode == 0, resultat.stdout[-2000:]


def _avec_infraction(projet_jetable, tmp_path, fichier: str, ajout: str) -> Path:
    """Une copie du projet ou un fichier porte l'infraction demandee."""
    copie = _copier_projet(tmp_path / "casse")
    cible = copie / fichier
    cible.write_text(cible.read_text(encoding="utf-8") + ajout, encoding="utf-8")
    return copie


def test_un_print_dans_la_logique_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py",
        '\n\ndef infraction():\n    print("je ne devrais pas exister")\n',
    )
    resultat = _lancer_architecture(copie, "affiche")
    assert resultat.returncode != 0, "le verificateur laisse passer un print"
    assert "carnet" in resultat.stdout


def test_du_sql_dans_le_cli_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/__init__.py",
        '\n\ndef infraction(conn):\n    return conn.execute("SELECT * FROM erreurs")\n',
    )
    resultat = _lancer_architecture(copie, "necrit_aucun_sql")
    assert resultat.returncode != 0, "le verificateur laisse passer du SQL dans le CLI"


def test_du_sql_en_ligne_dans_le_metier_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py",
        '\n\ndef infraction(conn):\n    return db.lignes(conn, "SELECT * FROM erreurs")\n',
    )
    resultat = _lancer_architecture(copie, "regroupe")
    assert resultat.returncode != 0, "le verificateur laisse passer du SQL en ligne"


def test_une_docstring_qui_parle_de_sql_reste_acceptee(projet_jetable, tmp_path):
    """L'inverse compte aussi : un verificateur qui accuse a tort finit debranche."""
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py",
        '\n\ndef innocente():\n    """Explique ON DELETE SET NULL et un SELECT, sans en faire."""\n'
        "    return None\n",
    )
    resultat = _lancer_architecture(copie, "regroupe or necrit_aucun_sql")
    assert resultat.returncode == 0, resultat.stdout[-2000:]


def test_une_dependance_lourde_au_demarrage_est_rejetee(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/__init__.py", "\n\nimport sympy  # noqa\n",
    )
    resultat = _lancer_architecture(copie, "demarrage")
    assert resultat.returncode != 0, "le verificateur laisse passer un import lourd"


def test_un_import_danthropic_hors_de_llm_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py", "\n\nimport anthropic  # noqa\n",
    )
    resultat = _lancer_architecture(copie, "anthropic")
    assert resultat.returncode != 0, "anthropic peut etre importe n'importe ou"


def test_un_import_de_genanki_hors_de_apkg_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py", "\n\nimport genanki  # noqa\n",
    )
    resultat = _lancer_architecture(copie, "apkg_est_partage")
    assert resultat.returncode != 0, "genanki peut etre importe n'importe ou"


def test_un_appel_llm_dans_citations_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/citations/logique.py",
        "\n\ndef infraction():\n    from prepa import llm\n    return llm.MODELE\n",
    )
    resultat = _lancer_architecture(copie, "citations_nappelle_jamais")
    assert resultat.returncode != 0, "citations peut appeler le LLM"


# --- Le verrou d'export ---------------------------------------------------

def _carte(statut: str, guid: str = "g1") -> dict:
    return {
        "guid": guid, "recto": "r", "verso": "v", "statut": statut,
        "type_carte": "theoreme_demo", "tags": [],
    }


@pytest.mark.parametrize("statut", ["brouillon", "rejetee", "exportee", None, "", "VALIDEE"])
def test_le_verrou_rejette_tout_statut_non_valide(statut, tmp_path):
    """Le verrou doit refuser, quel que soit le statut presente."""
    from prepa import apkg

    cible = tmp_path / "interdit.apkg"
    with pytest.raises(apkg.ErreurExport):
        apkg.ecrire("D", [_carte(statut)], cible)
    assert not cible.exists(), "un paquet a ete ecrit malgre le refus"


def test_le_verrou_accepte_une_carte_validee(tmp_path):
    """Le controle inverse : sans lui, un verrou casse qui refuse tout passerait."""
    from prepa import apkg

    cible = tmp_path / "permis.apkg"
    assert apkg.ecrire("D", [_carte("validee")], cible) == 1
    assert zipfile.is_zipfile(cible)


def test_le_verrou_refuse_un_lot_ou_une_seule_carte_est_douteuse(tmp_path):
    from prepa import apkg

    cible = tmp_path / "melange.apkg"
    lot = [_carte("validee", "g1"), _carte("validee", "g2"), _carte("brouillon", "g3")]
    with pytest.raises(apkg.ErreurExport):
        apkg.ecrire("D", lot, cible)
    assert not cible.exists()


def test_le_schema_refuse_un_statut_invente(base):
    """Seconde barriere : l'enumeration de la table."""
    base.execute(
        "INSERT INTO cartes (guid, type_carte, recto, verso) VALUES ('g','theoreme_demo','r','v')"
    )
    for invente in ("exportable", "valide", "VALIDEE", "brouillon2", ""):
        with pytest.raises(sqlite3.IntegrityError):
            base.execute("UPDATE cartes SET statut = ? WHERE guid = 'g'", (invente,))


# --- Le verrou d'export, atteint par HTTP ---------------------------------

def _serveur_pour(base, chemin_db):
    """Un serveur reel, sur un port libre. Rendu avec de quoi l'interroger."""
    import socket
    import threading

    from prepa.web import serveur as module

    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        port = prise.getsockname()[1]
    serveur = module.creer(port, "127.0.0.1")
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    return serveur, fil, port


@pytest.fixture()
def serveur_http(base, chemin_db):
    serveur, fil, port = _serveur_pour(base, chemin_db)
    try:
        yield {"port": port, "jeton": serveur.jeton, "base": base}
    finally:
        serveur.shutdown()
        serveur.server_close()
        fil.join(timeout=5)


def _poster(serveur_http, chemin, corps):
    import json as _json
    import urllib.error
    import urllib.request

    requete = urllib.request.Request(
        f"http://127.0.0.1:{serveur_http['port']}{chemin}",
        data=_json.dumps(corps).encode("utf-8"),
        headers={"X-Jeton": serveur_http["jeton"], "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(requete, timeout=15) as reponse:
            return reponse.status, _json.loads(reponse.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, _json.loads(exc.read().decode("utf-8"))


def _brouillons(base, combien=3):
    from prepa.anki import logique

    for rang in range(combien):
        logique._inserer(base, f"guid-http-{rang}", None, "theoreme_demo",
                         f"recto {rang}", f"verso {rang}", "test")


def test_exporter_un_brouillon_par_http_echoue(serveur_http, tmp_path):
    """Le point non negociable : aucun chemin, HTTP compris, n'exporte un brouillon."""
    _brouillons(serveur_http["base"])
    cible = tmp_path / "interdit.apkg"
    code, charge = _poster(serveur_http, "/api/anki/export",
                           {"deck": "D", "fichier": str(cible)})
    assert code == 400, charge
    assert "aucune carte validee" in charge["erreur"]
    assert not cible.exists(), "un paquet a ete ecrit malgre le refus"


@pytest.mark.parametrize("triche", [
    {"statut": "validee"},
    {"statuts": ["brouillon", "validee"]},
    {"force": True},
    {"tout": True},
    {"inclure_brouillons": True},
    {"cartes": [{"guid": "x", "recto": "r", "verso": "v", "statut": "brouillon"}]},
    {"chap": None, "statut": "brouillon"},
])
def test_aucun_parametre_supplementaire_n_ouvre_le_verrou(serveur_http, tmp_path, triche):
    """On essaie de forcer par des parametres que l'API ignore.

    `exporter` va chercher les cartes elle-meme : il n'existe aucun argument
    par lequel un brouillon entrerait. Ces requetes doivent toutes echouer de
    la meme facon — faute de carte validee — et n'ecrire aucun fichier.
    """
    _brouillons(serveur_http["base"])
    cible = tmp_path / f"triche-{abs(hash(str(triche)))}.apkg"
    code, charge = _poster(serveur_http, "/api/anki/export",
                           {"deck": "D", "fichier": str(cible), **triche})
    assert code == 400, charge
    assert not cible.exists()


@pytest.mark.parametrize("statut", ["exportee", "brouillon", "EXPORTEE", "", "valide",
                                    "validee;exportee", None])
def test_la_route_de_decision_ne_peut_pas_exporter(serveur_http, statut):
    """`decider` est la relecture manuelle, pas un moyen de forcer un statut.

    `exportee` en particulier ne s'obtient qu'en exportant, donc en passant par
    le verrou. Aucune decision ne le donne.
    """
    _brouillons(serveur_http["base"], 1)
    carte = serveur_http["base"].execute("SELECT id FROM cartes").fetchone()["id"]
    code, charge = _poster(serveur_http, "/api/anki/decider",
                           {"id": carte, "decision": statut})
    assert code == 400, f"{statut!r} a ete accepte : {charge}"
    ligne = serveur_http["base"].execute("SELECT statut FROM cartes").fetchone()
    assert ligne["statut"] == "brouillon"


def test_les_espaces_autour_de_la_decision_sont_retires(serveur_http):
    """Le controle inverse : « validee » entoure d'espaces reste une validation.

    Normaliser une saisie n'est pas ouvrir le verrou ; refuser ici ferait
    echouer une relecture honnete sur un detail invisible.
    """
    _brouillons(serveur_http["base"], 1)
    code, charge = _poster(serveur_http, "/api/anki/decider",
                           {"id": 1, "decision": "  validee  "})
    assert code == 200 and charge["statut"] == "validee"


def test_le_parcours_honnete_fonctionne(serveur_http, tmp_path):
    """Le controle inverse : apres relecture, l'export marche.

    Sans lui, un verrou casse qui refuserait tout passerait pour correct.
    """
    _brouillons(serveur_http["base"], 2)
    for identifiant in (1, 2):
        code, _ = _poster(serveur_http, "/api/anki/decider",
                          {"id": identifiant, "decision": "validee"})
        assert code == 200
    cible = tmp_path / "permis.apkg"
    code, bilan = _poster(serveur_http, "/api/anki/export",
                          {"deck": "D", "fichier": str(cible)})
    assert code == 200, bilan
    assert bilan["cartes"] == 2
    assert zipfile.is_zipfile(cible)


def test_une_carte_rejetee_ne_sort_pas_non_plus(serveur_http, tmp_path):
    _brouillons(serveur_http["base"], 2)
    _poster(serveur_http, "/api/anki/decider", {"id": 1, "decision": "validee"})
    _poster(serveur_http, "/api/anki/decider", {"id": 2, "decision": "rejetee"})
    cible = tmp_path / "un_seul.apkg"
    code, bilan = _poster(serveur_http, "/api/anki/export",
                          {"deck": "D", "fichier": str(cible)})
    assert code == 200 and bilan["cartes"] == 1


def test_le_chemin_de_sortie_doit_etre_un_apkg(serveur_http, tmp_path):
    """Ecrire ailleurs qu'en .apkg ecraserait un fichier quelconque."""
    _brouillons(serveur_http["base"], 1)
    _poster(serveur_http, "/api/anki/decider", {"id": 1, "decision": "validee"})
    victime = tmp_path / "notes.md"
    victime.write_text("des notes precieuses", encoding="utf-8")
    code, charge = _poster(serveur_http, "/api/anki/export",
                           {"deck": "D", "fichier": str(victime)})
    assert code == 400 and ".apkg" in charge["erreur"]
    assert victime.read_text(encoding="utf-8") == "des notes precieuses"
