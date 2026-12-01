"""Tests de `remporte chiffrage verifier` : la copie remplie de la pièce de l'acheteur
comparée au chiffrage.

Le dossier de réponse (espace de travail, lots retenus, bordereau relevé, tarif
importé, fiche avec ses paramètres) vient de la fixture `lot` de
`test_chiffrage_controler.py` ; `choix.json` et les corrections sont écrits par le
test, puis le classeur est produit par `remporte chiffrage classeur` (aide de
`test_chiffrage_classeur.py`). La copie remplie est fabriquée par openpyxl comme le
ferait l'agent : le bordereau de `dce/` rouvert, les prix du classeur écrits en nombre
dans la colonne prix unitaire de chaque poste chiffré (ligne pour mémoire intacte,
formules de l'acheteur conservées, sans valeur calculée), le fichier enregistré dans
le dossier de remise du lot. Un enregistrement « par un tableur » (valeurs calculées
mises en cache dans le XML) est simulé pour les contrôles qui en dépendent. Données
fictives seulement.

Chaque constat se vérifie par son message exact, son niveau, son code, le code retour
et le JSON ; chaque refus par le code 1, le message exact et l'absence d'écriture ;
`verifier` n'écrit jamais rien (empreintes sha256 de tout l'espace avant et après).
"""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path

import pytest
from openpyxl import load_workbook
from test_chiffrage_classeur import (
    CHEMIN_CLASSEUR, classeur, classeur_json, recalculer, retirer_le_choix,
)
from test_chiffrage_controler import (
    POSTES, choix, choix_nominal, constats, ecrire_fichiers_de_l_agent, espace_de,
    lire_controles, provision, relevé, remplacer, verifie_constat,
)
from test_chiffrage_controler import lot as lot
from test_chiffrage_preparer import CANDIDATS, correspondance, ecrire_json, feuille
from test_chiffrage_preparer import reponse as reponse
from test_livraison_lot import empreinte, empreintes_dossier

from remporte.cli import main

# ---------------------------------------------------------------------------
# Données du bordereau de test et attentes
# ---------------------------------------------------------------------------

DOSSIER_LOT = "chiffrage/lot-02"
CHEMIN_BORDEREAU = "dce/DPGF lot 02.xlsx"
CHEMIN_CONTROLES = f"{DOSSIER_LOT}/controles.json"
CHEMIN_REMISE = "reponse/Lot 02 - Électricité courants forts"
NOM_COPIE = "DPGF lot 02.xlsx"
CHEMIN_COPIE = f"{CHEMIN_REMISE}/{NOM_COPIE}"
ONGLET = "DPGF"
COLONNE_PU = "E"
# Ligne Excel de chaque poste du bordereau de test (en-tête en ligne 2).
LIGNE = {"1.1": 3, "2.1.1": 5, "2.1.2": 6, "2.1.3": 7, "2.2.1": 10, "2.2.2": 11,
         "2.3.1": 13, "2.3.2": 14, "2.3.3": 15, "2.3.4": 16}
MEMOIRE = "2.2.2"
VERIFIES = [p for p in POSTES if p != MEMOIRE]
TOTAL = 4580.44
# Prix unitaires du chiffrage (colonne E de la copie fidèle) : ceux de controles.json.
PRIX = {"1.1": 350.0, "2.1.1": 4.9, "2.1.2": 42.5, "2.1.3": 3.97, "2.2.1": 84.58,
        "2.3.1": 38.5, "2.3.2": 1850.0, "2.3.3": 120.0, "2.3.4": 96.0}
# Valeurs enregistrées par un tableur pour chaque formule de la copie fidèle. La
# formule `=SUM(F5:F16)` du bordereau de test omet deux lignes : la valeur du total
# est choisie égale à la somme des lignes (celle du chiffrage).
CALCULEES = {"F3": 350.0, "F5": 588.0, "F6": 510.0, "F7": 158.8, "F8": 1256.8,
             "F10": 676.64, "F13": 231.0, "F14": 1850.0, "F16": 96.0, "F17": TOTAL}

CLES_JSON = {"ok", "fichier", "correspondance_par", "lignes_verifiees", "total_copie_ht",
             "total_affiche_ht", "total_chiffrage_ht", "constats"}

PIECE_DCE = "Vérifiez la copie remplie dans le dossier de remise, pas la pièce du DCE."
SANS_CLASSEUR = "Produisez d'abord le classeur : `remporte chiffrage classeur --lot 02`."
CLASSEUR_PERIME = ("Le classeur ne reflète plus le chiffrage : relancez "
                   "`remporte chiffrage classeur --lot 02`.")
BLOCAGE_1 = ("Le contrôle du lot 02 bloque encore (1 point) : levez-les avant de "
             "vérifier la pièce.")
BLOCAGE_2 = ("Le contrôle du lot 02 bloque encore (2 points) : levez-les avant de "
             "vérifier la pièce.")


def ecarts(n: int) -> str:
    return (f"La copie du lot 02 a {n} écart{'s' if n > 1 else ''} bloquant"
            f"{'s' if n > 1 else ''} avec le chiffrage.")


VALEURS_NON_CALCULEES = ("Les formules de la copie n'ont pas de valeur calculée : ouvrez "
                         "le fichier dans Excel ou LibreOffice et enregistrez-le, pour que "
                         "l'acheteur voie les montants.")
ALERTE_CALC = {"niveau": "alerte", "code": "valeurs_non_calculees", "poste": None,
               "message": VALEURS_NON_CALCULEES}
HORS_REMISE = f"La copie n'est pas dans le dossier de remise du lot ({CHEMIN_REMISE})."
ONGLET_ABSENT = "Onglet absent de la copie : DPGF."
LIGNE_ABSENTE = "Poste 2.3.1 : ligne absente de la copie."
PRIX_VIDE = "Poste 1.1 : prix unitaire vide (cellule E3)."
PRIX_NUL = ("Poste 2.1.3 : prix unitaire à 0 € (cellule E7). Une absence de prix ne peut "
            "pas devenir zéro.")
PRIX_DIFFERENT = ("Poste 2.3.2 : prix unitaire 1 850,01 € HT dans la copie, 1 850,00 € HT "
                  "au chiffrage.")
QUANTITE_DIFFERENTE = "Poste 2.1.3 : quantité 35 dans la copie, 40 au chiffrage."
TOTAL_DIFFERENT = ("Total des lignes de la copie 4 581,03 € HT, total du chiffrage "
                   "4 580,44 € HT.")
TOTAL_AFFICHE_FAUX = ("Total affiché dans la copie 4 580,00 € HT, somme des lignes "
                      "4 580,44 € HT.")
PRIX_HORS_POSTE = "Ligne 4 : un prix est écrit hors d'un poste (« 2.1 Distribution »)."
TRAME_2_1_3 = ("Poste 2.1.3 : la ligne 7 de la copie porte « Prise de courant 16 A "
               "(modifiée) » au lieu de « Prise de courant 16 A ». Ne modifiez pas la "
               "trame de l'acheteur.")


def trame(poste: str, ligne: int, texte: str, designation: str) -> str:
    return (f"Poste {poste} : la ligne {ligne} de la copie porte « {texte} » au lieu de "
            f"« {designation} ». Ne modifiez pas la trame de l'acheteur.")


def illisible(texte: str) -> str:
    return (f"Poste 2.3.2 : prix unitaire illisible (cellule E14 : « {texte} »). "
            "Écrivez le prix en nombre.")


def formule_supprimee(cellule: str, formule: str) -> str:
    return (f"Cellule {cellule} : la formule de l'acheteur a disparu (« {formule} »). "
            "Remettez-la.")


# ---------------------------------------------------------------------------
# Fabriques : copie remplie, modifications, enregistrement « par un tableur »
# ---------------------------------------------------------------------------

def prix_du_classeur(dossier: Path) -> dict[str, float | None]:
    """Prix unitaire de chaque poste, recalculé depuis les formules du classeur
    produit par `remporte chiffrage classeur` (None pour une ligne pour mémoire)."""
    valeurs = recalculer(dossier)["postes"]
    return {poste: None if pu is None else float(pu) for poste, (pu, _) in valeurs.items()}


def lire_postes(dossier: Path) -> dict:
    return json.loads((dossier / DOSSIER_LOT / "postes.json").read_text(encoding="utf-8"))


def copie_remplie(dossier: Path, *, bordereau: str = CHEMIN_BORDEREAU, onglet: str = ONGLET,
                  colonne_pu: str = COLONNE_PU, nom: str = NOM_COPIE,
                  sous: Path | None = None, lignes_inserees: int = 0) -> Path:
    """Copie remplie comme l'agent la fait : le bordereau de `dce/` rouvert par
    openpyxl, `lignes_inserees` lignes vides insérées tout en haut, le prix du
    classeur écrit en nombre dans la colonne prix unitaire de chaque poste chiffré
    (la ligne pour mémoire reste vide), les formules de l'acheteur conservées ;
    enregistrée sous `sous` (le dossier de remise du lot par défaut)."""
    prix = prix_du_classeur(dossier)
    classeur_xlsx = load_workbook(dossier / bordereau)
    feuille_copie = classeur_xlsx[onglet]
    if lignes_inserees:
        feuille_copie.insert_rows(1, amount=lignes_inserees)
    for poste in lire_postes(dossier)["postes"]:
        pu = prix.get(poste["id"])
        if pu is not None:
            feuille_copie[f"{colonne_pu}{poste['ligne'] + lignes_inserees}"] = pu
    cible = (dossier / CHEMIN_REMISE if sous is None else sous) / nom
    cible.parent.mkdir(parents=True, exist_ok=True)
    classeur_xlsx.save(cible)
    return cible


def modifier(chemin: Path, onglet: str = ONGLET, **cellules) -> Path:
    """Réécrit des cellules de la copie (une chaîne « =… » devient une formule
    sans valeur calculée, comme sous openpyxl)."""
    classeur_xlsx = load_workbook(chemin)
    for reference, valeur in cellules.items():
        classeur_xlsx[onglet][reference] = valeur
    classeur_xlsx.save(chemin)
    return chemin


def vider_ligne(chemin: Path, rang: int, onglet: str = ONGLET) -> Path:
    classeur_xlsx = load_workbook(chemin)
    feuille_copie = classeur_xlsx[onglet]
    for colonne in range(1, feuille_copie.max_column + 1):
        feuille_copie.cell(row=rang, column=colonne).value = None
    classeur_xlsx.save(chemin)
    return chemin


def renommer_onglet(chemin: Path, ancien: str, nouveau: str) -> Path:
    classeur_xlsx = load_workbook(chemin)
    classeur_xlsx[ancien].title = nouveau
    classeur_xlsx.save(chemin)
    return chemin


def inserer_colonne(chemin: Path, rang: int = 2) -> Path:
    """Insère une colonne vide (les valeurs glissent, les formules gardent leur
    texte : openpyxl ne les réécrit pas) : la mise en page de la copie diffère
    du bordereau."""
    classeur_xlsx = load_workbook(chemin)
    classeur_xlsx[ONGLET].insert_cols(rang)
    classeur_xlsx.save(chemin)
    return chemin


def enregistrer_dans_un_tableur(chemin: Path, valeurs: dict[str, float],
                                onglet: str = ONGLET) -> Path:
    """Simule l'enregistrement de la copie par un tableur : chaque cellule à
    formule de `valeurs` reçoit sa valeur calculée mise en cache (`<v>`), la
    formule restant en place."""
    with zipfile.ZipFile(chemin) as archive:
        contenu = {nom: archive.read(nom) for nom in archive.namelist()}
    feuille_xml = _feuille_xml(contenu, onglet)
    xml = contenu[feuille_xml].decode("utf-8")
    for reference, valeur in valeurs.items():
        motif = re.compile(r'(<c r="%s"(?: [^>]*)?>)(<f>[^<]*</f>)<v></v>' % reference)
        xml, remplacements = motif.subn(
            lambda m: f"{m.group(1)}{m.group(2)}<v>{valeur!r}</v>", xml)
        assert remplacements == 1, (reference, remplacements)
    contenu[feuille_xml] = xml.encode("utf-8")
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as archive:
        for nom, donnees in contenu.items():
            archive.writestr(nom, donnees)
    return chemin


def _feuille_xml(contenu: dict[str, bytes], onglet: str) -> str:
    """Chemin XML de l'onglet dans le classeur (feuille → relation → cible)."""
    classeur_xml = contenu["xl/workbook.xml"].decode("utf-8")
    relations_xml = contenu["xl/_rels/workbook.xml.rels"].decode("utf-8")
    feuille = re.search(r'<sheet [^>]*name="%s"[^>]*r:id="([^"]+)"' % re.escape(onglet),
                        classeur_xml)
    assert feuille, onglet
    cible = re.search(r'<Relationship [^>]*Target="([^"]+)"[^>]*Id="%s"' % feuille[1],
                      relations_xml)
    assert cible, feuille[1]
    return cible[1].lstrip("/")


# ---------------------------------------------------------------------------
# Aides d'appel
# ---------------------------------------------------------------------------

def appeler(capsys, dossier: Path, fichier, *options: str, lot: str | None = "02",
            en_json: bool = True) -> tuple[int, str, str]:
    """Appelle `chiffrage verifier` et rend (code, stdout, stderr), sans trace."""
    argv = ["chiffrage", "verifier"]
    if lot is not None:
        argv += ["--lot", lot]
    argv += [str(fichier), *options, "--dossier", str(dossier)] + (["--json"] if en_json else [])
    code = main(argv)
    brut = capsys.readouterr()
    assert "Traceback" not in brut.out + brut.err
    return code, brut.out, brut.err


def verifier(capsys, dossier: Path, fichier, *options: str, lot: str | None = "02") -> tuple[
        int, dict]:
    """`chiffrage verifier --json` : rend (code, objet JSON de stdout), sans trace
    ni sortie d'erreur."""
    code, sortie, erreurs = appeler(capsys, dossier, fichier, *options, lot=lot)
    assert erreurs == "", erreurs
    assert sortie.startswith("{"), sortie
    return code, json.loads(sortie)


def refuser(capsys, dossier: Path, fichier, *options: str, erreur: str | None = None,
            fragment: str | None = None, en_json: bool = True, lot: str | None = "02") -> str:
    """Refus attendu : code 1, rien d'écrit ; en JSON `{"ok": false, "erreur": …}`
    sur stdout, sinon « Erreur : … » sur stderr. Rend le message."""
    avant = empreintes_dossier(dossier)
    code, sortie, erreurs = appeler(capsys, dossier, fichier, *options, lot=lot,
                                    en_json=en_json)
    assert code == 1, f"code {code}, attendu 1"
    if en_json:
        donnees = json.loads(sortie)
        assert set(donnees) == {"ok", "erreur"}, donnees
        assert donnees["ok"] is False
        message = donnees["erreur"]
    else:
        assert sortie == "", sortie
        assert erreurs.startswith("Erreur : "), erreurs
        message = erreurs[len("Erreur : "):].rstrip("\n")
    if erreur is not None:
        assert message == erreur, message
    if fragment is not None:
        assert fragment in message, message
    assert empreintes_dossier(dossier) == avant
    return message


def sans_poste(donnees: dict, code: str, niveau: str, message: str) -> dict:
    """Le constat de ce code, sans poste, est unique et vaut exactement celui
    attendu (niveau, code, poste, message)."""
    trouves = [c for c in donnees["constats"] if c["code"] == code]
    assert len(trouves) == 1, trouves
    assert trouves[0] == {"niveau": niveau, "code": code, "poste": None, "message": message}
    return trouves[0]


def constat_unique(donnees: dict, code: str, niveau: str, message: str) -> dict:
    """Le constat de ce code est unique, au niveau attendu, avec ce message exact
    (son poste n'est pas fixé par la spec)."""
    trouves = constats(donnees, code)
    assert len(trouves) == 1, donnees["constats"]
    assert trouves[0]["niveau"] == niveau
    assert trouves[0]["message"] == message, trouves[0]
    return trouves[0]


def codes(donnees: dict, niveau: str | None = None) -> list[str]:
    return [c["code"] for c in constats(donnees, niveau=niveau)]


def bloquants(donnees: dict) -> list[tuple[str, str | None]]:
    return [(c["code"], c["poste"]) for c in constats(donnees, niveau="bloquant")]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def pret(lot: Path, capsys) -> Path:
    """Lot 02 chiffré sans bloquant : fichiers de l'agent écrits, classeur produit
    par `remporte chiffrage classeur`, dossier de remise du lot créé par
    `remporte livraison dossier`. La copie remplie n'existe pas encore."""
    ecrire_fichiers_de_l_agent(lot, choix_nominal())
    code, resultat = classeur_json(capsys, lot)
    assert code == 0, resultat
    assert main(["livraison", "dossier", "--lot", "02", "--dossier", str(lot)]) == 0
    capsys.readouterr()
    return lot


@pytest.fixture()
def copie(pret: Path) -> Path:
    """Copie remplie fidèle, dans le dossier de remise du lot."""
    return copie_remplie(pret)


@pytest.fixture()
def calculee(copie: Path) -> Path:
    """Copie fidèle enregistrée « par un tableur » : toutes les formules ont une
    valeur calculée."""
    return enregistrer_dans_un_tableur(copie, CALCULEES)


# ---------------------------------------------------------------------------
# Prérequis : dossier de réponse, lot, dossier du lot, choix
# ---------------------------------------------------------------------------

def test_hors_dossier_de_reponse_rend_le_code_2(tmp_path: Path, monkeypatch, capsys):
    """Sans dossier de réponse : code 2 et le message existant, avant tout autre
    contrôle ; rien n'est créé."""
    monkeypatch.chdir(tmp_path)
    cible = tmp_path / "ailleurs"
    message = (f"pas de dossier de réponse (.remporte/etat.json) dans {cible} "
               "ni au-dessus. Lancez `remporte init <DCE>` d'abord.")
    for argv in (["chiffrage", "verifier", "--lot", "02", "x.xlsx", "--dossier", str(cible),
                  "--json"],
                 ["chiffrage", "verifier", "--lot", "02", "x.xlsx", "--dossier", str(cible)],
                 ["chiffrage", "verifier", "--dossier", str(cible)]):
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


def test_lot_absent_ou_non_retenu_est_refuse(pret: Path, capsys):
    """Lot absent de la commande (avec la liste des lots retenus), lot du tri non
    retenu, lot hors du tri : code 1, le message exact, rien d'écrit."""
    code, sortie, erreurs = appeler(capsys, pret, pret / CHEMIN_COPIE, lot=None, en_json=False)
    assert code == 1 and sortie == ""
    assert erreurs == "Erreur : Indiquez le lot avec --lot (lots retenus : 02).\n"
    for lot in ("05", "9"):
        refuser(capsys, pret, pret / CHEMIN_COPIE, lot=lot,
                erreur=f"Le lot {lot} n'a pas été retenu.")


def test_dossier_du_lot_absent_demande_de_relever_les_postes(reponse: Path, capsys):
    """Sans dossier de chiffrage ni postes.json : le refus commun, rien d'écrit."""
    fichier = reponse / "reponse" / "copie.xlsx"
    fichier.parent.mkdir()
    fichier.write_bytes(b"copie fictive, jamais lue")
    message = ("Relevez d'abord les postes du lot 02 avec `remporte chiffrage preparer "
               "--lot 02 --bordereau <fichier>`.")
    refuser(capsys, reponse, fichier, erreur=message)
    assert not (reponse / "chiffrage").exists()


def test_choix_absent_dit_ou_ecrire_les_choix(lot: Path, capsys):
    """Le contrôle refait exige choix.json : son refus, avant la lecture de la copie."""
    fichier = lot / "reponse" / "copie.xlsx"
    fichier.parent.mkdir()
    fichier.write_bytes(b"copie fictive, jamais lue")
    refuser(capsys, lot, fichier, erreur="Écrivez d'abord les choix de prix du lot 02 dans "
            "chiffrage/lot-02/choix.json (`remporte guide chiffrage`).")
    assert not (lot / CHEMIN_CONTROLES).exists()


# ---------------------------------------------------------------------------
# Prérequis : la pièce, le contrôle, le classeur
# ---------------------------------------------------------------------------

def test_fichier_introuvable(pret: Path, capsys):
    chemin = pret / CHEMIN_REMISE / "absent.xlsx"
    refuser(capsys, pret, chemin, erreur=f"Fichier introuvable : {chemin}.")


@pytest.mark.parametrize("extension", [".csv", ".xls", ".ods"])
def test_format_non_pris_en_charge(pret: Path, capsys, extension: str):
    """Seuls .xlsx et .xlsm se vérifient ; `.xls` n'est pas relu, même converti
    à la main (le message ne renvoie pas à la conversion)."""
    chemin = pret / CHEMIN_REMISE / f"copie{extension}"
    chemin.write_bytes(b"contenu fictif")
    refuser(capsys, pret, chemin, erreur=f"Format non pris en charge pour la pièce remplie : "
            f"{extension} (attendu : .xlsx).")


def test_xlsm_accepte(pret: Path, capsys):
    chemin = copie_remplie(pret, nom="DPGF lot 02.xlsm")
    code, donnees = verifier(capsys, pret, chemin)
    assert code == 0, donnees
    assert donnees["fichier"] == f"{CHEMIN_REMISE}/DPGF lot 02.xlsm"
    assert donnees["constats"] == [ALERTE_CALC]


def test_la_piece_du_dce_est_refusee(pret: Path, copie: Path, monkeypatch, capsys):
    """Condition 5 : le bordereau d'origine, une copie déposée sous dce/, le
    bordereau désigné par un chemin relatif depuis le dossier : même refus, avant
    tout contrôle ; la pièce du DCE garde son empreinte."""
    refuser(capsys, pret, pret / CHEMIN_BORDEREAU, erreur=PIECE_DCE, en_json=False)
    sous_dce = pret / "dce" / "copie.xlsx"
    sous_dce.write_bytes(copie.read_bytes())
    refuser(capsys, pret, sous_dce, erreur=PIECE_DCE)
    empreinte_bordereau = empreinte(pret / CHEMIN_BORDEREAU)
    monkeypatch.chdir(pret)
    code = main(["chiffrage", "verifier", "--lot", "02", CHEMIN_BORDEREAU, "--json"])
    brut = capsys.readouterr()
    assert code == 1 and "Traceback" not in brut.out
    assert json.loads(brut.out) == {"ok": False, "erreur": PIECE_DCE}
    assert empreinte(pret / CHEMIN_BORDEREAU) == empreinte_bordereau


def test_un_controle_bloquant_empeche_de_verifier(copie: Path, pret: Path, capsys):
    """Condition 5 : un choix retiré depuis le classeur : le contrôle refait
    bloque (un point, puis deux), `controles.json` n'est pas réécrit, la copie
    n'est pas lue. Sabotage : faire confiance au controles.json ancien, ou
    vérifier quand même."""
    retirer_le_choix(pret, "2.3.4")
    refuser(capsys, pret, copie, erreur=BLOCAGE_1)
    assert lire_controles(pret)["bloquant"] is False      # le contrôle n'est pas réécrit
    retirer_le_choix(pret, "2.3.2")
    refuser(capsys, pret, copie, erreur=BLOCAGE_2)
    assert lire_controles(pret)["bloquant"] is False


def test_classeur_absent_demande_de_le_produire(lot: Path, capsys):
    """Postes relevés et choix écrits, mais pas de classeur : refus après le
    contrôle, rien d'écrit (ni controles.json)."""
    ecrire_fichiers_de_l_agent(lot, choix_nominal())
    fichier = lot / "reponse" / "copie.xlsx"
    fichier.parent.mkdir()
    fichier.write_bytes(b"copie fictive, jamais lue")
    refuser(capsys, lot, fichier, erreur=SANS_CLASSEUR)
    assert not (lot / CHEMIN_CONTROLES).exists()


def test_classeur_plus_ancien_que_le_dernier_choix_est_refuse(copie: Path, pret: Path,
                                                               capsys):
    """Condition 5 : un choix modifié depuis le classeur (provision 1 850 →
    1 800) : l'empreinte de `Paramètres!B8` ne correspond plus au contrôle refait ;
    rien d'écrit. Le classeur relancé, la copie remplie du nouveau prix passe.
    Sabotage : comparer au controles.json ancien."""
    chemin = pret / DOSSIER_LOT / "choix.json"
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    for c in donnees["choix"]:
        if c["poste"] == "2.3.2":
            c["composants"][0]["montant_ht"] = 1800
    ecrire_json(chemin, donnees)
    refuser(capsys, pret, copie, erreur=CLASSEUR_PERIME)
    code, resultat = classeur_json(capsys, pret)
    assert code == 0 and resultat["total_ht"] == 4530.44
    code, donnees = verifier(capsys, pret, copie_remplie(pret))
    assert code == 0, donnees
    assert donnees["total_chiffrage_ht"] == 4530.44
    assert load_workbook(copie)[ONGLET]["E14"].value == 1800


def test_ordre_des_prerequis(copie: Path, pret: Path, capsys):
    """Fichier introuvable avant la pièce du DCE, avant le contrôle bloquant,
    avant le classeur absent : un seul message, le premier qui s'applique."""
    retirer_le_choix(pret, "2.3.4")
    (pret / CHEMIN_CLASSEUR).unlink()
    absent = pret / CHEMIN_REMISE / "absent.xlsx"
    refuser(capsys, pret, absent, erreur=f"Fichier introuvable : {absent}.")
    refuser(capsys, pret, pret / CHEMIN_BORDEREAU, erreur=PIECE_DCE)
    refuser(capsys, pret, copie, erreur=BLOCAGE_1)


# ---------------------------------------------------------------------------
# CLI commun
# ---------------------------------------------------------------------------

def test_arguments_refuses_par_argparse_sont_rapportes_en_francais(pret: Path, copie: Path,
                                                                    capsys):
    """Option inconnue, pièce absente : code 1 et le message unique ; `chiffrage
    --help` connaît l'action, `chiffrage verifier --help` ses options, en français."""
    message = ("Arguments de la commande chiffrage invalides. Consultez "
               "`remporte chiffrage --help`.")
    for argv in (["chiffrage", "verifier", "--lot", "02", str(copie), "--inconnue",
                  "--dossier", str(pret)],
                 ["chiffrage", "verifier", "--lot", "02", str(copie), "--inconnue", "--json",
                  "--dossier", str(pret)],
                 ["chiffrage", "verifier", "--lot", "02", "--json", "--dossier", str(pret)]):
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
    with pytest.raises(SystemExit) as sortie:
        main(["chiffrage", "--help"])
    assert sortie.value.code == 0
    assert re.search(r"^ {4}verifier\s+\S", capsys.readouterr().out, re.M)
    with pytest.raises(SystemExit) as sortie:
        main(["chiffrage", "verifier", "-h"])
    assert sortie.value.code == 0
    aide = capsys.readouterr().out
    assert aide.startswith("Utilisation : remporte chiffrage verifier")
    for option in ("--lot", "--correspondance", "--dossier", "--json", "FICHIER"):
        assert option in aide, option
    for anglais in ("usage:", "show this help", "positional arguments"):
        assert anglais not in aide, anglais


# ---------------------------------------------------------------------------
# Condition 1 : copie fidèle, code 0, alerte valeurs_non_calculees
# ---------------------------------------------------------------------------

def test_les_prix_ecrits_dans_la_copie_sont_ceux_du_classeur(copie: Path, pret: Path):
    """Contrat de la copie de test : les prix recalculés du classeur sont ceux de
    controles.json (le chiffrage), écrits en nombre en colonne E ; la ligne pour
    mémoire reste vide ; les formules de l'acheteur sont là, sans valeur."""
    assert prix_du_classeur(pret) == {**PRIX, MEMOIRE: None}
    fichier = lire_controles(pret)
    assert {l["poste"]: l["pu_ht"] for l in fichier["lignes"]} == {**PRIX, MEMOIRE: None}
    assert fichier["total_ht"] == TOTAL
    feuille_copie = load_workbook(copie)[ONGLET]
    assert {p: feuille_copie[f"E{LIGNE[p]}"].value for p in VERIFIES} == PRIX
    assert feuille_copie["E11"].value is None
    assert feuille_copie["F14"].value == "=D14*E14"
    valeurs = load_workbook(copie, data_only=True)[ONGLET]
    assert [valeurs[c].value for c in CALCULEES] == [None] * len(CALCULEES)


def test_copie_fidele_code_zero_avec_alerte_valeurs_non_calculees(copie: Path, pret: Path,
                                                                    capsys):
    """Condition 1 : code 0, par numéro de poste, neuf lignes vérifiées, les
    trois totaux, un seul constat (alerte `valeurs_non_calculees`). Sabotage :
    bloquer sur les valeurs non calculées."""
    code, donnees = verifier(capsys, pret, copie)
    assert code == 0, donnees
    assert set(donnees) == CLES_JSON
    assert donnees == {"ok": True, "fichier": CHEMIN_COPIE, "correspondance_par": "numero",
                       "lignes_verifiees": 9, "total_copie_ht": TOTAL, "total_affiche_ht": None,
                       "total_chiffrage_ht": TOTAL, "constats": [ALERTE_CALC]}


def test_sortie_texte_d_une_copie_fidele(copie: Path, pret: Path, capsys):
    """Texte : la copie et son nombre de lignes, les deux totaux, puis les
    alertes en tirets ; jamais « Aucun écart » tant qu'il y a un constat."""
    code, sortie, erreurs = appeler(capsys, pret, copie, en_json=False)
    assert code == 0 and erreurs == ""
    assert "Traceback" not in sortie
    lignes = sortie.splitlines()
    assert lignes[:2] == [
        f"Copie vérifiée : {CHEMIN_COPIE} (9 lignes, par numéro de poste).",
        "Total de la copie : 4 580,44 € HT ; total du chiffrage : 4 580,44 €.",
    ]
    assert "- " + VALEURS_NON_CALCULEES in lignes[2:]
    assert "Aucun écart" not in sortie


def test_sortie_texte_sans_aucun_ecart(calculee: Path, pret: Path, capsys):
    code, sortie, erreurs = appeler(capsys, pret, calculee, en_json=False)
    assert code == 0 and erreurs == ""
    lignes = sortie.splitlines()
    assert lignes[:2] == [
        f"Copie vérifiée : {CHEMIN_COPIE} (9 lignes, par numéro de poste).",
        "Total de la copie : 4 580,44 € HT ; total du chiffrage : 4 580,44 €.",
    ]
    assert "Aucun écart avec le chiffrage." in lignes[2:]


def test_copie_enregistree_par_un_tableur_n_a_plus_de_valeurs_non_calculees(calculee: Path,
                                                                           pret: Path, copie: Path,
                                                                           capsys):
    """Toutes les formules ont une valeur enregistrée : aucun constat, le total
    affiché est lu ; une seule formule de montant sans valeur suffit à l'alerte."""
    code, donnees = verifier(capsys, pret, calculee)
    assert code == 0, donnees
    assert donnees["constats"] == []
    assert donnees["total_affiche_ht"] == TOTAL
    partial = {c: v for c, v in CALCULEES.items() if c != "F3"}
    enregistrer_dans_un_tableur(copie_remplie(pret), partial)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 0 and codes(donnees) == ["valeurs_non_calculees"]
    assert donnees["total_affiche_ht"] == TOTAL


def test_sortie_texte_avec_bloquants(copie: Path, pret: Path, capsys):
    """Avec un bloquant : code 1, la copie et les totaux, puis un tiret par
    message bloquant puis par alerte ; jamais « Aucun écart »."""
    modifier(copie, E14=1850.01)
    code, sortie, erreurs = appeler(capsys, pret, copie, en_json=False)
    texte = sortie + erreurs
    assert code == 1
    lignes = texte.splitlines()
    assert f"Copie vérifiée : {CHEMIN_COPIE} (9 lignes, par numéro de poste)." in lignes
    assert "Total de la copie : 4 580,45 € HT ; total du chiffrage : 4 580,44 €." in lignes
    assert "- " + PRIX_DIFFERENT in lignes
    assert "- " + VALEURS_NON_CALCULEES in lignes
    assert "Aucun écart" not in texte


# ---------------------------------------------------------------------------
# Condition 2 : prix vide, prix à 0, prix décalé de 0,01 €
# ---------------------------------------------------------------------------

def test_prix_vide_bloque(copie: Path, pret: Path, capsys):
    modifier(copie, E3=None)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1 and donnees["ok"] is False
    verifie_constat(donnees, "prix_vide", "bloquant", "1.1", PRIX_VIDE)
    assert "prix_nul" not in codes(donnees)          # vide n'est pas zéro


def test_prix_nul_bloque(copie: Path, pret: Path, capsys):
    modifier(copie, E7=0)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    verifie_constat(donnees, "prix_nul", "bloquant", "2.1.3", PRIX_NUL)
    assert "prix_vide" not in codes(donnees)


@pytest.mark.parametrize("valeur", ["quarante euros", "=40+2.5"],
                         ids=["texte non lisible", "formule sans valeur enregistrée"])
def test_prix_illisible_bloque(copie: Path, pret: Path, capsys, valeur: str):
    """Texte que `lire_montant` ne lit pas, ou formule sans valeur enregistrée
    (le texte de la formule est montré) : bloquant. Sabotage : lire la copie
    sans ses formules et prendre la formule pour une cellule vide."""
    modifier(copie, E14=valeur)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    verifie_constat(donnees, "prix_illisible", "bloquant", "2.3.2", illisible(valeur))
    assert "prix_vide" not in codes(donnees)


def test_prix_en_texte_lisible_est_accepte(copie: Path, pret: Path, capsys):
    """« 1 850,00 € HT » se lit par `lire_montant` : aucun constat. Sabotage :
    exiger un type nombre."""
    modifier(copie, E14="1 850,00 € HT", E3="350")
    code, donnees = verifier(capsys, pret, copie)
    assert code == 0, donnees
    assert codes(donnees) == ["valeurs_non_calculees"]


def test_prix_different_bloque_au_centime(copie: Path, pret: Path, capsys):
    modifier(copie, E14=1850.01)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1 and donnees["ok"] is False and donnees["erreur"] == ecarts(
        len(bloquants(donnees)))
    verifie_constat(donnees, "prix_different", "bloquant", "2.3.2", PRIX_DIFFERENT)


def test_prix_different_sous_le_demi_centime_n_est_pas_signale(copie: Path, pret: Path,
                                                                capsys):
    """Écart de 0,0049 € : sous la tolérance de 0,005 €, aucun `prix_different`
    (le total des lignes, lui, diffère : 4,9049 × 120 = 588,59) ; à 0,006 €, il
    est signalé."""
    modifier(copie, E5=4.9049)
    code, donnees = verifier(capsys, pret, copie)
    assert "prix_different" not in codes(donnees)
    assert donnees["total_copie_ht"] == 4581.03
    modifier(copie, E5=4.906)
    code, donnees = verifier(capsys, pret, copie)
    assert [c["poste"] for c in constats(donnees, "prix_different", "bloquant")] == ["2.1.1"]


def test_trois_bloquants_distincts(copie: Path, pret: Path, capsys):
    """Condition 2 : un prix vide, un prix à 0, un prix décalé de 0,01 € → trois
    bloquants distincts dans l'ordre du bordereau, les alertes après, code 1,
    `erreur` au pluriel. Sabotage : confondre vide et zéro, ou laisser passer
    un centime."""
    modifier(copie, E3=None, E7=0, E14=1850.01)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1 and donnees["ok"] is False
    assert set(donnees) == CLES_JSON | {"erreur"}
    verifie_constat(donnees, "prix_vide", "bloquant", "1.1", PRIX_VIDE)
    verifie_constat(donnees, "prix_nul", "bloquant", "2.1.3", PRIX_NUL)
    verifie_constat(donnees, "prix_different", "bloquant", "2.3.2", PRIX_DIFFERENT)
    assert [c["code"] for c in constats(donnees, niveau="bloquant") if c["poste"]] == [
        "prix_vide", "prix_nul", "prix_different"]
    niveaux = [c["niveau"] for c in donnees["constats"]]
    assert niveaux == sorted(niveaux, key=lambda n: n != "bloquant")   # bloquants d'abord
    assert codes(donnees, "alerte") == ["valeurs_non_calculees"]
    assert donnees["erreur"] == ecarts(niveaux.count("bloquant"))


def test_quantite_differente_bloque(copie: Path, pret: Path, capsys):
    """Quantité de la copie ≠ quantité retenue (celle du bordereau ici)."""
    modifier(copie, D7=35)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    verifie_constat(donnees, "quantite_differente", "bloquant", "2.1.3", QUANTITE_DIFFERENTE)


def test_quantite_retenue_au_choix_est_la_reference(copie: Path, pret: Path, capsys):
    """Quantité retenue 35 au choix (au lieu de 40 au bordereau) : la copie qui
    porte 40 est signalée, celle qui porte 35 passe ; le total suit."""
    donnees = remplacer(choix_nominal(), "2.1.3", quantite=35,
                        origine_quantite="M. Martin le 28/11")
    code, _ = classeur(capsys, pret, donnees)
    assert code == 0
    code, resultat = verifier(capsys, pret, copie)
    assert code == 1
    verifie_constat(resultat, "quantite_differente", "bloquant", "2.1.3",
                    "Poste 2.1.3 : quantité 40 dans la copie, 35 au chiffrage.")
    modifier(copie, D7=35)
    code, resultat = verifier(capsys, pret, copie)
    assert code == 0, resultat
    assert (resultat["total_copie_ht"], resultat["total_chiffrage_ht"]) == (4560.59, 4560.59)
    assert codes(resultat) == ["valeurs_non_calculees"]


# ---------------------------------------------------------------------------
# Condition 3 : formule de l'acheteur remplacée par une valeur
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cellule,formule", [("F14", "=D14*E14"), ("F17", "=SUM(F5:F16)"),
                                             ("F8", "=SUM(F5:F7)")],
                         ids=["montant d'un poste", "total", "sous-total"])
def test_formule_remplacee_par_une_valeur_est_une_formule_supprimee(copie: Path, pret: Path,
                                                                     capsys, cellule: str,
                                                                     formule: str):
    """Condition 3 : une formule de montant ou de total remplacée par une valeur
    (le plus souvent son résultat) → `formule_supprimee`, bloquant, sans autre
    constat sur les prix. Sabotage : ne comparer que les valeurs (l'original
    n'a pas de valeur enregistrée : une comparaison des valeurs ne voit rien)."""
    modifier(copie, **{cellule: 1850.0})
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    constat_unique(donnees, "formule_supprimee", "bloquant", formule_supprimee(cellule, formule))
    assert [c["code"] for c in constats(donnees, niveau="bloquant")] == ["formule_supprimee"]


# ---------------------------------------------------------------------------
# Condition 4 : correspondance par numéro, par ligne, trame modifiée
# ---------------------------------------------------------------------------

def test_une_ligne_inseree_au_dessus_des_postes_est_retrouvee_par_numero(pret: Path, capsys):
    """Condition 4 : une ligne insérée au-dessus des postes, colonne numéro
    présente : chaque poste est retrouvé par son numéro, aucun écart (les lignes
    de totaux aussi). Sabotage : ne chercher que par numéro de ligne."""
    chemin = copie_remplie(pret, lignes_inserees=1)
    code, donnees = verifier(capsys, pret, chemin)
    assert code == 0, donnees
    assert donnees["correspondance_par"] == "numero"
    assert donnees["lignes_verifiees"] == 9
    assert donnees["constats"] == [ALERTE_CALC]


def test_sans_colonne_numero_une_ligne_inseree_est_une_trame_modifiee(pret: Path, capsys):
    """Condition 4, sans colonne numéro (correspondance de la copie qui n'en
    désigne pas) : la copie est lue par ligne ; une ligne insérée au-dessus des
    postes décale tout → `trame_modifiee` sur chaque poste, pour mémoire compris."""
    chemin = copie_remplie(pret, lignes_inserees=1, nom="DPGF décalée.xlsx")
    corr = ecrire_json(pret / "corr.json", correspondance(feuilles=[feuille(
        colonnes={k: v for k, v in CANDIDATS.items() if k != "numero"})]))
    code, donnees = verifier(capsys, pret, chemin, "--correspondance", str(corr))
    assert code == 1 and donnees["correspondance_par"] == "ligne"
    assert sorted(c["poste"] for c in constats(donnees, "trame_modifiee")) == sorted(POSTES)
    verifie_constat(donnees, "trame_modifiee", "bloquant", "1.1",
                    trame("1.1", 3, "Désignation des ouvrages", "Installation de chantier"))
    verifie_constat(donnees, "trame_modifiee", "bloquant", "2.1.1",
                    trame("2.1.1", 5, "2.1 Distribution", "Câble U1000 R2V 3G2,5 sous fourreau"))


def test_sans_colonne_numero_la_copie_est_lue_par_ligne(pret: Path, capsys):
    """Bordereau sans colonne numéro (identifiants `L<ligne>`) : correspondance
    par ligne, la copie fidèle passe."""
    lignes = [["Désignation", "Unité", "Quantité", "Prix unitaire HT", "Montant HT"],
              ["Câble U1000 R2V 3G2,5 sous fourreau", "ml", 10, None, "=C2*D2"],
              ["Prise de courant 16 A", "u", 5, None, "=C3*D3"],
              [None, "Total HT", None, None, "=SUM(E2:E3)"]]
    colonnes = {"designation": "A", "unite": "B", "quantite": "C", "prix_unitaire": "D",
                "montant": "E"}
    relevé(capsys, pret, lignes, entete=1, colonnes=colonnes, nom="DPGF sans numero.xlsx")
    ecrire_fichiers_de_l_agent(pret, {"version": 1, "choix": [
        choix("L2", [provision(1.0, "Câble selon devis du fournisseur.")]),
        choix("L3", [provision(2.0, "Prise selon devis du fournisseur.")])]})
    code, _ = classeur_json(capsys, pret)
    assert code == 0
    chemin = copie_remplie(pret, bordereau="dce/DPGF sans numero.xlsx", colonne_pu="D")
    code, donnees = verifier(capsys, pret, chemin)
    assert code == 0, donnees
    assert donnees["correspondance_par"] == "ligne"
    assert donnees["lignes_verifiees"] == 2
    assert (donnees["total_copie_ht"], donnees["total_chiffrage_ht"]) == (20.0, 20.0)
    assert codes(donnees) == ["valeurs_non_calculees"]


def test_trame_modifiee_bloque(copie: Path, pret: Path, capsys):
    """Désignation changée sur la ligne d'un poste : bloquant, avec le texte de
    la copie et celui du chiffrage ; casse, accents et espaces ne comptent pas
    (sabotage : comparer les textes bruts)."""
    modifier(copie, B7="Prise de courant 16 A (modifiée)")
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    verifie_constat(donnees, "trame_modifiee", "bloquant", "2.1.3", TRAME_2_1_3)
    modifier(copie, B7="  PRISE   DE COURANT 16 a ")
    code, donnees = verifier(capsys, pret, copie)
    assert code == 0 and codes(donnees) == ["valeurs_non_calculees"]


def test_ligne_absente_bloque(copie: Path, pret: Path, capsys):
    """Le contenu de la ligne d'un poste a disparu : le poste n'est retrouvé par
    son numéro nulle part ; un seul bloquant, `erreur` au singulier."""
    vider_ligne(copie, LIGNE["2.3.1"])
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    verifie_constat(donnees, "ligne_absente", "bloquant", "2.3.1", LIGNE_ABSENTE)
    assert bloquants(donnees) == [("ligne_absente", "2.3.1")]
    assert donnees["erreur"] == ecarts(1)


def test_onglet_absent_bloque(copie: Path, pret: Path, capsys):
    """L'onglet de la correspondance a disparu de la copie : bloquant sans
    poste ; une correspondance donnée pour la copie (`--correspondance`)
    retrouve l'onglet renommé : aucun écart."""
    renommer_onglet(copie, ONGLET, "DPGF (rempli)")
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    sans_poste(donnees, "onglet_absent", "bloquant", ONGLET_ABSENT)
    corr = ecrire_json(pret / "corr.json", correspondance(
        feuilles=[feuille(onglet="DPGF (rempli)")]))
    code, donnees = verifier(capsys, pret, copie, "--correspondance", str(corr))
    assert code == 0, donnees
    assert codes(donnees) == ["valeurs_non_calculees"]


def test_correspondance_fournie_pour_une_mise_en_page_differente(copie: Path, pret: Path,
                                                                   capsys):
    """Une colonne insérée dans la copie : la correspondance de postes.json ne
    suffit plus, `--correspondance` désigne les colonnes décalées → par numéro,
    aucun écart."""
    inserer_colonne(copie)
    corr = ecrire_json(pret / "corr.json", correspondance(feuilles=[feuille(colonnes={
        "numero": "A", "designation": "C", "unite": "D", "quantite": "E", "prix_unitaire": "F",
        "montant": "G", "prix_impose": "H"})]))
    code, donnees = verifier(capsys, pret, copie, "--correspondance", str(corr))
    assert code == 0, donnees
    assert donnees["correspondance_par"] == "numero"
    assert donnees["lignes_verifiees"] == 9
    assert codes(donnees) == ["valeurs_non_calculees"]


def test_correspondance_fournie_invalide_est_refusee(copie: Path, pret: Path, capsys):
    """Correspondance de la copie illisible ou visant un onglet absent : le
    message repris du relevé, rien d'écrit."""
    (pret / "corr.json").write_text("{pas du json", encoding="utf-8")
    refuser(capsys, pret, copie, "--correspondance", str(pret / "corr.json"),
            fragment="Correspondance illisible : ")
    corr = ecrire_json(pret / "corr.json", correspondance(feuilles=[feuille(onglet="DQE")]))
    refuser(capsys, pret, copie, "--correspondance", str(corr),
            erreur="Onglet introuvable : DQE (onglets : DPGF).")


# ---------------------------------------------------------------------------
# Totaux
# ---------------------------------------------------------------------------

def test_total_different_bloque(copie: Path, pret: Path, capsys):
    """Prix dans la tolérance mais total des lignes différent (4,9049 × 120 =
    588,59) : `total_different` seul, avec les deux totaux ; sabotage : comparer
    le total affiché (nul ici) ou le total du chiffrage à lui-même."""
    modifier(copie, E5=4.9049)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    sans_poste(donnees, "total_different", "bloquant", TOTAL_DIFFERENT)
    assert (donnees["total_copie_ht"], donnees["total_chiffrage_ht"]) == (4581.03, TOTAL)
    assert codes(donnees, "alerte") == ["valeurs_non_calculees"]
    assert donnees["erreur"] == ecarts(1)


def test_total_affiche_faux_bloque(copie: Path, pret: Path, capsys):
    """Condition 6 : total affiché enregistré (valeur mise en cache) différent de
    la somme des lignes : `total_affiche_faux` seul, le total affiché rendu en
    JSON, plus d'alerte de valeurs non calculées. Sabotage : ne pas lire la
    valeur enregistrée du total."""
    enregistrer_dans_un_tableur(copie, {**CALCULEES, "F17": 4580.0})
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    sans_poste(donnees, "total_affiche_faux", "bloquant", TOTAL_AFFICHE_FAUX)
    assert donnees["constats"] == [{"niveau": "bloquant", "code": "total_affiche_faux",
                                    "poste": None, "message": TOTAL_AFFICHE_FAUX}]
    assert donnees["total_affiche_ht"] == 4580.0


# ---------------------------------------------------------------------------
# Alertes : prix hors poste, copie hors du dossier de remise
# ---------------------------------------------------------------------------

def test_prix_hors_poste_est_une_alerte(copie: Path, pret: Path, capsys):
    """Un prix écrit sur une ligne de titre (chapitre) : alerte, sans blocage,
    après l'alerte des valeurs non calculées (ordre du tableau)."""
    modifier(copie, E4=100)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 0, donnees
    constat_unique(donnees, "prix_hors_poste", "alerte", PRIX_HORS_POSTE)
    assert codes(donnees) == ["valeurs_non_calculees", "prix_hors_poste"]



def test_texte_de_la_trame_dans_la_colonne_prix_n_est_pas_un_prix(copie: Path, pret: Path,
                                                                  capsys):
    """« EN EUROS » écrit par l'acheteur sous l'en-tête, dans la colonne du prix
    (constaté sur une vraie DPGF) : ce n'est pas un prix hors poste."""
    modifier(copie, E4="EN EUROS")
    code, donnees = verifier(capsys, pret, copie)
    assert code == 0, donnees
    assert "prix_hors_poste" not in codes(donnees)

def test_hors_dossier_de_remise_est_une_alerte(pret: Path, capsys):
    """Condition 5 : copie fidèle mais posée directement sous reponse/, hors du
    dossier de remise du lot : alerte qui nomme ce dossier, code 0 ; le chemin
    rendu est relatif au dossier de réponse."""
    chemin = copie_remplie(pret, sous=pret / "reponse")
    code, donnees = verifier(capsys, pret, chemin)
    assert code == 0, donnees
    sans_poste(donnees, "hors_remise", "alerte", HORS_REMISE)
    assert codes(donnees) == ["valeurs_non_calculees", "hors_remise"]
    assert donnees["fichier"] == f"reponse/{NOM_COPIE}"


# ---------------------------------------------------------------------------
# Postes pour mémoire, BPU
# ---------------------------------------------------------------------------

def test_poste_pour_memoire_non_controle_sauf_la_trame(copie: Path, pret: Path, capsys):
    """Un prix écrit sur la ligne pour mémoire n'est pas un écart (il n'entre pas
    dans le total des lignes) ; sa désignation modifiée, si."""
    modifier(copie, E11=999)
    code, donnees = verifier(capsys, pret, copie)
    assert code == 0 and codes(donnees) == ["valeurs_non_calculees"]
    assert (donnees["lignes_verifiees"], donnees["total_copie_ht"]) == (9, TOTAL)
    modifier(copie, B11="Sonnerie de porte")
    code, donnees = verifier(capsys, pret, copie)
    assert code == 1
    verifie_constat(donnees, "trame_modifiee", "bloquant", MEMOIRE,
                    trame(MEMOIRE, 11, "Sonnerie de porte",
                          "Sonnerie de porte (fournie par le lot 01)"))


def test_bpu_sans_quantite_ni_controle_de_total(pret: Path, capsys):
    """Un BPU : ni contrôle de total ni de quantité ; sans formule, la copie
    fidèle n'a aucun écart. Sabotage : sommer les prix unitaires d'un BPU."""
    lignes = [["N°", "Désignation", "Unité", "Prix unitaire HT"],
              ["1.1", "Câble", "ml", None], ["1.2", "Prise", "u", None]]
    colonnes = {"numero": "A", "designation": "B", "unite": "C", "prix_unitaire": "D"}
    relevé(capsys, pret, lignes, entete=1, type_="BPU", colonnes=colonnes, nom="BPU.xlsx")
    ecrire_fichiers_de_l_agent(pret, {"version": 1, "choix": [
        choix("1.1", [provision(5.0, "Câble selon devis du fournisseur.")]),
        choix("1.2", [provision(12.0, "Prise selon devis du fournisseur.")])]})
    code, resultat = classeur_json(capsys, pret)
    assert code == 0 and resultat["total_ht"] is None
    chemin = copie_remplie(pret, bordereau="dce/BPU.xlsx", colonne_pu="D", nom="BPU.xlsx")
    code, donnees = verifier(capsys, pret, chemin)
    assert code == 0, donnees
    assert donnees == {"ok": True, "fichier": f"{CHEMIN_REMISE}/BPU.xlsx",
                       "correspondance_par": "numero", "lignes_verifiees": 2,
                       "total_copie_ht": None, "total_affiche_ht": None,
                       "total_chiffrage_ht": None, "constats": []}
    code, sortie, erreurs = appeler(capsys, pret, chemin, en_json=False)
    assert code == 0 and "Aucun écart avec le chiffrage." in sortie.splitlines()


# ---------------------------------------------------------------------------
# Condition 7 : verifier n'écrit rien
# ---------------------------------------------------------------------------

def test_verifier_n_ecrit_rien(copie: Path, pret: Path, capsys):
    """Condition 7 : la copie garde la même empreinte sha256 avant et après,
    comme tout l'espace (bordereau de dce/, base des prix, fiche, fichiers du
    lot, controles.json, classeur), que la commande refuse, bloque ou passe.
    Sabotage : réécrire controles.json, ou « réparer » la copie."""
    racine = espace_de(pret)
    modifier(copie, E14=0)
    avant = empreintes_dossier(racine)
    refuser(capsys, pret, pret / CHEMIN_BORDEREAU, erreur=PIECE_DCE)
    code, _ = verifier(capsys, pret, copie)                       # bloquant
    assert code == 1
    assert empreintes_dossier(racine) == avant
    modifier(copie, E14=1850)
    empreinte_copie = empreinte(copie)
    avant = empreintes_dossier(racine)
    code, _ = verifier(capsys, pret, copie)                       # alerte seule
    assert code == 0
    assert empreintes_dossier(racine) == avant
    assert empreinte(copie) == empreinte_copie == avant[f"DCEs/reponse/{CHEMIN_COPIE}"]
