"""Chiffrage d'un lot : relevé des postes du bordereau, contrôle des prix.

Le bordereau est de forme libre. L'agent propose une correspondance (onglet,
ligne d'en-tête, colonnes) que le CLI vérifie ; les postes sont ensuite relevés
dans `chiffrage/lot-<ID>/postes.json`. L'agent écrit ensuite ses choix de prix
(choix.json, arbitrages-prix.json, prix-corriges.json) : `controler` les
contrôle, relit la base des prix en lecture seule, calcule chaque ligne et le
total dans `controles.json`. Les fichiers écrits par l'agent ne sont jamais
touchés. `classeur` refait ce contrôle puis produit `chiffrage.xlsx` (le prix
y reste en formules, les chiffres de référence sont ceux de `controles.json`) et
`questions-acheteur.md`. `verifier` relit ce contrôle et compare à lui la copie
remplie de la pièce de l'acheteur, sans rien écrire.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import warnings
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from itertools import count
from pathlib import Path

from remporte import conversion, ecritures, espace, livraison, lots, prix, recherche, travail
from remporte.chemins import diagnostic_chemin_trop_long

TYPES = ("DPGF", "DQE", "BPU")
_COLONNES = ("numero", "designation", "unite", "quantite", "prix_unitaire", "montant",
             "prix_impose")
_OBLIGATOIRES = {"DPGF": ("designation", "prix_unitaire", "quantite"),
                 "DQE": ("designation", "prix_unitaire", "quantite"),
                 "BPU": ("designation", "prix_unitaire")}
_MOTS_ENTETES = {
    "prix_unitaire": "pu|p u|prix unitaire|prix u|prix",
    "montant": "montant|total|tot|prix total|prix tot|montant ht",
    "prix_impose": "impose|prix impose|pu impose",
    "numero": "n|no|num|numero|art|article|repere|poste|code",
    "designation": "designation|libelle|description|intitule|ouvrage|nature",
    "unite": "u|unite|unit",
    "quantite": "q|qte|quantite|qt",
}
_CANDIDATS = {nom: prix._motifs_entete(mots) for nom, mots in _MOTS_ENTETES.items()}
_EXCLUSIONS = {"prix_unitaire": prix._motifs_entete("total|tot|montant|ttc|impose"),
               "montant": prix._motifs_entete("ttc")}
_TOTAUX = ("total", "sous total", "sous-total", "montant total", "report", "tva",
           "montant tva", "total ttc", "net a payer")
_POUR_MEMOIRE = frozenset({"pm", "p.m.", "p m", "pour memoire"})
_POUR_MEMOIRE_DANS = ("quantite", "prix_unitaire", "unite")
_LIGNES_APERCU = 15
_TROP_GRAND = "Bordereau trop grand (plus de 2 000 000 de cellules)."
_MESSAGE_APERCU = ("Proposez la correspondance du bordereau (onglet, ligne d'en-tête, "
                   "colonnes), puis relancez avec --correspondance.")
_CHOISIR_LOTS = ("Choisissez d'abord les lots auxquels vous souhaitez répondre "
                 "(`remporte lots choisir`).")
_SANS_POSTE = ("Aucun poste relevé : vérifiez la ligne d'en-tête et les colonnes "
               "de la correspondance.")
_CHAMPS_POSTE = ("numero", "onglet", "ligne", "chapitre", "designation", "unite",
                 "unite_normalisee", "quantite", "pour_memoire", "prix_impose", "forfaitaire")


@dataclass
class _Feuillet:
    onglet: str
    lignes: list
    ligne_entete: int
    derniere_ligne: int
    colonnes: dict[str, int]
    forfaitaire: bool = False


def _json(donnees) -> bytes:
    texte = json.dumps(donnees, ensure_ascii=False, indent=2, allow_nan=False)
    return (texte + "\n").encode("utf-8")


def _controler_lot(dossier: Path, lot: str | None) -> None:
    """Le lot est obligatoire et doit faire partie des lots retenus."""
    if not lot:
        try:
            tri = lots.lire(dossier)
        except espace.Erreur:
            tri = None
        retenus = (tri or {}).get("choix") or {}
        liste = f" (lots retenus : {', '.join(retenus['retenus'])})" if retenus else ""
        raise espace.Erreur(f"Indiquez le lot avec --lot{liste}.")
    tri = lots.lire(dossier)
    retenus = (tri["choix"] if tri else None) or {}
    if not retenus:
        raise espace.Erreur(_CHOISIR_LOTS)
    if lot not in retenus["retenus"]:
        raise espace.Erreur(f"Le lot {lot} n'a pas été retenu.")


def dossier_lot(dossier: Path, lot: str) -> Path:
    """`chiffrage/lot-<ID>/` du dossier de réponse, refusé si lui, `chiffrage/`
    ou `postes.json` est un lien symbolique ou d'un autre type que prévu."""
    chiffrage = dossier / "chiffrage"
    cible = chiffrage / f"lot-{lot}"
    fichier = cible / "postes.json"
    if (any(p.is_symlink() or (p.exists() and not p.is_dir()) for p in (chiffrage, cible))
            or fichier.is_symlink() or (fichier.exists() and not fichier.is_file())):
        raise espace.Erreur(f"Le dossier de chiffrage du lot {lot} est inaccessible.")
    return cible


def _bordereau(dossier: Path, fichier: str, lot: str) -> tuple[Path, str]:
    """Chemin résolu du bordereau et son nom relatif au dossier de réponse."""
    chemin = Path(fichier)
    try:
        source = chemin.resolve()
    except (OSError, RuntimeError):
        source = None
    if source is None or not source.is_file():
        raise espace.Erreur(f"Fichier introuvable : {fichier}.")
    racine = dossier.resolve()
    if not any(source.is_relative_to(racine / partie) for partie in ("dce", "reponse")):
        raise espace.Erreur("Le bordereau doit être une pièce du dossier de réponse "
                            "(dce/ ou reponse/).")
    extension = source.suffix.lower()
    if extension == ".xls":
        if conversion._trouver_soffice() is None:
            remise = livraison.chemin_dossier_lot(dossier, lot).relative_to(racine).as_posix()
            raise espace.Erreur(
                f"Le bordereau « {fichier} » est au format Excel 97-2003 et LibreOffice "
                "n'est pas installé : une conversion par remporte perdrait les formules de "
                "l'acheteur. Demandez à l'utilisateur de l'ouvrir dans Excel et de "
                "l'enregistrer au format .xlsx (Fichier, Enregistrer sous, Classeur Excel) "
                f"dans {remise}, puis relevez les postes dans cette copie.")
        raise espace.Erreur(f"Convertissez d'abord le bordereau : `remporte convertir "
                            f"\"{fichier}\" --lot {lot}`, puis relevez les postes dans la "
                            "copie .xlsx.")
    if extension not in (".xlsx", ".xlsm"):
        raise espace.Erreur(f"Format non pris en charge pour un bordereau : {extension} "
                            "(attendu : .xlsx).")
    if _copie_convertie(source):
        raise espace.Erreur(
            f"« {fichier} » est une copie convertie sans LibreOffice : les formules de "
            "l'acheteur y sont perdues. Demandez à l'utilisateur d'ouvrir le .xls "
            "d'origine dans Excel et de l'enregistrer au format .xlsx, puis relevez les "
            "postes dans cette copie.")
    return source, source.relative_to(racine).as_posix()


def _copie_convertie(source: Path) -> bool:
    """Vrai pour un classeur marqué par la conversion simplifiée d'un `.xls` : sa
    propriété de document `description` dit les formules de l'acheteur perdues."""
    from openpyxl import load_workbook

    try:
        with warnings.catch_warnings(), source.open("rb") as fichier:
            warnings.simplefilter("ignore", UserWarning)
            with closing(load_workbook(fichier, read_only=True)) as classeur:
                description = classeur.properties.description
    except Exception:  # noqa: BLE001 — un classeur illisible est refusé par sa lecture
        return False
    return (isinstance(description, str)
            and description.startswith(conversion._COPIE_SANS_LIBREOFFICE))


def _lire(source: Path) -> dict:
    return prix._lire_feuilles(source, libelle="Bordereau", trop_grand=_TROP_GRAND)


def _correspondance_enregistree(cible: Path, bordereau: str) -> dict | None:
    """Correspondance de `postes.json` quand il vise ce même bordereau."""
    chemin = cible / "postes.json"
    if not chemin.exists():
        return None
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise espace.Erreur("postes.json illisible : relevez à nouveau les postes "
                            "avec --correspondance.") from None
    if not isinstance(donnees, dict) or donnees.get("bordereau") != bordereau:
        return None
    correspondance = donnees.get("correspondance")
    if not isinstance(correspondance, dict):
        raise espace.Erreur("Correspondance illisible : une correspondance est attendue.")
    return correspondance


def _colonnes(valeurs, onglet: str, largeur: int, type_: str,
              forfaitaire: bool = False) -> dict[str, int]:
    """Rang (base 0) de chaque colonne désignée, après les refus d'absence et de
    colonne obligatoire. Une feuille forfaitaire n'a pas de colonne des quantités."""
    from openpyxl.utils import column_index_from_string

    if not isinstance(valeurs, dict):
        raise espace.Erreur("Correspondance illisible : indiquez les colonnes de la feuille.")
    colonnes = {}
    for nom in _COLONNES:
        lettre = valeurs.get(nom)
        if lettre is None:
            continue
        indice = 0
        if isinstance(lettre, str) and re.fullmatch(r"[A-Za-z]{1,3}", lettre):
            indice = column_index_from_string(lettre.upper())
        if not 1 <= indice <= min(largeur, 16384):
            raise espace.Erreur(f"Colonne {lettre} absente de l'onglet {onglet}.")
        colonnes[nom] = indice - 1
    if forfaitaire and "quantite" in colonnes:
        raise espace.Erreur(f"Feuille forfaitaire : ne désignez pas de colonne des quantités "
                            f"(onglet {onglet}).")
    for nom in _OBLIGATOIRES[type_]:
        if nom not in colonnes and not (forfaitaire and nom == "quantite"):
            raise espace.Erreur(f"Colonne obligatoire manquante : {nom}.")
    return colonnes


def _valider(donnees, feuilles: dict) -> tuple[str, list[_Feuillet]]:
    """Le premier refus, dans l'ordre : type, feuilles, onglet, lignes, colonnes,
    doublons de colonne. Rend le type et les feuillets à relever."""
    if not isinstance(donnees, dict):
        raise espace.Erreur("Correspondance illisible : une correspondance est attendue.")
    type_ = donnees.get("type")
    if type_ not in TYPES:
        raise espace.Erreur(f"Type de bordereau inconnu : {type_} (attendu : DPGF, DQE, BPU).")
    declarees = donnees.get("feuilles")
    if (not isinstance(declarees, list) or not declarees
            or not all(isinstance(f, dict) for f in declarees)):
        raise espace.Erreur("Correspondance illisible : indiquez au moins une feuille.")
    onglets = [f.get("onglet") for f in declarees]
    for onglet in onglets:
        if not isinstance(onglet, str) or onglet not in feuilles:
            raise espace.Erreur(f"Onglet introuvable : {onglet} (onglets : {', '.join(feuilles)}).")
    for f, onglet in zip(declarees, onglets):
        entete = f.get("ligne_entete")
        if type(entete) is not int or not 1 <= entete <= len(feuilles[onglet].lignes):
            raise espace.Erreur(f"Ligne d'en-tête {entete} hors de l'onglet {onglet}.")
    for f, onglet in zip(declarees, onglets):
        derniere = f.get("derniere_ligne")
        if derniere is not None and (
                type(derniere) is not int or derniere <= f["ligne_entete"]):
            raise espace.Erreur(f"Dernière ligne {derniere} invalide dans l'onglet {onglet} "
                                "(attendu : une ligne après l'en-tête, ou null).")
    forfaitaires = []
    for f, onglet in zip(declarees, onglets):
        forfaitaire = f.get("forfaitaire", False)
        if type(forfaitaire) is not bool:
            raise espace.Erreur(f"Feuille forfaitaire invalide dans l'onglet {onglet} "
                                "(attendu : true ou false).")
        if forfaitaire and type_ == "BPU":
            raise espace.Erreur(f"Un BPU n'a pas de quantités : l'onglet {onglet} ne peut pas "
                                "être forfaitaire.")
        forfaitaires.append(forfaitaire)
    colonnes = [_colonnes(f.get("colonnes"), onglet, feuilles[onglet].colonnes, type_, forfaitaire)
                for f, onglet, forfaitaire in zip(declarees, onglets, forfaitaires)]
    for f, cols in zip(declarees, colonnes):
        vues = set()
        for nom in _COLONNES:
            if nom in cols and cols[nom] in vues:
                raise espace.Erreur(f"La colonne {f['colonnes'][nom]} "
                                    "est désignée deux fois.")
            vues.add(cols.get(nom))
    feuillets = []
    for f, onglet, cols, forfaitaire in zip(declarees, onglets, colonnes, forfaitaires):
        lignes = feuilles[onglet].lignes
        derniere = f.get("derniere_ligne")
        feuillets.append(_Feuillet(
            onglet, lignes, f["ligne_entete"],
            len(lignes) if derniere is None else min(derniere, len(lignes)), cols, forfaitaire))
    return type_, feuillets


def _identifier(postes: list[dict], alertes: list[str], plusieurs: bool) -> None:
    """Donne son `id` à chaque poste : le numéro s'il est unique, `L<ligne>` sans
    numéro, `<numéro> (ligne <N>)` pour un numéro en double ; avec plusieurs
    feuillets, un identifiant encore en double est préfixé par l'onglet."""
    numeros = Counter(p["numero"] for p in postes if p["numero"])
    for p in postes:
        if not p["numero"]:
            p["id"] = f"L{p['ligne']}"
        elif numeros[p["numero"]] > 1:
            p["id"] = f"{p['numero']} (ligne {p['ligne']})"
        else:
            p["id"] = p["numero"]
    if plusieurs:
        identifiants = Counter(p["id"] for p in postes)
        for p in postes:
            if identifiants[p["id"]] > 1:
                p["id"] = f"{p['onglet']} / {p['id']}"
    for numero, nombre in numeros.items():
        if nombre > 1:
            lignes = [p["ligne"] for p in postes if p["numero"] == numero]
            alertes.append(f"Numéro de poste en double : {numero} "
                           f"(lignes {', '.join(map(str, lignes))}).")


def _classer(feuillets: list[_Feuillet], type_: str) -> dict:
    """Classe chaque ligne des feuillets : la première règle qui s'applique
    l'emporte (vide, total, sans désignation, pour mémoire, chapitre, poste)."""
    postes, chapitres, totaux, ignorees, alertes = [], [], [], [], []
    for f in feuillets:
        chapitre = None
        for index in range(f.ligne_entete, f.derniere_ligne):
            ligne = f.lignes[index] if index < len(f.lignes) else ()
            numero = index + 1
            cellules = {nom: ligne[i] if i < len(ligne) else None
                        for nom, i in f.colonnes.items()}
            textes = {nom: prix._texte(valeur) for nom, valeur in cellules.items()}
            if not any(textes.values()):
                continue
            designation = textes["designation"]
            forme = prix._sans_accents(designation)
            if forme.startswith(_TOTAUX):
                totaux.append({"onglet": f.onglet, "ligne": numero, "libelle": designation})
                continue
            if not designation:
                ignorees.append({"onglet": f.onglet, "ligne": numero, "motif": "sans désignation"})
                continue
            memoire = "pour memoire" in forme or any(
                prix._sans_accents(textes[nom]) in _POUR_MEMOIRE
                for nom in _POUR_MEMOIRE_DANS if nom in textes)
            if (not memoire and not textes.get("unite") and not textes.get("prix_unitaire")
                    and not textes.get("quantite")):
                chapitre = designation
                chapitres.append({"onglet": f.onglet, "ligne": numero, "libelle": designation})
                continue
            quantite = (prix.lire_montant(cellules["quantite"])
                        if "quantite" in cellules else None)
            if quantite is not None and quantite < 0:
                alertes.append(f"Ligne {numero} : quantité négative "
                               f"(« {textes['quantite']} ») ; le poste est relevé "
                               "sans quantité, à confirmer auprès de l'acheteur.")
                quantite = None
            impose = (prix.lire_montant(cellules["prix_impose"])
                      if "prix_impose" in cellules else None)
            # Un 0 laissé par l'acheteur vaut une cellule vide.
            if textes["prix_unitaire"] and not memoire and prix.lire_montant(
                    cellules["prix_unitaire"]) != 0:
                alertes.append(f"Ligne {numero} : la cellule du prix unitaire est déjà remplie "
                               f"dans la pièce de l'acheteur (« {textes['prix_unitaire']} »).")
            unite = textes.get("unite") or None
            normalisee = prix.normaliser_unite(unite) if unite else None
            # Un poste forfaitaire compte une fois. Il l'est parce que la feuille le déclare, ou
            # parce que sa quantité est vide et son unité est un forfait : jamais d'après un mot
            # de sa désignation.
            forfaitaire = not memoire and (f.forfaitaire or (
                quantite is None and not textes.get("quantite")
                and normalisee is not None and normalisee == ("forfait", 1.0)))
            if forfaitaire:
                quantite = 1
            postes.append({
                "numero": textes.get("numero") or None, "onglet": f.onglet, "ligne": numero,
                "chapitre": chapitre, "designation": designation, "unite": unite,
                "unite_normalisee": normalisee[0] if normalisee else None,
                "quantite": quantite, "pour_memoire": memoire,
                "prix_impose": impose if impose is not None and impose > 0 else None,
                "forfaitaire": forfaitaire,
            })
    _identifier(postes, alertes, len(feuillets) > 1)
    a_quantifier = [p["id"] for p in postes if p["quantite"] is None and not p["pour_memoire"]]
    return {
        "postes": [{"id": p["id"], **{cle: p[cle] for cle in _CHAMPS_POSTE}} for p in postes],
        "chapitres": chapitres, "totaux": totaux, "ignorees": ignorees, "alertes": alertes,
        "a_quantifier": a_quantifier if type_ != "BPU" else [],
        "unites_inconnues": [{"poste": p["id"], "unite": p["unite"]}
                             for p in postes
                             if p["unite_normalisee"] is None and not p["pour_memoire"]],
        "prix_imposes": [p["id"] for p in postes if p["prix_impose"] is not None],
    }


def preparer(dossier: Path, lot: str | None, bordereau: str | None,
             correspondance: Path | None = None) -> dict:
    """Relève les postes du bordereau dans `chiffrage/lot-<ID>/postes.json`, ou
    rend l'aperçu du bordereau quand aucune correspondance ne s'applique à lui."""
    _controler_lot(dossier, lot)
    cible = dossier_lot(dossier, lot)
    if not bordereau:
        raise espace.Erreur("Indiquez le bordereau avec --bordereau.")
    source, nom = _bordereau(dossier, bordereau, lot)
    feuilles = _lire(source)
    enregistree = None if correspondance is not None else _correspondance_enregistree(cible, nom)
    if correspondance is None and enregistree is None:
        return {"ok": True, "releve": False, "bordereau": nom, "message": _MESSAGE_APERCU,
                "feuilles": [prix._apercu_feuille(onglet, feuille, _LIGNES_APERCU,
                                                  _CANDIDATS, _EXCLUSIONS)
                             for onglet, feuille in feuilles.items()]}
    donnees = (prix._lire_correspondance(Path(correspondance)) if correspondance is not None
               else enregistree)
    type_, feuillets = _valider(donnees, feuilles)
    releve = _classer(feuillets, type_)
    if not releve["postes"]:
        raise espace.Erreur(_SANS_POSTE)
    postes = {
        "version": 1, "lot": lot, "bordereau": nom, "empreinte": prix._empreinte(source),
        "releve_le": datetime.now().isoformat(timespec="seconds"), "correspondance": donnees,
        **{cle: releve[cle] for cle in ("postes", "chapitres", "totaux", "ignorees")},
    }
    chemin = cible / "postes.json"
    ecritures.publier(dossier, {chemin: _json(postes)})
    return {
        "ok": True, "releve": True, "fichier": chemin.relative_to(dossier).as_posix(),
        "bordereau": nom, "type": type_, "postes": len(postes["postes"]),
        "pour_memoire": sum(p["pour_memoire"] for p in postes["postes"]),
        "chapitres": len(postes["chapitres"]), "totaux": len(postes["totaux"]),
        "ignorees": len(postes["ignorees"]),
        **{cle: releve[cle] for cle in ("a_quantifier", "unites_inconnues",
                                        "prix_imposes", "alertes")},
        "choix_existants": (cible / "choix.json").exists(),
    }


# ---------------------------------------------------------------------------
# Paramètres de chiffrage (fiche entreprise)
# ---------------------------------------------------------------------------

_PARAMETRES = {"taux_horaire_ht": "taux horaire HT", "remise_pct": "remise matières",
               "coefficient": "coefficient de vente"}      # libellés des constats
_PREFIXES = {"taux_horaire_ht": "taux horaire", "remise_pct": "remise",
             "coefficient": "coefficient"}                  # débuts de libellés, sans accents
_BORNES = {"taux_horaire_ht": lambda v: v > 0, "remise_pct": lambda v: 0 <= v < 100,
           "coefficient": lambda v: v > 0}
_TITRE = re.compile(r"#{1,6}(?:\s|$)")


def lire_parametres(texte_fiche: str) -> dict:
    """Paramètres de chiffrage de la section « Paramètres de chiffrage » de la
    fiche entreprise : `taux_horaire_ht`, `remise_pct` (pourcentage),
    `coefficient` ; `None` pour un paramètre absent ou illisible (la première
    ligne reconnue de chaque paramètre fait foi, hors bornes il est lu tel quel
    et refusé par `controler`)."""
    parametres: dict = dict.fromkeys(_PARAMETRES)
    vus: set[str] = set()
    dans_section = False
    for ligne in texte_fiche.splitlines():
        if _TITRE.match(ligne):
            titre = prix._sans_accents(ligne.lstrip("#").strip())
            dans_section = titre == "parametres de chiffrage"
            continue
        if not dans_section or not ligne.lstrip().startswith("|"):
            continue
        cellules = [cellule.strip() for cellule in ligne.strip().strip("|").split("|")]
        if len(cellules) < 2:
            continue
        libelle = prix._sans_accents(cellules[0])
        for cle, debut in _PREFIXES.items():
            if libelle.startswith(debut) and cle not in vus:
                vus.add(cle)
                valeur = re.sub(r"<!--.*?-->", "", cellules[1]).replace("%", "").replace("€", "")
                parametres[cle] = prix.lire_montant(valeur)
    return parametres


# ---------------------------------------------------------------------------
# Fichiers écrits par l'agent : choix.json, prix-corriges.json, arbitrages-prix.json
# ---------------------------------------------------------------------------

FICHIERS_AGENT = ("choix.json", "prix-corriges.json", "arbitrages-prix.json")


def _texte(valeur) -> bool:
    return isinstance(valeur, str) and bool(valeur.strip())


def _texte_ou_null(valeur) -> bool:
    return valeur is None or isinstance(valeur, str)


def _nombre(valeur) -> bool:
    return type(valeur) in (int, float) and math.isfinite(valeur)


def _positif(valeur) -> bool:
    return _nombre(valeur) and valeur > 0


def _source_valide(valeur) -> bool:
    return (isinstance(valeur, dict) and _texte(valeur.get("fichier"))
            and (valeur.get("onglet") is None or isinstance(valeur["onglet"], str))
            and type(valeur.get("ligne")) is int and valeur["ligne"] >= 1)


def _date_iso(valeur) -> bool:
    if not isinstance(valeur, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valeur):
        return False
    try:
        date.fromisoformat(valeur)
    except ValueError:
        return False
    return True


def _origine(*valeurs: str):
    return lambda v: v in valeurs


def _facultatif_positif(valeur) -> bool:
    return valeur is None or _positif(valeur)


_ESTIMATION = "estimation_assistant"             # origine d'une provision estimée par l'assistant
_LIBELLE_ESTIMATION = "Provision estimée par l'assistant"


_COMPOSANTS = {  # type : (champs obligatoires, champs reconnus et leur règle)
    "prix": (("source", "designation", "prix_unitaire_ht"),
             {"source": _source_valide, "designation": _texte, "prix_unitaire_ht": _positif,
              "quantite_par_ouvrage": _facultatif_positif, "hypothese": _texte_ou_null}),
    "prix_corrige": (("correction",),
                     {"correction": _texte, "quantite_par_ouvrage": _facultatif_positif,
                      "hypothese": _texte_ou_null}),
    "pose": (("heures", "origine", "precision"),
             {"heures": _positif, "origine": _origine("utilisateur", "ancien_bordereau"),
              "precision": _texte}),
    "provision": (("montant_ht", "hypothese", "origine", "precision"),
                  {"montant_ht": _positif, "hypothese": lambda v: isinstance(v, str),
                   "origine": _origine("utilisateur", "prix_voisin", _ESTIMATION),
                   "precision": _texte,
                   "source": lambda v: v is None or _source_valide(v),
                   "quantite_par_ouvrage": _facultatif_positif}),
}


def _refus(nom: str, entite: str):
    def refuser(champ: str) -> None:
        raise espace.Erreur(f"{nom}, {entite} : {champ} manquant ou invalide.")
    return refuser


def _lire_json(chemin: Path, nom: str, liste: str) -> dict:
    """Un fichier JSON de l'agent : objet avec `version` 1 et la liste attendue."""
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as erreur:
        raise espace.Erreur(f"{nom} illisible : contenu invalide à la ligne "
                            f"{erreur.lineno}.") from None
    except (OSError, RecursionError):
        raise espace.Erreur(f"{nom} illisible : fichier illisible.") from None
    except ValueError:
        raise espace.Erreur(f"{nom} illisible : contenu invalide.") from None
    if not isinstance(donnees, dict) or not isinstance(donnees.get(liste), list):
        raise espace.Erreur(f"{nom} : la liste « {liste} » manque.")
    if type(donnees.get("version")) is not int or donnees["version"] != 1:
        raise espace.Erreur(f"{nom} : version 1 attendue.")
    return donnees


def _valider_composant(composant, refuser) -> None:
    if not isinstance(composant, dict):
        refuser("composant")
    if composant.get("type") not in _COMPOSANTS:
        refuser("type")
    obligatoires, regles = _COMPOSANTS[composant["type"]]
    for cle, valeur in composant.items():          # dans l'ordre du fichier
        if cle != "type" and cle in regles and not regles[cle](valeur):
            refuser(cle)
    for cle in obligatoires:
        if cle not in composant:
            refuser(cle)


def _valider_choix(donnees: dict) -> list[dict]:
    """Les choix de `choix.json` ; le premier défaut du fichier est rendu."""
    for rang, choix in enumerate(donnees["choix"], 1):
        poste = choix.get("poste") if isinstance(choix, dict) else None
        refuser = _refus("choix.json", f"poste {poste}" if _texte(poste) else f"choix {rang}")
        if not isinstance(choix, dict):
            refuser("choix")
        if not _texte(poste):
            refuser("poste")
        if not isinstance(choix.get("composants"), list):
            refuser("composants")
        for composant in choix["composants"]:
            _valider_composant(composant, refuser)
        quantite = choix.get("quantite")
        if quantite is not None and not _positif(quantite):
            refuser("quantite")
        origine = choix.get("origine_quantite")
        if quantite is not None and not _texte(origine):
            refuser("origine_quantite")
        if not isinstance(choix.get("justification"), str):
            refuser("justification")
        question = choix.get("question_acheteur")
        if question is not None and not (
                isinstance(question, dict)
                and all(isinstance(question.get(cle), str) for cle in ("question", "hypothese")
                        if cle in question)):
            refuser("question_acheteur")
    return donnees["choix"]


def _valider_corrections(donnees: dict) -> dict:
    """Corrections de `prix-corriges.json`, par identifiant."""
    regles = (("id", _texte), ("designation", _texte),
              ("unite", lambda v: prix.normaliser_unite(v) is not None),
              ("prix_unitaire_ht", _positif), ("nature", lambda v: v in prix._NATURES),
              ("auteur", _texte), ("date", _date_iso))
    corrections = {}
    for rang, correction in enumerate(donnees["corrections"], 1):
        identifiant = correction.get("id") if isinstance(correction, dict) else None
        refuser = _refus("prix-corriges.json", f"correction {identifiant}" if _texte(identifiant)
                         else f"correction {rang}")
        if not isinstance(correction, dict):
            refuser("correction")
        for cle, valide in regles:
            if not valide(correction.get(cle)) or (cle == "id" and correction["id"] in corrections):
                refuser(cle)
        corrections[correction["id"]] = correction
    return corrections


def _valider_accords(donnees: dict) -> tuple[list[dict], dict | None]:
    """Accords de `arbitrages-prix.json` et son accord facultatif sur les
    estimations de l'assistant (clé `estimations`, `None` sans) ; leur validité se
    juge au contrôle."""
    regles = (("poste", _texte), ("prix_impose_ht", _nombre),
              ("reponse", lambda v: isinstance(v, str)), ("auteur", lambda v: isinstance(v, str)),
              ("date", _date_iso))
    for rang, accord in enumerate(donnees["accords"], 1):
        poste = accord.get("poste") if isinstance(accord, dict) else None
        refuser = _refus("arbitrages-prix.json",
                         f"accord {poste}" if _texte(poste) else f"accord {rang}")
        if not isinstance(accord, dict):
            refuser("accord")
        for cle, valide in regles:
            if not valide(accord.get(cle)):
                refuser(cle)
    estimations = donnees.get("estimations")
    if estimations is not None:
        refuser = _refus("arbitrages-prix.json", "estimations")
        if not isinstance(estimations, dict):
            refuser("estimations")
        for cle, valide in (("montant_ht", _nombre),
                            ("reponse", lambda v: isinstance(v, str)),
                            ("auteur", lambda v: isinstance(v, str)), ("date", _date_iso)):
            if not valide(estimations.get(cle)):
                refuser(cle)
    return donnees["accords"], estimations


def lire_fichiers_agent(cible: Path) -> tuple[list[dict], dict, list[dict], dict | None]:
    """Choix, corrections, accords de prix imposé et accord sur les estimations
    (`None` sans) du dossier du lot ; les deux derniers fichiers sont facultatifs."""
    choix = _valider_choix(_lire_json(cible / "choix.json", "choix.json", "choix"))
    chemin = cible / "prix-corriges.json"
    corrections = (_valider_corrections(_lire_json(chemin, "prix-corriges.json", "corrections"))
                   if chemin.is_file() else {})
    chemin = cible / "arbitrages-prix.json"
    accords, estimations = [], None
    if chemin.is_file():
        accords, estimations = _valider_accords(_lire_json(chemin, "arbitrages-prix.json", "accords"))
    return choix, corrections, accords, estimations


# ---------------------------------------------------------------------------
# Nombres : calcul en Decimal, affichage français
# ---------------------------------------------------------------------------

def _arrondi(valeur: Decimal, pas: str = "0.01") -> Decimal:
    return valeur.quantize(Decimal(pas), rounding=ROUND_HALF_UP)


def _decimal(valeur) -> Decimal:
    return Decimal(str(valeur))


def _grouper(entiere: str) -> str:
    signe = "-" if entiere.startswith("-") else ""
    groupes = []
    while len(entiere) > 3:
        groupes.insert(0, entiere[-3:])
        entiere = entiere[:len(entiere) - 3]
    return signe + " ".join([entiere.lstrip("-"), *groupes])


def montant_fr(valeur) -> str:
    """`1 234,56` : arrondi au centime, virgule, espace entre les milliers."""
    entiere, _, decimale = format(_arrondi(_decimal(valeur)), "f").partition(".")
    return f"{_grouper(entiere)},{decimale}"


def _pu_fr(valeur: Decimal) -> str:
    """Prix unitaire : au moins deux décimales, quatre au plus (`1,40`, `1,125`)."""
    entiere, _, decimale = format(_arrondi(valeur, "0.0001"), "f").partition(".")
    decimale = decimale.rstrip("0")
    decimale = (decimale + "00")[:max(2, len(decimale))]
    return f"{_grouper(entiere)},{decimale}"


def _nombre_fr(valeur) -> str:
    """Quantité ou paramètre : quatre décimales au plus, sans zéro utile."""
    texte = format(_arrondi(_decimal(valeur), "0.0001"), "f")
    if "." in texte:
        texte = texte.rstrip("0").rstrip(".")
    return texte.replace(".", ",")


def _citer(source: dict) -> str:
    """`<fichier>, onglet <onglet>, ligne <N>` (`<fichier>, ligne <N>` pour un CSV)."""
    ligne = prix.citer_ligne(source["onglet"], source["ligne"])
    return f"{source['fichier']}, " + (f"onglet {ligne}" if source["onglet"] is not None else ligne)


def _norm(texte) -> str:
    return prix._sans_accents(prix._texte(texte))


# ---------------------------------------------------------------------------
# Base des prix : relecture en lecture seule
# ---------------------------------------------------------------------------

def _lire_sources(base: Path | None, dossier_prix: Path | None, cles: set[tuple]) -> dict:
    """Lignes de la base désignées par les sources des choix (fichier, onglet,
    ligne), avec l'état « modifiée depuis l'import » de leur fichier. `{}` sans
    base lisible : la base n'est jamais recréée ni migrée ici."""
    if base is None:
        return {}
    lignes = {}
    try:
        with prix._connexion(base, lecture_seule=True) as connexion:
            if prix._version(connexion) == 1:
                for cle in cles:
                    trouve = connexion.execute(
                        """SELECT p.designation, p.reference, p.unite, p.nature, p.prix_unitaire_ht,
                                  p.date_tarif, s.taille, s.mtime_ns
                           FROM prix p JOIN sources s ON s.id = p.source_id
                           WHERE s.fichier = ? AND p.onglet IS ? AND p.ligne = ?""", cle,
                    ).fetchone()
                    if trouve is not None:
                        lignes[cle] = dict(trouve)
    except espace.Erreur:
        return {}
    for (fichier, _, _), ligne in lignes.items():
        ligne["fichier"] = fichier
        ligne["modifiee"] = (dossier_prix is not None
                             and prix._source_modifiee(dossier_prix / fichier, ligne["taille"],
                                                       ligne["mtime_ns"]))
    return lignes


def _cle(source: dict) -> tuple:
    return source["fichier"], source["onglet"], source["ligne"]


# ---------------------------------------------------------------------------
# Contrôle d'un poste
# ---------------------------------------------------------------------------

_ORDRE_CONSTATS = (
    "bordereau_modifie", "sans_prix", "prix_nul", "choix_en_double", "poste_inconnu",
    "sans_justification", "provision_sans_hypothese", "provision_sans_origine",
    "unite_incompatible", "unite_poste_inconnue", "fourni_pose_avec_pose", "parametre_manquant",
    "parametre_invalide", "quantite_manquante", "quantite_modifiee", "source_introuvable",
    "source_changee", "prix_different_source", "correction_inconnue", "source_modifiee",
    "tarif_ancien", "prix_impose_sans_accord", "accord_invalide", "prix_impose_accepte",
    "estimations_sans_accord", "accord_estimations_invalide", "estimations_acceptees",
    "question_sans_hypothese", "coefficient_bas", "lot_sans_quantites", "pour_memoire_chiffre",
)
_ACCORD = re.compile(r"accepter le pu imposé de (?P<montant>.+?) €(?: ht)? pour ce lot")
_ACCORD_ESTIMATIONS = re.compile(
    r"accepter les estimations de l'assistant pour (?P<montant>.+?) €(?: ht)? sur ce lot")
_ECART = Decimal("0.0001")


def _phrase(reponse: str) -> str:
    """Réponse de l'utilisateur telle qu'elle se compare : casse, espaces
    insécables et apostrophe typographique ramenés à l'ordinaire, espaces réduits,
    point final retiré."""
    for typographique, ordinaire in (("\u00a0", " "), ("\u202f", " "), ("\u2019", "'")):
        reponse = reponse.replace(typographique, ordinaire)
    phrase = re.sub(r"\s+", " ", reponse).lower().strip()
    return phrase[:-1].rstrip() if phrase.endswith(".") else phrase


def _motif(accord: dict, cle: str, attendu: Decimal, modele: re.Pattern,
           phrase: str) -> str | None:
    """Pourquoi un accord ne vaut pas pour le montant `attendu` ; `None` s'il est
    valide : son montant (`cle`) vaut `attendu` au centime, sa réponse, normalisée,
    s'écrit exactement selon `modele` (montant lu par `prix.lire_montant` et valant
    `attendu` au centime) et son auteur est écrit ; le premier défaut, dans cet ordre.
    `phrase` est la phrase exacte attendue de l'utilisateur, citée dans le motif."""
    if _arrondi(_decimal(accord[cle])) != _arrondi(attendu):
        return f"il porte sur {montant_fr(accord[cle])} € HT"
    correspondance = modele.fullmatch(_phrase(accord["reponse"]))
    montant = prix.lire_montant(correspondance["montant"]) if correspondance else None
    if montant is None or _arrondi(_decimal(montant)) != _arrondi(attendu):
        return f"la phrase attendue est « {phrase} »"
    if not accord["auteur"].strip():
        return "l'auteur manque"
    return None


def _motif_accord(accord: dict, impose: Decimal) -> str | None:
    """Pourquoi un accord ne vaut pas pour ce prix imposé ; `None` s'il est valide."""
    return _motif(accord, "prix_impose_ht", impose, _ACCORD,
                  f"Accepter le PU imposé de {montant_fr(impose)} € pour ce lot.")


def _motif_estimations(accord: dict, estime: Decimal) -> str | None:
    """Pourquoi l'accord ne vaut pas pour les estimations de l'assistant (`estime` :
    leur montant arrondi) ; `None` s'il est valide."""
    phrase = f"Accepter les estimations de l'assistant pour {montant_fr(estime)} € sur ce lot."
    return _motif(accord, "montant_ht", estime, _ACCORD_ESTIMATIONS, phrase)


def _accord_estimations(estimations: dict | None, estime: Decimal) -> dict | None:
    """L'accord sur les estimations de l'assistant quand il vaut pour le montant
    estimé `estime` ; `None` sans estimation, sans accord ou accord non valide."""
    if estime <= 0 or estimations is None or _motif_estimations(estimations, estime) is not None:
        return None
    return estimations


def _constat_estimations(estimations: dict | None, estime: Decimal, n: int) -> dict:
    """Le constat, sans poste, sur les `n` provisions estimées par l'assistant
    (`estime` : leur montant arrondi) : sans accord ou accord non valide, un
    bloquant ; acceptées, une alerte."""
    montant = montant_fr(estime)
    provisions = f"{n} provision{'s' if n > 1 else ''} estimée{'s' if n > 1 else ''}"
    if estimations is None:
        return {"niveau": "bloquant", "code": "estimations_sans_accord", "poste": None,
                "message": (
                    f"{provisions} par l'assistant, {montant} € HT au total, "
                    f"{'attendent' if n > 1 else 'attend'} l'accord de l'utilisateur. "
                    "Présentez-les-lui poste par poste ; s'il les accepte, il écrit "
                    f"« Accepter les estimations de l'assistant pour {montant} € sur ce lot. » "
                    "Sinon, retenez les montants qu'il donne (origine utilisateur).")}
    motif = _motif_estimations(estimations, estime)
    if motif is not None:
        return {"niveau": "bloquant", "code": "accord_estimations_invalide", "poste": None,
                "message": (f"l'accord enregistré ne vaut pas pour les estimations de "
                            f"l'assistant ({montant} € HT) : {motif}.")}
    return {"niveau": "alerte", "code": "estimations_acceptees", "poste": None,
            "message": (f"{provisions} par l'assistant, {montant} € HT au total, "
                        f"acceptée{'s' if n > 1 else ''} par {estimations['auteur']} le "
                        f"{date.fromisoformat(estimations['date']):%d/%m/%Y}.")}


def _ligne(poste: dict, choix: list[dict], corrections: dict, accords: list[dict], sources: dict,
           parametres: dict, type_: str) -> tuple[dict, list[dict], Decimal | None]:
    """La ligne de contrôle d'un poste : composants vendus en Decimal, prix de
    l'entreprise arrondi au centime, prix imposé et accord, montant ; ses constats,
    dans l'ordre où ils se présentent ; et le montant exact, non arrondi, des
    provisions estimées par l'assistant d'un poste non pour mémoire (`None` sans)."""
    identifiant = poste["id"]
    memoire = bool(poste.get("pour_memoire"))
    constats: list[dict] = []
    vus: set[tuple] = set()

    def constat(niveau: str, code: str, message: str) -> None:
        if (code, message) not in vus:
            vus.add((code, message))
            constats.append({"niveau": niveau, "code": code, "poste": identifiant,
                             "message": f"Poste {identifiant} : {message}"})

    def parametre(cle: str) -> Decimal | None:
        valeur = parametres[cle]
        libelle = _PARAMETRES[cle]
        if valeur is None:
            constat("bloquant", "parametre_manquant",
                    f"paramètre manquant : {libelle}. Demandez-le à l'utilisateur et complétez "
                    "la section « Paramètres de chiffrage » de la fiche entreprise.")
        elif not _BORNES[cle](valeur):
            constat("bloquant", "parametre_invalide",
                    f"paramètre invalide dans la fiche entreprise : {libelle} = "
                    f"{_nombre_fr(valeur)}.")
        else:
            return _decimal(valeur)
        return None

    def vente(nature: str, pu: Decimal, quantite: Decimal) -> Decimal | None:
        """Prix de vente unitaire du composant, sans arrondi intermédiaire."""
        if nature in ("vente_fourniture", "vente_fourni_pose"):
            return pu * quantite
        remise = parametre("remise_pct") if nature == "achat_fourniture" else Decimal(0)
        coefficient = parametre("coefficient")
        if remise is None or coefficient is None:
            return None
        return pu * (1 - remise / 100) * coefficient * quantite

    def alertes_source(base: dict) -> None:
        if base["modifiee"]:
            constat("alerte", "source_modifiee",
                    f"{base['fichier']} a changé depuis son import : réimportez-le "
                    "(`remporte prix importer`) puis relancez le contrôle.")
        if base["date_tarif"] and (alerte := prix._alerte(base["date_tarif"])):
            constat("alerte", "tarif_ancien", alerte)

    retenu = choix[0] if choix else None
    if len(choix) > 1:
        constat("bloquant", "choix_en_double", "deux choix pour ce poste : n'en gardez qu'un.")
    if retenu is not None:
        if not retenu["justification"].strip():
            constat("bloquant", "sans_justification",
                    "dites pourquoi ce prix a été retenu (justification).")
        question = retenu["question_acheteur"]
        if question is not None and not (question.get("question", "").strip()
                                         and question.get("hypothese", "").strip()):
            constat("bloquant", "question_sans_hypothese",
                    "question à l'acheteur sans hypothèse retenue en attendant sa réponse.")
    if (retenu is None and not memoire) or (retenu is not None and not retenu["composants"]):
        constat("bloquant", "sans_prix",
                f"aucun prix ni provision pour « {poste['designation']} ». "
                "Une absence de prix ne peut pas devenir zéro.")
    quantite = poste.get("quantite")
    if retenu is not None and retenu["quantite"] is not None:
        if quantite is not None and _decimal(retenu["quantite"]) != _decimal(quantite):
            constat("alerte", "quantite_modifiee",
                    f"quantité retenue {_nombre_fr(retenu['quantite'])} au lieu de "
                    f"{_nombre_fr(quantite)} au bordereau ({retenu['origine_quantite']}).")
        quantite = retenu["quantite"]
    elif quantite is None and not memoire and type_ != "BPU":
        constat("bloquant", "quantite_manquante",
                "quantité absente du bordereau : indiquez la quantité retenue et son origine.")

    composants, ventes, estimes = [], [], []
    provision = fourni_pose = avec_pose = False
    for composant in retenu["composants"] if retenu is not None else ():
        explicite = composant.get("quantite_par_ouvrage")
        quantite_ouvrage = _decimal(explicite) if explicite is not None else Decimal(1)
        rendu = {"type": composant["type"], "libelle": None, "nature": None, "reference": None,
                 "unite": None, "source": None, "date_tarif": None, "prix_source_ht": None,
                 "quantite_par_ouvrage": None, "heures": None, "vente_ht": None,
                 "hypothese": composant.get("hypothese")}
        prix_vente = unite = None
        hypothese = composant.get("hypothese") or ""
        if composant["type"] == "prix":
            source = composant["source"]
            rendu.update(libelle=composant["designation"], source=dict(source),
                         quantite_par_ouvrage=quantite_ouvrage)
            base = sources.get(_cle(source))
            if base is None:
                constat("bloquant", "source_introuvable",
                        f"prix introuvable dans la base ({_citer(source)}). Le fichier a "
                        "peut-être "
                        "été réimporté ou retiré : cherchez de nouveau ce prix "
                        "(`remporte prix chercher`).")
            elif _norm(base["designation"]) != _norm(composant["designation"]):
                constat("bloquant", "source_changee",
                        f"la ligne {source['ligne']} de {source['fichier']} ne porte plus "
                        f"« {composant['designation']} » mais « {base['designation']} » : "
                        "cherchez de nouveau ce prix.")
            else:
                prix_vente = _decimal(composant["prix_unitaire_ht"])
                prix_base = _decimal(base["prix_unitaire_ht"])
                if abs(prix_vente - prix_base) >= _ECART:
                    niveau = "alerte" if hypothese.strip() else "bloquant"
                    constat(niveau, "prix_different_source",
                            f"prix appliqué {_pu_fr(prix_vente)} € HT au lieu de "
                            f"{_pu_fr(prix_base)} € HT ({_citer(source)}) "
                            + (f": {hypothese}." if niveau == "alerte" else "sans hypothèse."))
                rendu.update(nature=base["nature"], reference=base["reference"],
                             unite=base["unite"], date_tarif=base["date_tarif"],
                             prix_source_ht=prix_vente)
                unite = base["unite"]
                prix_vente = vente(base["nature"], prix_vente, quantite_ouvrage)
                alertes_source(base)
        elif composant["type"] == "prix_corrige":
            rendu.update(source={"correction": composant["correction"]},
                         quantite_par_ouvrage=quantite_ouvrage)
            correction = corrections.get(composant["correction"])
            if correction is None:
                constat("bloquant", "correction_inconnue",
                        f"correction de prix inconnue : {composant['correction']}.")
            else:
                prix_vente = _decimal(correction["prix_unitaire_ht"])
                rendu.update(libelle=correction["designation"], nature=correction["nature"],
                             unite=prix.normaliser_unite(correction["unite"])[0],
                             date_tarif=correction["date"], prix_source_ht=prix_vente)
                unite = rendu["unite"]
                prix_vente = vente(correction["nature"], prix_vente, quantite_ouvrage)
        elif composant["type"] == "pose":
            rendu.update(libelle="Pose", nature="pose", heures=composant["heures"])
            taux = parametre("taux_horaire_ht")
            if taux is not None:
                prix_vente = _decimal(composant["heures"]) * taux
            avec_pose = True
        else:
            estimation = composant["origine"] == _ESTIMATION
            rendu.update(libelle=_LIBELLE_ESTIMATION if estimation else "Provision",
                         nature="provision", prix_source_ht=_decimal(composant["montant_ht"]),
                         source=dict(composant["source"]) if composant.get("source") else None,
                         quantite_par_ouvrage=quantite_ouvrage)
            provision = True
            if not composant["hypothese"].strip():
                constat("bloquant", "provision_sans_hypothese",
                        "provision sans hypothèse : écrivez ce qu'elle suppose, elle reste un "
                        "prix à confirmer par devis.")
            if composant["origine"] == "prix_voisin":
                base = sources.get(_cle(composant["source"])) if composant.get("source") else None
                if base is None:
                    constat("bloquant", "provision_sans_origine",
                            "provision sans origine : indiquez le prix voisin de la base qui la "
                            "fonde, ou le montant donné par l'utilisateur.")
                else:
                    alertes_source(base)
            prix_vente = _decimal(composant["montant_ht"]) * quantite_ouvrage
            if estimation:
                estimes.append(prix_vente)
        if composant["type"] in ("prix", "prix_corrige") and explicite is None:
            if poste.get("unite_normalisee") is None:
                constat("bloquant", "unite_poste_inconnue",
                        f"unité du bordereau non reconnue (« {poste.get('unite') or 'sans unité'} "
                        "») : indiquez la quantité par ouvrage de chaque prix, ou retenez une "
                        "provision.")
            elif unite is not None and unite != poste["unite_normalisee"]:
                src = (_citer(composant["source"]) if composant["type"] == "prix"
                       else f"prix corrigé {composant['correction']}")
                constat("bloquant", "unite_incompatible",
                        f"unité incompatible : poste en {poste['unite_normalisee']}, prix en "
                        f"{unite} "
                        f"({src}). Si ce prix n'est qu'une partie de l'ouvrage, indiquez sa "
                        "quantité par ouvrage.")
        fourni_pose |= bool(rendu["nature"] and rendu["nature"].endswith("_fourni_pose"))
        rendu["vente_ht"] = None if prix_vente is None else _arrondi(prix_vente, "0.000001")
        composants.append(rendu)
        ventes.append(prix_vente)

    if fourni_pose and avec_pose:
        constat("bloquant", "fourni_pose_avec_pose", "Le fourni-posé comprend déjà la pose.")
    if ventes and all(v is not None for v in ventes) and not (fourni_pose and avec_pose):
        pu = _arrondi(sum(ventes, Decimal(0)))
    else:
        pu = None
    if pu == 0:
        constat("bloquant", "prix_nul",
                "prix unitaire nul. Une absence de prix ne peut pas devenir zéro.")

    impose = poste.get("prix_impose")
    pu_ht, manque = pu, None
    if pu is not None and impose is not None and not memoire:
        impose = _decimal(impose)
        if impose >= pu:
            pu_ht = impose
        else:
            ecart = pu - impose
            manquant = _arrondi(ecart * _decimal(quantite)) if quantite is not None else None
            unite_poste = poste.get("unite") or ""
            perte = (f"manque à gagner {montant_fr(manquant)} € HT" if manquant is not None
                     else f"écart de {montant_fr(ecart)} € HT par {unite_poste}".rstrip())
            sur = (f"{perte} sur {_nombre_fr(quantite)} {unite_poste}".rstrip()
                   if quantite is not None else perte)
            retenu_accord = None
            for accord in (a for a in accords if a["poste"] == identifiant):
                motif = _motif_accord(accord, impose)
                if motif is None:
                    retenu_accord = accord
                    break
                constat("bloquant", "accord_invalide",
                        f"l'accord enregistré ne vaut pas pour le prix imposé de "
                        f"{montant_fr(impose)} € HT : {motif}.")
            if retenu_accord is None:
                constat("bloquant", "prix_impose_sans_accord",
                        f"prix imposé par l'acheteur de {montant_fr(impose)} € HT inférieur à "
                        f"votre prix de {montant_fr(pu)} € HT : {sur}. Pour l'accepter, "
                        "l'utilisateur "
                        f"écrit « Accepter le PU imposé de {montant_fr(impose)} € pour ce lot. »")
            else:
                pu_ht, manque = impose, manquant
                constats.append({
                    "niveau": "alerte", "code": "prix_impose_accepte", "poste": identifiant,
                    "message": f"PU imposé de {montant_fr(impose)} € HT accepté par "
                               f"{retenu_accord['auteur']} le "
                               f"{date.fromisoformat(retenu_accord['date']):%d/%m/%Y} : {perte}.",
                })
    montant = (None if pu_ht is None or quantite is None or memoire
               else _arrondi(pu_ht * _decimal(quantite)))
    if memoire and retenu is not None and retenu["composants"]:
        constat("alerte", "pour_memoire_chiffre",
                "poste pour mémoire chiffré : vérifiez que l'acheteur attend un prix.")
    bloques = any(c["niveau"] == "bloquant" for c in constats)
    statut = ("bloque" if bloques else "pour_memoire" if memoire
              else "alerte" if constats else "ok")
    ligne = {"poste": identifiant, "designation": poste["designation"], "unite": poste.get("unite"),
             "quantite": quantite, "pour_memoire": memoire, "pu_entreprise_ht": pu,
             "prix_impose_ht": poste.get("prix_impose"), "pu_ht": pu_ht, "montant_ht": montant,
             "manque_a_gagner_ht": manque, "provision": provision, "statut": statut,
             "composants": composants}
    estime = None
    if estimes and not memoire:        # quantité retenue absente (BPU) : une fois
        estime = sum(estimes, Decimal(0)) * (Decimal(1) if quantite is None else _decimal(quantite))
    return ligne, constats, estime


# ---------------------------------------------------------------------------
# Contrôle du lot
# ---------------------------------------------------------------------------

def _nombres(valeur):
    """Les Decimal deviennent des nombres JSON (2 décimales au plus, 6 pour les
    ventes unitaires) ; le reste est inchangé."""
    if isinstance(valeur, Decimal):
        return float(valeur)
    if isinstance(valeur, dict):
        return {cle: _nombres(v) for cle, v in valeur.items()}
    if isinstance(valeur, list):
        return [_nombres(v) for v in valeur]
    return valeur


def _lire_postes(cible: Path, lot: str) -> dict:
    try:
        postes = json.loads((cible / "postes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        postes = None
    if not isinstance(postes, dict) or not isinstance(postes.get("postes"), list):
        raise espace.Erreur(f"postes.json illisible : relevez à nouveau les postes du lot {lot} "
                            "avec `remporte chiffrage preparer --lot "
                            f"{lot} --bordereau <fichier>`.")
    return postes


def _bordereau_modifie(dossier: Path, postes: dict) -> bool:
    bordereau = dossier / str(postes.get("bordereau", ""))
    try:
        return not bordereau.is_file() or prix._empreinte(bordereau) != postes.get("empreinte")
    except OSError:
        return True


def _exiger_fichiers_du_lot(cible: Path, lot: str) -> None:
    """Ce que `controler`, `classeur` et `verifier` exigent avant de contrôler :
    le dossier du lot, `postes.json` et `choix.json`."""
    if any(p.is_symlink() or (p.exists() and not p.is_file())
           for p in (cible / nom for nom in FICHIERS_AGENT)):
        raise espace.Erreur(f"Le dossier de chiffrage du lot {lot} est inaccessible.")
    if not (cible / "postes.json").is_file():
        raise espace.Erreur(f"Relevez d'abord les postes du lot {lot} avec "
                            f"`remporte chiffrage preparer --lot {lot} --bordereau <fichier>`.")
    if not (cible / "choix.json").is_file():
        raise espace.Erreur(f"Écrivez d'abord les choix de prix du lot {lot} dans "
                            f"chiffrage/lot-{lot}/choix.json (`remporte guide chiffrage`).")


def _controle(dossier: Path, lot: str, cible: Path) -> dict:
    """Le contrôle du lot, calculé et signé (`empreinte`), sans rien écrire."""
    postes = _lire_postes(cible, lot)
    choix, corrections, accords, estimations = lire_fichiers_agent(cible)

    espace_de_travail = travail.trouver_espace(dossier)
    fiche = (espace_de_travail / travail.RESSOURCES / "fiche-entreprise.md"
             if espace_de_travail is not None else recherche.chemin_fiche())
    try:
        texte_fiche = fiche.read_text(encoding="utf-8") if fiche.is_file() else ""
    except OSError:
        texte_fiche = ""
    parametres = lire_parametres(texte_fiche)
    base = espace_de_travail / prix._BASE if espace_de_travail is not None else None
    cles = {_cle(composant["source"]) for c in choix for composant in c["composants"]
            if composant["type"] == "prix" or composant.get("source")}
    sources = _lire_sources(base if base is not None and base.is_file() else None,
                            espace_de_travail / travail.RESSOURCES / "prix"
                            if espace_de_travail is not None else None, cles)
    type_ = (postes.get("correspondance") or {}).get("type")

    par_poste: dict[str, list] = {}
    for c in choix:
        par_poste.setdefault(c["poste"], []).append(c)
    lignes, constats, estimes = [], [], []
    for poste in postes["postes"]:
        ligne, constats_poste, estime = _ligne(poste, par_poste.get(poste["id"], []), corrections,
                                               accords, sources, parametres, type_)
        lignes.append(ligne)
        constats += constats_poste
        if estime is not None:
            estimes.append(estime)
    connus = {poste["id"] for poste in postes["postes"]}
    for poste in dict.fromkeys(c["poste"] for c in choix if c["poste"] not in connus):
        constats.append({"niveau": "alerte", "code": "poste_inconnu", "poste": poste,
                         "message": f"Poste {poste} : ce poste n'est plus dans le bordereau : "
                                    "son choix est ignoré."})
    if _bordereau_modifie(dossier, postes):
        bordereau = postes.get("bordereau")
        constats.insert(0, {"niveau": "bloquant", "code": "bordereau_modifie", "poste": None,
                            "message": "Le bordereau a changé depuis le relevé des postes : "
                                       f"relancez `remporte chiffrage preparer --lot {lot} "
                                       f"--bordereau \"{bordereau}\"`."})
    forfaitaires = [poste["id"] for poste in postes["postes"] if poste.get("forfaitaire")]
    if forfaitaires:
        constats.append({"niveau": "alerte", "code": "lot_sans_quantites", "poste": None,
                         "message": "Chiffrage sans quantités : "
                                    f"{len(forfaitaires)} poste{'s' if len(forfaitaires) > 1 else ''}"
                                    f" forfaitaire{'s' if len(forfaitaires) > 1 else ''} "
                                    f"sur {len(lignes)}, compté{'s' if len(forfaitaires) > 1 else ''}"
                                    " une fois chacun."})
    coefficient = parametres["coefficient"]
    if (coefficient is not None and _BORNES["coefficient"](coefficient) and coefficient < 1
            and any(c["nature"] in ("achat_fourniture", "achat_fourni_pose")
                    for ligne in lignes for c in ligne["composants"])):
        constats.append({"niveau": "alerte", "code": "coefficient_bas", "poste": None,
                         "message": "Coefficient de vente inférieur à 1 : les fournitures sont "
                                    "vendues sous leur prix d'achat remisé."})
    # Arrondi une seule fois, à la fin, sur la somme exacte : il peut différer de la
    # somme des montants arrondis des lignes.
    estimations_ht = _arrondi(sum(estimes, Decimal(0))) if estimes else Decimal(0)
    if estimations_ht > 0:
        constats.append(_constat_estimations(estimations, estimations_ht, len(estimes)))
    ordre = {code: rang for rang, code in enumerate(_ORDRE_CONSTATS)}
    rang_poste = {poste["id"]: rang for rang, poste in enumerate(postes["postes"])}
    constats.sort(key=lambda c: (c["niveau"] != "bloquant", c["poste"] is not None,
                                 rang_poste.get(c["poste"], len(rang_poste)),
                                 ordre.get(c["code"], len(ordre))))

    chiffres = [ligne for ligne in lignes if not ligne["pour_memoire"]]
    total = (None if type_ == "BPU" and all(ligne["quantite"] is None for ligne in chiffres)
             else sum((ligne["montant_ht"] or Decimal(0) for ligne in chiffres), Decimal(0)))
    bloquants = sum(c["niveau"] == "bloquant" for c in constats)
    controles = _nombres({
        "version": 1, "lot": lot, "controle_le": datetime.now().isoformat(timespec="seconds"),
        "bloquant": bool(bloquants), "bordereau": postes.get("bordereau"), "type": type_,
        "parametres": parametres, "total_ht": total,
        "total_complet": all(ligne["pu_ht"] is not None for ligne in chiffres),
        "provisions_ht": sum((ligne["montant_ht"] or Decimal(0) for ligne in chiffres
                              if ligne["provision"]), Decimal(0)),
        "manque_a_gagner_ht": sum((ligne["manque_a_gagner_ht"] or Decimal(0) for ligne in chiffres),
                                  Decimal(0)),
        "estimations_ht": estimations_ht,
        "resume": {"postes": len(lignes),
                   "chiffres": sum(ligne["pu_entreprise_ht"] is not None for ligne in chiffres),
                   "pour_memoire": len(lignes) - len(chiffres),
                   "provisions": sum(ligne["provision"] for ligne in chiffres),
                   "estimations": len(estimes),
                   "bloquants": bloquants, "alertes": len(constats) - bloquants},
        "lignes": lignes, "constats": constats,
    })
    canonique = json.dumps({"lignes": controles["lignes"], "total_ht": controles["total_ht"]},
                           sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    controles["empreinte"] = hashlib.sha256(canonique.encode("utf-8")).hexdigest()
    return controles


def controler(dossier: Path, lot: str | None) -> dict:
    """Contrôle les choix de prix du lot, calcule chaque ligne et le total, écrit
    `chiffrage/lot-<ID>/controles.json` (même quand un contrôle bloque). Rend le
    contenu de ce fichier, précédé de `ok`, `fichier` et, sur un blocage, du
    message `erreur` ; code 1 alors."""
    _controler_lot(dossier, lot)
    cible = dossier_lot(dossier, lot)
    _exiger_fichiers_du_lot(cible, lot)
    controles = _controle(dossier, lot, cible)
    bloquants = sum(c["niveau"] == "bloquant" for c in controles["constats"])
    chemin = cible / "controles.json"
    ecritures.publier(dossier, {chemin: _json(controles)})
    resultat = {"ok": not bloquants, "fichier": chemin.relative_to(dossier).as_posix()}
    if bloquants:
        resultat["erreur"] = (f"Le chiffrage du lot {lot} a {bloquants} contrôle"
                              + ("s bloquants." if bloquants > 1 else " bloquant."))
    resultat.update(controles)
    return resultat


# ---------------------------------------------------------------------------
# Classeur de chiffrage et questions à l'acheteur
# ---------------------------------------------------------------------------

NOM_CLASSEUR = "chiffrage.xlsx"
NOM_QUESTIONS = "questions-acheteur.md"
_ENTETES = {
    "Paramètres": ("Paramètre", "Valeur"),
    "Détail": ("Poste", "Composant", "Désignation", "Nature", "Référence", "Source du prix",
               "Hypothèse", "Quantité par ouvrage", "Prix source HT", "Heures",
               "Prix de vente HT"),
    "Bordereau": ("Poste", "Désignation", "Unité", "Quantité", "Prix unitaire HT",
                  "Montant HT", "Prix imposé HT", "Justification", "Statut"),
    "Hypothèses": ("Identifiant", "Description", "Postes"),
    "Journal": ("Date", "Auteur", "Motif", "Élément modifié", "Ancienne valeur",
                "Nouvelle valeur"),
}
_NATURES_FR = {"achat_fourniture": "Achat fourniture",
               "achat_fourni_pose": "Achat fourni-posé",
               "vente_fourniture": "Vente fourniture",
               "vente_fourni_pose": "Vente fourni-posé",
               "pose": "Pose", "provision": "Provision"}
# Prix de vente HT (colonne K de Détail) en formule, par nature : la remise
# matières ne touche que les achats de fourniture, le coefficient jamais la pose.
_FORMULES = {"achat_fourniture": "=H{n}*I{n}*(1-'Paramètres'!$B$3/100)*'Paramètres'!$B$4",
             "achat_fourni_pose": "=H{n}*I{n}*'Paramètres'!$B$4",
             "vente_fourniture": "=H{n}*I{n}", "vente_fourni_pose": "=H{n}*I{n}",
             "provision": "=H{n}*I{n}", "pose": "=J{n}*'Paramètres'!$B$2"}
_STATUTS = {"entreprise": "Prix de l'entreprise",
            "provision": "Provision : prix à confirmer par devis",
            "estimation": "Provision estimée par l'assistant : prix à confirmer par devis",
            "impose": "PU imposé", "memoire": "Pour mémoire"}
_A_CONFIRMER = "Prix à confirmer par devis"
_TITRE_QUESTIONS = "# Questions à l'acheteur – Lot {lot}"
_EXERGUE_QUESTIONS = ("> Préparées pendant le chiffrage. En attendant la réponse, le prix suit "
                      "l'hypothèse indiquée.")
_AUCUNE_QUESTION = "Aucune question à l'acheteur pour ce lot."


def _total_precedent(cible: Path):
    """Total HT du classeur déjà présent, lu dans le `controles.json` du contrôle
    qui l'a produit (même empreinte qu'en `Paramètres!B8`) ; `None` sans classeur
    ou si le contrôle a été refait depuis."""
    classeur = cible / NOM_CLASSEUR
    if not classeur.is_file():
        return None
    try:
        from openpyxl import load_workbook

        with closing(load_workbook(classeur, read_only=True)) as ancien:
            empreinte = ancien["Paramètres"]["B8"].value
        controle = json.loads((cible / "controles.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — un classeur annoté ne doit pas bloquer la commande
        return None
    if (isinstance(empreinte, str) and isinstance(controle, dict)
            and controle.get("empreinte") == empreinte):
        return controle.get("total_ht")
    return None


def _archiver(classeur: Path, lot: str) -> Path | None:
    """Déplace l'ancien classeur dans `anciens/chiffrage-AAAAMMJJ-HHMMSS.xlsx`
    (`-2`, `-3`… si le nom est pris) : l'utilisateur a pu l'annoter."""
    if not classeur.is_file():
        return None
    anciens = classeur.parent / "anciens"
    horodate = datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        anciens.mkdir(exist_ok=True)
        for rang in count(1):
            suffixe = "" if rang == 1 else f"-{rang}"
            archive = anciens / f"chiffrage-{horodate}{suffixe}.xlsx"
            if not archive.exists():
                break
        classeur.replace(archive)
    except OSError as erreur:
        raise espace.Erreur(diagnostic_chemin_trop_long(erreur)
                            or f"Impossible d'écrire dans chiffrage/lot-{lot}/.") from None
    return archive


def _choix_par_poste(choix: list[dict]) -> dict[str, dict]:
    """Le choix retenu de chaque poste (le premier : un double bloque le contrôle)."""
    retenu: dict[str, dict] = {}
    for c in choix:
        retenu.setdefault(c["poste"], c)
    return retenu


def _regrouper(textes: list[tuple[str, str]]) -> dict[str, dict]:
    """`[(texte, poste)]` → une entrée par texte distinct (minuscules, espaces
    réduits), dans l'ordre d'apparition, avec le premier texte écrit et ses
    postes dans l'ordre reçu."""
    groupes: dict[str, dict] = {}
    for texte, poste in textes:
        cle = _norm(texte)
        if not cle:
            continue
        groupe = groupes.setdefault(cle, {"texte": texte.strip(), "postes": []})
        if poste not in groupe["postes"]:
            groupe["postes"].append(poste)
    return groupes


def _lignes_detail(controle: dict, retenu: dict[str, dict],
                   corrections: dict, estimations: dict | None
                   ) -> tuple[list[list], dict[str, tuple[int, int]]]:
    """Lignes de la feuille Détail (une par composant, postes dans l'ordre du
    bordereau) et, par poste, la première et la dernière de ses lignes.
    `estimations` : l'accord valide sur les estimations de l'assistant ; sans lui,
    une provision estimée garde la source d'une provision."""
    lignes: list[list] = []
    plages: dict[str, tuple[int, int]] = {}
    for ligne in controle["lignes"]:
        composants = retenu.get(ligne["poste"], {}).get("composants", [])
        if not composants:
            continue
        premier = len(lignes) + 2
        for rang, (rendu, composant) in enumerate(
                zip(ligne["composants"], composants), 1):
            source = None
            if rendu["type"] == "prix":
                source = _citer(rendu["source"])
                if rendu["date_tarif"]:
                    source += f" (tarif du {date.fromisoformat(rendu['date_tarif']):%d/%m/%Y})"
            elif rendu["type"] == "prix_corrige":
                correction = corrections[composant["correction"]]
                source = (f"Prix corrigé par {correction['auteur']} "
                          f"le {date.fromisoformat(correction['date']):%d/%m/%Y}")
            elif rendu["type"] == "pose":
                source = f"Heures : {composant['precision']}"
            elif composant.get("origine") == _ESTIMATION and estimations is not None:
                source = (f"Estimation de l'assistant, acceptée par {estimations['auteur']} "
                          f"le {date.fromisoformat(estimations['date']):%d/%m/%Y}")
            else:
                source = _A_CONFIRMER
            n = len(lignes) + 2
            lignes.append([
                ligne["poste"], rang, rendu["libelle"], _NATURES_FR[rendu["nature"]],
                rendu["reference"], source, rendu["hypothese"], rendu["quantite_par_ouvrage"],
                rendu["prix_source_ht"], rendu["heures"],
                _FORMULES[rendu["nature"]].format(n=n),
            ])
        plages[ligne["poste"]] = (premier, len(lignes) + 1)
    return lignes, plages


def _estimee(retenu: dict[str, dict], poste: str) -> bool:
    """Le choix retenu du poste porte une provision estimée par l'assistant."""
    return any(c.get("origine") == _ESTIMATION
               for c in retenu.get(poste, {}).get("composants", []))


def _statut(ligne: dict, estimee: bool) -> str:
    """Statut d'une ligne du Bordereau ; `estimee` : elle porte une provision
    estimée par l'assistant (les prix imposés gardent la priorité)."""
    impose = ligne["prix_impose_ht"]
    if ligne["pour_memoire"]:
        return _STATUTS["memoire"]
    if ligne["manque_a_gagner_ht"] is not None:
        return (f"PU imposé accepté (manque à gagner "
                f"{montant_fr(ligne['manque_a_gagner_ht'])} € HT)")
    if impose is not None and ligne["pu_ht"] == impose:
        return _STATUTS["impose"]
    if ligne["provision"]:
        return _STATUTS["estimation"] if estimee else _STATUTS["provision"]
    return _STATUTS["entreprise"]


def _lignes_bordereau(controle: dict, plages: dict[str, tuple[int, int]],
                      retenu: dict[str, dict]) -> list[list]:
    """Lignes de la feuille Bordereau (une par poste, pour mémoire compris) et la
    ligne `Total HT` (absente pour un BPU sans quantité)."""
    lignes: list[list] = []
    for ligne in controle["lignes"]:
        poste = ligne["poste"]
        n = len(lignes) + 2
        impose = ligne["prix_impose_ht"]
        justification = retenu.get(poste, {}).get("justification")
        pu = montant = None
        if not ligne["pour_memoire"]:
            if impose is not None and ligne["pu_ht"] == impose:
                pu = impose                                   # PU imposé appliqué, en nombre
            elif poste in plages:
                a, b = plages[poste]
                pu = f"=ROUND(SUM('Détail'!K{a}:K{b}),2)"
            if ligne["montant_ht"] is not None:
                montant = f"=ROUND(D{n}*E{n},2)"
        lignes.append([poste, ligne["designation"], ligne["unite"], ligne["quantite"], pu,
                       montant, impose, justification, _statut(ligne, _estimee(retenu, poste))])
    if controle["total_ht"] is not None:
        lignes.append(["Total HT", None, None, None, None, f"=SUM(F2:F{len(lignes) + 1})",
                       None, None, None])
    return lignes


def _lignes_hypotheses(controle: dict, retenu: dict[str, dict]) -> list[list]:
    """Hypothèses distinctes, par nature dans l'ordre d'apparition : provisions,
    prix différent de sa source, question à l'acheteur, origine d'une quantité
    modifiée."""
    lignes = controle["lignes"]
    alertes = {(c["code"], c["poste"]) for c in controle["constats"] if c["niveau"] == "alerte"}
    textes: list[tuple[str, str]] = []
    for ligne in lignes:
        poste = ligne["poste"]
        for c in ligne["composants"]:
            if c["type"] == "provision":
                textes.append((c["hypothese"] or "", poste))
    for ligne in lignes:
        if ("prix_different_source", ligne["poste"]) in alertes:
            for c in ligne["composants"]:
                if c["type"] == "prix" and c["hypothese"]:
                    textes.append((c["hypothese"], ligne["poste"]))
    for ligne in lignes:
        question = retenu.get(ligne["poste"], {}).get("question_acheteur")
        if question:
            textes.append((question["hypothese"], ligne["poste"]))
    for ligne in lignes:
        if ("quantite_modifiee", ligne["poste"]) in alertes:
            textes.append((retenu[ligne["poste"]]["origine_quantite"], ligne["poste"]))
    return [[f"H{rang}", groupe["texte"], ", ".join(groupe["postes"])]
            for rang, groupe in enumerate(_regrouper(textes).values(), 1)]


def _lignes_journal(controle: dict, corrections: dict, accords: list[dict],
                    estimations: dict | None, precedent) -> list[list]:
    """Une ligne par accord valide puis par correction utilisée (ordre du
    bordereau), puis la ligne `Classeur produit` : total du classeur précédent
    ou vide, total. L'accord sur les estimations de l'assistant vient après les
    accords de prix imposé et avant les corrections."""
    lignes: list[list] = []
    for ligne in controle["lignes"]:
        poste, impose = ligne["poste"], ligne["prix_impose_ht"]
        if ligne["manque_a_gagner_ht"] is not None and impose is not None:
            accord = next((a for a in accords if a["poste"] == poste
                           and _motif_accord(a, _decimal(impose)) is None), None)
            if accord is not None:
                lignes.append([accord["date"], accord["auteur"], "PU imposé accepté",
                               f"Poste {poste}", ligne["pu_entreprise_ht"], impose])
    if estimations is not None:
        n = controle["resume"]["estimations"]
        lignes.append([estimations["date"], estimations["auteur"],
                       "Estimations de l'assistant acceptées",
                       f"{n} provision" + ("" if n == 1 else "s"), None,
                       controle["estimations_ht"]])
    vues: set[str] = set()
    for ligne in controle["lignes"]:
        for c in ligne["composants"]:
            identifiant = c["source"].get("correction") if c["type"] == "prix_corrige" else None
            if identifiant in corrections and identifiant not in vues:
                vues.add(identifiant)
                correction = corrections[identifiant]
                lignes.append([correction["date"], correction["auteur"],
                               "Prix corrigé par l'utilisateur", correction["designation"], None,
                               correction["prix_unitaire_ht"]])
    lignes.append([date.today().isoformat(), "remporte", "Classeur produit", "Total HT",
                   precedent, controle["total_ht"]])
    return lignes


def _questions(controle: dict, retenu: dict[str, dict], lot: str) -> tuple[str, int]:
    """`questions-acheteur.md` : une section par question distincte, ses postes
    regroupés dans l'ordre du bordereau ; une puce `Hypothèse retenue` par
    hypothèse, suivie des postes entre parenthèses quand elles diffèrent."""
    questions: dict[str, dict] = {}
    for ligne in controle["lignes"]:
        question = retenu.get(ligne["poste"], {}).get("question_acheteur")
        if not question:
            continue
        groupe = questions.setdefault(_norm(question["question"]),
                                      {"texte": question["question"].strip(), "postes": []})
        groupe["postes"].append((question["hypothese"], ligne["poste"]))
    if not questions:
        return "\n".join([_TITRE_QUESTIONS.format(lot=lot), "", _AUCUNE_QUESTION]) + "\n", 0
    lignes = [_TITRE_QUESTIONS.format(lot=lot), "", _EXERGUE_QUESTIONS, ""]
    for rang, question in enumerate(questions.values(), 1):
        lignes += [f"## {rang}. {question['texte']}", ""]
        hypothese = _regrouper(question["postes"])
        if len(hypothese) == 1:
            seule = next(iter(hypothese.values()))
            lignes += [f"- Postes : {', '.join(seule['postes'])}",
                       f"- Hypothèse retenue : {seule['texte']}", ""]
        else:
            for groupe in hypothese.values():
                lignes += [(f"- Hypothèse retenue : {groupe['texte']} "
                            f"({', '.join(groupe['postes'])})"), ""]
    return "\n".join(lignes).rstrip("\n") + "\n", len(questions)


def classeur(dossier: Path, lot: str | None) -> dict:
    """Produit `chiffrage.xlsx` et `questions-acheteur.md` du lot, après avoir
    refait le contrôle (qui réécrit `controles.json`). Sur un bloquant, rien
    n'est écrit : le résultat porte `ok: false`, la phrase de refus et les
    seuls constats bloquants. L'ancien classeur est déplacé dans `anciens/`
    avant l'écriture du nouveau ; les deux fichiers sont publiés ensemble."""
    _controler_lot(dossier, lot)
    cible = dossier_lot(dossier, lot)
    precedent = _total_precedent(cible)
    controle = controler(dossier, lot)
    if controle["bloquant"]:
        bloquants = [c for c in controle["constats"] if c["niveau"] == "bloquant"]
        points = len(bloquants)
        phrase = (f"Le contrôle du lot {lot} bloque encore ({points} point"
                  + ("s" if points > 1 else "") + ") : levez-les puis relancez "
                  f"`remporte chiffrage classeur --lot {lot}`.")
        return {"ok": False, "erreur": phrase, "constats": bloquants}
    choix, corrections, accords, estimations = lire_fichiers_agent(cible)
    retenu = _choix_par_poste(choix)
    accord = _accord_estimations(estimations, _decimal(controle["estimations_ht"]))
    detail, plages = _lignes_detail(controle, retenu, corrections, accord)
    questions, nb_questions = _questions(controle, retenu, lot)
    parametres = controle["parametres"]
    feuilles = {
        "Paramètres": [
            ["Taux horaire HT", parametres["taux_horaire_ht"]],
            ["Remise matières (%)", parametres["remise_pct"]],
            ["Coefficient de vente", parametres["coefficient"]],
            ["Lot", lot],
            ["Bordereau", controle["bordereau"]],
            ["Contrôlé le",
             f"{datetime.fromisoformat(controle['controle_le']):%d/%m/%Y %H:%M}"],
            ["Empreinte du contrôle", controle["empreinte"]],
        ],
        "Détail": detail,
        "Bordereau": _lignes_bordereau(controle, plages, retenu),
        "Hypothèses": _lignes_hypotheses(controle, retenu),
        "Journal": _lignes_journal(controle, corrections, accords, accord, precedent),
    }
    from openpyxl import Workbook

    classeur_xlsx = Workbook()
    classeur_xlsx.remove(classeur_xlsx.active)
    for nom, entetes in _ENTETES.items():
        feuille = classeur_xlsx.create_sheet(nom)
        feuille.append(list(entetes))
        for ligne in feuilles[nom]:
            feuille.append(ligne)
    classeur_xlsx["Bordereau"].freeze_panes = "A2"
    classeur_xlsx.calculation.fullCalcOnLoad = True   # Excel recalcule à l'ouverture
    contenu = BytesIO()
    classeur_xlsx.save(contenu)
    archive = _archiver(cible / NOM_CLASSEUR, lot)
    ecritures.publier(dossier, {cible / NOM_CLASSEUR: contenu.getvalue(),
                                cible / NOM_QUESTIONS: questions.encode("utf-8")})
    return {
        "ok": True, "classeur": (cible / NOM_CLASSEUR).relative_to(dossier).as_posix(),
        "questions": (cible / NOM_QUESTIONS).relative_to(dossier).as_posix(),
        "archive": archive.relative_to(dossier).as_posix() if archive is not None else None,
        **{cle: controle[cle] for cle in ("total_ht", "provisions_ht", "manque_a_gagner_ht",
                                          "estimations_ht")},
        "postes": controle["resume"]["postes"],
        "questions_acheteur": nb_questions, "alertes": controle["resume"]["alertes"],
    }


# ---------------------------------------------------------------------------
# Vérification de la copie remplie de la pièce de l'acheteur
# ---------------------------------------------------------------------------

_ORDRE_CONSTATS_COPIE = (
    "onglet_absent", "ligne_absente", "trame_modifiee", "prix_vide", "prix_nul",
    "prix_illisible", "prix_different", "quantite_differente", "formule_supprimee",
    "total_different", "total_affiche_faux", "valeurs_non_calculees", "prix_hors_poste",
    "hors_remise",
)
_TOLERANCE_PU = Decimal("0.005")
_PIECE_DCE = "Vérifiez la copie remplie dans le dossier de remise, pas la pièce du DCE."
_VALEURS_NON_CALCULEES = ("Les formules de la copie n'ont pas de valeur calculée : ouvrez "
                          "le fichier dans Excel ou LibreOffice et enregistrez-le, pour que "
                          "l'acheteur voie les montants.")


def _resoudre(chemin: Path) -> Path | None:
    try:
        return chemin.resolve()
    except (OSError, RuntimeError):
        return None


def _piece(dossier: Path, fichier: str | None) -> tuple[Path, str]:
    """Chemin résolu de la copie remplie et son nom relatif au dossier de réponse
    (le nom donné s'il en est hors)."""
    if not fichier:
        raise espace.Erreur("Indiquez la pièce remplie à vérifier.")
    chemin = Path(fichier)
    source = _resoudre(chemin)
    if source is None or not source.is_file():
        raise espace.Erreur(f"Fichier introuvable : {fichier}.")
    extension = source.suffix.lower()
    if extension not in (".xlsx", ".xlsm"):
        raise espace.Erreur(f"Format non pris en charge pour la pièce remplie : {extension} "
                            "(attendu : .xlsx).")
    racine = dossier.resolve()
    nom = source.relative_to(racine).as_posix() if source.is_relative_to(racine) else str(chemin)
    return source, nom


def _empreinte_classeur(cible: Path) -> str | None:
    """Empreinte du contrôle inscrite en `Paramètres!B8` du classeur ; `None` sans
    classeur lisible."""
    try:
        from openpyxl import load_workbook

        with closing(load_workbook(cible / NOM_CLASSEUR, read_only=True)) as classeur_xlsx:
            empreinte = classeur_xlsx["Paramètres"]["B8"].value
    except Exception:  # noqa: BLE001 — un classeur annoté ne doit pas faire échouer la lecture
        return None
    return empreinte if isinstance(empreinte, str) else None


def _lire_formules(source: Path) -> dict[str, list]:
    """Formules (« =… ») de chaque cellule du classeur, aux mêmes places que les
    valeurs lues par `_lire` : openpyxl rend soit la formule soit sa valeur
    enregistrée, jamais les deux, le classeur est donc lu deux fois."""
    from openpyxl import load_workbook

    feuilles = {}
    try:
        with warnings.catch_warnings(), source.open("rb") as fichier:
            warnings.simplefilter("ignore", UserWarning)
            with closing(load_workbook(fichier, read_only=True, data_only=False)) as classeur:
                for feuille in classeur.worksheets:
                    feuilles[feuille.title] = [tuple(ligne)
                                               for ligne in feuille.iter_rows(values_only=True)]
    except Exception as erreur:  # Un tableur endommagé peut échouer de plusieurs façons.
        message = (diagnostic_chemin_trop_long(erreur)
                   or f"Bordereau illisible : {source.name}.")
        raise espace.Erreur(message) from None
    return feuilles


def _est_formule(valeur) -> bool:
    return isinstance(valeur, str) and valeur.startswith("=")


def _cellule(lignes: list, rang: int, colonne: int | None):
    """Valeur d'une cellule par son rang (base 0) et le rang de sa colonne."""
    if colonne is None or not 0 <= rang < len(lignes):
        return None
    return lignes[rang][colonne] if colonne < len(lignes[rang]) else None


def _remplie(valeur, formule) -> bool:
    return prix._texte(valeur) != "" or _est_formule(formule)


def _reference(colonne: int, rang: int) -> str:
    """Référence Excel d'une cellule (`E14`) : rang de colonne (base 0) et de ligne."""
    from openpyxl.utils import get_column_letter

    return f"{get_column_letter(colonne + 1)}{rang + 1}"


def _feuillets_copie(donnees, feuilles: dict, constats: list[dict]) -> list[_Feuillet]:
    """Feuillets de la correspondance enregistrée que la copie a gardés. Un onglet
    absent de la copie est un constat (`onglet_absent`), pas un refus ; le reste
    se valide comme au relevé."""
    if not isinstance(donnees, dict):
        raise espace.Erreur("Correspondance illisible : une correspondance est attendue.")
    declarees = donnees.get("feuilles")
    declarees = declarees if isinstance(declarees, list) else []
    presentes = [f for f in declarees if isinstance(f, dict) and f.get("onglet") in feuilles]
    for feuille in declarees:
        if feuille not in presentes:
            onglet = feuille.get("onglet") if isinstance(feuille, dict) else None
            constats.append({"niveau": "bloquant", "code": "onglet_absent", "poste": None,
                             "message": f"Onglet absent de la copie : {onglet}."})
    if not presentes:
        return []
    return _valider({**donnees, "feuilles": presentes}, feuilles)[1]


def _comparer(dossier: Path, lot: str, source: Path, nom: str, postes: dict, controle: dict,
              correspondance: Path | None) -> dict:
    """La copie contre le contrôle : chaque poste retrouvé est confronté (trame,
    prix, quantité, formule de son montant), les lignes de totaux aussi, puis les
    totaux. Rend le résultat de `verifier`."""
    valeurs = _lire(source)
    formules = _lire_formules(source)
    constats: list[dict] = []

    def constat(niveau: str, code: str, poste, message: str) -> None:
        c = {"niveau": niveau, "code": code, "poste": poste, "message": message}
        if c not in constats:
            constats.append(c)

    donnees = (prix._lire_correspondance(Path(correspondance)) if correspondance is not None
               else postes.get("correspondance"))
    if correspondance is not None:
        feuillets = _valider(donnees, valeurs)[1]
    else:
        feuillets = _feuillets_copie(donnees, valeurs, constats)
    # Le bordereau d'origine, avec ses formules : les cellules qui en portent une
    # dans la pièce de l'acheteur doivent encore en porter une dans la copie.
    formules_origine = _lire_formules(dossier / str(postes.get("bordereau", "")))
    _, feuillets_origine = _valider(postes["correspondance"], {
        onglet: prix._Feuille(lignes, max(map(len, lignes), default=0))
        for onglet, lignes in formules_origine.items()})
    origine_par_onglet = {f.onglet: f for f in feuillets_origine}
    # Avec une correspondance donnée, la copie a pu renommer ses onglets : la
    # i-ième feuille joue alors le rôle de la i-ième du relevé (même schéma).
    declarees = (postes.get("correspondance") or {}).get("feuilles")
    noms = ([d.get("onglet") for d in declarees if isinstance(d, dict)]
            if isinstance(declarees, list) else [])
    origine = {f.onglet: noms[rang] if len(noms) == len(feuillets) and rang < len(noms)
               else f.onglet for rang, f in enumerate(feuillets)}
    onglets_lus = set(origine.values())

    numeros = [p["numero"] for p in postes["postes"]]
    par = ("numero" if feuillets and all("numero" in f.colonnes for f in feuillets)
           and all(numeros) and len(set(numeros)) == len(numeros) else "ligne")
    bpu = controle["type"] == "BPU"
    lignes_controle = {ligne["poste"]: ligne for ligne in controle["lignes"]}

    # Lignes de la copie : les postes par numéro sinon par numéro de ligne, les
    # lignes de totaux par leur libellé (sinon par numéro de ligne aussi).
    trouves: dict[str, int] = {}
    pris: dict[str, set[int]] = {}
    totaux_copie: list[tuple[_Feuillet, int, dict]] = []
    for f in feuillets:
        lignes = f.lignes
        ranges = range(f.ligne_entete, len(lignes))
        vus = pris[f.onglet] = set()
        postes_onglet = [p for p in postes["postes"] if p["onglet"] == origine[f.onglet]]
        if par == "numero":
            rangs: dict[str, int] = {}
            for r in ranges:
                rangs.setdefault(prix._texte(_cellule(lignes, r, f.colonnes["numero"])), r)
            for p in postes_onglet:
                r = rangs.get(p["numero"])
                if r is not None:
                    trouves[p["id"]] = r
                    vus.add(r)
        else:
            for p in postes_onglet:
                r = p["ligne"] - 1
                if r < len(lignes):
                    trouves[p["id"]] = r
                    vus.add(r)
        candidats = [r for r in ranges if r not in vus]
        for total in (t for t in postes.get("totaux", [])
                      if t["onglet"] == origine[f.onglet]):
            r = None
            if par == "numero":
                libelle = _norm(total["libelle"])
                r = next((c for c in candidats
                          if libelle and _norm(prix._texte(
                              _cellule(lignes, c, f.colonnes["designation"]))) == libelle), None)
            elif total["ligne"] - 1 < len(lignes):
                r = total["ligne"] - 1
            if r is not None:
                candidats.remove(r)
                vus.add(r)
                totaux_copie.append((f, r, total))

    non_calculees = False

    def formule(f: _Feuillet, r: int, original: _Feuillet, rang_origine: int, poste) -> None:
        """La cellule de montant de la copie face à celle du bordereau : une
        formule disparue est bloquante, une formule sans valeur enregistrée une
        alerte (une pour toute la copie)."""
        nonlocal non_calculees
        colonne = f.colonnes.get("montant")
        if colonne is None:
            return
        texte = _cellule(formules.get(f.onglet, []), r, colonne)
        attendue = _cellule(original.lignes, rang_origine, original.colonnes.get("montant"))
        if _est_formule(attendue) and not _est_formule(texte):
            constat("bloquant", "formule_supprimee", poste,
                    f"Cellule {_reference(colonne, r)} : la formule de l'acheteur a disparu "
                    f"(« {attendue} »). Remettez-la.")
        if _est_formule(texte) and _cellule(f.lignes, r, colonne) is None:
            non_calculees = True

    somme_copie = somme_chiffrage = Decimal(0)
    for p in postes["postes"]:
        identifiant = p["id"]
        r = trouves.get(identifiant)
        if r is None:
            if p["onglet"] in onglets_lus:   # un onglet absent est déjà signalé
                constat("bloquant", "ligne_absente", identifiant,
                        f"Poste {identifiant} : ligne absente de la copie.")
            continue
        f = next(f for f in feuillets if origine[f.onglet] == p["onglet"])
        lignes, formules_onglet = f.lignes, formules.get(f.onglet, [])
        texte = prix._texte(_cellule(lignes, r, f.colonnes["designation"]))
        if not any(prix._texte(_cellule(lignes, r, c)) for c in f.colonnes.values()):
            del trouves[identifiant]            # la ligne est là, vide
            constat("bloquant", "ligne_absente", identifiant,
                    f"Poste {identifiant} : ligne absente de la copie.")
            continue
        if _norm(texte) != _norm(p["designation"]):
            constat("bloquant", "trame_modifiee", identifiant,
                    f"Poste {identifiant} : la ligne {r + 1} de la copie porte « {texte} » "
                    f"au lieu de « {p['designation']} ». Ne modifiez pas la trame de l'acheteur.")
        if p["pour_memoire"]:
            continue
        ligne = lignes_controle[identifiant]
        colonne = f.colonnes["prix_unitaire"]
        reference = _reference(colonne, r)
        valeur = _cellule(lignes, r, colonne)
        formule_ = _cellule(formules_onglet, r, colonne)
        lu = None
        if not _remplie(valeur, formule_):
            constat("bloquant", "prix_vide", identifiant,
                    f"Poste {identifiant} : prix unitaire vide (cellule {reference}).")
        else:
            sans_valeur = _est_formule(formule_) and valeur is None
            lu = None if sans_valeur else prix.lire_montant(valeur)
            if lu is None:
                constat("bloquant", "prix_illisible", identifiant,
                        f"Poste {identifiant} : prix unitaire illisible (cellule {reference} : "
                        f"« {formule_ if sans_valeur else prix._texte(valeur)} »). "
                        "Écrivez le prix en nombre.")
            elif _arrondi(_decimal(lu)) == 0:
                constat("bloquant", "prix_nul", identifiant,
                        f"Poste {identifiant} : prix unitaire à 0 € (cellule {reference}). "
                        "Une absence de prix ne peut pas devenir zéro.")
            elif abs(_decimal(lu) - _decimal(ligne["pu_ht"])) >= _TOLERANCE_PU:
                constat("bloquant", "prix_different", identifiant,
                        f"Poste {identifiant} : prix unitaire {_pu_fr(_decimal(lu))} € HT "
                        f"dans la copie, {_pu_fr(_decimal(ligne['pu_ht']))} € HT au chiffrage.")
        pu = None if lu is None else _decimal(lu)
        if "quantite" in f.colonnes and not bpu:
            q = prix.lire_montant(_cellule(lignes, r, f.colonnes["quantite"]))
            if q is None and p.get("forfaitaire") and not prix._texte(
                    _cellule(lignes, r, f.colonnes["quantite"])):
                q = 1        # un forfait sans quantité dans la pièce compte une fois
            if q is None or _decimal(q) != _decimal(ligne["quantite"]):
                lue = (_nombre_fr(q) if q is not None
                       else prix._texte(_cellule(lignes, r, f.colonnes["quantite"])) or "vide")
                constat("bloquant", "quantite_differente", identifiant,
                        f"Poste {identifiant} : quantité {lue} dans la copie, "
                        f"{_nombre_fr(ligne['quantite'])} au chiffrage.")
            elif pu is not None:
                somme_copie += _arrondi(pu * _decimal(q))
            somme_chiffrage += _decimal(ligne["montant_ht"])
        elif f.forfaitaire and not bpu:      # sans colonne des quantités : chaque poste une fois
            if pu is not None:
                somme_copie += _arrondi(pu)
            somme_chiffrage += _decimal(ligne["montant_ht"])
        formule(f, r, origine_par_onglet[p["onglet"]], p["ligne"] - 1, identifiant)
    for f, r, total in totaux_copie:
        formule(f, r, origine_par_onglet[total["onglet"]], total["ligne"] - 1, None)

    # Total affiché : la dernière ligne de totaux, si sa formule a une valeur enregistrée.
    total_affiche = None
    if (not bpu and totaux_copie and postes.get("totaux")
            and totaux_copie[-1][2] is postes["totaux"][-1]):
        f, r, _ = totaux_copie[-1]
        colonne = f.colonnes.get("montant")
        valeur = _cellule(f.lignes, r, colonne)
        if (_est_formule(_cellule(formules.get(f.onglet, []), r, colonne))
                and prix.lire_montant(valeur) is not None):
            total_affiche = _arrondi(_decimal(valeur))
            if total_affiche != _arrondi(somme_copie):
                constat("bloquant", "total_affiche_faux", None,
                        f"Total affiché dans la copie {montant_fr(total_affiche)} € HT, somme "
                        f"des lignes {montant_fr(somme_copie)} € HT.")
    if not bpu and _arrondi(somme_copie) != _arrondi(somme_chiffrage):
        constat("bloquant", "total_different", None,
                f"Total des lignes de la copie {montant_fr(somme_copie)} € HT, total du "
                f"chiffrage {montant_fr(somme_chiffrage)} € HT.")
    if non_calculees:
        constat("alerte", "valeurs_non_calculees", None, _VALEURS_NON_CALCULEES)

    # Prix écrit hors d'un poste : sur une ligne de titre (retrouvée par son
    # libellé, sinon par son numéro de ligne) ou ignorée (par numéro de ligne).
    for f in feuillets:
        lignes, formules_onglet = f.lignes, formules.get(f.onglet, [])
        ranges = range(f.ligne_entete, len(lignes))
        chapitres = [c for c in postes.get("chapitres", [])
                     if c["onglet"] == origine[f.onglet]]
        if par == "numero":
            libelles = {_norm(c["libelle"]) for c in chapitres} - {""}
            candidats = [r for r in ranges if r not in pris[f.onglet] and (
                not (texte := _norm(prix._texte(_cellule(lignes, r, f.colonnes["designation"]))))
                or texte in libelles)]
        else:
            ignorees = [i for i in postes.get("ignorees", [])
                        if i["onglet"] == origine[f.onglet]]
            candidats = [c["ligne"] - 1 for c in chapitres + ignorees
                         if c["ligne"] - 1 < len(lignes)]
        for r in candidats:
            colonne = f.colonnes["prix_unitaire"]
            valeur, formule = _cellule(lignes, r, colonne), _cellule(formules_onglet, r, colonne)
            # Un texte de la trame (« EN EUROS » sous l'en-tête) n'est pas un prix.
            if _est_formule(formule) or prix.lire_montant(valeur) is not None:
                constat("alerte", "prix_hors_poste", None,
                        f"Ligne {r + 1} : un prix est écrit hors d'un poste (« "
                        f"{prix._texte(_cellule(lignes, r, f.colonnes['designation']))} »).")
    remise = livraison.chemin_dossier_lot(dossier, lot)
    if not source.is_relative_to(remise):
        try:
            relatif = remise.relative_to(dossier.resolve()).as_posix()
        except ValueError:
            relatif = str(remise)
        constat("alerte", "hors_remise", None,
                f"La copie n'est pas dans le dossier de remise du lot ({relatif}).")

    ordre = {code: rang for rang, code in enumerate(_ORDRE_CONSTATS_COPIE)}
    rang_poste = {p["id"]: rang for rang, p in enumerate(postes["postes"])}
    constats.sort(key=lambda c: (c["niveau"] != "bloquant", c["poste"] is not None,
                                 rang_poste.get(c["poste"], len(rang_poste)),
                                 ordre.get(c["code"], len(ordre))))
    bloquants = sum(c["niveau"] == "bloquant" for c in constats)
    resultat = {"ok": not bloquants, "fichier": nom, "correspondance_par": par,
                "lignes_verifiees": sum(1 for p in postes["postes"]
                                        if not p["pour_memoire"] and p["id"] in trouves),
                "total_copie_ht": None if bpu else somme_copie, "total_affiche_ht": total_affiche,
                "total_chiffrage_ht": controle["total_ht"], "constats": constats}
    if bloquants:
        pluriel = bloquants > 1
        resultat["erreur"] = (f"La copie du lot {lot} a {bloquants} écart"
                              + ("s bloquants" if pluriel else " bloquant") + " avec le chiffrage.")
    return _nombres(resultat)


def verifier(dossier: Path, lot: str | None, fichier: str | None,
             correspondance: Path | None = None) -> dict:
    """Compare la copie remplie de la pièce de l'acheteur au chiffrage du lot,
    sans rien écrire : le contrôle est refait (sans réécrire `controles.json`),
    la copie est lue avec la correspondance de `postes.json` (ou celle donnée si
    sa mise en page diffère) et ses lignes rangées par numéro de poste, sinon par
    numéro de ligne. Rend le résultat, précédé de `erreur` sur un écart bloquant ;
    code 1 alors."""
    _controler_lot(dossier, lot)
    cible = dossier_lot(dossier, lot)
    source, nom = _piece(dossier, fichier)
    racine = dossier.resolve()
    if source.is_relative_to(racine / "dce"):
        raise espace.Erreur(_PIECE_DCE)
    _exiger_fichiers_du_lot(cible, lot)
    postes = _lire_postes(cible, lot)
    bordereau = postes.get("bordereau")
    if isinstance(bordereau, str) and bordereau and _resoudre(dossier / bordereau) == source:
        raise espace.Erreur(_PIECE_DCE)
    controle = _controle(dossier, lot, cible)
    if controle["bloquant"]:
        points = sum(c["niveau"] == "bloquant" for c in controle["constats"])
        raise espace.Erreur(f"Le contrôle du lot {lot} bloque encore ({points} point"
                            + ("s" if points > 1 else "") + ") : levez-les avant de vérifier "
                            "la pièce.")
    if not (cible / NOM_CLASSEUR).is_file():
        raise espace.Erreur(f"Produisez d'abord le classeur : `remporte chiffrage classeur "
                            f"--lot {lot}`.")
    if _empreinte_classeur(cible) != controle["empreinte"]:
        raise espace.Erreur(f"Le classeur ne reflète plus le chiffrage : relancez "
                            f"`remporte chiffrage classeur --lot {lot}`.")
    return _comparer(dossier, lot, source, nom, postes, controle, correspondance)
