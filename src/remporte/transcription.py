"""Rend les pages des PDF et conserve le texte transcrit par l'agent."""

from __future__ import annotations

import json
import math
import re
import struct
import zlib
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from remporte import inventaire, lecture
from remporte.chemins import diagnostic_chemin_trop_long

MOTIF = "transcrit depuis les images des pages"
RENVOI = " — à transcrire : remporte guide transcription"

_MAX_IMAGES = 50
_MAX_PIXELS = 2_000


class Erreur(Exception):
    """Erreur de transcription à afficher à l'utilisateur."""


def a_transcrire(fichier: Path, statut: str, pages: int | None) -> bool:
    """Repère les PDF scannés dont on a pu compter les pages."""
    return (fichier.suffix.lower() == ".pdf" and statut == "vide"
            and type(pages) is int and pages > 0)


def _lire_texte(chemin: Path) -> str:
    """Lit un texte transcrit en UTF-8 et ignore les fichiers blancs."""
    texte = chemin.read_text(encoding="utf-8")
    return texte if texte.strip() else ""


def retrouver(racine: Path, relatif: Path) -> str:
    """Retrouve une transcription durable, si elle contient du texte."""
    try:
        return _lire_texte(racine / "transcriptions" / (str(relatif) + ".md"))
    except (FileNotFoundError, UnicodeError):
        return ""


def _selection(liste: str | None, total: int) -> list[int]:
    limite = min(total, lecture._MAX_PAGES_PDF)
    if liste is None:
        return list(range(1, limite + 1))
    selection = set()
    for element in liste.split(","):
        plage = re.fullmatch(r"([0-9]+)(?:-([0-9]+))?", element.strip())
        if plage is None:
            raise Erreur("Indiquez les pages sous la forme 1-5,8.")
        try:
            debut = int(plage[1])
            fin = int(plage[2]) if plage[2] is not None else debut
        except ValueError:
            raise Erreur(f"Indiquez des pages de 1 à {limite}.") from None
        if not 1 <= debut <= fin <= limite:
            raise Erreur(f"Indiquez des pages de 1 à {limite} et des plages croissantes.")
        selection.update(range(debut, fin + 1))
    return sorted(selection)


def _plages(pages: list[int]) -> str | None:
    plages = []
    for _, groupe in groupby(enumerate(pages), key=lambda paire: paire[1] - paire[0]):
        suite = [numero for _, numero in groupe]
        debut, fin = suite[0], suite[-1]
        plages.append(str(debut) if debut == fin else f"{debut}-{fin}")
    return ",".join(plages) or None


def _bloc_png(type_bloc: bytes, donnees: bytes) -> bytes:
    bloc = type_bloc + donnees
    return struct.pack(">I", len(donnees)) + bloc + struct.pack(">I", zlib.crc32(bloc))


def _png(bitmap) -> bytes:
    entete = struct.pack(">IIBBBBB", bitmap.width, bitmap.height, 8, 2, 0, 0, 0)
    tampon = memoryview(bitmap.buffer).cast("B")
    largeur = bitmap.width * bitmap.n_channels
    compresseur = zlib.compressobj()
    donnees = bytearray()
    for debut in range(0, bitmap.height * bitmap.stride, bitmap.stride):
        # Le filtre 0 précède les pixels RGB. Les octets de calage en fin de ligne sont ignorés.
        donnees.extend(compresseur.compress(b"\0"))
        donnees.extend(compresseur.compress(tampon[debut:debut + largeur]))
    donnees.extend(compresseur.flush())
    return (b"\x89PNG\r\n\x1a\n" + _bloc_png(b"IHDR", entete)
            + _bloc_png(b"IDAT", bytes(donnees)) + _bloc_png(b"IEND", b""))


def _remplacer(cible: Path, contenu: bytes) -> None:
    """Prépare le fichier dans le même dossier avant de le remplacer."""
    from remporte.ecritures import message_droits

    try:
        cible.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=cible.parent) as temporaire:
            fichier = Path(temporaire) / "contenu"
            fichier.write_bytes(contenu)
            fichier.replace(cible)
    except PermissionError as erreur:
        raise Erreur(message_droits(cible, erreur)) from None
    except OSError as erreur:
        raise Erreur(diagnostic_chemin_trop_long(erreur) or
                     f"Impossible d'écrire le fichier {cible.name}.") from None


def preparer(fichier: Path, racine: Path, relatif: Path, pages: str | None) -> dict:
    """Rend les pages demandées et indique où écrire la transcription."""
    import pypdfium2 as pdfium

    repertoire = racine.resolve() / "pages"
    dossier = repertoire / relatif
    if repertoire not in dossier.parents or dossier.resolve() != dossier:
        raise Erreur(f"Impossible d'écrire les images de {relatif.as_posix()}.")
    try:
        pdf = pdfium.PdfDocument(str(fichier))
    except (OSError, pdfium.PdfiumError):
        raise Erreur(f"Impossible d'ouvrir le PDF {fichier.name}.") from None
    images = []
    try:
        total = len(pdf)
        if not total:
            raise Erreur(f"Le PDF {fichier.name} ne contient aucune page.")
        selection = _selection(pages, total)
        chiffres = max(3, len(str(total)))
        for numero in selection[:_MAX_IMAGES]:
            page = pdf[numero - 1]
            try:
                # Le rendu arrondit au pixel supérieur.
                limite = math.nextafter(_MAX_PIXELS / max(page.get_size()), 0)
                bitmap = page.render(scale=min(150 / 72, limite), rev_byteorder=True,
                                     force_bitmap_format=pdfium.raw.FPDFBitmap_BGR)
                try:
                    contenu = _png(bitmap)
                finally:
                    bitmap.close()
            finally:
                page.close()
            cible = dossier / f"page-{numero:0{chiffres}d}.png"
            if cible.is_symlink():
                raise Erreur(f"Impossible de remplacer l'image {cible.name}.")
            _remplacer(cible, contenu)
            images.append({"page": numero, "chemin": str(cible)})
    except pdfium.PdfiumError:
        raise Erreur(f"Impossible de rendre les pages du PDF {fichier.name}.") from None
    finally:
        pdf.close()
    return {"pages_total": total, "images": images,
            "pages_restantes": _plages(selection[_MAX_IMAGES:]),
            "transcription": str(dossier / "transcription.md")}


def _lire_brouillon(fichier: Path) -> str:
    try:
        texte = _lire_texte(fichier)
    except (OSError, UnicodeError):
        raise Erreur(f"Impossible de lire la transcription en UTF-8 dans {fichier}.") from None
    if not texte:
        raise Erreur(f"Le fichier de transcription {fichier} est vide.")
    return texte


def enregistrer(dossier: Path, donnees: dict, piece: dict, fichier: Path) -> dict:
    """Enregistre la transcription d'une pièce et actualise l'inventaire du DCE."""
    from remporte import ecritures, espace, recherche

    if piece["statut"] == "ok" and piece.get("origine") != "transcription":
        raise Erreur(f"La pièce dce/{piece['chemin']} contient déjà un texte.")
    texte = _lire_brouillon(fichier)
    dossier = dossier.resolve()
    racine = dossier / ".remporte"
    cache = piece["chemin"] + ".md"
    classement = inventaire.classer(dossier / "dce" / piece["chemin"], texte)
    piece.update(statut="ok", texte=len(texte), motif=MOTIF, origine="transcription",
                 type=classement.type, indice=classement.indice)
    contenu = texte.encode("utf-8")
    ecritures.publier(dossier, {
        racine / "transcriptions" / cache: contenu,
        racine / "texte" / cache: contenu,
        racine / "etat.json": json.dumps(donnees, ensure_ascii=False, indent=2,
                                        allow_nan=False).encode("utf-8"),
    })
    espace._ecrire_inventaire(dossier, donnees["pieces"], Path(donnees["source"]),
                             espace.fichiers_non_extraits(donnees))
    passages = recherche.indexer_dce(dossier)
    return {"type": classement.type, "caracteres": len(texte), "passages": passages}


def enregistrer_base(source: Path, base: Path, relatif: Path, fichier: Path) -> dict:
    """Enregistre la transcription d'un document et réindexe la base entreprise."""
    from remporte import recherche

    cible = base.resolve() / "transcriptions" / (str(relatif) + ".md")
    if cible.resolve() != cible:
        raise Erreur(f"Impossible d'écrire la transcription de {relatif.as_posix()}.")
    if lecture.convertir(source / relatif).statut == "ok" and not cible.is_file():
        raise Erreur(f"Le document {relatif.as_posix()} contient déjà un texte.")
    texte = _lire_brouillon(fichier)
    _remplacer(cible, texte.encode("utf-8"))
    passages = recherche.indexer_base(source, base)
    return {"caracteres": len(texte), "passages": passages}
