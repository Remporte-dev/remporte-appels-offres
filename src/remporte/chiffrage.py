"""Chiffrage d'un lot : relevé des postes du bordereau de l'acheteur.

Le bordereau est de forme libre. L'agent propose une correspondance (onglet,
ligne d'en-tête, colonnes) que le CLI vérifie ; les postes sont ensuite relevés
dans `chiffrage/lot-<ID>/postes.json`. Les fichiers écrits par l'agent
(choix.json, arbitrages-prix.json, prix-corriges.json) ne sont jamais touchés.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from remporte import ecritures, espace, lots, prix

TYPES = ("DPGF", "DQE", "BPU")
_COLONNES = ("numero", "designation", "unite", "quantite", "prix_unitaire", "montant",
             "prix_impose")
_OBLIGATOIRES = {"DPGF": ("designation", "prix_unitaire", "quantite"),
                 "DQE": ("designation", "prix_unitaire", "quantite"),
                 "BPU": ("designation", "prix_unitaire")}
_MOTS_ENTETES = {
    "prix_unitaire": "pu|p u|prix unitaire|prix u|prix",
    "montant": "montant|total|prix total|montant ht",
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
                 "unite_normalisee", "quantite", "pour_memoire", "prix_impose")


@dataclass
class _Feuillet:
    onglet: str
    lignes: list
    ligne_entete: int
    derniere_ligne: int
    colonnes: dict[str, int]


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
        raise espace.Erreur(f"Convertissez d'abord le bordereau : `remporte convertir "
                            f"\"{fichier}\" --lot {lot}`, puis relevez les postes dans la "
                            "copie .xlsx.")
    if extension not in (".xlsx", ".xlsm"):
        raise espace.Erreur(f"Format non pris en charge pour un bordereau : {extension} "
                            "(attendu : .xlsx).")
    return source, source.relative_to(racine).as_posix()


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


def _colonnes(valeurs, onglet: str, largeur: int, type_: str) -> dict[str, int]:
    """Rang (base 0) de chaque colonne désignée, après les refus d'absence et de
    colonne obligatoire."""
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
    for nom in _OBLIGATOIRES[type_]:
        if nom not in colonnes:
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
    colonnes = [_colonnes(f.get("colonnes"), onglet, feuilles[onglet].colonnes, type_)
                for f, onglet in zip(declarees, onglets)]
    for f, cols in zip(declarees, colonnes):
        vues = set()
        for nom in _COLONNES:
            if nom in cols and cols[nom] in vues:
                raise espace.Erreur(f"La colonne {f['colonnes'][nom]} "
                                    "est désignée deux fois.")
            vues.add(cols.get(nom))
    feuillets = []
    for f, onglet, cols in zip(declarees, onglets, colonnes):
        lignes = feuilles[onglet].lignes
        derniere = f.get("derniere_ligne")
        feuillets.append(_Feuillet(
            onglet, lignes, f["ligne_entete"],
            len(lignes) if derniere is None else min(derniere, len(lignes)), cols))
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
            if textes["prix_unitaire"] and not memoire:
                alertes.append(f"Ligne {numero} : la cellule du prix unitaire est déjà remplie "
                               f"dans la pièce de l'acheteur (« {textes['prix_unitaire']} »).")
            unite = textes.get("unite") or None
            normalisee = prix.normaliser_unite(unite) if unite else None
            postes.append({
                "numero": textes.get("numero") or None, "onglet": f.onglet, "ligne": numero,
                "chapitre": chapitre, "designation": designation, "unite": unite,
                "unite_normalisee": normalisee[0] if normalisee else None,
                "quantite": quantite, "pour_memoire": memoire,
                "prix_impose": impose if impose is not None and impose > 0 else None,
            })
    _identifier(postes, alertes, len(feuillets) > 1)
    a_quantifier = [p["id"] for p in postes if p["quantite"] is None and not p["pour_memoire"]]
    return {
        "postes": [{"id": p["id"], **{cle: p[cle] for cle in _CHAMPS_POSTE}} for p in postes],
        "chapitres": chapitres, "totaux": totaux, "ignorees": ignorees, "alertes": alertes,
        "a_quantifier": a_quantifier if type_ != "BPU" else [],
        "unites_inconnues": [{"poste": p["id"], "unite": p["unite"]}
                             for p in postes if p["unite_normalisee"] is None],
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
