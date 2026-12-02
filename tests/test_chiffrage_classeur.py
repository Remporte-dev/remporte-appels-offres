"""Tests de `remporte chiffrage classeur` : le classeur `chiffrage.xlsx` et
`questions-acheteur.md`.

Le dossier de réponse (espace de travail, lots retenus, bordereau relevé, tarif
importé, fiche avec ses paramètres) vient de la fixture `lot` de
`test_chiffrage_controler.py` ; `choix.json`, `prix-corriges.json` et
`arbitrages-prix.json` sont écrits par le test, comme le ferait l'agent. Données
fictives seulement.

Le classeur se lit par openpyxl avec `data_only=False` (les formules, jamais des
valeurs calculées) ; un petit évaluateur de formules écrit ici recalcule en
Python, au centime, ce qu'Excel ou LibreOffice calculeraient, et le compare au
total de `controles.json`. Chaque refus vérifie le code 1, le message exact et
que rien n'est écrit.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter
from test_chiffrage_controler import (
    AUCUN_ACCORD, CABLE, CORRECTIONS, DATE_TARIF, JUSTIFICATION, LIGNES_BASE, POSTES,
    PRECISION, TARIF, accord, base_des_prix, choisir_lots, choix, choix_nominal, constats,
    ecrire_fiche, ecrire_fichiers_de_l_agent, espace_de, fiche, importer, lignes_de,
    lire_controles, pose, prix, prix_corrige, provision, remplacer, retirer, relevé,
)
from test_chiffrage_controler import lot as lot
from test_chiffrage_preparer import ENTETE, ecrire_json
from test_chiffrage_preparer import reponse as reponse
from test_livraison_lot import empreinte, empreintes_dossier

from remporte.cli import main

# ---------------------------------------------------------------------------
# Emplacements, feuilles, formules attendues
# ---------------------------------------------------------------------------

DOSSIER_LOT = "chiffrage/lot-02"
CHEMIN_BORDEREAU = "dce/DPGF lot 02.xlsx"
CHEMIN_CLASSEUR = f"{DOSSIER_LOT}/chiffrage.xlsx"
CHEMIN_QUESTIONS = f"{DOSSIER_LOT}/questions-acheteur.md"
CHEMIN_ANCIENS = f"{DOSSIER_LOT}/anciens"
CHEMIN_CONTROLES = f"{DOSSIER_LOT}/controles.json"
NOM_ARCHIVE = r"chiffrage-\d{8}-\d{6}\.xlsx"

FEUILLES = ["Paramètres", "Détail", "Bordereau", "Hypothèses", "Journal"]
ENTETES = {
    "Paramètres": ["Paramètre", "Valeur"],
    "Détail": ["Poste", "Composant", "Désignation", "Nature", "Référence", "Source du prix",
               "Hypothèse", "Quantité par ouvrage", "Prix source HT", "Heures",
               "Prix de vente HT"],
    "Bordereau": ["Poste", "Désignation", "Unité", "Quantité", "Prix unitaire HT",
                  "Montant HT", "Prix imposé HT", "Justification", "Statut"],
    "Hypothèses": ["Identifiant", "Description", "Postes"],
    "Journal": ["Date", "Auteur", "Motif", "Élément modifié", "Ancienne valeur",
                "Nouvelle valeur"],
}

ACHAT_FOURNITURE = "=H{n}*I{n}*(1-'Paramètres'!$B$3/100)*'Paramètres'!$B$4"
ACHAT_FOURNI_POSE = "=H{n}*I{n}*'Paramètres'!$B$4"
VENTE_OU_PROVISION = "=H{n}*I{n}"


def formule_pose(n: int) -> str:
    return f"=J{n}*'Paramètres'!$B$2"


def arrondi_somme(a: int, b: int | None = None) -> str:
    """Prix unitaire d'un poste : arrondi de la somme de ses lignes de Détail."""
    return f"=ROUND(SUM('Détail'!K{a}:K{b or a}),2)"


def montant(n: int) -> str:
    return f"=ROUND(D{n}*E{n},2)"


PHRASE_BLOCAGE_1 = ("Le contrôle du lot 02 bloque encore (1 point) : levez-les puis "
                    "relancez `remporte chiffrage classeur --lot 02`.")
PHRASE_BLOCAGE_2 = ("Le contrôle du lot 02 bloque encore (2 points) : levez-les puis "
                    "relancez `remporte chiffrage classeur --lot 02`.")
SANS_PRIX_2_3_2 = ("Poste 2.3.2 : aucun prix ni provision pour « Tableau électrique "
                   "général ». Une absence de prix ne peut pas devenir zéro.")
SANS_PRIX_2_3_4 = ("Poste 2.3.4 : aucun prix ni provision pour « Réglage des protections "
                   "(déplacement) ». Une absence de prix ne peut pas devenir zéro.")

TITRE_QUESTIONS = "# Questions à l'acheteur – Lot 02"
EXERGUE_QUESTIONS = ("> Préparées pendant le chiffrage. En attendant la réponse, le prix "
                     "suit l'hypothèse indiquée.")
AUCUNE_QUESTION = "Aucune question à l'acheteur pour ce lot."
QUESTION_ESSAIS = "Les essais sont-ils réalisés par le bureau de contrôle ?"
HYPOTHESE_ESSAIS = "Essais réalisés par notre lot."
QUESTION_TABLEAU = "Le tableau est-il fourni par le lot 01 ?"
HYPOTHESE_TABLEAU_QUESTION = "Tableau fourni par notre lot."

HYPOTHESE_CHANTIER = "Installation de chantier selon le CCTP, à confirmer par devis."
HYPOTHESE_TABLEAU = "Tableau selon le schéma unifilaire du bureau d'études."
HYPOTHESE_REGLAGE = "Essais réalisés par un organisme agréé, forfait habituel."

TARIF_DU = f"(tarif du {date.fromisoformat(DATE_TARIF):%d/%m/%Y})"

# Prix corrigé C2 : le poste 2.1.2 (prix imposé 42,50 €) est chiffré par un prix
# corrigé de 40 € et non par une provision, pour que son statut ne dépende pas
# de la priorité entre « Provision » et « PU imposé ».
C2 = {"id": "C2", "designation": "Boîte de dérivation étanche posée", "unite": "u",
      "prix_unitaire_ht": 40.0, "nature": "vente_fourni_pose", "auteur": "Camille Exemple",
      "date": "2026-11-28", "precision": "Prix pratiqué sur un chantier récent (fictif)."}
# C2 avant C1 : l'ordre du fichier est aussi l'ordre d'apparition dans le bordereau.
CORRECTIONS_DU_CLASSEUR = {"version": 1, "corrections": [C2, *CORRECTIONS["corrections"]]}

FICHIERS_DU_LOT = {"postes.json", "choix.json", "prix-corriges.json", "arbitrages-prix.json",
                   "controles.json", "chiffrage.xlsx", "questions-acheteur.md"}

TOTAL_NOMINAL = 4580.44


# ---------------------------------------------------------------------------
# Fabriques
# ---------------------------------------------------------------------------

def choix_du_classeur() -> dict:
    """Choix nominaux du classeur (voir C2)."""
    return remplacer(choix_nominal(), "2.1.2", composants=[prix_corrige("C2")])


def question(texte: str, hypothese: str) -> dict:
    return {"question": texte, "hypothese": hypothese}


# ---------------------------------------------------------------------------
# Aides d'appel
# ---------------------------------------------------------------------------

def appeler(capsys, dossier: Path, *, lot: str | None = "02",
            en_json: bool = True) -> tuple[int, str, str]:
    """Appelle `chiffrage classeur` et rend (code, stdout, stderr), sans trace."""
    argv = ["chiffrage", "classeur"]
    if lot is not None:
        argv += ["--lot", lot]
    argv += ["--dossier", str(dossier)] + (["--json"] if en_json else [])
    code = main(argv)
    brut = capsys.readouterr()
    assert "Traceback" not in brut.out + brut.err
    return code, brut.out, brut.err


def classeur(capsys, dossier: Path, donnees: dict | None = None, *,
             corrections: dict | None = CORRECTIONS_DU_CLASSEUR,
             accords: dict | None = AUCUN_ACCORD, lot: str = "02") -> tuple[int, dict]:
    """Écrit les fichiers de l'agent puis appelle `chiffrage classeur --json` ;
    rend (code, objet JSON de stdout)."""
    ecrire_fichiers_de_l_agent(dossier, choix_du_classeur() if donnees is None else donnees,
                               corrections=corrections, accords=accords)
    return classeur_json(capsys, dossier, lot=lot)


def classeur_json(capsys, dossier: Path, *, lot: str | None = "02") -> tuple[int, dict]:
    """`chiffrage classeur --json` sur les fichiers de l'agent déjà en place."""
    code, sortie, erreurs = appeler(capsys, dossier, lot=lot)
    assert erreurs == "", erreurs
    assert sortie.startswith("{"), sortie
    return code, json.loads(sortie)


def classeur_texte(capsys, dossier: Path, *, lot: str | None = "02") -> tuple[int, str, str]:
    return appeler(capsys, dossier, lot=lot, en_json=False)


def retirer_le_choix(dossier: Path, poste: str) -> None:
    """Retire un choix de choix.json sur disque, sans relancer le contrôle."""
    chemin = dossier / DOSSIER_LOT / "choix.json"
    ecrire_json(chemin, retirer(json.loads(chemin.read_text(encoding="utf-8")), poste))


def ouvrir(dossier: Path, *, data_only: bool = False):
    return load_workbook(dossier / CHEMIN_CLASSEUR, data_only=data_only)


def grille(feuille, largeur: int) -> list[list]:
    """Valeurs des lignes d'une feuille, tronquées à `largeur` colonnes et sans
    les lignes vides de fin."""
    lignes = [list(ligne[:largeur]) for ligne in feuille.iter_rows(values_only=True)]
    while lignes and all(valeur is None for valeur in lignes[-1]):
        lignes.pop()
    return lignes


def contenu(dossier: Path, chemin: str) -> str:
    return (dossier / chemin).read_text(encoding="utf-8")


def archives(dossier: Path) -> list[str]:
    dossier_anciens = dossier / CHEMIN_ANCIENS
    return sorted(p.name for p in dossier_anciens.iterdir()) if dossier_anciens.is_dir() else []


def montant_fr(valeur: float) -> str:
    return f"{valeur:,.2f}".replace(",", " ").replace(".", ",") + " € HT"


def est_montant(cellule, attendu: float) -> bool:
    """Nombre au centime, ou le même montant écrit en texte français."""
    if isinstance(cellule, bool):
        return False
    if isinstance(cellule, (int, float)):
        return round(float(cellule), 2) == attendu
    return cellule == montant_fr(attendu)


def est_date(cellule, attendu: date) -> bool:
    """Date ISO (AAAA-MM-JJ), française (JJ/MM/AAAA) ou date openpyxl."""
    if isinstance(cellule, datetime):
        cellule = cellule.date()
    if isinstance(cellule, date):
        return cellule == attendu
    return cellule in (attendu.isoformat(), f"{attendu:%d/%m/%Y}")


def etat_des_prix(capsys, monkeypatch, racine: Path) -> dict:
    with monkeypatch.context() as m:
        m.chdir(racine)
        code = main(["prix", "etat", "--json"])
        donnees = json.loads(capsys.readouterr().out)
    assert code == 0
    return donnees


# ---------------------------------------------------------------------------
# Évaluateur de formules : produits, ROUND, SUM — en Decimal
# ---------------------------------------------------------------------------

_JETON = re.compile(
    r"""(?P<espace>\s+)
      | (?P<nombre>\d+(?:\.\d+)?)
      | (?P<feuille>'[^']+'!|[A-Za-z_][A-Za-z0-9_]*!)(?=\$?[A-Z])
      | (?P<cellule>\$?[A-Z]{1,3}\$?\d+)
      | (?P<fonction>[A-Z]+)(?=\()
      | (?P<operateur>[-+*/(),:])
    """,
    re.VERBOSE,
)


class Plage:
    """Référence `A1:B2` d'une feuille."""

    def __init__(self, feuille: str, debut: str, fin: str):
        self.feuille, self.debut, self.fin = feuille, debut, fin


def _jetons(formule: str) -> list[tuple[str, str]]:
    jetons, position = [], 0
    while position < len(formule):
        correspondance = _JETON.match(formule, position)
        assert correspondance, f"formule illisible à la position {position} : {formule!r}"
        position = correspondance.end()
        if correspondance.lastgroup != "espace":
            jetons.append((correspondance.lastgroup, correspondance.group(correspondance.lastgroup)))
    return jetons


def _decouper(reference: str) -> tuple[int, int]:
    correspondance = re.fullmatch(r"([A-Z]{1,3})(\d+)", reference)
    assert correspondance, reference
    return column_index_from_string(correspondance[1]), int(correspondance[2])


class Evaluateur:
    """Recalcule les formules simples du classeur (nombres, +-*/ et parenthèses,
    ROUND, SUM, références `K2`, `'Paramètres'!$B$3`, plages `'Détail'!K2:K3`)
    en Decimal, ROUND « au plus proche, demi vers le haut » ; une cellule vide
    vaut 0."""

    def __init__(self, classeur_xlsx):
        self.classeur = classeur_xlsx
        self.memo: dict[tuple[str, str], Decimal] = {}

    def cellule(self, feuille: str, reference: str) -> Decimal:
        reference = reference.replace("$", "")
        cle = (feuille, reference)
        if cle not in self.memo:
            valeur = self.classeur[feuille][reference].value
            if isinstance(valeur, str) and valeur.startswith("="):
                resultat = self.formule(valeur[1:], feuille)
            elif valeur is None:
                resultat = Decimal(0)
            elif isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
                resultat = Decimal(str(valeur))
            else:
                raise AssertionError(f"{feuille}!{reference} : valeur inattendue {valeur!r}")
            self.memo[cle] = resultat
        return self.memo[cle]

    def formule(self, texte: str, feuille: str) -> Decimal:
        """Évalue une formule (sans son `=`) dans `feuille` ; l'état du parseur est
        local à l'appel, une cellule référencée pouvant elle-même en cacher une."""
        etat = (getattr(self, "_jetons", None), getattr(self, "_rang", None),
                getattr(self, "_feuille", None))
        try:
            self._jetons = _jetons(texte)
            self._rang = 0
            self._feuille = feuille
            resultat = self._expression()
            assert self._rang == len(self._jetons), f"formule inachevée : {texte!r}"
            assert isinstance(resultat, Decimal), f"plage hors fonction : {texte!r}"
            return resultat
        finally:
            self._jetons, self._rang, self._feuille = etat

    def _lire(self) -> tuple[str, str]:
        assert self._rang < len(self._jetons), "formule incomplète"
        jeton = self._jetons[self._rang]
        self._rang += 1
        return jeton

    def _attendu(self, symbole: str) -> bool:
        """Le prochain jeton est cet opérateur : il est consommé."""
        if self._rang < len(self._jetons) and self._jetons[self._rang] == ("operateur", symbole):
            self._rang += 1
            return True
        return False

    def _expression(self) -> Decimal | Plage:
        resultat = self._terme()
        while True:
            if self._attendu("+"):
                resultat += self._terme()
            elif self._attendu("-"):
                resultat -= self._terme()
            else:
                return resultat

    def _terme(self) -> Decimal | Plage:
        resultat = self._facteur()
        while True:
            if self._attendu("*"):
                resultat *= self._facteur()
            elif self._attendu("/"):
                resultat /= self._facteur()
            else:
                return resultat

    def _facteur(self) -> Decimal | Plage:
        if self._attendu("-"):
            return -self._facteur()
        if self._attendu("+"):
            return self._facteur()
        return self._atome()

    def _atome(self) -> Decimal | Plage:
        sorte, texte = self._lire()
        if sorte == "nombre":
            return Decimal(texte)
        if sorte == "feuille":
            feuille = texte[:-1].strip("'")
            sorte, texte = self._lire()
            assert sorte == "cellule", (sorte, texte)
            return self._reference(feuille, texte)
        if sorte == "cellule":
            return self._reference(self._feuille, texte)
        if sorte == "fonction":
            assert self._attendu("("), f"« ( » attendu après {texte}"
            arguments = []
            if not self._attendu(")"):
                arguments.append(self._expression())
                while self._attendu(","):
                    arguments.append(self._expression())
                assert self._attendu(")"), f"« ) » attendu dans {texte}(…)"
            return self._fonction(texte, arguments)
        if (sorte, texte) == ("operateur", "("):
            resultat = self._expression()
            assert self._attendu(")"), "« ) » attendu"
            return resultat
        raise AssertionError(f"jeton inattendu {texte!r}")

    def _reference(self, feuille: str, premier: str) -> Decimal | Plage:
        if self._attendu(":"):
            sorte, second = self._lire()
            assert sorte == "cellule", (sorte, second)
            return Plage(feuille, premier.replace("$", ""), second.replace("$", ""))
        return self.cellule(feuille, premier)

    def _fonction(self, nom: str, arguments: list) -> Decimal:
        if nom == "SUM":
            assert len(arguments) == 1 and isinstance(arguments[0], Plage), arguments
            plage = arguments[0]
            colonne_1, ligne_1 = _decouper(plage.debut)
            colonne_2, ligne_2 = _decouper(plage.fin)
            total = Decimal(0)
            for colonne in range(colonne_1, colonne_2 + 1):
                for ligne in range(ligne_1, ligne_2 + 1):
                    total += self.cellule(plage.feuille, f"{get_column_letter(colonne)}{ligne}")
            return total
        if nom == "ROUND":
            assert len(arguments) == 2 and all(isinstance(a, Decimal) for a in arguments), arguments
            return arguments[0].quantize(Decimal(1).scaleb(-int(arguments[1])),
                                         rounding=ROUND_HALF_UP)
        raise AssertionError(f"fonction inconnue {nom}")


def recalculer(dossier: Path) -> dict:
    """Recalcule en Python le classeur du lot : prix unitaire et montant de
    chaque poste, et le total de la ligne `Total HT`."""
    classeur_xlsx = ouvrir(dossier)
    evaluateur = Evaluateur(classeur_xlsx)
    resultat: dict = {"postes": {}, "total": None}

    def valeur(cellule):
        if cellule is None:
            return None
        if isinstance(cellule, str):
            return evaluateur.formule(cellule[1:], "Bordereau")
        return Decimal(str(cellule))

    for ligne in classeur_xlsx["Bordereau"].iter_rows(min_row=2, values_only=True):
        poste, *_, pu, montant_ht = ligne[:6]
        if poste == "Total HT":
            assert isinstance(montant_ht, str) and montant_ht.startswith("=SUM(F2:F"), montant_ht
            resultat["total"] = evaluateur.formule(montant_ht[1:], "Bordereau")
            continue
        if poste is None:
            continue
        resultat["postes"][poste] = (valeur(pu), valeur(montant_ht))
    return resultat


def au_centime(valeur) -> Decimal:
    return Decimal(str(round(float(valeur), 2)))


QUESTIONS_NOMINAL = f"""{TITRE_QUESTIONS}

{EXERGUE_QUESTIONS}

## 1. {QUESTION_ESSAIS}

- Postes : 2.3.3
- Hypothèse retenue : {HYPOTHESE_ESSAIS}
"""

QUESTIONS_UNE_QUESTION = f"""{TITRE_QUESTIONS}

{EXERGUE_QUESTIONS}

## 1. {QUESTION_ESSAIS}

- Postes : 2.3.2, 2.3.3
- Hypothèse retenue : {HYPOTHESE_ESSAIS}
"""

LIGNES_DETAIL = [
    ["1.1", 1, "Provision", "Provision", None, "Prix à confirmer par devis", HYPOTHESE_CHANTIER,
     1, 350, None, "=H2*I2"],
    ["2.1.1", 1, "Câble U1000 R2V 3G2,5", "Achat fourniture", "R2V3G25",
     f"{TARIF}, onglet Tarif, ligne 4 {TARIF_DU}", None, 1, 1.125, None,
     ACHAT_FOURNITURE.format(n=3)],
    ["2.1.1", 2, "Pose", "Pose", None, f"Heures : {PRECISION}", None, None, None, 0.08,
     formule_pose(4)],
    ["2.1.2", 1, "Boîte de dérivation étanche posée", "Vente fourni-posé", None,
     "Prix corrigé par Camille Exemple le 28/11/2026", None, 1, 40, None, "=H5*I5"],
    ["2.1.3", 1, "Prise de courant 16 A", "Achat fourniture", "PRISE16",
     f"{TARIF}, onglet Tarif, ligne 5 {TARIF_DU}", None, 1, 4.2, None, ACHAT_FOURNITURE.format(n=6)],
    ["2.2.1", 1, "Luminaire LED 20 W", "Achat fourniture", "LUM12",
     f"{TARIF}, onglet Tarif, ligne 8 {TARIF_DU}", None, 1, 89.5, None, ACHAT_FOURNITURE.format(n=7)],
    ["2.3.1", 1, "Interrupteur va-et-vient étanche posé", "Vente fourni-posé", None,
     "Prix corrigé par Camille Exemple le 30/11/2026", None, 1, 38.5, None, "=H8*I8"],
    ["2.3.2", 1, "Provision", "Provision", None, "Prix à confirmer par devis", HYPOTHESE_TABLEAU,
     1, 1850, None, "=H9*I9"],
    ["2.3.3", 1, "Provision", "Provision", None, "Prix à confirmer par devis", HYPOTHESE_REGLAGE,
     1, 120, None, "=H10*I10"],
    ["2.3.4", 1, "Pose", "Pose", None, f"Heures : {PRECISION}", None, None, None, 2,
     formule_pose(11)],
]

LIGNES_BORDEREAU = [
    ENTETES["Bordereau"],
    ["1.1", "Installation de chantier", "u", 1, arrondi_somme(2), montant(2), None, JUSTIFICATION,
     "Provision : prix à confirmer par devis"],
    ["2.1.1", "Câble U1000 R2V 3G2,5 sous fourreau", "ml", 120, arrondi_somme(3, 4), montant(3),
     None, JUSTIFICATION, "Prix de l'entreprise"],
    ["2.1.2", "Boîte de dérivation étanche", "u", 12, 42.5, montant(4), 42.5, JUSTIFICATION,
     "PU imposé"],
    ["2.1.3", "Prise de courant 16 A", "u", 40, arrondi_somme(6), montant(5), None, JUSTIFICATION,
     "Prix de l'entreprise"],
    ["2.2.1", "Luminaire LED 20 W", "u", 8, arrondi_somme(7), montant(6), None, JUSTIFICATION,
     "Prix de l'entreprise"],
    ["2.2.2", "Sonnerie de porte (fournie par le lot 01)", "u", None, None, None, None, None,
     "Pour mémoire"],
    ["2.3.1", "Interrupteur va-et-vient étanche", "u", 6, arrondi_somme(8), montant(8), None,
     JUSTIFICATION, "Prix de l'entreprise"],
    ["2.3.2", "Tableau électrique général", "u", 1, arrondi_somme(9), montant(9), None,
     JUSTIFICATION, "Provision : prix à confirmer par devis"],
    ["2.3.3", "Réglage et essais", "Ens. pl.", 1, arrondi_somme(10), montant(10), None,
     JUSTIFICATION, "Provision : prix à confirmer par devis"],
    ["2.3.4", "Réglage des protections (déplacement)", None, 1, arrondi_somme(11), montant(11),
     None, JUSTIFICATION, "Prix de l'entreprise"],
    ["Total HT", None, None, None, None, "=SUM(F2:F11)", None, None, None],
]


# ---------------------------------------------------------------------------
# Prérequis et CLI commun
# ---------------------------------------------------------------------------

def test_hors_dossier_de_reponse_rend_le_code_2(tmp_path: Path, monkeypatch, capsys):
    """Sans dossier de réponse : code 2 et le message existant, avant tout autre
    contrôle ; rien n'est créé."""
    monkeypatch.chdir(tmp_path)
    cible = tmp_path / "ailleurs"
    message = (f"pas de dossier de réponse (.remporte/etat.json) dans {cible} "
               "ni au-dessus. Lancez `remporte init <DCE>` d'abord.")
    for argv in (["chiffrage", "classeur", "--lot", "02", "--dossier", str(cible), "--json"],
                 ["chiffrage", "classeur", "--lot", "02", "--dossier", str(cible)]):
        code = main(argv)
        brut = capsys.readouterr()
        assert code == 2, (argv, code)
        assert "Traceback" not in brut.out + brut.err
        if "--json" in argv:
            assert json.loads(brut.out) == {"ok": False, "erreur": message}
            assert brut.err == ""
        else:
            assert brut.out == ""
            assert brut.err == "Erreur : " + message + "\n"
    assert list(tmp_path.iterdir()) == []


def test_lot_absent_ou_non_retenu_est_refuse(lot: Path, capsys):
    """Lot absent de la commande (avec la liste des lots retenus), lot du tri
    non retenu, lot hors du tri : code 1, le message exact, rien d'écrit."""
    code, sortie, erreurs = appeler(capsys, lot, lot=None, en_json=False)
    assert code == 1 and sortie == ""
    assert erreurs == "Erreur : Indiquez le lot avec --lot (lots retenus : 02).\n"
    for lot_ in ("05", "9"):
        code, sortie, erreurs = appeler(capsys, lot, lot=lot_, en_json=False)
        assert code == 1 and sortie == ""
        assert erreurs == f"Erreur : Le lot {lot_} n'a pas été retenu.\n"
    choisir_lots(lot, "02,05")
    capsys.readouterr()
    code, sortie, erreurs = appeler(capsys, lot, lot=None, en_json=False)
    assert code == 1 and erreurs == "Erreur : Indiquez le lot avec --lot (lots retenus : 02, 05).\n"
    assert not (lot / CHEMIN_CLASSEUR).exists()
    assert list((lot / DOSSIER_LOT).iterdir()) == [lot / DOSSIER_LOT / "postes.json"]


def test_dossier_du_lot_absent_demande_de_relever_les_postes(reponse: Path, capsys):
    message = ("Relevez d'abord les postes du lot 02 avec `remporte chiffrage preparer "
               "--lot 02 --bordereau <fichier>`.")
    code, sortie, erreurs = appeler(capsys, reponse, en_json=False)
    assert code == 1 and sortie == "" and erreurs == "Erreur : " + message + "\n"
    assert not (reponse / "chiffrage").exists()
    (reponse / DOSSIER_LOT).mkdir(parents=True)
    code, sortie, erreurs = appeler(capsys, reponse, en_json=False)
    assert code == 1 and erreurs == "Erreur : " + message + "\n"
    assert list((reponse / DOSSIER_LOT).iterdir()) == []


def test_choix_absent_dit_ou_ecrire_les_choix(lot: Path, capsys):
    """La fixture n'écrit pas choix.json : sans choix, refus, rien d'écrit."""
    assert not (lot / DOSSIER_LOT / "choix.json").exists()
    code, sortie, erreurs = appeler(capsys, lot, en_json=False)
    assert code == 1 and sortie == ""
    assert erreurs == ("Erreur : Écrivez d'abord les choix de prix du lot 02 dans "
                       "chiffrage/lot-02/choix.json (`remporte guide chiffrage`).\n")
    assert not (lot / CHEMIN_CONTROLES).exists()
    assert not (lot / CHEMIN_CLASSEUR).exists()


def test_arguments_refuses_par_argparse_sont_rapportes_en_francais(lot: Path, capsys):
    message = ("Arguments de la commande chiffrage invalides. Consultez "
               "`remporte chiffrage --help`.")
    for argv in (["chiffrage", "classeur", "--lot", "02", "--inconnue", "--dossier", str(lot)],
                 ["chiffrage", "classeur", "--lot", "02", "--inconnue", "--json",
                  "--dossier", str(lot)],
                 ["chiffrage", "classeur", "--lot", "02", "--dossier", str(lot), "--json",
                  "--inconnue"]):
        code = main(argv)
        brut = capsys.readouterr()
        assert code == 1, (argv, code)
        assert "Traceback" not in brut.out + brut.err
        assert "Utilisation" not in brut.err and "usage" not in brut.err
        if "--json" in argv:
            assert json.loads(brut.out) == {"ok": False, "erreur": message}
            assert brut.err == ""
        else:
            assert brut.out == ""
            assert brut.err == "Erreur : " + message + "\n"
    assert not (lot / CHEMIN_CLASSEUR).exists()


def test_aide_en_francais(capsys):
    with pytest.raises(SystemExit) as sortie:
        main(["chiffrage", "classeur", "-h"])
    assert sortie.value.code == 0
    aide = capsys.readouterr().out
    assert aide.startswith("Utilisation : remporte chiffrage classeur")
    for option in ("--lot", "--dossier", "--json"):
        assert option in aide, option
    for anglais in ("usage:", "show this help", "positional arguments"):
        assert anglais not in aide, anglais


# ---------------------------------------------------------------------------
# Condition 1 : un contrôle bloquant empêche le classeur
# ---------------------------------------------------------------------------

def test_avec_un_bloquant_code_1_aucun_classeur_ni_questions(lot: Path, capsys):
    """Un poste sans choix : le contrôle est refait et bloque ; code 1, ni
    classeur ni questions écrits (sabotage : produire le classeur quand même),
    controles.json réécrit avec `bloquant: true` ; en JSON, `ok: false`, la
    phrase au singulier et les seuls constats bloquants."""
    ecrire_fichiers_de_l_agent(lot, retirer(choix_du_classeur(), "2.3.4"),
                               corrections=CORRECTIONS_DU_CLASSEUR)
    avant = empreintes_dossier(lot)
    code, resultat = classeur_json(capsys, lot)
    assert code == 1
    assert set(resultat) == {"ok", "erreur", "constats"}
    assert resultat["ok"] is False
    assert resultat["erreur"] == PHRASE_BLOCAGE_1
    fichier = lire_controles(lot)
    assert fichier["bloquant"] is True
    assert resultat["constats"] == [
        {"niveau": "bloquant", "code": "sans_prix", "poste": "2.3.4", "message": SANS_PRIX_2_3_4}]
    assert resultat["constats"] == [c for c in fichier["constats"] if c["niveau"] == "bloquant"]
    assert not (lot / CHEMIN_CLASSEUR).exists()
    assert not (lot / CHEMIN_QUESTIONS).exists()
    assert not (lot / CHEMIN_ANCIENS).exists()
    apres = empreintes_dossier(lot)
    assert set(apres) - set(avant) == {CHEMIN_CONTROLES}     # seul controles.json est écrit
    assert all(apres[nom] == avant[nom] for nom in avant)


def test_avec_un_bloquant_la_sortie_texte_donne_la_phrase_puis_les_messages(lot: Path, capsys):
    """En texte : « Erreur : <phrase> » puis un tiret par message bloquant ;
    rien sur stdout."""
    ecrire_fichiers_de_l_agent(lot, retirer(choix_du_classeur(), "2.3.4"),
                               corrections=CORRECTIONS_DU_CLASSEUR)
    code, sortie, erreurs = classeur_texte(capsys, lot)
    assert code == 1 and sortie == ""
    assert erreurs == "Erreur : " + PHRASE_BLOCAGE_1 + "\n- " + SANS_PRIX_2_3_4 + "\n"


def test_avec_deux_bloquants_la_phrase_compte_les_points(lot: Path, capsys):
    """Deux postes sans choix : « (2 points) », les deux bloquants dans l'ordre
    du bordereau, en JSON comme en texte ; toujours rien d'écrit."""
    donnees = retirer(retirer(choix_du_classeur(), "2.3.4"), "2.3.2")
    code, resultat = classeur(capsys, lot, donnees)
    assert code == 1
    assert resultat["erreur"] == PHRASE_BLOCAGE_2
    assert [(c["code"], c["poste"], c["message"]) for c in resultat["constats"]] == [
        ("sans_prix", "2.3.2", SANS_PRIX_2_3_2), ("sans_prix", "2.3.4", SANS_PRIX_2_3_4)]
    assert lire_controles(lot)["bloquant"] is True
    code, sortie, erreurs = classeur_texte(capsys, lot)
    assert code == 1 and sortie == ""
    assert erreurs == ("Erreur : " + PHRASE_BLOCAGE_2 + "\n- " + SANS_PRIX_2_3_2 + "\n- "
                       + SANS_PRIX_2_3_4 + "\n")
    assert not (lot / CHEMIN_CLASSEUR).exists()
    assert not (lot / CHEMIN_QUESTIONS).exists()


def test_refait_le_controle_et_reecrit_controles_json(lot: Path, capsys):
    """Le contrôle est refait, jamais lu dans un controles.json ancien : un
    choix retiré depuis le dernier contrôle bloque (l'ancien classeur reste,
    sans être archivé) ; un choix rétabli après un contrôle bloquant produit le
    classeur."""
    code, _ = classeur(capsys, lot)
    assert code == 0
    classeur_avant = empreinte(lot / CHEMIN_CLASSEUR)
    questions_avant = empreinte(lot / CHEMIN_QUESTIONS)
    retirer_le_choix(lot, "2.3.4")
    code, resultat = classeur_json(capsys, lot)
    assert code == 1 and resultat["erreur"] == PHRASE_BLOCAGE_1
    assert lire_controles(lot)["bloquant"] is True
    assert empreinte(lot / CHEMIN_CLASSEUR) == classeur_avant
    assert empreinte(lot / CHEMIN_QUESTIONS) == questions_avant
    assert archives(lot) == []
    ecrire_fichiers_de_l_agent(lot, choix_du_classeur(), corrections=CORRECTIONS_DU_CLASSEUR)
    code, resultat = classeur_json(capsys, lot)
    assert code == 0 and resultat["ok"] is True
    assert lire_controles(lot)["bloquant"] is False
    assert len(archives(lot)) == 1
    assert empreinte(lot / CHEMIN_ANCIENS / archives(lot)[0]) == classeur_avant


def test_les_alertes_ne_bloquent_pas(lot: Path, capsys):
    """Une alerte (choix pour un poste disparu) laisse le classeur se produire ;
    le JSON rend le nombre d'alertes."""
    donnees = choix_du_classeur()
    donnees["choix"].append(choix("9.9", [provision(10, "Poste disparu du bordereau.")]))
    code, resultat = classeur(capsys, lot, donnees)
    assert code == 0 and resultat["alertes"] == 1
    assert (lot / CHEMIN_CLASSEUR).is_file()
    assert constats(lire_controles(lot), niveau="alerte") != []


# ---------------------------------------------------------------------------
# Condition 2 : les cinq feuilles, en-têtes, formules, cellules
# ---------------------------------------------------------------------------

def test_les_cinq_feuilles_dans_l_ordre_avec_leurs_en_tetes(lot: Path, capsys):
    """Les feuilles dans l'ordre de la spec, en-têtes exacts en ligne 1, rien
    au-delà des en-têtes ; `fullCalcOnLoad` pour qu'Excel recalcule."""
    code, resultat = classeur(capsys, lot)
    assert code == 0, resultat
    classeur_xlsx = ouvrir(lot)
    assert classeur_xlsx.sheetnames == FEUILLES
    for nom, entetes in ENTETES.items():
        assert grille(classeur_xlsx[nom], len(entetes))[0] == entetes, nom
        assert classeur_xlsx[nom].max_column == len(entetes), nom
    assert classeur_xlsx.calculation.fullCalcOnLoad is True
    assert lire_controles(lot)["bloquant"] is False


def test_parametres_porte_les_valeurs_le_lot_le_bordereau_la_date_et_l_empreinte(lot: Path,
                                                                                capsys):
    """Paramètres : B2 à B4 les valeurs de la fiche, B5 le lot, B6 le chemin
    relatif du bordereau, B7 « Contrôlé le » au format JJ/MM/AAAA HH:MM (la
    date de controles.json), B8 l'empreinte de controles.json."""
    code, _ = classeur(capsys, lot)
    assert code == 0
    fichier = lire_controles(lot)
    parametres = ouvrir(lot)["Paramètres"]
    attendu = f"{datetime.fromisoformat(fichier['controle_le']):%d/%m/%Y %H:%M}"
    assert grille(parametres, 2) == [
        ["Paramètre", "Valeur"],
        ["Taux horaire HT", 48.0],
        ["Remise matières (%)", 30.0],
        ["Coefficient de vente", 1.35],
        ["Lot", "02"],
        ["Bordereau", CHEMIN_BORDEREAU],
        ["Contrôlé le", attendu],
        ["Empreinte du contrôle", fichier["empreinte"]],
    ]
    assert parametres["B8"].value == fichier["empreinte"]   # condition 3


def test_parametres_vides_sans_valeurs_dans_la_fiche(lot: Path, capsys):
    """Fiche sans aucune valeur : B2 à B4 vides ; seuls des prix de vente
    (prix corrigés avec quantité par ouvrage) n'exigent aucun paramètre."""
    ecrire_fiche(lot, fiche())
    donnees = {"version": 1, "choix": [
        choix(poste, [prix_corrige("C1", quantite_par_ouvrage=1)]) for poste in POSTES
        if poste != "2.2.2"]}
    code, resultat = classeur(capsys, lot, donnees)
    assert code == 0, resultat
    assert resultat["total_ht"] == 7363.0           # 38,50 × 178 + 42,50 × 12
    parametres = ouvrir(lot)["Paramètres"]
    assert [parametres[f"B{rang}"].value for rang in (2, 3, 4)] == [None, None, None]
    assert grille(parametres, 2)[4:6] == [["Lot", "02"], ["Bordereau", CHEMIN_BORDEREAU]]


def test_detail_une_ligne_par_composant_avec_les_formules_attendues(lot: Path, capsys):
    """Détail : une ligne par composant, postes dans l'ordre du bordereau ;
    nature, référence, source du prix (base, prix corrigé, pose, provision),
    hypothèse, quantité par ouvrage, prix source, heures ; K porte la formule de
    vente (sabotage : une valeur calculée à la place)."""
    code, _ = classeur(capsys, lot)
    assert code == 0
    classeur_xlsx = ouvrir(lot)
    assert grille(classeur_xlsx["Détail"], 11) == [ENTETES["Détail"], *LIGNES_DETAIL]
    for rang in range(2, len(LIGNES_DETAIL) + 2):
        assert isinstance(classeur_xlsx["Détail"].cell(row=rang, column=11).value, str)
        assert classeur_xlsx["Détail"].cell(row=rang, column=11).value.startswith("=")


def test_bordereau_une_ligne_par_poste_formules_total_et_volets_figes(lot: Path, capsys):
    """Bordereau : une ligne par poste (pour mémoire compris), prix unitaire en
    `=ROUND(SUM('Détail'!Ka:Kb),2)` (ou le prix imposé appliqué, en nombre),
    montant en `=ROUND(D*E,2)`, ligne `Total HT` avec `=SUM` ; volets figés en
    A2 ; aucune valeur calculée dans les cellules à formule."""
    code, _ = classeur(capsys, lot)
    assert code == 0
    classeur_xlsx = ouvrir(lot)
    bordereau = classeur_xlsx["Bordereau"]
    assert grille(bordereau, 9) == LIGNES_BORDEREAU
    assert bordereau.max_row == len(LIGNES_BORDEREAU)
    assert bordereau.freeze_panes == "A2"
    valeurs = ouvrir(lot, data_only=True)
    for reference in [f"K{rang}" for rang in range(2, 13)] + [
            f"E{rang}" for rang in (2, 3, 5, 6, 8, 9, 10, 11)] + [f"F{rang}" for rang in range(2, 13)]:
        feuille, cellule = ("Détail", reference) if reference.startswith("K") else ("Bordereau", reference)
        assert valeurs[feuille][cellule].value is None, (feuille, cellule)


def test_prix_impose_accepte_par_un_accord_valide(reponse: Path, capsys):
    """Prix imposé 42,50 € inférieur au prix de l'entreprise 48,10 € avec un
    accord valide : E porte le nombre 42,5, statut « PU imposé accepté (manque
    à gagner 672,00 € HT) », Journal : l'accord puis `Classeur produit`."""
    relevé(capsys, reponse, [ENTETE, ["3.1", "Câble de garde solaire", "m", 120, None, None,
                                      42.5]], entete=1)
    ecrire_fiche(reponse, fiche())
    donnees = {"version": 1, "choix": [
        choix("3.1", [provision(48.1, "Câble selon devis du fournisseur.")])]}
    code, resultat = classeur(capsys, reponse, donnees, accords=accord(42.5))
    assert code == 0, resultat
    assert (resultat["total_ht"], resultat["manque_a_gagner_ht"], resultat["provisions_ht"],
            resultat["postes"], resultat["questions_acheteur"], resultat["alertes"]) == (
        5100.0, 672.0, 5100.0, 1, 0, 1)
    classeur_xlsx = ouvrir(reponse)
    assert grille(classeur_xlsx["Bordereau"], 9) == [
        ENTETES["Bordereau"],
        ["3.1", "Câble de garde solaire", "m", 120, 42.5, montant(2), 42.5, JUSTIFICATION,
         "PU imposé accepté (manque à gagner 672,00 € HT)"],
        ["Total HT", None, None, None, None, "=SUM(F2:F2)", None, None, None],
    ]
    assert grille(classeur_xlsx["Détail"], 11) == [
        ENTETES["Détail"],
        ["3.1", 1, "Provision", "Provision", None, "Prix à confirmer par devis",
         "Câble selon devis du fournisseur.", 1, 48.1, None, "=H2*I2"]]
    assert grille(classeur_xlsx["Hypothèses"], 3) == [
        ENTETES["Hypothèses"], ["H1", "Câble selon devis du fournisseur.", "3.1"]]
    journal = grille(classeur_xlsx["Journal"], 6)
    assert len(journal) == 3
    assert est_date(journal[1][0], date(2026, 11, 30))
    assert journal[1][1:4] == ["Camille Exemple", "PU imposé accepté", "Poste 3.1"]
    assert est_montant(journal[1][4], 48.1) and est_montant(journal[1][5], 42.5)
    assert est_date(journal[2][0], date.today())
    assert journal[2][1:5] == ["remporte", "Classeur produit", "Total HT", None]
    assert est_montant(journal[2][5], 5100.0)


def test_bpu_sans_quantite(lot: Path, capsys):
    """BPU sans quantité : pas de montant (F vide), pas de ligne `Total HT`,
    total nul en JSON."""
    colonnes = {"numero": "A", "designation": "B", "unite": "C", "prix_unitaire": "D"}
    relevé(capsys, lot, [["N°", "Désignation", "Unité", "Prix unitaire HT"],
                         ["1.1", "Câble", "ml", None]], entete=1, type_="BPU", colonnes=colonnes)
    donnees = {"version": 1, "choix": [choix("1.1", [provision(5, "Câble selon devis.")])]}
    code, resultat = classeur(capsys, lot, donnees)
    assert code == 0, resultat
    assert resultat["total_ht"] is None
    assert grille(ouvrir(lot)["Bordereau"], 9) == [
        ENTETES["Bordereau"],
        ["1.1", "Câble", "ml", None, arrondi_somme(2), None, None, JUSTIFICATION,
         "Provision : prix à confirmer par devis"]]


def test_formules_de_vente_par_nature(lot: Path, capsys, monkeypatch):
    """Achat fourni-posé : `=H*I*'Paramètres'!$B$4` (pas de remise) ; vente
    fourniture : `=H*I` (ni remise ni coefficient)."""
    importer(capsys, monkeypatch, lot, nom="tarif-pose.xlsx", nature="achat_fourni_pose",
             lignes=[["FP1", "Appareillage", "Prise encastrée posée", "u", 38.5]])
    importer(capsys, monkeypatch, lot, nom="tarif-vente.xlsx", nature="vente_fourniture",
             lignes=[["V1", "Appareillage", "Interrupteur étanche vendu", "u", 12.0]])
    donnees = remplacer(choix_du_classeur(), "2.1.3", composants=[
        prix({"fichier": "tarif-pose.xlsx", "onglet": "Tarif", "ligne": 4},
             "Prise encastrée posée", 38.5)])
    remplacer(donnees, "2.3.1", composants=[
        prix({"fichier": "tarif-vente.xlsx", "onglet": "Tarif", "ligne": 4},
             "Interrupteur étanche vendu", 12.0)])
    code, _ = classeur(capsys, lot, donnees)
    assert code == 0
    detail = ouvrir(lot)["Détail"]
    assert (detail["A6"].value, detail["D6"].value, detail["K6"].value) == (
        "2.1.3", "Achat fourni-posé", ACHAT_FOURNI_POSE.format(n=6))
    assert (detail["A8"].value, detail["D8"].value, detail["K8"].value) == (
        "2.3.1", "Vente fourniture", "=H8*I8")


def test_feuille_hypotheses_une_ligne_par_hypothese_distincte(lot: Path, capsys, monkeypatch):
    """Hypothèses : une ligne par hypothèse distincte (minuscules, espaces
    réduits), H1, H2… par nature dans l'ordre d'apparition (provisions, prix
    différent de sa source, question à l'acheteur, origine d'une quantité
    modifiée) ; `Postes` : identifiants séparés par `, `."""
    lignes = [list(ligne) for ligne in LIGNES_BASE]
    lignes[0][4] = 150.0                           # câble à 1,50 € dans la base
    importer(capsys, monkeypatch, lot, lignes=lignes)
    donnees = remplacer(choix_du_classeur(), "2.1.1", composants=[
        prix(CABLE, "Câble U1000 R2V 3G2,5", 1.4, hypothese="Tarif négocié par M. Martin le 28/11"),
        pose(0.08)])
    remplacer(donnees, "2.1.3", quantite=35, origine_quantite="M. Martin le 28/11")
    remplacer(donnees, "2.3.2", composants=[provision(
        1850, "installation de chantier   selon le CCTP, à confirmer par devis.")])
    code, resultat = classeur(capsys, lot, donnees)
    assert code == 0 and resultat["alertes"] == 2
    classeur_xlsx = ouvrir(lot)
    assert grille(classeur_xlsx["Hypothèses"], 3) == [
        ENTETES["Hypothèses"],
        ["H1", HYPOTHESE_CHANTIER, "1.1, 2.3.2"],
        ["H2", HYPOTHESE_REGLAGE, "2.3.3"],
        ["H3", "Tarif négocié par M. Martin le 28/11", "2.1.1"],
        ["H4", HYPOTHESE_ESSAIS, "2.3.3"],
        ["H5", "M. Martin le 28/11", "2.1.3"],
    ]
    assert classeur_xlsx["Détail"]["G3"].value == "Tarif négocié par M. Martin le 28/11"


def test_feuille_hypotheses_du_classeur_nominal(lot: Path, capsys):
    """Sans prix différent ni quantité modifiée : les hypothèses de provision
    puis celle de la question, dans l'ordre du bordereau."""
    code, _ = classeur(capsys, lot)
    assert code == 0
    assert grille(ouvrir(lot)["Hypothèses"], 3) == [
        ENTETES["Hypothèses"],
        ["H1", HYPOTHESE_CHANTIER, "1.1"],
        ["H2", HYPOTHESE_TABLEAU, "2.3.2"],
        ["H3", HYPOTHESE_REGLAGE, "2.3.3"],
        ["H4", HYPOTHESE_ESSAIS, "2.3.3"],
    ]


# ---------------------------------------------------------------------------
# Condition 3 : Paramètres!B8 = empreinte de controles.json
# ---------------------------------------------------------------------------

def test_parametres_b8_porte_l_empreinte_du_controle_et_change_avec_lui(lot: Path, capsys):
    """`Paramètres!B8` vaut l'empreinte du contrôle refait, celle du
    controles.json réécrit par `classeur` ; elle change quand le chiffrage
    change (sabotage : une empreinte ancienne ou figée)."""
    code, _ = classeur(capsys, lot)
    assert code == 0
    fichier = lire_controles(lot)
    assert re.fullmatch(r"[0-9a-f]{64}", fichier["empreinte"])
    avant = ouvrir(lot)["Paramètres"]["B8"].value
    assert avant == fichier["empreinte"]
    classeur(capsys, lot, remplacer(choix_du_classeur(), "2.3.2",
                                    composants=[provision(1800, HYPOTHESE_TABLEAU)]))
    assert ouvrir(lot)["Paramètres"]["B8"].value != avant
    assert ouvrir(lot)["Paramètres"]["B8"].value == lire_controles(lot)["empreinte"]


# ---------------------------------------------------------------------------
# Condition 4 : provision → « Prix à confirmer par devis » et hypothèse
# ---------------------------------------------------------------------------

def test_provision_donne_source_prix_a_confirmer_par_devis_et_son_hypothese(lot: Path, capsys):
    """Chaque ligne de Détail d'une provision porte « Prix à confirmer par
    devis » en source et son hypothèse ; chaque hypothèse de provision est
    numérotée dans la feuille Hypothèses avec ses postes (sabotage : écrire
    autre chose en source, ou omettre l'hypothèse)."""
    code, _ = classeur(capsys, lot)
    assert code == 0
    classeur_xlsx = ouvrir(lot)
    provisions = [ligne for ligne in grille(classeur_xlsx["Détail"], 11)[1:] if ligne[3] == "Provision"]
    assert [ligne[0] for ligne in provisions] == ["1.1", "2.3.2", "2.3.3"]
    hypotheses = grille(classeur_xlsx["Hypothèses"], 3)[1:]
    for ligne in provisions:
        assert ligne[5] == "Prix à confirmer par devis", ligne
        assert [h for h in hypotheses if h[1] == ligne[6] and h[2].split(", ") == [ligne[0]]], ligne
    assert [h[0] for h in hypotheses[:3]] == ["H1", "H2", "H3"]
    assert [h[1] for h in hypotheses[:3]] == [HYPOTHESE_CHANTIER, HYPOTHESE_TABLEAU,
                                             HYPOTHESE_REGLAGE]


# ---------------------------------------------------------------------------
# Condition 5 : deux postes, même question → une seule section
# ---------------------------------------------------------------------------

def test_questions_acheteur_une_question_par_texte_distinct_postes_regroupes(lot: Path, capsys):
    """Deux postes posent la même question (à la casse et aux espaces près) :
    une seule section, `Postes : 2.3.2, 2.3.3` dans l'ordre du bordereau même si
    choix.json les cite dans l'ordre inverse (sabotage : une section par
    poste) ; le JSON compte une question."""
    donnees = remplacer(choix_du_classeur(), "2.3.2",
                        question_acheteur=question(QUESTION_ESSAIS, HYPOTHESE_ESSAIS))
    remplacer(donnees, "2.3.3", question_acheteur=question(
        "  les ESSAIS   sont-ils réalisés par le bureau de contrôle ? ", HYPOTHESE_ESSAIS))
    donnees["choix"].reverse()                     # 2.3.3 avant 2.3.2 dans choix.json
    code, resultat = classeur(capsys, lot, donnees)
    assert code == 0 and resultat["questions_acheteur"] == 1
    assert contenu(lot, CHEMIN_QUESTIONS).rstrip("\n") == QUESTIONS_UNE_QUESTION.rstrip("\n")


def test_questions_acheteur_du_classeur_nominal(lot: Path, capsys):
    """Le choix nominal porte une question sur un poste : texte exact du fichier."""
    code, resultat = classeur(capsys, lot)
    assert code == 0 and resultat["questions_acheteur"] == 1
    assert contenu(lot, CHEMIN_QUESTIONS).rstrip("\n") == QUESTIONS_NOMINAL.rstrip("\n")


def test_questions_acheteur_deux_hypotheses_pour_une_meme_question(lot: Path, capsys):
    """Même question, deux hypothèses distinctes : une puce `Hypothèse retenue`
    par hypothèse, suivie des postes entre parenthèses ; une seule section."""
    donnees = remplacer(choix_du_classeur(), "2.3.2",
                        question_acheteur=question(QUESTION_ESSAIS, "Hypothèse A"))
    remplacer(donnees, "2.3.3", question_acheteur=question(QUESTION_ESSAIS, "Hypothèse B"))
    code, resultat = classeur(capsys, lot, donnees)
    assert code == 0 and resultat["questions_acheteur"] == 1
    texte = contenu(lot, CHEMIN_QUESTIONS)
    assert texte.count("\n## ") == 1
    assert f"## 1. {QUESTION_ESSAIS}" in texte
    assert [ligne for ligne in texte.splitlines() if ligne.startswith("- Hypothèse retenue")] == [
        "- Hypothèse retenue : Hypothèse A (2.3.2)", "- Hypothèse retenue : Hypothèse B (2.3.3)"]


def test_questions_acheteur_deux_questions_distinctes(lot: Path, capsys):
    donnees = remplacer(choix_du_classeur(), "2.3.2", question_acheteur=question(
        QUESTION_TABLEAU, HYPOTHESE_TABLEAU_QUESTION))
    code, resultat = classeur(capsys, lot, donnees)
    assert code == 0 and resultat["questions_acheteur"] == 2
    texte = contenu(lot, CHEMIN_QUESTIONS)
    assert [ligne for ligne in texte.splitlines() if ligne.startswith("## ")] == [
        f"## 1. {QUESTION_TABLEAU}", f"## 2. {QUESTION_ESSAIS}"]


def test_questions_acheteur_sans_question(lot: Path, capsys):
    """Aucune question : le titre, puis la phrase unique ; zéro question en JSON."""
    code, resultat = classeur(capsys, lot, remplacer(choix_du_classeur(), "2.3.3",
                                                     question_acheteur=None))
    assert code == 0 and resultat["questions_acheteur"] == 0
    texte = contenu(lot, CHEMIN_QUESTIONS)
    assert texte.splitlines()[0] == TITRE_QUESTIONS
    assert AUCUNE_QUESTION in texte.splitlines()
    assert "## " not in texte


# ---------------------------------------------------------------------------
# Condition 6 : deuxième appel, anciens/, Journal
# ---------------------------------------------------------------------------

def test_deuxieme_appel_deplace_l_ancien_classeur_dans_anciens_et_le_journalise(
        lot: Path, capsys):
    """L'ancien classeur (que l'utilisateur a pu annoter) est déplacé, intact,
    dans `anciens/chiffrage-AAAAMMJJ-HHMMSS.xlsx` ; `questions-acheteur.md` est
    remplacé ; la dernière ligne du Journal dit `Classeur produit`, avec le
    total du classeur précédent (4 580,44) puis le nouveau (4 530,44 après un
    changement de provision) ; en texte, l'ancien classeur est nommé après le
    total (sabotage : écraser l'ancien classeur sans l'archiver)."""
    code, premier = classeur(capsys, lot)
    assert code == 0 and premier["archive"] is None
    assert archives(lot) == []
    ancien = empreinte(lot / CHEMIN_CLASSEUR)
    (lot / CHEMIN_QUESTIONS).write_text("annoté par l'utilisateur", encoding="utf-8")
    code, second = classeur(capsys, lot, remplacer(choix_du_classeur(), "2.3.2",
                                                    composants=[provision(1800, HYPOTHESE_TABLEAU)]))
    assert code == 0 and second["total_ht"] == 4530.44
    assert re.fullmatch(fr"{CHEMIN_ANCIENS}/{NOM_ARCHIVE}", second["archive"]), second
    assert archives(lot) == [Path(second["archive"]).name]
    assert empreinte(lot / second["archive"]) == ancien      # l'ancien classeur, intact
    assert empreinte(lot / CHEMIN_CLASSEUR) != ancien         # le nouveau
    assert "annoté par l'utilisateur" not in contenu(lot, CHEMIN_QUESTIONS)
    journal = grille(ouvrir(lot)["Journal"], 6)
    assert len(journal) == 4                                  # C2, C1, Classeur produit
    assert est_date(journal[-1][0], date.today())
    assert journal[-1][1:4] == ["remporte", "Classeur produit", "Total HT"]
    assert est_montant(journal[-1][4], TOTAL_NOMINAL) and est_montant(journal[-1][5], 4530.44)
    code, sortie, erreurs = classeur_texte(capsys, lot)       # troisième appel, en texte
    assert code == 0 and erreurs == ""
    lignes = sortie.splitlines()
    assert lignes[0] == f"Classeur : {CHEMIN_CLASSEUR}"
    assert "Total : 4 530,44 € HT, dont provisions 2 270,00 € HT." in lignes
    assert any(CHEMIN_ANCIENS in ligne for ligne in lignes[3:]), lignes
    assert len(archives(lot)) == 2


def test_journal_d_un_premier_classeur_porte_les_corrections_utilisees(lot: Path, capsys):
    """Journal d'un premier classeur : une ligne par correction utilisée (C2
    puis C1, ordre d'apparition), puis `Classeur produit` sans ancienne valeur."""
    code, _ = classeur(capsys, lot)
    assert code == 0
    journal = grille(ouvrir(lot)["Journal"], 6)
    assert journal[0] == ENTETES["Journal"]
    assert est_date(journal[1][0], date(2026, 11, 28))
    assert journal[1][1:5] == ["Camille Exemple", "Prix corrigé par l'utilisateur",
                               "Boîte de dérivation étanche posée", None]
    assert est_montant(journal[1][5], 40.0)
    assert est_date(journal[2][0], date(2026, 11, 30))
    assert journal[2][1:5] == ["Camille Exemple", "Prix corrigé par l'utilisateur",
                               "Interrupteur va-et-vient étanche posé", None]
    assert est_montant(journal[2][5], 38.5)
    assert est_date(journal[3][0], date.today())
    assert journal[3][1:5] == ["remporte", "Classeur produit", "Total HT", None]
    assert est_montant(journal[3][5], TOTAL_NOMINAL)
    assert len(journal) == 4


@pytest.mark.parametrize("prises,suffixe", [(1, "2"), (2, "3")],
                         ids=["nom pris une fois", "nom pris deux fois"])
def test_suffixe_quand_le_nom_horodate_est_deja_pris(lot: Path, capsys, prises: int,
                                                     suffixe: str):
    """Le nom horodaté est pris : suffixe `-2`, puis `-3` ; les fichiers déjà
    présents dans `anciens/` ne sont pas touchés."""
    classeur(capsys, lot)
    anciens = lot / CHEMIN_ANCIENS
    anciens.mkdir()
    maintenant = datetime.now()
    deja_la = []
    for seconde in range(3):                       # la seconde de l'appel, à une ou deux près
        for rang in range(1, prises + 1):
            nom = f"chiffrage-{(maintenant + timedelta(seconds=seconde)):%Y%m%d-%H%M%S}"
            chemin = anciens / (nom + (f"-{rang}" if rang > 1 else "") + ".xlsx")
            chemin.write_bytes(b"deja pris")
            deja_la.append(chemin)
    code, resultat = classeur_json(capsys, lot)
    assert code == 0, resultat
    assert re.fullmatch(rf"{CHEMIN_ANCIENS}/chiffrage-\d{{8}}-\d{{6}}-{suffixe}\.xlsx",
                        resultat["archive"]), resultat
    assert all(chemin.read_bytes() == b"deja pris" for chemin in deja_la)
    assert (lot / resultat["archive"]).is_file()


# ---------------------------------------------------------------------------
# Sorties
# ---------------------------------------------------------------------------

def test_sortie_json_d_un_classeur_produit(lot: Path, capsys):
    """JSON : clés exactes, chemins relatifs au dossier de réponse, `archive`
    nul au premier appel, totaux et comptes."""
    code, resultat = classeur(capsys, lot)
    assert code == 0
    assert resultat == {"ok": True, "classeur": CHEMIN_CLASSEUR, "questions": CHEMIN_QUESTIONS,
                        "archive": None, "total_ht": TOTAL_NOMINAL, "provisions_ht": 2320.0,
                        "manque_a_gagner_ht": 0.0, "estimations_ht": 0.0, "postes": 10,
                        "questions_acheteur": 1, "alertes": 0}


def test_sortie_texte_d_un_classeur_produit(lot: Path, capsys):
    ecrire_fichiers_de_l_agent(lot, choix_du_classeur(), corrections=CORRECTIONS_DU_CLASSEUR)
    code, sortie, erreurs = classeur_texte(capsys, lot)
    assert code == 0 and erreurs == ""
    assert sortie.splitlines() == [
        f"Classeur : {CHEMIN_CLASSEUR}",
        f"Questions à l'acheteur : {CHEMIN_QUESTIONS} (1 question)",
        "Total : 4 580,44 € HT, dont provisions 2 320,00 € HT.",
    ]


def test_sortie_texte_compte_les_questions_au_pluriel(lot: Path, capsys):
    donnees = remplacer(choix_du_classeur(), "2.3.2", question_acheteur=question(
        QUESTION_TABLEAU, HYPOTHESE_TABLEAU_QUESTION))
    ecrire_fichiers_de_l_agent(lot, donnees, corrections=CORRECTIONS_DU_CLASSEUR)
    code, sortie, erreurs = classeur_texte(capsys, lot)
    assert code == 0 and erreurs == ""
    assert f"Questions à l'acheteur : {CHEMIN_QUESTIONS} (2 questions)" in sortie.splitlines()


# ---------------------------------------------------------------------------
# Fichiers écrits, fichiers intouchés
# ---------------------------------------------------------------------------

def test_classeur_n_ecrit_que_ses_fichiers_et_laisse_le_reste_intact(lot: Path, capsys,
                                                                     monkeypatch):
    """Seuls chiffrage.xlsx, questions-acheteur.md et controles.json sont
    écrits (aucun fichier temporaire ne reste) ; bordereau, base des prix,
    fiche, postes.json, fichiers de l'agent, lots.json et analyse/lot-02.json
    gardent leur empreinte ; `prix etat --json` rend la même chose."""
    racine = espace_de(lot)
    analyse = ecrire_json(lot / "analyse" / "lot-02.json", {"questions": ["fictif"]})
    etat_avant = etat_des_prix(capsys, monkeypatch, racine)
    ecrire_fichiers_de_l_agent(lot, choix_du_classeur(), corrections=CORRECTIONS_DU_CLASSEUR)
    avant = empreintes_dossier(racine)
    code, _ = classeur_json(capsys, lot)
    assert code == 0
    apres = empreintes_dossier(racine)
    prefixe = "DCEs/reponse/"
    assert set(apres) - set(avant) == {prefixe + CHEMIN_CLASSEUR, prefixe + CHEMIN_QUESTIONS,
                                       prefixe + CHEMIN_CONTROLES}
    assert all(apres[nom] == avant[nom] for nom in avant if not nom.endswith("controles.json"))
    assert {p.name for p in (lot / DOSSIER_LOT).iterdir()} == FICHIERS_DU_LOT
    assert empreinte(analyse) == avant[prefixe + "analyse/lot-02.json"]
    assert not base_des_prix(lot).with_name("prix.sqlite-journal").exists()
    assert etat_des_prix(capsys, monkeypatch, racine) == etat_avant


# ---------------------------------------------------------------------------
# Condition 7 : recalcul des formules
# ---------------------------------------------------------------------------

def test_recalcul_en_python_des_formules_donne_le_total_de_controles_json(lot: Path, capsys):
    """Condition 7, sans LibreOffice : les formules du classeur, évaluées en
    Python au centime, redonnent le prix unitaire et le montant de chaque poste
    et le total de controles.json (sabotage : une formule sans
    `(1-remise/100)` gonfle le câble et le total)."""
    code, _ = classeur(capsys, lot)
    assert code == 0
    fichier = lire_controles(lot)
    valeurs = recalculer(lot)
    assert set(valeurs["postes"]) == set(POSTES)
    for ligne in fichier["lignes"]:
        pu, montant_ht = valeurs["postes"][ligne["poste"]]
        if ligne["pour_memoire"]:
            assert (pu, montant_ht) == (None, None)
            continue
        assert pu == au_centime(ligne["pu_ht"]), ligne["poste"]
        assert montant_ht == au_centime(ligne["montant_ht"]), ligne["poste"]
    assert valeurs["total"] == au_centime(fichier["total_ht"]) == Decimal("4580.44")
    assert valeurs["postes"]["2.1.1"] == (Decimal("4.9"), Decimal("588.00"))


def test_evaluateur_sait_lire_les_formules_du_classeur():
    """Contrat de l'évaluateur : produits, parenthèses, références à une autre
    feuille (absolues), plages, SUM, ROUND au plus proche demi vers le haut,
    cellule vide à 0 ; fonction inconnue ou formule inachevée refusées."""
    classeur_xlsx = Workbook()
    parametres = classeur_xlsx.active
    parametres.title = "Paramètres"
    parametres["B2"], parametres["B3"], parametres["B4"] = 48, 30, 1.35
    detail = classeur_xlsx.create_sheet("Détail")
    detail["H2"], detail["I2"], detail["K2"] = 1, 1.125, ACHAT_FOURNITURE.format(n=2)
    detail["J3"], detail["K3"] = 0.08, formule_pose(3)
    detail["H4"], detail["I4"], detail["K4"] = 2, 0.334, VENTE_OU_PROVISION.format(n=4)
    bordereau = classeur_xlsx.create_sheet("Bordereau")
    bordereau["D2"], bordereau["E2"], bordereau["F2"] = 120, arrondi_somme(2, 3), montant(2)
    bordereau["D3"], bordereau["E3"], bordereau["F3"] = 1, arrondi_somme(4), montant(3)
    bordereau["A4"], bordereau["F4"] = "Total HT", "=SUM(F2:F3)"
    bordereau["F5"] = "=ROUND(2.5,0)+ROUND(0.335,2)-'Paramètres'!$Z$9"
    evaluateur = Evaluateur(classeur_xlsx)
    assert evaluateur.cellule("Détail", "K2") == Decimal("1.063125")
    assert evaluateur.cellule("Détail", "K3") == Decimal("3.84")
    assert evaluateur.cellule("Détail", "K4") == Decimal("0.668")
    assert evaluateur.cellule("Bordereau", "E2") == Decimal("4.90")
    assert evaluateur.cellule("Bordereau", "F2") == Decimal("588.00")
    assert evaluateur.cellule("Bordereau", "E3") == Decimal("0.67")
    assert evaluateur.cellule("Bordereau", "F3") == Decimal("0.67")
    assert evaluateur.cellule("Bordereau", "F4") == Decimal("588.67")
    assert evaluateur.cellule("Bordereau", "F5") == Decimal("3.34")   # 3 + 0,34 − 0
    with pytest.raises(AssertionError):
        evaluateur.formule("PRODUIT(K2;K3)", "Détail")
    with pytest.raises(AssertionError):
        evaluateur.formule("H2*", "Détail")
    with pytest.raises(AssertionError):
        evaluateur.formule("'Détail'!K2:K3", "Bordereau")        # plage hors fonction


def test_libreoffice_recalcule_le_classeur_et_donne_le_total_de_controles_json(
        lot: Path, capsys, tmp_path: Path):
    """Condition 7 : le classeur rouvert et recalculé par LibreOffice donne le
    total de controles.json (sabotage : formule sans `(1-remise/100)`).
    Test lent, sauté si `soffice` est absent."""
    soffice = shutil.which("soffice")
    if soffice is None:
        pytest.skip("LibreOffice (soffice) absent : recalcul par un tableur non testé")
    code, _ = classeur(capsys, lot)
    assert code == 0
    sortie = tmp_path / "recalcule"
    sortie.mkdir()
    profil = tmp_path / "profil"
    conversion = subprocess.run(
        [soffice, "--headless", f"-env:UserInstallation={profil.as_uri()}", "--convert-to",
         "xlsx", "--outdir", str(sortie), str(lot / CHEMIN_CLASSEUR)],
        check=False, capture_output=True, timeout=180)
    assert conversion.returncode == 0, conversion.stderr
    calcule = load_workbook(sortie / "chiffrage.xlsx", data_only=True)
    fichier = lire_controles(lot)
    for ligne in calcule["Bordereau"].iter_rows(min_row=2, values_only=True):
        if ligne[0] == "Total HT":
            assert ligne[5] == pytest.approx(fichier["total_ht"], abs=0.005)
        elif ligne[0] in POSTES and not lignes_de(fichier)[ligne[0]]["pour_memoire"]:
            attendue = lignes_de(fichier)[ligne[0]]
            assert ligne[4] == pytest.approx(attendue["pu_ht"], abs=0.005), ligne[0]
            assert ligne[5] == pytest.approx(attendue["montant_ht"], abs=0.005), ligne[0]
