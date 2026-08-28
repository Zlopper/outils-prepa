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
}
