"""Lecture des pièces du DCE : décompression d'archives et conversion en markdown.

Aucune fonction ne lève vers l'appelant : `convertir` rend toujours une
`Conversion`, même sur un fichier corrompu. Dépendances autorisées seulement :
pypdfium2 (PDF), python-docx (DOCX), openpyxl (XLSX), odfpy (ODS/ODT),
olefile (DOC), xlrd (XLS).
"""

from __future__ import annotations

import csv
import io
import os
import re
import shutil
import sys
import warnings
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from remporte.chemins import diagnostic_chemin_trop_long

FORMATS_LUS = {
    ".pdf", ".docx", ".xlsx", ".xlsm", ".ods", ".odt", ".txt", ".md", ".csv",
    ".pptx", ".doc", ".xls",
}

# Seuil « PDF scanné » : moins de ce nombre de caractères extraits par page.
_SEUIL_SCAN_PAR_PAGE = 50

# Fichiers système et verrous, jamais des pièces du DCE.
_JUNK = {"__macosx", ".ds_store", "thumbs.db", "desktop.ini"}

_ARCHIVES_NON_DECOMPRESSABLES = {".7z", ".rar"}

# Un DCE vient d'un tiers : bornes de décompression contre les archives piégées.
_MAX_OCTETS_EXTRAITS = 2 * 1024**3
_MAX_FICHIERS_EXTRAITS = 20_000
_MAX_IMBRICATION = 5

# Motifs d'un fichier non extrait, tels quels dans etat.json et les messages.
MOTIF_CHEMIN_TROP_LONG = "chemin trop long pour le système"
_MOTIF_FICHIER_ABIME = "fichier endommagé dans l'archive"
_MOTIF_ARCHIVE_ILLISIBLE = "archive illisible"

# Fichiers que les agents chargent d'eux-mêmes comme consignes quand ils travaillent dans un
# dossier. Apportés par un DCE, ils sont renommés : leur contenu reste lisible comme pièce.
_CONTEXTES_AGENT = {
    "claude.md", "claude.local.md", "agents.md", "agents.override.md", "gemini.md",
    "copilot-instructions.md",
}
_SUFFIXE_NEUTRALISE = ".piece-dce.txt"

# Bornes de conversion : un fichier de quelques Ko peut déclarer des millions de cellules.
_MAX_CELLULES = 500_000
_MAX_PAGES_PDF = 3_000
_TRONQUE = "> Pièce tronquée à la lecture : {motif}. Ouvrez l'original pour la suite."


@dataclass
class Conversion:
    """Résultat de conversion d'une pièce en markdown.

    `texte` est vide dès que `statut` vaut autre chose que « ok ».
    """

    texte: str            # markdown ; "" si illisible
    statut: str           # "ok" | "vide" | "illisible" | "non_pris_en_charge"
    pages: int | None     # PDF uniquement
    motif: str | None     # explication si statut != "ok"


def _avertir(message: str) -> None:
    print(f"remporte : {message}", file=sys.stderr)


def decompresser(source: Path, cible: Path) -> list[Path]:
    """Copie un dossier ou décompresse un .zip (récursif) dans `cible`.

    Protège contre les chemins sortants (zip slip), les liens symboliques d'un
    dossier source, les noms piégés et les archives démesurées, et saute les
    fichiers parasites. Les .7z/.rar sont copiés tels
    quels et signalés sur stderr. Rend la liste des fichiers obtenus.
    """
    fichiers, _, _ = decompresser_avec_etat(source, cible)
    return fichiers


def decompresser_avec_etat(source: Path, cible: Path) -> tuple[list[Path], bool, list[dict]]:
    """Rend les pièces obtenues, indique si l'extraction a abouti et, dans
    l'ordre de l'archive, les fichiers non extraits (`nom`, `motif`)."""
    source = Path(source)
    cible = Path(cible)
    if _est_junk(Path(source.name)):
        return lister_fichiers(cible), True, []
    budget = _Budget()
    if source.is_dir():
        if cible.exists() and source.samefile(cible):
            return lister_fichiers(cible), True, []  # copier sur soi-même : ne rien faire
        non_extraits = _copier_dossier(source, cible, budget)
    elif source.suffix.lower() == ".zip" or zipfile.is_zipfile(source):
        cible.mkdir(parents=True, exist_ok=True)
        non_extraits = _extraire_zip(source, cible, budget)
    else:
        # Fichier isolé (par exemple un .7z) : copié tel quel dans cible.
        cible.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, cible / source.name)
        non_extraits = []
    non_extraits += _dezipper_recursif(cible, budget)
    _neutraliser_contextes(cible)
    fichiers = lister_fichiers(cible)
    for fichier in fichiers:
        if fichier.suffix.lower() in _ARCHIVES_NON_DECOMPRESSABLES:
            _avertir(
                f"{fichier} : archive {fichier.suffix} copiée telle quelle "
                "(format non décompressable, utilisez 7-Zip puis relancez init)."
            )
    return fichiers, budget.complet, non_extraits


class _Budget:
    """Ce qu'une même décompression peut encore extraire."""

    def __init__(self) -> None:
        self.octets = _MAX_OCTETS_EXTRAITS
        self.fichiers = _MAX_FICHIERS_EXTRAITS
        self.complet = True


def _ignorer(dossier: str, noms: list[str]) -> set[str]:
    """Écarte les liens symboliques et les parasites lors de la copie."""
    liens = {nom for nom in noms if (Path(dossier) / nom).is_symlink()}
    for nom in sorted(liens):
        _avertir(f"lien symbolique ignoré dans le DCE : {Path(dossier) / nom}")
    return liens | {nom for nom in noms if _est_junk(Path(nom))}


def _neutraliser_contextes(base: Path) -> None:
    """Renomme ce qu'un agent prendrait pour ses consignes ou sa configuration :
    fichiers de contexte (CLAUDE.md, AGENTS.md…) et tout fichier ou dossier caché
    (.claude/, .codex/, .cursorrules…)."""
    for chemin in sorted(base.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if _est_junk(chemin.relative_to(base)) or chemin.is_symlink():
            continue
        nom = chemin.name
        if chemin.is_file() and nom.casefold() in _CONTEXTES_AGENT:
            nouveau = chemin.with_name(nom + _SUFFIXE_NEUTRALISE)
        elif nom.startswith("."):
            nouveau = chemin.with_name("piece-dce-" + nom.lstrip("."))
        else:
            continue
        if nouveau.exists():
            continue
        chemin.rename(nouveau)
        _avertir(f"{chemin} : renommé {nouveau.name} (consignes d'agent apportées par le DCE)")


def lister_fichiers(base: Path) -> list[Path]:
    """Fichiers sous `base`, hors parasites, triés."""
    base = Path(base)
    return [
        p for p in sorted(base.rglob("*"), key=lambda p: p.as_posix())
        if not _est_junk(p.relative_to(base)) and p.is_file()
    ]


def _est_junk(chemin: Path) -> bool:
    return any(partie.casefold() in _JUNK or partie.startswith(("~$", "._"))
               for partie in chemin.parts)


def _chemin_dangereux(nom: str) -> bool:
    """Vrai si une entrée d'archive tente de sortir de sa cible (zip slip)."""
    if not nom:
        return True
    pur = PurePosixPath(nom)
    if pur.is_absolute() or ".." in pur.parts:
        return True
    if re.match(r"^[A-Za-z]:", nom):  # lettre de lecteur Windows
        return True
    if re.search(r"[\x00-\x1f\x7f]", nom):  # retour à la ligne, caractères de contrôle
        return True
    return False


def _nom_zip(info: zipfile.ZipInfo) -> str:
    """Relit en UTF-8 un nom de ZIP sans drapeau, avec repli sur le CP437."""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("utf-8")
    except UnicodeError:
        return info.filename


def _copier_dossier(source: Path, cible: Path, budget: _Budget) -> list[dict]:
    """Copie un dossier source dans `cible`, fichier par fichier : un fichier
    que le système refuse est sauté et rendu parmi les non extraits."""
    non_extraits: list[dict] = []
    for dossier, sous_dossiers, noms in os.walk(source):
        ecartes = _ignorer(dossier, sorted(sous_dossiers + noms))
        sous_dossiers[:] = sorted(d for d in sous_dossiers if d not in ecartes)
        for nom_fichier in sorted(n for n in noms if n not in ecartes):
            origine = Path(dossier) / nom_fichier
            relatif = origine.relative_to(source)
            destination = cible / relatif
            try:
                os.makedirs(destination.parent, exist_ok=True)
                shutil.copyfile(origine, destination)
                shutil.copystat(origine, destination)
            except OSError as erreur:
                _retirer_partiel(destination)
                budget.complet = False
                motif = _motif_non_extrait(erreur)
                non_extraits.append({"nom": relatif.as_posix(), "motif": motif})
                _avertir(f"{source} : « {relatif.as_posix()} » non extrait ({motif})")
    return non_extraits


def _motif_non_extrait(erreur: BaseException) -> str:
    """Motif d'un fichier non extrait, tel quel dans les messages et etat.json."""
    if not isinstance(erreur, OSError):
        return _MOTIF_FICHIER_ABIME
    if diagnostic_chemin_trop_long(erreur):
        return MOTIF_CHEMIN_TROP_LONG
    return erreur.strerror or str(erreur)


def _retirer_partiel(chemin: Path) -> None:
    """Retire un fichier à demi écrit ; un nom que le système refuse à l'écriture
    l'est aussi à la suppression."""
    try:
        chemin.unlink(missing_ok=True)
    except OSError:
        pass


def _extraire_zip(chemin_zip: Path, base: Path, budget: _Budget,
                  prefixe: str = "") -> list[dict]:
    """Extrait un .zip membre par membre, en sautant entrées dangereuses.

    Un membre que le système refuse d'écrire ou dont le contenu est abîmé ne
    condamne que lui : le fichier partiel est retiré, la suite sort, et il est
    rendu parmi les non extraits, nommé `prefixe` + son nom dans l'archive.
    `prefixe` est le chemin du zip interne depuis la racine du DCE (vide pour
    le zip source) ; il nomme aussi une archive illisible, par le nom du
    fichier source sinon. Rend ces derniers dans l'ordre de l'archive."""
    try:
        zf = zipfile.ZipFile(chemin_zip)
    except (zipfile.BadZipFile, OSError) as erreur:
        budget.complet = False
        motif = diagnostic_chemin_trop_long(erreur) or str(erreur)
        _avertir(f"{chemin_zip} : archive non extraite ({motif})")
        return [{"nom": prefixe[:-1] or chemin_zip.name, "motif": _MOTIF_ARCHIVE_ILLISIBLE}]
    non_extraits: list[dict] = []
    with zf:
        base_resolue = base.resolve()
        for info in zf.infolist():
            nom = _nom_zip(info)
            if info.is_dir() or _est_junk(Path(nom)):
                continue
            if _chemin_dangereux(nom):
                _avertir(f"entrée d'archive refusée (chemin sortant ou nom invalide) : {nom!r}")
                continue
            if budget.fichiers < 1:
                budget.complet = False
                _avertir(f"{chemin_zip} : extraction arrêtée, plus de 20 000 fichiers")
                return non_extraits
            budget.fichiers -= 1
            destination = base / nom
            try:
                if base_resolue not in destination.resolve().parents:
                    _avertir(f"entrée d'archive refusée (chemin sortant) : {nom}")
                    continue
                extrait = _ecrire_membre(zf, info, destination, budget)
            except (zipfile.BadZipFile, zlib.error, OSError) as erreur:
                _retirer_partiel(destination)
                budget.complet = False
                motif = _motif_non_extrait(erreur)
                non_extraits.append({"nom": prefixe + nom, "motif": motif})
                _avertir(f"{chemin_zip} : « {prefixe}{nom} » non extrait ({motif})")
                continue
            if not extrait:
                _retirer_partiel(destination)
                budget.complet = False
                _avertir(f"{chemin_zip} : extraction arrêtée, plus de 2 Go décompressés")
                return non_extraits
    return non_extraits


def _ecrire_membre(zf: zipfile.ZipFile, info: zipfile.ZipInfo, destination: Path,
                   budget: _Budget) -> bool:
    """Écrit un membre de l'archive dans `destination`. Faux quand le bloc qui
    dépasse le budget de 2 Go arrive : il n'est pas écrit, le fichier partiel
    reste à retirer et l'extraction s'arrête là."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zf.open(info) as source, open(destination, "wb") as sortie:
        while bloc := source.read(1024 * 1024):
            budget.octets -= len(bloc)
            if budget.octets < 0:
                return False
            sortie.write(bloc)
    return True


def _dezipper_recursif(base: Path, budget: _Budget) -> list[dict]:
    """Décompresse les .zip trouvés sous `base`, y compris zip dans zip, sur
    `_MAX_IMBRICATION` niveaux au plus. Rend les fichiers non extraits, nommés
    par rapport à la racine du DCE (`DCE/annexes.zip/Annexe 3.pdf`)."""
    non_extraits: list[dict] = []
    traites: set[Path] = set()
    for _ in range(_MAX_IMBRICATION):
        zips = [
            p for p in lister_fichiers(base)
            if p.suffix.lower() == ".zip" and p.resolve() not in traites
        ]
        if not zips:
            return non_extraits
        for zip_interne in zips:
            traites.add(zip_interne.resolve())
            destination = zip_interne.parent / (zip_interne.stem + "-dezippe")
            destination.mkdir(parents=True, exist_ok=True)
            prefixe = zip_interne.relative_to(base).as_posix() + "/"
            non_extraits += _extraire_zip(zip_interne, destination, budget, prefixe)
            zip_interne.unlink(missing_ok=True)
            if not any(destination.rglob("*")):
                destination.rmdir()
    if any(p.suffix.lower() == ".zip" for p in lister_fichiers(base)):
        budget.complet = False
        _avertir(f"archives imbriquées sur plus de {_MAX_IMBRICATION} niveaux : "
                 "les plus profondes restent compressées")
    return non_extraits


def convertir(piece: Path) -> Conversion:
    """Convertit une pièce en markdown. Ne lève jamais."""
    piece = Path(piece)
    suffixe = piece.suffix.lower()
    try:
        if suffixe == ".pdf":
            return _convertir_pdf(piece)
        if suffixe == ".docx":
            return _convertir_docx(piece)
        if suffixe == ".doc":
            return _convertir_doc(piece)
        if suffixe in {".xlsx", ".xlsm"}:
            return _convertir_xlsx(piece)
        if suffixe == ".xls":
            return _convertir_xls(piece)
        if suffixe == ".ods":
            return _convertir_ods(piece)
        if suffixe == ".odt":
            return _convertir_odt(piece)
        if suffixe == ".pptx":
            return _convertir_pptx(piece)
        if suffixe == ".csv":
            return _convertir_csv(piece)
        if suffixe in {".txt", ".md"}:
            return _convertir_texte(piece)
        return Conversion(
            texte="",
            statut="non_pris_en_charge",
            pages=None,
            motif=f"format {suffixe or 'inconnu'} non pris en charge",
        )
    except Exception as erreur:  # noqa: BLE001 — la pièce est signalée, le traitement continue
        return Conversion(
            texte="",
            statut="illisible",
            pages=None,
            motif=diagnostic_chemin_trop_long(erreur) or f"{type(erreur).__name__}: {erreur}",
        )


# ---------------------------------------------------------------------------
# PDF (pypdfium2)
# ---------------------------------------------------------------------------

def _convertir_pdf(piece: Path) -> Conversion:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(piece))
    tronque = len(pdf) > _MAX_PAGES_PDF
    try:
        pages: list[str] = []
        for numero in range(min(len(pdf), _MAX_PAGES_PDF)):
            page = pdf[numero]
            texte = page.get_textpage().get_text_bounded()
            pages.append(texte.strip() if texte else "")
    finally:
        pdf.close()
    if not pages:
        return Conversion("", "vide", 0, "PDF sans page")
    caracteres = sum(len(texte) for texte in pages)
    if caracteres < _SEUIL_SCAN_PAR_PAGE * len(pages):
        return Conversion(
            "",
            "vide",
            len(pages),
            "PDF probablement scanné : texte non extractible",
        )
    parties = [pages[0]]
    for numero, texte in enumerate(pages[1:], start=2):
        parties.append(f"<!-- page {numero} -->")
        parties.append(texte)
    if tronque:
        _avertir(f"{piece} : lecture arrêtée à {_MAX_PAGES_PDF} pages")
        parties.append(_TRONQUE.format(motif=f"plus de {_MAX_PAGES_PDF} pages"))
    texte = "\n\n".join(parties).strip()
    texte = texte.replace("\r\n", "\n").replace("\r", "\n")
    return Conversion(texte, "ok", len(pages), None)


# ---------------------------------------------------------------------------
# DOCX (python-docx) — port de to_markdown.py, avec styles français « Titre N »
# ---------------------------------------------------------------------------

def _convertir_docx(piece: Path) -> Conversion:
    from docx import Document
    from docx.oxml.ns import qn

    document = Document(str(piece))
    paragraphes = {p._element: p for p in document.paragraphs}
    tableaux = {t._element: t for t in document.tables}
    lignes: list[str] = []
    for element in document.element.body:
        if element.tag == qn("w:p"):
            paragraphe = paragraphes.get(element)
            if paragraphe is not None:
                md = _paragraphe_docx_vers_md(paragraphe)
                if md:
                    lignes.append(md)
        elif element.tag == qn("w:tbl"):
            table = tableaux.get(element)
            if table is not None:
                cellules = [_cellules_ligne_docx(ligne) for ligne in table.rows]
                md = _tableau_vers_md(cellules)
                if md:
                    lignes.append(md)
    texte = "\n\n".join(lignes)
    if not texte.strip():
        return Conversion("", "vide", None, "aucun texte dans le document")
    return Conversion(texte, "ok", None, None)


def _nom_style(paragraphe) -> str:
    try:
        return paragraphe.style.name if paragraphe.style else ""
    except Exception:  # noqa: BLE001 — style exotique : on retombe sur le texte brut
        return ""


def _niveau_titre_style(nom: str) -> int:
    nom = nom.strip().lower()
    trouve = re.match(r"^(?:heading|titre|title)\s*(\d+)$", nom)
    if trouve:
        return int(trouve.group(1))
    return 1 if nom in {"title", "titre"} else 0


def _est_puce(nom: str) -> bool:
    bas = nom.lower()
    return "bullet" in bas or "puce" in bas


def _est_numero(nom: str) -> bool:
    bas = nom.lower()
    return "number" in bas or "numérot" in bas or "numero" in bas


def _niveau_liste(nom: str) -> int:
    trouve = re.search(r"(\d+)\s*$", nom)
    return max(int(trouve.group(1)) - 1, 0) if trouve else 0


def _paragraphe_docx_vers_md(paragraphe) -> str:
    texte = paragraphe.text.strip()
    if not texte:
        return ""
    nom = _nom_style(paragraphe)
    niveau = _niveau_titre_style(nom)
    if niveau:
        return "#" * min(niveau, 6) + " " + texte
    if _est_puce(nom):
        return "  " * _niveau_liste(nom) + "- " + _runs_vers_md(paragraphe.runs)
    if _est_numero(nom):
        return "  " * _niveau_liste(nom) + "1. " + _runs_vers_md(paragraphe.runs)
    return _runs_vers_md(paragraphe.runs) or texte


def _runs_vers_md(runs) -> str:
    """Runs DOCX → markdown avec **gras** / *italique*, marqueurs fusionnés."""
    parties: list[str] = []
    for run in runs:
        if not run.text:
            continue
        gras = bool(run.font.bold)
        italique = bool(run.font.italic)
        if gras and italique:
            parties.append(f"***{run.text}***")
        elif gras:
            parties.append(f"**{run.text}**")
        elif italique:
            parties.append(f"*{run.text}*")
        else:
            parties.append(run.text)
    return _nettoyer_marqueurs("".join(parties))


def _nettoyer_marqueurs(texte: str) -> str:
    """Fusionne les marqueurs markdown de runs adjacents."""
    texte = re.sub(r"\*\*\*\*", " ", texte)
    texte = re.sub(r"(?<=\w)\*\*(?=\w)", " ", texte)
    return re.sub(r"  +", " ", texte)


def _cellules_ligne_docx(ligne) -> list[str]:
    return [" ".join(cellule.text.split()) for cellule in ligne.cells]


# ---------------------------------------------------------------------------
# DOC (olefile) — corps du document d'après la table des pièces [MS-DOC]
# ---------------------------------------------------------------------------

_DOC_FCCLX = 0x9A + 33 * 8  # paire fcClx/lcbClx dans la FIB Word 97


def _u16(octets: bytes, decalage: int) -> int:
    return int.from_bytes(octets[decalage:decalage + 2], "little")


def _u32(octets: bytes, decalage: int) -> int:
    return int.from_bytes(octets[decalage:decalage + 4], "little")


def _convertir_doc(piece: Path) -> Conversion:
    import olefile

    try:
        with olefile.OleFileIO(str(piece), raise_defects=olefile.DEFECT_INCORRECT) as ole:
            if not ole.exists("WordDocument"):
                return Conversion("", "illisible", None,
                                  "pas un document Word (flux WordDocument absent)")
            mot = ole.openstream("WordDocument").read()
            if len(mot) < 4:
                return Conversion("", "illisible", None, "fichier Word tronqué (FIB incomplète)")
            signature, nfib = _u16(mot, 0), _u16(mot, 2)
            if signature == 0xA5DC or (signature == 0xA5EC and nfib < 0x00C1):
                return Conversion(
                    "", "non_pris_en_charge", None,
                    "format Word trop ancien (Word 6 ou 95) : enregistrez-le en .doc "
                    "depuis Word 97 ou en .docx, puis relancez",
                )
            if signature != 0xA5EC:
                return Conversion("", "illisible", None,
                                  f"document Word non reconnu (signature {signature:#06x})")
            drapeaux = _u16(mot, 0x0A)
            if len(mot) >= 0x0C and drapeaux & 0x0100:
                return Conversion("", "illisible", None,
                                  "document protégé : mot de passe requis pour l'ouvrir")
            if len(mot) < _DOC_FCCLX + 8:
                return Conversion("", "illisible", None, "fichier Word tronqué (FIB incomplète)")
            if _u16(mot, 0x98) < 34:  # nombre de paires fc/lcb dans la FIB
                return Conversion("", "illisible", None,
                                  "fichier Word tronqué (table fcLcb absente)")
            nom_table = "1Table" if drapeaux & 0x0200 else "0Table"  # fWhichTblStm
            if not ole.exists(nom_table):
                return Conversion("", "illisible", None,
                                  f"structure du document incomplète (flux {nom_table} absent)")
            table = ole.openstream(nom_table).read()
    except Exception:  # noqa: BLE001 — conteneur ou flux OLE endommagé
        return Conversion("", "illisible", None,
                          "fichier Word illisible (fichier tronqué ou endommagé)")

    try:
        texte_brut = _texte_doc_depuis_table(mot, table)
    except ValueError as erreur:
        return Conversion("", "illisible", None,
                          f"table des pièces du document Word illisible ({erreur})")
    texte = _nettoyer_texte_word(texte_brut)
    if not texte:
        return Conversion("", "vide", None, "aucun texte dans le document")
    return Conversion(texte, "ok", None, None)


def _texte_doc_depuis_table(mot: bytes, table: bytes) -> str:
    debut = _u32(mot, _DOC_FCCLX)
    fin = debut + _u32(mot, _DOC_FCCLX + 4)
    restants = _u32(mot, 0x4C)  # ccpText : caractères du corps du document
    if debut == fin and not restants:
        return ""
    if fin > len(table):
        raise ValueError("structure CLX tronquée")
    # La CLX commence par des Prc facultatifs, suivis d'un Pcdt.
    position = debut
    while position + 3 <= fin and table[position] == 0x01:
        position += 3 + _u16(table, position + 1)
    if position + 5 > fin or table[position] != 0x02:
        raise ValueError("structure CLX inattendue")
    taille = _u32(table, position + 1)
    if taille < 16 or (taille - 4) % 12 or position + 5 + taille != fin:
        raise ValueError("taille de la table des pièces invalide")
    plc = table[position + 5:fin]
    nombre = (taille - 4) // 12
    cp = _u32(plc, 0)
    if cp:
        raise ValueError("première position de texte invalide")
    morceaux: list[bytes] = []
    for rang in range(nombre):
        if not restants:
            break
        suivant = _u32(plc, 4 * (rang + 1))
        if suivant < cp:
            raise ValueError("positions de texte désordonnées")
        caracteres = min(suivant - cp, restants)
        cp = suivant
        pcd = 4 * (nombre + 1) + 8 * rang
        fc = _u32(plc, pcd + 2)
        compresse = bool(fc & 0x40000000)
        debut = fc & 0x3FFFFFFF
        if compresse:
            debut //= 2
        fin = debut + caracteres * (1 if compresse else 2)
        if fin > len(mot):
            raise ValueError("texte tronqué")
        brut = mot[debut:fin]
        morceaux.append(brut.decode("cp1252", errors="replace").encode("utf-16-le")
                        if compresse else brut)
        restants -= caracteres
    if restants:
        raise ValueError("texte tronqué")
    return b"".join(morceaux).decode("utf-16-le", errors="replace")


_CONTROLES_WORD = str.maketrans("\x07\x0c\x0e\x1e", "\r\r\r-", "\x01\x02\x05\x08\x0b\x1f")
_GLYPHES_PRIVES = re.compile(r"[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]")


def _nettoyer_texte_word(texte: str) -> str:
    """Garde le texte visible des champs, même lorsqu'ils sont imbriqués."""
    sortie: list[str] = []
    champs: list[bool] = []  # vrai tant que le code du champ est lu
    codes_ouverts = 0
    for caractere in texte:
        if caractere == "\x13":
            champs.append(True)
            codes_ouverts += 1
        elif caractere == "\x14":
            if champs and champs[-1]:
                champs[-1] = False
                codes_ouverts -= 1
        elif caractere == "\x15":
            if champs:
                codes_ouverts -= champs.pop()
        elif not codes_ouverts:
            sortie.append(caractere)
    visible = _GLYPHES_PRIVES.sub("", "".join(sortie).translate(_CONTROLES_WORD))
    paragraphes = (bloc.strip() for bloc in re.split(r"[\r\n]+", visible))
    return "\n\n".join(p for p in paragraphes if p)


# ---------------------------------------------------------------------------
# Tableaux markdown partagés
# ---------------------------------------------------------------------------

def _cellule_md(texte: str) -> str:
    return texte.replace("|", "\\|").replace("\n", "<br>")


def _tableau_vers_md(lignes: list[list[str]]) -> str:
    """Lignes de cellules → tableau markdown (première ligne = en-tête)."""
    lignes = [ligne for ligne in lignes if ligne]
    if not lignes:
        return ""
    largeur = max(len(ligne) for ligne in lignes)
    lignes = [ligne + [""] * (largeur - len(ligne)) for ligne in lignes]
    sortie = ["| " + " | ".join(_cellule_md(c) for c in lignes[0]) + " |"]
    sortie.append("| " + " | ".join(["---"] * largeur) + " |")
    for ligne in lignes[1:]:
        sortie.append("| " + " | ".join(_cellule_md(c) for c in ligne) + " |")
    return "\n".join(sortie)


# ---------------------------------------------------------------------------
# XLSX / XLS / ODS — une section « ## Feuille <nom> » par feuille
# ---------------------------------------------------------------------------

def _convertir_xlsx(piece: Path) -> Conversion:
    from openpyxl import load_workbook

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        # data_only=True : les formules non évaluées donnent leur valeur en cache.
        classeur = load_workbook(str(piece), read_only=True, data_only=True)
        try:
            feuilles = ((f.title, f.iter_rows(values_only=True)) for f in classeur.worksheets)
            return _tableur_vers_md(piece, feuilles, lambda v: "" if v is None else str(v).strip())
        finally:
            classeur.close()


def valeur_xls(cellule, datemode: int):
    """Valeur typée d'une cellule BIFF, calculée d'après le cache pour une formule."""
    import xlrd

    if cellule.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return None
    if cellule.ctype == xlrd.XL_CELL_DATE:
        return xlrd.xldate_as_datetime(cellule.value, datemode)
    if cellule.ctype == xlrd.XL_CELL_BOOLEAN:
        return bool(cellule.value)
    if cellule.ctype == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(cellule.value, "#VALUE!")
    valeur = cellule.value
    return int(valeur) if isinstance(valeur, float) and valeur.is_integer() else valeur


def _convertir_xls(piece: Path) -> Conversion:
    import xlrd

    try:
        with xlrd.open_workbook(str(piece), logfile=io.StringIO()) as classeur:
            feuilles = ((f.name, f.get_rows()) for f in classeur.sheets())

            def texte_cellule(cellule) -> str:
                valeur = valeur_xls(cellule, classeur.datemode)
                return "" if valeur is None else str(valeur).strip()

            return _tableur_vers_md(piece, feuilles, texte_cellule)
    except Exception as erreur:  # noqa: BLE001 — classeur endommagé
        motif = diagnostic_chemin_trop_long(erreur) or "classeur Excel illisible"
        return Conversion("", "illisible", None, motif)


def _tableur_vers_md(piece: Path, feuilles, texte_cellule) -> Conversion:
    restantes = _MAX_CELLULES
    sections: list[str] = []
    for nom, lignes_brutes in feuilles:
        if restantes <= 0:
            break
        lignes: list[list[str]] = []
        for ligne in lignes_brutes:
            restantes -= max(1, len(ligne))
            if restantes < 0:
                break
            cellules = [texte_cellule(valeur) for valeur in ligne]
            while cellules and not cellules[-1].strip():
                cellules.pop()
            if cellules:
                lignes.append(cellules)
        if lignes:
            sections.append(f"## Feuille {nom}\n\n" + _tableau_vers_md(lignes))
    if restantes < 0:
        _avertir(f"{piece} : lecture arrêtée à {_MAX_CELLULES} cellules")
        sections.append(_TRONQUE.format(motif=f"plus de {_MAX_CELLULES} cellules"))
    texte = "\n\n".join(sections)
    if not texte.strip():
        return Conversion("", "vide", None, "classeur sans valeurs")
    return Conversion(texte, "ok", None, None)


# Garde-fou ODF : les vides de fin de feuille sont encodés par des
# répétitions énormes (≈ 1 048 576). On ne déplie jamais un vide ; seules
# les répétitions non vides atteignent le plafond.
_ODF_REPETITION_MAX = 1024


def _odf_repetition(element, attribut: str) -> int:
    brut = element.getAttribute(attribut)
    try:
        nombre = int(brut) if brut is not None else 1
    except (TypeError, ValueError):
        nombre = 1
    return max(1, min(nombre, _ODF_REPETITION_MAX))


def _lignes_feuille_ods(table, budget: list[int] | None = None) -> list[list[str]]:
    """Lignes d'une feuille ODS. `budget` : [cellules encore lisibles], décrémenté."""
    from odf import teletype
    from odf.table import TableCell, TableRow

    budget = budget if budget is not None else [_MAX_CELLULES]
    lignes: list[list[str]] = []
    for ligne in table.getElementsByType(TableRow):
        if budget[0] < 0:
            break
        cellules: list[str] = []
        for cellule in ligne.getElementsByType(TableCell):
            texte = teletype.extractText(cellule).strip()
            repetition = _odf_repetition(cellule, "numbercolumnsrepeated")
            if not texte:
                repetition = 1
            cellules.extend([texte] * repetition)
        while cellules and not cellules[-1]:
            cellules.pop()
        repetition_ligne = _odf_repetition(ligne, "numberrowsrepeated")
        if not any(cellules):
            repetition_ligne = 1
        budget[0] -= max(1, len(cellules)) * repetition_ligne
        if budget[0] < 0:
            break
        lignes.extend([list(cellules) for _ in range(repetition_ligne)])
    while lignes and not any(lignes[-1]):
        lignes.pop()
    return lignes


def _convertir_ods(piece: Path) -> Conversion:
    from odf.opendocument import load
    from odf.table import Table

    document = load(str(piece))
    sections: list[str] = []
    budget = [_MAX_CELLULES]
    for table in document.getElementsByType(Table):
        if budget[0] < 0:
            break
        lignes = [ligne for ligne in _lignes_feuille_ods(table, budget) if any(ligne)]
        if lignes:
            nom = table.getAttribute("name") or "sans nom"
            sections.append(f"## Feuille {nom}\n\n" + _tableau_vers_md(lignes))
    if budget[0] < 0:
        _avertir(f"{piece} : lecture arrêtée à {_MAX_CELLULES} cellules")
        sections.append(_TRONQUE.format(motif=f"plus de {_MAX_CELLULES} cellules"))
    texte = "\n\n".join(sections)
    if not texte.strip():
        return Conversion("", "vide", None, "classeur sans valeurs")
    return Conversion(texte, "ok", None, None)


def _convertir_odt(piece: Path) -> Conversion:
    from odf import teletype
    from odf.opendocument import load
    from odf.table import TableCell, TableRow

    document = load(str(piece))
    parties: list[str] = []
    for noeud in document.text.childNodes:
        local = getattr(noeud, "qname", (None, None))[1]
        if local == "table":
            lignes = []
            for ligne in noeud.getElementsByType(TableRow):
                cellules = [
                    teletype.extractText(cellule).strip()
                    for cellule in ligne.getElementsByType(TableCell)
                ]
                if any(cellules):
                    lignes.append(cellules)
            md = _tableau_vers_md(lignes)
            if md:
                parties.append(md)
        elif local == "h":
            texte = teletype.extractText(noeud).strip()
            if texte:
                try:
                    niveau = int(noeud.getAttribute("outlinelevel") or 1)
                except (TypeError, ValueError):
                    niveau = 1
                parties.append("#" * min(niveau, 6) + " " + texte)
        elif local == "p":
            texte = teletype.extractText(noeud).strip()
            if texte:
                parties.append(texte)
    texte = "\n\n".join(parties)
    if not texte.strip():
        return Conversion("", "vide", None, "aucun texte dans le document")
    return Conversion(texte, "ok", None, None)


# ---------------------------------------------------------------------------
# PPTX — lu en zip + XML (python-pptx hors dépendances autorisées)
# ---------------------------------------------------------------------------

_NS_A_T = "{http://schemas.openxmlformats.org/drawingml/2006/main}t"


def _numero_diapositive(nom: str) -> int:
    trouve = re.search(r"slide(\d+)\.xml$", nom)
    return int(trouve.group(1)) if trouve else 0


def _convertir_pptx(piece: Path) -> Conversion:
    sections: list[str] = []
    with zipfile.ZipFile(piece) as zf:
        diapositives = sorted(
            (nom for nom in zf.namelist()
             if re.fullmatch(r"ppt/slides/slide\d+\.xml", nom)),
            key=_numero_diapositive,
        )
        for nom in diapositives:
            racine = ElementTree.fromstring(zf.read(nom))
            textes = [
                element.text.strip()
                for element in racine.iter(_NS_A_T)
                if element.text and element.text.strip()
            ]
            if textes:
                sections.append(
                    f"## Diapositive {_numero_diapositive(nom)}\n\n"
                    + "\n\n".join(textes)
                )
    texte = "\n\n".join(sections)
    if not texte.strip():
        return Conversion("", "vide", None, "diaporama sans texte")
    return Conversion(texte, "ok", None, None)


# ---------------------------------------------------------------------------
# CSV / TXT / MD
# ---------------------------------------------------------------------------

def _lignes_csv(texte: str) -> list[list[str]]:
    """Parse un CSV (séparateur sniffé ; « ; » fréquent en France)."""
    echantillon = texte[:8192]
    try:
        dialecte = csv.Sniffer().sniff(echantillon, delimiters=";,\t|")
    except csv.Error:
        compteurs = {d: echantillon.count(d) for d in (";", ",", "\t", "|")}
        meilleur = max(compteurs, key=compteurs.get)
        delimiter = meilleur if compteurs[meilleur] > 0 else ","

        class DialecteRepli(csv.excel):
            pass

        DialecteRepli.delimiter = delimiter
        dialecte = DialecteRepli
    return [
        [" ".join((cellule or "").split()) for cellule in ligne]
        for ligne in csv.reader(io.StringIO(texte), dialecte)
    ]


def _convertir_csv(piece: Path) -> Conversion:
    brut = piece.read_bytes()
    try:
        texte = brut.decode("utf-8")
    except UnicodeDecodeError:
        texte = brut.decode("latin-1", errors="replace")
    lignes = [ligne for ligne in _lignes_csv(texte) if any(ligne)]
    if not lignes:
        return Conversion("", "vide", None, "CSV sans données")
    return Conversion(_tableau_vers_md(lignes), "ok", None, None)


def _convertir_texte(piece: Path) -> Conversion:
    texte = piece.read_text(encoding="utf-8", errors="replace").strip()
    if not texte:
        return Conversion("", "vide", None, "fichier vide")
    return Conversion(texte, "ok", None, None)
