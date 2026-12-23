"""Import et recherche des prix de l'entreprise dans son espace de travail."""

from __future__ import annotations

import codecs
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import sqlite3
import tempfile
import unicodedata
import warnings
import zipfile
from collections import Counter
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from remporte import ecritures, espace, lecture, travail
from remporte.chemins import diagnostic_chemin_trop_long

_EXTENSIONS = {".xlsx", ".xlsm", ".xls", ".ods", ".csv"}
_MAX_CELLULES = 2_000_000
_NATURES = ("achat_fourniture", "achat_fourni_pose", "vente_fourniture", "vente_fourni_pose")
_NOMS_COLONNES = {
    "prix": "prix|pu|p u|tarif|prix net|prix public",
    "designation": "designation|libelle|description|intitule|article|produit",
    "reference": "ref|reference|code|code article",
    "unite": "u|unite|unit|uv",
    "fournisseur": "fournisseur|marque|fabricant",
    "famille": "famille|categorie|rubrique|chapitre",
    "date": "date",
}
_UNITES = {
    "u": "u|un|unite|unites|unit|pce|pc|pcs|piece|pieces|p|ea",
    "ens": "ens|ensemble|set",
    "forfait": "f|ff|ft|fft|forf|forfait",
    "m": "m|ml|m.l|metre|metres|metre lineaire|lineaire|mtr",
    "m2": "m2|metre carre|metres carres|mtk",
    "m3": "m3|metre cube|metres cubes|mtq",
    "kg": "kg|kgm",
    "t": "t|tonne|tonnes",
    "l": "l|litre|litres|ltr",
    "h": "h|hr|heure|heures|hur",
    "j": "j|jour|jours",
    "lot": "lot",
    "paquet": "paquet|paquets|pqt|pk|pki|pkn|pack|packs",
    "paire": "paire|paires|pr|par",
    "rouleau": "rouleau|rouleaux|rlx",
    "boite": "boite|boites|bte",
    "couronne": "couronne|couronnes",
    "sachet": "sachet|sachets",
    "sac": "sac|sacs",
}
_UNITE_NORMALISEE = {
    forme: (unite, 1) for unite, formes in _UNITES.items() for forme in formes.split("|")
}
_UNITE_NORMALISEE.update(dict.fromkeys(("km", "kml", "kilometre", "kilometres"), ("m", 1000)))
_CONDUCTEURS = re.compile(
    r"(\d{1,2})\s*[xX×gG*]\s*(\d{1,3}(?:[.,]\d{1,2})?)(?:\s*mm[2²])?",
    re.IGNORECASE,
)
# « lot de 50 », ou « x50 » en fin de désignation, tarifié pour un seul lot : prix à la
# pièce si l'unité est l'une de celles-ci. « xN » seulement pour une taille de
# conditionnement : « Commande rotative x160 » est un calibre (tarif Hager 2026).
_LOT_DE = re.compile(r"\b(?:lot|boite|sachet|paquet|sac|carton) de (\d+)"
                     r"|(?:^|\s)x(10|20|25|50|100)$")
_UNITES_LOT = frozenset(("u", "lot", "paquet", "boite", "sachet", "sac"))
# Jetons d'une recherche : un nombre décimal seul, ou une suite de lettres et chiffres
# reliée par -, / ou . (une référence).
_JETONS_RECHERCHE = re.compile(r"(?P<nombre>\d+[.,]\d+)|(?P<mot>[^\W_]+(?:[-/.][^\W_]+)*)")
_BASE = Path(travail.RESSOURCES, ".index", "prix.sqlite")
_PRIX_HT = ("Seuls les prix HT s'importent. Si le fichier n'affiche que des prix TTC, "
            "demandez à l'utilisateur un tarif HT : ne convertissez pas.")
_SANS_CORRESPONDANCE = (
    "Pas de correspondance enregistrée pour ce fichier. Montrez-le avec "
    "`remporte prix apercu`, faites valider la correspondance par l'utilisateur, "
    "puis importez avec --correspondance."
)
_BASE_VIDE = ("Base des prix vide. Importez d'abord les tarifs ou les anciens "
              "bordereaux de l'entreprise (`remporte guide prix`).")
_REIMPORTER = "Réimportez les tarifs et bordereaux avec `remporte prix importer --tout`."
_QUANTITE_ILLISIBLE = "quantité tarifée illisible"


def _sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texte.lower())
                   if not unicodedata.combining(c))


def _texte(valeur) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, datetime):
        valeur = valeur.date()
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return " ".join(str(valeur).split())


def normaliser_unite(texte) -> tuple[str, float] | None:
    forme = _sans_accents(_texte(texte)).replace("²", "2").replace("³", "3")
    forme = re.sub(r"^(?:(?:€?/|le |la |les |par )\s*)+", "", forme).rstrip(". ")
    motif = re.fullmatch(r"(\d+)?\s*(\D.*)", forme)
    if motif is None or (normalisee := _UNITE_NORMALISEE.get(motif[2])) is None:
        return None
    unite, quantite_unite = normalisee
    quantite = float(motif[1] or "1") * quantite_unite
    return (unite, quantite) if math.isfinite(quantite) else None


def _lire_nombre(valeur) -> float | None:
    if isinstance(valeur, str):
        valeur = re.sub(r"\s+", "", valeur)
        if re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})+,\d+", valeur):
            valeur = valeur.replace(".", "")
        elif re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+\.\d+", valeur):
            valeur = valeur.replace(",", "")
        if not re.fullmatch(r"[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)", valeur):
            return None
        valeur = valeur.replace(",", ".")
    elif type(valeur) not in (int, float):
        return None
    try:
        nombre = float(valeur)
    except OverflowError:
        return None
    return nombre if math.isfinite(nombre) else None


def lire_montant(valeur) -> float | None:
    if isinstance(valeur, str):
        valeur = re.sub(r"\s+", "", valeur.lower())
        if "ttc" in valeur:
            return None
        valeur = re.sub(r"€|eur|h\.t\.|ht", "", valeur)
    return _lire_nombre(valeur)


def _section(motif: re.Match) -> str:
    section = motif[2].replace(",", ".")
    if "." in section:
        section = section.rstrip("0").rstrip(".")
    return section.replace(".", "v")


def _forme_conducteurs(motif: re.Match) -> str:
    return f"{motif[1]}g{_section(motif)}"


def formes_normalisees(texte: str) -> str:
    return " ".join(dict.fromkeys(_forme_conducteurs(m) for m in _CONDUCTEURS.finditer(texte)))


def _formes_indexees(texte: str) -> str:
    """Formes normalisées, chacune suivie de sa section seule (`3G1,5` → `3g1v5 1v5`) :
    « 1,5 » doit retrouver « 3G1,5 », dont la désignation ne porte que « 3g1 » et « 5 »."""
    formes = []
    for motif in _CONDUCTEURS.finditer(texte):
        formes += [_forme_conducteurs(motif), _section(motif)]
    return " ".join(dict.fromkeys(formes))


def _requete_prix(texte: str) -> str:
    """Requête FTS5 de la base des prix, distincte de `recherche._requete_fts`.
    Les conducteurs gardent leur forme normalisée ; une suite de lettres et chiffres
    reliée par `-`, `/` ou `.` devient une phrase de toutes ses parties, même d'un
    caractère (« H07V-U » → "h07v u") ; un nombre décimal seul cherche ses deux
    chiffres ou la section (« 1,5 » → "1 5" OR "1v5"). Les autres mots d'au moins
    deux caractères restent des termes, reliés par OR. La casse est pliée, FTS5 aussi."""
    alternatives = []
    for jeton in _JETONS_RECHERCHE.finditer(_CONDUCTEURS.sub(_forme_conducteurs, texte.lower())):
        if jeton["nombre"] is not None:
            a, b = re.split(r"[.,]", jeton["nombre"])
            alternatives += [f'"{a} {b}"', f'"{a}v{b}"']
            continue
        mot = jeton["mot"]
        if re.search(r"[-/.]", mot):
            mot = " ".join(re.split(r"[-/.]", mot))
        if len(mot) >= 2:
            alternatives.append(f'"{mot}"')
    return " OR ".join(alternatives)


def _date(valeur) -> str | None:
    texte = _texte(valeur)
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", texte):
            return date.fromisoformat(texte).isoformat()
        if re.fullmatch(r"\d{2}/\d{2}/\d{4}", texte):
            return datetime.strptime(texte, "%d/%m/%Y").date().isoformat()
    except ValueError:
        pass
    return None


def _alerte(date_tarif: str) -> str | None:
    jour = date.fromisoformat(date_tarif)
    if (date.today() - jour).days > 365:
        return f"Tarif du {jour:%d/%m/%Y}, plus de 12 mois : prix à confirmer auprès du fournisseur."
    return None


def dossier_prix() -> Path:
    racine = travail.trouver_espace()
    if racine is None:
        raise espace.Erreur(
            "Pas d'espace de travail ici : la base des prix vit dans ressources/prix/ "
            "d'un espace. Placez-vous dans l'espace, ou créez-le avec `remporte espace`."
        )
    return racine / travail.RESSOURCES / "prix"


def _base(dossier: Path) -> Path:
    return dossier.parent.parent / _BASE


def _ignore(chemin: Path) -> bool:
    return any(nom.startswith((".", "~$")) for nom in chemin.parts if nom not in (".", ".."))


def _fichiers(dossier: Path):
    for parent, sous_dossiers, noms in os.walk(dossier):
        sous_dossiers[:] = sorted(nom for nom in sous_dossiers if not _ignore(Path(nom)))
        for nom in sorted(noms):
            chemin = Path(parent) / nom
            if (chemin.suffix.lower() in _EXTENSIONS and not _ignore(Path(nom))
                    and chemin.is_file() and not chemin.is_symlink()):
                yield chemin


def _fichier(chemin: Path, dossier: Path) -> Path:
    try:
        source = chemin.resolve()
    except (OSError, RuntimeError, ValueError):
        raise espace.Erreur(f"Fichier de prix illisible : {chemin.name}.") from None
    visible = chemin if not chemin.is_absolute() else Path(chemin.name)
    if chemin.absolute().is_relative_to(dossier):
        visible = chemin.absolute().relative_to(dossier)
    if source.is_relative_to(dossier):
        visible = source.relative_to(dossier)
    if _ignore(visible) or _ignore(Path(chemin.name)) or _ignore(Path(source.name)):
        raise espace.Erreur(f"Fichier de prix ignoré : {chemin.name}.")
    if chemin.suffix.lower() not in _EXTENSIONS:
        extension = chemin.suffix.lower() or "sans extension"
        raise espace.Erreur(f"Format non pris en charge pour un fichier de prix : {extension} "
                            "(attendu : .xlsx, .xls, .ods, .csv).")
    if not source.is_file():
        raise espace.Erreur(f"Fichier introuvable : {chemin}.")
    return source


def _empreinte(chemin: Path) -> str:
    calcul = hashlib.sha256()
    with chemin.open("rb") as fichier:
        for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
            calcul.update(bloc)
    return calcul.hexdigest()


def _correspondance(dossier: Path, chemin: Path) -> Path:
    relatif = chemin.relative_to(dossier).as_posix()
    return dossier / ".correspondances" / (relatif + ".json")


def _lire_correspondance(chemin: Path) -> dict:
    def refuser_constante(_):
        raise ValueError("nombre invalide")

    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8-sig"),
                             parse_constant=refuser_constante)
    except json.JSONDecodeError as erreur:
        raise espace.Erreur(
            f"Correspondance illisible : contenu invalide à la ligne {erreur.lineno}."
        ) from None
    except (OSError, ValueError, RecursionError):
        raise espace.Erreur("Correspondance illisible : fichier illisible.") from None
    if not isinstance(donnees, dict):
        raise espace.Erreur("Correspondance illisible : une correspondance est attendue.")
    return donnees


@dataclass
class _Feuille:
    lignes: list
    colonnes: int


def _fichier_trop_grand(message: str | None = None) -> espace.Erreur:
    return espace.Erreur(message or "Fichier trop grand pour la base des prix (plus de 2 000 000 de "
                         "cellules) : découpez-le par onglet ou par famille.")


def _collecter(lignes, budget: list[int], trop_grand: str | None = None) -> _Feuille:
    resultat = []
    colonnes = 0
    for ligne in lignes:
        budget[0] -= max(1, len(ligne))
        if budget[0] < 0:
            raise _fichier_trop_grand(trop_grand)
        colonnes = max(colonnes, len(ligne))
        resultat.append(ligne)
    return _Feuille(resultat, colonnes)


def _lire_csv(chemin: Path, encodage: str) -> _Feuille:
    with chemin.open("rb") as brut:
        extrait = codecs.getincrementaldecoder(encodage)().decode(brut.read(8192))
        try:
            separateur = csv.Sniffer().sniff(extrait, delimiters=";,\t").delimiter
        except csv.Error:
            separateur = ";"
        brut.seek(0)
        with io.TextIOWrapper(brut, encoding=encodage, newline="") as fichier:
            return _collecter(csv.reader(fichier, delimiter=separateur), [_MAX_CELLULES])


def _lire_ods(chemin: Path, budget: list[int]) -> dict[str, _Feuille]:
    from odf import teletype
    from odf.namespaces import TABLENS
    from odf.opendocument import load
    from odf.table import Table, TableRow

    def valeur_ods(cellule):
        if cellule.qname != (TABLENS, "table-cell"):
            return None
        if cellule.getAttribute("valuetype") == "date":
            valeur = cellule.getAttribute("datevalue")
            if valeur:
                return valeur.split("T", 1)[0]
        texte = teletype.extractText(cellule).strip()
        if texte:
            return texte
        if cellule.getAttribute("valuetype") in ("float", "currency", "percentage"):
            valeur = cellule.getAttribute("value")
            return float(valeur) if valeur else None
        return None

    feuilles = {}
    for table in load(str(chemin)).spreadsheet.getElementsByType(Table):
        lignes, largeur, lignes_vides = [], 0, 0
        for ligne in table.getElementsByType(TableRow):
            cellules, cellules_vides = [], 0
            for cellule in ligne.childNodes:
                if getattr(cellule, "qname", None) not in (
                    (TABLENS, "table-cell"), (TABLENS, "covered-table-cell"),
                ):
                    continue
                valeur = valeur_ods(cellule)
                repetition = lecture._odf_repetition(cellule, "numbercolumnsrepeated")
                if valeur is None:
                    cellules_vides += repetition
                    continue
                if len(cellules) + cellules_vides + repetition > budget[0]:
                    raise _fichier_trop_grand()
                cellules.extend([None] * cellules_vides)
                cellules.extend([valeur] * repetition)
                cellules_vides = 0
            repetition = lecture._odf_repetition(ligne, "numberrowsrepeated")
            if not cellules:
                lignes_vides += repetition
                continue
            # Les vides entre deux cellules gardent leur place. Ceux de fin de feuille
            # peuvent occuper des milliers de lignes et de colonnes.
            budget[0] -= lignes_vides + len(cellules) * repetition
            if budget[0] < 0:
                raise _fichier_trop_grand()
            lignes.extend([()] * lignes_vides)
            lignes.extend([tuple(cellules)] * repetition)
            largeur = max(largeur, len(cellules))
            lignes_vides = 0
        feuilles[table.getAttribute("name") or "sans nom"] = _Feuille(lignes, largeur)
    return feuilles


def _lire_feuilles(chemin: Path, *, libelle: str = "Fichier de prix",
                   trop_grand: str | None = None) -> dict[str | None, _Feuille]:
    """Valeurs enregistrées d'un classeur, onglet par onglet. `libelle` nomme le
    fichier dans le refus d'un classeur illisible, `trop_grand` remplace le
    message du plafond de cellules."""
    budget = [_MAX_CELLULES]
    extension = chemin.suffix.lower()
    try:
        if extension == ".csv":
            try:
                return {None: _lire_csv(chemin, "utf-8-sig")}
            except UnicodeDecodeError:
                return {None: _lire_csv(chemin, "cp1252")}
        if extension in {".xlsx", ".xlsm"}:
            from openpyxl import load_workbook

            feuilles = {}
            with warnings.catch_warnings(), chemin.open("rb") as fichier:
                warnings.simplefilter("ignore", UserWarning)
                with closing(load_workbook(fichier, read_only=True, data_only=True)) as classeur:
                    for feuille in classeur.worksheets:
                        if (feuille.max_row or 0) * (feuille.max_column or 0) > budget[0]:
                            raise _fichier_trop_grand(trop_grand)
                        feuilles[feuille.title] = _collecter(
                            feuille.iter_rows(values_only=True), budget, trop_grand)
            return feuilles
        if extension == ".xls":
            import xlrd

            with xlrd.open_workbook(str(chemin), on_demand=True, logfile=io.StringIO()) as classeur:
                return {
                    feuille.name: _collecter(
                        (tuple(lecture.valeur_xls(c, classeur.datemode) for c in ligne)
                         for ligne in feuille.get_rows()), budget)
                    for feuille in classeur.sheets()
                }
        return _lire_ods(chemin, budget)
    except espace.Erreur:
        raise
    except Exception as erreur:  # Un tableur endommagé peut échouer de plusieurs façons.
        message = diagnostic_chemin_trop_long(erreur) or f"{libelle} illisible : {chemin.name}."
        raise espace.Erreur(message) from None


_BALISE_LIGNE = re.compile(rb"<(?:[A-Za-z0-9_]+:)?row\b[^>]*>")
_RANG_LIGNE = re.compile(rb"\br=[\"'](\d+)[\"']")
_LIGNE_MASQUEE = re.compile(rb"\bhidden=[\"'](?:1|true)[\"']")
_BLOC_LIGNES = 1 << 20


def _lignes_masquees(chemin: Path, jusqua: dict[str, int]) -> dict[str, set[int]]:
    """Numéros (base 1) des lignes masquées de chaque onglet de `jusqua`, jusqu'à la
    ligne donnée. Un classeur `.xlsx` ou `.xlsm` seulement ; une ligne filtrée ou
    repliée dans un plan est masquée au même titre. Les autres formats rendent un
    dictionnaire vide.

    La lecture rapide de `_lire_feuilles` ne donne pas l'état d'une ligne : celui-ci se
    lit dans les balises `<row>` de l'onglet, parcourues par blocs sans rien construire,
    et seulement jusqu'à la dernière ligne demandée."""
    if chemin.suffix.lower() not in {".xlsx", ".xlsm"}:
        return {}
    from openpyxl.xml.functions import fromstring

    principal = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    relation = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    resultat: dict[str, set[int]] = {}
    try:
        with zipfile.ZipFile(chemin) as archive:
            relations = {r.get("Id"): r.get("Target")
                         for r in fromstring(archive.read("xl/_rels/workbook.xml.rels"))}
            for feuille in fromstring(archive.read("xl/workbook.xml")).iter(principal + "sheet"):
                onglet, cible = feuille.get("name"), relations.get(feuille.get(relation))
                if onglet not in jusqua or not cible:
                    continue
                partie = cible.lstrip("/") if cible.startswith("/") else f"xl/{cible}"
                resultat[onglet] = _masquees_de(archive, partie, jusqua[onglet])
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return {}
    return resultat


def _masquees_de(archive: zipfile.ZipFile, partie: str, derniere: int) -> set[int]:
    masquees: set[int] = set()
    rang, reste = 0, b""
    with archive.open(partie) as flux:
        while bloc := flux.read(_BLOC_LIGNES):
            donnees = reste + bloc
            fin = 0
            for balise in _BALISE_LIGNE.finditer(donnees):
                fin = balise.end()
                numero = _RANG_LIGNE.search(balise.group(0))
                rang = int(numero.group(1)) if numero else rang + 1
                if rang > derniere:
                    return masquees
                if _LIGNE_MASQUEE.search(balise.group(0)):
                    masquees.add(rang)
            debut_balise = donnees.rfind(b"<", fin)    # une balise coupée en fin de bloc
            reste = donnees[debut_balise:] if debut_balise != -1 else b""
    return masquees


def _mots_entete(texte: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", _sans_accents(texte)))


def _motifs_entete(mots: str) -> re.Pattern:
    termes = [mot + (r"\b" if len(mot.rsplit(" ", 1)[-1]) <= 2 else "")
              for mot in mots.split("|")]
    return re.compile(r"\b(?:" + "|".join(termes) + ")")


_CANDIDATS = {nom: _motifs_entete(mots) for nom, mots in _NOMS_COLONNES.items()}
_PRIX_EXCLU = _motifs_entete("total|tot|montant|ttc|page|classe|code|masse")
_EXCLUSIONS = {"prix": _PRIX_EXCLU}


def _colonnes_candidates(cellules: dict, motifs: dict, exclusions: dict) -> dict:
    """Une colonne par catégorie de `motifs`, dans leur ordre ; une catégorie
    dont l'en-tête matche `exclusions` n'est jamais retenue."""
    entetes = {colonne: _mots_entete(texte) for colonne, texte in cellules.items()}
    candidats = {}
    for categorie, motif in motifs.items():
        exclu = exclusions.get(categorie)
        colonne = min(
            (col for col, texte in entetes.items() if motif.search(texte)
             and (exclu is None or not exclu.search(texte))),
            key=lambda col: motif.fullmatch(entetes[col]) is None,
            default=None,
        )
        candidats[categorie] = colonne
        entetes.pop(colonne, None)
    return candidats


def _apercu_feuille(onglet: str | None, feuille: _Feuille, limite: int,
                    motifs: dict, exclusions: dict) -> dict:
    from openpyxl.utils import get_column_letter

    entetes, candidats, probable = {}, dict.fromkeys(motifs), None
    apercu = []
    for numero, ligne in enumerate(feuille.lignes, 1):
        if numero > 30 and len(apercu) >= limite:
            break
        cellules = {get_column_letter(col): texte for col, valeur in enumerate(ligne, 1)
                    if (texte := _texte(valeur))}
        if cellules and len(apercu) < limite:
            apercu.append({"ligne": numero, "cellules": cellules})
        if cellules and probable is None and numero <= 30:
            colonnes = _colonnes_candidates(cellules, motifs, exclusions)
            if sum(col is not None for col in colonnes.values()) >= 2:
                entetes, candidats, probable = cellules, colonnes, numero
    return {"onglet": onglet, "lignes": len(feuille.lignes), "colonnes": feuille.colonnes,
            "ligne_entete_probable": probable, "colonnes_candidates": candidats,
            "entetes": entetes, "apercu": apercu}


def apercu(dossier: Path, fichier: Path, lignes: int) -> dict:
    source = _fichier(fichier, dossier)
    feuilles = _lire_feuilles(source)
    try:
        empreinte = _empreinte(source)
    except OSError as erreur:
        diagnostic = diagnostic_chemin_trop_long(erreur)
        raise espace.Erreur(diagnostic or f"Fichier de prix illisible : {source.name}.") from None
    correspondance = None
    nom = str(fichier)
    if source.is_relative_to(dossier):
        nom = source.relative_to(dossier).as_posix()
        chemin = _correspondance(dossier, source)
        if chemin.is_file():
            correspondance = _lire_correspondance(chemin)
    return {"ok": True, "fichier": nom, "format": source.suffix.lower()[1:],
            "empreinte": empreinte, "correspondance_enregistree": correspondance,
            "feuilles": [_apercu_feuille(onglet, feuille, lignes, _CANDIDATS, _EXCLUSIONS)
                         for onglet, feuille in feuilles.items()]}


@dataclass
class _Choix:
    onglet: str | None
    feuille: _Feuille
    ligne_entete: int
    colonnes: dict[str, int]
    nature: str
    unite: str
    quantite: float


def _nature(valeur) -> str:
    if valeur not in _NATURES:
        raise espace.Erreur(f"Nature inconnue : {valeur} (attendu : {', '.join(_NATURES)}).")
    return valeur


def _valider_colonnes(valeurs, onglet: str | None, largeur: int) -> dict[str, int]:
    from openpyxl.utils import column_index_from_string

    if not isinstance(valeurs, dict):
        raise espace.Erreur("Correspondance illisible : indiquez les colonnes de la feuille.")
    colonnes = {}
    for nom in (*_NOMS_COLONNES, "quantite_tarifee"):
        valeur = valeurs.get(nom)
        if valeur is None:
            if nom in ("designation", "prix"):
                libelle = "désignation" if nom == "designation" else "prix"
                raise espace.Erreur(f"Correspondance illisible : indiquez la colonne de {libelle}.")
            continue
        indice = 0
        if isinstance(valeur, str) and re.fullmatch(r"[A-Za-z]{1,3}", valeur):
            indice = column_index_from_string(valeur.upper())
        if not 1 <= indice <= min(largeur, 16384):
            emplacement = "du fichier" if onglet is None else f"de l'onglet {onglet}"
            raise espace.Erreur(f"Colonne {valeur} absente {emplacement}.")
        colonnes[nom] = indice - 1
    return colonnes


def _valider(donnees: dict, fichier: Path) -> tuple[list[_Choix], str | None]:
    if donnees.get("prix_ht") is not True:
        raise espace.Erreur(_PRIX_HT)
    nature = _nature(donnees.get("nature"))
    choix = donnees.get("feuilles")
    if not isinstance(choix, list) or not choix or not all(isinstance(c, dict) for c in choix):
        raise espace.Erreur("Correspondance illisible : indiquez au moins une feuille.")
    natures = [_nature(c["nature"]) if c.get("nature") is not None else nature for c in choix]
    date_tarif = _date(donnees.get("date_tarif"))
    if date_tarif is None and donnees.get("date_tarif") is not None:
        raise espace.Erreur(f"Date du tarif illisible : {donnees['date_tarif']} "
                            "(attendu AAAA-MM-JJ ou JJ/MM/AAAA).")
    feuilles = _lire_feuilles(fichier)
    onglets = [c.get("onglet") for c in choix]
    for onglet in onglets:
        if (onglet is not None and not isinstance(onglet, str)) or onglet not in feuilles:
            disponibles = ", ".join(nom or "fichier sans onglet" for nom in feuilles)
            raise espace.Erreur(f"Onglet introuvable : {onglet} (onglets : {disponibles}).")
    entetes = [c.get("ligne_entete") for c in choix]
    for onglet, entete in zip(onglets, entetes):
        if type(entete) is not int or not 1 <= entete <= len(feuilles[onglet].lignes):
            emplacement = "du fichier" if onglet is None else f"de l'onglet {onglet}"
            raise espace.Erreur(f"Ligne d'en-tête {entete} hors {emplacement}.")
    colonnes = [_valider_colonnes(c.get("colonnes"), onglet, feuilles[onglet].colonnes)
                for c, onglet in zip(choix, onglets)]
    for onglet, entete, cols in zip(onglets, entetes, colonnes):
        ligne = feuilles[onglet].lignes[entete - 1]
        if cols["prix"] < len(ligne) and "ttc" in _sans_accents(_texte(ligne[cols["prix"]])):
            raise espace.Erreur(_PRIX_HT)
    unites = [_texte(c.get("unite")) for c in choix]
    for unite, cols in zip(unites, colonnes):
        if "unite" not in cols and not unite:
            raise espace.Erreur("Unité manquante : indiquez la colonne de l'unité "
                                "ou l'unité commune du tarif.")
    quantites = []
    for c in choix:
        brut = c.get("quantite_tarifee", 1)
        quantite = _lire_nombre(brut) if type(brut) in (int, float) else None
        if quantite is None or quantite <= 0:
            raise espace.Erreur("Quantité tarifée illisible : indiquez un nombre supérieur à zéro.")
        quantites.append(quantite)
    return [
        _Choix(onglet, feuilles[onglet], entete, cols, n, unite, quantite)
        for onglet, entete, cols, n, unite, quantite
        in zip(onglets, entetes, colonnes, natures, unites, quantites)
    ], date_tarif


def _reference(texte: str) -> str:
    return re.sub(r"[\s./-]+", "", texte.casefold())


def _prix_ligne(cellules: dict, choix: _Choix, fournisseur: str | None,
                date_defaut: tuple[str, str]) -> dict | str:
    prix = cellules["prix"]
    if not _texte(prix):
        return "sans prix"
    designation = _texte(cellules["designation"])
    if not designation:
        return "sans désignation"
    montant = lire_montant(prix)
    if montant is None:
        return f"prix non numérique : « {_texte(prix)} »"
    if montant <= 0:
        return "prix nul ou négatif"
    unite_origine = _texte(cellules.get("unite")) or choix.unite
    normalisee = normaliser_unite(unite_origine)
    if normalisee is None:
        return f"unité inconnue : « {unite_origine} »"
    unite, quantite = normalisee
    quantite_cellule = cellules.get("quantite_tarifee")
    multiplicateur = _lire_nombre(quantite_cellule) if _texte(quantite_cellule) else 1
    if multiplicateur is None or multiplicateur <= 0:
        return _QUANTITE_ILLISIBLE
    quantite *= choix.quantite * multiplicateur
    if not math.isfinite(quantite) or quantite <= 0 or not math.isfinite(montant / quantite):
        return _QUANTITE_ILLISIBLE
    lot = (_LOT_DE.search(_sans_accents(designation))
           if unite in _UNITES_LOT and quantite == 1 else None)
    taille = int(lot[1] or lot[2]) if lot is not None else 0
    if taille >= 2:
        # « lot de 50 » tarifé pour un lot : prix à la pièce, cellule d'origine gardée.
        unite, quantite = "u", float(taille)
    reference = _texte(cellules.get("reference"))
    date_colonne = _date(cellules.get("date"))
    date_tarif, origine = (date_colonne, "colonne") if date_colonne else date_defaut
    return {
        "designation": designation, "reference": reference or None,
        "reference_norm": _reference(reference),
        "fournisseur": _texte(cellules.get("fournisseur")) or fournisseur,
        "famille": _texte(cellules.get("famille")) or None,
        "unite": unite, "unite_origine": unite_origine, "quantite_tarifee": quantite,
        "prix_ht": montant, "prix_unitaire_ht": round(montant / quantite, 4),
        "nature": choix.nature, "date_tarif": date_tarif, "origine_date": origine,
    }


def citer_ligne(onglet: str | None, ligne: int) -> str:
    return f"{onglet}, ligne {ligne}" if onglet is not None else f"ligne {ligne}"


def _lignes_prix(choix: list[_Choix], fournisseur: str | None,
                 date_defaut: tuple[str, str]) -> tuple[list[dict], dict]:
    prix = []
    motifs: Counter[str] = Counter()
    exemples = []
    echantillon = 0
    refus = []
    for c in choix:
        for numero in range(c.ligne_entete, len(c.feuille.lignes)):
            ligne = c.feuille.lignes[numero]
            cellules = {nom: ligne[i] if i < len(ligne) else None for nom, i in c.colonnes.items()}
            if not any(_texte(valeur) for valeur in cellules.values()):
                continue
            resultat = _prix_ligne(cellules, c, fournisseur, date_defaut)
            if isinstance(resultat, dict):
                prix.append({"onglet": c.onglet, "ligne": numero + 1, **resultat})
            else:
                motifs[resultat.partition(" : «")[0]] += 1
                if resultat != "sans prix" and len(exemples) < 20:
                    exemples.append({"onglet": c.onglet, "ligne": numero + 1, "motif": resultat})
            if echantillon < 20 and _texte(cellules["prix"]):
                echantillon += 1
                if isinstance(resultat, str):
                    refus.append(f"{citer_ligne(c.onglet, numero + 1)} : {resultat}")
    if not prix or len(refus) * 5 > echantillon:
        message = (f"La correspondance ne tient pas : {len(refus)} lignes refusées sur "
                   f"les {echantillon} premières qui portent un prix.")
        raise espace.Erreur("\n".join([message, *refus[:5]]))
    return prix, {"total": sum(motifs.values()), "motifs": dict(motifs), "exemples": exemples}


_SCHEMA = (
    """CREATE TABLE sources (
        id INTEGER PRIMARY KEY, fichier TEXT UNIQUE NOT NULL, empreinte TEXT,
        taille INTEGER, mtime_ns INTEGER, importe_le TEXT, nature TEXT,
        fournisseur TEXT, correspondance TEXT, prix INTEGER, ignorees INTEGER)""",
    """CREATE TABLE prix (
        id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL, onglet TEXT, ligne INTEGER,
        designation TEXT, reference TEXT, reference_norm TEXT, fournisseur TEXT,
        famille TEXT, unite TEXT, unite_origine TEXT, quantite_tarifee REAL,
        prix_ht REAL, prix_unitaire_ht REAL, nature TEXT, date_tarif TEXT, origine_date TEXT)""",
    "CREATE INDEX prix_source ON prix(source_id)",
    "CREATE VIRTUAL TABLE prix_texte USING fts5("
    "designation, reference, famille, formes, tokenize = 'unicode61 remove_diacritics 2')",
    "PRAGMA user_version = 1",
)


@contextmanager
def _connexion(index: Path, *, lecture_seule: bool = False):
    try:
        cible = index.as_uri() + "?mode=ro" if lecture_seule else index
        with closing(sqlite3.connect(cible, uri=lecture_seule)) as connexion:
            connexion.row_factory = sqlite3.Row
            yield connexion
    except sqlite3.Error:
        raise espace.Erreur("Impossible d'utiliser la base des prix.") from None


def _version(connexion) -> int:
    return connexion.execute("PRAGMA user_version").fetchone()[0]


def _initialiser(connexion) -> None:
    # Ces opérations font partie de la transaction en cours.
    connexion.execute("DROP TABLE IF EXISTS prix_texte")
    connexion.execute("DROP TABLE IF EXISTS prix")
    connexion.execute("DROP TABLE IF EXISTS sources")
    for instruction in _SCHEMA:
        connexion.execute(instruction)


def _stocker(connexion, relatif: str, empreinte: str, stat, correspondance: str,
            nature: str, fournisseur: str | None, lignes: list[dict], ignorees: int) -> None:
    connexion.execute(
        """INSERT INTO sources (fichier, empreinte, taille, mtime_ns, importe_le,
                               nature, fournisseur, correspondance, prix, ignorees)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(fichier) DO UPDATE SET
               empreinte=excluded.empreinte, taille=excluded.taille, mtime_ns=excluded.mtime_ns,
               importe_le=excluded.importe_le, nature=excluded.nature,
               fournisseur=excluded.fournisseur, correspondance=excluded.correspondance,
               prix=excluded.prix, ignorees=excluded.ignorees""",
        (relatif, empreinte, stat.st_size, stat.st_mtime_ns,
         datetime.now().isoformat(timespec="seconds"), nature, fournisseur,
         correspondance, len(lignes), ignorees),
    )
    source_id = connexion.execute("SELECT id FROM sources WHERE fichier = ?", (relatif,)).fetchone()[0]
    connexion.execute(
        "DELETE FROM prix_texte WHERE rowid IN (SELECT id FROM prix WHERE source_id = ?)",
        (source_id,),
    )
    connexion.execute("DELETE FROM prix WHERE source_id = ?", (source_id,))
    connexion.executemany(
        """INSERT INTO prix (source_id, onglet, ligne, designation, reference, reference_norm,
                             fournisseur, famille, unite, unite_origine, quantite_tarifee,
                             prix_ht, prix_unitaire_ht, nature, date_tarif, origine_date)
           VALUES (:source_id, :onglet, :ligne, :designation, :reference, :reference_norm,
                   :fournisseur, :famille, :unite, :unite_origine, :quantite_tarifee,
                   :prix_ht, :prix_unitaire_ht, :nature, :date_tarif, :origine_date)""",
        (dict(ligne, source_id=source_id) for ligne in lignes),
    )
    connexion.create_function("formes_indexees", 1, _formes_indexees)
    connexion.execute(
        """INSERT INTO prix_texte (rowid, designation, reference, famille, formes)
           SELECT id, designation, reference, famille,
                  formes_indexees(designation || ' ' || coalesce(reference, '') ||
                                  ' ' || coalesce(famille, ''))
           FROM prix WHERE source_id = ?""",
        (source_id,),
    )


def _creer_dossier(chemin: Path, crees: list[Path]) -> None:
    if chemin.is_dir():
        return
    _creer_dossier(chemin.parent, crees)
    try:
        chemin.mkdir()
    except FileExistsError:
        if not chemin.is_dir():
            raise
    else:
        crees.append(chemin)


@contextmanager
def _publier_correspondance(chemin: Path, contenu: str, dossiers_crees: list[Path]):
    if chemin.is_symlink() or chemin.parent.resolve() != chemin.parent:
        raise espace.Erreur("Impossible d'enregistrer la correspondance de ce fichier.")
    _creer_dossier(chemin.parent, dossiers_crees)
    with tempfile.TemporaryDirectory(dir=chemin.parent, ignore_cleanup_errors=True) as temporaire:
        avant = Path(temporaire) / "avant"
        apres = Path(temporaire) / "apres"
        if chemin.exists():
            shutil.copy2(chemin, avant)
        apres.write_text(contenu + "\n", encoding="utf-8")
        apres.replace(chemin)
        try:
            yield
        except BaseException:
            if avant.exists():
                avant.replace(chemin)
            else:
                chemin.unlink()
            raise


def _copie_identique(dossier: Path, empreinte: str, taille: int) -> Path | None:
    for candidat in _fichiers(dossier):
        with suppress(OSError):
            if candidat.stat().st_size == taille and _empreinte(candidat) == empreinte:
                return candidat
    return None


def _signature(stat) -> tuple[int, int]:
    return stat.st_size, stat.st_mtime_ns


def _verifier_fichier(chemin: Path, stat) -> None:
    if _signature(chemin.stat()) != _signature(stat):
        raise espace.Erreur(f"Le fichier {chemin.name} a changé pendant l'import. Relancez l'import.")


def _enregistrer_import(dossier: Path, source: Path, destination: Path | None, stat,
                        empreinte: str, donnees: dict, lignes: list[dict], ignorees: int,
                        enregistrer_correspondance: bool) -> tuple[str, bool]:
    index = _base(dossier)
    dossiers_crees: list[Path] = []
    copie_creee = None
    base_creee = False
    contenu = json.dumps(donnees, ensure_ascii=False, indent=2)
    try:
        if index.is_symlink() or index.parent.resolve() != index.parent:
            raise espace.Erreur("Impossible d'utiliser la base des prix.")
        if dossier.resolve() != dossier:
            raise espace.Erreur("Impossible d'importer dans ressources/prix/.")
        _creer_dossier(index.parent, dossiers_crees)
        try:
            with index.open("xb"):
                base_creee = True
        except FileExistsError:
            pass
        with _connexion(index) as connexion, connexion:
            connexion.execute("BEGIN IMMEDIATE")
            version = _version(connexion)
            reconstruite = not base_creee and version != 1
            if version != 1:
                _initialiser(connexion)
            _verifier_fichier(source, stat)
            if destination is None:
                destination = _copie_identique(dossier, empreinte, stat.st_size)
                if destination is None:
                    contenu_source = source.read_bytes()
                    _verifier_fichier(source, stat)
                    _creer_dossier(dossier, dossiers_crees)
                    copie_creee = destination = ecritures.ecrire_copie(dossier / source.name, contenu_source)
                    os.utime(destination, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            stat_destination = destination.stat()
            if destination != source and _empreinte(destination) != empreinte:
                raise espace.Erreur(f"Le fichier {destination.name} a changé pendant l'import. "
                                    "Relancez l'import.")
            chemin = _correspondance(dossier, destination)
            if not enregistrer_correspondance and _lire_correspondance(chemin) != donnees:
                raise espace.Erreur("La correspondance a changé pendant l'import. Relancez l'import.")
            relatif = destination.relative_to(dossier).as_posix()
            _stocker(connexion, relatif, empreinte, stat_destination, contenu, donnees["nature"],
                     _texte(donnees.get("fournisseur")) or None, lignes, ignorees)
            if enregistrer_correspondance:
                with _publier_correspondance(chemin, contenu, dossiers_crees):
                    connexion.commit()
            else:
                connexion.commit()
        return relatif, reconstruite
    except BaseException:
        if copie_creee is not None:
            with suppress(OSError):
                copie_creee.unlink()
        if base_creee:
            with suppress(OSError):
                if index.stat().st_size == 0:
                    index.unlink()
        raise
    finally:
        for chemin in reversed(dossiers_crees):
            with suppress(OSError):
                chemin.rmdir()


def importer(dossier: Path, fichier: Path, correspondance: Path | None = None) -> dict:
    source = _fichier(fichier, dossier)
    try:
        stat = source.stat()
        empreinte = _empreinte(source)
        copie = not source.is_relative_to(dossier)
        destination = _copie_identique(dossier, empreinte, stat.st_size) if copie else source
        enregistree = _correspondance(dossier, destination) if destination is not None else None
        chemin = correspondance or enregistree
        if correspondance is None and (chemin is None or not chemin.is_file()):
            raise espace.Erreur(_SANS_CORRESPONDANCE)
        donnees = _lire_correspondance(chemin)
        choix, date_tarif = _valider(donnees, source)
        stat_date = destination.stat() if copie and destination is not None else stat
        date_fichier = datetime.fromtimestamp(stat_date.st_mtime).date().isoformat()
        date_defaut = (date_tarif, "correspondance") if date_tarif else (date_fichier, "date du fichier")
        lignes, ignorees = _lignes_prix(choix, _texte(donnees.get("fournisseur")) or None, date_defaut)
        relatif, reconstruite = _enregistrer_import(
            dossier, source, destination, stat, empreinte, donnees, lignes, ignorees["total"],
            correspondance is not None,
        )
    except OSError as erreur:
        message = diagnostic_chemin_trop_long(erreur) or f"Impossible d'importer {source.name}."
        raise espace.Erreur(message) from None
    plus_ancien = min(lignes, key=lambda ligne: ligne["date_tarif"])
    jour = plus_ancien["date_tarif"]
    resultat = {"ok": True, "fichier": relatif, "copie": copie, "importes": len(lignes),
                "ignorees": ignorees, "date_tarif": jour,
                "origine_date": plus_ancien["origine_date"], "alerte": _alerte(jour)}
    if reconstruite:
        resultat["message"] = _REIMPORTER
    return resultat


def importer_tout(dossier: Path) -> dict:
    resultats, sans_correspondance = [], []
    for fichier in sorted(_fichiers(dossier)):
        relatif = fichier.relative_to(dossier).as_posix()
        if not _correspondance(dossier, fichier).is_file():
            sans_correspondance.append(relatif)
            continue
        try:
            resultats.append(importer(dossier, fichier))
        except espace.Erreur as erreur:
            resultats.append({"fichier": relatif, "ok": False, "erreur": str(erreur)})
    if not resultats:
        raise espace.Erreur("Aucun fichier de prix n'a de correspondance enregistrée.")
    return {"ok": True, "fichiers": resultats, "sans_correspondance": sans_correspondance}


def _etat_source(dossier: Path, source) -> str:
    chemin = dossier / source["fichier"]
    try:
        if (_signature(chemin.stat()) != (source["taille"], source["mtime_ns"])
                and _empreinte(chemin) != source["empreinte"]):
            return "modifié depuis l'import"
    except OSError:
        return "introuvable"
    return "à jour"


def etat(dossier: Path) -> dict:
    index = _base(dossier)
    sources = []
    resultat = {"ok": True, "prix": 0, "sources": sources}
    if index.is_file():
        resultat["base"] = _BASE.as_posix()
        with _connexion(index, lecture_seule=True) as connexion:
            connexion.execute("BEGIN")
            version = _version(connexion)
            if version == 1:
                lignes = connexion.execute(
                    """SELECT s.fichier, s.importe_le, s.nature, s.fournisseur, s.prix, s.ignorees,
                              s.empreinte, s.taille, s.mtime_ns, s.correspondance,
                              p.date_tarif, p.origine_date
                       FROM sources s JOIN prix p ON p.id = (
                           SELECT id FROM prix WHERE source_id = s.id
                           ORDER BY date_tarif, id LIMIT 1
                       ) ORDER BY s.fichier"""
                ).fetchall()
        if version != 1:
            if index.is_symlink() or index.parent.resolve() != index.parent:
                raise espace.Erreur("Impossible d'utiliser la base des prix.")
            with _connexion(index) as connexion, connexion:
                connexion.execute("BEGIN IMMEDIATE")
                if _version(connexion) != 1:
                    _initialiser(connexion)
                    resultat["message"] = _REIMPORTER
            if "message" not in resultat:
                return etat(dossier)
        else:
            for ligne in lignes:
                source = dict(ligne)
                source["etat"] = _etat_source(dossier, source)
                correspondance = json.loads(source.pop("correspondance"))
                source["onglets"] = list(dict.fromkeys(f.get("onglet")
                                                       for f in correspondance["feuilles"]))
                source["alerte"] = _alerte(source["date_tarif"])
                for champ in ("empreinte", "taille", "mtime_ns"):
                    source.pop(champ)
                sources.append(source)
            resultat["prix"] = sum(source["prix"] for source in sources)
    connus = {source["fichier"] for source in sources}
    nouveaux = {f.relative_to(dossier).as_posix() for f in _fichiers(dossier)
                if os.access(f, os.R_OK)}
    resultat["a_importer"] = sorted(nouveaux - connus)
    return resultat


_FILTRES = """
    WHERE (? IS NULL OR p.unite = ?)
      AND (? IS NULL OR instr(p.reference_norm, ?) = 1)
      AND (? IS NULL OR instr(sans_accents(coalesce(p.fournisseur, '')), ?) > 0)
      AND (? IS NULL OR p.nature = ?)
"""
_CHAMPS_RESULTAT = """
    p.designation, p.reference, p.fournisseur, p.famille, p.unite, p.unite_origine,
    p.quantite_tarifee, p.prix_ht, p.prix_unitaire_ht, p.nature, p.date_tarif, p.origine_date,
    p.onglet, p.ligne, s.fichier, s.taille, s.mtime_ns,
"""


def _source_modifiee(chemin: Path, taille: int, mtime_ns: int) -> bool:
    try:
        return _signature(chemin.stat()) != (taille, mtime_ns)
    except OSError:
        return True


def chercher(dossier: Path, texte: str, *, unite: str | None, reference: str | None,
             fournisseur: str | None, nature: str | None, limite: int) -> dict:
    ref = _reference(reference or "") or None
    if not texte.strip() and ref is None:
        raise espace.Erreur("Indiquez un texte à chercher ou une référence.")
    if unite is not None:
        normalisee = normaliser_unite(unite)
        if normalisee is None:
            raise espace.Erreur(f"Unité inconnue : {unite}.")
        unite = normalisee[0]
    if nature is not None:
        _nature(nature)
    index = _base(dossier)
    if not index.is_file():
        raise espace.Erreur(_BASE_VIDE)
    match = _requete_prix(texte)
    vendeur = _sans_accents(fournisseur) if fournisseur else None
    filtres = (unite, unite, ref, ref, vendeur, vendeur, nature, nature)
    with _connexion(index, lecture_seule=True) as connexion:
        connexion.execute("BEGIN")
        if _version(connexion) != 1:
            raise espace.Erreur(f"{_BASE_VIDE} {_REIMPORTER}")
        if not connexion.execute("SELECT 1 FROM prix LIMIT 1").fetchone():
            raise espace.Erreur(_BASE_VIDE)
        connexion.create_function("sans_accents", 1, _sans_accents)
        if match:
            lignes = connexion.execute(
                "SELECT " + _CHAMPS_RESULTAT + """bm25(prix_texte) AS score
                FROM prix_texte JOIN prix p ON p.id = prix_texte.rowid
                JOIN sources s ON s.id = p.source_id
                """ + _FILTRES + " AND prix_texte MATCH ? ORDER BY score, p.id LIMIT ?",
                (*filtres, match, limite),
            ).fetchall()
        elif ref is not None:
            lignes = connexion.execute(
                "SELECT " + _CHAMPS_RESULTAT + """0.0 AS score
                FROM prix p JOIN sources s ON s.id = p.source_id
                """ + _FILTRES + " ORDER BY p.id LIMIT ?",
                (*filtres, limite),
            ).fetchall()
        else:
            lignes = []
    resultats, modifications = [], {}
    for ligne in lignes:
        resultat = dict(ligne)
        fichier = resultat.pop("fichier")
        taille, mtime_ns = resultat.pop("taille"), resultat.pop("mtime_ns")
        if fichier not in modifications:
            modifications[fichier] = _source_modifiee(dossier / fichier, taille, mtime_ns)
        resultat["source"] = {"fichier": fichier, "onglet": resultat.pop("onglet"),
                              "ligne": resultat.pop("ligne")}
        resultat["source_modifiee"] = modifications[fichier]
        resultat["alerte"] = _alerte(resultat["date_tarif"])
        resultats.append(resultat)
    return {"ok": True, "resultats": resultats}
