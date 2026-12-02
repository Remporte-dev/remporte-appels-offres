"""Tests du lot 7 du chiffrage : provision estimée par l'assistant (D13) et
bordereau `.xls` (D14).

Le dossier de réponse (espace de travail, lots retenus, bordereau relevé, tarif
importé, fiche avec ses paramètres) vient de la fixture `lot` de
`test_chiffrage_controler.py` ; `choix.json`, `prix-corriges.json` et
`arbitrages-prix.json` sont écrits par le test, comme le ferait l'agent. Le
bordereau `.xls` est la pièce d'exemple de `tests/fixtures/` ; LibreOffice, présent
ou absent, est simulé sur `conversion._trouver_soffice`. Données fictives seulement.

Chaque constat se vérifie par son message exact (singulier et pluriel), son
niveau, son poste (`null` : sans poste), le code retour et l'état de
`controles.json` ; chaque refus, par le code 1 et l'absence d'écriture.
"""

from __future__ import annotations

import io
import os
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook
from test_chiffrage_classeur import (
    CHEMIN_ANCIENS, CHEMIN_CLASSEUR, CHEMIN_CONTROLES, CHEMIN_QUESTIONS, CORRECTIONS_DU_CLASSEUR,
    HYPOTHESE_CHANTIER, HYPOTHESE_REGLAGE, HYPOTHESE_TABLEAU, JUSTIFICATION, PHRASE_BLOCAGE_1,
    arrondi_somme, choix_du_classeur, classeur, classeur_json, classeur_texte, est_date,
    est_montant, grille, montant, montant_fr, ouvrir,
)
from test_chiffrage_controler import (
    AUCUN_ACCORD, CLES_COMPOSANT, CLES_CONTROLES, CLES_RESUME, LIGNES_BORDEREAU, PARAMETRES,
    base_des_prix, choix, choix_nominal, constats, controle, controler, deposer_bordereau,
    ecrire_fiche, ecrire_fichiers_de_l_agent, fiche, lignes_de, lire_controles, provision, refuser,
    relevé, remplacer, verifie_constat,
)
from test_chiffrage_controler import lot as lot
from test_chiffrage_preparer import (
    ENTETE, ONGLET, correspondance, ecrire_json, fabriquer_classeur, preparer,
)
from test_chiffrage_preparer import refuser as refuser_preparer
from test_chiffrage_preparer import reponse as reponse
from test_livraison_lot import empreintes_dossier

from conftest import chemin_fixture
from remporte import conversion, livraison
from remporte.cli import main

# ---------------------------------------------------------------------------
# Données fictives
# ---------------------------------------------------------------------------

PRECISION_ESTIMATION = "Estimé à partir du luminaire LED du tarif et de 0,5 h de pose"
HYPOTHESE_BOITE = "Boîte étanche posée, estimation à confirmer par devis."

AUTEUR = "Camille Exemple"
DATE_ACCORD = "2026-12-01"
DATE_ACCORD_FR = "01/12/2026"

XLS_EXEMPLE = "dpgf-exemple.xls"
DESCRIPTION_CONVERTIE = ("Copie convertie par remporte sans LibreOffice : "
                         "formules de l'acheteur perdues.")


# ---------------------------------------------------------------------------
# Fabriques
# ---------------------------------------------------------------------------

def estimation(montant_ht: float, hypothese: str, *,
               precision: str = PRECISION_ESTIMATION, **complements) -> dict:
    """Composant « provision » d'origine `estimation_assistant` : un montant que
    l'utilisateur n'a pas donné et qui ne vient d'aucun prix de la base."""
    return provision(montant_ht, hypothese, origine="estimation_assistant",
                     precision=precision, **complements)


def phrase(montant: float) -> str:
    """Phrase exacte attendue de l'utilisateur pour un montant estimé donné."""
    return f"Accepter les estimations de l'assistant pour {montant_fr(montant)[:-len(' HT')]} sur ce lot."


def accord_estimations(montant_ht: float, reponse: str | None = None, *,
                       auteur: str = AUTEUR, date_: str = DATE_ACCORD) -> dict:
    """arbitrages-prix.json avec la clé `estimations` (et aucun accord de prix
    imposé) ; sans `reponse`, la phrase exacte pour ce montant."""
    return {"version": 1, "accords": [], "estimations": {
        "montant_ht": montant_ht, "reponse": reponse if reponse is not None else phrase(montant_ht),
        "auteur": auteur, "date": date_}}


def accord_prix_impose(poste: str, prix_impose: float) -> dict:
    return {"poste": poste, "prix_impose_ht": prix_impose,
            "reponse": f"Accepter le PU imposé de {montant_fr(prix_impose)[:-len(' HT')]} pour ce lot.",
            "auteur": AUTEUR, "date": "2026-11-30"}


def attend(n: int, montant: float) -> str:
    """Message de `estimations_sans_accord` : singulier pour 1, pluriel au-delà."""
    return (f"{n} provision{'s' if n > 1 else ''} estimée{'s' if n > 1 else ''} par "
            f"l'assistant, {montant_fr(montant)} au total, "
            f"{'attendent' if n > 1 else 'attend'} l'accord de l'utilisateur. "
            "Présentez-les-lui poste par poste ; s'il les accepte, il écrit « "
            f"{phrase(montant)} » Sinon, retenez les montants qu'il donne "
            "(origine utilisateur).")


def accepte(n: int, montant: float, *, auteur: str = AUTEUR, date_: str = DATE_ACCORD_FR) -> str:
    """Message de `estimations_acceptees` : singulier pour 1, pluriel au-delà."""
    return (f"{n} provision{'s' if n > 1 else ''} estimée{'s' if n > 1 else ''} par "
            f"l'assistant, {montant_fr(montant)} au total, "
            f"acceptée{'s' if n > 1 else ''} par {auteur} le {date_}.")


def ne_vaut_pas(montant: float, motif: str) -> str:
    return (f"l'accord enregistré ne vaut pas pour les estimations de l'assistant "
            f"({montant_fr(montant)}) : {motif}.")


def il_porte_sur(montant: float) -> str:
    return f"il porte sur {montant_fr(montant)}"


def phrase_attendue(montant: float) -> str:
    return f"la phrase attendue est « {phrase(montant)} »"


def choix_estimes() -> dict:
    """Choix nominaux dont la provision de l'installation de chantier est une
    estimation de l'assistant (350 € sur un poste de quantité 1)."""
    return remplacer(choix_nominal(), "1.1", composants=[estimation(350, HYPOTHESE_CHANTIER)])


def soffice(monkeypatch, chemin: str | None) -> None:
    """LibreOffice présent (`chemin` non nul) ou absent, sans dépendre du poste."""
    monkeypatch.setattr(conversion, "_trouver_soffice", lambda: chemin)


def deposer_xls(dossier: Path, nom: str = "DPGF lot 02.xls") -> Path:
    """Pièce d'exemple en .xls déposée sous dce/ du dossier de réponse."""
    ancien = dossier / "dce" / nom
    shutil.copy(chemin_fixture(XLS_EXEMPLE), ancien)
    return ancien


LIGNES_COPIE = [ENTETE, ["1.1", "Prise de courant 16 A", "u", 4, None, "=D2*E2", None]]


def deposer_copie(dossier: Path, nom: str, description: str | None = None) -> Path:
    """Bordereau .xlsx ou .xlsm sous dce/, avec la propriété de document
    `description` donnée (celle qu'écrit une conversion simplifiée)."""
    chemin = fabriquer_classeur(dossier / "dce" / nom, {ONGLET: LIGNES_COPIE})
    if description is not None:
        classeur_xlsx = load_workbook(chemin)
        classeur_xlsx.properties.description = description
        classeur_xlsx.save(chemin)
    return chemin


# ---------------------------------------------------------------------------
# Condition 1 : une estimation sans accord bloque le contrôle, le classeur refuse
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("arbitrages", [
    AUCUN_ACCORD, {"version": 1, "accords": [], "estimations": None}, None,
], ids=["sans clé estimations", "clé estimations null", "sans fichier"])
def test_estimation_sans_accord_bloque_le_controle(lot: Path, capsys, arbitrages):
    """Une provision `estimation_assistant` sans accord : `estimations_sans_accord`
    bloquant, sans poste, message exact au singulier ; code 1, controles.json
    écrit avec `estimations_ht` et `resume.estimations` ; la ligne garde son
    statut (sabotage : ne pas émettre le constat)."""
    code, resultat = controle(capsys, lot, choix_estimes(), accords=arbitrages)
    assert code == 1
    assert resultat["ok"] is False
    assert resultat["erreur"] == "Le chiffrage du lot 02 a 1 contrôle bloquant."
    fichier = lire_controles(lot)
    assert fichier["bloquant"] is True
    verifie_constat(fichier, "estimations_sans_accord", "bloquant", None, attend(1, 350))
    assert fichier["constats"] == [{"niveau": "bloquant", "code": "estimations_sans_accord",
                                    "poste": None, "message": attend(1, 350)}]
    assert fichier["estimations_ht"] == 350.0
    assert fichier["resume"] == {"postes": 10, "chiffres": 9, "pour_memoire": 1,
                                 "provisions": 4, "bloquants": 1, "alertes": 0, "estimations": 1}
    ligne = lignes_de(fichier)["1.1"]
    assert (ligne["statut"], ligne["pu_ht"], ligne["montant_ht"], ligne["provision"]) == (
        "ok", 350.0, 350.0, True)
    assert (fichier["total_ht"], fichier["provisions_ht"]) == (4580.44, 2830.0)


def test_classeur_refuse_avec_une_estimation_sans_accord(lot: Path, capsys):
    """`classeur` refait le contrôle, refuse (code 1) et n'écrit ni classeur ni
    questions ; en JSON, `ok: false`, la phrase et le seul constat bloquant ; en
    texte, la phrase puis le message (sabotage : produire le classeur)."""
    ecrire_fichiers_de_l_agent(lot, choix_estimes(), corrections=CORRECTIONS_DU_CLASSEUR)
    avant = empreintes_dossier(lot)
    code, resultat = classeur_json(capsys, lot)
    assert code == 1
    assert resultat == {"ok": False, "erreur": PHRASE_BLOCAGE_1, "constats": [
        {"niveau": "bloquant", "code": "estimations_sans_accord", "poste": None,
         "message": attend(1, 350)}]}
    fichier = lire_controles(lot)
    assert fichier["bloquant"] is True
    assert not (lot / CHEMIN_CLASSEUR).exists()
    assert not (lot / CHEMIN_QUESTIONS).exists()
    assert not (lot / CHEMIN_ANCIENS).exists()
    apres = empreintes_dossier(lot)
    assert set(apres) - set(avant) == {CHEMIN_CONTROLES}     # seul controles.json est écrit
    assert all(apres[nom] == avant[nom] for nom in avant)
    code, sortie, erreurs = classeur_texte(capsys, lot)
    assert code == 1 and sortie == ""
    assert erreurs == "Erreur : " + PHRASE_BLOCAGE_1 + "\n- " + attend(1, 350) + "\n"
    assert not (lot / CHEMIN_CLASSEUR).exists()


# ---------------------------------------------------------------------------
# Condition 2 : le montant estimé suit la formule
# ---------------------------------------------------------------------------

LIGNES_ESTIMATIONS = [
    ENTETE,                                                               # 1
    ["1.1", "Installation de chantier (fictif)", "u", 2, None, None, None],   # quantité 2
    ["1.2", "Coffret de chantier (fictif)", "u", 3, None, None, None],     # quantité 3
    ["1.3", "Sonnerie de porte (fictif)", "u", "PM", None, None, None],    # pour mémoire
    ["1.4", "Prise de courant 16 A (fictif)", "u", 40, None, None, None],  # retenue 35
    ["1.5", "Réglage et essais (fictif)", "u", 1, None, None, None],       # provision utilisateur
]


def test_estimations_ht_suit_la_formule(lot: Path, capsys):
    """estimations_ht = Σ montant_ht du composant × quantité par ouvrage ×
    quantité retenue du poste, sur les postes non pour mémoire : 100,5 × 1 × 2
    + (10 × 2,5 + 4 × 1) × 3 + 2 × 1 × 35 = 358,00 ; un poste compte une fois
    (`estimations` = 3) ; pour mémoire et provision d'origine utilisateur exclus
    (sabotage : oublier la quantité du poste, 131,50 ; oublier la quantité par
    ouvrage, 313,00 ; compter le pour mémoire, 858,00 ; la quantité du bordereau
    au lieu de la retenue, 368,00)."""
    relevé(capsys, lot, LIGNES_ESTIMATIONS, entete=1)
    donnees = {"version": 1, "choix": [
        choix("1.1", [estimation(100.5, "Installation selon le CCTP, à confirmer par devis.")]),
        choix("1.2", [estimation(10, "Coffret selon le schéma unifilaire, à confirmer par devis.",
                                 quantite_par_ouvrage=2.5),
                      estimation(4, "Peinture du coffret, à confirmer par devis.")]),
        choix("1.3", [estimation(500, "Sonnerie fournie par le lot 01, prix pour mémoire.")]),
        choix("1.4", [estimation(2, "Prise selon le tarif habituel, à confirmer par devis.")],
              quantite=35, origine_quantite="M. Martin le 28/11"),
        choix("1.5", [provision(50, "Essais par un organisme agréé, montant donné par l'utilisateur.")]),
    ]}
    code, resultat = controle(capsys, lot, donnees)
    assert code == 1
    fichier = lire_controles(lot)
    assert fichier["estimations_ht"] == 358.0
    assert fichier["resume"]["estimations"] == 3
    verifie_constat(fichier, "estimations_sans_accord", "bloquant", None, attend(3, 358))
    assert [(c["niveau"], c["code"], c["poste"]) for c in fichier["constats"]] == [
        ("bloquant", "estimations_sans_accord", None),
        ("alerte", "pour_memoire_chiffre", "1.3"),
        ("alerte", "quantite_modifiee", "1.4"),
    ]
    lignes = lignes_de(fichier)
    assert {p: (l["pu_entreprise_ht"], l["montant_ht"], l["quantite"]) for p, l in lignes.items()} == {
        "1.1": (100.5, 201.0, 2), "1.2": (29.0, 87.0, 3), "1.3": (500.0, None, None),
        "1.4": (2.0, 70.0, 35), "1.5": (50.0, 50.0, 1)}
    assert (fichier["total_ht"], fichier["provisions_ht"]) == (408.0, 408.0)
    assert fichier["resume"]["bloquants"] == 1 and fichier["resume"]["alertes"] == 2


def test_choix_inconnu_ou_en_double_ne_compte_pas(lot: Path, capsys):
    """Seul le choix retenu (le premier) d'un poste compte ; un choix pour un
    poste disparu du bordereau non plus : 100 × 1 (1.1, retenue 999 ignorée) +
    7,5 × 2 × 1 (2.3.2) = 115,00, deux postes (sabotage : compter le double,
    1 114,00, ou le poste inconnu, 1 115,00)."""
    donnees = choix_nominal()
    remplacer(donnees, "1.1", composants=[estimation(100, HYPOTHESE_CHANTIER)])
    donnees["choix"].append(choix("1.1", [estimation(999, "Second choix, à ignorer.")]))
    remplacer(donnees, "2.3.2", composants=[
        estimation(7.5, HYPOTHESE_TABLEAU, quantite_par_ouvrage=2)])
    donnees["choix"].append(choix("9.9", [estimation(1000, "Poste disparu du bordereau.")]))
    code, resultat = controle(capsys, lot, donnees)
    assert code == 1
    fichier = lire_controles(lot)
    assert fichier["estimations_ht"] == 115.0
    assert fichier["resume"]["estimations"] == 2
    verifie_constat(fichier, "estimations_sans_accord", "bloquant", None, attend(2, 115))
    assert [(c["niveau"], c["code"], c["poste"]) for c in fichier["constats"]] == [
        ("bloquant", "estimations_sans_accord", None),
        ("bloquant", "choix_en_double", "1.1"),
        ("alerte", "poste_inconnu", "9.9"),
    ]
    assert fichier["resume"]["bloquants"] == 2


def test_estimations_ht_est_arrondi_une_seule_fois_a_la_fin_demi_vers_le_haut(
        lot: Path, capsys):
    """Trois postes de quantité 1 estimés à 10,005, 10,005 et 1,015 € : la somme
    exacte 21,025 € est arrondie une seule fois, au plus proche demi vers le haut
    (21,03) ; la somme des montants arrondis des lignes donnerait 21,04, un
    arrondi au pair 21,02 (sabotage : sommer les montants des lignes, ou arrondir
    en flottant)."""
    relevé(capsys, lot, [ENTETE, *[["1.1", "Article 1 (fictif)", "u", 1, None, None, None],
                                   ["1.2", "Article 2 (fictif)", "u", 1, None, None, None],
                                   ["1.3", "Article 3 (fictif)", "u", 1, None, None, None]]], entete=1)
    donnees = {"version": 1, "choix": [
        choix("1.1", [estimation(10.005, "Estimation article 1, à confirmer par devis.")]),
        choix("1.2", [estimation(10.005, "Estimation article 2, à confirmer par devis.")]),
        choix("1.3", [estimation(1.015, "Estimation article 3, à confirmer par devis.")]),
    ]}
    code, resultat = controle(capsys, lot, donnees)
    assert code == 1
    fichier = lire_controles(lot)
    assert fichier["estimations_ht"] == 21.03
    assert [l["montant_ht"] for l in fichier["lignes"]] == [10.01, 10.01, 1.02]
    assert fichier["total_ht"] == 21.04
    verifie_constat(fichier, "estimations_sans_accord", "bloquant", None, attend(3, 21.03))


def test_bpu_sans_quantite_compte_les_estimations_une_fois(lot: Path, capsys):
    """BPU : pas de quantité, la quantité retenue vaut 1 ; 100 × 1 + 40 × 2,5
    × 1 = 200,00 sur deux postes, aucun montant de ligne, aucun total ; message
    au pluriel et mention des estimations sur la ligne de total en texte."""
    colonnes = {"numero": "A", "designation": "B", "unite": "C", "prix_unitaire": "D"}
    relevé(capsys, lot, [["N°", "Désignation", "Unité", "Prix unitaire HT"],
                         ["1.1", "Câble (fictif)", "ml", None],
                         ["1.2", "Prise (fictif)", "u", None]],
           entete=1, type_="BPU", colonnes=colonnes)
    donnees = {"version": 1, "choix": [
        choix("1.1", [estimation(100, "Câble selon devis du fournisseur.")]),
        choix("1.2", [estimation(40, "Prise selon le tarif habituel.", quantite_par_ouvrage=2.5)]),
    ]}
    code, resultat = controle(capsys, lot, donnees)
    assert code == 1
    fichier = lire_controles(lot)
    assert fichier["estimations_ht"] == 200.0 and fichier["resume"]["estimations"] == 2
    assert fichier["total_ht"] is None and fichier["type"] == "BPU"
    assert [l["montant_ht"] for l in fichier["lignes"]] == [None, None]
    verifie_constat(fichier, "estimations_sans_accord", "bloquant", None, attend(2, 200))
    ecrire_fichiers_de_l_agent(lot, donnees)
    code, texte = controler(capsys, lot, en_json=False)
    assert code == 1
    assert texte.splitlines()[0] == ("Lot 02 : aucun total (BPU sans quantité), dont provisions "
                                     "0,00 € HT, dont estimations de l'assistant 200,00 € HT.")


def test_estimation_sur_un_seul_poste_pour_memoire_n_estime_rien(lot: Path, capsys):
    """Une estimation sur le seul poste pour mémoire : le poste est chiffré
    (alerte `pour_memoire_chiffre`) mais hors estimations — `estimations_ht` = 0,
    aucun constat d'estimation ; une clé `estimations` présente est alors
    ignorée ; la ligne de total n'en parle pas."""
    donnees = choix_nominal()
    donnees["choix"].append(choix("2.2.2", [estimation(500, "Sonnerie fournie par le lot 01.")]))
    for arbitrages in (accord_estimations(999, "n'importe quoi"), AUCUN_ACCORD):
        code, resultat = controle(capsys, lot, donnees, accords=arbitrages)
        assert code == 0, resultat
        assert resultat["estimations_ht"] == 0.0 and resultat["resume"]["estimations"] == 0
        assert [c["code"] for c in resultat["constats"]] == ["pour_memoire_chiffre"]
    ecrire_fichiers_de_l_agent(lot, donnees)
    code, texte = controler(capsys, lot, en_json=False)
    assert code == 0
    assert texte.splitlines()[0] == "Lot 02 : total 4 580,44 € HT, dont provisions 2 830,00 € HT."


# ---------------------------------------------------------------------------
# Condition 3 : accord valide, accords invalides
# ---------------------------------------------------------------------------

def test_un_accord_valide_leve_le_blocage(lot: Path, capsys):
    """Accord valide : plus de bloquant, code 0, alerte `estimations_acceptees`
    sans poste au singulier, exactement (sabotage : accepter un accord dont le
    montant diffère)."""
    code, resultat = controle(capsys, lot, choix_estimes(), accords=accord_estimations(350))
    assert code == 0, resultat
    assert resultat["ok"] is True
    assert resultat["constats"] == [{"niveau": "alerte", "code": "estimations_acceptees",
                                     "poste": None, "message": accepte(1, 350)}]
    assert resultat["estimations_ht"] == 350.0
    assert resultat["resume"]["bloquants"] == 0 and resultat["resume"]["alertes"] == 1
    fichier = lire_controles(lot)
    assert fichier["bloquant"] is False
    assert lignes_de(fichier)["1.1"]["statut"] == "ok"


@pytest.mark.parametrize("arbitrages,motif", [
    (accord_estimations(350.01), il_porte_sur(350.01)),
    (accord_estimations(349.99), il_porte_sur(349.99)),
    (accord_estimations(350, "oui"), phrase_attendue(350)),
    (accord_estimations(350, "D'accord."), phrase_attendue(350)),
    (accord_estimations(350, "Accepter les estimations de l'assistant pour ce lot."),
     phrase_attendue(350)),
    (accord_estimations(350, "Accepter les estimations de l'assistant pour 350,00 € pour ce lot."),
     phrase_attendue(350)),
    (accord_estimations(350, "Accepter le PU imposé de 350,00 € pour ce lot."), phrase_attendue(350)),
    (accord_estimations(350, auteur="  "), "l'auteur manque"),
    (accord_estimations(350, auteur=""), "l'auteur manque"),
], ids=["un centime de plus", "un centime de moins", "oui", "d'accord", "sans montant",
        "mauvais mot de liaison", "phrase de prix imposé", "auteur espaces", "auteur vide"])
def test_accord_estimations_invalide_bloque(lot: Path, capsys, arbitrages: dict, motif: str):
    """Accord présent mais non valide : `accord_estimations_invalide` bloquant,
    sans poste, message exact avec le motif ; aucune alerte d'acceptation, le
    contrôle reste à 1, la ligne garde son statut."""
    code, resultat = controle(capsys, lot, choix_estimes(), accords=arbitrages)
    assert code == 1
    assert resultat["ok"] is False
    verifie_constat(resultat, "accord_estimations_invalide", "bloquant", None,
                    ne_vaut_pas(350, motif))
    assert constats(resultat, "estimations_acceptees") == []
    assert constats(resultat, "estimations_sans_accord") == []
    assert [c["code"] for c in resultat["constats"]] == ["accord_estimations_invalide"]
    assert resultat["estimations_ht"] == 350.0
    assert lignes_de(resultat)["1.1"]["statut"] == "ok"
    assert lire_controles(lot)["bloquant"] is True


@pytest.mark.parametrize("arbitrages,motif", [
    (accord_estimations(350.01, "oui", auteur=""), il_porte_sur(350.01)),
    (accord_estimations(350, "oui", auteur=""), phrase_attendue(350)),
    (accord_estimations(350, auteur=""), "l'auteur manque"),
], ids=["montant avant la phrase et l'auteur", "phrase avant l'auteur", "auteur en dernier"])
def test_motifs_de_l_accord_des_estimations_dans_l_ordre(lot: Path, capsys,
                                                          arbitrages: dict, motif: str):
    """Plusieurs défauts à la fois : le motif rendu est le premier de l'ordre
    montant, phrase, auteur."""
    code, resultat = controle(capsys, lot, choix_estimes(), accords=arbitrages)
    assert code == 1
    verifie_constat(resultat, "accord_estimations_invalide", "bloquant", None,
                    ne_vaut_pas(350, motif))


def test_estimation_modifiee_apres_l_accord_invalide_l_accord(lot: Path, capsys):
    """Accord donné pour 350,00 € puis estimation portée à 400 € : l'accord ne
    vaut plus, il porte sur 350,00 € ; le message cite le montant actuel."""
    code, resultat = controle(capsys, lot, choix_estimes(), accords=accord_estimations(350))
    assert code == 0, resultat
    donnees = remplacer(choix_nominal(), "1.1", composants=[
        estimation(400, HYPOTHESE_CHANTIER)])
    code, resultat = controle(capsys, lot, donnees, accords=accord_estimations(350))
    assert code == 1
    verifie_constat(resultat, "accord_estimations_invalide", "bloquant", None,
                    ne_vaut_pas(400, il_porte_sur(350)))
    assert resultat["estimations_ht"] == 400.0


def test_ordre_des_constats_d_estimations(lot: Path, capsys):
    """Sans poste, ces codes se rangent par l'ordre des codes : après
    `bordereau_modifie` parmi les bloquants, avant `coefficient_bas` parmi les
    alertes ; les constats de poste viennent après."""
    lignes = [list(l) for l in LIGNES_BORDEREAU]
    lignes[6][1] = "Prise de courant 16 A (modifiée par l'acheteur)"
    deposer_bordereau(lot, lignes)
    ecrire_fiche(lot, fiche(**{**PARAMETRES, "coefficient": "0,9"}))
    code, resultat = controle(capsys, lot, choix_estimes())
    assert code == 1
    assert [(c["niveau"], c["code"], c["poste"]) for c in resultat["constats"]] == [
        ("bloquant", "bordereau_modifie", None),
        ("bloquant", "estimations_sans_accord", None),
        ("alerte", "coefficient_bas", None),
    ]
    code, resultat = controle(capsys, lot, choix_estimes(), accords=accord_estimations(350))
    assert code == 1
    assert [(c["niveau"], c["code"], c["poste"]) for c in resultat["constats"]] == [
        ("bloquant", "bordereau_modifie", None),
        ("alerte", "estimations_acceptees", None),
        ("alerte", "coefficient_bas", None),
    ]


# ---------------------------------------------------------------------------
# Condition 4 : tolérance de forme
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("reponse_", [
    "Accepter les estimations de l'assistant pour 2 200,00 € sur ce lot.",
    "accepter les estimations de l’assistant pour 2 200,00 € HT sur ce lot",
    "  ACCEPTER   LES  ESTIMATIONS  DE  L'ASSISTANT  POUR  2200  €  SUR  CE  LOT.  ",
    "Accepter les estimations de l'assistant pour 2200.00 € sur ce lot",
    "Accepter les estimations de l'assistant pour 2 200,00 € sur ce lot.".replace(" ", "\u00a0"),
    "Accepter les estimations de l'assistant pour 2\u202f200,00 € sur ce lot.",
], ids=["phrase exacte", "apostrophe typographique, casse, € HT", "casse et espaces, montant nu",
        "point décimal", "espaces insécables", "espace fine insécable dans le montant"])
def test_tolerance_de_forme_de_la_phrase_d_accord(lot: Path, capsys, reponse_: str):
    """Casse, espaces insécables, point final, `€ HT`, `’`, `2200`, `2 200,00`
    et `2200.00` valent accord : deux postes estimés (350 + 1 850 = 2 200,00 €),
    alerte au pluriel, code 0."""
    donnees = remplacer(choix_estimes(), "2.3.2", composants=[
        estimation(1850, HYPOTHESE_TABLEAU)])
    code, resultat = controle(capsys, lot, donnees, accords=accord_estimations(2200, reponse_))
    assert code == 0, resultat
    assert resultat["estimations_ht"] == 2200.0 and resultat["resume"]["estimations"] == 2
    verifie_constat(resultat, "estimations_acceptees", "alerte", None, accepte(2, 2200))
    assert constats(resultat, niveau="bloquant") == []


def test_montant_de_l_accord_est_compare_au_centime(lot: Path, capsys):
    """`montant_ht` de l'accord vaut `estimations_ht` au centime : 2200, 2200.0
    ou 2200.004 valent 2 200,00 ; 2200.005 vaut 2 200,01 et ne vaut plus."""
    donnees = remplacer(choix_estimes(), "2.3.2", composants=[
        estimation(1850, HYPOTHESE_TABLEAU)])
    for montant_ht in (2200, 2200.0, 2200.004):
        code, resultat = controle(capsys, lot, donnees, accords=accord_estimations(montant_ht))
        assert code == 0, (montant_ht, resultat)
        assert constats(resultat, "accord_estimations_invalide") == []
    code, resultat = controle(capsys, lot, donnees, accords=accord_estimations(2200.005))
    assert code == 1
    verifie_constat(resultat, "accord_estimations_invalide", "bloquant", None,
                    ne_vaut_pas(2200, il_porte_sur(2200.01)))


# ---------------------------------------------------------------------------
# Condition 5 : structure
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("estimations_", [
    "oui", 5, [{"montant_ht": 350}], "None",
], ids=["texte", "nombre", "liste", "chaîne null"])
def test_estimations_non_objet_est_une_erreur_de_structure(lot: Path, capsys, estimations_):
    ecrire_fichiers_de_l_agent(lot, choix_estimes(), accords={"version": 1, "accords": [],
                                                             "estimations": estimations_})
    refuser(capsys, lot, erreur="arbitrages-prix.json, estimations : estimations manquant ou invalide.")


@pytest.mark.parametrize("champ,valeur", [
    ("montant_ht", "91274"), ("montant_ht", None), ("reponse", 5), ("reponse", None),
    ("auteur", 3), ("auteur", None), ("date", "01/12/2026"), ("date", "2026-13-01"),
    ("date", "20261201"),
], ids=["montant texte", "montant absent", "réponse nombre", "réponse absente", "auteur nombre",
        "auteur absent", "date française", "date impossible", "date sans tirets"])
def test_champ_de_estimations_invalide_est_une_erreur_de_structure(lot: Path, capsys,
                                                                   champ: str, valeur):
    ecrire_fichiers_de_l_agent(lot, choix_estimes(), accords=accord_estimations(350) | {
        "estimations": {**accord_estimations(350)["estimations"], champ: valeur}})
    refuser(capsys, lot, erreur=f"arbitrages-prix.json, estimations : {champ} manquant ou invalide.")


def test_champ_manquant_de_estimations_est_une_erreur_de_structure(lot: Path, capsys):
    for champ in ("montant_ht", "reponse", "auteur", "date"):
        accord = accord_estimations(350)["estimations"]
        del accord[champ]
        ecrire_fichiers_de_l_agent(lot, choix_estimes(), accords={"version": 1, "accords": [],
                                                                 "estimations": accord})
        refuser(capsys, lot, erreur=f"arbitrages-prix.json, estimations : {champ} manquant ou invalide.")


def test_la_liste_accords_reste_obligatoire_et_peut_etre_vide(lot: Path, capsys):
    """Avec `estimations` et sans `accords` : la liste manque ; avec `accords`
    vide et un accord des estimations valide : code 0."""
    accord = accord_estimations(350)
    del accord["accords"]
    ecrire_fichiers_de_l_agent(lot, choix_estimes(), accords=accord)
    refuser(capsys, lot, erreur="arbitrages-prix.json : la liste « accords » manque.")
    code, resultat = controle(capsys, lot, choix_estimes(), accords=accord_estimations(350))
    assert code == 0, resultat
    assert [c["code"] for c in resultat["constats"]] == ["estimations_acceptees"]


def test_origine_inconnue_ou_champ_manquant_d_une_estimation(lot: Path, capsys):
    """`estimation_assistant` est une origine reconnue ; toute autre valeur, ou
    un champ obligatoire manquant ou invalide (`montant_ht`, `hypothese`,
    `precision`) : erreur de structure de choix.json, rien écrit."""
    composant = estimation(350, HYPOTHESE_CHANTIER)
    code, resultat = controle(capsys, lot, remplacer(choix_nominal(), "1.1", composants=[composant]))
    assert code == 1                         # origine reconnue : le constat est celui de l'accord
    assert [c["code"] for c in resultat["constats"]] == ["estimations_sans_accord"]
    for cas, erreur in (
        ({**composant, "origine": "estimee"}, "origine"),
        ({**composant, "origine": None}, "origine"),
        ({k: v for k, v in composant.items() if k != "precision"}, "precision"),
        ({k: v for k, v in composant.items() if k != "hypothese"}, "hypothese"),
        ({**composant, "precision": "  "}, "precision"),
        ({**composant, "montant_ht": 0}, "montant_ht"),
        ({**composant, "montant_ht": "350"}, "montant_ht"),
    ):
        ecrire_fichiers_de_l_agent(lot, remplacer(choix_nominal(), "1.1", composants=[cas]))
        refuser(capsys, lot, erreur=f"choix.json, poste 1.1 : {erreur} manquant ou invalide.")


def test_estimation_sans_hypothese_reste_un_constat_et_pas_une_erreur_de_structure(
        lot: Path, capsys):
    composant = estimation(350, "")
    code, resultat = controle(capsys, lot, remplacer(choix_nominal(), "1.1", composants=[composant]))
    assert code == 1
    verifie_constat(resultat, "provision_sans_hypothese", "bloquant", "1.1",
                    "Poste 1.1 : provision sans hypothèse : écrivez ce qu'elle suppose, elle reste "
                    "un prix à confirmer par devis.")
    assert [(c["niveau"], c["code"], c["poste"]) for c in resultat["constats"]] == [
        ("bloquant", "estimations_sans_accord", None),
        ("bloquant", "provision_sans_hypothese", "1.1"),
    ]


# ---------------------------------------------------------------------------
# Condition 6 : controles.json, sortie de controler, JSON de classeur
# ---------------------------------------------------------------------------

def test_controles_json_porte_les_nouvelles_cles_et_le_libelle(lot: Path, capsys):
    """`estimations_ht` au premier niveau, `resume.estimations`, libellé du
    composant « Provision estimée par l'assistant » (les autres champs du
    composant inchangés) ; une provision d'origine utilisateur garde
    « Provision » ; le texte de `controler` termine la ligne de total par la
    mention des estimations, avec ou sans accord."""
    code, resultat = controle(capsys, lot, choix_estimes(), accords=accord_estimations(350))
    assert code == 0, resultat
    fichier = lire_controles(lot)
    assert set(fichier) == CLES_CONTROLES
    assert set(fichier["resume"]) == CLES_RESUME
    assert fichier["estimations_ht"] == 350.0 and fichier["resume"]["estimations"] == 1
    composant = lignes_de(fichier)["1.1"]["composants"][0]
    assert composant == {"type": "provision", "libelle": "Provision estimée par l'assistant",
                         "nature": "provision", "reference": None, "unite": None, "source": None,
                         "date_tarif": None, "prix_source_ht": 350, "quantite_par_ouvrage": 1,
                         "heures": None, "vente_ht": 350, "hypothese": HYPOTHESE_CHANTIER}
    assert set(composant) == CLES_COMPOSANT
    assert lignes_de(fichier)["2.3.2"]["composants"][0]["libelle"] == "Provision"
    assert resultat["estimations_ht"] == fichier["estimations_ht"]
    for accords, bloquant in ((accord_estimations(350), False), (AUCUN_ACCORD, True)):
        ecrire_fichiers_de_l_agent(lot, choix_estimes(), accords=accords)
        code, texte = controler(capsys, lot, en_json=False)
        assert code == (1 if bloquant else 0)
        lignes = texte.splitlines()
        assert lignes[0] == ("Lot 02 : total 4 580,44 € HT, dont provisions 2 830,00 € HT, "
                             "dont estimations de l'assistant 350,00 € HT.")
        if bloquant:
            assert lignes[1:3] == ["À lever avant le classeur :", "- " + attend(1, 350)]
        else:
            assert lignes[1] == "Aucun point bloquant."
            assert lignes[2:4] == ["À vérifier :", "- " + accepte(1, 350)]


def test_controles_json_sans_estimation(lot: Path, capsys):
    """Sans estimation : `estimations_ht` = 0.0 et `resume.estimations` = 0."""
    code, resultat = controle(capsys, lot)
    assert code == 0, resultat
    assert resultat["estimations_ht"] == 0.0 and resultat["resume"]["estimations"] == 0
    assert "estimations de l'assistant" not in controler(capsys, lot, en_json=False)[1].splitlines()[0]


def test_json_de_classeur_porte_estimations_ht(lot: Path, capsys):
    """La sortie JSON de `classeur` gagne `estimations_ht` (0.0 sans estimation,
    le montant avec)."""
    code, resultat = classeur(capsys, lot, accords=accord_estimations(
        999, "Accepter les estimations de l'assistant pour 99,00 € sur ce lot."))
    assert code == 0, resultat
    assert resultat["estimations_ht"] == 0.0          # clé présente mais ignorée : 0,0
    code, resultat = classeur(capsys, lot, choix_estimes(), accords=accord_estimations(350))
    assert code == 0, resultat
    assert resultat["estimations_ht"] == 350.0
    assert resultat["total_ht"] == 4580.44 and resultat["provisions_ht"] == 2830.0


# ---------------------------------------------------------------------------
# Condition 7 : classeur — Source du prix, Statut, Journal
# ---------------------------------------------------------------------------

def test_classeur_source_du_prix_et_statut_d_une_provision_estimee(lot: Path, capsys):
    """Détail : libellé « Provision estimée par l'assistant » et « Source du
    prix » « Estimation de l'assistant, acceptée par <auteur> le JJ/MM/AAAA » ;
    les provisions d'origine utilisateur gardent « Prix à confirmer par devis ».
    Bordereau : statut « Provision estimée par l'assistant : prix à confirmer
    par devis » pour la ligne estimée, « Provision : prix à confirmer par devis »
    pour les autres. Journal : la ligne d'accord des estimations avant les
    corrections (sabotage : écrire « Prix à confirmer par devis » en source)."""
    donnees = remplacer(choix_du_classeur(), "1.1", composants=[estimation(350, HYPOTHESE_CHANTIER)])
    code, resultat = classeur(capsys, lot, donnees, accords=accord_estimations(350))
    assert code == 0, resultat
    assert resultat == {"ok": True, "classeur": CHEMIN_CLASSEUR, "questions": CHEMIN_QUESTIONS,
                        "archive": None, "total_ht": 4580.44, "provisions_ht": 2320.0,
                        "manque_a_gagner_ht": 0.0, "estimations_ht": 350.0, "postes": 10,
                        "questions_acheteur": 1, "alertes": 1}
    classeur_xlsx = ouvrir(lot)
    detail = grille(classeur_xlsx["Détail"], 11)
    assert detail[1] == ["1.1", 1, "Provision estimée par l'assistant", "Provision", None,
                         f"Estimation de l'assistant, acceptée par {AUTEUR} le {DATE_ACCORD_FR}",
                         HYPOTHESE_CHANTIER, 1, 350, None, "=H2*I2"]
    assert detail[8] == ["2.3.2", 1, "Provision", "Provision", None, "Prix à confirmer par devis",
                         HYPOTHESE_TABLEAU, 1, 1850, None, "=H9*I9"]
    bordereau = grille(classeur_xlsx["Bordereau"], 9)
    assert bordereau[1] == ["1.1", "Installation de chantier", "u", 1, arrondi_somme(2), montant(2),
                            None, JUSTIFICATION,
                            "Provision estimée par l'assistant : prix à confirmer par devis"]
    assert bordereau[8] == ["2.3.2", "Tableau électrique général", "u", 1, arrondi_somme(9),
                            montant(9), None, JUSTIFICATION, "Provision : prix à confirmer par devis"]
    journal = grille(classeur_xlsx["Journal"], 6)
    assert len(journal) == 5                              # estimations, C2, C1, Classeur produit
    assert est_date(journal[1][0], date(2026, 12, 1))
    assert journal[1][1:5] == [AUTEUR, "Estimations de l'assistant acceptées", "1 provision", None]
    assert est_montant(journal[1][5], 350.0)
    assert journal[2][2] == "Prix corrigé par l'utilisateur" and est_date(journal[2][0], date(2026, 11, 28))
    assert journal[3][2] == "Prix corrigé par l'utilisateur" and est_date(journal[3][0], date(2026, 11, 30))
    assert journal[4][1:4] == ["remporte", "Classeur produit", "Total HT"]


def test_journal_place_l_accord_des_estimations_apres_les_prix_imposes_et_avant_les_corrections(
        lot: Path, capsys):
    """Un accord de prix imposé (2.1.2 : 48,10 € estimés, imposé 42,50 €), trois
    postes estimés (350 + 48,10 × 12 + 20 = 947,20), une correction utilisée
    (C1) : le Journal lit « PU imposé accepté », puis « Estimations de
    l'assistant acceptées » (3 provisions, 947,20), puis la correction, puis
    `Classeur produit` ; une ligne qui porte une provision estimée en plus d'une
    provision utilisateur prend le statut de l'estimation."""
    donnees = remplacer(choix_du_classeur(), "1.1", composants=[estimation(350, HYPOTHESE_CHANTIER)])
    remplacer(donnees, "2.1.2", composants=[estimation(48.1, HYPOTHESE_BOITE)])
    remplacer(donnees, "2.3.3", composants=[provision(100, HYPOTHESE_REGLAGE),
                                             estimation(20, "Déplacement, à confirmer par devis.")])
    accords = accord_estimations(947.2)
    accords["accords"] = [accord_prix_impose("2.1.2", 42.5)]
    code, resultat = classeur(capsys, lot, donnees, accords=accords)
    assert code == 0, resultat
    assert (resultat["estimations_ht"], resultat["manque_a_gagner_ht"], resultat["alertes"]) == (
        947.2, 67.2, 2)
    classeur_xlsx = ouvrir(lot)
    bordereau = grille(classeur_xlsx["Bordereau"], 9)
    assert bordereau[9][-1] == "Provision estimée par l'assistant : prix à confirmer par devis"
    detail = grille(classeur_xlsx["Détail"], 11)
    assert detail[4][2:6] == ["Provision estimée par l'assistant", "Provision", None,
                              f"Estimation de l'assistant, acceptée par {AUTEUR} le {DATE_ACCORD_FR}"]
    journal = grille(classeur_xlsx["Journal"], 6)
    assert len(journal) == 5
    assert est_date(journal[1][0], date(2026, 11, 30))
    assert journal[1][1:4] == [AUTEUR, "PU imposé accepté", "Poste 2.1.2"]
    assert est_montant(journal[1][4], 48.1) and est_montant(journal[1][5], 42.5)
    assert est_date(journal[2][0], date(2026, 12, 1))
    assert journal[2][1:5] == [AUTEUR, "Estimations de l'assistant acceptées", "3 provisions", None]
    assert est_montant(journal[2][5], 947.2)
    assert journal[3][1:4] == [AUTEUR, "Prix corrigé par l'utilisateur",
                               "Interrupteur va-et-vient étanche posé"]
    assert journal[4][1:4] == ["remporte", "Classeur produit", "Total HT"]
    assert est_montant(journal[4][5], 4580.44)


# ---------------------------------------------------------------------------
# Condition 8 (D14) : bordereau .xls
# ---------------------------------------------------------------------------

def test_preparer_xls_avec_libreoffice_present_demande_la_conversion(reponse: Path, capsys,
                                                                     monkeypatch):
    """LibreOffice présent : message actuel inchangé, code 1, rien écrit."""
    soffice(monkeypatch, "/opt/libreoffice/soffice")
    ancien = deposer_xls(reponse)
    message = (f"Convertissez d'abord le bordereau : `remporte convertir \"{ancien}\" --lot 02`, "
               "puis relevez les postes dans la copie .xlsx.")
    refuser_preparer(capsys, reponse, bordereau=ancien, erreur=message)
    refuser_preparer(capsys, reponse, bordereau=ancien, erreur=message, en_json=False)


def test_preparer_xls_sans_libreoffice_demande_de_l_enregistrer_en_xlsx(reponse: Path, capsys,
                                                                       monkeypatch):
    """LibreOffice absent : code 1, rien écrit, message exact — l'argument tel
    que donné et le dossier du lot (chemin relatif au dossier de réponse rendu
    par `livraison.chemin_dossier_lot`) ; même refus en texte, par chemin
    relatif depuis le dossier de réponse, et avec une correspondance."""
    soffice(monkeypatch, None)
    ancien = deposer_xls(reponse)
    dossier_lot = livraison.chemin_dossier_lot(reponse, "02")
    assert dossier_lot == reponse.resolve() / "reponse" / "Lot 02 - Électricité courants forts"
    relatif = dossier_lot.relative_to(reponse.resolve()).as_posix()
    assert relatif == "reponse/Lot 02 - Électricité courants forts"

    def message(fichier: str) -> str:
        return (f"Le bordereau « {fichier} » est au format Excel 97-2003 et LibreOffice n'est pas "
                "installé : une conversion par remporte perdrait les formules de l'acheteur. "
                "Demandez à l'utilisateur de l'ouvrir dans Excel et de l'enregistrer au format "
                ".xlsx (Fichier, Enregistrer sous, Classeur Excel) dans "
                f"{relatif}, puis relevez les postes dans cette copie.")

    refuser_preparer(capsys, reponse, bordereau=ancien, erreur=message(str(ancien)))
    refuser_preparer(capsys, reponse, bordereau=ancien, erreur=message(str(ancien)), en_json=False)
    corr = ecrire_json(reponse / "corr.json", correspondance())
    refuser_preparer(capsys, reponse, "--correspondance", str(corr), bordereau=ancien,
                     erreur=message(str(ancien)))
    monkeypatch.chdir(reponse)
    relatif_donne = Path("dce/DPGF lot 02.xls")
    refuser_preparer(capsys, reponse, bordereau=relatif_donne, erreur=message(str(relatif_donne)))


def test_conversion_simplifiee_ecrit_la_propriete_description(tmp_path: Path, capsys, monkeypatch):
    """`conversion._xls_vers_xlsx` puis `remporte convertir` (sans LibreOffice)
    écrivent dans le classeur produit la propriété `description` exacte."""
    soffice(monkeypatch, None)
    source = chemin_fixture(XLS_EXEMPLE)
    classeur_xlsx = load_workbook(io.BytesIO(conversion._xls_vers_xlsx(source)))
    assert classeur_xlsx.properties.description == DESCRIPTION_CONVERTIE
    sortie = tmp_path / "dpgf-exemple.xlsx"
    assert main(["convertir", str(source), "--sortie", str(sortie)]) == 0
    assert "conversion simplifiée" in capsys.readouterr().out
    assert load_workbook(sortie).properties.description == DESCRIPTION_CONVERTIE


def test_conversion_par_libreoffice_n_ecrit_aucune_description_et_preparer_accepte_la_copie(
        reponse: Path, tmp_path: Path, capsys, monkeypatch):
    """Par LibreOffice (faux `soffice` qui recopie un classeur propre), la copie
    ne porte aucune `description` et `preparer` l'accepte (aperçu)."""
    if os.name == "nt":
        pytest.skip("le faux soffice est un script à shebang, que Windows n'exécute pas")
    propre = fabriquer_classeur(tmp_path / "propre.xlsx", {ONGLET: LIGNES_COPIE})
    binaires = tmp_path / "bin"
    binaires.mkdir()
    script = binaires / "soffice"
    script.write_text(
        f"#!{sys.executable}\n"
        "import shutil, sys, pathlib\n"
        "args = sys.argv[1:]\n"
        "sortie = pathlib.Path(args[args.index('--outdir') + 1])\n"
        "source = pathlib.Path(args[-1])\n"
        f"shutil.copy({str(propre)!r}, sortie / (source.stem + '.xlsx'))\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(binaires))
    monkeypatch.setattr(conversion, "_CHEMINS_SOFFICE", ())
    ancien = deposer_xls(reponse)
    copie = reponse / "dce" / "DPGF lot 02.xlsx"
    assert main(["convertir", str(ancien), "--sortie", str(copie)]) == 0
    assert "Méthode : LibreOffice" in capsys.readouterr().out
    assert not load_workbook(copie).properties.description
    code, donnees = preparer(capsys, reponse, bordereau=copie)
    assert code == 0 and donnees["releve"] is False


def test_la_copie_simplifiee_est_refusee_meme_apres_une_conversion_par_libreoffice(
        reponse: Path, tmp_path: Path, capsys, monkeypatch):
    """La copie simplifiée du même .xls (LibreOffice ensuite absent) porte la
    description et est refusée par `preparer` ; la copie de LibreOffice, elle,
    reste acceptée."""
    if os.name == "nt":
        pytest.skip("le faux soffice est un script à shebang, que Windows n'exécute pas")
    propre = fabriquer_classeur(tmp_path / "propre.xlsx", {ONGLET: LIGNES_COPIE})
    binaires = tmp_path / "bin"
    binaires.mkdir()
    script = binaires / "soffice"
    script.write_text(
        f"#!{sys.executable}\n"
        "import shutil, sys, pathlib\n"
        "args = sys.argv[1:]\n"
        "sortie = pathlib.Path(args[args.index('--outdir') + 1])\n"
        "source = pathlib.Path(args[-1])\n"
        f"shutil.copy({str(propre)!r}, sortie / (source.stem + '.xlsx'))\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(binaires))
    monkeypatch.setattr(conversion, "_CHEMINS_SOFFICE", ())
    ancien = deposer_xls(reponse)
    copie = reponse / "dce" / "DPGF lot 02.xlsx"
    assert main(["convertir", str(ancien), "--sortie", str(copie)]) == 0
    assert "Méthode : LibreOffice" in capsys.readouterr().out
    code, donnees = preparer(capsys, reponse, bordereau=copie)
    assert code == 0 and donnees["releve"] is False
    marquee = reponse / "dce" / "DPGF lot 02 (2).xlsx"
    monkeypatch.setattr(conversion, "_trouver_soffice", lambda: None)
    assert main(["convertir", str(ancien), "--sortie", str(marquee)]) == 0
    assert "conversion simplifiée" in capsys.readouterr().out
    assert load_workbook(marquee).properties.description == DESCRIPTION_CONVERTIE
    refuser_preparer(capsys, reponse, bordereau=marquee,
                     erreur=f"« {marquee} » est une copie convertie sans LibreOffice : les formules "
                            "de l'acheteur y sont perdues. Demandez à l'utilisateur d'ouvrir le "
                            ".xls d'origine dans Excel et de l'enregistrer au format .xlsx, puis "
                            "relevez les postes dans cette copie.")


@pytest.mark.parametrize("extension", [".xlsx", ".xlsm"], ids=["xlsx", "xlsm"])
def test_preparer_refuse_une_copie_convertie_sans_libreoffice(reponse: Path, capsys,
                                                              extension: str):
    """Un .xlsx ou .xlsm dont la `description` commence par « Copie convertie par
    remporte sans LibreOffice » : code 1, rien écrit, message exact, avec ou
    sans correspondance ; toute autre description est acceptée (sabotage :
    relever une copie marquée)."""
    copie = deposer_copie(reponse, f"DPGF lot 02{extension}", DESCRIPTION_CONVERTIE)
    message = (f"« {copie} » est une copie convertie sans LibreOffice : les formules de "
               "l'acheteur y sont perdues. Demandez à l'utilisateur d'ouvrir le .xls "
               "d'origine dans Excel et de l'enregistrer au format .xlsx, puis relevez les "
               "postes dans cette copie.")
    refuser_preparer(capsys, reponse, bordereau=copie, erreur=message)
    refuser_preparer(capsys, reponse, bordereau=copie, erreur=message, en_json=False)
    corr = ecrire_json(reponse / "corr.json", correspondance())
    refuser_preparer(capsys, reponse, "--correspondance", str(corr), bordereau=copie,
                     erreur=message)
    plus_longue = deposer_copie(reponse, f"DPGF lot 02 (3){extension}",
                                "Copie convertie par remporte sans LibreOffice : annotée ensuite.")
    refuser_preparer(capsys, reponse, bordereau=plus_longue,
                     erreur=message.replace(str(copie), str(plus_longue)))
    autre = deposer_copie(reponse, f"DPGF lot 02 (4){extension}", "Annotations de l'utilisateur")
    code, donnees = preparer(capsys, reponse, bordereau=autre)
    assert code == 0 and donnees["releve"] is False


def test_immutabilite_base_fiche_bordereau_et_fichiers_de_l_agent(lot: Path, capsys, monkeypatch):
    """Avec une estimation, `controler` ne touche ni la base, ni la fiche, ni le
    bordereau, ni les fichiers de l'agent : seul controles.json est écrit."""
    racine = lot.parent.parent
    ecrire_fichiers_de_l_agent(lot, choix_estimes(), accords=accord_estimations(350))
    avant = empreintes_dossier(racine)
    code, _ = controler(capsys, lot)
    assert code == 0
    apres = empreintes_dossier(racine)
    assert set(apres) - set(avant) == {f"DCEs/reponse/{CHEMIN_CONTROLES}"}
    assert all(apres[nom] == avant[nom] for nom in avant)
    assert not base_des_prix(lot).with_name("prix.sqlite-journal").exists()
