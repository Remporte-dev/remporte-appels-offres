"""Tests de `remporte chiffrage preparer` : relevé des postes d'un bordereau.

Le bordereau est fabriqué par openpyxl (données fictives) et déposé sous `dce/`
d'un dossier de réponse dont les lots sont triés et choisis par les commandes
`lots` (jamais écrits à la main). Chaque refus vérifie le code 1, le message
exact et qu'aucun fichier n'est écrit ; le bordereau de l'acheteur garde la
même empreinte sha256 avant et après chaque appel.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path

import pytest
from conftest import chemin_fixture, fabriquer_docx
from test_livraison_lot import (choisir_lots, empreinte, empreintes_dossier,
                                enregistrer_tri, tri_alloti, tri_unique)

from remporte.cli import main

# ---------------------------------------------------------------------------
# Bordereau de test (onglet « DPGF », 7 colonnes A à G)
# ---------------------------------------------------------------------------

ONGLET = "DPGF"
NOM_BORDEREAU = "DPGF lot 02.xlsx"
CHEMIN_BORDEREAU = f"dce/{NOM_BORDEREAU}"     # nommé par son chemin relatif au dossier
CHEMIN_POSTES = "chiffrage/lot-02/postes.json"

ENTETE = ["N°", "Désignation des ouvrages", "Unité", "Quantité",
          "Prix unitaire HT", "Montant HT", "Prix imposé HT"]

# Colonne A : numéro ; B : désignation ; C : unité ; D : quantité ;
# E : prix unitaire ; F : montant (formule sans valeur enregistrée) ; G : prix imposé.
LIGNES_BORDEREAU = [
    ["Bordereau de prix — Lot 02 (fictif)", None, None, None, None, None, None],  # 1 titre
    ENTETE,                                                                     # 2 en-tête
    ["1.1", "Installation de chantier", "u", 1, None, "=D3*E3", None],          # 3 poste
    ["2.1", "2.1 Distribution", None, None, None, None, None],                  # 4 chapitre
    ["2.1.1", "Câble U1000 R2V 3G2,5 sous fourreau", "ml", 120, None, "=D5*E5",
     None],                                                                     # 5 poste en ml
    ["2.1.2", "Boîte de dérivation étanche", "u", 12, None, "=D6*E6", 42.5],  # 6 prix imposé
    ["2.1.3", "Prise de courant 16 A", "u", 40, None, "=D7*E7", None],          # 7 double, 1re
    [None, "Sous-total 2.1", None, None, None, "=SUM(F5:F7)", None],            # 8 total
    [None] * 7,                                                                 # 9 ligne vide
    ["2.2", "2.2   Éclairage", None, None, None, None, None],                  # 10 chapitre
    ["2.2.1", "Luminaire LED 20 W ", "u", 8, '=IF(F11="","",F11/D11)', None,
     None],                                                                     # 11 formule
    ["2.2.2", "Sonnerie de porte (fournie par le lot 01)", "u", "PM", None, None,
     None],                                                                     # 12 mémoire
    ["2.2.3", None, "u", 5, None, None, None],                                  # 13 sans désign.
    ["2.3", "2.3 Appareillage", None, None, None, None, None],                  # 14 chapitre
    ["2.1.3", "Interrupteur va-et-vient étanche", "u", 6, None, "=D15*E15",
     None],                                                                     # 15 double, 2e
    [None, "Tableau électrique général", "u", None, None, None, None],       # 16 sans n°
    ["2.3.3", "Réglage et essais", "Ens. pl.", 1, None, None, None],           # 17 unité inconnue
    ["2.3.4", "Armoire de commande", "u", 1, 1250, "=D18*E18", None],           # 18 PU rempli
    ["2.3.5", "Réglage des protections (déplacement)", None, 1, None, "=D19*E19",
     None],                                                                     # 19 sans unité
    [None, "Total HT", None, None, None, "=SUM(F5:F19)", None],                 # 20 total
]

CANDIDATS = {"prix_unitaire": "E", "montant": "F", "prix_impose": "G",
             "numero": "A", "designation": "B", "unite": "C", "quantite": "D"}
ENTETES = dict(zip("ABCDEFG", ENTETE))

MESSAGE_APERCU = ("Proposez la correspondance du bordereau (onglet, ligne d'en-tête, "
                  "colonnes), puis relancez avec --correspondance.")
ALERTE_DOUBLE = "Numéro de poste en double : 2.1.3 (lignes 7, 15)."
ALERTE_PU_REMPLI = ("Ligne 18 : la cellule du prix unitaire est déjà remplie dans la "
                    "pièce de l'acheteur (« 1250 »).")


# ---------------------------------------------------------------------------
# Aides : correspondance, classeur, appels
# ---------------------------------------------------------------------------

def feuille(*, onglet: str = ONGLET, ligne_entete: int = 2, derniere_ligne: int | None = None,
            colonnes: dict | None = None, **complements) -> dict:
    """Feuille de correspondance conforme au bordereau de test."""
    resultat = {"onglet": onglet, "ligne_entete": ligne_entete, "derniere_ligne": derniere_ligne,
                "colonnes": dict(colonnes or CANDIDATS)}
    resultat.update(complements)
    return resultat


def correspondance(*, type_: str = "DPGF", feuilles: list | None = None, **complements) -> dict:
    """Correspondance conforme du bordereau de test."""
    donnees = {"type": type_, "feuilles": feuilles if feuilles is not None else [feuille()]}
    donnees.update(complements)
    return donnees


def ecrire_json(chemin: Path, donnees) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    return chemin


def fabriquer_classeur(chemin: Path, onglets: dict[str, list[list]]) -> Path:
    """Classeur .xlsx : un onglet par nom, les lignes telles quelles (None =
    cellule vide, une chaîne « =… » une formule sans valeur enregistrée)."""
    from openpyxl import Workbook

    classeur = Workbook()
    for rang, (nom, lignes) in enumerate(onglets.items()):
        onglet = classeur.active if rang == 0 else classeur.create_sheet()
        onglet.title = nom
        for ligne in lignes:
            onglet.append(list(ligne))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    classeur.save(chemin)
    return chemin


def deposer_bordereau(dossier: Path, lignes: list | None = None,
                      nom: str = NOM_BORDEREAU) -> Path:
    """Bordereau de test déposé sous dce/ du dossier de réponse."""
    return fabriquer_classeur(dossier / "dce" / nom, {ONGLET: lignes or LIGNES_BORDEREAU})


def lire_postes(dossier: Path) -> dict:
    """postes.json du lot 02, en contrôlant sa forme (UTF-8, indentation 2, saut final)."""
    chemin = dossier / CHEMIN_POSTES
    texte = chemin.read_text(encoding="utf-8")
    donnees = json.loads(texte)
    assert texte == json.dumps(donnees, ensure_ascii=False, indent=2) + "\n"
    return donnees


def poste(id_: str, ligne: int, designation: str, *, numero: str | None = "__id__",
          chapitre: str | None = None, unite: str | None = None,
          unite_normalisee: str | None = None, quantite=None, pour_memoire: bool = False,
          prix_impose=None, forfaitaire: bool = False) -> dict:
    """Poste tel que `postes.json` doit le rendre (onglet DPGF) ; le numéro vaut
    l'identifiant par défaut."""
    return {"id": id_, "numero": id_ if numero == "__id__" else numero, "onglet": ONGLET,
            "ligne": ligne, "chapitre": chapitre, "designation": designation, "unite": unite,
            "unite_normalisee": unite_normalisee, "quantite": quantite,
            "pour_memoire": pour_memoire, "prix_impose": prix_impose,
            "forfaitaire": forfaitaire}


def preparer(capsys, dossier: Path, *options: str, bordereau: Path | None = None,
             lot: str | None = "02") -> tuple[int, dict]:
    """Appelle `chiffrage preparer --json` et rend (code, objet JSON de stdout)."""
    argv = ["chiffrage", "preparer"]
    if lot is not None:
        argv += ["--lot", lot]
    if bordereau is not None:
        argv += ["--bordereau", str(bordereau)]
    argv += ["--dossier", str(dossier), "--json", *options]
    code = main(argv)
    brut = capsys.readouterr()
    assert brut.err == "", brut.err
    return code, json.loads(brut.out)


def refuser(capsys, dossier: Path, *options: str, erreur: str | None = None,
            fragment: str | None = None, en_json: bool = True,
            bordereau: Path | None = None, lot: str | None = "02") -> str:
    """Refus attendu : code 1, rien d'écrit ; en JSON `{"ok": false, "erreur": …}`
    sur stdout, sinon « Erreur : … » sur stderr, jamais de trace Python. Rend le
    message."""
    avant = empreintes_dossier(dossier)
    chiffrage_avant = (dossier / "chiffrage").exists()
    argv = ["chiffrage", "preparer"]
    if lot is not None:
        argv += ["--lot", lot]
    if bordereau is not None:
        argv += ["--bordereau", str(bordereau)]
    argv += ["--dossier", str(dossier), *options]
    if en_json:
        argv.append("--json")
    code = main(argv)
    brut = capsys.readouterr()
    assert code == 1, f"code {code}, attendu 1"
    assert "Traceback" not in brut.out + brut.err
    if en_json:
        donnees = json.loads(brut.out)
        assert set(donnees) == {"ok", "erreur"}, donnees
        assert donnees["ok"] is False
        assert brut.err == ""
        message = donnees["erreur"]
    else:
        assert brut.out == "", brut.out
        assert brut.err.startswith("Erreur : "), brut.err
        message = brut.err[len("Erreur : "):].rstrip("\n")
    if erreur is not None:
        assert message == erreur, message
    if fragment is not None:
        assert fragment in message, message
    assert (dossier / "chiffrage").exists() == chiffrage_avant
    assert empreintes_dossier(dossier) == avant
    return message


def creer_dossier(tmp_path: Path) -> Path:
    """Espace de travail et dossier de réponse initialisé (un RC), sans tri."""
    racine = tmp_path / "Espace"
    assert main(["espace", str(racine)]) == 0
    source = tmp_path / "DCE"
    source.mkdir()
    fabriquer_docx(source / "1-RC.docx")
    dossier = racine / "DCEs" / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier)]) == 0
    return dossier


def absent(dossier: Path) -> Path:
    """Chemin d'un bordereau qui n'existe pas : un refus qui précède sa lecture
    ne doit pas en dépendre."""
    return dossier / "dce" / "absent.xlsx"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def reponse(tmp_path: Path, monkeypatch, capsys) -> Path:
    """Dossier de réponse (dans un espace de travail), lots 02 et 05 triés dont
    le seul 02 est retenu ; répertoire courant hors du dossier."""
    dossier = creer_dossier(tmp_path)
    enregistrer_tri(dossier, tri_alloti())
    choisir_lots(dossier, "02")
    capsys.readouterr()
    monkeypatch.chdir(tmp_path)
    return dossier


@pytest.fixture()
def bordereau(reponse: Path) -> Path:
    return deposer_bordereau(reponse)


# ---------------------------------------------------------------------------
# Prérequis : dossier de réponse, lot
# ---------------------------------------------------------------------------

def test_hors_dossier_de_reponse_rend_le_code_2(tmp_path: Path, monkeypatch, capsys):
    """Sans dossier de réponse : code 2 et le message existant, avant tout autre
    contrôle (même sans --lot), en texte comme en JSON ; rien n'est créé."""
    monkeypatch.chdir(tmp_path)
    cible = tmp_path / "ailleurs"
    message = (f"pas de dossier de réponse (.remporte/etat.json) dans {cible} "
               "ni au-dessus. Lancez `remporte init <DCE>` d'abord.")
    for argv in (["chiffrage", "preparer", "--lot", "02", "--bordereau", "x.xlsx",
                  "--dossier", str(cible)],
                 ["chiffrage", "preparer", "--dossier", str(cible), "--json"],
                 ["chiffrage", "preparer", "--dossier", str(cible)]):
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
    assert list(tmp_path.iterdir()) == []  # rien créé


def test_lot_absent_est_exige_avec_la_liste_des_lots_retenus(reponse: Path, capsys):
    choisir_lots(reponse, "02,05")
    capsys.readouterr()
    refuser(capsys, reponse, bordereau=absent(reponse), lot=None,
            erreur="Indiquez le lot avec --lot (lots retenus : 02, 05).")


def test_lot_absent_avec_un_seul_lot_retenu_le_nomme(reponse: Path, capsys):
    refuser(capsys, reponse, bordereau=absent(reponse), lot=None,
            erreur="Indiquez le lot avec --lot (lots retenus : 02).")


def test_lot_absent_sans_tri_mentionne_aucune_liste(tmp_path: Path, monkeypatch, capsys):
    """Sans tri lisible, la parenthèse est omise."""
    dossier = creer_dossier(tmp_path)
    capsys.readouterr()
    refuser(capsys, dossier, bordereau=absent(dossier), lot=None,
            erreur="Indiquez le lot avec --lot.")


@pytest.mark.parametrize("lot", ["05", "9"], ids=["du tri non retenu", "hors du tri"])
def test_lot_non_retenu_est_refuse(reponse: Path, capsys, lot: str):
    """05 est dans le tri mais n'a pas été choisi, 9 n'existe pas : même refus."""
    refuser(capsys, reponse, bordereau=absent(reponse), lot=lot,
            erreur=f"Le lot {lot} n'a pas été retenu.")


@pytest.mark.parametrize("avec_tri", [True, False], ids=["tri sans choix", "aucun tri"])
def test_sans_choix_de_lots_renvoie_a_lots_choisir(tmp_path: Path, capsys, avec_tri: bool):
    dossier = creer_dossier(tmp_path)
    if avec_tri:
        enregistrer_tri(dossier, tri_alloti())
    capsys.readouterr()
    refuser(capsys, dossier, bordereau=absent(dossier),
            erreur="Choisissez d'abord les lots auxquels vous souhaitez répondre "
                   "(`remporte lots choisir`).")


def test_tri_modifie_a_la_main_est_refuse_avec_son_message(reponse: Path, capsys):
    """Un choix écrit à la main dans le tri : le message de `lots.lire`, code 1."""
    chemin = reponse / "memoire" / "lots.json"
    tri = json.loads(chemin.read_text(encoding="utf-8"))
    tri["choix"]["retenus"] = ["05"]
    chemin.write_text(json.dumps(tri, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    refuser(capsys, reponse, bordereau=absent(reponse), en_json=False,
            fragment="Le tri des lots a changé depuis son enregistrement")


def test_marche_non_alloti_releve_le_lot_unique(reponse: Path, bordereau: Path, capsys):
    enregistrer_tri(reponse, tri_unique())
    choisir_lots(reponse, "unique")
    capsys.readouterr()
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr),
                             bordereau=bordereau, lot="unique")
    assert code == 0, donnees
    assert donnees["fichier"] == "chiffrage/lot-unique/postes.json"
    assert (reponse / "chiffrage" / "lot-unique" / "postes.json").is_file()
    assert not (reponse / "chiffrage" / "lot-02").exists()


@pytest.mark.parametrize("nature", ["fichier", "lien symbolique"])
def test_dossier_de_chiffrage_inaccessible(reponse: Path, bordereau: Path, tmp_path: Path,
                                            capsys, nature: str):
    """`chiffrage/` existe mais n'est pas un dossier, ou `chiffrage/lot-02/` est
    un lien symbolique : refus, rien écrit (ni dans la cible du lien)."""
    chiffrage = reponse / "chiffrage"
    if nature == "fichier":
        chiffrage.write_text("pas un dossier", encoding="utf-8")
    else:
        chiffrage.mkdir()
        ailleurs = tmp_path / "ailleurs"
        ailleurs.mkdir()
        (ailleurs / "postes.json").write_text("piégé", encoding="utf-8")
        (chiffrage / "lot-02").symlink_to(ailleurs)
    corr = ecrire_json(reponse / "corr.json", correspondance())
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            erreur="Le dossier de chiffrage du lot 02 est inaccessible.")
    if nature == "lien symbolique":
        assert (tmp_path / "ailleurs" / "postes.json").read_text(encoding="utf-8") == "piégé"


# ---------------------------------------------------------------------------
# Le bordereau
# ---------------------------------------------------------------------------

def test_bordereau_introuvable(reponse: Path, capsys):
    chemin = absent(reponse)
    refuser(capsys, reponse, bordereau=chemin, erreur=f"Fichier introuvable : {chemin}.")


@pytest.mark.parametrize("emplacement", ["ailleurs", "hors de dce et reponse"])
def test_bordereau_hors_du_dossier_de_reponse(reponse: Path, tmp_path: Path, capsys,
                                               emplacement: str):
    """Hors du dossier, ou dans le dossier mais hors de dce/ et reponse/ : refus."""
    if emplacement == "ailleurs":
        chemin = deposer_bordereau(tmp_path, nom="b.xlsx")
    else:
        chemin = deposer_bordereau(reponse / "memoire", nom="b.xlsx")
    refuser(capsys, reponse, bordereau=chemin,
            erreur="Le bordereau doit être une pièce du dossier de réponse (dce/ ou reponse/).")


def test_bordereau_xls_demande_la_conversion(reponse: Path, capsys, monkeypatch):
    monkeypatch.setattr("remporte.conversion._trouver_soffice", lambda: "/usr/bin/soffice")
    ancien = reponse / "dce" / "DPGF lot 02.xls"
    shutil.copy(chemin_fixture("dpgf-exemple.xls"), ancien)
    message = refuser(capsys, reponse, bordereau=ancien)
    assert message.startswith("Convertissez d'abord le bordereau : `remporte convertir \"")
    assert message.endswith("\" --lot 02`, puis relevez les postes dans la copie .xlsx.")
    assert "DPGF lot 02.xls" in message


@pytest.mark.parametrize("extension", [".csv", ".ods"])
def test_format_non_pris_en_charge(reponse: Path, capsys, extension: str):
    chemin = reponse / "dce" / f"bordereau{extension}"
    chemin.write_bytes(b"contenu fictif")
    refuser(capsys, reponse, bordereau=chemin,
            erreur=f"Format non pris en charge pour un bordereau : {extension} "
                   "(attendu : .xlsx).")


def test_bordereau_xlsm_accepte(reponse: Path, bordereau: Path, capsys):
    classeur = bordereau.with_suffix(".xlsm")
    shutil.copy(bordereau, classeur)
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=classeur)
    assert code == 0, donnees
    assert donnees["releve"] is True
    assert donnees["bordereau"] == "dce/DPGF lot 02.xlsm"
    assert donnees["postes"] == 11


def test_bordereau_trop_grand(reponse: Path, capsys):
    """Une cellule tout en bas de l'onglet déclare 1 048 576 lignes × 7 colonnes :
    plus de 2 000 000 de cellules, refus, rien écrit."""
    from openpyxl import load_workbook

    chemin = deposer_bordereau(reponse, nom="trop-grand.xlsx")
    classeur = load_workbook(chemin)
    classeur[ONGLET].cell(row=1048576, column=7, value=1)
    classeur.save(chemin)
    corr = ecrire_json(reponse / "corr.json", correspondance())
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=chemin,
            erreur="Bordereau trop grand (plus de 2 000 000 de cellules).")


def test_chemin_relatif_au_repertoire_courant(reponse: Path, bordereau: Path,
                                               monkeypatch, capsys):
    """`--dossier` absent : le dossier est trouvé en remontant depuis le
    répertoire courant, et le bordereau se donne par un chemin relatif."""
    monkeypatch.chdir(reponse)
    argv = ["chiffrage", "preparer", "--lot", "02", "--bordereau", CHEMIN_BORDEREAU, "--json"]
    code = main(argv)
    brut = capsys.readouterr()
    assert code == 0, brut.out + brut.err
    donnees = json.loads(brut.out)
    assert donnees["releve"] is False
    assert donnees["bordereau"] == CHEMIN_BORDEREAU


# ---------------------------------------------------------------------------
# Sans correspondance : l'aperçu
# ---------------------------------------------------------------------------

def test_apercu_sans_correspondance_json(reponse: Path, bordereau: Path, capsys):
    """Ni --correspondance ni postes.json : rien n'est écrit (code 0), l'aperçu
    rend le message, l'en-tête probable et les colonnes candidates exactes."""
    avant = empreintes_dossier(reponse)
    code, donnees = preparer(capsys, reponse, bordereau=bordereau)
    assert code == 0, donnees
    assert set(donnees) == {"ok", "releve", "bordereau", "message", "feuilles"}
    assert donnees["ok"] is True
    assert donnees["releve"] is False
    assert donnees["bordereau"] == CHEMIN_BORDEREAU
    assert donnees["message"] == MESSAGE_APERCU
    assert len(donnees["feuilles"]) == 1
    onglet = donnees["feuilles"][0]
    assert onglet["onglet"] == ONGLET
    assert onglet["lignes"] == 20
    assert onglet["colonnes"] == 7
    assert onglet["ligne_entete_probable"] == 2
    assert list(onglet["colonnes_candidates"]) == list(CANDIDATS)  # dans l'ordre de la spec
    assert onglet["colonnes_candidates"] == CANDIDATS
    assert onglet["entetes"] == ENTETES
    apercu = onglet["apercu"]
    # 15 premières lignes non vides : la ligne 9, vide, est absente
    assert [ligne["ligne"] for ligne in apercu] == [
        1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 16]
    assert apercu[0] == {"ligne": 1, "cellules": {"A": "Bordereau de prix — Lot 02 (fictif)"}}
    assert [ligne["cellules"] for ligne in apercu if ligne["ligne"] == 16] == [
        {"B": "Tableau électrique général", "C": "u"}]
    assert not (reponse / "chiffrage").exists()  # sabotage : créer chiffrage/lot-02/
    assert empreintes_dossier(reponse) == avant


def test_apercu_sans_correspondance_texte(reponse: Path, bordereau: Path, capsys):
    code = main(["chiffrage", "preparer", "--lot", "02", "--bordereau", str(bordereau),
                 "--dossier", str(reponse)])
    brut = capsys.readouterr()
    assert code == 0, brut.out + brut.err
    assert brut.err == ""
    assert "Traceback" not in brut.out
    lignes = brut.out.splitlines()
    assert lignes[-1] == MESSAGE_APERCU
    assert f"{ONGLET} — 20 lignes, 7 colonnes" in lignes
    assert "En-tête probable : 2" in lignes
    assert any(ligne.startswith("Colonnes candidates : ") for ligne in lignes)
    assert not (reponse / "chiffrage").exists()


def test_apercu_quand_postes_json_vise_un_autre_bordereau(reponse: Path, bordereau: Path,
                                                          capsys):
    """Un postes.json qui vise un autre bordereau (autre chemin relatif) ne sert
    pas de correspondance : aperçu, et postes.json inchangé."""
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, _ = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0
    postes_avant = empreinte(reponse / CHEMIN_POSTES)
    autre = deposer_bordereau(reponse, nom="DPGF lot 02 (2).xlsx")
    code, donnees = preparer(capsys, reponse, bordereau=autre)
    assert code == 0, donnees
    assert donnees["releve"] is False
    assert donnees["bordereau"] == "dce/DPGF lot 02 (2).xlsx"
    assert empreinte(reponse / CHEMIN_POSTES) == postes_avant


# ---------------------------------------------------------------------------
# La correspondance du bordereau
# ---------------------------------------------------------------------------

def test_type_de_bordereau_inconnu(reponse: Path, bordereau: Path, capsys):
    corr = ecrire_json(reponse / "corr.json", correspondance(type_="FOO"))
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            erreur="Type de bordereau inconnu : FOO (attendu : DPGF, DQE, BPU).")
    sans_type = ecrire_json(reponse / "corr2.json", {"feuilles": [feuille()]})
    message = refuser(capsys, reponse, "--correspondance", str(sans_type), bordereau=bordereau)
    assert message.startswith("Type de bordereau inconnu : ")
    assert message.endswith(" (attendu : DPGF, DQE, BPU).")


@pytest.mark.parametrize("contenu", ["{pas du json", "[]", '{"type": "DPGF", "feuilles": []}'],
                         ids=["json cassé", "racine liste", "feuilles vides"])
def test_correspondance_illisible(reponse: Path, bordereau: Path, capsys, contenu: str):
    corr = reponse / "corr.json"
    corr.write_text(contenu, encoding="utf-8")
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            fragment="Correspondance illisible : ")


def test_onglet_introuvable(reponse: Path, bordereau: Path, capsys):
    corr = ecrire_json(reponse / "corr.json", correspondance(
        feuilles=[feuille(onglet="DQE")]))
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            erreur="Onglet introuvable : DQE (onglets : DPGF).")


def test_colonne_absente_de_l_onglet(reponse: Path, bordereau: Path, capsys):
    corr = ecrire_json(reponse / "corr.json", correspondance(
        feuilles=[feuille(colonnes={**CANDIDATS, "montant": "H"})]))
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            erreur="Colonne H absente de l'onglet DPGF.")


def test_ligne_entete_hors_de_l_onglet(reponse: Path, bordereau: Path, capsys):
    for entete in (0, 99):
        corr = ecrire_json(reponse / "corr.json", correspondance(
            feuilles=[feuille(ligne_entete=entete)]))
        refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
                erreur=f"Ligne d'en-tête {entete} hors de l'onglet DPGF.")


@pytest.mark.parametrize("type_,manque", [("DPGF", "prix_unitaire"), ("DPGF", "designation"),
                                          ("DPGF", "quantite"), ("DQE", "quantite")])
def test_colonne_obligatoire_manquante(reponse: Path, bordereau: Path, capsys,
                                       type_: str, manque: str):
    colonnes = dict(CANDIDATS)
    colonnes.pop(manque)
    corr = ecrire_json(reponse / "corr.json", correspondance(
        type_=type_, feuilles=[feuille(colonnes=colonnes)]))
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            erreur=f"Colonne obligatoire manquante : {manque}.")


def test_colonne_designee_deux_fois(reponse: Path, bordereau: Path, capsys):
    corr = ecrire_json(reponse / "corr.json", correspondance(
        feuilles=[feuille(colonnes={**CANDIDATS, "unite": "B"})]))
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            erreur="La colonne B est désignée deux fois.")


def test_derniere_ligne_invalide_ne_crit_rien(reponse: Path, bordereau: Path, capsys):
    """`derniere_ligne` doit être un entier supérieur à `ligne_entete` : sinon
    refus (message non imposé), rien écrit."""
    for derniere in (1, 2):
        corr = ecrire_json(reponse / "corr.json", correspondance(
            feuilles=[feuille(derniere_ligne=derniere)]))
        refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)


def test_le_premier_refus_est_rendu_dans_l_ordre(reponse: Path, bordereau: Path, capsys):
    """JSON, type, feuilles, onglet, lignes, colonnes, doublons : le premier
    refus de cette liste est rendu."""
    corr = ecrire_json(reponse / "corr.json", {"type": "FOO", "feuilles": [
        feuille(onglet="DQE", colonnes={"designation": "B"})]})
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            erreur="Type de bordereau inconnu : FOO (attendu : DPGF, DQE, BPU).")
    corr = ecrire_json(reponse / "corr.json", correspondance(
        feuilles=[feuille(onglet="DQE", colonnes={"designation": "B"})]))
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            erreur="Onglet introuvable : DQE (onglets : DPGF).")


def test_cles_inconnues_de_la_correspondance_sont_ignorees(reponse: Path, bordereau: Path,
                                                            capsys):
    donnees = correspondance(commentaire="relève faite par l'agent")
    donnees["feuilles"][0]["note"] = 3
    corr = ecrire_json(reponse / "corr.json", donnees)
    code, resultat = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0, resultat
    assert resultat["releve"] is True
    postes = lire_postes(reponse)
    assert postes["correspondance"]["type"] == "DPGF"
    assert postes["correspondance"]["feuilles"][0]["colonnes"] == CANDIDATS


def test_derniere_ligne_limite_le_releve(reponse: Path, bordereau: Path, capsys):
    """`derniere_ligne` = 7 : les lignes 8 à 20 ne sont pas classées."""
    corr = ecrire_json(reponse / "corr.json", correspondance(
        feuilles=[feuille(derniere_ligne=7)]))
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0, donnees
    assert [p["id"] for p in lire_postes(reponse)["postes"]] == ["1.1", "2.1.1", "2.1.2", "2.1.3"]
    assert (donnees["postes"], donnees["chapitres"], donnees["totaux"],
            donnees["ignorees"], donnees["alertes"]) == (4, 1, 0, 0, [])


def test_aucun_poste_releve_refuse_sans_rien_ecrire(reponse: Path, bordereau: Path, capsys):
    """En-tête sur la dernière ligne : aucune ligne à classer, refus, rien écrit."""
    corr = ecrire_json(reponse / "corr.json", correspondance(
        feuilles=[feuille(ligne_entete=20)]))
    refuser(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau,
            erreur="Aucun poste relevé : vérifiez la ligne d'en-tête et les colonnes "
                   "de la correspondance.", en_json=False)


# ---------------------------------------------------------------------------
# Avec correspondance : postes.json
# ---------------------------------------------------------------------------

def test_postes_json_conforme_au_schema(reponse: Path, bordereau: Path, capsys):
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, _ = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0
    postes = lire_postes(reponse)
    assert set(postes) == {"version", "lot", "bordereau", "empreinte", "releve_le",
                           "correspondance", "postes", "chapitres", "totaux", "ignorees"}
    assert postes["version"] == 1
    assert postes["lot"] == "02"
    assert postes["bordereau"] == CHEMIN_BORDEREAU
    assert postes["empreinte"] == hashlib.sha256(bordereau.read_bytes()).hexdigest()
    assert isinstance(postes["releve_le"], str)
    datetime.fromisoformat(postes["releve_le"])  # AAAA-MM-JJTHH:MM:SS
    assert postes["correspondance"] == correspondance()  # recopiée telle quelle
    for nom in ("postes", "chapitres", "totaux", "ignorees"):
        assert isinstance(postes[nom], list), nom
    assert len(postes["postes"]) == 11


def test_titres_dans_chapitres_et_totaux_dans_totaux(reponse: Path, bordereau: Path, capsys):
    """Les titres de chapitre vont dans `chapitres`, les lignes de total dans
    `totaux`, jamais parmi les postes ; la ligne sans désignation est ignorée,
    la ligne vide ne laisse aucune trace."""
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, _ = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0
    postes = lire_postes(reponse)
    assert postes["chapitres"] == [
        {"onglet": ONGLET, "ligne": 4, "libelle": "2.1 Distribution"},
        {"onglet": ONGLET, "ligne": 10, "libelle": "2.2 Éclairage"},
        {"onglet": ONGLET, "ligne": 14, "libelle": "2.3 Appareillage"},
    ]
    assert postes["totaux"] == [
        {"onglet": ONGLET, "ligne": 8, "libelle": "Sous-total 2.1"},
        {"onglet": ONGLET, "ligne": 20, "libelle": "Total HT"},
    ]
    assert postes["ignorees"] == [{"onglet": ONGLET, "ligne": 13, "motif": "sans désignation"}]
    # sabotage : compter le sous-total comme poste ; perdre le chapitre
    assert [p["ligne"] for p in postes["postes"]] == [3, 5, 6, 7, 11, 12, 15, 16, 17, 18, 19]
    assert postes["postes"][0]["chapitre"] is None
    assert all(p["chapitre"] for p in postes["postes"][1:])


def test_postes_releves_unites_quantites_prix_imposes(reponse: Path, bordereau: Path, capsys):
    """Chaque poste relevé : identifiant, unité normalisée (`ml` → `m`), quantité,
    prix imposé, pour mémoire, chapitre attribué ; les textes sont nettoyés, une
    cellule vide donne null."""
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, _ = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0
    postes = lire_postes(reponse)["postes"]
    attendus = [
        poste("1.1", 3, "Installation de chantier", unite="u", unite_normalisee="u", quantite=1),
        poste("2.1.1", 5, "Câble U1000 R2V 3G2,5 sous fourreau", chapitre="2.1 Distribution",
              unite="ml", unite_normalisee="m", quantite=120),
        poste("2.1.2", 6, "Boîte de dérivation étanche", chapitre="2.1 Distribution",
              unite="u", unite_normalisee="u", quantite=12, prix_impose=42.5),
        poste("2.1.3 (ligne 7)", 7, "Prise de courant 16 A", numero="2.1.3",
              chapitre="2.1 Distribution", unite="u", unite_normalisee="u", quantite=40),
        poste("2.2.1", 11, "Luminaire LED 20 W", chapitre="2.2 Éclairage",
              unite="u", unite_normalisee="u", quantite=8),
        poste("2.2.2", 12, "Sonnerie de porte (fournie par le lot 01)", chapitre="2.2 Éclairage",
              unite="u", unite_normalisee="u", pour_memoire=True),
        poste("2.1.3 (ligne 15)", 15, "Interrupteur va-et-vient étanche", numero="2.1.3",
              chapitre="2.3 Appareillage", unite="u", unite_normalisee="u", quantite=6),
        poste("L16", 16, "Tableau électrique général", numero=None, chapitre="2.3 Appareillage",
              unite="u", unite_normalisee="u"),
        poste("2.3.3", 17, "Réglage et essais", chapitre="2.3 Appareillage",
              unite="Ens. pl.", quantite=1),
        poste("2.3.4", 18, "Armoire de commande", chapitre="2.3 Appareillage",
              unite="u", unite_normalisee="u", quantite=1),
        poste("2.3.5", 19, "Réglage des protections (déplacement)", chapitre="2.3 Appareillage",
              quantite=1),
    ]
    # un numéro de cellule vide se rend null (ou chaîne vide) : les deux se valent
    assert [{**p, "numero": p["numero"] or None} for p in postes] == attendus


def test_sortie_json_du_releve(reponse: Path, bordereau: Path, capsys):
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0, donnees
    assert set(donnees) == {"ok", "releve", "fichier", "bordereau", "type", "postes",
                            "pour_memoire", "chapitres", "totaux", "ignorees", "a_quantifier",
                            "unites_inconnues", "prix_imposes", "alertes", "choix_existants"}
    assert donnees["ok"] is True
    assert donnees["releve"] is True
    assert donnees["fichier"] == CHEMIN_POSTES
    assert donnees["bordereau"] == CHEMIN_BORDEREAU
    assert donnees["type"] == "DPGF"
    assert (donnees["postes"], donnees["pour_memoire"], donnees["chapitres"],
            donnees["totaux"], donnees["ignorees"]) == (11, 1, 3, 2, 1)
    assert "L16" in donnees["a_quantifier"]  # quantité vide
    assert sorted((u["poste"], u["unite"]) for u in donnees["unites_inconnues"]) == [
        ("2.3.3", "Ens. pl."), ("2.3.5", None)]
    assert donnees["prix_imposes"] == ["2.1.2"]
    assert sorted(donnees["alertes"]) == sorted([ALERTE_DOUBLE, ALERTE_PU_REMPLI])
    assert donnees["choix_existants"] is False
    assert (reponse / CHEMIN_POSTES).is_file()


def test_sortie_texte_du_releve(reponse: Path, bordereau: Path, capsys):
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code = main(["chiffrage", "preparer", "--lot", "02", "--bordereau", str(bordereau),
                 "--correspondance", str(corr), "--dossier", str(reponse)])
    brut = capsys.readouterr()
    assert code == 0, brut.out + brut.err
    assert brut.err == ""
    assert "Traceback" not in brut.out
    lignes = brut.out.splitlines()
    assert lignes[0] == ("11 postes relevés dans dce/DPGF lot 02.xlsx (DPGF), "
                         "dont 1 pour mémoire.")
    assert lignes[-1] == "Postes : chiffrage/lot-02/postes.json"
    milieu = lignes[1:-1]  # une ligne par liste non vide
    assert len(milieu) == 4, milieu
    assert any("L16" in ligne for ligne in milieu)          # postes sans quantité
    assert any("Ens. pl." in ligne for ligne in milieu)      # unités non reconnues
    assert any("2.1.2" in ligne for ligne in milieu)         # prix imposés
    assert any(ALERTE_DOUBLE in ligne and ALERTE_PU_REMPLI in ligne for ligne in milieu)


def test_numeros_en_double_donne_des_identifiants_par_ligne_et_une_alerte(
        reponse: Path, bordereau: Path, capsys):
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0, donnees
    postes = lire_postes(reponse)["postes"]
    assert [p["id"] for p in postes if p["numero"] == "2.1.3"] == [
        "2.1.3 (ligne 7)", "2.1.3 (ligne 15)"]
    assert "2.1.1" in [p["id"] for p in postes]  # un numéro unique reste tel quel
    assert ALERTE_DOUBLE in donnees["alertes"]


def test_prix_unitaire_deja_rempli_donne_une_alerte(reponse: Path, bordereau: Path, capsys):
    """Le poste dont l'acheteur a déjà rempli le prix unitaire est relevé et
    signalé ; une formule sans valeur enregistrée (ligne 11) vaut cellule vide."""
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0, donnees
    alertes = donnees["alertes"]
    assert [a for a in alertes if "déjà remplie" in a] == [ALERTE_PU_REMPLI]
    assert not any(a.startswith("Ligne 11 :") for a in alertes)
    assert "2.3.4" in [p["id"] for p in lire_postes(reponse)["postes"]]


def test_identifiants_numero_vide_et_nombre_entier(reponse: Path, capsys):
    """Numéro vide → `L<ligne>` ; nombre entier → sans « .0 » ; texte nettoyé."""
    lignes = [ENTETE,
              [5, "Prise A", "u", 1, None, None, None],
              ["  7.1  ", "Prise B", "u", 1, None, None, None],
              [None, "Prise C", "u", 1, None, None, None]]
    chemin = deposer_bordereau(reponse, lignes)
    corr = ecrire_json(reponse / "corr.json", correspondance(feuilles=[feuille(ligne_entete=1)]))
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=chemin)
    assert code == 0, donnees
    postes = lire_postes(reponse)["postes"]
    assert [(p["id"], p["numero"] or None, p["ligne"]) for p in postes] == [
        ("5", "5", 2), ("7.1", "7.1", 3), ("L4", None, 4)]
    assert donnees["alertes"] == []
    assert donnees["a_quantifier"] == []


def test_quantite_negative_ou_illisible(reponse: Path, capsys):
    """Quantité négative → null et alerte « quantité négative » ; quantité
    illisible → null et poste à quantifier."""
    lignes = [ENTETE,
              ["1.1", "Retrait de matériel", "u", -2, None, None, None],
              ["1.2", "Essais", "u", "selon plan", None, None, None]]
    chemin = deposer_bordereau(reponse, lignes)
    corr = ecrire_json(reponse / "corr.json", correspondance(feuilles=[feuille(ligne_entete=1)]))
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=chemin)
    assert code == 0, donnees
    postes = {p["id"]: p for p in lire_postes(reponse)["postes"]}
    assert postes["1.1"]["quantite"] is None
    assert postes["1.2"]["quantite"] is None
    assert any("quantité négative" in a for a in donnees["alertes"])
    assert "1.2" in donnees["a_quantifier"]


def test_bpu_sans_colonne_quantite(reponse: Path, capsys):
    """Un BPU n'a pas de colonne quantité : quantité null sans poste à quantifier."""
    lignes = [["N°", "Désignation", "Unité", "Prix unitaire HT"],
              ["1.1", "Câble", "ml", None],
              ["1.2", "Prise", "u", None]]
    chemin = deposer_bordereau(reponse, lignes)
    colonnes = {"numero": "A", "designation": "B", "unite": "C", "prix_unitaire": "D"}
    corr = ecrire_json(reponse / "corr.json", correspondance(
        type_="BPU", feuilles=[feuille(ligne_entete=1, colonnes=colonnes)]))
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=chemin)
    assert code == 0, donnees
    assert donnees["type"] == "BPU"
    assert (donnees["postes"], donnees["a_quantifier"], donnees["alertes"]) == (2, [], [])
    postes = lire_postes(reponse)["postes"]
    assert [p["quantite"] for p in postes] == [None, None]
    assert [p["unite_normalisee"] for p in postes] == ["m", "u"]


def test_identifiants_avec_plusieurs_feuilles(reponse: Path, capsys):
    """Même numéro à la même ligne de deux onglets : identifiants préfixés par
    l'onglet ; un numéro unique garde son identifiant nu."""
    entete = ["N°", "Désignation", "Unité", "Quantité", "Prix unitaire HT"]
    onglets = {ONGLET: [entete, ["1.1", "Câble", "ml", 120, None], ["2.1", "Prise", "u", 3, None]],
               "DQE": [entete, ["1.1", "Câble", "ml", 80, None]]}
    chemin = fabriquer_classeur(reponse / "dce" / "deux.xlsx", onglets)
    colonnes = {"numero": "A", "designation": "B", "unite": "C", "quantite": "D",
                "prix_unitaire": "E"}
    corr = ecrire_json(reponse / "corr.json", correspondance(feuilles=[
        feuille(onglet=ONGLET, ligne_entete=1, colonnes=colonnes),
        feuille(onglet="DQE", ligne_entete=1, colonnes=colonnes)]))
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=chemin)
    assert code == 0, donnees
    postes = lire_postes(reponse)["postes"]
    assert sorted(p["id"] for p in postes) == ["2.1", "DPGF / 1.1 (ligne 2)", "DQE / 1.1 (ligne 2)"]
    assert {p["id"]: p["onglet"] for p in postes}["DPGF / 1.1 (ligne 2)"] == ONGLET
    assert any("en double" in a and "1.1" in a for a in donnees["alertes"])


# ---------------------------------------------------------------------------
# Relance, fichiers de l'agent, immutabilité
# ---------------------------------------------------------------------------

def test_relance_sans_correspondance_reutilise_celle_de_postes_json(reponse: Path,
                                                                     bordereau: Path, capsys):
    """Postes déjà relevés puis bordereau modifié sous le même nom : un appel
    sans --correspondance relève avec la correspondance enregistrée ; les
    fichiers écrits par l'agent restent octet pour octet identiques."""
    corr = ecrire_json(reponse / "corr.json", correspondance())
    code, premier = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0 and premier["choix_existants"] is False
    dossier_lot = reponse / "chiffrage" / "lot-02"
    agents = {"choix.json": {"version": 1, "choix": []},
              "arbitrages-prix.json": {"version": 1, "accords": []},
              "prix-corriges.json": {"version": 1, "corrections": []}}
    for nom, donnees in agents.items():
        ecrire_json(dossier_lot / nom, donnees)
    empreintes = {nom: empreinte(dossier_lot / nom) for nom in agents}
    lignes = [*LIGNES_BORDEREAU[:19],
              ["2.3.6", "Ajout de l'acheteur", "u", 2, None, None, None],
              *LIGNES_BORDEREAU[19:]]
    deposer_bordereau(reponse, lignes)
    code, second = preparer(capsys, reponse, bordereau=bordereau)  # sans --correspondance
    assert code == 0, second
    assert second["releve"] is True
    assert second["postes"] == 12
    assert second["choix_existants"] is True
    postes = lire_postes(reponse)
    assert postes["empreinte"] == hashlib.sha256(bordereau.read_bytes()).hexdigest()
    assert postes["correspondance"] == correspondance()
    assert "2.3.6" in [p["id"] for p in postes["postes"]]
    for nom in agents:
        assert empreinte(dossier_lot / nom) == empreintes[nom], nom


def test_le_bordereau_garde_son_empreinte_apres_chaque_appel(reponse: Path, bordereau: Path,
                                                              capsys):
    """Aucune écriture dans dce/ ni ailleurs que dans le dossier du lot ; la
    base des prix n'est jamais créée ; l'empreinte sha256 du bordereau ne
    bouge pas, que la commande réussisse ou refuse."""
    racine = reponse.parent.parent
    dossier_rel = f"{reponse.relative_to(racine).as_posix()}/"   # DCEs/reponse/
    avant = empreintes_dossier(racine)
    empreinte_bordereau = hashlib.sha256(bordereau.read_bytes()).hexdigest()
    corr = ecrire_json(reponse / "corr.json", correspondance())
    corr_invalide = ecrire_json(reponse / "corr-invalide.json", correspondance(
        feuilles=[feuille(onglet="DQE")]))
    fichiers_test = {dossier_rel + "corr.json": empreinte(corr),
                     dossier_rel + "corr-invalide.json": empreinte(corr_invalide)}
    code, _ = preparer(capsys, reponse, bordereau=bordereau)  # aperçu
    assert code == 0
    assert empreintes_dossier(racine) == {**avant, **fichiers_test}
    code, _ = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0
    apres = empreintes_dossier(racine)
    assert set(apres) - set(avant) == {*fichiers_test, dossier_rel + CHEMIN_POSTES}
    assert all(apres[nom] == avant[nom] for nom in avant)
    refuser(capsys, reponse, "--correspondance", str(corr_invalide), bordereau=bordereau)
    assert hashlib.sha256(bordereau.read_bytes()).hexdigest() == empreinte_bordereau
    assert not (racine / "ressources" / ".index").exists()


# ---------------------------------------------------------------------------
# CLI commun
# ---------------------------------------------------------------------------

def test_arguments_refuses_par_argparse_sont_rapportes_en_francais(reponse: Path, bordereau: Path,
                                                                    capsys):
    """Option inconnue ou action absente : code 1 et le message unique, en
    JSON comme en texte, sans trace ni usage argparse."""
    message = ("Arguments de la commande chiffrage invalides. Consultez "
               "`remporte chiffrage --help`.")
    base = ["--dossier", str(reponse)]
    for argv in (["chiffrage", "preparer", "--lot", "02", "--bordereau", str(bordereau),
                  "--inconnue", *base],
                 ["chiffrage", "preparer", "--lot", "02", "--bordereau", str(bordereau),
                  "--inconnue", "--json", *base],
                 ["chiffrage", "--json", *base],
                 ["chiffrage", "inconnue", "--json", *base]):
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
    assert not (reponse / "chiffrage").exists()


def test_aide_en_francais(capsys):
    with pytest.raises(SystemExit) as sortie:
        main(["chiffrage", "preparer", "-h"])
    assert sortie.value.code == 0
    aide = capsys.readouterr().out
    assert aide.startswith("Utilisation : remporte chiffrage preparer")
    for option in ("--lot", "--bordereau", "--correspondance", "--dossier", "--json"):
        assert option in aide, option
    for anglais in ("usage:", "show this help", "positional arguments"):
        assert anglais not in aide, anglais


# ---------------------------------------------------------------------------
# Bordereaux réels : en-tête « PRIX TOT. HT », lignes PM, prix laissé à 0
# ---------------------------------------------------------------------------

ENTETE_ABREGE = ["N°", "Désignation", "U", "Qté", "P.U. HT", "PRIX TOT. HT"]


def test_entete_prix_tot_ht_est_le_montant(reponse: Path, capsys):
    """« PRIX TOT. HT » est la colonne montant, pas un prix unitaire."""
    lignes = [ENTETE_ABREGE, ["1.1", "Prise 2P+T", "u", 4, None, "=D2*E2"]]
    chemin = deposer_bordereau(reponse, lignes)
    code, donnees = preparer(capsys, reponse, bordereau=chemin)
    assert code == 0, donnees
    assert donnees["feuilles"][0]["colonnes_candidates"] == {
        "prix_unitaire": "E", "montant": "F", "prix_impose": None,
        "numero": "A", "designation": "B", "unite": "C", "quantite": "D"}


def test_poste_pour_memoire_hors_des_unites_inconnues(reponse: Path, capsys):
    """Un poste PM sans unité, ou avec « PM » en unité, n'est pas une unité à
    faire reconnaître ; un poste ordinaire à l'unité inconnue le reste."""
    lignes = [ENTETE,
              ["1.1", "Raccordement par le concessionnaire", None, "PM", None, None, None],
              ["1.2", "Sonnerie fournie par le lot 01", "PM", "PM", None, None, None],
              ["1.3", "Réglage et essais", "Ens. pl.", 1, None, None, None]]
    chemin = deposer_bordereau(reponse, lignes)
    corr = ecrire_json(reponse / "corr.json", correspondance(feuilles=[feuille(ligne_entete=1)]))
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=chemin)
    assert code == 0, donnees
    assert [p["id"] for p in lire_postes(reponse)["postes"] if p["pour_memoire"]] == ["1.1", "1.2"]
    assert donnees["unites_inconnues"] == [{"poste": "1.3", "unite": "Ens. pl."}]


def test_prix_unitaire_a_zero_n_est_pas_deja_rempli(reponse: Path, capsys):
    """Un 0 laissé par l'acheteur dans la cellule du prix vaut cellule vide ;
    un vrai prix reste signalé."""
    lignes = [ENTETE,
              ["1.1", "Prise 2P+T", "u", 4, 0, None, None],
              ["1.2", "Interrupteur", "u", 2, "0,00", None, None],
              ["1.3", "Luminaire", "u", 1, 85, None, None]]
    chemin = deposer_bordereau(reponse, lignes)
    corr = ecrire_json(reponse / "corr.json", correspondance(feuilles=[feuille(ligne_entete=1)]))
    code, donnees = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=chemin)
    assert code == 0, donnees
    assert [a for a in donnees["alertes"] if "déjà remplie" in a] == [
        "Ligne 4 : la cellule du prix unitaire est déjà remplie dans la pièce de l'acheteur "
        "(« 85 »)."]
