"""Tests du DPGF à prix global forfaitaire : un poste sans colonne des quantités.

Le caractère forfaitaire se déclare dans la correspondance (`forfaitaire: true` sur la
feuille) ; il ne se déduit jamais de l'absence d'une colonne ni d'un mot de la
désignation. Sur une feuille forfaitaire, chaque poste compte une fois. Dans un
bordereau mixte (colonne des quantités présente), une ligne sans quantité n'est
forfaitaire que si son unité est un forfait.

La chaîne `preparer`, `controler`, `classeur` et `verifier` est rejouée sur des
bordereaux fabriqués par openpyxl (données fictives), comme dans les autres tests de
chiffrage.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_chiffrage_classeur import classeur_json
from test_chiffrage_controler import (
    PARAMETRES, choix, controler, ecrire_fichiers_de_l_agent, ecrire_fiche, fiche, provision,
)
from test_chiffrage_preparer import (
    CANDIDATS, correspondance, deposer_bordereau, ecrire_json, feuille, lire_postes, poste,
    preparer, refuser,
)
from test_chiffrage_preparer import reponse as reponse
from test_chiffrage_verifier import (
    CHEMIN_BORDEREAU, NOM_COPIE, copie_remplie, modifier, verifier,
)

from remporte.cli import main

# ---------------------------------------------------------------------------
# Bordereaux de test
# ---------------------------------------------------------------------------

# DPGF forfaitaire : A numéro, B désignation, C unité, D prix unitaire, E montant.
COLONNES_FORFAIT = {"numero": "A", "designation": "B", "unite": "C",
                    "prix_unitaire": "D", "montant": "E"}
ENTETE_FORFAIT = ["N°", "Désignation des ouvrages", "Unité", "Prix unitaire HT", "Montant HT"]
LIGNES_FORFAIT = [
    ["Lot 02 — prix global et forfaitaire (fictif)", None, None, None, None],     # 1 titre
    ENTETE_FORFAIT,                                                               # 2 en-tête
    ["1.1", "Installation de chantier", "ft", None, "=D3"],                       # 3
    ["1.2", "Câblage et raccordements, hors forfait éclairage", "ft", None, "=D4"],  # 4
    ["1.3", "Essais et mise en service", "ft", None, "=D5"],                      # 5
    ["1.4", "Dépose de l'ancien tableau (pour mémoire)", None, None, None],       # 6
    [None, "Total HT", None, None, "=SUM(E3:E5)"],                                # 7
]

# DPGF mixte : la colonne des quantités (D) existe ; une ligne sans quantité a un forfait
# pour unité, une autre n'a ni quantité ni unité de forfait.
LIGNES_MIXTE = [
    ["Lot 02 — bordereau mixte (fictif)", None, None, None, None, None, None],    # 1 titre
    ["N°", "Désignation des ouvrages", "Unité", "Quantité", "Prix unitaire HT",
     "Montant HT", "Prix imposé HT"],                                             # 2 en-tête
    ["2.1", "Mise en service (forfait)", "ft", None, None, "=D3*E3", None],       # 3 forfait
    ["2.2", "Luminaire hors forfait", "u", 5, None, "=D4*E4", None],              # 4 quantité
    ["2.3", "Réglage des protections", "u", None, None, "=D5*E5", None],          # 5 à quantifier
]

PRIX_FORFAIT = {"1.1": 1000.0, "1.2": 2500.0, "1.3": 300.0}
TOTAL_FORFAIT = 3800.0


def corr(dossier: Path, colonnes: dict, **complements) -> Path:
    return ecrire_json(dossier / "corr-bordereau.json", correspondance(
        feuilles=[feuille(colonnes=colonnes, **complements)]))


def relever(capsys, dossier: Path, lignes: list, colonnes: dict, **complements) -> dict:
    bordereau = deposer_bordereau(dossier, lignes)
    code, sortie = preparer(capsys, dossier, "--correspondance",
                            str(corr(dossier, colonnes, **complements)), bordereau=bordereau)
    assert code == 0, sortie
    return sortie


def provisions(**montants: float) -> dict:
    """Choix de l'agent : une provision par poste (identifiant `p1_1` pour `1.1`)."""
    return {"version": 1, "choix": [
        choix(poste_.replace("_", "."), [provision(montant, "Forfait selon le CCTP, à confirmer.")])
        for poste_, montant in (( cle[1:], valeur) for cle, valeur in montants.items())
    ]}


# ---------------------------------------------------------------------------
# preparer
# ---------------------------------------------------------------------------

def test_feuille_forfaitaire_chaque_poste_compte_une_fois(reponse: Path, capsys):
    sortie = relever(capsys, reponse, LIGNES_FORFAIT, COLONNES_FORFAIT, forfaitaire=True)
    assert sortie["a_quantifier"] == []
    assert sortie["alertes"] == []
    assert sortie["unites_inconnues"] == []
    postes = lire_postes(reponse)["postes"]
    assert postes == [
        poste("1.1", 3, "Installation de chantier", unite="ft", unite_normalisee="forfait",
              quantite=1, forfaitaire=True),
        poste("1.2", 4, "Câblage et raccordements, hors forfait éclairage", unite="ft",
              unite_normalisee="forfait", quantite=1, forfaitaire=True),
        poste("1.3", 5, "Essais et mise en service", unite="ft", unite_normalisee="forfait",
              quantite=1, forfaitaire=True),
        poste("1.4", 6, "Dépose de l'ancien tableau (pour mémoire)", pour_memoire=True),
    ]
    # La correspondance validée est conservée telle quelle dans postes.json.
    assert lire_postes(reponse)["correspondance"]["feuilles"][0]["forfaitaire"] is True


def test_sans_declaration_le_refus_de_la_colonne_des_quantites_reste(reponse: Path, capsys):
    bordereau = deposer_bordereau(reponse, LIGNES_FORFAIT)
    for complements in ({}, {"forfaitaire": False}):
        refuser(capsys, reponse, "--correspondance", str(corr(reponse, COLONNES_FORFAIT,
                                                               **complements)),
                bordereau=bordereau, erreur="Colonne obligatoire manquante : quantite.")


def test_declaration_forfaitaire_et_colonne_des_quantites_sont_refusees(reponse: Path, capsys):
    bordereau = deposer_bordereau(reponse, LIGNES_MIXTE)
    refuser(capsys, reponse, "--correspondance",
            str(corr(reponse, CANDIDATS, forfaitaire=True)), bordereau=bordereau,
            erreur="Feuille forfaitaire : ne désignez pas de colonne des quantités "
                   "(onglet DPGF).")


@pytest.mark.parametrize("valeur", ["oui", 1, None])
def test_declaration_forfaitaire_doit_etre_un_booleen(reponse: Path, capsys, valeur):
    bordereau = deposer_bordereau(reponse, LIGNES_FORFAIT)
    refuser(capsys, reponse, "--correspondance",
            str(corr(reponse, COLONNES_FORFAIT, forfaitaire=valeur)), bordereau=bordereau,
            erreur="Feuille forfaitaire invalide dans l'onglet DPGF (attendu : true ou false).")


def test_un_bpu_ne_peut_pas_etre_forfaitaire(reponse: Path, capsys):
    bordereau = deposer_bordereau(reponse, LIGNES_FORFAIT)
    ecrire_json(reponse / "corr-bordereau.json", correspondance(
        type_="BPU", feuilles=[feuille(colonnes=COLONNES_FORFAIT, forfaitaire=True)]))
    refuser(capsys, reponse, "--correspondance", str(reponse / "corr-bordereau.json"),
            bordereau=bordereau,
            erreur="Un BPU n'a pas de quantités : l'onglet DPGF ne peut pas être forfaitaire.")


def test_bordereau_mixte_une_ligne_sans_quantite_n_est_forfaitaire_que_par_son_unite(
        reponse: Path, capsys):
    sortie = relever(capsys, reponse, LIGNES_MIXTE, CANDIDATS)
    assert sortie["a_quantifier"] == ["2.3"]
    postes = {p["id"]: p for p in lire_postes(reponse)["postes"]}
    assert (postes["2.1"]["forfaitaire"], postes["2.1"]["quantite"]) == (True, 1)
    # « hors forfait » dans la désignation n'écarte ni ne qualifie aucun poste.
    assert (postes["2.2"]["forfaitaire"], postes["2.2"]["quantite"]) == (False, 5)
    assert (postes["2.3"]["forfaitaire"], postes["2.3"]["quantite"]) == (False, None)


def test_la_designation_ne_decide_jamais_du_forfait(reponse: Path, capsys):
    """Ligne 4 du DPGF forfaitaire : « hors forfait » dans la désignation, relevée comme
    les autres ; elle compte une fois, le CLI ne l'écarte pas."""
    relever(capsys, reponse, LIGNES_FORFAIT, COLONNES_FORFAIT, forfaitaire=True)
    ids = [p["id"] for p in lire_postes(reponse)["postes"]]
    assert "1.2" in ids


# ---------------------------------------------------------------------------
# La chaîne : controler, classeur, verifier
# ---------------------------------------------------------------------------

@pytest.fixture()
def forfait(reponse: Path, capsys) -> Path:
    """Lot 02 forfaitaire relevé, fiche écrite, trois provisions de l'agent."""
    relever(capsys, reponse, LIGNES_FORFAIT, COLONNES_FORFAIT, forfaitaire=True)
    ecrire_fiche(reponse, fiche(**PARAMETRES))
    ecrire_fichiers_de_l_agent(reponse, provisions(p1_1=1000, p1_2=2500, p1_3=300))
    capsys.readouterr()
    return reponse


def test_controler_compte_chaque_poste_une_fois_et_alerte_sans_bloquer(forfait: Path, capsys):
    code, controles = controler(capsys, forfait)
    assert code == 0, controles
    assert controles["total_ht"] == TOTAL_FORFAIT
    assert controles["total_complet"] is True
    lignes = {ligne["poste"]: ligne for ligne in controles["lignes"]}
    assert {p: (l["quantite"], l["montant_ht"]) for p, l in lignes.items() if p in PRIX_FORFAIT} \
        == {p: (1, montant) for p, montant in PRIX_FORFAIT.items()}
    alertes = [c for c in controles["constats"] if c["code"] == "lot_sans_quantites"]
    assert alertes == [{
        "niveau": "alerte", "code": "lot_sans_quantites", "poste": None,
        "message": "Chiffrage sans quantités : 3 postes forfaitaires sur 4, comptés une fois "
                   "chacun."}]
    assert not [c for c in controles["constats"] if c["niveau"] == "bloquant"]


def test_une_quantite_choisie_par_l_agent_sur_un_forfait_est_signalee(forfait: Path, capsys):
    donnees = provisions(p1_1=1000, p1_2=2500, p1_3=300)
    donnees["choix"][0].update(quantite=2, origine_quantite="Deux tableaux au CCTP")
    ecrire_fichiers_de_l_agent(forfait, donnees)
    code, controles = controler(capsys, forfait)
    assert code == 0, controles
    assert [c["message"] for c in controles["constats"] if c["code"] == "quantite_modifiee"] == [
        "Poste 1.1 : quantité retenue 2 au lieu de 1 au bordereau (Deux tableaux au CCTP)."]
    assert controles["total_ht"] == TOTAL_FORFAIT + 1000


def test_classeur_et_verification_de_la_copie_forfaitaire(forfait: Path, capsys):
    code, resultat = classeur_json(capsys, forfait)
    assert code == 0, resultat
    assert main(["livraison", "dossier", "--lot", "02", "--dossier", str(forfait)]) == 0
    capsys.readouterr()
    fichier = copie_remplie(forfait, bordereau="dce/DPGF lot 02.xlsx", colonne_pu="D",
                            nom="DPGF lot 02.xlsx")
    code, verification = verifier(capsys, forfait, fichier)
    assert code == 0, verification
    assert verification["total_copie_ht"] == TOTAL_FORFAIT
    assert verification["total_chiffrage_ht"] == TOTAL_FORFAIT
    assert verification["lignes_verifiees"] == 3
    assert [c["niveau"] for c in verification["constats"] if c["niveau"] == "bloquant"] == []


def test_verifier_voit_un_prix_modifie_dans_la_copie_forfaitaire(forfait: Path, capsys):
    classeur_json(capsys, forfait)
    assert main(["livraison", "dossier", "--lot", "02", "--dossier", str(forfait)]) == 0
    capsys.readouterr()
    fichier = copie_remplie(forfait, bordereau="dce/DPGF lot 02.xlsx", colonne_pu="D",
                            nom="DPGF lot 02.xlsx")
    modifier(fichier, D4=2501.0)
    code, verification = verifier(capsys, forfait, fichier)
    assert code == 1, verification
    bloquants = {(c["code"], c["poste"]) for c in verification["constats"]
                 if c["niveau"] == "bloquant"}
    assert bloquants == {("prix_different", "1.2"), ("total_different", None)}
    assert verification["total_copie_ht"] == TOTAL_FORFAIT + 1


def test_bordereau_mixte_verifie_sans_quantite_dans_la_copie(reponse: Path, capsys):
    """Un forfait sans quantité dans la pièce de l'acheteur compte une fois : la copie
    qui la laisse vide ne produit pas de `quantite_differente`."""
    relever(capsys, reponse, [ligne for ligne in LIGNES_MIXTE if ligne[0] != "2.3"],
            CANDIDATS)
    ecrire_fiche(reponse, fiche(**PARAMETRES))
    ecrire_fichiers_de_l_agent(reponse, {"version": 1, "choix": [
        choix("2.1", [provision(400, "Mise en service selon le CCTP.")]),
        choix("2.2", [provision(100, "Luminaire fourni posé, à confirmer par devis.")]),
    ]})
    code, controles = controler(capsys, reponse)
    assert code == 0, controles
    assert controles["total_ht"] == 400 + 5 * 100
    classeur_json(capsys, reponse)
    assert main(["livraison", "dossier", "--lot", "02", "--dossier", str(reponse)]) == 0
    capsys.readouterr()
    fichier = copie_remplie(reponse, bordereau="dce/DPGF lot 02.xlsx", nom="DPGF lot 02.xlsx")
    code, verification = verifier(capsys, reponse, fichier)
    assert code == 0, verification
    assert verification["total_copie_ht"] == 900.0
    assert not [c for c in verification["constats"] if c["code"] == "quantite_differente"]
