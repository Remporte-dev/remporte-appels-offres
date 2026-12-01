"""Base des prix : tarifs au format des fabricants (codes d'unité, quantité
tarifée par ligne, en-têtes collés, prix en texte). Données fictives."""

from __future__ import annotations

import json

import pytest
from openpyxl import Workbook

from remporte.cli import main


def _espace(tmp_path, monkeypatch):
    racine = tmp_path / "espace"
    assert main(["espace", str(racine)]) == 0
    monkeypatch.chdir(racine)
    return racine


def _json(capsys, argv):
    capsys.readouterr()
    code = main(argv)
    return code, json.loads(capsys.readouterr().out)


def _tarif_fabricant(chemin):
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "B01_COMMERCE"
    feuille.append(["REFCIALE", "GTIN", "LIBELLE40", "DATETARIF", "TARIF", "QT", "UB"])
    feuille.append(["X100", "0000000000017", "Interrupteur va-et-vient blanc", "01/05/2026", "4,56", "1", "EA"])
    feuille.append(["X200", "0000000000024", "Conduit annelé ICTA 20", "01/05/2026", "38,40", "100", "MTR"])
    feuille.append(["X300", "0000000000031", "Lot de 2 embouts", "01/05/2026", "3,10", "1", "SET"])
    chemin.parent.mkdir(parents=True, exist_ok=True)
    classeur.save(chemin)


@pytest.mark.parametrize("forme, attendu", [
    ("EA", ("u", 1)), ("PCE", ("u", 1)), ("SET", ("ens", 1)), ("MTR", ("m", 1)),
    ("MTK", ("m2", 1)), ("MTQ", ("m3", 1)), ("KGM", ("kg", 1)), ("LTR", ("l", 1)),
    ("HUR", ("h", 1)), ("PR", ("paire", 1)), ("100 MTR", ("m", 100)),
])
def test_codes_unite_des_fabricants(forme, attendu):
    from remporte import prix

    unite, quantite = prix.normaliser_unite(forme)
    assert (unite, quantite) == attendu


def test_apercu_reconnait_les_entetes_colles(tmp_path, monkeypatch, capsys):
    racine = _espace(tmp_path, monkeypatch)
    fichier = racine / "ressources" / "prix" / "tarif-fabricant.xlsx"
    _tarif_fabricant(fichier)
    code, sortie = _json(capsys, ["prix", "apercu", str(fichier), "--json"])
    assert code == 0
    feuille = sortie["feuilles"][0]
    assert feuille["ligne_entete_probable"] == 1
    candidates = feuille["colonnes_candidates"]
    assert candidates["reference"] == "A"
    assert candidates["designation"] == "C"
    assert candidates["date"] == "D"
    assert candidates["prix"] == "E"


def test_import_quantite_tarifee_par_ligne(tmp_path, monkeypatch, capsys):
    racine = _espace(tmp_path, monkeypatch)
    fichier = racine / "ressources" / "prix" / "tarif-fabricant.xlsx"
    _tarif_fabricant(fichier)
    correspondance = tmp_path / "correspondance.json"
    correspondance.write_text(json.dumps({
        "prix_ht": True, "nature": "achat_fourniture", "fournisseur": "Fabricant Fictif",
        "feuilles": [{"onglet": "B01_COMMERCE", "ligne_entete": 1, "colonnes": {
            "designation": "C", "prix": "E", "reference": "A", "unite": "G",
            "date": "D", "quantite_tarifee": "F"}}],
    }), encoding="utf-8")
    code, sortie = _json(capsys, ["prix", "importer", str(fichier),
                                  "--correspondance", str(correspondance), "--json"])
    assert code == 0, sortie
    assert sortie["importes"] == 3
    code, sortie = _json(capsys, ["prix", "chercher", "conduit icta", "--json"])
    assert code == 0
    conduit = sortie["resultats"][0]
    assert conduit["unite"] == "m"
    assert conduit["unite_origine"] == "MTR"
    assert conduit["quantite_tarifee"] == 100
    assert conduit["prix_ht"] == 38.4
    assert conduit["prix_unitaire_ht"] == 0.384
    assert conduit["date_tarif"] == "2026-05-01"
    assert conduit["origine_date"] == "colonne"
    code, sortie = _json(capsys, ["prix", "chercher", "embouts", "--unite", "ens", "--json"])
    assert [r["reference"] for r in sortie["resultats"]] == ["X300"]


def test_quantite_tarifee_illisible_ignoree(tmp_path, monkeypatch, capsys):
    racine = _espace(tmp_path, monkeypatch)
    fichier = racine / "ressources" / "prix" / "tarif-fabricant.xlsx"
    _tarif_fabricant(fichier)
    from openpyxl import load_workbook

    classeur = load_workbook(fichier)
    classeur.active["F3"] = "beaucoup"
    for rang in range(4, 7):  # l'échantillon doit rester valide à 80 %
        classeur.active.append([f"Y{rang}", "", f"Article fictif {rang}", "", "1,00", "1", "EA"])
    classeur.save(fichier)
    correspondance = tmp_path / "correspondance.json"
    correspondance.write_text(json.dumps({
        "prix_ht": True, "nature": "achat_fourniture",
        "feuilles": [{"onglet": "B01_COMMERCE", "ligne_entete": 1, "colonnes": {
            "designation": "C", "prix": "E", "unite": "G", "quantite_tarifee": "F"}}],
    }), encoding="utf-8")
    code, sortie = _json(capsys, ["prix", "importer", str(fichier),
                                  "--correspondance", str(correspondance), "--json"])
    assert code == 0, sortie
    assert sortie["importes"] == 5
    assert sortie["ignorees"]["motifs"].get("quantité tarifée illisible") == 1


def _grille_fabricant(chemin, lignes):
    """Grille fabricant minimale : REFCIALE, LIBELLE40, TARIF (texte), QT, UB."""
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "B01_COMMERCE"
    feuille.append(["REFCIALE", "LIBELLE40", "TARIF", "QT", "UB"])
    for ligne in lignes:
        feuille.append(list(ligne))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    classeur.save(chemin)


def _correspondance_grille(chemin):
    chemin.write_text(json.dumps({
        "prix_ht": True, "nature": "achat_fourniture", "fournisseur": "Fabricant Fictif",
        "feuilles": [{"onglet": "B01_COMMERCE", "ligne_entete": 1, "colonnes": {
            "designation": "B", "prix": "C", "reference": "A", "unite": "E",
            "quantite_tarifee": "D"}}],
    }), encoding="utf-8")
    return chemin


def _importer_grille(tmp_path, monkeypatch, capsys, nom, lignes):
    racine = _espace(tmp_path, monkeypatch)
    fichier = racine / "ressources" / "prix" / nom
    _grille_fabricant(fichier, lignes)
    correspondance = _correspondance_grille(tmp_path / "correspondance.json")
    code, sortie = _json(capsys, ["prix", "importer", str(fichier),
                                  "--correspondance", str(correspondance), "--json"])
    assert code == 0, sortie
    return sortie


def test_import_codes_unite_paquet_sachet_paire(tmp_path, monkeypatch, capsys):
    """PKI, PKN, PAR, PK et SACHET s'importent au lieu d'être refusés « unité inconnue »."""
    sortie = _importer_grille(tmp_path, monkeypatch, capsys, "tarif-unites.xlsx", [
        ["X400", "Doigts de gaine fictifs", "12,30", "1", "PKI"],
        ["X401", "Boîtier fictif", "8,90", "1", "PKN"],
        ["X402", "Goupille fictive", "0,55", "1", "PAR"],
        ["X403", "Cheville fictive", "6,10", "1", "PK"],
        ["X404", "Vis fictive", "2,40", "1", "SACHET"],
    ])
    assert sortie["importes"] == 5
    assert sortie["ignorees"]["total"] == 0
    for texte, unite, origine in [
        ("doigts", "paquet", "PKI"), ("boîtier", "paquet", "PKN"),
        ("goupille", "paire", "PAR"), ("cheville", "paquet", "PK"),
        ("vis", "sachet", "SACHET"),
    ]:
        code, sortie = _json(capsys, ["prix", "chercher", texte, "--json"])
        assert code == 0
        resultat, = sortie["resultats"]
        assert (resultat["unite"], resultat["unite_origine"],
                resultat["quantite_tarifee"]) == (unite, origine, 1)
    # le filtre --unite accepte les formes nouvelles
    code, sortie = _json(capsys, ["prix", "chercher", "vis", "--unite", "sachets", "--json"])
    assert [r["reference"] for r in sortie["resultats"]] == ["X404"]
    code, sortie = _json(capsys, ["prix", "chercher", "goupille", "--unite", "par", "--json"])
    assert [r["reference"] for r in sortie["resultats"]] == ["X402"]


def test_lot_tarifie_a_la_piece_format_fabricant(tmp_path, monkeypatch, capsys):
    """QT à 1 et code d'unité : un « lot de 50 » devient un prix à la pièce ;
    une ligne déjà tarifiée pour 10 ne bouge pas."""
    sortie = _importer_grille(tmp_path, monkeypatch, capsys, "tarif-lots.xlsx", [
        ["X500", "Interrupteur va-et-vient blanc lot de 50", "370,91", "1", "U"],
        ["X501", "Boîte de 100 dominos", "12,00", "1", "PK"],
        ["X502", "Contacteur lot de 50", "60,00", "10", "PKN"],
    ])
    assert sortie["importes"] == 3
    for texte, attendu in [
        ("interrupteur", ("u", "U", 50, 370.91, 7.4182)),
        ("dominos", ("u", "PK", 100, 12.0, 0.12)),
        ("contacteur", ("paquet", "PKN", 10, 60.0, 6.0)),
    ]:
        code, sortie = _json(capsys, ["prix", "chercher", texte, "--json"])
        assert code == 0
        resultat, = sortie["resultats"]
        assert (resultat["unite"], resultat["unite_origine"],
                resultat["quantite_tarifee"], resultat["prix_ht"],
                resultat["prix_unitaire_ht"]) == attendu
