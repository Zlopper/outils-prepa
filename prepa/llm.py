"""Appels au modele de langage : le seul fichier du projet qui importe `anthropic`.

Trois precautions gouvernent ce module, dans cet ordre.

**La cle ne touche jamais le disque du projet.** Elle vient de la variable
d'environnement `ANTHROPIC_API_KEY` et de nulle part ailleurs — surtout pas de
`config.toml`, qui finit copie, partage ou pousse dans un depot.

**Un appel deja paye n'est pas repaye.** Les reponses sont mises en cache sous
`~/.cache/prepa/llm/`. La cle de cache hache trois choses : le contenu envoye,
**le texte du prompt** et l'identifiant du modele. Oublier le prompt dans la
cle est le piege classique : corriger un prompt reservirait silencieusement les
anciennes reponses, et tout aurait l'air de fonctionner.

**Rien ne part sur le reseau sans etre annonce.** Chaque appel dit ce qu'il
s'apprete a envoyer, et au-dela d'un seuil il exige un accord explicite.

Ce module n'expose aucune commande CLI et n'est jamais charge au demarrage.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from prepa import db

# Identifiant exact, sans suffixe de date. Sonnet plutot qu'Opus : sur une annee
# de cours l'ecart se chiffre en euros, et chaque carte est de toute facon relue
# a la main avant d'entrer dans un paquet. Le modele entre dans la cle de cache,
# donc en changer invalide les reponses deja obtenues — c'est voulu : deux
# modeles ne decoupent pas un cours de la meme facon.
MODELE = "claude-sonnet-5"

# Tarifs Anthropic, dollars par million de tokens (entree, sortie). Ils servent
# a estimer une depense avant de la faire, jamais a facturer : c'est un ordre de
# grandeur affiche a l'utilisateur, pas une comptabilite.
TARIFS = {
    "claude-opus-5": (5.00, 25.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-haiku-4-5": (1.00, 5.00),
}

# Le francais accentue et le LaTeX tournent autour de 3,5 caracteres par token.
# L'estimation reste hors ligne : le garde-fou doit s'exprimer avant tout appel
# reseau, y compris avant un comptage de tokens qui en serait un.
CARACTERES_PAR_TOKEN = 3.5

# Chaque appel porte un socle qui ne depend pas du contenu : le prompt systeme,
# le schema JSON de sortie, l'enveloppe du message. Calibre sur un appel reel
# (547 caracteres envoyes, 1181 tokens d'entree factures) : le socle explique
# l'ecart, et sans lui l'estimation serait fausse d'un facteur trois sur les
# petits envois.
SOCLE_ENTREE = 1_000

# La sortie ne se modelise pas de la meme facon selon l'operation, et l'ignorer
# coutait un facteur deux. Chaque entree est (socle, tokens par caractere
# d'entree), calibree sur des appels reels :
#   decouper_en_cartes : 547 car. -> 750 tokens. Plus de notes, plus de cartes :
#                        la sortie suit l'entree.
#   analyser_article   : 610 car. -> 2020 tokens. La sortie est bornee par le
#                        nombre d'entrees de vocabulaire demandees, pas par la
#                        taille de l'article : elle est quasi constante.
# Le socle couvre les tokens de raisonnement, factures comme de la sortie.
SORTIE_MODELE = {
    "decouper_en_cartes": (600, 0.8 / CARACTERES_PAR_TOKEN),
    "analyser_article": (1_900, 0.3 / CARACTERES_PAR_TOKEN),
}
SORTIE_PAR_DEFAUT = (1_000, 0.8 / CARACTERES_PAR_TOKEN)

# Au-dela, l'utilisateur doit dire oui. Exprime en centimes et non en
# caracteres : « 20 000 caracteres » ne veut rien dire pour personne, « 10
# centimes » si. Un chapitre de cours long passe sans friction ; un fichier
# envoye par erreur s'arrete net.
SEUIL_CENTIMES = 10.0

MAX_TOKENS = 16_000


class LLMIndisponible(Exception):
    """Ni cle, ni bibliotheque, ni reseau : l'appel ne peut pas avoir lieu."""


class AccordRequis(Exception):
    """L'envoi depasse le seuil et n'a pas ete confirme."""


class ReponseInutilisable(Exception):
    """Le modele a repondu, mais pas ce qu'on lui demandait."""


# --- Prompts, cache, journal ---------------------------------------------

def dossier_prompts() -> Path:
    return Path(__file__).parent / "prompts"


def lire_prompt(nom: str) -> str:
    """Le texte du prompt, lu a chaque appel : il entre dans la cle de cache."""
    chemin = dossier_prompts() / f"{nom}.txt"
    try:
        return chemin.read_text(encoding="utf-8")
    except OSError as exc:
        raise LLMIndisponible(f"prompt introuvable : {chemin}") from exc


def dossier_cache() -> Path:
    racine = os.environ.get("XDG_CACHE_HOME") or "~/.cache"
    return Path(racine).expanduser() / "prepa" / "llm"


def cle_cache(contenu: str, prompt: str, modele: str) -> str:
    """Hache le triplet complet.

    Les trois parts sont separees par un octet qui n'apparait pas dans du texte,
    faute de quoi deux decoupages differents du meme flux donneraient la meme
    empreinte.
    """
    empreinte = hashlib.sha256()
    for part in (modele, prompt, contenu):
        empreinte.update(part.encode("utf-8"))
        empreinte.update(b"\x00")
    return empreinte.hexdigest()


def _cache_lire(cle: str) -> dict | None:
    chemin = dossier_cache() / f"{cle}.json"
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None      # cache absent ou corrompu : on rappellera, sans bruit


def _cache_ecrire(cle: str, valeur: dict) -> None:
    dossier = dossier_cache()
    dossier.mkdir(parents=True, exist_ok=True)
    provisoire = dossier / f"{cle}.json.tmp"
    provisoire.write_text(json.dumps(valeur, ensure_ascii=False), encoding="utf-8")
    provisoire.replace(dossier / f"{cle}.json")   # remplacement atomique


def journaliser(operation: str, modele: str, tokens_in, tokens_out, cache_hit: bool) -> None:
    """Ecrit une ligne de cout. Jamais relu par la logique metier."""
    conn = db.connexion()
    conn.execute(
        "INSERT INTO llm_appels (modele, operation, tokens_in, tokens_out, cache_hit)"
        " VALUES (?, ?, ?, ?, ?)",
        (modele, operation, tokens_in, tokens_out, 1 if cache_hit else 0),
    )


def _journal_par_operation(conn):
    return db.lignes(
        conn,
        "SELECT operation, modele, COUNT(*) AS appels, SUM(cache_hit) AS caches,"
        " SUM(COALESCE(tokens_in, 0)) AS tokens_in,"
        " SUM(COALESCE(tokens_out, 0)) AS tokens_out"
        " FROM llm_appels GROUP BY operation, modele ORDER BY operation, modele",
    )


def cout_reel(modele: str, tokens_in: int, tokens_out: int) -> float:
    """Cout d'un appel deja passe, en centimes, d'apres les tokens factures."""
    prix_entree, prix_sortie = TARIFS.get(modele, TARIFS["claude-sonnet-5"])
    return (tokens_in * prix_entree + tokens_out * prix_sortie) / 1e6 * 100


def cout_journalise(conn) -> list[dict]:
    """Le journal agrege par operation. Retourne des donnees, n'affiche rien.

    Lire `llm_appels` est une exception assumee a la regle « ce journal n'est
    jamais lu par la logique metier » : c'est de l'affichage, pas une decision.
    Rien ici ne modifie le comportement de l'outil.
    """
    resultat = []
    for ligne in _journal_par_operation(conn):
        d = dict(ligne)
        d["centimes"] = cout_reel(d["modele"], d["tokens_in"], d["tokens_out"])
        d["reseau"] = d["appels"] - (d["caches"] or 0)
        resultat.append(d)
    return resultat


def resume_cout(conn) -> dict:
    """Le cumul, tous appels confondus. Un etat, pas une tendance."""
    par_operation = cout_journalise(conn)
    return {
        "operations": par_operation,
        "appels": sum(d["appels"] for d in par_operation),
        "reseau": sum(d["reseau"] for d in par_operation),
        "caches": sum(d["caches"] or 0 for d in par_operation),
        "tokens_in": sum(d["tokens_in"] for d in par_operation),
        "tokens_out": sum(d["tokens_out"] for d in par_operation),
        "centimes": sum(d["centimes"] for d in par_operation),
    }


# --- L'appel -------------------------------------------------------------

def _client():
    """Importe `anthropic` au dernier moment et construit le client.

    L'import tardif garde la dependance optionnelle : le reste de l'outil
    fonctionne sans elle, et le CLI ne la charge jamais au demarrage.
    """
    try:
        import anthropic
    except ImportError as exc:
        raise LLMIndisponible(
            "la bibliotheque `anthropic` n'est pas installee\n"
            "  installe-la avec : pip install 'prepa[llm]'"
        ) from exc
    cle = os.environ.get("ANTHROPIC_API_KEY")
    if not cle:
        raise LLMIndisponible(
            "la variable d'environnement ANTHROPIC_API_KEY n'est pas definie\n"
            "  exporte-la dans ton shell : export ANTHROPIC_API_KEY=sk-ant-...\n"
            "  elle n'est volontairement pas lue depuis config.toml : une cle\n"
            "  ecrite dans le projet finirait copiee ou poussee dans un depot"
        )
    # Une cle liee a une identite exige de nommer le workspace dans lequel elle
    # agit ; une cle classique ignore l'en-tete. On l'envoie donc des qu'il est
    # renseigne, sans chercher a deviner de quel type de cle il s'agit.
    entetes = {}
    workspace = os.environ.get("ANTHROPIC_WORKSPACE_ID")
    if workspace:
        entetes["anthropic-workspace-id"] = workspace
    return anthropic.Anthropic(api_key=cle, default_headers=entetes or None)


def estimer_cout(contenu: str, operation: str, modele: str = None) -> float:
    """Cout estime d'un appel, en centimes.

    Approximation assumee, calibree sur un appel reel et non sur une intuition.
    Le but est de donner un ordre de grandeur avant de depenser, pas de predire
    la facture : le journal `llm_appels` porte les chiffres exacts, apres coup.
    """
    modele = modele or MODELE
    prix_entree, prix_sortie = TARIFS.get(modele, TARIFS["claude-sonnet-5"])
    entree = SOCLE_ENTREE + len(contenu) / CARACTERES_PAR_TOKEN
    socle, pente = SORTIE_MODELE.get(operation, SORTIE_PAR_DEFAUT)
    sortie = min(MAX_TOKENS, socle + len(contenu) * pente)
    return (entree * prix_entree + sortie * prix_sortie) / 1e6 * 100


def annonce(contenu: str, operation: str, appels: int = 1) -> str:
    """Ce qui sera envoye et ce que ca coutera, avant que ca parte."""
    centimes = estimer_cout(contenu, operation) * appels
    return (
        f"{appels} appel{'s' if appels > 1 else ''} a {MODELE}, "
        f"{len(contenu)} caracteres, cout estime ~{centimes:.1f} centime"
        f"{'s' if centimes >= 2 else ''}"
    )


def appeler(
    operation: str,
    prompt_nom: str,
    contenu: str,
    schema: dict,
    oui: bool = False,
    sortie=None,
) -> dict:
    """Un appel, mis en cache et journalise. Retourne le JSON valide par `schema`.

    `sortie` est resolu a l'appel : le module n'ecrit pas dans le terminal de sa
    propre initiative, il emet par le canal qu'on lui donne.
    """
    sortie = sortie or (lambda _: None)
    if not contenu.strip():
        raise ReponseInutilisable("rien a envoyer : le contenu est vide")

    prompt = lire_prompt(prompt_nom)
    cle = cle_cache(contenu, prompt, MODELE)

    en_cache = _cache_lire(cle)
    if en_cache is not None:
        sortie(f"  servi par le cache, aucun appel reseau ({operation})")
        journaliser(operation, MODELE, None, None, cache_hit=True)
        return en_cache

    sortie(f"  {annonce(contenu, operation)}")
    centimes = estimer_cout(contenu, operation)
    if centimes > SEUIL_CENTIMES and not oui:
        raise AccordRequis(
            f"cet envoi coutera environ {centimes:.0f} centimes, au-dela du "
            f"seuil de {SEUIL_CENTIMES:.0f}\n"
            f"  ({len(contenu)} caracteres)\n"
            "  relance avec --oui si c'est voulu"
        )

    client = _client()
    try:
        reponse = client.messages.create(
            model=MODELE,
            max_tokens=MAX_TOKENS,
            system=prompt,
            thinking={"type": "adaptive"},
            output_config={"format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": contenu}],
        )
    except Exception as exc:      # noqa: BLE001 - retraduit ci-dessous
        raise _traduire(exc) from exc

    # `stop_reason` se lit avant le contenu : un refus renvoie un 200 dont le
    # contenu n'est pas la reponse attendue.
    if reponse.stop_reason == "refusal":
        detail = getattr(reponse, "stop_details", None)
        motif = getattr(detail, "explanation", None) or "sans explication"
        raise ReponseInutilisable(f"le modele a refuse de repondre : {motif}")
    if reponse.stop_reason == "max_tokens":
        raise ReponseInutilisable(
            "reponse tronquee : le texte envoye produit trop de cartes d'un coup\n"
            "  decoupe le fichier de notes et relance"
        )

    texte = next((bloc.text for bloc in reponse.content if bloc.type == "text"), None)
    if texte is None:
        raise ReponseInutilisable("le modele n'a renvoye aucun texte")
    try:
        donnees = json.loads(texte)
    except ValueError as exc:
        raise ReponseInutilisable("le modele n'a pas renvoye du JSON valide") from exc

    _cache_ecrire(cle, donnees)
    journaliser(
        operation, MODELE,
        reponse.usage.input_tokens, reponse.usage.output_tokens, cache_hit=False,
    )
    return donnees


def _traduire(exc: Exception) -> Exception:
    """Rend lisibles les erreurs du SDK, de la plus precise a la plus large."""
    import anthropic

    if isinstance(exc, anthropic.AuthenticationError):
        return LLMIndisponible(
            "ANTHROPIC_API_KEY est refusee par l'API\n  verifie la cle exportee"
        )
    if isinstance(exc, anthropic.PermissionDeniedError):
        return LLMIndisponible("cette cle n'a pas les droits necessaires")
    if isinstance(exc, anthropic.NotFoundError):
        return LLMIndisponible(f"modele introuvable : {MODELE}")
    if isinstance(exc, anthropic.RateLimitError):
        return LLMIndisponible("quota depasse, reessaie dans quelques minutes")
    if isinstance(exc, anthropic.BadRequestError):
        detail = getattr(exc, "message", str(exc))
        if "workspace" in detail.lower():
            return LLMIndisponible(
                "cette cle est liee a une identite : elle exige de nommer le\n"
                "  workspace dans lequel elle agit.\n"
                "  recupere son identifiant dans la console Anthropic\n"
                "  (Settings > Workspaces, il commence par `wrkspc_`) puis :\n"
                "    export ANTHROPIC_WORKSPACE_ID=wrkspc_..."
            )
        return LLMIndisponible(f"l'API a refuse la requete : {detail}")
    if isinstance(exc, anthropic.APIStatusError):
        return LLMIndisponible(f"l'API a repondu {exc.status_code}")
    if isinstance(exc, anthropic.APIConnectionError):
        return LLMIndisponible("pas de reseau, ou l'API est injoignable")
    return exc


# --- Fonctions metier ----------------------------------------------------

TYPES_CARTES = ["theoreme_hypotheses", "theoreme_demo", "definition_contrexemple"]

SCHEMA_CARTES = {
    "type": "object",
    "properties": {
        "cartes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type_carte": {"type": "string", "enum": TYPES_CARTES},
                    "recto": {"type": "string"},
                    "verso": {"type": "string"},
                },
                "required": ["type_carte", "recto", "verso"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["cartes"],
    "additionalProperties": False,
}

SCHEMA_ARTICLE = {
    "type": "object",
    "properties": {
        "vocabulaire": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "terme": {"type": "string"},
                    "traduction": {"type": "string"},
                    "contexte": {"type": "string"},
                },
                "required": ["terme", "traduction", "contexte"],
                "additionalProperties": False,
            },
        },
        "faits": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "chiffre": {"type": "string"},
                    "unite": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["chiffre", "unite", "description"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["vocabulaire", "faits"],
    "additionalProperties": False,
}


def decouper_en_cartes(texte: str, contexte: str = "", oui: bool = False, sortie=None):
    """Decoupe des notes de cours en cartes recto-verso.

    `contexte` nomme le chapitre : la meme page de notes ne donne pas les memes
    cartes selon qu'elle vient d'un cours de suites ou d'un cours d'integration.
    Il entre dans le contenu envoye, donc dans la cle de cache.
    """
    envoi = f"Chapitre : {contexte}\n\n{texte}" if contexte else texte
    donnees = appeler("decouper_en_cartes", "decouper_en_cartes", envoi,
                      SCHEMA_CARTES, oui=oui, sortie=sortie)
    cartes = donnees.get("cartes", [])
    return [c for c in cartes if c.get("recto", "").strip() and c.get("verso", "").strip()]


def analyser_article(texte: str, oui: bool = False, sortie=None) -> dict:
    """Extrait vocabulaire non trivial et faits chiffres d'un article de presse."""
    donnees = appeler("analyser_article", "analyser_article", texte,
                      SCHEMA_ARTICLE, oui=oui, sortie=sortie)
    return {
        "vocabulaire": donnees.get("vocabulaire", []),
        "faits": donnees.get("faits", []),
    }
