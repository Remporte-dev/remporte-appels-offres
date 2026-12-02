"""Tests de la base des prix : normalisation (unités, montants, formes) et
`remporte prix apercu`.

Fournisseurs et fichiers entièrement fictifs.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import pytest
from conftest import chemin_fixture
from openpyxl import Workbook

from remporte.cli import main


# ---------------------------------------------------------------------------
# Montages
# ---------------------------------------------------------------------------

@pytest.fixture()
def espace_prix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Un espace de travail réel, courant pendant le test."""
    racine = tmp_path / "espace-prix"
    assert main(["espace", str(racine)]) == 0
    monkeypatch.chdir(racine)
    return racine


def deposer_classeur(racine: Path, nom: str = "tarif-exemple.xlsx") -> Path:
    """Tarif fournisseur fictif : titre ligne 1, ligne 2 vide, en-tête ligne 3,
    données dès la ligne 4. La ligne 2 est physiquement écrite dans le xlsx
    (cellule vide stylée) pour que le tableur la numérote comme dans Excel."""
    dossier = racine / "ressources" / "prix"
    dossier.mkdir(parents=True, exist_ok=True)
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Tarif"
    feuille.append(["Catalogue 2026"])  # ligne 1 : aucun mot-clé d'en-tête
    feuille.cell(row=2, column=1).number_format = "General"  # ligne 2 vide
    feuille.append(["Réf.", "Famille", "Désignation", "U",
                    "Prix public", "Prix net HT", "Montant"])  # ligne 3
    feuille.append(["A001", "Câbles", "Câble U1000 R2V 3G2,5", "m",
                    1200, 0.9, date(2026, 9, 1)])  # ligne 4
    feuille.append(["A002", "Gaines", "Gaine ICTA Ø20", "u", 45.5, 40.95, None])
    feuille.append(["A003", "Appareillage", "Interrupteur simple allumage",
                    "u", 3.2, 2.88, None])
    chemin = dossier / nom
    classeur.save(str(chemin))
    return chemin


def fichiers_espace(racine: Path) -> list[str]:
    return sorted(str(p.relative_to(racine)) for p in racine.rglob("*") if p.is_file())


def etat_prix(capsys) -> dict:
    assert main(["prix", "etat", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def base_vide_inchangee(capsys, etat_avant: dict) -> None:
    """La base des prix reste vide et inchangée après les refus (l'ordre de
    a_importer n'est pas imposé par la spec)."""
    etat = etat_prix(capsys)
    assert etat == etat_avant or (
        etat["ok"] == etat_avant["ok"]
        and etat["prix"] == etat_avant["prix"]
        and etat["sources"] == etat_avant["sources"]
        and sorted(etat["a_importer"]) == sorted(etat_avant["a_importer"])
    )


def apercu_json(capsys, chemin: Path, *options: str) -> dict:
    assert main(["prix", "apercu", str(chemin), "--json", *options]) == 0
    return json.loads(capsys.readouterr().out)


# ---------------------------------------------------------------------------
# 1. normaliser_unite
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "texte, unite",
    [
        ("u", "u"), ("Pce", "u"),
        ("ens", "ens"), ("ensemble", "ens"),
        ("Ft", "forfait"), ("forfait", "forfait"),
        ("ML", "m"), ("mètre", "m"),
        ("m²", "m2"), ("metre carre", "m2"),
        ("M3", "m3"), ("metre cube", "m3"),
        ("kg", "kg"), ("Kg", "kg"),
        ("t", "t"), ("tonnes", "t"),
        ("l", "l"), ("litre", "l"),
        ("Heures", "h"), ("hr", "h"),
        ("j", "j"), ("jours", "j"),
        ("lot", "lot"), ("Lot", "lot"),
        ("paire", "paire"), ("paires", "paire"),
        ("rlx", "rouleau"), ("rouleaux", "rouleau"),
        ("bte", "boite"), ("boites", "boite"),
        ("couronne", "couronne"), ("couronnes", "couronne"),
        ("sac", "sac"), ("sacs", "sac"),
    ],
)
def test_normaliser_unite_formes(texte: str, unite: str):
    from remporte.prix import normaliser_unite

    assert normaliser_unite(texte) == (unite, 1.0)


@pytest.mark.parametrize(
    "texte, unite, quantite",
    [
        ("100 m", "m", 100.0),
        ("100m", "m", 100.0),
        ("/100 ml", "m", 100.0),
        ("les 100 m", "m", 100.0),
        ("1000 u", "u", 1000.0),
        ("€/m", "m", 1.0),
        ("KM", "m", 1000.0),
        ("Kml", "m", 1000.0),
        ("kilometre", "m", 1000.0),
        ("KILOMÈTRES", "m", 1000.0),
        ("2 km", "m", 2000.0),
    ],
)
def test_normaliser_unite_quantite_portee(texte: str, unite: str, quantite: float):
    from remporte.prix import normaliser_unite

    assert normaliser_unite(texte) == (unite, quantite)


@pytest.mark.parametrize("texte", ["xyz", "", None, "boîte de 12"])
def test_normaliser_unite_inconnue(texte):
    from remporte.prix import normaliser_unite

    assert normaliser_unite(texte) is None


@pytest.mark.parametrize(
    "texte, unite",
    [
        ("PKI", "paquet"), ("PKN", "paquet"), ("PK", "paquet"), ("pqt", "paquet"),
        ("paquet", "paquet"), ("PAQUETS", "paquet"), ("pack", "paquet"),
        ("PACKS", "paquet"),
        ("sachet", "sachet"), ("Sachets", "sachet"),
        ("PAR", "paire"), ("par", "paire"),
    ],
)
def test_normaliser_unite_paquet_sachet_paire(texte: str, unite: str):
    """Codes d'unité des tarifs de fabricants : paquet, sachet, et « par » pour la paire."""
    from remporte.prix import normaliser_unite

    assert normaliser_unite(texte) == (unite, 1.0)


@pytest.mark.parametrize(
    "texte, unite, quantite",
    [
        ("10 PK", "paquet", 10.0),
        ("100 sachet", "sachet", 100.0),
        ("2 par", "paire", 2.0),
        ("par paire", "paire", 1.0),  # le préfixe « par » reste retiré
    ],
)
def test_normaliser_unite_paquet_sachet_paire_quantite(texte: str, unite: str,
                                                        quantite: float):
    from remporte.prix import normaliser_unite

    assert normaliser_unite(texte) == (unite, quantite)


# ---------------------------------------------------------------------------
# 2. lire_montant
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "valeur, attendu",
    [
        (12, 12.0),
        (12.5, 12.5),
        ("1234,56", 1234.56),
        ("1 234,56", 1234.56),
        ("1\u00A0234,56 €", 1234.56),  # espace insécable
        ("1\u202F234,56", 1234.56),  # espace fine insécable
        ("1.234,56", 1234.56),
        ("1,234.56", 1234.56),
        ("12,50 € HT", 12.5),
        ("12 EUR", 12.0),
        (-5, -5.0),
    ],
)
def test_lire_montant_lu(valeur, attendu: float):
    from remporte.prix import lire_montant

    assert lire_montant(valeur) == attendu


@pytest.mark.parametrize(
    "valeur", ["sur devis", "NC", "", "12,00 TTC", True, float("nan")]
)
def test_lire_montant_refuse(valeur):
    from remporte.prix import lire_montant

    assert lire_montant(valeur) is None


# ---------------------------------------------------------------------------
# 3. formes_normalisees
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("3G2,5", "3g2v5"),
        ("3x2.5", "3g2v5"),
        ("3 x 2,5 mm²", "3g2v5"),
        ("4G25", "4g25"),
        ("5G1,50", "5g1v5"),
        ("3G2,0", "3g2"),
        ("Câble 3G2,5 et gaine 3x2.5", "3g2v5"),  # deux motifs, un seul rendu
        ("4G25 ou 5G1,50", "4g25 5g1v5"),  # ordre conservé
        ("Câble U1000 R2V", ""),
    ],
)
def test_formes_normalisees(texte: str, attendu: str):
    from remporte.prix import formes_normalisees

    assert formes_normalisees(texte) == attendu


# ---------------------------------------------------------------------------
# 4. prix apercu --json sur un classeur fabriqué
# ---------------------------------------------------------------------------

def test_prix_apercu_json_classeur(espace_prix: Path, capsys):
    fichier = deposer_classeur(espace_prix)
    donnees = apercu_json(capsys, fichier)

    assert donnees["ok"] is True
    assert donnees["format"] == "xlsx"
    empreinte = donnees["empreinte"]
    assert len(empreinte) == 64 and int(empreinte, 16) >= 0  # hexadécimal
    assert empreinte == hashlib.sha256(fichier.read_bytes()).hexdigest()
    assert donnees["correspondance_enregistree"] is None

    assert len(donnees["feuilles"]) == 1
    feuille = donnees["feuilles"][0]
    assert feuille["onglet"] == "Tarif"
    assert feuille["ligne_entete_probable"] == 3
    assert feuille["colonnes_candidates"] == {
        "prix": "E",  # « Prix public » : première colonne prix non exclue
        "designation": "C",
        "reference": "A",
        "unite": "D",
        "fournisseur": None,
        "famille": "B",
        "date": None,
    }
    assert feuille["entetes"] == {
        "A": "Réf.", "B": "Famille", "C": "Désignation", "D": "U",
        "E": "Prix public", "F": "Prix net HT", "G": "Montant",
    }

    apercu = feuille["apercu"]
    # la ligne 2 est vide : absente de l'aperçu, mais l'en-tête reste ligne 3
    assert [ligne["ligne"] for ligne in apercu] == [1, 3, 4, 5, 6]
    titre = apercu[0]["cellules"]
    assert list(titre) == ["A"]  # cellules vides absentes
    ligne4 = apercu[2]["cellules"]
    assert "1200" in ligne4.values() and "1200.0" not in ligne4.values()
    assert ligne4["G"] == "2026-09-01"  # date rendue AAAA-MM-JJ


def test_prix_apercu_json_limite_lignes(espace_prix: Path, capsys):
    fichier = deposer_classeur(espace_prix)
    donnees = apercu_json(capsys, fichier, "--lignes", "2")
    apercu = donnees["feuilles"][0]["apercu"]
    assert [ligne["ligne"] for ligne in apercu] == [1, 3]


@pytest.mark.parametrize("entete_c, entete_e", [
    ("PAGE TARIF", "TARIF"),
    ("Tarif indicatif", " TÀRIF. "),
    ("Tarif page", "Tarif HT"),
    ("Classe tarif", "Tarif HT"),
    ("Code tarif", "Tarif HT"),
    ("Masse tarif", "Tarif HT"),
])
def test_prix_apercu_choisit_colonne_tarif(espace_prix, tmp_path, capsys, entete_c, entete_e):
    chemin = tmp_path / "tarif.xlsx"
    classeur = Workbook()
    classeur.active.append(["Réf.", "Désignation", entete_c, "Unité de vente", entete_e])
    classeur.active.append(["X001", "Câble fictif", 1, "KM", 973])
    classeur.save(chemin)

    donnees = apercu_json(capsys, chemin)
    assert donnees["feuilles"][0]["colonnes_candidates"]["prix"] == "E"


def test_prix_apercu_garde_un_prix_net_remise(espace_prix, tmp_path, capsys):
    chemin = tmp_path / "tarif-remise.xlsx"
    classeur = Workbook()
    classeur.active.append(["Réf.", "Désignation", "Classe de remise", "Prix net remisé"])
    classeur.active.append(["X001", "Câble fictif", "A2", 12.5])
    classeur.save(chemin)

    donnees = apercu_json(capsys, chemin)
    assert donnees["feuilles"][0]["colonnes_candidates"]["prix"] == "D"


# ---------------------------------------------------------------------------
# 5. prix apercu sur deux onglets
# ---------------------------------------------------------------------------

def test_prix_apercu_deux_onglets(espace_prix: Path, capsys):
    dossier = espace_prix / "ressources" / "prix"
    dossier.mkdir(parents=True, exist_ok=True)
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Tarif"
    feuille.append(["Réf.", "Désignation", "U", "Prix public"])
    feuille.append(["A001", "Câble 3G2,5", "m", 1.25])
    annexe = classeur.create_sheet("Annexe Outillage")
    annexe.append(["Réf.", "Désignation", "U", "Prix public"])
    annexe.append(["B001", "Pince coupante", "pce", 12.5])
    chemin = dossier / "tarif-onglets.xlsx"
    classeur.save(str(chemin))

    donnees = apercu_json(capsys, chemin)
    feuilles = donnees["feuilles"]
    assert [f["onglet"] for f in feuilles] == ["Tarif", "Annexe Outillage"]
    assert feuilles[0]["ligne_entete_probable"] == 1
    assert feuilles[1]["ligne_entete_probable"] == 1


# ---------------------------------------------------------------------------
# 6. prix apercu sur CSV (cp1252 « ; » et utf-8-sig « , »)
# ---------------------------------------------------------------------------

def test_prix_apercu_csv_point_virgule_cp1252(espace_prix: Path, capsys):
    dossier = espace_prix / "ressources" / "prix"
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / "tarif-cp1252.csv"
    contenu = (
        "Réf.;Famille;Désignation;U;Prix net HT\n"
        "A001;Câbles;Câble U1000 R2V 3G25;m;1.25\n"
        "A002;Gaines;Gaine ICTA Ø20;u;0.45\n"
    )
    chemin.write_bytes(contenu.encode("cp1252"))

    donnees = apercu_json(capsys, chemin)
    assert donnees["format"] == "csv"
    assert len(donnees["feuilles"]) == 1
    feuille = donnees["feuilles"][0]
    assert feuille["onglet"] is None  # un CSV n'a pas d'onglet
    assert feuille["ligne_entete_probable"] == 1
    assert feuille["entetes"]["B"] == "Famille"
    assert feuille["entetes"]["C"] == "Désignation"
    assert "Câble U1000 R2V 3G25" in feuille["apercu"][1]["cellules"].values()


def test_prix_apercu_csv_virgule_utf8_sig(espace_prix: Path, capsys):
    dossier = espace_prix / "ressources" / "prix"
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / "tarif-utf8.csv"
    chemin.write_text(
        "Réf.,Famille,Désignation,U,Prix net HT\n"
        "A001,Câbles,Câble U1000 R2V 3G25,m,1.25\n"
        "A002,Gaines,Gaine ICTA,u,0.45\n",
        encoding="utf-8-sig",
    )

    donnees = apercu_json(capsys, chemin)
    assert donnees["format"] == "csv"
    feuille = donnees["feuilles"][0]
    assert feuille["onglet"] is None
    entetes = feuille["entetes"]
    assert entetes["A"] == "Réf."  # le BOM utf-8-sig n'apparaît pas
    assert entetes["C"] == "Désignation"
    assert "Câble U1000 R2V 3G25" in feuille["apercu"][1]["cellules"].values()


# ---------------------------------------------------------------------------
# 7. prix apercu sur la fixture dpgf-exemple.xls
# ---------------------------------------------------------------------------

def test_prix_apercu_fixture_dpgf_xls(espace_prix: Path, capsys):
    dossier = espace_prix / "ressources" / "prix"
    dossier.mkdir(parents=True, exist_ok=True)
    fichier = dossier / "dpgf-exemple.xls"
    shutil.copy(chemin_fixture("dpgf-exemple.xls"), fichier)

    donnees = apercu_json(capsys, fichier)
    assert donnees["format"] == "xls"
    feuille = donnees["feuilles"][0]
    assert feuille["onglet"] == "DPGF Lot 02"
    assert feuille["ligne_entete_probable"] == 3
    candidats = feuille["colonnes_candidates"]
    assert candidats["prix"] == "E"  # « PRIX U. HT »
    assert candidats["prix"] != "F"  # jamais « PRIX TOT. HT »
    assert candidats["designation"] == "B"
    assert candidats["unite"] == "C"
    assert feuille["entetes"]["E"] == "PRIX U. HT"
    assert feuille["entetes"]["F"] == "PRIX TOT. HT"


# ---------------------------------------------------------------------------
# 8. fichier sans en-tête reconnaissable
# ---------------------------------------------------------------------------

def test_prix_apercu_sans_entete_probable(espace_prix: Path, capsys):
    dossier = espace_prix / "ressources" / "prix"
    dossier.mkdir(parents=True, exist_ok=True)
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Brut"
    for numero in range(1, 6):
        feuille.append([numero, numero * 2, numero * 3])
    chemin = dossier / "chiffres.xlsx"
    classeur.save(str(chemin))

    donnees = apercu_json(capsys, chemin)
    feuille = donnees["feuilles"][0]
    assert feuille["ligne_entete_probable"] is None
    assert feuille["entetes"] == {}


# ---------------------------------------------------------------------------
# 9. prix apercu n'écrit rien
# ---------------------------------------------------------------------------

def test_prix_apercu_n_ecrit_rien(espace_prix: Path, capsys):
    fichier = deposer_classeur(espace_prix)
    avant = fichiers_espace(espace_prix)
    assert main(["prix", "apercu", str(fichier), "--json"]) == 0
    capsys.readouterr()
    assert fichiers_espace(espace_prix) == avant
    assert not (espace_prix / "ressources" / ".index" / "prix.sqlite").exists()


# ---------------------------------------------------------------------------
# 10. erreurs : texte puis --json
# ---------------------------------------------------------------------------

HORS_ESPACE = (
    "Pas d'espace de travail ici : la base des prix vit dans ressources/prix/ "
    "d'un espace. Placez-vous dans l'espace, ou créez-le avec `remporte espace`."
)
FORMAT_REFUSE = (
    "Format non pris en charge pour un fichier de prix : .pdf "
    "(attendu : .xlsx, .xls, .ods, .csv)."
)


def test_prix_apercu_refus_texte(espace_prix: Path, tmp_path: Path,
                                 monkeypatch: pytest.MonkeyPatch, capsys):
    fichier = deposer_classeur(espace_prix)
    pdf = fichier.parent / "plaquette.pdf"
    pdf.write_bytes(b"%PDF-faux")
    absent = fichier.parent / "inexistant.xlsx"
    etat_avant = etat_prix(capsys)
    fichiers_avant = fichiers_espace(espace_prix)

    # hors de tout espace de travail
    ailleurs = tmp_path / "ailleurs"
    ailleurs.mkdir()
    monkeypatch.chdir(ailleurs)
    assert main(["prix", "apercu", str(fichier)]) == 1
    assert HORS_ESPACE in capsys.readouterr().err

    # retour dans l'espace : les deux autres refus
    monkeypatch.chdir(espace_prix)
    assert main(["prix", "apercu", str(pdf)]) == 1
    assert FORMAT_REFUSE in capsys.readouterr().err
    assert main(["prix", "apercu", str(absent)]) == 1
    assert "Traceback" not in capsys.readouterr().err

    # base inchangée, aucun fichier créé
    base_vide_inchangee(capsys, etat_avant)
    assert fichiers_espace(espace_prix) == fichiers_avant


def test_prix_apercu_refus_json(espace_prix: Path, tmp_path: Path,
                                monkeypatch: pytest.MonkeyPatch, capsys):
    fichier = deposer_classeur(espace_prix)
    pdf = fichier.parent / "plaquette.pdf"
    pdf.write_bytes(b"%PDF-faux")
    absent = fichier.parent / "inexistant.xlsx"
    etat_avant = etat_prix(capsys)
    fichiers_avant = fichiers_espace(espace_prix)

    ailleurs = tmp_path / "ailleurs"
    ailleurs.mkdir()
    monkeypatch.chdir(ailleurs)
    assert main(["prix", "apercu", str(fichier), "--json"]) == 1
    reponse = json.loads(capsys.readouterr().out)
    assert reponse["ok"] is False
    assert reponse["erreur"] == HORS_ESPACE

    monkeypatch.chdir(espace_prix)
    assert main(["prix", "apercu", str(pdf), "--json"]) == 1
    reponse = json.loads(capsys.readouterr().out)
    assert reponse["ok"] is False
    assert reponse["erreur"] == FORMAT_REFUSE

    assert main(["prix", "apercu", str(absent), "--json"]) == 1
    reponse = json.loads(capsys.readouterr().out)
    assert reponse["ok"] is False and reponse["erreur"]

    base_vide_inchangee(capsys, etat_avant)
    assert fichiers_espace(espace_prix) == fichiers_avant


# ---------------------------------------------------------------------------
# 11. sortie texte de l'aperçu
# ---------------------------------------------------------------------------

def test_prix_apercu_sortie_texte(espace_prix: Path, capsys):
    fichier = deposer_classeur(espace_prix)
    assert main(["prix", "apercu", str(fichier)]) == 0
    texte = capsys.readouterr().out
    assert "Tarif" in texte  # l'onglet
    assert "3" in texte  # la ligne d'en-tête probable
    assert "4" in texte and "5" in texte  # les numéros de ligne de l'aperçu
    assert "Traceback" not in texte


# ---------------------------------------------------------------------------
# 12. Formes indexées : la section seule s'ajoute à la forme complète
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("3G1,5", "3g1v5 1v5"),
        ("Câble U1000 R2V 3G1,5", "3g1v5 1v5"),
        ("4G25", "4g25 25"),
        ("3G2,0", "3g2 2"),
        ("Câble 3G2,5 et gaine 3x2.5", "3g2v5 2v5"),  # deux motifs, sans doublon
        ("4G25 ou 5G1,50", "4g25 25 5g1v5 1v5"),  # ordre conservé
        ("Câble H07V-U 1,5 mm²", ""),
    ],
)
def test_formes_indexees_ajoutent_la_section(texte: str, attendu: str):
    """La table de recherche reçoit la forme complète puis la section seule de chaque
    conducteur : « 1,5 » doit retrouver « 3G1,5 » alors que sa désignation ne
    contient que les jetons « 3g1 » et « 5 ». `formes_normalisees` ne change pas."""
    from remporte.prix import _formes_indexees, formes_normalisees

    assert _formes_indexees(texte) == attendu
    # la forme complète reste indexée, aux côtés de la section
    assert set(formes_normalisees(texte).split()) <= set(_formes_indexees(texte).split())


# ---------------------------------------------------------------------------
# 13. Requête FTS de la base des prix
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("H07V-U", '"h07v u"'),  # phrase : les deux câbles H07V ne se confondent plus
        ("U1000-R2V", '"u1000 r2v"'),
        ("1,5", '"1 5" OR "1v5"'),
        ("2.5", '"2 5" OR "2v5"'),
        ("3G1,5", '"3g1v5"'),  # conducteur : la forme normalisée seule
        ("3x2.5 mm²", '"3g2v5"'),  # « mm² » fait partie du motif conducteur
        ("câble 3x2,5", '"câble" OR "3g2v5"'),  # inchangé
        ("câble H07V-U 1,5", '"câble" OR "h07v u" OR "1 5" OR "1v5"'),
        ("prise 16 A", '"prise" OR "16"'),  # un mot d'un caractère reste ignoré
        ("a 1", ""),
    ],
)
def test_requete_prix(texte: str, attendu: str):
    """`prix chercher` construit sa requête lui-même ; `recherche._requete_fts`
    (utilisé ailleurs) ne change pas."""
    from remporte import recherche
    from remporte.prix import _requete_prix

    assert _requete_prix(texte) == attendu
    assert recherche._requete_fts("H07V-U") == '"H07V"'
