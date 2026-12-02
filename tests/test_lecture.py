"""Tests de remporte.lecture : conversion et décompression."""

from __future__ import annotations

import warnings
import zipfile
from pathlib import Path

import pytest
from conftest import (
    ecrire_pdf,
    fabriquer_docx,
    fabriquer_ods,
    fabriquer_pptx,
    fabriquer_xlsx,
    fabriquer_zip,
)

from remporte.lecture import convertir, decompresser


def test_decompresser_zip_simple(tmp_path: Path):
    source = fabriquer_zip(
        tmp_path / "DCE.zip",
        {"RC.pdf": b"%PDF-faux", "sous/cctp.docx": b"PK-faux"},
    )
    fichiers = decompresser(source, tmp_path / "dce")
    noms = [f.relative_to(tmp_path / "dce").as_posix() for f in fichiers]
    assert "RC.pdf" in noms
    assert "sous/cctp.docx" in noms


def test_decompresser_nom_utf8_non_declare(tmp_path: Path):
    """Zip de plateforme d'achat : noms en UTF-8 sans le drapeau qui le dit."""
    vrai = "DCE Tvx généraux/RC.txt".encode("utf-8")
    substitut = bytes(b if b < 0x80 else ord("x") for b in vrai)  # même longueur, ASCII
    archive = tmp_path / "dce.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(substitut.decode("ascii"), "Règlement de la consultation")
    # Noms ASCII : pas de drapeau UTF-8 ; on y glisse les octets UTF-8 réels.
    archive.write_bytes(archive.read_bytes().replace(substitut, vrai))
    with zipfile.ZipFile(archive) as zf:
        assert not zf.infolist()[0].flag_bits & 0x800
    fichiers = decompresser(archive, tmp_path / "dce")
    assert [f.relative_to(tmp_path / "dce").as_posix() for f in fichiers] == ["DCE Tvx généraux/RC.txt"]


def test_decompresser_zip_dans_zip(tmp_path: Path):
    source = fabriquer_zip(
        tmp_path / "DCE.zip",
        {"RC.pdf": b"%PDF-faux"},
        zips_internes={"lot2.zip": {"DQE.xls": "bordereau"}},
    )
    fichiers = decompresser(source, tmp_path / "dce")
    noms = [f.name for f in fichiers]
    assert "DQE.xls" in noms
    assert not list((tmp_path / "dce").rglob("*.zip")), "le zip interne disparaît"


def test_decompresser_bloque_zip_slip(tmp_path: Path):
    source = tmp_path / "malin.zip"
    with zipfile.ZipFile(source, "w") as zf:
        zf.writestr("ok.txt", "bon")
        zf.writestr("../malin.txt", "méchant")
        zf.writestr("/absolu.txt", "méchant")
    fichiers = decompresser(source, tmp_path / "dce")
    noms = [f.name for f in fichiers]
    assert noms == ["ok.txt"]
    assert not (tmp_path / "malin.txt").exists()


def test_decompresser_dossier(tmp_path: Path):
    source = tmp_path / "DCE"
    source.mkdir()
    (source / "RC.txt").write_text("reglement", encoding="utf-8")
    fichiers = decompresser(source, tmp_path / "dce")
    assert [f.name for f in fichiers] == ["RC.txt"]


def test_decompresser_signale_7z(tmp_path: Path, capsys):
    source = tmp_path / "DCE.zip"
    with zipfile.ZipFile(source, "w") as zf:
        zf.writestr("pieces/ancien.7z", b"7z\x27\xa1\xbc")
    fichiers = decompresser(source, tmp_path / "dce")
    assert any(f.suffix == ".7z" for f in fichiers)
    assert "7z" in capsys.readouterr().err


def test_decompresser_ecarte_les_parasites_d_un_zip(tmp_path: Path):
    """Verrous Office, Thumbs.db, desktop.ini et AppleDouble ne sortent jamais
    d'un zip, pas plus que les parasites macOS déjà écartés."""
    source = fabriquer_zip(tmp_path / "DCE.zip", {
        "RC.txt": "Règlement de la consultation",
        "~$CCTP.docx": "verrou office",
        "~$DPGF.xlsx": "verrou office",
        "Thumbs.db": "vignettes windows",
        "desktop.ini": "[.ShellClassInfo]",
        "sous/._CCTP.pdf": "%PDF-faux",
        ".DS_Store": "bud1",
        "__MACOSX/._RC.txt": "appledouble",
    })
    fichiers = decompresser(source, tmp_path / "dce")
    assert [f.relative_to(tmp_path / "dce").as_posix() for f in fichiers] == ["RC.txt"]
    sur_disque = {p.relative_to(tmp_path / "dce").as_posix()
                  for p in (tmp_path / "dce").rglob("*") if p.is_file()}
    assert sur_disque == {"RC.txt"}


def test_decompresser_ecarte_les_parasites_d_un_dossier(tmp_path: Path):
    """Même écart d'un DCE fourni en dossier : rien n'est copié dans le
    dossier de réponse."""
    source = tmp_path / "DCE"
    (source / "sous").mkdir(parents=True)
    (source / "RC.txt").write_text("Règlement de la consultation", encoding="utf-8")
    (source / "~$CCTP.docx").write_text("verrou office", encoding="utf-8")
    (source / "~$DPGF.xlsx").write_text("verrou office", encoding="utf-8")
    (source / "Thumbs.db").write_text("vignettes windows", encoding="utf-8")
    (source / "desktop.ini").write_text("[.ShellClassInfo]", encoding="utf-8")
    (source / ".DS_Store").write_text("bud1", encoding="utf-8")
    (source / "sous" / "._CCTP.pdf").write_bytes(b"%PDF-faux")
    # cible ≠ « dce » : sur un système de fichiers insensible à la casse,
    # « DCE » et « dce » seraient le même chemin.
    fichiers = decompresser(source, tmp_path / "sortie")
    assert [f.name for f in fichiers] == ["RC.txt"]
    sur_disque = {p.name for p in (tmp_path / "sortie").rglob("*") if p.is_file()}
    assert sur_disque == {"RC.txt"}


def test_convertir_pdf(tmp_path: Path):
    piece = ecrire_pdf(tmp_path / "RC.pdf", [
        "Reglement de consultation du marche d'assistance"
        "\nArticle 1 - objet : assister la maitrise d'ouvrage",
        "Article 2 - contenu du dossier de consultation"
        "\nLe dossier comprend le reglement, le CCTP et le CCAP.",
    ])
    conversion = convertir(piece)
    assert conversion.statut == "ok"
    assert conversion.pages == 2
    assert "<!-- page 2 -->" in conversion.texte
    assert "objet" in conversion.texte and "Article 2" in conversion.texte


def test_convertir_pdf_scanne_est_vide(tmp_path: Path):
    piece = ecrire_pdf(tmp_path / "scan.pdf", ["", ""])
    conversion = convertir(piece)
    assert conversion.statut == "vide"
    assert conversion.pages == 2
    assert "scanné" in conversion.motif
    assert conversion.texte == ""


def test_convertir_docx(tmp_path: Path):
    piece = fabriquer_docx(tmp_path / "rc.docx")
    conversion = convertir(piece)
    assert conversion.statut == "ok"
    assert "# Règlement de consultation" in conversion.texte
    assert "- Le critère" in conversion.texte
    assert "**doit**" in conversion.texte
    assert "| Critère | Pondération |" in conversion.texte
    assert "| --- | --- |" in conversion.texte


def test_convertir_xlsx(tmp_path: Path):
    piece = fabriquer_xlsx(tmp_path / "bpu.xlsx")
    conversion = convertir(piece)
    assert conversion.statut == "ok"
    assert "## Feuille BPU" in conversion.texte
    assert "## Feuille DQE" in conversion.texte
    assert "| Désignation | Quantité | Prix |" in conversion.texte


@pytest.mark.parametrize("lecteur", ["conversion", "apercu"])
def test_lire_xlsx_sans_avertissement_extension(tmp_path: Path, lecteur: str):
    from openpyxl import Workbook
    from openpyxl.worksheet.datavalidation import DataValidation

    from remporte.prix import apercu

    original = tmp_path / "original.xlsx"
    classeur = Workbook()
    feuille = classeur.active
    feuille.append(["Désignation", "Tarif"])
    feuille.append(["Article fictif", 12.5])
    validation = DataValidation(type="decimal", operator="greaterThan", formula1="0")
    feuille.add_data_validation(validation)
    validation.add("B2")
    classeur.save(original)

    piece = tmp_path / "extensions.xlsx"
    # openpyxl écrit la validation standard. Ces extensions Excel déclenchent ses avertissements.
    extensions = (
        b'<extLst><ext uri="{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}"/>'
        b'<ext uri="{00000000-0000-0000-0000-000000000000}"/></extLst>'
    )
    with zipfile.ZipFile(original) as source, zipfile.ZipFile(piece, "w") as cible:
        for nom in source.namelist():
            contenu = source.read(nom)
            if nom == "xl/worksheets/sheet1.xml":
                contenu = contenu.replace(b"</worksheet>", extensions + b"</worksheet>")
            cible.writestr(nom, contenu)

    with warnings.catch_warnings(record=True) as avertissements:
        warnings.simplefilter("always", UserWarning)
        if lecteur == "conversion":
            conversion = convertir(piece)
            assert conversion.statut == "ok"
            assert "Article fictif" in conversion.texte
        else:
            donnees = apercu(tmp_path, piece, 15)
            assert donnees["feuilles"][0]["colonnes_candidates"]["prix"] == "B"
    assert avertissements == []


def test_convertir_ods(tmp_path: Path):
    piece = fabriquer_ods(tmp_path / "bpu.ods")
    conversion = convertir(piece)
    assert conversion.statut == "ok"
    assert "## Feuille Feuille1" in conversion.texte
    assert "Prestation X" in conversion.texte


def test_convertir_pptx(tmp_path: Path):
    piece = fabriquer_pptx(tmp_path / "presentation.pptx")
    conversion = convertir(piece)
    assert conversion.statut == "ok"
    assert "## Diapositive 1" in conversion.texte
    assert "Créée en 2010" in conversion.texte


def test_convertir_txt_et_csv(tmp_path: Path):
    (tmp_path / "a.txt").write_text("Bonjour\nDCE\n", encoding="utf-8")
    texte = convertir(tmp_path / "a.txt")
    assert texte.statut == "ok" and "Bonjour" in texte.texte
    (tmp_path / "b.csv").write_text("a;b\n1;2\n", encoding="utf-8")
    csv_conv = convertir(tmp_path / "b.csv")
    assert "| a | b |" in csv_conv.texte


def test_convertir_fichier_vide(tmp_path: Path):
    piece = tmp_path / "vide.txt"
    piece.write_text("", encoding="utf-8")
    conversion = convertir(piece)
    assert conversion.statut == "vide"


def test_convertir_format_inconnu(tmp_path: Path):
    piece = tmp_path / "logo.png"
    piece.write_bytes(b"\x89PNG")
    conversion = convertir(piece)
    assert conversion.statut == "non_pris_en_charge"


def test_convertir_docx_corrompu_ne_leve_pas(tmp_path: Path):
    piece = tmp_path / "casse.docx"
    piece.write_bytes(b"pas un zip")
    conversion = convertir(piece)
    assert conversion.statut == "illisible"
    assert conversion.motif
