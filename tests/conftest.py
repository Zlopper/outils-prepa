"""Fixtures communes : chaque test travaille sur une base temporaire via PREPA_DB."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

sys.path.insert(0, str(Path(__file__).parent))  # pour pdf_minimal


@pytest.fixture()
def chemin_db(tmp_path, monkeypatch):
    """Isole la base : aucun test ne touche celle de l'utilisateur."""
    chemin = tmp_path / "prepa.db"
    monkeypatch.setenv("PREPA_DB", str(chemin))
    monkeypatch.delenv("PREPA_DEBUG", raising=False)
    return chemin


@pytest.fixture()
def base(chemin_db):
    """Connexion a une base migree."""
    from prepa import db

    conn = db.connexion()
    yield conn
    conn.close()


@pytest.fixture()
def cache_llm(tmp_path, monkeypatch):
    """Isole le cache disque du LLM : aucun test ne lit celui de l'utilisateur."""
    dossier = tmp_path / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(dossier))
    return dossier / "prepa" / "llm"


@pytest.fixture()
def cli(chemin_db):
    """Lance une commande du CLI et retourne le resultat click."""
    from prepa.cli import app

    runner = CliRunner()

    def lancer(*arguments: str):
        return runner.invoke(app, list(arguments))

    return lancer


def sortie(resultat) -> str:
    """stdout + stderr, quelle que soit la version de click."""
    texte = resultat.stdout or ""
    try:
        texte += resultat.stderr or ""
    except (ValueError, AttributeError):  # pragma: no cover - versions anciennes
        pass
    if resultat.exception is not None and not isinstance(resultat.exception, SystemExit):
        texte += str(resultat.exception)
    return texte
