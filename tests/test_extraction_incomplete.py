"""Extraire un DCE sans perdre de pièces et signaler les fichiers non extraits
(spécification 1.1.1, cas B et C).

Le nom de 300 caractères (`NOM_LONG`) est refusé à l'écriture par Linux, macOS
et Windows (limite de 255 par composant) : aucun monkeypatch pour lui. Le
refus de Windows sur le chemin entier est simulé en faisant lever `open` dans
`remporte.lecture` ; la copie impossible d'un dossier source, en faisant lever
`shutil.copyfile` (par qui passe toute copie de `shutil`).
"""

from __future__ import annotations

import errno
import json
import shutil
from pathlib import Path

import pytest
from conftest import ecrire_pdf, fabriquer_zip

from remporte import lecture
from remporte.cli import main

NOM_LONG = f"Plan-{'a' * 291}.pdf"
MOTIF_LONG = "chemin trop long pour le système"
MOTIF_ABIME = "fichier endommagé dans l'archive"
MOTIF_ILLISIBLE = "archive illisible"
RACCOURCISSEZ = (
    "    Raccourcissez ces noms ou placez l'espace de travail plus près de la "
    "racine du disque, puis relancez remporte init --forcer."
)
MARQUEUR_CRC = b"contenu-a-alterer"
# lister_fichiers rend les chemins triés.
EXTRAITS = ["DCE/Apres.txt", "DCE/RC.txt"]
TEXTE_RC = "Règlement de la consultation (fictif)."
TEXTE_APRES = "Pièce rangée après les fichiers en échec."


def _extraire(source: Path, cible: Path):
    resultat = lecture.decompresser_avec_etat(source, cible)
    assert isinstance(resultat, tuple) and len(resultat) == 3, \
        "decompresser_avec_etat doit rendre (fichiers, complet, non_extraits)"
    return resultat


def _noms(base: Path, fichiers: list[Path]) -> list[str]:
    return [f.relative_to(base).as_posix() for f in fichiers]


def _rang(lignes: list[str], texte: str) -> int:
    assert texte in lignes, f"{texte!r} absent de :\n" + "\n".join(lignes)
    return lignes.index(texte)


def _rang_debut(lignes: list[str], debut: str) -> int:
    """Rang de la première ligne commençant par `debut`."""
    candidats = [i for i, ligne in enumerate(lignes) if ligne.startswith(debut)]
    assert candidats, f"aucune ligne commençant par {debut!r} dans :\n" + "\n".join(lignes)
    return candidats[0]


def _rang_fin(lignes: list[str], fin: str) -> int:
    """Rang de la première ligne finissant par `fin`."""
    candidats = [i for i, ligne in enumerate(lignes) if ligne.endswith(fin)]
    assert candidats, f"aucune ligne finissant par {fin!r} dans :\n" + "\n".join(lignes)
    return candidats[0]


def _ligne_pdf_scan(tmp_path: Path) -> bytes:
    return ecrire_pdf(tmp_path / "modele-scan.pdf", ["", ""]).read_bytes()


def _abimer_crc(archive: Path) -> Path:
    """Altère les octets d'un membre stocké sans compression : son CRC ne correspond plus."""
    avant = archive.read_bytes()
    assert avant.count(MARQUEUR_CRC) == 1
    archive.write_bytes(avant.replace(MARQUEUR_CRC, b"contenu-b-alterer"))
    return archive


def _zip_deux_fichiers_perdus(chemin: Path, pdf: bytes) -> Path:
    """DCE zippé : deux membres ne sortiront pas, entre trois membres normaux."""
    return _abimer_crc(fabriquer_zip(chemin, {
        "DCE/RC.txt": TEXTE_RC,
        f"DCE/{NOM_LONG}": "plan au nom trop long",
        "DCE/Annexe.pdf": MARQUEUR_CRC,
        "DCE/Scan.pdf": pdf,
        "DCE/Apres.txt": TEXTE_APRES,
    }))


def _zip_un_trop_long(chemin: Path, pdf: bytes) -> Path:
    return fabriquer_zip(chemin, {
        "DCE/RC.txt": TEXTE_RC,
        f"DCE/{NOM_LONG}": "plan au nom trop long",
        "DCE/Scan.pdf": pdf,
        "DCE/Apres.txt": TEXTE_APRES,
    })


def _zip_un_abime(chemin: Path, pdf: bytes) -> Path:
    return _abimer_crc(fabriquer_zip(chemin, {
        "DCE/RC.txt": TEXTE_RC,
        "DCE/Annexe.pdf": MARQUEUR_CRC,
        "DCE/Scan.pdf": pdf,
        "DCE/Apres.txt": TEXTE_APRES,
    }))


NON_EXTRAITS_MIXTE = [
    {"nom": f"DCE/{NOM_LONG}", "motif": MOTIF_LONG},
    {"nom": "DCE/Annexe.pdf", "motif": MOTIF_ABIME},
]


@pytest.fixture()
def dossier_incomplet(tmp_path: Path, capsys) -> tuple[Path, Path]:
    """Dossier de réponse initialisé (code 0) depuis un zip à l'extraction incomplète."""
    source = _zip_deux_fichiers_perdus(tmp_path / "DCE.zip", _ligne_pdf_scan(tmp_path))
    dossier = tmp_path / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier)]) == 0
    capsys.readouterr()
    return dossier, source


def _refuser_copie(monkeypatch, nom: str) -> None:
    """Toute copie de `shutil` vers un fichier nommé `nom` est refusée par le système."""
    copie = shutil.copyfile

    def copie_refusee(origine, destination, *args, **kwargs):
        if Path(destination).name == nom:
            raise PermissionError(errno.EACCES, "Permission denied", str(destination))
        return copie(origine, destination, *args, **kwargs)

    monkeypatch.setattr(shutil, "copyfile", copie_refusee)


def _dossier_avec_fichier_verrouille(tmp_path: Path) -> Path:
    # cible des tests : tmp_path / "dce" ; sur un système insensible à la casse,
    # « DCE » et « dce » seraient le même dossier.
    source = tmp_path / "DCE-source"
    (source / "sous").mkdir(parents=True)
    (source / "Avant.txt").write_text("Pièce d'avant (fictive).", encoding="utf-8")
    (source / "sous" / "verrouille.txt").write_text("verrouillé", encoding="utf-8")
    (source / "Suivant.txt").write_text("Pièce suivante (fictive).", encoding="utf-8")
    return source


# ---------------------------------------------------------------------------
# B1 à B3 — un membre en échec ne condamne pas les suivants
# ---------------------------------------------------------------------------

def test_decompresser_avec_etat_rend_les_fichiers_complet_et_non_extraits(tmp_path: Path):
    source = fabriquer_zip(tmp_path / "DCE.zip", {"DCE/RC.txt": "rc", "DCE/Apres.txt": "apres"})
    fichiers, complet, non_extraits = _extraire(source, tmp_path / "dce")
    assert _noms(tmp_path / "dce", fichiers) == EXTRAITS
    assert complet is True
    assert non_extraits == []


def test_zip_nom_trop_long_ne_arrete_pas_l_extraction(tmp_path: Path, capsys):
    """Sabotage couvert : un seul try autour de la boucle des membres abandonne « Apres.txt »."""
    source = fabriquer_zip(tmp_path / "DCE.zip", {
        "DCE/RC.txt": "rc", f"DCE/{NOM_LONG}": "plan", "DCE/Apres.txt": "apres",
    })
    fichiers, complet, non_extraits = _extraire(source, tmp_path / "dce")
    assert _noms(tmp_path / "dce", fichiers) == EXTRAITS
    assert complet is False
    assert non_extraits == [{"nom": f"DCE/{NOM_LONG}", "motif": MOTIF_LONG}]
    assert (f"remporte : {source} : « DCE/{NOM_LONG} » non extrait ({MOTIF_LONG})"
            in capsys.readouterr().err.splitlines())


@pytest.mark.parametrize("genre", ["posix", "windows"])
def test_zip_chemin_trop_long_facon_windows_est_rapporte(
        tmp_path: Path, monkeypatch, capsys, genre: str):
    """Le système refuse le chemin d'un membre au nom banal (errno ENAMETOOLONG
    ou winerror 206) : sauté et rapporté, les suivants extraits."""
    source = fabriquer_zip(tmp_path / "DCE.zip", {
        "DCE/RC.txt": "rc", "DCE/Profound.pdf": "profond", "DCE/Apres.txt": "apres",
    })
    if genre == "posix":
        erreur = OSError(errno.ENAMETOOLONG, "File name too long", "DCE/Profound.pdf")
    else:
        erreur = OSError(errno.ENOENT, "The filename or extension is too long", "DCE/Profound.pdf")
        erreur.winerror = 206
    ouvert = open

    def ouverture_refusee(chemin, *args, **kwargs):
        if Path(chemin).name == "Profound.pdf":
            raise erreur
        return ouvert(chemin, *args, **kwargs)

    monkeypatch.setattr(lecture, "open", ouverture_refusee, raising=False)
    fichiers, complet, non_extraits = _extraire(source, tmp_path / "dce")
    assert _noms(tmp_path / "dce", fichiers) == EXTRAITS
    assert complet is False
    assert non_extraits == [{"nom": "DCE/Profound.pdf", "motif": MOTIF_LONG}]
    assert (f"remporte : {source} : « DCE/Profound.pdf » non extrait ({MOTIF_LONG})"
            in capsys.readouterr().err.splitlines())


def test_zip_membre_au_crc_faux_est_saute_et_les_suivants_extraits(tmp_path: Path, capsys):
    """Sabotage couvert : un seul try autour de la boucle abandonne « Apres.txt »
    et laisse sur disque le fichier partiel."""
    source = _abimer_crc(fabriquer_zip(tmp_path / "DCE.zip", {
        "DCE/RC.txt": "rc", "DCE/Annexe.pdf": MARQUEUR_CRC, "DCE/Apres.txt": "apres",
    }))
    fichiers, complet, non_extraits = _extraire(source, tmp_path / "dce")
    assert _noms(tmp_path / "dce", fichiers) == EXTRAITS
    assert complet is False
    assert non_extraits == [{"nom": "DCE/Annexe.pdf", "motif": MOTIF_ABIME}]
    assert not (tmp_path / "dce" / "DCE" / "Annexe.pdf").exists()
    assert (f"remporte : {source} : « DCE/Annexe.pdf » non extrait ({MOTIF_ABIME})"
            in capsys.readouterr().err.splitlines())


# ---------------------------------------------------------------------------
# B2, B4, B5 — noms rapportés, archive illisible, source dossier
# ---------------------------------------------------------------------------

def test_zip_imbrique_rapporte_le_nom_relatif_a_la_racine_du_dce(tmp_path: Path):
    source = fabriquer_zip(
        tmp_path / "DCE.zip", {"DCE/RC.txt": "rc"},
        zips_internes={"DCE/annexes.zip": {"Annexe 3.pdf": "%PDF-faux", f"Sous/{NOM_LONG}": "plan"}},
    )
    fichiers, complet, non_extraits = _extraire(source, tmp_path / "dce")
    assert _noms(tmp_path / "dce", fichiers) == ["DCE/RC.txt", "DCE/annexes-dezippe/Annexe 3.pdf"]
    assert complet is False
    assert non_extraits == [{"nom": f"DCE/annexes.zip/Sous/{NOM_LONG}", "motif": MOTIF_LONG}]


def test_zip_illisible_dans_le_dce_est_rapporte_archive_illisible(tmp_path: Path, capsys):
    source = fabriquer_zip(tmp_path / "DCE.zip", {"DCE/RC.txt": "rc", "DCE/annexes.zip": b"pas une archive"})
    fichiers, complet, non_extraits = _extraire(source, tmp_path / "dce")
    assert _noms(tmp_path / "dce", fichiers) == ["DCE/RC.txt"]
    assert complet is False
    assert non_extraits == [{"nom": "DCE/annexes.zip", "motif": MOTIF_ILLISIBLE}]
    internes = tmp_path / "dce" / "DCE" / "annexes.zip"
    assert f"remporte : {internes} : archive non extraite (File is not a zip file)" \
        in capsys.readouterr().err.splitlines()


def test_dossier_source_saute_le_fichier_non_copiable(tmp_path: Path, monkeypatch, capsys):
    """Sabotage couvert : laisser l'erreur de copie remonter arrête tout l'import."""
    source = _dossier_avec_fichier_verrouille(tmp_path)
    _refuser_copie(monkeypatch, "verrouille.txt")
    try:
        fichiers, complet, non_extraits = _extraire(source, tmp_path / "dce")
    except OSError as erreur:
        pytest.fail(f"un fichier non copiable doit être sauté et rapporté, "
                    f"pas arrêter l'extraction : {erreur!r}")
    assert _noms(tmp_path / "dce", fichiers) == ["Avant.txt", "Suivant.txt"]
    assert complet is False
    assert non_extraits == [{"nom": "sous/verrouille.txt", "motif": "Permission denied"}]
    assert "« sous/verrouille.txt » non extrait (Permission denied)" in capsys.readouterr().err


def test_init_dossier_source_saute_le_fichier_non_copiable(tmp_path: Path, monkeypatch, capsys):
    source = _dossier_avec_fichier_verrouille(tmp_path)
    _refuser_copie(monkeypatch, "verrouille.txt")
    dossier = tmp_path / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier), "--json"]) == 0
    donnees = json.loads(capsys.readouterr().out)
    assert donnees["non_extraits"] == [{"nom": "sous/verrouille.txt", "motif": "Permission denied"}]
    assert {p["chemin"] for p in donnees["pieces"]} == {"Avant.txt", "Suivant.txt"}
    assert not (dossier / "dce" / "sous" / "verrouille.txt").exists()
    assert (dossier / "dce" / "Avant.txt").read_text(encoding="utf-8") == "Pièce d'avant (fictive)."


# ---------------------------------------------------------------------------
# C1 — clé non_extraits dans etat.json et dans les sorties JSON
# ---------------------------------------------------------------------------

def test_init_json_porte_une_liste_vide_quand_tout_est_extrait(tmp_path: Path, capsys):
    source = fabriquer_zip(tmp_path / "DCE.zip", {"DCE/RC.txt": TEXTE_RC, "DCE/Apres.txt": TEXTE_APRES})
    dossier = tmp_path / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier), "--json"]) == 0
    donnees = json.loads(capsys.readouterr().out)
    assert "non_extraits" in donnees and donnees["non_extraits"] == []
    etat = json.loads((dossier / ".remporte" / "etat.json").read_text(encoding="utf-8"))
    assert etat["non_extraits"] == []


def test_init_json_et_etat_portent_les_fichiers_non_extraits(tmp_path: Path, capsys):
    """B2 par le CLI : les noms sont ceux de l'archive, jamais un chemin du dossier
    temporaire (`<dossier>/.remporte/tmp…`)."""
    source = _zip_deux_fichiers_perdus(tmp_path / "DCE.zip", _ligne_pdf_scan(tmp_path))
    dossier = tmp_path / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier), "--json"]) == 0
    donnees = json.loads(capsys.readouterr().out)
    assert "non_extraits" in donnees and donnees["non_extraits"] == NON_EXTRAITS_MIXTE
    etat = json.loads((dossier / ".remporte" / "etat.json").read_text(encoding="utf-8"))
    assert etat["non_extraits"] == NON_EXTRAITS_MIXTE
    assert (dossier / ".remporte").is_dir()  # le dossier temporaire d'import vit sous .remporte/
    for entree in donnees["non_extraits"]:
        assert ".remporte" not in entree["nom"] and "tmp" not in entree["nom"]
    assert {p["chemin"] for p in donnees["pieces"]} == {
        "DCE/RC.txt", "DCE/Scan.pdf", "DCE/Apres.txt"}


def test_pieces_lit_un_ancien_etat_sans_non_extraits(tmp_path: Path, capsys):
    source = fabriquer_zip(tmp_path / "DCE.zip", {"DCE/RC.txt": TEXTE_RC})
    dossier = tmp_path / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier), "--json"]) == 0
    capsys.readouterr()
    chemin_etat = dossier / ".remporte" / "etat.json"
    etat = json.loads(chemin_etat.read_text(encoding="utf-8"))
    etat.pop("non_extraits", None)
    chemin_etat.write_text(json.dumps(etat, ensure_ascii=False), encoding="utf-8")
    assert main(["pieces", "--dossier", str(dossier), "--json"]) == 0
    donnees = json.loads(capsys.readouterr().out)
    assert "non_extraits" in donnees and donnees["non_extraits"] == []
    assert main(["pieces", "--dossier", str(dossier)]) == 0
    assert "non extrait" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# C2 — sortie texte de remporte init
# ---------------------------------------------------------------------------

def _apres_pieces(lignes: list[str]) -> list[str]:
    """Lignes suivant « Pièces : … » dans la sortie de init."""
    rang = _rang_debut(lignes, "Pièces : ")
    return lignes[rang + 1:]


@pytest.mark.parametrize(("construire", "bloc"), [
    (_zip_deux_fichiers_perdus, [
        "  ! 2 fichiers du DCE non extraits : la réponse serait incomplète.",
        f"    - DCE/{NOM_LONG} : {MOTIF_LONG}",
        f"    - DCE/Annexe.pdf : {MOTIF_ABIME}",
        RACCOURCISSEZ,
    ]),
    (_zip_un_trop_long, [
        "  ! 1 fichier du DCE non extrait : la réponse serait incomplète.",
        f"    - DCE/{NOM_LONG} : {MOTIF_LONG}",
        RACCOURCISSEZ,
    ]),
    (_zip_un_abime, [
        "  ! 1 fichier du DCE non extrait : la réponse serait incomplète.",
        f"    - DCE/Annexe.pdf : {MOTIF_ABIME}",
    ]),
], ids=["deux fichiers", "un fichier trop long", "un fichier endommagé"])
def test_init_affiche_les_fichiers_non_extraits_juste_apres_les_pieces(
        tmp_path: Path, capsys, construire, bloc: list[str]):
    source = construire(tmp_path / "DCE.zip", _ligne_pdf_scan(tmp_path))
    dossier = tmp_path / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier)]) == 0
    lignes = capsys.readouterr().out.splitlines()
    assert _apres_pieces(lignes)[:len(bloc)] == bloc
    if not any(MOTIF_LONG in ligne for ligne in bloc):
        assert RACCOURCISSEZ not in lignes
    else:
        assert lignes.count(RACCOURCISSEZ) == 1


def test_init_sans_perte_ne_signale_aucun_fichier_non_extrait(tmp_path: Path, capsys):
    source = fabriquer_zip(tmp_path / "DCE.zip", {"DCE/RC.txt": TEXTE_RC, "DCE/Apres.txt": TEXTE_APRES})
    dossier = tmp_path / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier)]) == 0
    sortie = capsys.readouterr().out
    assert "non extrait" not in sortie and "Raccourcissez" not in sortie
    inventaire = (dossier / "01-pieces.md").read_text(encoding="utf-8")
    assert "## Fichiers du DCE non extraits" not in inventaire


def test_init_source_zip_illisible_reussit_et_signale_l_archive(tmp_path: Path, capsys):
    """B4 : le zip source lui-même n'est pas une archive. Le dossier de réponse
    reste utilisable (code 0) et la perte est annoncée."""
    source = tmp_path / "DCE-mauvais.zip"
    source.write_bytes(b"PK\x03\x04 ce n'est pas une archive")
    dossier = tmp_path / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier)]) == 0
    lignes = capsys.readouterr().out.splitlines()
    assert _apres_pieces(lignes)[:2] == [
        "  ! 1 fichier du DCE non extrait : la réponse serait incomplète.",
        f"    - {source.name} : {MOTIF_ILLISIBLE}",
    ]
    etat = json.loads((dossier / ".remporte" / "etat.json").read_text(encoding="utf-8"))
    assert etat["non_extraits"] == [{"nom": source.name, "motif": MOTIF_ILLISIBLE}]


# ---------------------------------------------------------------------------
# C3 — section de 01-pieces.md
# ---------------------------------------------------------------------------

def test_01_pieces_annonce_les_fichiers_non_extraits_avant_les_pieces_non_converties(
        dossier_incomplet: tuple[Path, Path]):
    dossier, _ = dossier_incomplet
    lignes = (dossier / "01-pieces.md").read_text(encoding="utf-8").splitlines()
    section = _rang(lignes, "## Fichiers du DCE non extraits")
    non_converties = _rang(lignes, "## Pièces non converties")
    assert section < non_converties
    assert [ligne for ligne in lignes[section + 1:non_converties] if ligne.strip()] == [
        f"- `DCE/{NOM_LONG}` : {MOTIF_LONG}",
        f"- `DCE/Annexe.pdf` : {MOTIF_ABIME}",
    ]


# ---------------------------------------------------------------------------
# C4 — remporte pieces
# ---------------------------------------------------------------------------

def test_pieces_affiche_les_non_extraits_apres_le_tableau_et_les_alertes(
        dossier_incomplet: tuple[Path, Path], capsys):
    dossier, _ = dossier_incomplet
    assert main(["pieces", "--dossier", str(dossier)]) == 0
    lignes = capsys.readouterr().out.splitlines()
    table = _rang_fin(lignes, "dce/DCE/Apres.txt")  # dernière rangée du tableau
    alerte = _rang_debut(lignes, "  ! dce/DCE/Scan.pdf :")
    non_extraits = [ligne for ligne in lignes if ligne.startswith("  ! non extrait : ")]
    assert non_extraits == [
        f"  ! non extrait : DCE/{NOM_LONG} — {MOTIF_LONG}",
        f"  ! non extrait : DCE/Annexe.pdf — {MOTIF_ABIME}",
    ]
    assert lignes.index(non_extraits[0]) > alerte > table


def test_pieces_json_porte_les_non_extraits(dossier_incomplet: tuple[Path, Path], capsys):
    dossier, _ = dossier_incomplet
    assert main(["pieces", "--dossier", str(dossier), "--json"]) == 0
    donnees = json.loads(capsys.readouterr().out)
    assert "non_extraits" in donnees and donnees["non_extraits"] == NON_EXTRAITS_MIXTE
    assert {p["chemin"] for p in donnees["pieces"]} == {"DCE/RC.txt", "DCE/Scan.pdf", "DCE/Apres.txt"}


# ---------------------------------------------------------------------------
# C5 — réimport refusé
# ---------------------------------------------------------------------------

def test_init_forcer_refuse_et_nomme_les_non_extraits(
        dossier_incomplet: tuple[Path, Path], capsys):
    dossier, source = dossier_incomplet
    capsys.readouterr()
    etat_avant = (dossier / ".remporte" / "etat.json").read_bytes()
    assert main(["init", str(source), "--dossier", str(dossier), "--forcer"]) == 1
    assert (f"Erreur : Réimport du DCE arrêté : extraction incomplète de {source} "
            f"— non extraits : DCE/{NOM_LONG}, DCE/Annexe.pdf") in capsys.readouterr().err.splitlines()
    assert (dossier / ".remporte" / "etat.json").read_bytes() == etat_avant
