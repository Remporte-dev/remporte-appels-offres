"""Dossier des pièces à remettre pour le marché ou pour un lot retenu."""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

from remporte import espace, lots
from remporte.chemins import diagnostic_chemin_trop_long


def chemin_dossier_lot(dossier: Path, lot: str | None = None) -> Path:
    """Détermine le dossier de remise avant toute écriture."""
    return destination_lot(dossier, lot)[0]


def destination_lot(dossier: Path, lot: str | None = None) -> tuple[Path, str | None]:
    """Donne aussi l'identifiant du lot quand la remise lui est propre."""
    dossier = Path(dossier).resolve()
    tri = lots.lire(dossier)
    choix = tri["choix"] if tri else None
    retenus = choix["retenus"] if choix else []
    if lot is not None and lot not in retenus:
        raise espace.Erreur(f"Le lot {lot} n'a pas été retenu.")

    reponse = dossier / "reponse"
    if reponse.is_symlink() or (reponse.exists() and not reponse.is_dir()):
        raise espace.Erreur("Le dossier de remise est inaccessible.")
    if tri is None or tri["allotissement"] != "lots":
        return reponse, None
    if not retenus:
        raise espace.Erreur("Choisissez d'abord les lots auxquels vous souhaitez répondre.")
    if lot is None:
        if len(retenus) > 1:
            raise espace.Erreur(f"Choisissez le lot avec --lot parmi : {', '.join(retenus)}.")
        lot = retenus[0]

    prefixe = f"Lot {lot} - "
    prefixe_normalise = _normaliser_nom(prefixe)
    prefixes = [_normaliser_nom(f"Lot {entree['id']} - ") for entree in tri["lots"]]
    prefixes_plus_longs = tuple(p for p in prefixes if len(p) > len(prefixe_normalise))
    existants = []
    if reponse.is_dir():
        for chemin in reponse.iterdir():
            nom = _normaliser_nom(chemin.name)
            if (nom.startswith(prefixe_normalise) and not nom.startswith(prefixes_plus_longs)
                    and chemin.is_dir()):
                existants.append(chemin)
    if len(existants) > 1:
        raise espace.Erreur(f"Plusieurs dossiers de remise existent pour le Lot {lot}.")
    if existants:
        cible = existants[0]
    else:
        intitule = next(entree["intitule"] for entree in tri["lots"] if entree["id"] == lot)
        if len(intitule) > 60:
            coupe = intitule[:60]
            intitule = coupe.rsplit(" ", 1)[0] if " " in coupe else coupe
        intitule = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f]', "-", intitule).strip(" .")
        cible = reponse / (prefixe + (intitule or "-"))
        if _normaliser_nom(cible.name).startswith(prefixes_plus_longs):
            raise espace.Erreur(f"Le nom du dossier de remise du lot {lot} correspond "
                                "aussi à un autre lot.")
    if cible.is_symlink() or (cible.exists() and not cible.is_dir()):
        raise espace.Erreur(f"Le dossier de remise du lot {lot} est inaccessible.")
    return cible, lot


def _normaliser_nom(nom: str) -> str:
    return unicodedata.normalize("NFC", nom).casefold()


_OCTETS_PAR_MO = 1024 * 1024
_PARASITES = (
    (re.compile(r"~\$.*"), "verrou_office", "verrou d'Office oublié (fichier ouvert dans "
                                            "Word, Excel ou PowerPoint)"),
    (re.compile(r"\.~lock\..*#"), "verrou_office", "verrou de LibreOffice oublié"),
    (re.compile(r"\.DS_Store|\._.*", re.I), "fichier_parasite", "fichier de macOS"),
    (re.compile(r"thumbs\.db|desktop\.ini", re.I), "fichier_parasite", "fichier de Windows"),
    (re.compile(r".*\.tmp", re.I), "fichier_parasite", "fichier temporaire"),
)


def _taille_mo(texte: str | None, option: str) -> int | None:
    """Une limite en mégaoctets (1 Mo = 1 048 576 octets), nombre décimal positif."""
    if texte is None:
        return None
    if not re.fullmatch(r"\d+(?:[.,]\d+)?", texte.strip()) or float(
            texte.strip().replace(",", ".")) <= 0:
        raise espace.Erreur(f"{option} invalide : {texte} (attendu : un nombre de Mo "
                            "supérieur à 0, par exemple 5 ou 2,5).")
    return int(float(texte.strip().replace(",", ".")) * _OCTETS_PAR_MO)


def _formats(texte: str | None) -> set[str] | None:
    if texte is None:
        return None
    formats = {f.strip().lstrip(".").lower() for f in texte.split(",") if f.strip()}
    if not formats or not all(re.fullmatch(r"[a-z0-9]+", f) for f in formats):
        raise espace.Erreur(f"--formats invalide : {texte} (attendu : des extensions séparées "
                            "par des virgules, par exemple pdf,docx,xlsx).")
    return formats


def _pieces(noms: list[str] | None) -> list[str]:
    """Noms exacts des pièces exigées, relatifs au dossier de remise."""
    pieces = []
    for nom in noms or []:
        parties = nom.replace("\\", "/").split("/")
        if not nom.strip() or nom.startswith(("/", "\\")) or ".." in parties or "" in parties:
            raise espace.Erreur(f"--piece invalide : {nom!r} (attendu : le nom exact du "
                                "fichier, relatif au dossier de remise).")
        pieces.append("/".join(parties))
    return pieces


def _parcourir(racine: Path) -> tuple[list[tuple[str, int]], list[dict], list[dict]]:
    """Fichiers réguliers du dossier (nom relatif, taille), fichiers parasites et liens
    symboliques. Aucun lien n'est suivi et aucun fichier n'est ouvert."""
    fichiers, parasites, liens = [], [], []
    for dossier, sous_dossiers, noms in os.walk(racine):
        courant = Path(dossier)
        retenus = []
        for nom in sorted(sous_dossiers):
            chemin = courant / nom
            relatif = chemin.relative_to(racine).as_posix()
            if chemin.is_symlink():
                liens.append({"nom": relatif})
            elif nom == "__MACOSX":
                parasites.append({"nom": relatif + "/", "code": "fichier_parasite",
                                  "motif": "dossier de macOS"})
            else:
                retenus.append(nom)
        sous_dossiers[:] = retenus
        for nom in sorted(noms):
            chemin = courant / nom
            relatif = chemin.relative_to(racine).as_posix()
            motif = next(((code, texte) for modele, code, texte in _PARASITES
                          if modele.fullmatch(nom)), None)
            if motif:
                parasites.append({"nom": relatif, "code": motif[0], "motif": motif[1]})
            elif chemin.is_symlink():
                liens.append({"nom": relatif})
            else:
                try:
                    fichiers.append((relatif, chemin.lstat().st_size))
                except OSError:
                    parasites.append({"nom": relatif, "code": "fichier_illisible",
                                      "motif": "taille illisible"})
    return fichiers, parasites, liens


def controler(dossier: Path, lot: str | None = None, *, taille_max: str | None = None,
              taille_totale_max: str | None = None, formats: str | None = None,
              pieces: list[str] | None = None) -> dict:
    """Contrôle mécanique du dossier de remise avant le dépôt : présence des pièces
    exigées (par leur nom exact), taille de chaque fichier et du total, formats admis
    (par l'extension), fichiers parasites. Aucune pièce n'est ouverte, rien n'est
    modifié. Les limites et les pièces exigées viennent de l'agent, qui les lit dans
    le règlement de consultation et son analyse."""
    limite_fichier = _taille_mo(taille_max, "--taille-max")
    limite_totale = _taille_mo(taille_totale_max, "--taille-totale-max")
    admis = _formats(formats)
    exigees = _pieces(pieces)
    racine = chemin_dossier_lot(dossier, lot)
    if not racine.is_dir():
        raise espace.Erreur("Le dossier de remise n'existe pas : créez-le avec "
                            "`remporte livraison dossier`.")
    fichiers, parasites, liens = _parcourir(racine)
    constats: list[dict] = []

    def constat(niveau: str, code: str, fichier: str | None, message: str) -> None:
        constats.append({"niveau": niveau, "code": code, "fichier": fichier,
                         "message": message})

    presents = {nom for nom, _ in fichiers}
    for nom in exigees:
        if nom not in presents:
            constat("bloquant", "piece_absente", nom, f"Pièce exigée absente : {nom}.")
    if exigees:
        for nom, _ in fichiers:
            if nom not in exigees:
                constat("alerte", "fichier_inattendu", nom,
                        f"Fichier présent, non attendu : {nom}.")
    for nom, taille in fichiers:
        if admis is not None:
            extension = nom.rsplit(".", 1)[1].lower() if "." in nom.rsplit("/", 1)[-1] else ""
            if extension not in admis:
                constat("bloquant", "format_non_admis", nom,
                        f"Format non admis : {nom} "
                        f"({'sans extension' if not extension else '.' + extension}).")
        if limite_fichier is not None and taille > limite_fichier:
            constat("bloquant", "fichier_trop_gros", nom,
                    f"Fichier trop gros : {nom} ({_mo(taille)} pour {_mo(limite_fichier)} "
                    "au plus).")
    total = sum(taille for _, taille in fichiers)
    if limite_totale is not None and total > limite_totale:
        constat("bloquant", "total_trop_gros", None,
                f"Dossier trop gros : {_mo(total)} pour {_mo(limite_totale)} au plus.")
    for parasite in parasites:
        constat("alerte", parasite["code"], parasite["nom"],
                f"{parasite['motif'][0].upper()}{parasite['motif'][1:]} : {parasite['nom']} "
                "(écarté du contrôle, non supprimé).")
    for lien in liens:
        constat("alerte", "lien_symbolique", lien["nom"],
                f"Lien symbolique non suivi : {lien['nom']}.")
    bloquants = sum(c["niveau"] == "bloquant" for c in constats)
    resultat = {
        "ok": not bloquants, "dossier": str(racine), "fichiers": [
            {"nom": nom, "taille_octets": taille} for nom, taille in fichiers],
        "total_octets": total, "parasites": parasites, "liens_symboliques": liens,
        "constats": constats,
    }
    if bloquants:
        resultat["erreur"] = (f"Le dossier de remise a {bloquants} point"
                              + ("s bloquants." if bloquants > 1 else " bloquant."))
    return resultat


def _mo(octets: int) -> str:
    """`2,5 Mo` : un chiffre après la virgule, arrondi vers le haut."""
    dixiemes = -(-octets * 10 // _OCTETS_PAR_MO)
    return f"{dixiemes // 10},{dixiemes % 10} Mo".replace(",0 Mo", " Mo")


def dossier_lot(dossier: Path, lot: str | None = None) -> Path:
    """Crée le dossier des pièces à remettre et rend son chemin absolu."""
    try:
        cible = chemin_dossier_lot(dossier, lot)
        cible.mkdir(parents=True, exist_ok=True)
    except OSError as erreur:
        message = diagnostic_chemin_trop_long(erreur) or "Le dossier de remise est inaccessible."
        raise espace.Erreur(message) from erreur
    return cible
