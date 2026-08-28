"""Parsing de dates et de durees, normalisation de texte, formatage de tableau.

Uniquement la bibliotheque standard, et aucun import lourd : ce module est
charge a chaque demarrage du CLI.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from datetime import date, datetime, timedelta

MOTIF_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
MOTIF_JJMM = re.compile(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?$")
MOTIF_DUREE = re.compile(r"^(\d+)\s*([jsma])$")

# Au-dela de cette avance, une date « JJ/MM » sans annee est comprise comme
# appartenant a l'annee scolaire precedente (en janvier, « 15/09 » = septembre dernier).
TOLERANCE_FUTUR = 30


class ErreurSaisie(ValueError):
    """Saisie utilisateur invalide, avec un message directement affichable."""


def aujourdhui() -> date:
    """Date du jour (isolee pour pouvoir etre remplacee dans les tests)."""
    return date.today()


# Les ligatures ne sont pas des accents composes : la decomposition NFD ne les
# touche pas, et « oeuvre » ne retrouverait pas « ceuvre » ecrit avec la ligature.
LIGATURES = str.maketrans({"\u0153": "oe", "\u0152": "OE", "\u00e6": "ae", "\u00c6": "AE"})


def sans_accents(texte: str) -> str:
    """Replie diacritiques et ligatures : « theoreme » retrouve « theoreme » accentue."""
    decompose = unicodedata.normalize("NFD", texte.translate(LIGATURES))
    return "".join(c for c in decompose if unicodedata.category(c) != "Mn")


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, sans espaces superflus."""
    return " ".join(sans_accents(texte).lower().split())


def parse_date(valeur: str | None) -> date:
    """Interprete une date : `YYYY-MM-DD`, `JJ/MM[/AAAA]`, `hier`, `aujourdhui`...

    Une valeur vide vaut aujourd'hui : c'est le defaut le plus frequent.
    """
    if valeur is None:
        return aujourdhui()
    brut = normaliser(str(valeur)).replace("'", "")
    if not brut:
        return aujourdhui()
    mots = {
        "aujourdhui": 0,
        "auj": 0,
        "ajd": 0,
        "hier": -1,
        "avant-hier": -2,
        "avanthier": -2,
        "demain": 1,
    }
    if brut in mots:
        return aujourdhui() + timedelta(days=mots[brut])

    correspondance = MOTIF_ISO.match(brut)
    if correspondance:
        annee, mois, jour = (int(g) for g in correspondance.groups())
        return _date_valide(annee, mois, jour, brut)

    correspondance = MOTIF_JJMM.match(brut)
    if correspondance:
        jour, mois, annee_txt = correspondance.groups()
        if annee_txt is None:
            reference = aujourdhui()
            resultat = _date_valide(reference.year, int(mois), int(jour), brut)
            if (resultat - reference).days > TOLERANCE_FUTUR:
                resultat = _date_valide(reference.year - 1, int(mois), int(jour), brut)
            return resultat
        annee = int(annee_txt)
        if annee < 100:
            annee += 2000
        return _date_valide(annee, int(mois), int(jour), brut)

    raise ErreurSaisie(
        f"date incomprise : {valeur!r} "
        "(formats acceptes : AAAA-MM-JJ, JJ/MM, JJ/MM/AAAA, hier, aujourdhui)"
    )


def _date_valide(annee: int, mois: int, jour: int, brut: str) -> date:
    """Construit la date, en reformulant en francais le refus de la stdlib."""
    if not 1 <= mois <= 12:
        raise ErreurSaisie(f"date inexistante : {brut!r} (le mois doit aller de 1 a 12)")
    dernier = _jours_dans_mois(annee, mois)
    if not 1 <= jour <= dernier:
        raise ErreurSaisie(
            f"date inexistante : {brut!r} "
            f"(ce mois-la compte {dernier} jours)"
        )
    try:
        return date(annee, mois, jour)
    except ValueError as exc:   # annee hors bornes : le seul cas restant
        raise ErreurSaisie(f"date inexistante : {brut!r} (annee hors bornes)") from exc


def parse_duree(valeur: str | None) -> date:
    """Interprete `--depuis` et retourne la date de debut de la fenetre.

    Accepte `30j`, `6s`, `3m`, `2a`, `annee`, `tout`, ou une date au format de
    `parse_date`. Une valeur vide remonte au commencement.
    """
    if valeur is None:
        return date.min
    brut = normaliser(str(valeur))
    if not brut or brut in {"tout", "toujours", "all"}:
        return date.min
    if brut in {"annee", "an", "1a"}:
        return _reculer_mois(aujourdhui(), 12)
    if brut in {"mois", "1m"}:
        return _reculer_mois(aujourdhui(), 1)
    if brut in {"semaine", "1s"}:
        return aujourdhui() - timedelta(weeks=1)

    correspondance = MOTIF_DUREE.match(brut)
    if correspondance:
        nombre, unite = int(correspondance.group(1)), correspondance.group(2)
        base = aujourdhui()
        if unite == "j":
            return base - timedelta(days=nombre)
        if unite == "s":
            return base - timedelta(weeks=nombre)
        if unite == "m":
            return _reculer_mois(base, nombre)
        return _reculer_mois(base, 12 * nombre)

    try:
        return parse_date(brut)
    except ErreurSaisie as exc:
        raise ErreurSaisie(
            f"duree incomprise : {valeur!r} "
            "(exemples : 30j, 6s, 3m, annee, tout, ou une date AAAA-MM-JJ)"
        ) from exc


def _reculer_mois(reference: date, nombre: int) -> date:
    """Recule de `nombre` mois en ramenant le jour au dernier jour valide du mois."""
    total = reference.year * 12 + (reference.month - 1) - nombre
    annee, mois = divmod(total, 12)
    mois += 1
    jour = min(reference.day, _jours_dans_mois(annee, mois))
    return date(annee, mois, jour)


def _jours_dans_mois(annee: int, mois: int) -> int:
    if mois == 12:
        suivant = date(annee + 1, 1, 1)
    else:
        suivant = date(annee, mois + 1, 1)
    return (suivant - date(annee, mois, 1)).days


def iso(valeur: date | datetime | str | None) -> str:
    """Representation ISO courte d'une date, chaine vide si absente."""
    if valeur is None:
        return ""
    if isinstance(valeur, datetime):
        return valeur.date().isoformat()
    if isinstance(valeur, date):
        return valeur.isoformat()
    return str(valeur)


def resoudre_prefixe(saisie: str, valeurs: list[str], quoi: str = "valeur") -> str:
    """Resout une abreviation vers une valeur unique de `valeurs`.

    Accepte l'egalite exacte (insensible a la casse et aux accents) puis tout
    prefixe non ambigu. Leve `ErreurSaisie` en listant les possibilites.
    """
    cible = normaliser(saisie)
    if not cible:
        raise ErreurSaisie(f"valeur manquante pour {quoi} (valeurs : {', '.join(valeurs)})")
    exactes = [v for v in valeurs if normaliser(v) == cible]
    if len(exactes) == 1:
        return exactes[0]
    candidats = [v for v in valeurs if normaliser(v).startswith(cible)]
    if len(candidats) == 1:
        return candidats[0]
    if not candidats:
        raise ErreurSaisie(f"valeur inconnue pour {quoi} : {saisie!r} (valeurs : {', '.join(valeurs)})")
    raise ErreurSaisie(f"valeur ambigue pour {quoi} : {saisie!r} (candidats : {', '.join(candidats)})")


def tableau(
    entetes: list[str],
    lignes: list[list[object]],
    droite: set[int] | None = None,
) -> str:
    """Formate un tableau a colonnes alignees, sans bordures, restant grep-able.

    `droite` contient les index des colonnes alignees a droite (les nombres).
    """
    droite = droite or set()
    cellules = [[_texte(c) for c in ligne] for ligne in lignes]
    nb_colonnes = len(entetes)
    largeurs = [len(e) for e in entetes]
    for ligne in cellules:
        for i in range(min(nb_colonnes, len(ligne))):
            largeurs[i] = max(largeurs[i], len(ligne[i]))
    sortie = [_ligne(entetes, largeurs, droite)]
    for ligne in cellules:
        sortie.append(_ligne(ligne, largeurs, droite))
    return "\n".join(sortie)


def _ligne(cellules: list[str], largeurs: list[int], droite: set[int]) -> str:
    morceaux = []
    for i, cellule in enumerate(cellules):
        if i == len(cellules) - 1 and i not in droite:
            morceaux.append(cellule)  # derniere colonne : pas de remplissage inutile
        elif i in droite:
            morceaux.append(cellule.rjust(largeurs[i]))
        else:
            morceaux.append(cellule.ljust(largeurs[i]))
    return "  ".join(morceaux).rstrip()


def _texte(valeur: object) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, float):
        return f"{valeur:g}"
    return str(valeur)


def confirmer(question: str) -> bool:
    """Demande une confirmation, en francais.

    Reservee aux operations destructives : c'est l'une des deux seules
    exceptions a l'interdiction d'interactivite. On n'utilise pas le
    `confirm` de click, dont l'invite et les reponses sont en anglais.
    Une entree fermee (pipeline, script) vaut un refus.
    """
    try:
        reponse = input(f"{question} [o/N] ")
    except EOFError:
        return False
    return normaliser(reponse) in {"o", "oui", "y", "yes"}


def erreur(message: str) -> None:
    """Ecrit un message d'erreur sur stderr."""
    print(message, file=sys.stderr)
