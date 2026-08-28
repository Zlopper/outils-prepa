"""Les routes de l'API. Ni SQL, ni regle metier : de la traduction.

Chaque fonction prend un dictionnaire de parametres deja decodes et retourne
une structure JSON. Le travail est fait par les `logique.py` des modules : si
une requete manque ici, c'est qu'elle manque la-bas, et c'est la-bas qu'il faut
l'ecrire. Un test d'architecture verifie ce point.

Les erreurs metier remontent en `ErreurRequete`, que le serveur traduit en code
HTTP. Aucune trace d'exception ne sort d'ici.
"""

from __future__ import annotations

from prepa import db
from prepa.util import ErreurSaisie


class ErreurRequete(Exception):
    """Requete refusee. `code` est le statut HTTP a renvoyer."""

    def __init__(self, message: str, code: int = 400) -> None:
        super().__init__(message)
        self.code = code


def _conn():
    return db.connexion()


def _entier(parametres, nom, defaut=None):
    valeur = parametres.get(nom, defaut)
    if valeur in (None, ""):
        return defaut
    try:
        return int(valeur)
    except (TypeError, ValueError):
        raise ErreurRequete(f"{nom} doit etre un entier, recu {valeur!r}") from None


def _reel(parametres, nom, defaut=None):
    valeur = parametres.get(nom, defaut)
    if valeur in (None, ""):
        return defaut
    try:
        return float(valeur)
    except (TypeError, ValueError):
        raise ErreurRequete(f"{nom} doit etre un nombre, recu {valeur!r}") from None


def _texte(parametres, nom, defaut=None):
    valeur = parametres.get(nom, defaut)
    return valeur.strip() if isinstance(valeur, str) else valeur


# --- Chapitres ------------------------------------------------------------

def chapitres_lister(parametres):
    from prepa.chapitres import logique

    conn = _conn()
    try:
        chapitres = logique.lister(conn, _texte(parametres, "matiere"))
    except ErreurSaisie as exc:
        raise ErreurRequete(str(exc)) from exc
    return {
        "matieres": list(logique.MATIERES),
        "chapitres": [
            {
                "id": c["id"], "matiere": c["matiere"], "numero": c["numero"],
                "titre": c["titre"], "etiquette": logique.etiquette(c),
            }
            for c in chapitres
        ],
    }


# --- Carnet ---------------------------------------------------------------

def carnet_options(parametres):
    """Ce que l'interface doit proposer dans ses listes deroulantes."""
    from prepa.carnet import logique

    return {"types": list(logique.TYPES), "contextes": list(logique.CONTEXTES)}


def carnet_lister(parametres):
    from prepa.carnet import logique

    conn = _conn()
    try:
        lignes = logique.lister(
            conn,
            depuis=_texte(parametres, "depuis"),
            chap=_texte(parametres, "chap"),
            type_erreur=_texte(parametres, "type"),
            contexte=_texte(parametres, "contexte"),
            nombre=_entier(parametres, "nombre", 50),
        )
    except ErreurSaisie as exc:
        raise ErreurRequete(str(exc)) from exc
    return {"erreurs": [_erreur_json(l) for l in lignes]}


def _erreur_json(ligne):
    return {
        "id": ligne["id"],
        "date": ligne["date"],
        "chapitre": (
            f"{ligne['matiere'][0]}{ligne['numero']}" if ligne["matiere"] else ""
        ),
        "type": ligne["type_erreur"],
        "contexte": ligne["contexte"],
        "points": ligne["points_perdus"],
        "description": ligne["description"],
    }


def carnet_ajouter(parametres):
    from prepa.carnet import logique

    conn = _conn()
    description = _texte(parametres, "description") or ""
    if not description:
        raise ErreurRequete("la description est vide")
    try:
        return logique.ajouter(
            conn,
            chap=_texte(parametres, "chap") or "-",
            type_erreur=_texte(parametres, "type") or "",
            description=description,
            points=_reel(parametres, "points", 0.0),
            contexte=_texte(parametres, "contexte") or "autre",
            date=_texte(parametres, "date"),
        )
    except ErreurSaisie as exc:
        raise ErreurRequete(str(exc)) from exc


def carnet_supprimer(parametres):
    from prepa.carnet import logique

    conn = _conn()
    identifiant = _entier(parametres, "id")
    if identifiant is None:
        raise ErreurRequete("id manquant")
    if logique.par_id(conn, identifiant) is None:
        raise ErreurRequete(f"aucune erreur d'id {identifiant}", code=404)
    logique.supprimer(conn, identifiant)
    return {"supprime": identifiant}


def carnet_statistiques(parametres):
    from prepa.carnet import logique

    conn = _conn()
    try:
        stats = logique.statistiques(conn, _texte(parametres, "depuis"), _texte(parametres, "par"))
    except ErreurSaisie as exc:
        raise ErreurRequete(str(exc)) from exc
    return stats


# --- Colles ---------------------------------------------------------------

def colles_lister(parametres):
    from prepa.colles import logique

    conn = _conn()
    try:
        lignes = logique.lister(
            conn, _texte(parametres, "colleur"), _texte(parametres, "depuis"),
            _entier(parametres, "nombre", 50),
        )
    except ErreurSaisie as exc:
        raise ErreurRequete(str(exc)) from exc
    return {"colles": [_colle_json(l) for l in lignes]}


def _colle_json(ligne):
    return {
        "id": ligne["id"],
        "date": ligne["date"],
        "colleur": ligne["colleur"],
        "matiere": ligne["matiere"],
        "chapitre": (
            f"{ligne['chap_matiere'][0]}{ligne['chap_numero']}"
            if ligne["chap_matiere"] else ""
        ),
        "note": ligne["note"],
        "sujet": ligne["sujet"],
        "blocage": ligne["blocage"] or "",
    }


def colles_ajouter(parametres):
    from prepa.colles import logique

    conn = _conn()
    colleur = _texte(parametres, "colleur") or ""
    cible = _texte(parametres, "cible") or ""
    sujet = _texte(parametres, "sujet") or ""
    if not colleur:
        raise ErreurRequete("le nom du colleur est vide")
    if not cible:
        raise ErreurRequete("il faut une matiere ou un chapitre")
    if not sujet:
        raise ErreurRequete("le sujet est vide")
    try:
        return logique.ajouter(
            conn, colleur, cible, sujet,
            chap=_texte(parametres, "chap"),
            blocage=_texte(parametres, "blocage"),
            note=_reel(parametres, "note"),
            date=_texte(parametres, "date"),
        )
    except ErreurSaisie as exc:
        raise ErreurRequete(str(exc)) from exc


def colles_supprimer(parametres):
    from prepa.colles import logique

    conn = _conn()
    identifiant = _entier(parametres, "id")
    if identifiant is None:
        raise ErreurRequete("id manquant")
    if logique.par_id(conn, identifiant) is None:
        raise ErreurRequete(f"aucune colle d'id {identifiant}", code=404)
    logique.supprimer(conn, identifiant)
    return {"supprime": identifiant}


def colles_themes(parametres):
    from prepa.colles import logique

    conn = _conn()
    try:
        groupes = logique.themes(
            conn, _texte(parametres, "colleur"), _texte(parametres, "matiere"),
            _texte(parametres, "depuis"),
        )
    except ErreurSaisie as exc:
        raise ErreurRequete(str(exc)) from exc
    return {"colleurs": groupes}


# --- Calcul ---------------------------------------------------------------

def calcul_familles(parametres):
    from prepa.calcul import moteur
    from prepa.calcul.registre import familles

    conn = _conn()
    groupes = familles()
    stats = moteur.statistiques_familles(conn)
    return {
        "familles": [
            {
                "nom": nom,
                "templates": len(groupes[nom]),
                "poids": round(moteur.poids(stats.get(nom)), 2),
                "posees": (stats.get(nom) or {}).get("total", 0),
                "taux_erreur": (stats.get(nom) or {}).get("taux_erreur"),
                "mediane_ms": (stats.get(nom) or {}).get("mediane"),
            }
            for nom in sorted(groupes)
        ]
    }


def calcul_proposer(parametres):
    """Un item, et rien d'autre : le serveur ne retient aucune session."""
    from prepa.calcul import moteur

    conn = _conn()
    try:
        return moteur.proposer(
            conn, _texte(parametres, "famille"), _texte(parametres, "template"),
            _entier(parametres, "graine"),
        )
    except moteur.ErreurCalcul as exc:
        raise ErreurRequete(str(exc)) from exc


def calcul_corriger(parametres):
    from prepa.calcul import moteur

    conn = _conn()
    template = _texte(parametres, "template")
    seed = _entier(parametres, "seed")
    if not template or seed is None:
        raise ErreurRequete("template et seed sont requis")
    try:
        return moteur.corriger(
            conn, template, seed, parametres.get("reponse"),
            _entier(parametres, "duree_ms", 0),
        )
    except moteur.ErreurCalcul as exc:
        raise ErreurRequete(str(exc)) from exc


# --- Index des documents --------------------------------------------------

def index_chercher(parametres):
    from prepa.chapitres import logique as chapitres
    from prepa.indexation import logique

    requete = _texte(parametres, "requete") or ""
    if not requete:
        raise ErreurRequete("il faut quelque chose a chercher")
    conn = _conn()
    try:
        matiere = _texte(parametres, "matiere")
        type_doc = _texte(parametres, "type")
        chapitre_id = chapitres.exiger(conn, _texte(parametres, "chap")) \
            if _texte(parametres, "chap") else None
        resultats = logique.rechercher(
            conn, requete,
            chapitres.resoudre_matiere(matiere) if matiere else None,
            logique.resoudre_type(type_doc) if type_doc else None,
            chapitre_id, _entier(parametres, "nombre", 40),
        )
    except ErreurSaisie as exc:
        raise ErreurRequete(str(exc)) from exc
    return {
        "types": list(logique.TYPES_DOC),
        "fts": logique.fts_disponible(conn),
        "resultats": [
            {
                "chemin": r["chemin"], "nom": r["nom_fichier"],
                "matiere": r["matiere"] or "", "type": r["type_doc"] or "",
                "numero": r["numero"], "extraction": r["extraction"],
                "chapitre": chapitres.libelle(conn, r["chapitre_id"]).split(" ")[0],
            }
            for r in resultats
        ],
    }


def index_scanner(parametres):
    """Le balayage lit des fichiers : il peut durer, donc il part en tache."""
    from prepa.web import taches

    dossier = _texte(parametres, "dossier") or ""
    if not dossier:
        raise ErreurRequete("il faut indiquer un dossier")
    force = bool(parametres.get("force"))
    return {"tache": taches.lancer(_scan, dossier, force)}


def _scan(dossier: str, force: bool) -> dict:
    from pathlib import Path

    from prepa.indexation import logique

    racine = Path(dossier).expanduser()
    if not racine.is_dir():
        raise ValueError(f"dossier introuvable : {dossier}")
    return logique.indexer(_conn(), racine, force=force)


# --- Cartes Anki ----------------------------------------------------------

def anki_compter(parametres):
    from prepa.anki import logique

    conn = _conn()
    return {"statuts": logique.compter(conn), "types": list(logique.STATUTS)}


def anki_lister(parametres):
    from prepa.anki import logique

    conn = _conn()
    try:
        cartes = logique.lister(conn, _texte(parametres, "statut"))
    except Exception as exc:
        raise ErreurRequete(str(exc)) from exc
    return {
        "cartes": [
            {
                "id": c["id"], "statut": c["statut"], "type": c["type_carte"],
                "recto": c["recto"], "verso": c["verso"],
                "chapitre": logique.etiquette_chapitre(c), "source": c["source"] or "",
            }
            for c in cartes
        ]
    }


def anki_estimer(parametres):
    """Ce que couterait l'appel, avant de le faire. Aucun reseau ici."""
    from prepa import llm

    texte = _texte(parametres, "texte") or ""
    if not texte:
        raise ErreurRequete("les notes sont vides")
    contexte = _texte(parametres, "contexte") or ""
    envoi = f"Chapitre : {contexte}\n\n{texte}" if contexte else texte
    centimes = llm.estimer_cout(envoi, "decouper_en_cartes")
    return {
        "caracteres": len(envoi),
        "centimes": round(centimes, 1),
        "seuil": llm.SEUIL_CENTIMES,
        "accord_requis": centimes > llm.SEUIL_CENTIMES,
        "modele": llm.MODELE,
    }


def anki_proposer(parametres):
    """Lance le decoupage en tache : l'appel au modele dure une quinzaine de secondes."""
    from prepa.web import taches

    texte = _texte(parametres, "texte") or ""
    if not texte:
        raise ErreurRequete("les notes sont vides")
    return {"tache": taches.lancer(
        _decouper, texte, _texte(parametres, "chap"), bool(parametres.get("oui")),
    )}


def _decouper(texte: str, chap: str | None, oui: bool) -> dict:
    from prepa.anki import logique
    from prepa.chapitres import logique as chapitres

    conn = _conn()
    chapitre_id = chapitres.exiger(conn, chap, obligatoire=False) if chap else None
    contexte = chapitres.libelle(conn, chapitre_id) if chapitre_id else ""
    cartes = logique.proposer_texte(conn, texte, chapitre_id, contexte, oui=oui)
    return {"cartes": len(cartes), "ids": [c["id"] for c in cartes]}


def anki_decider(parametres):
    """Valide, rejette ou modifie une carte. C'est la relecture manuelle.

    Aucun raccourci : cette route ne connait que `validee` et `rejetee`, et
    n'exporte rien. L'export est ailleurs, et il refait le controle.
    """
    from prepa.anki import logique

    conn = _conn()
    identifiant = _entier(parametres, "id")
    decision = _texte(parametres, "decision")
    if identifiant is None:
        raise ErreurRequete("id manquant")
    if logique.par_id(conn, identifiant) is None:
        raise ErreurRequete(f"aucune carte d'id {identifiant}", code=404)
    recto = _texte(parametres, "recto")
    verso = _texte(parametres, "verso")
    try:
        if recto and verso:
            logique.modifier(conn, identifiant, recto, verso)
        carte = logique.decider(conn, identifiant, decision)
    except logique.ErreurAnki as exc:
        raise ErreurRequete(str(exc)) from exc
    return {"id": identifiant, "statut": carte["statut"]}


def anki_exporter(parametres):
    """Ecrit un paquet des cartes validees.

    Comme partout, cette route ne transmet aucune carte : `logique.exporter`
    va chercher elle-meme celles qui sont validees, et `apkg.ecrire` refait le
    controle. Il n'existe aucun argument par lequel un brouillon entrerait.
    """
    from pathlib import Path

    from prepa.anki import logique
    from prepa.chapitres import logique as chapitres

    conn = _conn()
    deck = _texte(parametres, "deck") or "MPSI"
    fichier = _texte(parametres, "fichier") or ""
    if not fichier:
        raise ErreurRequete("il faut nommer le fichier de sortie")
    chemin = Path(fichier).expanduser()
    if chemin.suffix != ".apkg":
        raise ErreurRequete("le fichier doit se terminer par .apkg")
    try:
        chapitre_id = chapitres.exiger(conn, _texte(parametres, "chap")) \
            if _texte(parametres, "chap") else None
        return logique.exporter(conn, deck, chemin, chapitre_id)
    except (logique.ErreurAnki, ErreurSaisie) as exc:
        raise ErreurRequete(str(exc)) from exc


# --- Anglais --------------------------------------------------------------

def anglais_etat(parametres):
    from prepa.anglais import logique

    conn = _conn()
    try:
        flux = logique.flux_configures()
        message = None
    except logique.ErreurAnglais as exc:
        flux, message = [], str(exc)
    return {
        "flux": flux,
        "probleme": message,
        "semaine": logique.semaine_courante(),
        "digests": logique.lister(conn, 20),
        "vocabulaire": logique.vocabulaire_vu(conn, 40),
    }


def anglais_digest(parametres):
    """Trois articles, donc trois appels : franchement une tache de fond."""
    from prepa.web import taches

    return {"tache": taches.lancer(
        _digest, _texte(parametres, "semaine"), _entier(parametres, "nombre", 3),
        bool(parametres.get("oui")),
    )}


def _digest(semaine, nombre, oui):
    from prepa.anglais import logique

    return logique.produire(_conn(), semaine, nombre, oui=oui)


# --- Citations ------------------------------------------------------------

def citations_lister(parametres):
    from prepa.citations import logique

    conn = _conn()
    terme = _texte(parametres, "q")
    try:
        citations = logique.trouver(conn, terme) if terme else logique.lister(conn)
    except logique.ErreurCitation as exc:
        raise ErreurRequete(str(exc)) from exc
    return {"citations": citations, "notions": logique.notions(conn)}


def citations_ajouter(parametres):
    from prepa.citations import logique

    conn = _conn()
    try:
        return logique.ajouter(
            conn,
            _texte(parametres, "texte") or "",
            _texte(parametres, "oeuvre") or "",
            _texte(parametres, "notion") or "",
            _texte(parametres, "auteur"),
            _texte(parametres, "page"),
            _texte(parametres, "contre"),
        )
    except logique.ErreurCitation as exc:
        raise ErreurRequete(str(exc)) from exc


def citations_supprimer(parametres):
    from prepa.citations import logique

    conn = _conn()
    identifiant = _entier(parametres, "id")
    if identifiant is None:
        raise ErreurRequete("id manquant")
    try:
        logique.supprimer(conn, identifiant)
    except logique.ErreurCitation as exc:
        raise ErreurRequete(str(exc), code=404) from exc
    return {"supprime": identifiant}


def citations_exporter(parametres):
    from pathlib import Path

    from prepa.citations import logique

    conn = _conn()
    fichier = _texte(parametres, "fichier") or ""
    if not fichier:
        raise ErreurRequete("il faut nommer le fichier de sortie")
    chemin = Path(fichier).expanduser()
    if chemin.suffix != ".apkg":
        raise ErreurRequete("le fichier doit se terminer par .apkg")
    try:
        return logique.exporter(
            conn, _texte(parametres, "deck") or "MPSI::Citations", chemin,
            _texte(parametres, "notion"),
        )
    except logique.ErreurCitation as exc:
        raise ErreurRequete(str(exc)) from exc


# --- Cout -----------------------------------------------------------------

def cout_resume(parametres):
    """Un cumul, jamais une evolution : ni serie temporelle, ni tendance."""
    from prepa import db as base
    from prepa import llm

    conn = _conn()
    if not base.table_existe(conn, "llm_appels"):
        return {"appels": 0, "operations": []}
    return llm.resume_cout(conn)


# --- Taches ---------------------------------------------------------------

def tache_etat(parametres):
    from prepa.web import taches

    identifiant = _texte(parametres, "id") or ""
    etat = taches.etat(identifiant)
    if etat is None:
        raise ErreurRequete("tache inconnue ou oubliee", code=404)
    return etat


# --- Table des routes -----------------------------------------------------
# Une entree par route : (methode, chemin) -> fonction. Le serveur ne connait
# rien d'autre de l'API, et ajouter une route ne le modifie pas.

ROUTES = {
    ("GET", "/api/chapitres"): chapitres_lister,
    ("GET", "/api/carnet/options"): carnet_options,
    ("GET", "/api/carnet"): carnet_lister,
    ("POST", "/api/carnet"): carnet_ajouter,
    ("POST", "/api/carnet/supprimer"): carnet_supprimer,
    ("GET", "/api/carnet/stats"): carnet_statistiques,
    ("GET", "/api/colles"): colles_lister,
    ("POST", "/api/colles"): colles_ajouter,
    ("POST", "/api/colles/supprimer"): colles_supprimer,
    ("GET", "/api/colles/themes"): colles_themes,
    ("GET", "/api/calcul/familles"): calcul_familles,
    ("GET", "/api/calcul/item"): calcul_proposer,
    ("POST", "/api/calcul/reponse"): calcul_corriger,
    ("GET", "/api/index"): index_chercher,
    ("POST", "/api/index/scan"): index_scanner,
    ("GET", "/api/anki"): anki_lister,
    ("GET", "/api/anki/compter"): anki_compter,
    ("POST", "/api/anki/estimer"): anki_estimer,
    ("POST", "/api/anki/proposer"): anki_proposer,
    ("POST", "/api/anki/decider"): anki_decider,
    ("POST", "/api/anki/export"): anki_exporter,
    ("GET", "/api/anglais"): anglais_etat,
    ("POST", "/api/anglais/digest"): anglais_digest,
    ("GET", "/api/citations"): citations_lister,
    ("POST", "/api/citations"): citations_ajouter,
    ("POST", "/api/citations/supprimer"): citations_supprimer,
    ("POST", "/api/citations/export"): citations_exporter,
    ("GET", "/api/cout"): cout_resume,
    ("GET", "/api/tache"): tache_etat,
}
