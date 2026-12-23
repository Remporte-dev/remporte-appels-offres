"""Les lignes masquées ou filtrées de la pièce de l'acheteur sont signalées au relevé.

Une ligne masquée dans le bordereau (masquée à la main, filtrée, ou repliée dans un
plan) peut être un poste que l'acheteur attend chiffré. `chiffrage preparer` relève le
poste comme les autres, laisse le total inchangé et ajoute une alerte
« Ligne N : ligne masquée dans la pièce de l'acheteur. », sans recopier la ligne.

La lecture rapide des valeurs ne donne pas cet état : il se lit dans les balises
`<row>` de l'onglet (`prix._lignes_masquees`). Seuls `.xlsx` et `.xlsm` sont couverts ;
`.csv`, `.xls` et `.ods` n'ont pas de détection. Les classeurs sont fabriqués par
openpyxl (données fictives).
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from openpyxl import load_workbook
from test_chiffrage_preparer import (
    ONGLET, correspondance, deposer_bordereau, ecrire_json, feuille, lire_postes, preparer,
)
from test_chiffrage_preparer import reponse as reponse

from remporte import prix


def masquer(chemin: Path, *lignes: int, filtrer: bool = False, replier: tuple = ()) -> None:
    """Masque des lignes du bordereau de test ; `filtrer` pose un filtre automatique
    (les lignes écartées par un filtre sont masquées), `replier` les groupes repliés."""
    classeur = load_workbook(chemin)
    feuille_ = classeur[ONGLET]
    for ligne in lignes:
        feuille_.row_dimensions[ligne].hidden = True
    if filtrer:
        feuille_.auto_filter.ref = "A2:G19"
    for ligne in replier:
        feuille_.row_dimensions[ligne].outlineLevel = 1
        feuille_.row_dimensions[ligne].hidden = True
    classeur.save(chemin)


def relever(capsys, dossier: Path, bordereau: Path) -> dict:
    corr = ecrire_json(dossier / "corr-bordereau.json", correspondance(feuilles=[feuille()]))
    code, sortie = preparer(capsys, dossier, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0, sortie
    return sortie


def alertes_masquees(sortie: dict) -> list[str]:
    return [a for a in sortie["alertes"] if "masquée" in a]


def test_ligne_masquee_filtree_ou_repliee_est_signalee_et_le_poste_relevee(
        reponse: Path, capsys):
    bordereau = deposer_bordereau(reponse)
    avant = relever(capsys, reponse, bordereau)
    postes_avant = lire_postes(reponse)["postes"]
    assert alertes_masquees(avant) == []

    # 5 : poste masqué ; 6 : poste filtré (masqué par un filtre automatique) ; 7 : poste
    # replié dans un plan ; 12 : poste pour mémoire masqué ; 4 (chapitre) et 8 (total) :
    # lignes masquées qui ne sont pas des postes.
    masquer(bordereau, 4, 5, 8, 12, filtrer=True, replier=(7,))
    masquer(bordereau, 6)
    apres = relever(capsys, reponse, bordereau)

    assert alertes_masquees(apres) == [
        f"Ligne {n} : ligne masquée dans la pièce de l'acheteur." for n in (5, 6, 7, 12)]
    # Rien d'autre ne change : mêmes postes, mêmes quantités, mêmes autres alertes.
    assert lire_postes(reponse)["postes"] == postes_avant
    assert [a for a in apres["alertes"] if "masquée" not in a] == avant["alertes"]
    for cle in ("postes", "pour_memoire", "chapitres", "totaux", "ignorees", "a_quantifier",
                "unites_inconnues", "prix_imposes"):
        assert apres[cle] == avant[cle], cle
    # Le contenu de la ligne masquée n'est jamais recopié dans l'alerte.
    designations = {p["designation"] for p in postes_avant}
    assert not [a for a in alertes_masquees(apres) if any(d in a for d in designations)]


def test_aucune_alerte_sans_ligne_masquee(reponse: Path, capsys):
    sortie = relever(capsys, reponse, deposer_bordereau(reponse))
    assert alertes_masquees(sortie) == []


def test_une_ligne_masquee_au_dela_de_la_derniere_ligne_n_est_pas_signalee(
        reponse: Path, capsys):
    bordereau = deposer_bordereau(reponse)
    masquer(bordereau, 5, 19)
    # La lecture s'arrête à la dernière ligne demandée : le reste n'est pas parcouru.
    assert prix._lignes_masquees(bordereau, {ONGLET: 10}) == {ONGLET: {5}}
    corr = ecrire_json(reponse / "corr-bordereau.json", correspondance(
        feuilles=[feuille(derniere_ligne=10)]))
    code, sortie = preparer(capsys, reponse, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0
    assert alertes_masquees(sortie) == [
        "Ligne 5 : ligne masquée dans la pièce de l'acheteur."]


def test_la_lecture_des_valeurs_garde_les_lignes_masquees(reponse: Path):
    """`_lire_feuilles` (base des prix comprise) ne change pas : une ligne masquée y
    reste lue comme avant."""
    bordereau = deposer_bordereau(reponse)
    attendu = prix._lire_feuilles(bordereau)[ONGLET].lignes
    masquer(bordereau, 5, 6)
    assert prix._lire_feuilles(bordereau)[ONGLET].lignes == attendu


@pytest.mark.parametrize("nom", ["bordereau.csv", "bordereau.xls", "bordereau.ods"])
def test_les_autres_formats_n_ont_pas_de_detection(tmp_path: Path, nom: str):
    fichier = tmp_path / nom
    fichier.write_bytes(b"inutile")
    assert prix._lignes_masquees(fichier, {"DPGF": 10}) == {}


def test_un_classeur_illisible_ne_donne_aucune_ligne_masquee(tmp_path: Path):
    fichier = tmp_path / "casse.xlsx"
    fichier.write_bytes(b"pas un classeur")
    assert prix._lignes_masquees(fichier, {"DPGF": 10}) == {}


def test_onglet_non_demande_ignore(reponse: Path):
    bordereau = deposer_bordereau(reponse)
    masquer(bordereau, 5)
    assert prix._lignes_masquees(bordereau, {"Autre": 20}) == {}
    assert prix._lignes_masquees(bordereau, {ONGLET: 20}) == {ONGLET: {5}}


@pytest.mark.parametrize("taille", [1, 7, 64, 1 << 20])
def test_balise_coupee_entre_deux_blocs(reponse: Path, monkeypatch, taille: int):
    """Le résultat ne dépend pas de la taille des blocs lus : une balise `<row>` coupée
    en fin de bloc est complétée au bloc suivant."""
    bordereau = deposer_bordereau(reponse)
    masquer(bordereau, 3, 5, 11, 15, filtrer=True)
    monkeypatch.setattr(prix, "_BLOC_LIGNES", taille)
    assert prix._lignes_masquees(bordereau, {ONGLET: 20}) == {ONGLET: {3, 5, 11, 15}}


def archive_avec_lignes(xml: bytes) -> zipfile.ZipFile:
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as archive:
        archive.writestr("xl/worksheets/feuille.xml", xml)
    tampon.seek(0)
    return zipfile.ZipFile(tampon)


def test_balises_prefixees_apostrophes_et_booleen_texte():
    xml = (b'<worksheet><sheetData>'
           b'<x:row r="1"><x:c r="A1"/></x:row>'
           b"<x:row r='2' hidden='1'/>"
           b'<row r="3" hidden="true"><c r="A3"/></row>'
           b'<row r="4" hidden="0"/>'
           b'<row hidden="1"/>'            # sans numéro : la ligne suivante, 5
           b'</sheetData></worksheet>')
    assert prix._masquees_de(archive_avec_lignes(xml), "xl/worksheets/feuille.xml", 100) \
        == {2, 3, 5}
