"""Digest de presse anglophone : recuperation, analyse, fiche, vocabulaire.

Le module fabrique une fiche de lecture hebdomadaire a partir de flux RSS, et
des cartes de vocabulaire a partir des mots non triviaux rencontres.

Deux regles gouvernent le reste.

**Un mot deja vu n'est jamais represente.** `vocabulaire.mot` est unique sur une
forme normalisee ; sans normalisation, « Sluggish » et « sluggish » seraient
deux entrees et le mot reviendrait chaque semaine. C'est le seul interet d'un
digest hebdomadaire : ne pas rabacher.

**Les cartes produites sont des brouillons.** Elles rejoignent la table
`cartes` et suivent le meme cycle que celles du module `anki`, avec le meme
verrou d'export. Une traduction inventee apprise par coeur est aussi nuisible
qu'un theoreme faux.

Aucun affichage ici : les fonctions retournent des donnees.
"""

from __future__ import annotations

import json
import uuid
from datetime import date
from pathlib import Path

from prepa import db
from prepa.util import normaliser

ARTICLES_PAR_DIGEST = 3

# Un flux RSS ne livre qu'un resume, pas l'article. En dessous de ce seuil il
# n'y a rien a extraire : trois phrases ne contiennent pas de vocabulaire non
# trivial, et l'appel serait paye pour rien. On prend l'entree suivante.
TEXTE_MINIMUM = 300

# Le vocabulaire produit des cartes de ce type ; il est deja dans le CHECK de
# la table `cartes` depuis la migration 008.
TYPE_CARTE = "vocabulaire"


class ErreurAnglais(Exception):
    """Erreur metier du module : message destine a l'utilisateur."""


# --- Requetes SQL, toutes regroupees ici ---------------------------------

def _digest_de_la_semaine(conn, semaine):
    return db.une_ligne(conn, "SELECT * FROM digests WHERE semaine = ?", (semaine,))


def _creer_digest(conn, semaine):
    return conn.execute("INSERT INTO digests (semaine) VALUES (?)", (semaine,)).lastrowid


def _enregistrer_chemin(conn, digest_id, chemin):
    conn.execute("UPDATE digests SET chemin_md = ? WHERE id = ?", (chemin, digest_id))


def _url_connue(conn, url):
    return db.une_ligne(conn, "SELECT id FROM articles WHERE url = ?", (url,)) is not None


def _inserer_article(conn, digest_id, titre, url, source, publie_le, resume, faits):
    return conn.execute(
        "INSERT INTO articles (digest_id, titre, url, source, publie_le, resume,"
        " faits_chiffres) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (digest_id, titre, url, source, publie_le, resume, json.dumps(faits, ensure_ascii=False)),
    ).lastrowid


def _mots_connus(conn, mots):
    if not mots:
        return set()
    clause, params = db.clause_in("mot", list(mots))
    return {l["mot"] for l in db.lignes(conn, f"SELECT mot FROM vocabulaire WHERE {clause}", params)}


def _inserer_mot(conn, mot, affichage, traduction, contexte, article_id, carte_id):
    return conn.execute(
        "INSERT INTO vocabulaire (mot, affichage, traduction, contexte, article_id, carte_id)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (mot, affichage, traduction, contexte, article_id, carte_id),
    ).lastrowid


def _inserer_carte(conn, guid, recto, verso, source):
    return conn.execute(
        "INSERT INTO cartes (guid, type_carte, recto, verso, source)"
        " VALUES (?, ?, ?, ?, ?)",
        (guid, TYPE_CARTE, recto, verso, source),
    ).lastrowid


def _articles_du_digest(conn, digest_id):
    return db.lignes(conn, "SELECT * FROM articles WHERE digest_id = ? ORDER BY id", (digest_id,))


def _vocabulaire_du_digest(conn, digest_id):
    return db.lignes(
        conn,
        "SELECT v.* FROM vocabulaire v JOIN articles a ON a.id = v.article_id"
        " WHERE a.digest_id = ? ORDER BY v.id",
        (digest_id,),
    )


def _vocabulaire_recent(conn, limite):
    return db.lignes(
        conn,
        "SELECT v.*, c.statut FROM vocabulaire v"
        " LEFT JOIN cartes c ON c.id = v.carte_id"
        " ORDER BY v.id DESC LIMIT ?",
        (limite,),
    )


def _digests(conn, limite=20):
    return db.lignes(
        conn,
        "SELECT d.*, COUNT(a.id) AS articles FROM digests d"
        " LEFT JOIN articles a ON a.digest_id = d.id"
        " GROUP BY d.id ORDER BY d.semaine DESC LIMIT ?",
        (limite,),
    )


# --- Semaine et configuration -------------------------------------------

def semaine_courante(jour: date | None = None) -> str:
    """Identifiant ISO de la semaine, par exemple `2026-W38`."""
    jour = jour or date.today()
    annee, numero, _ = jour.isocalendar()
    return f"{annee}-W{numero:02d}"


def flux_configures() -> list[str]:
    """Les flux RSS, lus dans config.toml. Jamais en dur dans le code."""
    config = db.lire_config()
    flux = (config.get("anglais") or {}).get("flux") or []
    if not isinstance(flux, list) or not all(isinstance(f, str) for f in flux):
        raise ErreurAnglais(
            "la cle `flux` de la section [anglais] doit etre une liste d'URL"
        )
    if not flux:
        raise ErreurAnglais(
            f"aucun flux configure\n"
            f"  ajoute-les dans {db.chemin_config()} :\n"
            "    [anglais]\n"
            '    flux = ["https://feeds.bbci.co.uk/news/world/rss.xml"]'
        )
    return flux


def _feedparser():
    try:
        import feedparser
    except ImportError as exc:
        raise ErreurAnglais(
            "la bibliotheque `feedparser` n'est pas installee\n"
            "  installe-la avec : pip install 'prepa[anglais]'"
        ) from exc
    return feedparser


# --- Recuperation --------------------------------------------------------

def recuperer(conn, flux: list[str], nombre: int = ARTICLES_PAR_DIGEST) -> list[dict]:
    """Prend les premiers articles inedits des flux, en alternant les sources.

    L'alternance evite qu'un flux prolixe fournisse les trois articles de la
    semaine : on prend une entree par flux avant d'en reprendre une au premier.
    """
    feedparser = _feedparser()
    par_flux = []
    for url in flux:
        analyse = feedparser.parse(url)
        source = (getattr(analyse, "feed", None) or {}).get("title") or url
        par_flux.append([(source, e) for e in (getattr(analyse, "entries", None) or [])])

    retenus, rang = [], 0
    while len(retenus) < nombre and any(rang < len(f) for f in par_flux):
        for entrees in par_flux:
            if rang >= len(entrees) or len(retenus) >= nombre:
                continue
            source, entree = entrees[rang]
            lien = (entree.get("link") or "").strip()
            titre = (entree.get("title") or "").strip()
            if not lien or not titre or _url_connue(conn, lien):
                continue
            if any(r["url"] == lien for r in retenus):
                continue
            texte = _texte_de(entree)
            if len(texte) < TEXTE_MINIMUM:
                continue
            retenus.append({
                "titre": titre,
                "url": lien,
                "source": source,
                "publie_le": entree.get("published") or entree.get("updated"),
                "texte": texte,
            })
        rang += 1
    return retenus


def _texte_de(entree) -> str:
    """Le texte exploitable d'une entree RSS, sans balises."""
    brut = ""
    contenus = entree.get("content") or []
    if contenus:
        brut = contenus[0].get("value") or ""
    if not brut:
        brut = entree.get("summary") or entree.get("description") or ""
    return _sans_balises(brut)


def _sans_balises(html: str) -> str:
    """Retire les balises d'un fragment HTML de flux RSS.

    Une expression reguliere suffit : le contenu vient d'un flux, pas d'une page
    arbitraire, et on cherche du texte a lire, pas a reconstruire un document.
    """
    import html as module_html
    import re

    texte = re.sub(r"<[^>]+>", " ", html)
    return " ".join(module_html.unescape(texte).split())


# --- Digest --------------------------------------------------------------

def produire(conn, semaine=None, nombre=ARTICLES_PAR_DIGEST, oui=False,
             dossier=None, sortie=None) -> dict:
    """Recupere, analyse, enregistre, et ecrit la fiche markdown.

    Retourne un bilan. N'exporte aucun paquet : les cartes de vocabulaire
    naissent en `brouillon` et passent par `prepa anki valider` comme les
    autres. Il n'existe qu'un seul chemin d'export dans l'outil.
    """
    from prepa import llm

    sortie = sortie or (lambda _: None)
    semaine = semaine or semaine_courante()
    if _digest_de_la_semaine(conn, semaine) is not None:
        raise ErreurAnglais(
            f"le digest de la semaine {semaine} existe deja\n"
            "  supprime-le ou vise une autre semaine avec --semaine"
        )

    articles = recuperer(conn, flux_configures(), nombre)
    if not articles:
        raise ErreurAnglais(
            "aucun article inedit exploitable dans les flux configures\n"
            "  soit tous ont deja ete traites, soit leurs resumes font moins de\n"
            f"  {TEXTE_MINIMUM} caracteres — un flux RSS ne livre pas l'article entier,\n"
            "  et certaines sources n'en donnent qu'une ligne"
        )

    digest_id = _creer_digest(conn, semaine)
    bilan = {"semaine": semaine, "articles": [], "mots": 0, "deja_vus": 0, "faits": 0}

    for article in articles:
        sortie(f"  {article['titre'][:70]}")
        try:
            analyse = llm.analyser_article(article["texte"], oui=oui, sortie=sortie)
        except (llm.LLMIndisponible, llm.AccordRequis, llm.ReponseInutilisable) as exc:
            raise ErreurAnglais(str(exc)) from exc

        article_id = _inserer_article(
            conn, digest_id, article["titre"], article["url"], article["source"],
            article["publie_le"], article["texte"][:800], analyse["faits"],
        )
        neufs, deja = _enregistrer_vocabulaire(conn, analyse["vocabulaire"], article_id,
                                               article["url"])
        bilan["mots"] += neufs
        bilan["deja_vus"] += deja
        bilan["faits"] += len(analyse["faits"])
        bilan["articles"].append({"titre": article["titre"], "url": article["url"],
                                  "source": article["source"], "mots": neufs})

    chemin = ecrire_fiche(conn, digest_id, semaine, dossier)
    _enregistrer_chemin(conn, digest_id, str(chemin))
    bilan["fiche"] = str(chemin)
    return bilan


def _enregistrer_vocabulaire(conn, vocabulaire, article_id, source) -> tuple[int, int]:
    """Insere les mots inedits et leur carte. Retourne (neufs, deja vus)."""
    candidats = {}
    for entree in vocabulaire:
        affichage = (entree.get("terme") or "").strip()
        if not affichage:
            continue
        candidats.setdefault(normaliser(affichage), entree | {"terme": affichage})

    connus = _mots_connus(conn, candidats.keys())
    neufs = 0
    for mot, entree in candidats.items():
        if mot in connus:
            continue
        traduction = (entree.get("traduction") or "").strip()
        contexte = (entree.get("contexte") or "").strip()
        verso = traduction + (f"\n\n<i>{contexte}</i>" if contexte else "")
        carte_id = _inserer_carte(conn, str(uuid.uuid4()), entree["terme"], verso, source)
        _inserer_mot(conn, mot, entree["terme"], traduction, contexte, article_id, carte_id)
        neufs += 1
    return neufs, len(candidats) - neufs


# --- Fiche markdown ------------------------------------------------------

def ecrire_fiche(conn, digest_id, semaine, dossier=None) -> Path:
    """Ecrit la fiche de lecture. Retourne son chemin."""
    dossier = Path(dossier) if dossier else Path.cwd()
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"digest-{semaine}.md"
    chemin.write_text(rendre_fiche(conn, digest_id, semaine), encoding="utf-8")
    return chemin


def rendre_fiche(conn, digest_id, semaine) -> str:
    """Le texte de la fiche. Separe de l'ecriture pour rester testable."""
    lignes = [f"# Digest — semaine {semaine}", ""]
    vocabulaire = _vocabulaire_du_digest(conn, digest_id)

    for article in _articles_du_digest(conn, digest_id):
        lignes += [f"## {article['titre']}", ""]
        meta = [m for m in (article["source"], article["publie_le"]) if m]
        if meta:
            lignes += [" — ".join(meta), ""]
        lignes += [f"<{article['url']}>", ""]

        faits = json.loads(article["faits_chiffres"] or "[]")
        if faits:
            lignes += ["**Faits chiffres**", ""]
            for fait in faits:
                unite = f" {fait.get('unite', '')}".rstrip()
                lignes.append(f"- {fait.get('chiffre', '')}{unite} — {fait.get('description', '')}")
            lignes.append("")

        mots = [v for v in vocabulaire if v["article_id"] == article["id"]]
        if mots:
            lignes += ["**Vocabulaire**", ""]
            for mot in mots:
                lignes.append(f"- **{mot['affichage']}** — {mot['traduction']}")
                if mot["contexte"]:
                    lignes.append(f"  > {mot['contexte']}")
            lignes.append("")

    if len(lignes) == 2:
        lignes.append("_Aucun article retenu cette semaine._")
    return "\n".join(lignes).rstrip() + "\n"


# --- Lecture -------------------------------------------------------------

def digest_de(conn, semaine: str) -> dict | None:
    """Le digest d'une semaine, ou None. Point d'entree public du CLI."""
    ligne = _digest_de_la_semaine(conn, semaine)
    return dict(ligne) if ligne else None


def lister(conn, limite: int = 20) -> list[dict]:
    return [dict(l) for l in _digests(conn, limite)]


def vocabulaire_vu(conn, limite: int = 50) -> list[dict]:
    """Le vocabulaire deja rencontre, du plus recent au plus ancien."""
    return [dict(l) for l in _vocabulaire_recent(conn, limite)]
