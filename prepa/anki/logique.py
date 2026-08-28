"""Cartes Anki : proposition, validation, export. Aucun affichage ici.

Le module tient un seul invariant, et tout le reste est a son service :
**une carte ne sort d'ici que si son statut vaut `validee`**. Une carte fausse
generee automatiquement puis apprise par coeur coute plus cher que pas de carte
du tout, et l'erreur ne se voit qu'au concours.

L'invariant est garanti par construction, pas par vigilance : `exporter` va
chercher les cartes elle-meme et n'a aucun parametre par lequel une carte
pourrait entrer. La verification de `_ecrire_paquet` est une seconde barriere,
pour le jour ou quelqu'un refactorisera la premiere.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from prepa import apkg, db

STATUTS = ["brouillon", "validee", "rejetee", "exportee"]

# Le verrou vit dans `apkg`, partage avec `anglais` et `citations` : un seul
# exemplaire, pour qu'il ne puisse pas diverger d'un module a l'autre.
STATUT_EXPORTABLE = apkg.STATUT_EXPORTABLE


class ErreurAnki(Exception):
    """Erreur metier du module : message destine a l'utilisateur."""


# --- Requetes SQL, toutes regroupees ici ---------------------------------

REQUETE_CARTE = (
    "SELECT c.*, ch.matiere AS chap_matiere, ch.numero AS chap_numero,"
    " ch.titre AS chap_titre FROM cartes c"
    " LEFT JOIN chapitres ch ON ch.id = c.chapitre_id"
)


def _inserer(conn, guid, chapitre_id, type_carte, recto, verso, source):
    return conn.execute(
        "INSERT INTO cartes (guid, chapitre_id, type_carte, recto, verso, source)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (guid, chapitre_id, type_carte, recto, verso, source),
    ).lastrowid


def _selectionner(conn, statut=None, chapitre_id=None, limite=None):
    conditions, params = [], []
    if statut:
        conditions.append("c.statut = ?")
        params.append(statut)
    if chapitre_id is not None:
        conditions.append("c.chapitre_id = ?")
        params.append(chapitre_id)
    sql = REQUETE_CARTE
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY c.id"
    if limite:
        sql += " LIMIT ?"
        params.append(limite)
    return db.lignes(conn, sql, params)


def _par_id(conn, carte_id):
    return db.une_ligne(conn, f"{REQUETE_CARTE} WHERE c.id = ?", (carte_id,))


def _changer_statut(conn, carte_id, statut):
    horodatage = "datetime('now')" if statut == STATUT_EXPORTABLE else "valide_le"
    conn.execute(
        f"UPDATE cartes SET statut = ?, valide_le = {horodatage} WHERE id = ?",
        (statut, carte_id),
    )


def _modifier_texte(conn, carte_id, recto, verso):
    conn.execute("UPDATE cartes SET recto = ?, verso = ? WHERE id = ?",
                 (recto, verso, carte_id))


def _marquer_exportees(conn, ids):
    clause, params = db.clause_in("id", ids)
    conn.execute(f"UPDATE cartes SET statut = 'exportee' WHERE {clause}", params)


def _compter_par_statut(conn):
    return db.lignes(conn, "SELECT statut, COUNT(*) AS n FROM cartes GROUP BY statut")


# --- Lecture -------------------------------------------------------------

def compter(conn) -> dict[str, int]:
    """Le nombre de cartes par statut, zeros compris."""
    resultat = {statut: 0 for statut in STATUTS}
    for ligne in _compter_par_statut(conn):
        resultat[ligne["statut"]] = ligne["n"]
    return resultat


def lister(conn, statut: str | None = None, chapitre_id: int | None = None) -> list[dict]:
    """Les cartes, filtrees. Retourne des dictionnaires, pas des lignes SQL."""
    if statut is not None and statut not in STATUTS:
        raise ErreurAnki(f"statut inconnu : {statut!r}\n  connus : {', '.join(STATUTS)}")
    return [dict(ligne) for ligne in _selectionner(conn, statut, chapitre_id)]


def par_id(conn, carte_id: int) -> dict | None:
    """Une carte, ou None. Point d'entree public."""
    ligne = _par_id(conn, carte_id)
    return dict(ligne) if ligne else None


def decider(conn, carte_id: int, statut: str) -> dict:
    """Applique une decision de relecture a une carte.

    N'accepte que `validee` et `rejetee` : c'est la relecture manuelle, pas un
    moyen de placer une carte dans n'importe quel etat. `exportee` s'obtient en
    exportant, et rien d'autre ne le donne.
    """
    if statut not in {"validee", "rejetee"}:
        raise ErreurAnki(
            f"decision invalide : {statut!r}\n  attendu : validee ou rejetee"
        )
    if _par_id(conn, carte_id) is None:
        raise ErreurAnki(f"aucune carte d'id {carte_id}")
    _changer_statut(conn, carte_id, statut)
    return dict(_par_id(conn, carte_id))


def modifier(conn, carte_id: int, recto: str, verso: str) -> dict:
    """Corrige le texte d'une carte, sans changer son statut.

    Editer n'est pas approuver : une carte modifiee reste a relire.
    """
    recto, verso = (recto or "").strip(), (verso or "").strip()
    if not recto or not verso:
        raise ErreurAnki("le recto et le verso ne peuvent pas etre vides")
    if _par_id(conn, carte_id) is None:
        raise ErreurAnki(f"aucune carte d'id {carte_id}")
    _modifier_texte(conn, carte_id, recto, verso)
    return dict(_par_id(conn, carte_id))


def etiquette_chapitre(carte: dict) -> str:
    if not carte.get("chap_matiere"):
        return ""
    return f"{carte['chap_matiere'][0]}{carte['chap_numero']}"


# --- Proposition ---------------------------------------------------------

def lire_notes(chemin: str | Path) -> str:
    chemin = Path(chemin)
    try:
        texte = chemin.read_text(encoding="utf-8")
    except OSError as exc:
        raise ErreurAnki(f"fichier illisible : {chemin}") from exc
    if not texte.strip():
        raise ErreurAnki(f"fichier vide : {chemin}")
    return texte


def _llm():
    """Importe `llm` au dernier moment, et traduit son absence.

    `anki ls`, `valider` et `export` ne doivent pas charger le LLM : seul
    `proposer` en a besoin. Et si le fichier a disparu, l'utilisateur merite un
    message, pas une trace.
    """
    try:
        from prepa import llm
    except ImportError as exc:
        raise ErreurAnki(
            "le module `prepa.llm` est introuvable : `anki proposer` en depend\n"
            "  les autres commandes anki fonctionnent sans lui"
        ) from exc
    return llm


def proposer(conn, chemin, chapitre_id=None, contexte="", oui=False, sortie=None) -> list[dict]:
    """Decoupe un fichier de notes en cartes, inserees en `brouillon`.

    Rien n'est exporte ici et rien ne peut l'etre : la colonne `statut` a
    `brouillon` pour valeur par defaut, et cette fonction ne la renseigne pas.

    Les erreurs du LLM ressortent en `ErreurAnki` : le CLI n'a pas a connaitre
    la taxonomie d'exceptions de `llm.py`, et n'a donc pas a l'importer pour
    les rattraper — ce qui le ferait echouer quand le module est absent.
    """
    return proposer_texte(
        conn, lire_notes(chemin), chapitre_id, contexte, oui, sortie, source=str(chemin)
    )


def proposer_texte(conn, texte, chapitre_id=None, contexte="", oui=False, sortie=None,
                   source="(colle)") -> list[dict]:
    """Meme chose a partir du texte lui-meme.

    L'interface web colle des notes plutot que de designer un fichier : le
    fichier vit dans le conteneur, et un selecteur de chemin serait plus long a
    utiliser qu'un copier-coller.
    """
    llm = _llm()
    if not texte.strip():
        raise ErreurAnki("les notes sont vides")
    try:
        cartes = llm.decouper_en_cartes(texte, contexte=contexte, oui=oui, sortie=sortie)
    except (llm.LLMIndisponible, llm.AccordRequis, llm.ReponseInutilisable) as exc:
        raise ErreurAnki(str(exc)) from exc
    if not cartes:
        return []
    inserees = []
    for carte in cartes:
        if carte.get("type_carte") not in llm.TYPES_CARTES:
            continue        # le schema le garantit, mais on ne fait pas confiance
        carte_id = _inserer(
            conn, str(uuid.uuid4()), chapitre_id, carte["type_carte"],
            carte["recto"].strip(), carte["verso"].strip(), source,
        )
        inserees.append(dict(_par_id(conn, carte_id)))
    return inserees


# --- Validation ----------------------------------------------------------

DECISIONS = {"v": "validee", "r": "rejetee"}


def valider(conn, chapitre_id=None, entree=None, sortie=None) -> dict[str, int]:
    """Boucle carte par carte sur les brouillons.

    Chaque decision est ecrite immediatement : la connexion est en autocommit,
    donc une interruption ne perd que la carte en cours d'examen. Relancer
    reprend la ou on s'etait arrete, puisque les cartes traitees ne sont plus
    des brouillons.
    """
    entree = entree or input
    sortie = sortie or print
    bilan = {"validee": 0, "rejetee": 0, "passe": 0, "editee": 0}

    for ligne in _selectionner(conn, statut="brouillon", chapitre_id=chapitre_id):
        carte = dict(ligne)
        # Relu a chaque tour : une carte editee doit etre revue telle qu'editee.
        while True:
            sortie(_presenter(carte))
            try:
                choix = entree("  [v]alider [r]ejeter [e]diter [p]asser [q]uitter > ")
            except EOFError:
                return bilan
            choix = (choix or "").strip().lower()[:1]
            if choix == "q":
                return bilan
            if choix in DECISIONS:
                _changer_statut(conn, carte["id"], DECISIONS[choix])
                bilan[DECISIONS[choix]] += 1
                break
            if choix == "p":
                bilan["passe"] += 1
                break
            if choix == "e":
                modifiee = _editer(carte, entree, sortie)
                if modifiee is None:
                    return bilan
                _modifier_texte(conn, carte["id"], modifiee["recto"], modifiee["verso"])
                carte = modifiee
                bilan["editee"] += 1
                continue        # on repropose la carte editee, sans la valider d'office
            sortie("  reponse non comprise")
    return bilan


def _presenter(carte: dict) -> str:
    chap = etiquette_chapitre(carte)
    entete = f"#{carte['id']}  {carte['type_carte']}" + (f"  {chap}" if chap else "")
    return f"\n{entete}\n  recto : {carte['recto']}\n  verso : {carte['verso']}"


def _editer(carte: dict, entree, sortie) -> dict | None:
    """Ressaisie du recto et du verso. Entree vide = on garde l'existant."""
    modifiee = dict(carte)
    for champ in ("recto", "verso"):
        sortie(f"  {champ} actuel : {carte[champ]}")
        try:
            saisie = entree(f"  nouveau {champ} (vide = inchange) > ")
        except EOFError:
            return None
        if saisie and saisie.strip():
            modifiee[champ] = saisie.strip()
    return modifiee


# --- Export --------------------------------------------------------------

def exporter(conn, deck: str, chemin: str | Path, chapitre_id=None) -> dict:
    """Ecrit un paquet Anki des cartes validees, et elles seules.

    Cette fonction ne prend aucune carte en parametre : elle va les chercher.
    C'est la forme du verrou — il n'existe pas d'argument par lequel un
    brouillon pourrait entrer, donc aucune combinaison d'options ne l'ouvre.
    """
    cartes = [dict(ligne) for ligne in _selectionner(
        conn, statut=STATUT_EXPORTABLE, chapitre_id=chapitre_id
    )]
    if not cartes:
        attente = compter(conn)["brouillon"]
        message = "aucune carte validee a exporter"
        if attente:
            message += (
                f"\n  {attente} carte{'s' if attente > 1 else ''} en attente de "
                "validation : lance `prepa anki valider`"
            )
        raise ErreurAnki(message)

    chemin = Path(chemin)
    _ecrire_paquet(deck.strip(), cartes, chemin)
    _marquer_exportees(conn, [c["id"] for c in cartes])
    return {"deck": deck.strip(), "chemin": str(chemin), "cartes": len(cartes)}


def _ecrire_paquet(deck: str, cartes: list[dict], chemin: Path) -> None:
    """Delegue a `apkg`, qui porte le verrou pour les trois modules.

    Le refus d'`apkg` ressort en `ErreurAnki` : l'appelant d'un module n'a pas a
    connaitre le type d'exception de la bibliotheque qu'il utilise.
    """
    for carte in cartes:
        carte["tags"] = [t for t in (carte["type_carte"], etiquette_chapitre(carte)) if t]
    try:
        apkg.ecrire(deck, cartes, chemin)
    except apkg.ErreurExport as exc:
        raise ErreurAnki(str(exc)) from exc


