"""Connexion SQLite, moteur de migrations et helpers de requete.

Aucune dependance externe : uniquement la bibliotheque standard.
"""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Sequence

NOM_BASE = "prepa.db"
DOSSIER_MIGRATIONS = Path(__file__).parent / "migrations"
MOTIF_MIGRATION = re.compile(r"^(\d{3})_[a-z0-9_]+\.(sql|py)$")


class ErreurMigration(RuntimeError):
    """Une migration a echoue : la base est restee dans son etat anterieur."""


def chemin_base() -> Path:
    """Chemin de la base. `PREPA_DB` a la priorite (indispensable aux tests)."""
    surcharge = os.environ.get("PREPA_DB")
    if surcharge:
        return Path(surcharge).expanduser()
    racine = os.environ.get("XDG_DATA_HOME") or "~/.local/share"
    return Path(racine).expanduser() / "prepa" / NOM_BASE


def chemin_config() -> Path:
    """Chemin du fichier de configuration (lu avec tomllib, stdlib)."""
    racine = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    return Path(racine).expanduser() / "prepa" / "config.toml"


def lire_config() -> dict[str, Any]:
    """Configuration utilisateur, ou dictionnaire vide si absente ou illisible."""
    chemin = chemin_config()
    if not chemin.exists():
        return {}
    import tomllib  # stdlib, mais inutile de le charger a chaque demarrage

    try:
        with chemin.open("rb") as f:
            return tomllib.load(f)
    except (OSError, ValueError):
        return {}


def connexion(migrer: bool = True) -> sqlite3.Connection:
    """Ouvre la base, cree son dossier au besoin, applique les migrations en attente."""
    chemin = chemin_base()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(chemin)
    conn.row_factory = sqlite3.Row
    # Mode autocommit : les transactions sont explicites (voir appliquer_migrations).
    conn.isolation_level = None
    conn.execute("PRAGMA foreign_keys = ON")
    if migrer:
        appliquer_migrations(conn)
    return conn


def version(conn: sqlite3.Connection) -> int:
    """Numero de la derniere migration appliquee (PRAGMA user_version)."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def migrations_disponibles() -> list[tuple[int, Path]]:
    """Migrations du paquet, triees par numero."""
    trouvees: list[tuple[int, Path]] = []
    if not DOSSIER_MIGRATIONS.is_dir():
        return trouvees
    for fichier in DOSSIER_MIGRATIONS.iterdir():
        correspondance = MOTIF_MIGRATION.match(fichier.name)
        if correspondance:
            trouvees.append((int(correspondance.group(1)), fichier))
    trouvees.sort(key=lambda paire: paire[0])
    return trouvees


def _executer_migration(conn: sqlite3.Connection, fichier: Path) -> None:
    if fichier.suffix == ".sql":
        conn.executescript(fichier.read_text(encoding="utf-8"))
        return
    import importlib.util

    spec = importlib.util.spec_from_file_location(f"prepa._migration_{fichier.stem}", fichier)
    if spec is None or spec.loader is None:  # pragma: no cover - defensif
        raise ErreurMigration(f"migration illisible : {fichier.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "up"):
        raise ErreurMigration(f"la migration {fichier.name} n'expose pas up(conn)")
    module.up(conn)


def appliquer_migrations(conn: sqlite3.Connection) -> list[int]:
    """Applique les migrations dont le numero depasse `user_version`.

    Chacune est jouee dans sa propre transaction ; en cas d'echec on annule et
    on leve `ErreurMigration` avec un message clair. Retourne les numeros joues.

    Le temps des migrations, la connexion passe en gestion de transaction PEP 249
    (`autocommit = False`) : en mode « autocommit hérité », `executescript` valide
    silencieusement la transaction en cours et l'annulation ne serait qu'un vœu.
    """
    courante = version(conn)
    a_faire = [(num, f) for num, f in migrations_disponibles() if num > courante]
    if not a_faire:
        return []
    # WAL : meilleure concurrence lecture/ecriture. Doit etre pose hors transaction.
    conn.execute("PRAGMA journal_mode = WAL")
    jouees: list[int] = []
    conn.autocommit = False
    try:
        for numero, fichier in a_faire:
            try:
                _executer_migration(conn, fichier)
                conn.execute(f"PRAGMA user_version = {int(numero)}")
                conn.commit()
            except Exception as exc:  # noqa: BLE001 - on remonte un message utilisable
                conn.rollback()
                derniere = jouees[-1] if jouees else courante
                # Seul message anglais conserve : c'est celui du moteur SQLite,
                # et c'est la seule information exploitable pour diagnostiquer.
                raise ErreurMigration(
                    f"echec de la migration {fichier.name}, aucune modification "
                    f"n'a ete conservee.\n"
                    f"  message du moteur SQLite : {exc}\n"
                    f"  la base est restee en version {derniere}."
                ) from exc
            jouees.append(numero)
    finally:
        conn.autocommit = sqlite3.LEGACY_TRANSACTION_CONTROL
        conn.isolation_level = None
    return jouees


def table_existe(conn: sqlite3.Connection, nom: str) -> bool:
    """Vrai si la table (ou table virtuelle) existe."""
    ligne = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name = ?", (nom,)
    ).fetchone()
    return ligne is not None


def lignes(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
    """Raccourci : execute et retourne toutes les lignes."""
    return conn.execute(sql, tuple(params)).fetchall()


def une_ligne(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
    """Raccourci : execute et retourne la premiere ligne, ou None."""
    return conn.execute(sql, tuple(params)).fetchone()


def executer(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
    """Raccourci : execute une ecriture."""
    return conn.execute(sql, tuple(params))


def clause_in(champ: str, valeurs: Iterable[Any]) -> tuple[str, list[Any]]:
    """Construit `champ IN (?,?,?)` avec ses parametres."""
    liste = list(valeurs)
    return f"{champ} IN ({','.join('?' * len(liste))})", liste
