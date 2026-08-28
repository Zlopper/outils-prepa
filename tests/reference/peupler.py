"""Construit une base de reference deterministe.

Les dates sont figees : sans cela les sorties changeraient chaque jour et la
comparaison avant/apres ne prouverait rien.
"""

from __future__ import annotations

from pathlib import Path

JOUR = "2026-03-15"

CHAPITRES = [
    ("maths", 7, "Suites numériques"),
    ("maths", 12, "Dérivation"),
    ("physique", 2, "Circuits"),
    ("francais", 1, "Œuvres au programme"),
]

ERREURS = [
    ("m7", "calcul", "signe oublié en intégrant par parties", 2.0, "DS"),
    ("m7", "redaction", "rédaction bâclée", 1.0, "colle"),
    ("m7", "etourderie", "recopie fautive", 0.5, "TD"),
    ("m12", "methode", "mauvaise méthode", 3.0, "DS"),
    ("p2", "calcul", "erreur de signe", 1.5, "DM"),
    ("-", "cours", "formule non sue", 2.0, "DS"),
]

COLLES = [
    ("Dupont", "m7", "suites adjacentes", 14.0),
    ("Dupont", "m7", "suites adjacentes et encadrement", 11.0),
    ("Dupont", "maths", "intégration par parties", 9.0),
    ("Martin", "p2", "loi des mailles", 16.0),
    ("Éloi", "francais", "l'œuvre et son contexte", None),
]

DOCUMENTS = {
    "maths_cours_01_ch07_suites.md": "Suites adjacentes et intégration par parties.\n",
    "physique_TD_02_ch02_circuits.md": "Loi des mailles, circuits RLC.\n",
    "notes en vrac.txt": "Un fichier hors convention.\n",
}

CITATIONS = [
    ("L'homme est condamné à être libre.", "L'Être et le Néant", "Sartre", "641",
     "liberté", "Une liberté sans situation est une abstraction."),
    ("Le cœur a ses raisons que la raison ne connaît point.", "Pensées", "Pascal",
     "277", "raison", None),
]


def peupler(conn, dossier_documents: Path) -> None:
    from prepa.anki import logique as anki
    from prepa.carnet import logique as carnet
    from prepa.chapitres import logique as chapitres
    from prepa.citations import logique as citations
    from prepa.colles import logique as colles
    from prepa.indexation import logique as indexation

    for matiere, numero, titre in CHAPITRES:
        chapitres.ajouter(conn, matiere, numero, titre)
    for chap, type_erreur, description, points, contexte in ERREURS:
        carnet.ajouter(conn, chap, type_erreur, description, points, contexte, JOUR)
    for colleur, cible, sujet, note in COLLES:
        colles.ajouter(conn, colleur, cible, sujet, note=note, date=JOUR)

    dossier_documents.mkdir(parents=True, exist_ok=True)
    for nom, contenu in DOCUMENTS.items():
        (dossier_documents / nom).write_text(contenu, encoding="utf-8")
    indexation.indexer(conn, dossier_documents)

    for texte, oeuvre, auteur, page, notion, contre in CITATIONS:
        citations.ajouter(conn, texte, oeuvre, notion, auteur, page, contre)

    # Une carte de chaque statut, pour que `anki ls` ait quelque chose a montrer.
    for rang, statut in enumerate(["brouillon", "validee", "rejetee"], start=1):
        carte_id = anki._inserer(
            conn, f"guid-reference-{rang}", None, "theoreme_hypotheses",
            f"recto {rang}", f"verso {rang}", "reference.md",
        )
        if statut != "brouillon":
            anki._changer_statut(conn, carte_id, statut)
