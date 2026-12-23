"""Le montant de l'offre en lettres et le total TTC, dans la sortie de `chiffrage controler`.

Le CLI convertit le montant, il ne le confronte pas à l'acte d'engagement : l'agent
reporte la sortie dans l'acte. Le montant en lettres n'est rendu que si le total est
complet et sans contrôle bloquant. Un seul taux de TVA par appel (`--tva`), donné par
l'utilisateur, jamais déduit ; sans `--tva`, seul le hors taxes est rendu.

`lettres.montant_en_lettres` est testée sur un tableau de cas qui porte les pièges de
l'orthographe française ; la sortie de `controler` sur le lot de test de
`test_chiffrage_controler.py` (total 4 580,44 € HT, données fictives).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from test_chiffrage_controler import (
    CHEMIN_CONTROLES, choix_nominal, controle, controler, ecrire_fichiers_de_l_agent,
    lire_controles, refuser, retirer,
)
from test_chiffrage_controler import lot as lot
from test_chiffrage_preparer import reponse as reponse

from remporte import chiffrage, lettres
from remporte.cli import main

# ---------------------------------------------------------------------------
# lettres.montant_en_lettres : le tableau des pièges
# ---------------------------------------------------------------------------

CAS = [
    ("0", "zéro euro"),
    ("0.00", "zéro euro"),
    ("0.01", "zéro euro et un centime"),                 # un centime
    ("0.02", "zéro euro et deux centimes"),
    ("1", "un euro"),
    ("1.01", "un euro et un centime"),
    ("2", "deux euros"),
    ("16", "seize euros"),
    ("17", "dix-sept euros"),
    ("21", "vingt et un euros"),
    ("22", "vingt-deux euros"),
    ("31", "trente et un euros"),
    ("61", "soixante et un euros"),
    ("70", "soixante-dix euros"),
    ("71", "soixante et onze euros"),
    ("72", "soixante-douze euros"),
    ("77", "soixante-dix-sept euros"),
    ("80", "quatre-vingts euros"),                       # s final
    ("81", "quatre-vingt-un euros"),                     # plus de s, pas de « et »
    ("90", "quatre-vingt-dix euros"),
    ("91", "quatre-vingt-onze euros"),
    ("99", "quatre-vingt-dix-neuf euros"),
    ("100", "cent euros"),
    ("101", "cent un euros"),
    ("180", "cent quatre-vingts euros"),
    ("200", "deux cents euros"),                         # s final
    ("201", "deux cent un euros"),                       # plus de s
    ("999", "neuf cent quatre-vingt-dix-neuf euros"),
    ("1000", "mille euros"),                             # jamais « un mille »
    ("1001", "mille un euros"),
    ("1100", "mille cent euros"),
    ("2000", "deux mille euros"),
    ("2200", "deux mille deux cents euros"),
    ("80000", "quatre-vingt mille euros"),               # pas de s devant mille
    ("200000", "deux cent mille euros"),                 # pas de s devant mille
    ("200001", "deux cent mille un euros"),
    ("999999", "neuf cent quatre-vingt-dix-neuf mille neuf cent quatre-vingt-dix-neuf euros"),
    ("1000000", "un million d'euros"),                   # d'euros
    ("1000001", "un million un euros"),
    ("1200000", "un million deux cent mille euros"),
    ("2000000", "deux millions d'euros"),
    ("80000000", "quatre-vingts millions d'euros"),      # s devant million, nom
    ("200000000", "deux cents millions d'euros"),
    ("1000000000", "un milliard d'euros"),
    ("1000001000", "un milliard mille euros"),
    ("4580.44", "quatre mille cinq cent quatre-vingts euros et quarante-quatre centimes"),
    ("1234.56", "mille deux cent trente-quatre euros et cinquante-six centimes"),
    ("80.80", "quatre-vingts euros et quatre-vingts centimes"),
    ("0.99", "zéro euro et quatre-vingt-dix-neuf centimes"),
    ("1000.00", "mille euros"),                          # zéro centime : rien d'écrit
    ("1000000.50", "un million d'euros et cinquante centimes"),
    ("0.005", "zéro euro et un centime"),                # demi-centime : arrondi vers le haut
    ("0.004", "zéro euro"),
    ("1.375", "un euro et trente-huit centimes"),
    ("1.365", "un euro et trente-sept centimes"),
]


@pytest.mark.parametrize("montant, attendu", CAS)
def test_montant_en_lettres(montant, attendu):
    assert lettres.montant_en_lettres(Decimal(montant)) == attendu
    assert lettres.montant_en_lettres(float(montant)) == attendu


def test_un_montant_hors_limites_n_est_pas_ecrit():
    assert lettres.montant_en_lettres(None) is None
    assert lettres.montant_en_lettres(Decimal("-0.01")) is None
    assert lettres.montant_en_lettres(Decimal("-5")) is None
    assert lettres.montant_en_lettres(Decimal("999999999999.99")) is not None
    assert lettres.montant_en_lettres(Decimal("1000000000000")) is None


def test_chaque_entier_de_0_a_999_donne_un_mot_sans_blanc_double():
    for n in range(1000):
        texte = lettres.montant_en_lettres(Decimal(n))
        assert texte == texte.strip() and "  " not in texte, n
        assert texte.endswith("euro" if n < 2 else "euros"), (n, texte)


# ---------------------------------------------------------------------------
# chiffrage.montants_en_lettres : les règles de rendu
# ---------------------------------------------------------------------------

def total(ht, complet=True, bloquant=False):
    return {"total_ht": ht, "total_complet": complet, "bloquant": bloquant}


def test_ttc_arrondi_au_demi_centime_vers_le_haut():
    champs = chiffrage.montants_en_lettres(total(1.25), Decimal("10"))
    assert champs == {"total_ht_en_lettres": "un euro et vingt-cinq centimes",
                      "taux_tva_pct": 10.0, "total_ttc": 1.38,
                      "total_ttc_en_lettres": "un euro et trente-huit centimes"}   # 1,375


def test_sans_taux_seul_le_hors_taxes_est_rendu():
    assert chiffrage.montants_en_lettres(total(80.0)) == {
        "total_ht_en_lettres": "quatre-vingts euros"}


@pytest.mark.parametrize("complet, bloquant", [(False, False), (True, True), (False, True)])
def test_total_partiel_ou_bloque_n_est_jamais_ecrit_en_lettres(complet, bloquant):
    champs = chiffrage.montants_en_lettres(total(100.0, complet, bloquant), Decimal("20"))
    assert champs["total_ht_en_lettres"] is None
    assert champs["total_ttc_en_lettres"] is None
    assert champs["total_ttc"] == 120.0              # le chiffre reste, comme `total_ht`


def test_total_absent_rien_n_est_rendu():
    assert chiffrage.montants_en_lettres(total(None), Decimal("20")) == {
        "total_ht_en_lettres": None, "taux_tva_pct": 20.0, "total_ttc": None,
        "total_ttc_en_lettres": None}


# ---------------------------------------------------------------------------
# La sortie de `chiffrage controler`
# ---------------------------------------------------------------------------

def controler_tva(capsys, dossier: Path, tva: str, *, en_json: bool = True):
    argv = ["chiffrage", "controler", "--lot", "02", "--dossier", str(dossier), "--tva", tva]
    code = main(argv + (["--json"] if en_json else []))
    brut = capsys.readouterr()
    assert brut.err == "", brut.err
    return code, (json.loads(brut.out) if en_json else brut.out)


def test_sans_tva_le_total_hors_taxes_est_en_lettres_et_rien_d_autre(lot: Path, capsys):
    code, donnees = controle(capsys, lot)
    assert code == 0, donnees
    assert donnees["total_ht_en_lettres"] == (
        "quatre mille cinq cent quatre-vingts euros et quarante-quatre centimes")
    assert not {"taux_tva_pct", "total_ttc", "total_ttc_en_lettres"} & set(donnees)


def test_avec_tva_le_total_ttc_et_son_taux(lot: Path, capsys):
    ecrire_fichiers_de_l_agent(lot)
    code, donnees = controler_tva(capsys, lot, "20")
    assert code == 0, donnees
    assert donnees["total_ht"] == 4580.44
    assert donnees["taux_tva_pct"] == 20.0
    assert donnees["total_ttc"] == 5496.53                          # 5 496,528
    assert donnees["total_ttc_en_lettres"] == (
        "cinq mille quatre cent quatre-vingt-seize euros et cinquante-trois centimes")
    assert donnees["total_ht_en_lettres"] == (
        "quatre mille cinq cent quatre-vingts euros et quarante-quatre centimes")


@pytest.mark.parametrize("texte, taux, ttc", [
    ("5,5", 5.5, 4832.36),          # 4 832,3642
    ("5.5", 5.5, 4832.36),
    ("10 %", 10.0, 5038.48),        # 5 038,484
    ("0", 0.0, 4580.44),
    ("  20  ", 20.0, 5496.53),
])
def test_formes_du_taux(lot: Path, capsys, texte, taux, ttc):
    ecrire_fichiers_de_l_agent(lot)
    code, donnees = controler_tva(capsys, lot, texte)
    assert code == 0, donnees
    assert (donnees["taux_tva_pct"], donnees["total_ttc"]) == (taux, ttc)


@pytest.mark.parametrize("texte", ["", "vingt", "-5", "100", "150", "20,555", "1e2", "20 20",
                                   "5,", "%"])
def test_taux_invalide_est_refuse_sans_rien_ecrire(lot: Path, capsys, texte):
    ecrire_fichiers_de_l_agent(lot)
    refuser(capsys, lot, "--tva", texte,
            erreur=f"Taux de TVA invalide : {texte} (attendu : un pourcentage de 0 à 99,99, "
                   "par exemple 20 ou 5,5).")


def test_le_fichier_des_controles_ne_change_pas(lot: Path, capsys):
    ecrire_fichiers_de_l_agent(lot)
    controler_tva(capsys, lot, "20")
    fichier = lire_controles(lot)
    assert not {"total_ht_en_lettres", "taux_tva_pct", "total_ttc",
                "total_ttc_en_lettres"} & set(fichier)
    assert (lot / CHEMIN_CONTROLES).is_file()


def test_controle_bloquant_aucune_ecriture_en_lettres(lot: Path, capsys):
    """Un poste sans prix : total incomplet et contrôle bloquant."""
    ecrire_fichiers_de_l_agent(lot, retirer(choix_nominal(), "2.3.4"))
    code, donnees = controler_tva(capsys, lot, "20")
    assert code == 1
    assert donnees["total_complet"] is False
    assert donnees["total_ht_en_lettres"] is None
    assert donnees["total_ttc_en_lettres"] is None
    assert donnees["total_ttc"] == round(donnees["total_ht"] * 1.2, 2)


def test_sortie_texte(lot: Path, capsys):
    ecrire_fichiers_de_l_agent(lot)
    code, texte = controler(capsys, lot, en_json=False)
    assert code == 0
    assert ("Total HT en lettres : quatre mille cinq cent quatre-vingts euros et "
            "quarante-quatre centimes.") in texte.splitlines()
    assert not [ligne for ligne in texte.splitlines() if ligne.startswith("Total TTC")]
    code, texte = controler_tva(capsys, lot, "5,5", en_json=False)
    assert code == 0
    assert ("Total TTC à 5,5 % : 4 832,36 €, en lettres : quatre mille huit cent trente-deux "
            "euros et trente-six centimes.") in texte.splitlines()
    code, texte = controler_tva(capsys, lot, "20", en_json=False)
    assert "Total TTC à 20 % : 5 496,53 €, en lettres : " in texte
