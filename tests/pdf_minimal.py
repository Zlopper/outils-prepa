"""Fabrique un PDF minimal contenant une ligne de texte.

Les tests ont besoin d'un vrai PDF ; le conteneur n'a aucun outil de generation,
et l'ecrire a la main evite d'ajouter une dependance de test.
"""

from __future__ import annotations


def pdf_minimal(texte: str) -> bytes:
    """PDF d'une page contenant `texte`, lisible par pypdf."""
    echappe = texte.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    flux = f"BT /F1 12 Tf 72 720 Td ({echappe}) Tj ET".encode("latin-1", "replace")
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(flux)).encode() + b" >>\nstream\n" + flux + b"\nendstream",
    ]
    sortie = bytearray(b"%PDF-1.4\n")
    decalages = []
    for numero, objet in enumerate(objets, start=1):
        decalages.append(len(sortie))
        sortie += f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n"
    debut_xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n".encode()
    sortie += b"0000000000 65535 f \n"
    for decalage in decalages:
        sortie += f"{decalage:010d} 00000 n \n".encode()
    sortie += (
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{debut_xref}\n%%EOF\n"
    ).encode()
    return bytes(sortie)
