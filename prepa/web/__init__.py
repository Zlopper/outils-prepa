"""Commandes `prepa web`. Affichage seul : le serveur est dans `serveur.py`.

Le module existe pour une seule raison : l'utilisateur ne doit plus avoir a
ouvrir un terminal. `prepa web installer` pose une icone dans le lanceur
ChromeOS ; tout le reste est du depannage.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path

import typer

from prepa import db

NOM_COMMANDE = "web"

app = typer.Typer(
    no_args_is_help=True, rich_markup_mode=None,
    help="Interface graphique : serveur local et lanceur ChromeOS.",
)

# ChromeOS joint le conteneur Crostini sous ce nom. Il n'est pas resolvable
# depuis le conteneur lui-meme, ce qui est normal : c'est le navigateur qui
# l'utilise, pas nous.
HOTE_CHROMEOS = "penguin.linux.test"
NOM_DESKTOP = "prepa-mpsi.desktop"


def _serveur():
    from prepa.web import serveur

    return serveur


def _echouer(message: str) -> None:
    print(message, file=sys.stderr)
    raise typer.Exit(1)


def dossier_application() -> Path:
    """Ou vivent les artefacts permanents : le script du lanceur.

    Deliberement independant de `PREPA_DB` : cette variable sert a isoler une
    base de test, et un `.desktop` pose dans le lanceur ChromeOS ne doit pas
    pointer vers un dossier temporaire parce qu'elle etait definie ce jour-la.
    Le jeton et le pid, eux, restent a cote de la base : ils appartiennent a
    l'instance qui tourne, et un serveur de test doit avoir les siens.
    """
    racine = os.environ.get("XDG_DATA_HOME") or "~/.local/share"
    return Path(racine).expanduser() / "prepa"


def chemin_pid() -> Path:
    return db.chemin_base().parent / "web.pid"


def chemin_journal() -> Path:
    return db.chemin_base().parent / "web.log"


def pid_actif() -> int | None:
    """Le pid du serveur s'il tourne, sinon None.

    Un fichier de pid rescape d'un arret brutal ne doit pas faire croire que le
    serveur tourne : on verifie que le processus existe reellement.
    """
    try:
        pid = int(chemin_pid().read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    try:
        os.kill(pid, 0)
    except OSError:
        return None
    return pid


def url(port: int, avec_jeton: bool = True) -> str:
    from prepa.web import serveur

    base = f"http://{HOTE_CHROMEOS}:{port}/"
    jeton = serveur.lire_jeton() if avec_jeton else None
    return f"{base}?jeton={jeton}" if jeton else base


@app.command("demarrer")
def demarrer(
    port: int = typer.Option(None, "--port", help="par defaut : le port fixe du projet"),
    avant_plan: bool = typer.Option(False, "--avant-plan", help="ne pas detacher le serveur"),
) -> None:
    """Demarre le serveur s'il ne tourne pas deja."""
    serveur = _serveur()
    port = port or serveur.PORT

    if avant_plan:
        # Pas de controle « deja demarre » ici : ce processus *est* le serveur,
        # et son propre pid figure deja dans le fichier, ecrit par le parent.
        # Le controle appartient a l'appelant, ci-dessous.
        print(f"ecoute sur {serveur.ADRESSE}:{port}")
        serveur.servir(port)
        return

    existant = pid_actif()
    if existant is not None:
        print(f"deja demarre (pid {existant})")
        print(url(port))
        return
    _detacher(port)


def _detacher(port: int) -> None:
    """Lance le serveur dans un processus separe, survivant au terminal."""
    import subprocess

    journal = chemin_journal()
    journal.parent.mkdir(parents=True, exist_ok=True)
    with journal.open("ab") as sortie:
        processus = subprocess.Popen(
            [sys.executable, "-m", "prepa", "web", "demarrer",
             "--port", str(port), "--avant-plan"],
            stdout=sortie, stderr=sortie, stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    chemin_pid().write_text(str(processus.pid), encoding="utf-8")

    # On attend que le port reponde plutot que de dormir une duree arbitraire :
    # sur une machine chargee, une seconde ne suffirait pas toujours.
    if not attendre(port):
        chemin_pid().unlink(missing_ok=True)   # ne pas laisser un pid trompeur
        _echouer(f"le serveur n'a pas repondu\n  voir le journal : {journal}")
    print(f"demarre (pid {processus.pid})")
    print(url(port))


def attendre(port: int, secondes: float = 15.0) -> bool:
    """Vrai des que le port accepte une connexion."""
    import socket

    limite = time.monotonic() + secondes
    while time.monotonic() < limite:
        with socket.socket() as prise:
            prise.settimeout(0.5)
            if prise.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.2)
    return False


@app.command("arreter")
def arreter() -> None:
    """Arrete le serveur."""
    pid = pid_actif()
    if pid is None:
        print("le serveur ne tourne pas")
        chemin_pid().unlink(missing_ok=True)
        return
    os.kill(pid, signal.SIGTERM)
    for _ in range(50):
        if pid_actif() is None:
            break
        time.sleep(0.1)
    else:
        os.kill(pid, signal.SIGKILL)
    chemin_pid().unlink(missing_ok=True)
    print(f"arrete (pid {pid})")


@app.command("etat")
def etat() -> None:
    """Dit si le serveur tourne, et sur quelle adresse."""
    serveur = _serveur()
    pid = pid_actif()
    if pid is None:
        print("arrete")
        print("  demarrer : prepa web demarrer, ou l'icone du lanceur")
        raise typer.Exit(1)
    print(f"en marche (pid {pid})")
    print(f"  {url(serveur.PORT)}")
    print(f"  journal : {chemin_journal()}")


@app.command("installer")
def installer(
    port: int = typer.Option(None, "--port", help="par defaut : le port fixe du projet"),
) -> None:
    """Pose l'icone dans le lanceur ChromeOS.

    Apres cette commande, l'utilisateur n'a plus jamais besoin d'un terminal :
    l'icone demarre le serveur si besoin, attend qu'il reponde, et ouvre la
    fenetre.
    """
    serveur = _serveur()
    port = port or serveur.PORT

    dossier_scripts = dossier_application()
    dossier_scripts.mkdir(parents=True, exist_ok=True)
    script = dossier_scripts / "ouvrir.sh"
    script.write_text(_script_ouverture(port), encoding="utf-8")
    script.chmod(0o755)

    applications = Path.home() / ".local" / "share" / "applications"
    applications.mkdir(parents=True, exist_ok=True)
    desktop = applications / NOM_DESKTOP
    desktop.write_text(_fichier_desktop(script), encoding="utf-8")
    desktop.chmod(0o644)

    print(f"icone installee : {desktop}")
    print(f"script          : {script}")
    print("elle apparait dans le lanceur ChromeOS, parfois apres une minute.")


def _script_ouverture(port: int) -> str:
    """Le script derriere l'icone : demarrer si besoin, attendre, ouvrir."""
    return f"""#!/bin/sh
# Lanceur de Majorant Sigma. Ecrit par `prepa web installer`.
# Demarre le serveur s'il ne tourne pas, attend qu'il reponde, ouvre la fenetre.
set -e

PYTHON={sys.executable!r}
PORT={port}

# `demarrer` ne fait rien si un serveur tourne deja : cliquer deux fois sur
# l'icone n'ouvre pas deux serveurs.
"$PYTHON" -m prepa web demarrer --port "$PORT" >/dev/null 2>&1 || true

URL=$("$PYTHON" -c 'import sys; from prepa import web; print(web.url('"$PORT"'))')

# garcon-url-handler ouvre l'URL dans le Chrome de ChromeOS, hors du conteneur.
if [ -x /usr/bin/garcon-url-handler ]; then
    exec /usr/bin/garcon-url-handler "$URL"
fi
exec xdg-open "$URL"
"""


def _fichier_desktop(script: Path) -> str:
    return f"""[Desktop Entry]
Type=Application
Name=Majorant Sigma
Comment=Carnet d'erreurs, colles et entraînement au calcul
Exec={script}
Icon=accessories-text-editor
Terminal=false
Categories=Education;
StartupNotify=false
"""
