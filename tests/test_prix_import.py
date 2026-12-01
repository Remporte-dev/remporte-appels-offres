"""Tests de `remporte prix` : import, état et recherche des prix de l'entreprise.

Les tarifs et anciens bordereaux vivent dans `ressources/prix/` d'un espace de
travail ; le CLI les importe dans `ressources/.index/prix.sqlite` et y cherche
des prix avec leur source.
"""

from __future__ import annotations

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from conftest import chemin_fixture

from remporte.cli import main

FOURNISSEUR = "Fournisseur Exemple"

ENTETE_BASE = ("Réf.", "Famille", "Désignation", "U", "Prix net HT")

# Lignes du tarif de base (lignes Excel 4 à 9) : câble aux 100 m, prise,
# chapitre sans prix, « sur devis », luminaire en u, gaine en ML.
LIGNES_BASE = [
    ["R2V3G25", "Câbles", "Câble U1000 R2V 3G2,5", "100 m", 112.5],
    ["PRISE16", "Appareillage", "Prise de courant 16 A", "Pce", 4.2],
    [None, "Éclairage", "Chapitre éclairage extérieur", None, None],
    ["ECRAN1", "Éclairage", "Écran LED extérieur", "u", "sur devis"],
    ["LUM12", "Éclairage", "Luminaire LED 20 W", "u", 89.5],
    ["GAIN34", "Câbles", "Gaine ICTA ø20", "ML", 0.85],
]


# ---------------------------------------------------------------------------
# Fabriques
# ---------------------------------------------------------------------------

def fabriquer_tarif(chemin: Path, lignes: list | None = None,
                    entete: tuple = ENTETE_BASE, onglet: str = "Tarif") -> Path:
    """Classeur de tarif : titre ligne 1, en-tête ligne 3, données dès la ligne 4."""
    from openpyxl import Workbook

    classeur = Workbook()
    feuille = classeur.active
    feuille.title = onglet
    feuille.append(["Tarif fournisseur fictif"])  # ligne 1
    feuille.append([])                            # ligne 2
    feuille.append(list(entete))                  # ligne 3
    for ligne in (LIGNES_BASE if lignes is None else lignes):
        feuille.append(list(ligne))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    classeur.save(chemin)
    return chemin


def fabriquer_grille(chemin: Path, entete: tuple, lignes: list,
                     onglet: str = "Feuil1") -> Path:
    """Classeur simple : en-tête en ligne 1, données dès la ligne 2."""
    from openpyxl import Workbook

    classeur = Workbook()
    feuille = classeur.active
    feuille.title = onglet
    feuille.append(list(entete))
    for ligne in lignes:
        feuille.append(list(ligne))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    classeur.save(chemin)
    return chemin


def correspondance_base(*, onglet="Tarif", ligne_entete=3, colonnes=None,
                        date_tarif="__defaut__", **feuille_modifs) -> dict:
    """Correspondance conforme à la spec pour le tarif de base.

    `date_tarif=None` omet la clé ; une autre valeur la fixe.
    Les autres arguments nommés complètent la feuille (unite="m", ...).
    """
    feuille = {
        "onglet": onglet, "ligne_entete": ligne_entete,
        "colonnes": colonnes or {"designation": "C", "prix": "E", "reference": "A",
                                 "unite": "D", "famille": "B",
                                 "fournisseur": None, "date": None},
        "unite": None, "quantite_tarifee": 1, "nature": None,
    }
    feuille.update(feuille_modifs)
    donnees = {
        "prix_ht": True, "nature": "achat_fourniture",
        "fournisseur": FOURNISSEUR, "feuilles": [feuille],
    }
    if date_tarif == "__defaut__":
        donnees["date_tarif"] = (date.today() - timedelta(days=30)).isoformat()
    elif date_tarif is not None:
        donnees["date_tarif"] = date_tarif
    return donnees


def fabriquer_correspondance(chemin: Path, donnees: dict | None = None) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    if donnees is None:
        donnees = correspondance_base()
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    return chemin


def deposer_tarif(racine: Path, nom: str = "tarif-exemple.xlsx", **kwargs) -> Path:
    """Tarif déposé dans `ressources/prix/` de l'espace."""
    return fabriquer_tarif(racine / "ressources" / "prix" / nom, **kwargs)


@pytest.fixture()
def espace(tmp_path: Path, monkeypatch) -> Path:
    """Espace de travail créé par la CLI, répertoire courant positionné dedans."""
    racine = tmp_path / "Espace"
    assert main(["espace", str(racine)]) == 0
    monkeypatch.chdir(racine)
    return racine


# ---------------------------------------------------------------------------
# Aides d'appel
# ---------------------------------------------------------------------------

def run_json(capsys, *argv) -> tuple[int, dict]:
    """Appelle la CLI et rend (code, JSON lu sur stdout)."""
    code = main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def refus_json(capsys, fragment: str, *argv) -> dict:
    """Erreur attendue : code 1 et {"ok": false, "erreur": …} contenant le fragment."""
    code = main(list(argv))
    assert code == 1, f"code {code}, attendu 1"
    donnees = json.loads(capsys.readouterr().out)
    assert donnees["ok"] is False
    assert fragment in donnees["erreur"], donnees["erreur"]
    return donnees


def refus_texte(capsys, fragment: str, *argv) -> str:
    """Erreur attendue sans --json : code 1 et « Erreur : … » sur stderr."""
    code = main(list(argv))
    assert code == 1, f"code {code}, attendu 1"
    cap = capsys.readouterr()
    assert fragment in cap.err, cap.err
    assert "Traceback" not in cap.err + cap.out
    return cap.err


def etat_json(capsys) -> dict:
    code, donnees = run_json(capsys, "prix", "etat", "--json")
    assert code == 0
    return donnees


def importer_tarif_base(capsys, tarif: Path, corr: Path | None = None) -> dict:
    """Importe `tarif` (correspondance explicite ou enregistrée) avec succès."""
    argv = ["prix", "importer", str(tarif), "--json"]
    if corr is not None:
        argv += ["--correspondance", str(corr)]
    code, donnees = run_json(capsys, *argv)
    assert code == 0, donnees
    return donnees


# ---------------------------------------------------------------------------
# 1. Import réussi
# ---------------------------------------------------------------------------

def test_import_reussi_json(espace, capsys):
    """L'import rend les compteurs, enregistre la correspondance et crée la base."""
    tarif = deposer_tarif(espace)
    corr = fabriquer_correspondance(espace / "corr.json")
    code, donnees = run_json(capsys, "prix", "importer", str(tarif),
                             "--correspondance", str(corr), "--json")
    assert code == 0
    assert donnees["ok"] is True
    assert donnees["fichier"] == "tarif-exemple.xlsx"
    assert donnees["copie"] is False
    assert donnees["importes"] == 4
    assert donnees["ignorees"]["total"] == 2
    assert donnees["ignorees"]["motifs"] == {"sans prix": 1, "prix non numérique": 1}
    exemple = donnees["ignorees"]["exemples"][0]
    assert exemple["onglet"] == "Tarif"
    assert exemple["ligne"] == 7
    assert exemple["motif"] == "prix non numérique : « sur devis »"
    assert donnees["date_tarif"] == (date.today() - timedelta(days=30)).isoformat()
    assert donnees["alerte"] is None
    enregistree = json.loads(
        (espace / "ressources" / "prix" / ".correspondances"
         / "tarif-exemple.xlsx.json").read_text(encoding="utf-8"))
    assert enregistree["nature"] == "achat_fourniture"
    assert enregistree["fournisseur"] == FOURNISSEUR
    assert (espace / "ressources" / ".index" / "prix.sqlite").is_file()


# ---------------------------------------------------------------------------
# 2. Recherche du câble
# ---------------------------------------------------------------------------

def test_chercher_cable_source_complete(espace, capsys):
    """chercher « câble 3x2,5 » rend le câble avec unité, prix unitaire et source."""
    tarif = deposer_tarif(espace)
    corr = fabriquer_correspondance(espace / "corr.json")
    importer_tarif_base(capsys, tarif, corr)
    code, donnees = run_json(capsys, "prix", "chercher", "câble 3x2,5", "--json")
    assert code == 0
    trouves = [r for r in donnees["resultats"]
               if r["designation"] == "Câble U1000 R2V 3G2,5"]
    assert len(trouves) == 1
    r = trouves[0]
    assert r["unite"] == "m"
    assert r["unite_origine"] == "100 m"
    assert r["quantite_tarifee"] == 100
    assert r["prix_ht"] == 112.5
    assert r["prix_unitaire_ht"] == 1.125
    assert r["nature"] == "achat_fourniture"
    assert r["fournisseur"] == FOURNISSEUR
    assert r["source"] == {"fichier": "tarif-exemple.xlsx", "onglet": "Tarif",
                           "ligne": 4}
    assert r["alerte"] is None
    assert r["source_modifiee"] is False
    # la recherche ignore les accents
    code, donnees = run_json(capsys, "prix", "chercher", "cable", "--json")
    assert code == 0
    assert any(r["designation"] == "Câble U1000 R2V 3G2,5"
               for r in donnees["resultats"])


def test_import_et_recherche_unites_km_et_piece(espace, capsys):
    tarif = deposer_tarif(espace, lignes=[
        ["X001", "Câbles", "Câble fictif", "KM", 973],
        ["X002", "Câbles", "Embout fictif", "pièce", 12.5],
    ])
    corr = fabriquer_correspondance(espace / "corr.json")
    assert importer_tarif_base(capsys, tarif, corr)["importes"] == 2

    for texte, unite, origine, quantite, prix_ht, unitaire, ligne in [
        ("câble", "m", "KM", 1000, 973, 0.973, 4),
        ("embout", "u", "pièce", 1, 12.5, 12.5, 5),
    ]:
        code, donnees = run_json(capsys, "prix", "chercher", texte, "--unite", unite, "--json")
        assert code == 0
        resultat, = donnees["resultats"]
        assert resultat["unite"] == unite
        assert resultat["unite_origine"] == origine
        assert resultat["quantite_tarifee"] == quantite
        assert resultat["prix_ht"] == prix_ht
        assert resultat["prix_unitaire_ht"] == unitaire
        assert resultat["source"] == {"fichier": tarif.name, "onglet": "Tarif", "ligne": ligne}


# ---------------------------------------------------------------------------
# 3. Filtres de recherche
# ---------------------------------------------------------------------------

def test_chercher_filtres(espace, capsys):
    """--unite, --reference, --fournisseur, --nature et --limite filtrent."""
    tarif = deposer_tarif(espace)
    corr = fabriquer_correspondance(espace / "corr.json")
    importer_tarif_base(capsys, tarif, corr)
    # --unite u : la prise et le luminaire, pas le câble ni la gaine
    code, donnees = run_json(capsys, "prix", "chercher", "prise luminaire",
                             "--unite", "u", "--json")
    assert code == 0
    assert {r["designation"] for r in donnees["resultats"]} == {
        "Prise de courant 16 A", "Luminaire LED 20 W"}
    # --unite pce équivaut à --unite u
    code, donnees = run_json(capsys, "prix", "chercher", "prise luminaire",
                             "--unite", "pce", "--json")
    assert {r["designation"] for r in donnees["resultats"]} == {
        "Prise de courant 16 A", "Luminaire LED 20 W"}
    # unité inconnue : erreur
    donnees = refus_json(capsys, "Unité inconnue", "prix", "chercher", "prise",
                         "--unite", "xyz", "--json")
    assert "xyz" in donnees["erreur"]
    # --reference : préfixe, sans casse ni tirets
    code, donnees = run_json(capsys, "prix", "chercher", "--reference", "r2v",
                             "--json")
    assert code == 0
    assert [r["designation"] for r in donnees["resultats"]] == [
        "Câble U1000 R2V 3G2,5"]
    code, donnees = run_json(capsys, "prix", "chercher", "--reference", "r2v-3",
                             "--json")
    assert code == 0
    assert len(donnees["resultats"]) == 1
    # --fournisseur : contenu, sans casse ni accents
    code, donnees = run_json(capsys, "prix", "chercher", "prise",
                             "--fournisseur", "exemple", "--json")
    assert code == 0
    assert len(donnees["resultats"]) == 1
    code, donnees = run_json(capsys, "prix", "chercher", "prise",
                             "--fournisseur", "zen", "--json")
    assert code == 0
    assert donnees["resultats"] == []
    # --nature : aucun résultat pour une nature absente, erreur pour une invalide
    code, donnees = run_json(capsys, "prix", "chercher", "prise",
                             "--nature", "vente_fourni_pose", "--json")
    assert code == 0
    assert donnees["resultats"] == []
    refus_json(capsys, "Nature inconnue", "prix", "chercher", "prise",
               "--nature", "foo", "--json")
    # --limite
    code, donnees = run_json(capsys, "prix", "chercher", "prise luminaire",
                             "--limite", "1", "--json")
    assert code == 0
    assert len(donnees["resultats"]) == 1


# ---------------------------------------------------------------------------
# 4. Usage de chercher et base vide
# ---------------------------------------------------------------------------

def test_chercher_usage_et_base_vide(espace, capsys):
    """Sans texte ni référence : erreur d'usage ; base vide : phrase de la spec."""
    refus_texte(capsys, "Base des prix vide", "prix", "chercher", "prise")
    assert main(["prix", "chercher"]) == 1
    assert "Indiquez un texte à chercher" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# 5. Réimport sans --correspondance
# ---------------------------------------------------------------------------

def test_reimport_sans_correspondance_explicite(espace, capsys):
    """La correspondance enregistrée sert au réimport ; sans elle, refus."""
    tarif = deposer_tarif(espace)
    corr = fabriquer_correspondance(espace / "corr.json")
    importer_tarif_base(capsys, tarif, corr)
    avant = etat_json(capsys)
    code, donnees = run_json(capsys, "prix", "importer", str(tarif), "--json")
    assert code == 0
    apres = etat_json(capsys)
    assert apres["sources"][0]["prix"] == 4   # remplacés, pas de doublons
    assert len(apres["sources"]) == 1
    assert apres["prix"] == avant["prix"]
    # fichier jamais importé sans --correspondance : refus, base inchangée
    nouveau = deposer_tarif(espace, nom="tarif-nouveau.xlsx",
                            lignes=[["N1", "Divers", "Article nouveau", "u", 5]])
    donnees = refus_json(capsys, "Pas de correspondance enregistrée",
                         "prix", "importer", str(nouveau), "--json")
    assert "--correspondance" in donnees["erreur"]
    refuse = etat_json(capsys)
    assert refuse["sources"] == apres["sources"] and refuse["prix"] == apres["prix"]
    assert refuse["a_importer"] == ["tarif-nouveau.xlsx"]


# ---------------------------------------------------------------------------
# 6. Fichier hors de ressources/prix/
# ---------------------------------------------------------------------------

def test_fichier_hors_dossier_copie_sans_doublon(espace, tmp_path, capsys):
    """Fichier externe copié dans ressources/prix/ ; même empreinte réutilisée,
    même nom de contenu différent numéroté."""
    externe = tmp_path / "entrant" / "tarif-exemple.xlsx"
    fabriquer_tarif(externe)
    origine = externe.read_bytes()
    corr = fabriquer_correspondance(tmp_path / "corr.json")
    code, donnees = run_json(capsys, "prix", "importer", str(externe),
                             "--correspondance", str(corr), "--json")
    assert code == 0
    assert donnees["copie"] is True
    assert donnees["fichier"] == "tarif-exemple.xlsx"
    assert (espace / "ressources" / "prix" / "tarif-exemple.xlsx").is_file()
    assert externe.read_bytes() == origine   # l'original n'est jamais modifié
    # second import du même fichier : le fichier identique est réutilisé, pas de (2)
    code, donnees = run_json(capsys, "prix", "importer", str(externe),
                             "--correspondance", str(corr), "--json")
    assert code == 0
    assert donnees["fichier"] == "tarif-exemple.xlsx"
    assert not (espace / "ressources" / "prix" / "tarif-exemple (2).xlsx").exists()
    assert etat_json(capsys)["prix"] == 4
    # autre fichier de même nom, contenu différent : tarif-exemple (2).xlsx
    autre = tmp_path / "entrant2" / "tarif-exemple.xlsx"
    fabriquer_tarif(autre, lignes=[["P1", "Divers", "Plot de signalisation", "u", 9]])
    code, donnees = run_json(capsys, "prix", "importer", str(autre),
                             "--correspondance", str(corr), "--json")
    assert code == 0
    assert donnees["copie"] is True
    assert donnees["fichier"] == "tarif-exemple (2).xlsx"
    assert (espace / "ressources" / "prix" / "tarif-exemple (2).xlsx").is_file()
    assert etat_json(capsys)["prix"] == 5


# ---------------------------------------------------------------------------
# 7. Refus de correspondance invalide
# ---------------------------------------------------------------------------

def test_refus_correspondance_invalide(espace, capsys):
    """Chaque correspondance invalide est refusée avec sa phrase : base inchangée,
    aucune correspondance enregistrée."""
    tarif = deposer_tarif(espace)
    ttc = deposer_tarif(espace, nom="tarif-ttc.xlsx",
                        entete=("Réf.", "Famille", "Désignation", "U",
                                "Prix net TTC"))
    sans_unite = correspondance_base(
        colonnes={"designation": "C", "prix": "E", "reference": "A",
                  "famille": "B", "fournisseur": None, "date": None})
    illisible = espace / "corr-cassé.json"
    illisible.write_text("{pas du json", encoding="utf-8")
    cas = [
        (ttc, correspondance_base(), "Seuls les prix HT s'importent"),
        (tarif, {**correspondance_base(), "prix_ht": False},
         "Seuls les prix HT s'importent"),
        (tarif, {**correspondance_base(), "nature": "achat_mystere"},
         "Nature inconnue"),
        (tarif, correspondance_base(onglet="Feuille1"), "Onglet introuvable"),
        (tarif, correspondance_base(colonnes={"designation": "C", "prix": "Z"}),
         "Colonne Z absente de l'onglet Tarif"),
        (tarif, sans_unite, "Unité manquante"),
        (tarif, {**correspondance_base(), "date_tarif": "31/02/2026"},
         "Date du tarif illisible"),
    ]
    avant = etat_json(capsys)
    for fichier, corr_donnees, fragment in cas:
        corr = fabriquer_correspondance(espace / "corr-cas.json", corr_donnees)
        donnees = refus_json(capsys, fragment, "prix", "importer", str(fichier),
                             "--correspondance", str(corr), "--json")
        assert etat_json(capsys) == avant, fragment
    # JSON illisible
    refus_json(capsys, "Correspondance illisible", "prix", "importer", str(tarif),
               "--correspondance", str(illisible), "--json")
    assert etat_json(capsys) == avant
    # rien n'a été enregistré
    assert not (espace / "ressources" / "prix" / ".correspondances").exists()


# ---------------------------------------------------------------------------
# 8. Échantillon
# ---------------------------------------------------------------------------

def test_echantillon_correspondance(espace, capsys):
    """Colonne prix qui ne porte pas de prix : refus sans écriture ;
    quelques lignes « NC » parmi beaucoup : importé, ignorées comptées."""
    # la colonne prix désignée est en fait celle des désignations
    tarif = deposer_tarif(espace, nom="tarif-echantillon.xlsx")
    mauvaise = correspondance_base()
    mauvaise["feuilles"][0]["colonnes"]["prix"] = "C"
    corr = fabriquer_correspondance(espace / "corr.json", mauvaise)
    refus_json(capsys, "La correspondance ne tient pas", "prix", "importer",
               str(tarif), "--correspondance", str(corr), "--json")
    assert not (espace / "ressources" / "prix" / ".correspondances"
                / "tarif-echantillon.xlsx.json").exists()
    assert etat_json(capsys)["sources"] == []
    # 25 lignes dont 3 au prix « NC » : importées sauf les 3
    lignes = [["REP%02d" % i, "Divers", "Repère fictif %02d" % i, "u", 10 + i]
              for i in range(1, 26)]
    for i in (3, 8, 13):
        lignes[i][4] = "NC"
    tarif_nc = deposer_tarif(espace, nom="tarif-nc.xlsx", lignes=lignes)
    corr_nc = fabriquer_correspondance(espace / "corr-nc.json")
    code, donnees = run_json(capsys, "prix", "importer", str(tarif_nc),
                             "--correspondance", str(corr_nc), "--json")
    assert code == 0
    assert donnees["importes"] == 22
    assert donnees["ignorees"]["motifs"]["prix non numérique"] == 3


# ---------------------------------------------------------------------------
# 9. Prix nul, négatif, unité inconnue
# ---------------------------------------------------------------------------

def test_prix_nul_negatif_unite_inconnue(espace, capsys):
    """Lignes à prix nul, négatif ou unité inconnue : ignorées, jamais cherchables."""
    lignes = [["VIS%02d" % i, "Quincaillerie", "Vis autoperceuse %02d" % i,
               "u", 1 + i / 10] for i in range(1, 18)]
    lignes += [
        ["BUT1", "Quincaillerie", "Butoir de fin de course", "u", 0],
        ["RAL1", "Quincaillerie", "Rallonge défectueuse", "u", -5],
        ["ANN1", "Quincaillerie", "Anneau de suspension", "sacoche", 3],
    ]
    tarif = deposer_tarif(espace, lignes=lignes)
    corr = fabriquer_correspondance(espace / "corr.json")
    donnees = importer_tarif_base(capsys, tarif, corr)
    assert donnees["importes"] == 17
    assert donnees["ignorees"]["motifs"] == {"prix nul ou négatif": 2,
                                             "unité inconnue": 1}
    for texte in ("butoir", "rallonge", "anneau"):
        code, donnees = run_json(capsys, "prix", "chercher", texte, "--json")
        assert code == 0
        assert donnees["resultats"] == [], texte


# ---------------------------------------------------------------------------
# 10. Unité commune et quantité tarifée
# ---------------------------------------------------------------------------

def test_unite_commune_quantite_tarifee(espace, capsys):
    """Sans colonne d'unité : l'unité commune et la quantité tarifée s'appliquent."""
    tarif = deposer_tarif(espace, nom="tarif-fourreau.xlsx")
    corr = fabriquer_correspondance(espace / "corr.json", correspondance_base(
        onglet="Feuil1", ligne_entete=1,
        colonnes={"designation": "A", "prix": "B"},
        unite="m", quantite_tarifee=100))
    # on remplace le classeur par une grille en-tête ligne 1
    fabriquer_grille(tarif, ("Désignation", "Prix"),
                     [["Fourreau TPC rouge ø40", 85]])
    donnees = importer_tarif_base(capsys, tarif, corr)
    assert donnees["importes"] == 1
    code, donnees = run_json(capsys, "prix", "chercher", "fourreau", "--json")
    assert code == 0
    assert len(donnees["resultats"]) == 1
    r = donnees["resultats"][0]
    assert r["unite"] == "m"
    assert r["unite_origine"] == "m"
    assert r["quantite_tarifee"] == 100
    assert r["prix_ht"] == 85.0
    assert r["prix_unitaire_ht"] == 0.85


# ---------------------------------------------------------------------------
# 11. Dates et alerte d'âge
# ---------------------------------------------------------------------------

def test_dates_et_alerte_age(espace, capsys):
    """Date par colonne, par défaut du fichier, et alerte au-delà de 365 jours."""
    d10 = date.today() - timedelta(days=10)
    d20 = date.today() - timedelta(days=20)
    # colonne date : chaque ligne porte sa date
    dates = deposer_tarif(espace, nom="tarif-dates.xlsx")
    fabriquer_grille(dates, ("Désignation", "Prix", "Date"),
                     [["Sonde de température", 45, d10],
                      ["Coffret étanche", 60, d20.strftime("%d/%m/%Y")]],
                     onglet="Produits")
    corr_dates = fabriquer_correspondance(espace / "corr-dates.json",
                                          correspondance_base(
                                              onglet="Produits", ligne_entete=1,
                                              colonnes={"designation": "A",
                                                        "prix": "B", "date": "C"},
                                              unite="u", date_tarif=None))
    donnees = importer_tarif_base(capsys, dates, corr_dates)
    assert donnees["date_tarif"] == d20.isoformat()  # la plus ancienne importée
    code, donnees = run_json(capsys, "prix", "chercher", "sonde", "--json")
    assert code == 0
    assert donnees["resultats"][0]["origine_date"] == "colonne"
    assert donnees["resultats"][0]["date_tarif"] == d10.isoformat()
    code, donnees = run_json(capsys, "prix", "chercher", "coffret", "--json")
    assert donnees["resultats"][0]["origine_date"] == "colonne"
    assert donnees["resultats"][0]["date_tarif"] == d20.isoformat()
    # ni colonne date ni date_tarif : la date du fichier
    sans_date = deposer_tarif(espace, nom="tarif-cadre.xlsx",
                              lignes=[["CAD1", "Divers", "Cadre de fixation",
                                       "u", 7]])
    corr_sans = fabriquer_correspondance(espace / "corr-cadre.json",
                                         correspondance_base(date_tarif=None))
    donnees = importer_tarif_base(capsys, sans_date, corr_sans)
    assert donnees["origine_date"] == "date du fichier"
    code, donnees = run_json(capsys, "prix", "chercher", "cadre", "--json")
    assert donnees["resultats"][0]["origine_date"] == "date du fichier"
    assert donnees["resultats"][0]["date_tarif"] == date.today().isoformat()
    # tarif ancien : alerte, sans blocage
    ancien = deposer_tarif(espace, nom="tarif-ancien.xlsx",
                           lignes=[["PRSE1", "Appareillage",
                                    "Prise étanche extérieure", "u", 12.5]])
    corr_ancien = fabriquer_correspondance(
        espace / "corr-ancien.json",
        correspondance_base(date_tarif=(date.today() - timedelta(days=400))
                            .isoformat()))
    code, donnees = run_json(capsys, "prix", "importer", str(ancien),
                             "--correspondance", str(corr_ancien), "--json")
    assert code == 0
    assert "plus de 12 mois" in donnees["alerte"]
    etat = etat_json(capsys)
    source = [s for s in etat["sources"] if s["fichier"] == "tarif-ancien.xlsx"][0]
    assert "plus de 12 mois" in source["alerte"]
    code, donnees = run_json(capsys, "prix", "chercher", "étanche", "--json")
    assert code == 0
    r = [r for r in donnees["resultats"]
         if r["source"]["fichier"] == "tarif-ancien.xlsx"][0]
    assert "plus de 12 mois" in r["alerte"]


# ---------------------------------------------------------------------------
# 12. CSV en cp1252, séparateur « ; », virgule décimale
# ---------------------------------------------------------------------------

def test_import_csv_cp1252(espace, capsys):
    """CSV point-virgule cp1252 avec virgule décimale : importé, onglet None."""
    contenu = "\n".join([
        "Réf.;Désignation;U;Prix net HT",
        "R2V3G25;Câble U1000 R2V 3G2,5;100 m;112,5",
        "PRISE16;Prise de courant 16 A;Pce;4,2",
    ])
    tarif = espace / "ressources" / "prix" / "tarif-exemple.csv"
    tarif.parent.mkdir(parents=True, exist_ok=True)
    tarif.write_text(contenu, encoding="cp1252")
    corr = fabriquer_correspondance(espace / "corr.json", correspondance_base(
        onglet=None, ligne_entete=1,
        colonnes={"designation": "B", "prix": "D", "reference": "A",
                  "unite": "C"}))
    donnees = importer_tarif_base(capsys, tarif, corr)
    assert donnees["importes"] == 2
    code, donnees = run_json(capsys, "prix", "chercher", "câble 3x2,5", "--json")
    assert code == 0
    trouves = [r for r in donnees["resultats"]
               if r["source"]["fichier"] == "tarif-exemple.csv"]
    assert len(trouves) == 1
    r = trouves[0]
    assert r["source"]["onglet"] is None
    assert r["prix_ht"] == 112.5
    assert r["quantite_tarifee"] == 100
    assert r["prix_unitaire_ht"] == 1.125


# ---------------------------------------------------------------------------
# 13. Ancien bordereau (.xls)
# ---------------------------------------------------------------------------

def test_import_ancien_bordereau_dpgf(espace, capsys):
    """Le bordereau d'exemple s'importe : la ligne 2.1 seulement, le reste en
    « sans prix »."""
    bordereau = espace / "ressources" / "prix" / "dpgf-exemple.xls"
    bordereau.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(chemin_fixture("dpgf-exemple.xls"), bordereau)
    corr = fabriquer_correspondance(espace / "corr.json", {
        "prix_ht": True, "nature": "vente_fourni_pose",
        "feuilles": [{"onglet": "DPGF Lot 02", "ligne_entete": 3,
                      "colonnes": {"designation": "B", "prix": "E", "unite": "C"}}],
    })
    donnees = importer_tarif_base(capsys, bordereau, corr)
    assert donnees["importes"] == 1
    assert donnees["ignorees"]["total"] == 5
    assert donnees["ignorees"]["motifs"] == {"sans prix": 5}
    code, donnees = run_json(capsys, "prix", "chercher", "tableau", "--json")
    assert code == 0
    assert len(donnees["resultats"]) == 1
    r = donnees["resultats"][0]
    assert r["designation"] == "Tableau électrique général"
    assert r["prix_ht"] == 1850.0
    assert r["unite"] == "u"
    assert r["nature"] == "vente_fourni_pose"
    assert r["fournisseur"] is None
    assert r["source"] == {"fichier": "dpgf-exemple.xls", "onglet": "DPGF Lot 02",
                           "ligne": 4}


# ---------------------------------------------------------------------------
# 14. État de la base
# ---------------------------------------------------------------------------

def test_etat_base(espace, capsys):
    """etat : base absente sans création, puis à jour, modifié, introuvable."""
    tarif = deposer_tarif(espace)
    etat = etat_json(capsys)
    assert etat["prix"] == 0
    assert etat["sources"] == []
    assert etat["a_importer"] == ["tarif-exemple.xlsx"]
    assert not (espace / "ressources" / ".index").exists()
    corr = fabriquer_correspondance(espace / "corr.json")
    importer_tarif_base(capsys, tarif, corr)
    etat = etat_json(capsys)
    source = etat["sources"][0]
    assert source["fichier"] == "tarif-exemple.xlsx"
    assert source["onglets"] == ["Tarif"]
    assert source["etat"] == "à jour"
    assert source["prix"] == 4
    assert source["ignorees"] == 2
    assert source["nature"] == "achat_fourniture"
    assert source["fournisseur"] == FOURNISSEUR
    assert source["alerte"] is None
    assert source["date_tarif"] == (date.today() - timedelta(days=30)).isoformat()
    # fichier modifié
    modifie = [list(ligne) for ligne in LIGNES_BASE]
    modifie[0][4] = 118.0
    fabriquer_tarif(tarif, lignes=modifie)
    etat = etat_json(capsys)
    assert etat["sources"][0]["etat"] == "modifié depuis l'import"
    code, donnees = run_json(capsys, "prix", "chercher", "câble 3x2,5", "--json")
    assert code == 0
    r = [r for r in donnees["resultats"]
         if r["designation"] == "Câble U1000 R2V 3G2,5"][0]
    assert r["source_modifiee"] is True
    assert r["prix_ht"] == 112.5   # les prix importés ne bougent pas seuls
    # fichier supprimé
    tarif.unlink()
    etat = etat_json(capsys)
    assert etat["sources"][0]["etat"] == "introuvable"


# ---------------------------------------------------------------------------
# 15. Import --tout
# ---------------------------------------------------------------------------

def test_import_tout(espace, capsys):
    """--tout réimporte les fichiers à correspondance, liste les autres."""
    a = deposer_tarif(espace, nom="tarif-a.xlsx")
    b = deposer_tarif(espace, nom="tarif-b.xlsx")
    c = deposer_tarif(espace, nom="tarif-c.xlsx")
    corr = fabriquer_correspondance(espace / "corr.json")
    importer_tarif_base(capsys, a, corr)
    importer_tarif_base(capsys, b, corr)
    code, donnees = run_json(capsys, "prix", "importer", "--tout", "--json")
    assert code == 0
    assert {e["fichier"] for e in donnees["fichiers"]} == {"tarif-a.xlsx",
                                                           "tarif-b.xlsx"}
    assert all(e["ok"] is True for e in donnees["fichiers"])
    assert donnees["sans_correspondance"] == ["tarif-c.xlsx"]
    etat = etat_json(capsys)
    assert etat["prix"] == 8   # réimportés et remplacés, pas de doublons
    # --tout avec un fichier : erreur d'usage
    refus_texte(capsys, "--tout s'utilise seul", "prix", "importer", "--tout",
                str(a))
    # plus aucune correspondance : code 1
    shutil.rmtree(espace / "ressources" / "prix" / ".correspondances")
    assert main(["prix", "importer", "--tout", "--json"]) == 1
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 16. base indexer exclut ressources/prix/
# ---------------------------------------------------------------------------

def test_base_indexer_exclut_prix(espace, monkeypatch, capsys):
    """Le tarif déposé n'entre pas dans la base documentaire ; le reste oui."""
    monkeypatch.delenv("REMPORTE_BASE", raising=False)
    (espace / "ressources" / "notes-reunion.md").write_text(
        "Réunion de chantier fictive.\n", encoding="utf-8")
    deposer_tarif(espace, nom="tarif-chimere.xlsx",
                  lignes=[["POUL1", "Accessoires", "Poulie Chimere ø100",
                           "u", 15]])
    assert main(["base", "indexer"]) == 0
    capsys.readouterr()
    assert main(["base", "chercher", "réunion"]) == 0
    assert "notes-reunion" in capsys.readouterr().out
    # le mot qui n'existe que dans le tarif n'est pas trouvé
    assert main(["base", "chercher", "chimere"]) == 0
    sortie = capsys.readouterr().out
    assert "Chimere" not in sortie
    assert "Aucun passage" in sortie


# ---------------------------------------------------------------------------
# 17. Atomicité du réimport refusé
# ---------------------------------------------------------------------------

def test_atomicite_reimport_refuse(espace, capsys):
    """Un réimport refusé (échantillon) laisse les anciens prix cherchables."""
    tarif = deposer_tarif(espace)
    corr = fabriquer_correspondance(espace / "corr.json")
    importer_tarif_base(capsys, tarif, corr)
    # version modifiée : la colonne prix contient du texte → échantillon refusé
    casse = [[ref, famille, designation, unite, designation]
             for ref, famille, designation, unite, _prix in LIGNES_BASE]
    fabriquer_tarif(tarif, lignes=casse)
    refus_json(capsys, "La correspondance ne tient pas", "prix", "importer",
               str(tarif), "--json")
    code, donnees = run_json(capsys, "prix", "chercher", "prise", "--json")
    assert code == 0
    assert len(donnees["resultats"]) == 1
    assert donnees["resultats"][0]["prix_ht"] == 4.2


# ---------------------------------------------------------------------------
# 18. Hors d'un espace de travail
# ---------------------------------------------------------------------------

def test_hors_espace(tmp_path, monkeypatch, capsys):
    """Les commandes prix hors espace : message de la spec, code 1, JSON d'erreur."""
    tarif = fabriquer_tarif(tmp_path / "tarif-exemple.xlsx")
    monkeypatch.chdir(tmp_path)
    for argv in (["prix", "importer", str(tarif)], ["prix", "etat"],
                 ["prix", "chercher", "prise"]):
        assert main(argv) == 1
        err = capsys.readouterr().err
        assert "Pas d'espace de travail ici" in err
        assert "ressources/prix/" in err
        assert main(argv + ["--json"]) == 1
        donnees = json.loads(capsys.readouterr().out)
        assert donnees["ok"] is False
        assert "Pas d'espace de travail ici" in donnees["erreur"]


# ---------------------------------------------------------------------------
# 19. Sorties texte lisibles
# ---------------------------------------------------------------------------

def test_sorties_texte(espace, capsys):
    """Sans --json : sorties lisibles, sans trace Python, source citée."""
    tarif = deposer_tarif(espace)
    corr = fabriquer_correspondance(espace / "corr.json")
    assert main(["prix", "importer", str(tarif), "--correspondance", str(corr)]) == 0
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert "tarif-exemple.xlsx" in out
    # état texte : sources et fichiers à importer
    deposer_tarif(espace, nom="autre-tarif.xlsx",
                  lignes=[["N1", "Divers", "Article nouveau", "u", 5]])
    assert main(["prix", "etat"]) == 0
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert "tarif-exemple.xlsx" in out
    assert "autre-tarif.xlsx" in out
    # recherche texte : la source (fichier, ligne) est citée
    assert main(["prix", "chercher", "câble 3x2,5"]) == 0
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert "tarif-exemple.xlsx" in out
    assert "ligne" in out


# ---------------------------------------------------------------------------
# 20. Lot tarifié à la pièce
# ---------------------------------------------------------------------------

def test_lot_de_50_tarifie_a_la_piece(espace, capsys):
    """« lot de 50 » en U, sans quantité tarifée : prix à la pièce,
    cellule d'origine gardée."""
    tarif = deposer_tarif(espace, nom="tarif-lot.xlsx", lignes=[
        ["INT50", "Appareillage", "Interrupteur va-et-vient blanc lot de 50", "U", 370.91],
    ])
    corr = fabriquer_correspondance(espace / "corr.json")
    assert importer_tarif_base(capsys, tarif, corr)["importes"] == 1
    code, donnees = run_json(capsys, "prix", "chercher", "interrupteur", "--json")
    assert code == 0
    resultat, = donnees["resultats"]
    assert resultat["unite"] == "u"
    assert resultat["unite_origine"] == "U"
    assert resultat["quantite_tarifee"] == 50
    assert resultat["prix_ht"] == 370.91
    assert resultat["prix_unitaire_ht"] == 7.4182
    code, donnees = run_json(capsys, "prix", "chercher", "interrupteur",
                             "--unite", "u", "--json")
    assert [r["reference"] for r in donnees["resultats"]] == ["INT50"]


def test_boite_de_100_en_paquet_tarifee_a_la_piece(espace, capsys):
    """« boîte de 100 » en PK : unité u, quantité 100, prix à la pièce."""
    tarif = deposer_tarif(espace, nom="tarif-boite.xlsx", lignes=[
        ["DOM100", "Appareillage", "Boîte de 100 dominos", "PK", 12],
    ])
    corr = fabriquer_correspondance(espace / "corr.json")
    assert importer_tarif_base(capsys, tarif, corr)["importes"] == 1
    code, donnees = run_json(capsys, "prix", "chercher", "dominos", "--json")
    assert code == 0
    resultat, = donnees["resultats"]
    assert resultat["unite"] == "u"
    assert resultat["unite_origine"] == "PK"
    assert resultat["quantite_tarifee"] == 100
    assert resultat["prix_ht"] == 12
    assert resultat["prix_unitaire_ht"] == 0.12


def test_lot_avec_quantite_tarifee_inchange(espace, capsys):
    """Une quantité déjà donnée (colonne QT, ou portée par l'unité) : rien ne change."""
    tarif = deposer_tarif(espace, nom="tarif-lot-qt.xlsx", lignes=[
        ["CTC10", "Appareillage", "Contacteur lot de 50", "PK", 60, 10],
        ["CTC11", "Appareillage", "Contacteur lot de 50", "10 PK", 60, None],
    ], entete=(*ENTETE_BASE, "QT"))
    corr = fabriquer_correspondance(espace / "corr.json", correspondance_base(
        colonnes={"designation": "C", "prix": "E", "reference": "A", "unite": "D",
                  "famille": "B", "quantite_tarifee": "F"}))
    assert importer_tarif_base(capsys, tarif, corr)["importes"] == 2
    code, donnees = run_json(capsys, "prix", "chercher", "contacteur", "--json")
    assert code == 0
    assert [(r["unite"], r["quantite_tarifee"], r["prix_ht"], r["prix_unitaire_ht"])
            for r in donnees["resultats"]] == [("paquet", 10, 60, 6.0)] * 2
    assert sorted(r["unite_origine"] for r in donnees["resultats"]) == ["10 PK", "PK"]


def test_lot_de_1_et_sans_de_inchanges(espace, capsys):
    """« lot de 1 » et « Boite 100 … » sans « de » : rien ne change."""
    tarif = deposer_tarif(espace, nom="tarif-lot-1.xlsx", lignes=[
        ["EMB1", "Appareillage", "Lot de 1 embout", "LOT", 3.1],
        ["JBL100", "Appareillage", "Boite 100 jbolts", "PK", 9],
    ])
    corr = fabriquer_correspondance(espace / "corr.json")
    assert importer_tarif_base(capsys, tarif, corr)["importes"] == 2
    code, donnees = run_json(capsys, "prix", "chercher", "embout jbolts", "--json")
    assert code == 0
    par_reference = {r["reference"]: r for r in donnees["resultats"]}
    assert {ref: (r["unite"], r["quantite_tarifee"], r["prix_unitaire_ht"])
            for ref, r in par_reference.items()} == {
        "EMB1": ("lot", 1, 3.1), "JBL100": ("paquet", 1, 9.0)}



def test_lot_note_x50_en_fin_de_designation(espace, capsys):
    """« … 16A x50 » en `U` : un lot de 50 ; « goulotte 100x50 » et le calibre « x160 »
    restent à la pièce."""
    tarif = deposer_tarif(espace, nom="tarif-x50.xlsx", lignes=[
        ["PC50", "Appareillage", "Prise double 2P+T 16A x50", "U", 1232.96],
        ["GOU", "Goulottes", "Goulotte 100x50", "U", 12.5],
        ["CAB", "Appareillage", "Prise 2P+T x 2", "U", 8.0],
        ["ROT", "Appareillage", "Commande rotative x160", "U", 165.59],
    ])
    corr = fabriquer_correspondance(espace / "corr.json")
    assert importer_tarif_base(capsys, tarif, corr)["importes"] == 4
    code, donnees = run_json(capsys, "prix", "chercher", "prise goulotte rotative", "--json")
    assert code == 0
    assert {r["reference"]: (r["unite"], r["quantite_tarifee"], r["prix_unitaire_ht"])
            for r in donnees["resultats"]} == {
        "PC50": ("u", 50, 24.6592), "GOU": ("u", 1, 12.5), "CAB": ("u", 1, 8.0),
        "ROT": ("u", 1, 165.59)}

# ---------------------------------------------------------------------------
# 21. Recherche : références à tiret et sections seules
# ---------------------------------------------------------------------------

LIGNES_CONDUCTEURS = [
    ["H07VU15", "Câbles", "Câble H07V-U 1,5 mm²", "m", 1.1],
    ["H07VR15", "Câbles", "Câble H07V-R 1,5 mm²", "m", 1.05],
    ["U1000R2V3G15", "Câbles", "Câble U1000 R2V 3G1,5", "m", 2.4],
    ["U1000R2V3G25", "Câbles", "Câble U1000 R2V 3G2,5", "m", 3.1],
]


def importer_conducteurs(espace, capsys) -> list[str]:
    """Importe les câbles fictifs ci-dessus et rend leurs désignations."""
    tarif = deposer_tarif(espace, nom="tarif-conducteurs.xlsx", lignes=LIGNES_CONDUCTEURS)
    corr = fabriquer_correspondance(espace / "corr.json")
    assert importer_tarif_base(capsys, tarif, corr)["importes"] == len(LIGNES_CONDUCTEURS)
    return [ligne[2] for ligne in LIGNES_CONDUCTEURS]


def test_chercher_reference_a_tiret(espace, capsys):
    """« H07V-U » cherche la phrase « h07v u » : le H07V-R ne remonte plus."""
    designations = importer_conducteurs(espace, capsys)
    code, donnees = run_json(capsys, "prix", "chercher", "H07V-U", "--json")
    assert code == 0
    assert [r["designation"] for r in donnees["resultats"]] == [designations[0]]
    code, donnees = run_json(capsys, "prix", "chercher", "h07v-r", "--json")
    assert [r["designation"] for r in donnees["resultats"]] == [designations[1]]
    # « U1000-R2V » : phrase des deux parties
    code, donnees = run_json(capsys, "prix", "chercher", "U1000-R2V", "--json")
    assert {r["designation"] for r in donnees["resultats"]} == set(designations[2:])


def test_chercher_section_seule(espace, capsys):
    """« 1,5 » rend les trois câbles en 1,5 mm², le 3G1,5 par sa section indexée ;
    « 3G1,5 » rend le U1000 R2V 3G1,5 en tête."""
    designations = importer_conducteurs(espace, capsys)
    code, donnees = run_json(capsys, "prix", "chercher", "1,5", "--json")
    assert code == 0
    assert {r["designation"] for r in donnees["resultats"]} == set(designations[:3])
    code, donnees = run_json(capsys, "prix", "chercher", "2.5", "--json")
    assert {r["designation"] for r in donnees["resultats"]} == {designations[3]}
    code, donnees = run_json(capsys, "prix", "chercher", "3G1,5", "--json")
    assert [r["designation"] for r in donnees["resultats"]] == [designations[2]]
