"""Travaux longs : l'appel au modele dure une quinzaine de secondes.

Une requete HTTP qui bloque quinze secondes fige la page et finit par expirer.
Le motif retenu est le plus simple qui tienne : la requete demarre un fil et
rend immediatement un identifiant, le navigateur interroge l'etat jusqu'a ce
qu'il soit fini.

C'est le seul etat que le serveur retient, et il ne survit pas a un
redemarrage — c'est voulu. Une tache perdue se relance ; le travail utile, lui,
est deja en base au moment ou la tache se termine.
"""

from __future__ import annotations

import threading
import time
import uuid

# Au-dela, les plus anciennes terminees sont oubliees. Une serie de digests
# hebdomadaires n'en produit pas dix dans une session.
MAX_TACHES = 64

# Une tache terminee que personne n'est venu lire est oubliee apres ce delai.
RETENTION_S = 3600

_verrou = threading.Lock()
_taches: dict[str, dict] = {}


def lancer(fonction, *arguments, **nommes) -> str:
    """Demarre `fonction` dans un fil et retourne l'identifiant de la tache."""
    identifiant = uuid.uuid4().hex
    with _verrou:
        _menage()
        _taches[identifiant] = {
            "etat": "en_cours", "resultat": None, "erreur": None,
            "debut": time.monotonic(), "fin": None,
        }

    def executer() -> None:
        try:
            resultat = fonction(*arguments, **nommes)
        except Exception as exc:            # noqa: BLE001 - remonte au client, pas au journal
            _terminer(identifiant, erreur=f"{exc}")
        else:
            _terminer(identifiant, resultat=resultat)

    threading.Thread(target=executer, daemon=True).start()
    return identifiant


def _terminer(identifiant: str, resultat=None, erreur=None) -> None:
    with _verrou:
        tache = _taches.get(identifiant)
        if tache is None:
            return
        tache["etat"] = "erreur" if erreur else "fini"
        tache["resultat"] = resultat
        tache["erreur"] = erreur
        tache["fin"] = time.monotonic()


def etat(identifiant: str) -> dict | None:
    """L'etat d'une tache, ou None si elle est inconnue ou oubliee."""
    with _verrou:
        tache = _taches.get(identifiant)
        if tache is None:
            return None
        return {
            "etat": tache["etat"],
            "resultat": tache["resultat"],
            "erreur": tache["erreur"],
            "secondes": round((tache["fin"] or time.monotonic()) - tache["debut"], 1),
        }


def _menage() -> None:
    """Oublie les taches terminees anciennes. Appele sous verrou."""
    maintenant = time.monotonic()
    finies = [
        (t["fin"], cle) for cle, t in _taches.items()
        if t["fin"] is not None
    ]
    for fin, cle in finies:
        if maintenant - fin > RETENTION_S:
            _taches.pop(cle, None)
    if len(_taches) <= MAX_TACHES:
        return
    for _, cle in sorted(t for t in finies if t[1] in _taches)[: len(_taches) - MAX_TACHES]:
        _taches.pop(cle, None)


def oublier_tout() -> None:
    """Vide le registre. Sert aux tests, jamais au fonctionnement normal."""
    with _verrou:
        _taches.clear()
