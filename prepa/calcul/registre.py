"""Decouverte automatique des templates.

Un template = un fichier dans `templates/` qui declare une classe heritant de
`TemplateBase` avec une `cle` non vide. Rien d'autre a modifier nulle part.
"""

from __future__ import annotations

import importlib
import pkgutil

from prepa.calcul import templates as paquet_templates
from prepa.calcul.base import TemplateBase

_registre: dict[str, TemplateBase] | None = None


def charger(force: bool = False) -> dict[str, TemplateBase]:
    """Instancie tous les templates, tries par cle pour un tirage reproductible."""
    global _registre
    if _registre is not None and not force:
        return _registre
    trouves: dict[str, TemplateBase] = {}
    for infos in sorted(pkgutil.iter_modules(paquet_templates.__path__), key=lambda i: i.name):
        module = importlib.import_module(f"{paquet_templates.__name__}.{infos.name}")
        for objet in vars(module).values():
            if (
                isinstance(objet, type)
                and issubclass(objet, TemplateBase)
                and objet is not TemplateBase
                and getattr(objet, "cle", "")
            ):
                if objet.cle in trouves:
                    raise ValueError(f"deux templates portent la cle {objet.cle!r}")
                trouves[objet.cle] = objet()
    _registre = dict(sorted(trouves.items()))
    return _registre


def familles(registre: dict[str, TemplateBase] | None = None) -> dict[str, list[TemplateBase]]:
    """Templates regroupes par famille, l'unite de la ponderation."""
    registre = registre if registre is not None else charger()
    groupes: dict[str, list[TemplateBase]] = {}
    for template in registre.values():
        groupes.setdefault(template.famille, []).append(template)
    return dict(sorted(groupes.items()))
