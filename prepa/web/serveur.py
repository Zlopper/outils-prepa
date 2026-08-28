"""Serveur HTTP en bibliotheque standard : routage, jeton, fichiers statiques.

Choix de conception, tous contraints par la machine cible — un Chromebook dont
la RAM est comptee, pour une douzaine de routes :

- `ThreadingHTTPServer` plutot qu'un cadriciel. Le cout reel est concentre dans
  `_charge()` et `_repondre()`, une trentaine de lignes qu'un cadriciel
  offrirait ; le reste ne serait pas plus court.
- **Ecoute sur toutes les interfaces du conteneur.** ChromeOS joint le
  conteneur par `penguin.linux.test` : se limiter a `127.0.0.1` rendrait
  l'application injoignable depuis le navigateur, c'est-a-dire inutile.
- **Donc jeton obligatoire.** Le reseau de Crostini est isole du reseau
  physique, mais la base contient des notes personnelles, et quinze lignes
  ferment le sujet. Toute requete sans jeton valide recoit un 403, y compris
  la page elle-meme. Le jeton arrive par l'URL a la premiere visite ; le
  serveur le renvoie alors en cookie (`SameSite=Strict`, `HttpOnly`), et le
  navigateur le represente seul aux sous-ressources et aux rechargements.

Chaque requete ouvre sa propre connexion SQLite : `db.connexion()` en cree une
par appel, et un fil ne peut pas se servir de celle d'un autre.
"""

from __future__ import annotations

import json
import mimetypes
import secrets
import os
import stat
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from prepa import db
from prepa.web import api

# Port fixe, au-dessus de 8000 et hors des valeurs courantes (8000, 8080, 8888)
# pour ne pas se disputer avec un serveur de developpement.
PORT = 8317
ADRESSE = "0.0.0.0"      # joignable depuis ChromeOS ; le jeton fait la garde

STATIQUES = Path(__file__).parent / "static"
TAILLE_MAX_CORPS = 1 << 20      # 1 Mio : aucune route legitime n'envoie plus


def chemin_jeton() -> Path:
    return db.chemin_base().parent / "jeton"


def ecrire_jeton() -> str:
    """Tire un jeton neuf et l'ecrit en 600. Un par demarrage."""
    jeton = secrets.token_urlsafe(32)
    chemin = chemin_jeton()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    # Ouverture en 600 des la creation : ecrire puis chmod laisserait une
    # fenetre pendant laquelle le fichier serait lisible par d'autres.
    descripteur = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(descripteur, "w", encoding="utf-8") as f:
        f.write(jeton)
    return jeton


def lire_jeton() -> str | None:
    try:
        return chemin_jeton().read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, adresse, gestionnaire, jeton: str):
        super().__init__(adresse, gestionnaire)
        self.jeton = jeton


class Gestionnaire(BaseHTTPRequestHandler):
    server_version = "prepa"
    sys_version = ""

    # --- Entrees ---------------------------------------------------------

    def do_GET(self) -> None:            # noqa: N802 - impose par la classe de base
        self._traiter("GET")

    def do_POST(self) -> None:           # noqa: N802
        self._traiter("POST")

    def log_message(self, format, *args) -> None:   # noqa: A002
        """Silence : le serveur tourne en arriere-plan, son journal est ailleurs."""

    # --- Traitement ------------------------------------------------------

    def _traiter(self, methode: str) -> None:
        decoupe = urlparse(self.path)
        chemin = decoupe.path
        parametres = {c: v[-1] for c, v in parse_qs(decoupe.query).items()}

        # Reinitialise a chaque requete : l'instance est reutilisee d'une
        # requete a l'autre sur une connexion persistante.
        self._cookie_a_poser = None
        if not self._jeton_valide(parametres):
            self._repondre(403, {"erreur": "jeton absent ou invalide"})
            return
        # Le jeton est arrive par l'URL : on le renvoie en cookie pour que le
        # navigateur le represente tout seul aux requetes suivantes — les
        # sous-ressources (style.css, app.js) et les rechargements de la page,
        # qu'aucun script ne peut munir d'un en-tete.
        if parametres.get("jeton"):
            self._cookie_a_poser = self.server.jeton

        route = api.ROUTES.get((methode, chemin))
        if route is not None:
            self._servir_api(route, parametres, methode)
            return
        if methode == "GET":
            self._servir_fichier(chemin)
            return
        self._repondre(404, {"erreur": f"route inconnue : {methode} {chemin}"})

    def _jeton_valide(self, parametres) -> bool:
        """Le jeton vient de l'URL (premiere visite), du cookie ou de l'en-tete."""
        attendu = self.server.jeton
        propose = (parametres.get("jeton")
                   or self.headers.get("X-Jeton")
                   or self._jeton_du_cookie()
                   or "")
        return secrets.compare_digest(propose, attendu)

    def _jeton_du_cookie(self) -> str:
        for morceau in (self.headers.get("Cookie") or "").split(";"):
            cle, _, valeur = morceau.strip().partition("=")
            if cle == "jeton":
                return valeur
        return ""

    def _poser_cookie_jeton(self) -> None:
        """A appeler apres send_response : rejoue le jeton en cookie si besoin."""
        if getattr(self, "_cookie_a_poser", None):
            self.send_header(
                "Set-Cookie",
                f"jeton={self._cookie_a_poser}; Path=/; SameSite=Strict; HttpOnly")

    def _servir_api(self, route, parametres, methode) -> None:
        if methode == "POST":
            corps = self._charge()
            if corps is None:
                return
            parametres = {**parametres, **corps}
        try:
            resultat = route(parametres)
        except api.ErreurRequete as exc:
            self._repondre(exc.code, {"erreur": str(exc)})
        except ImportError as exc:
            # Le module metier a ete supprime : la route disparait avec lui,
            # comme la commande correspondante disparait du CLI.
            self._repondre(503, {"erreur": f"module indisponible : {exc.name or exc}"})
        except Exception as exc:        # noqa: BLE001 - jamais de trace vers le client
            self._repondre(500, {"erreur": f"{type(exc).__name__}: {exc}"})
        else:
            self._repondre(200, resultat)

    def _charge(self) -> dict | None:
        """Corps JSON d'un POST. Retourne None apres avoir deja repondu en cas d'erreur."""
        try:
            taille = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._repondre(400, {"erreur": "Content-Length illisible"})
            return None
        if taille > TAILLE_MAX_CORPS:
            self._repondre(413, {"erreur": "corps trop volumineux"})
            return None
        if taille <= 0:
            return {}
        try:
            brut = self.rfile.read(taille).decode("utf-8")
        except (OSError, UnicodeDecodeError):
            self._repondre(400, {"erreur": "corps illisible"})
            return None
        try:
            charge = json.loads(brut)
        except ValueError:
            self._repondre(400, {"erreur": "corps JSON invalide"})
            return None
        if not isinstance(charge, dict):
            self._repondre(400, {"erreur": "le corps doit etre un objet JSON"})
            return None
        return charge

    def _repondre(self, code: int, charge) -> None:
        corps = json.dumps(charge, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self._poser_cookie_jeton()
        self.end_headers()
        self.wfile.write(corps)

    # --- Fichiers statiques ----------------------------------------------

    def _servir_fichier(self, chemin: str) -> None:
        cible = resoudre_statique(chemin)
        if cible is None:
            self._repondre(404, {"erreur": "fichier inconnu"})
            return
        contenu = cible.read_bytes()
        type_mime = mimetypes.guess_type(cible.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", f"{type_mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(contenu)))
        self.send_header("Cache-Control", "no-store")
        self._poser_cookie_jeton()
        self.end_headers()
        self.wfile.write(contenu)


def resoudre_statique(chemin: str) -> Path | None:
    """Le fichier de `static/` designe par ce chemin, ou None.

    Le controle porte sur le chemin **resolu** : `..`, les liens symboliques et
    les encodages qui reconstituent une remontee sont tous ramenes a un chemin
    absolu avant comparaison. Ce qui ne tombe pas dans `static/` n'existe pas.
    """
    relatif = chemin.lstrip("/") or "index.html"
    racine = STATIQUES.resolve()
    try:
        cible = (racine / relatif).resolve()
    except (OSError, ValueError):
        return None
    if cible != racine and racine not in cible.parents:
        return None
    return cible if cible.is_file() else None


def creer(port: int = PORT, adresse: str = ADRESSE) -> Serveur:
    """Prepare le serveur et son jeton, sans encore servir."""
    return Serveur((adresse, port), Gestionnaire, ecrire_jeton())


def servir(port: int = PORT, adresse: str = ADRESSE) -> None:
    serveur = creer(port, adresse)
    try:
        serveur.serve_forever()
    finally:
        serveur.server_close()
