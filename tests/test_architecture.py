"""La regle d'architecture des modules de phase 3, verifiee et non promise.

`calcul` a produit la bonne separation parce qu'il devait passer 670 tests et
qu'un test ne peut pas lire un terminal. Les modules suivants la tiennent par
construction ; ce fichier est ce qui empeche de la perdre.

Les modules de phase 1 n'y sont pas soumis : ils melangent logique et
affichage, c'est connu, assume, et les reecrire ne rapporterait rien.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent
# Les huit modules metier. Les quatre de la phase 1 y sont entres au moment ou
# l'outil a eu besoin d'une interface : une fonction qui affiche ne peut servir
# ni un terminal ni un navigateur.
MODULES_PHASE_3 = [
    "chapitres", "carnet", "colles", "indexation", "anki", "anglais", "citations",
]

# Chargees seulement quand on s'en sert, jamais au demarrage du CLI.
DEPENDANCES_LOURDES = ["anthropic", "genanki", "feedparser", "sympy"]


def _source(module: str, fichier: str) -> str:
    return (RACINE / "prepa" / module / fichier).read_text(encoding="utf-8")


@pytest.mark.parametrize("module", MODULES_PHASE_3)
def test_logique_naffiche_rien(module):
    """`logique.py` retourne des donnees ; c'est le CLI qui les affiche.

    On cherche les appels a `print`, pas la chaine « print( » : une chaine de
    caracteres ou un nom de variable qui la contiendrait ne doit pas faire
    echouer le test, et un `print` obtenu autrement doit le faire.
    """
    arbre = ast.parse(_source(module, "logique.py"))
    fautes = [
        noeud.lineno
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Call)
        and isinstance(noeud.func, ast.Name)
        and noeud.func.id == "print"
    ]
    assert not fautes, f"prepa/{module}/logique.py affiche, lignes {fautes}"


@pytest.mark.parametrize("module", MODULES_PHASE_3)
def test_logique_utilise_print_seulement_par_le_parametre_sortie(module):
    """Une fonction qui doit emettre pendant qu'elle travaille prend `sortie`."""
    arbre = ast.parse(_source(module, "logique.py"))
    for noeud in ast.walk(arbre):
        if not isinstance(noeud, ast.FunctionDef):
            continue
        noms = {a.arg for a in noeud.args.args} | {a.arg for a in noeud.args.kwonlyargs}
        if "sortie" not in noms:
            continue
        # `sortie=None` : resolu a l'appel, sinon le defaut fige le `print`
        # d'origine et toute redirection est ignoree — y compris celle des tests.
        defauts = noeud.args.defaults[-len(noeud.args.args):] if noeud.args.defaults else []
        for arg, defaut in zip(noeud.args.args[-len(defauts):], defauts):
            if arg.arg == "sortie":
                assert isinstance(defaut, ast.Constant) and defaut.value is None, (
                    f"{module}.{noeud.name} : `sortie` doit valoir None par defaut"
                )


MOTS_SQL = ("SELECT ", "INSERT ", "UPDATE ", "DELETE ")


def _docstrings(arbre) -> set[int]:
    """Les noeuds qui sont des docstrings, reperes dans *cet* arbre.

    Une docstring qui explique `ON DELETE SET NULL` decrit le schema, elle
    n'execute rien : un test qui la compte comme du SQL punit un commentaire
    juste, et finit desactive.
    """
    reperes = set()
    for noeud in ast.walk(arbre):
        corps = getattr(noeud, "body", None)
        if not isinstance(noeud, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                                  ast.ClassDef)) or not corps:
            continue
        premier = corps[0]
        if isinstance(premier, ast.Expr) and isinstance(premier.value, ast.Constant):
            reperes.add(id(premier.value))
    return reperes


def _sql_dans(noeud, docstrings) -> list[str]:
    """Les mots SQL des chaines litterales sous ce noeud, docstrings exclues."""
    trouve = []
    for enfant in ast.walk(noeud):
        if not (isinstance(enfant, ast.Constant) and isinstance(enfant.value, str)):
            continue
        if id(enfant) in docstrings:
            continue
        trouve += [m for m in MOTS_SQL if m in enfant.value.upper()]
    return trouve


@pytest.mark.parametrize("module", MODULES_PHASE_3)
def test_le_cli_necrit_aucun_sql(module):
    """Le SQL vit dans `logique.py`, regroupe en fonctions nommees."""
    arbre = ast.parse(_source(module, "__init__.py"))
    presents = _sql_dans(arbre, _docstrings(arbre))
    assert not presents, f"prepa/{module}/__init__.py contient du SQL : {presents}"


@pytest.mark.parametrize("module", MODULES_PHASE_3)
def test_le_sql_est_regroupe_en_fonctions_nommees(module):
    """Aucune requete n'est ecrite en ligne au milieu du metier.

    Toutes les chaines SQL de `logique.py` vivent au niveau module ou dans une
    fonction dont le nom commence par `_` — les fonctions d'acces regroupees en
    haut du fichier.
    """
    arbre = ast.parse(_source(module, "logique.py"))
    docstrings = _docstrings(arbre)
    for fonction in [n for n in ast.walk(arbre) if isinstance(n, ast.FunctionDef)]:
        if fonction.name.startswith("_"):
            continue
        trouve = _sql_dans(fonction, docstrings)
        assert not trouve, f"{module}.{fonction.name} ecrit du SQL en ligne : {trouve}"


def test_le_demarrage_ne_charge_aucune_dependance_lourde():
    """`prepa --help` ne doit rien payer pour des modules qu'on n'utilise pas."""
    script = (
        "import sys, json; import prepa.cli;"
        f" lourdes = {DEPENDANCES_LOURDES!r};"
        " print(json.dumps(sorted(m for m in sys.modules"
        " if m.split('.')[0] in lourdes)))"
    )
    processus = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True, cwd=RACINE, timeout=60,
    )
    assert processus.returncode == 0, processus.stderr
    assert json.loads(processus.stdout.strip()) == []


def test_llm_est_le_seul_a_importer_anthropic():
    """Un seul point de contact avec le reseau, et il est nomme."""
    coupables = []
    for chemin in sorted((RACINE / "prepa").rglob("*.py")):
        if chemin.name == "llm.py":
            continue
        for noeud in ast.walk(ast.parse(chemin.read_text(encoding="utf-8"))):
            noms = []
            if isinstance(noeud, ast.Import):
                noms = [a.name for a in noeud.names]
            elif isinstance(noeud, ast.ImportFrom) and noeud.module:
                noms = [noeud.module]
            if any(n.split(".")[0] == "anthropic" for n in noms):
                coupables.append(str(chemin.relative_to(RACINE)))
    assert not coupables, f"anthropic importe hors de llm.py : {coupables}"


def test_apkg_est_partage_par_les_trois_modules():
    """Le verrou d'export n'existe qu'en un exemplaire.

    Recopie dans trois modules, il aurait fini par diverger — et la copie
    oubliee aurait ete celle qui laisse passer un brouillon.
    """
    from prepa import apkg

    ecrivains = []
    for chemin in sorted((RACINE / "prepa").rglob("*.py")):
        if chemin.name == "apkg.py":
            continue
        for noeud in ast.walk(ast.parse(chemin.read_text(encoding="utf-8"))):
            noms = []
            if isinstance(noeud, ast.Import):
                noms = [a.name for a in noeud.names]
            elif isinstance(noeud, ast.ImportFrom) and noeud.module:
                noms = [noeud.module]
            if any(n.split(".")[0] == "genanki" for n in noms):
                ecrivains.append(str(chemin.relative_to(RACINE)))
    assert not ecrivains, f"genanki importe hors de apkg.py : {ecrivains}"
    assert apkg.STATUT_EXPORTABLE == "validee"


@pytest.mark.parametrize("module", MODULES_PHASE_3)
def test_aucun_module_ne_definit_son_propre_statut_exportable(module):
    """Un module qui redefinirait la constante pourrait la faire deriver."""
    source = _source(module, "logique.py")
    assert 'STATUT_EXPORTABLE = "' not in source


def test_l_api_web_n_ecrit_aucun_sql():
    """`api.py` traduit HTTP vers `logique.py`. Il ne raisonne pas, il traduit.

    Une requete qui manquerait ici manque en realite dans un `logique.py` :
    c'est la-bas qu'il faut l'ecrire, sinon la meme regle metier existerait en
    deux exemplaires et le CLI et l'interface finiraient par diverger.
    """
    arbre = ast.parse((RACINE / "prepa" / "web" / "api.py").read_text(encoding="utf-8"))
    presents = _sql_dans(arbre, _docstrings(arbre))
    assert not presents, f"prepa/web/api.py contient du SQL : {presents}"


def test_l_api_web_passe_par_les_modules_metier():
    """Chaque route delegue a un `logique.py` : aucune ne calcule elle-meme."""
    source = (RACINE / "prepa" / "web" / "api.py").read_text(encoding="utf-8")
    arbre = ast.parse(source)
    importe_de_la_logique = {
        noeud.module
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.ImportFrom) and (noeud.module or "").startswith("prepa.")
    }
    assert any("logique" in (m or "") or "moteur" in (m or "") or "registre" in (m or "")
               for m in importe_de_la_logique), importe_de_la_logique
    # Le serveur ne doit connaitre que la table des routes, pas les fonctions.
    serveur = (RACINE / "prepa" / "web" / "serveur.py").read_text(encoding="utf-8")
    assert "api.ROUTES" in serveur


def test_le_serveur_ne_sert_que_static():
    """Aucune route ne lit un fichier arbitraire du disque."""
    from prepa.web import serveur

    for interdit in ("/../serveur.py", "/../../pyproject.toml", "/../../../etc/passwd",
                     "/./../api.py"):
        assert serveur.resoudre_statique(interdit) is None, interdit
    assert serveur.resoudre_statique("/index.html") is not None


def test_les_taches_ne_contiennent_aucun_metier():
    """`taches.py` est de l'infrastructure : il execute, il ne decide pas."""
    source = (RACINE / "prepa" / "web" / "taches.py").read_text(encoding="utf-8")
    arbre = ast.parse(source)
    presents = _sql_dans(arbre, _docstrings(arbre))
    assert not presents, f"taches.py contient du SQL : {presents}"
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.ImportFrom) and (noeud.module or "").startswith("prepa"):
            raise AssertionError(f"taches.py importe {noeud.module}")


# Ce qu'il faut pour dessiner une courbe. Chercher des *moyens*, et non des
# mots : la troisieme fois qu'un garde textuel s'est declenche, c'etait sur la
# phrase « aucune tendance » d'une note qui expliquait justement la regle. Un
# mot dans un commentaire ne prouve rien ; un `<canvas>` prouve tout.
MOYENS_DE_TRACER = [
    "<canvas", "<svg", "getcontext", "chart.js", "d3.", "plotly",
    "sparkline", "<progress", "stroke-dasharray",
]


def test_l_interface_ne_peut_pas_tracer_de_courbe():
    """Les anti-objectifs, verifies plutot que promis.

    Une interface graphique rend la tentation maximale : une courbe se dessine
    en dix lignes, et elle invite a optimiser la courbe plutot que le travail.
    On affiche des etats, jamais des trajectoires — et sans les outils du
    trace, la tentation ne se presente meme pas.
    """
    static = RACINE / "prepa" / "web" / "static"
    for fichier in static.iterdir():
        texte = fichier.read_text(encoding="utf-8").lower()
        for moyen in MOYENS_DE_TRACER:
            assert moyen not in texte, f"{fichier.name} contient {moyen!r}"


def test_aucune_route_ne_rend_une_suite_de_points():
    """Une trajectoire demande des donnees datees et groupees. Il n'y en a pas.

    On regarde ce que les fonctions font, pas ce que les commentaires disent :
    aucune requete de l'API ni des `logique.py` ne groupe par date.
    """
    fichiers = [RACINE / "prepa" / "web" / "api.py"]
    fichiers += sorted((RACINE / "prepa").glob("*/logique.py"))
    for chemin in fichiers:
        arbre = ast.parse(chemin.read_text(encoding="utf-8"))
        for noeud in ast.walk(arbre):
            if not (isinstance(noeud, ast.Constant) and isinstance(noeud.value, str)):
                continue
            sql = " ".join(noeud.value.upper().split())
            for groupement in ("GROUP BY DATE", "GROUP BY E.DATE", "GROUP BY K.DATE",
                               "GROUP BY STRFTIME", "GROUP BY SUBSTR"):
                assert groupement not in sql, f"{chemin.name} groupe par date : {groupement}"


def test_les_routes_de_lecture_ne_livrent_pas_de_dates_agregees():
    """Le nom des routes le dit aussi : aucun `historique`, aucune `evolution`."""
    from prepa.web import api

    for methode, chemin in api.ROUTES:
        for interdit in ("historique", "evolution", "tendance", "progression",
                         "serie", "objectif", "classement"):
            assert interdit not in chemin.lower(), f"{methode} {chemin}"


def test_l_interface_na_aucune_dependance_externe():
    """Zero etape de compilation : la page ne charge rien du reseau."""
    static = RACINE / "prepa" / "web" / "static"
    page = (static / "index.html").read_text(encoding="utf-8")
    for interdit in ("http://", "https://", "cdn.", "unpkg", "jsdelivr"):
        assert interdit not in page, f"index.html reference {interdit}"
    assert set(f.name for f in static.iterdir()) == {"index.html", "app.js", "style.css"}


def test_tous_les_modules_metier_sont_des_paquets():
    """Plus aucun module metier n'est un fichier unique."""
    for module in MODULES_PHASE_3:
        dossier = RACINE / "prepa" / module
        assert dossier.is_dir(), f"{module} n'est pas un paquet"
        assert (dossier / "logique.py").is_file()
        assert (dossier / "__init__.py").is_file()
        assert not (RACINE / "prepa" / f"{module}.py").exists()


def test_citations_nappelle_jamais_le_llm():
    """Saisie exclusivement manuelle : c'est la lecture de l'utilisateur."""
    for fichier in ("__init__.py", "logique.py"):
        source = _source("citations", fichier)
        assert "llm" not in source, f"citations/{fichier} mentionne le LLM"


def test_llm_nexpose_aucune_commande():
    """`llm.py` est une bibliotheque : pas de sous-commande, pas de typer."""
    source = (RACINE / "prepa" / "llm.py").read_text(encoding="utf-8")
    assert "typer" not in source
    assert "NOM_COMMANDE" not in source
