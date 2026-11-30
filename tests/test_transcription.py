"""Tests du rendu des PDF scannés et de l'enregistrement de leur transcription."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from conftest import ecrire_pdf

from remporte.cli import main


SCAN = "annexes/fiche-numerisee.PDF"
FRAGMENT = "FICHE-NUMERISEE"
PDF_LISIBLE = "original.pdf"
DOCUMENT = "preuves/attestation.pdf"
TEXTE_PDF = (
    "Le document original contient les modalites de reception et de controle du materiel."
)
PAGE_1 = "Règlement de la consultation"
PAGE_2 = "Le contrôle du spectromètre se fait à la réception du matériel."
TRANSCRIPTION = f"{PAGE_1}\n\n<!-- page 2 -->\n\n{PAGE_2}"
MOTIF = "transcrit depuis les images des pages"
RENVOI = "à transcrire : remporte guide transcription"


@pytest.fixture()
def source(tmp_path: Path) -> Path:
    """Un DCE fictif avec un scan, un PDF lisible et deux fichiers texte."""
    source = tmp_path / "source"
    (source / "annexes").mkdir(parents=True)
    ecrire_pdf(source / SCAN, ["", ""])
    ecrire_pdf(source / PDF_LISIBLE, [TEXTE_PDF])
    (source / "notice.txt").write_text("Notice du matériel.", encoding="utf-8")
    (source / "notice-vide.txt").write_text("", encoding="utf-8")
    return source


def _initialiser(source: Path, capsys) -> Path:
    dossier = source.parent / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier)]) == 0
    capsys.readouterr()
    return dossier


@pytest.fixture()
def dossier(source: Path, capsys) -> Path:
    """Un dossier de réponse initialisé par le CLI."""
    return _initialiser(source, capsys)


def _json(capsys, *arguments: str, code: int = 0) -> dict:
    assert main([*arguments, "--json"]) == code
    return json.loads(capsys.readouterr().out)


def _preparer(dossier: Path, capsys, *options: str, fragment: str = FRAGMENT) -> dict:
    return _json(capsys, "transcription", "preparer", fragment,
                 "--dossier", str(dossier), *options)


def _verifier_png(chemin: Path) -> tuple[int, int]:
    with chemin.open("rb") as fichier:
        entete = fichier.read(26)
    assert entete.startswith(b"\x89PNG\r\n\x1a\n")
    assert entete[12:16] == b"IHDR"
    largeur, hauteur = struct.unpack(">II", entete[16:24])
    assert min(largeur, hauteur) > 0
    assert max(largeur, hauteur) <= 2000
    assert entete[24:26] == b"\x08\x02"  # PNG RGB, 8 bits par canal.
    return largeur, hauteur


def test_preparer_rend_les_pages_du_scan(dossier: Path, capsys):
    """Préparer un scan annonce les PNG à 150 dpi et le brouillon par chemin absolu."""
    rendu = _preparer(dossier, capsys)
    repertoire = dossier.resolve() / ".remporte" / "pages" / SCAN
    assert rendu["ok"] is True
    assert rendu["piece"] == f"dce/{SCAN}"
    assert rendu["pages_total"] == 2
    assert rendu["pages_restantes"] is None
    assert Path(rendu["transcription"]) == repertoire / "transcription.md"
    assert [image["page"] for image in rendu["images"]] == [1, 2]
    for numero, image in enumerate(rendu["images"], start=1):
        chemin = Path(image["chemin"])
        assert chemin == repertoire / f"page-{numero:03d}.png"
        largeur, hauteur = _verifier_png(chemin)
        assert largeur == pytest.approx(1275, abs=1)
        assert hauteur == pytest.approx(1650, abs=1)


def test_preparer_borne_la_taille_d_une_grande_page(source: Path, capsys):
    """Une page qui dépasserait 2 000 pixels à 150 dpi est réduite."""
    pdf = source / SCAN
    # Même longueur en octets pour conserver les offsets du PDF fabriqué.
    pdf.write_bytes(pdf.read_bytes().replace(b"612 792]", b"612 999]"))
    rendu = _preparer(_initialiser(source, capsys), capsys, "--pages", "1")
    assert [image["page"] for image in rendu["images"]] == [1]
    _verifier_png(Path(rendu["images"][0]["chemin"]))


def test_preparer_privilegie_le_type_de_piece_sur_le_chemin(source: Path, capsys):
    """Le type demandé prime sur un fragment de chemin et un PDF lisible peut être rendu."""
    ecrire_pdf(source / "reglement-de-la-consultation.pdf", [TEXTE_PDF])
    ecrire_pdf(source / "parcours.pdf", [""])
    rendu = _preparer(_initialiser(source, capsys), capsys, fragment="rc")
    assert rendu["piece"] == "dce/reglement-de-la-consultation.pdf"
    assert [image["page"] for image in rendu["images"]] == [1]
    _verifier_png(Path(rendu["images"][0]["chemin"]))


def test_preparer_remplace_une_image_existante(dossier: Path, capsys):
    """Un nouveau rendu remplace l'image déjà écrite pour la même page."""
    chemin = dossier / ".remporte" / "pages" / SCAN / "page-001.png"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(b"ancienne image")
    _preparer(dossier, capsys, "--pages", "1")
    _verifier_png(chemin)


def test_preparer_affiche_le_brouillon_et_la_commande_suivante(dossier: Path, capsys):
    """La sortie texte indique l'image, le brouillon à remplir et la commande suivante."""
    assert main(["transcription", "preparer", FRAGMENT, "--pages", "1",
                 "--dossier", str(dossier)]) == 0
    sortie = capsys.readouterr().out
    assert "page-001.png" in sortie
    assert "transcription.md" in sortie
    assert "remporte transcription enregistrer" in sortie


@pytest.fixture()
def markdown(tmp_path: Path) -> Path:
    """Le texte fictif saisi par l'agent, avec une marque entre les pages."""
    fichier = tmp_path / "transcription.md"
    fichier.write_text(TRANSCRIPTION, encoding="utf-8")
    return fichier


def _enregistrer(dossier: Path, capsys, fichier: Path, *, fragment: str = FRAGMENT) -> dict:
    return _json(capsys, "transcription", "enregistrer", fragment, str(fichier),
                 "--dossier", str(dossier))


def _etat(dossier: Path) -> dict:
    return json.loads((dossier / ".remporte" / "etat.json").read_text(encoding="utf-8"))


def test_enregistrer_actualise_l_etat_de_la_piece(dossier: Path, markdown: Path, capsys):
    """La transcription actualise le texte et son classement sans modifier le reste de l'état."""
    avant = _etat(dossier)
    resultat = _enregistrer(dossier, capsys, markdown)
    assert resultat["ok"] is True
    assert resultat["piece"] == f"dce/{SCAN}"
    assert resultat["type"] == "RC"
    assert resultat["caracteres"] == len(TRANSCRIPTION)
    assert type(resultat["passages"]) is int and resultat["passages"] > 0

    apres = _etat(dossier)
    assert {cle: valeur for cle, valeur in apres.items() if cle != "pieces"} == {
        cle: valeur for cle, valeur in avant.items() if cle != "pieces"
    }
    anciennes = {piece["chemin"]: piece for piece in avant["pieces"]}
    nouvelles = {piece["chemin"]: piece for piece in apres["pieces"]}
    assert nouvelles.keys() == anciennes.keys()
    piece = nouvelles.pop(SCAN)
    scan_avant = anciennes.pop(SCAN)
    assert nouvelles == anciennes
    assert piece["statut"] == "ok"
    assert piece["origine"] == "transcription"
    assert piece["texte"] == len(TRANSCRIPTION)
    assert piece["motif"] == MOTIF
    assert piece["pages"] == scan_avant["pages"] == 2
    assert piece["type"] == "RC"
    assert piece["indice"] == "contenu"


def test_enregistrer_ecrit_la_copie_durable_et_le_cache(dossier: Path, markdown: Path, capsys):
    """Le même texte UTF-8 est écrit dans la copie durable et dans le cache de lecture."""
    _enregistrer(dossier, capsys, markdown)
    for repertoire in ("transcriptions", "texte"):
        copie = dossier / ".remporte" / repertoire / f"{SCAN}.md"
        assert copie.read_text(encoding="utf-8") == TRANSCRIPTION


def test_lire_restitue_la_transcription(dossier: Path, markdown: Path, capsys):
    """Lire rend le texte complet de la pièce transcrite."""
    _enregistrer(dossier, capsys, markdown)
    assert main(["lire", FRAGMENT, "--dossier", str(dossier)]) == 0
    assert capsys.readouterr().out.strip() == TRANSCRIPTION


def test_lire_page_de_transcription(dossier: Path, markdown: Path, capsys):
    """Lire la page 2 rend le seul texte qui suit la marque de la deuxième page."""
    _enregistrer(dossier, capsys, markdown)
    assert main(["lire", FRAGMENT, "--page", "2", "--dossier", str(dossier)]) == 0
    assert capsys.readouterr().out.strip() == PAGE_2


def test_chercher_retrouve_la_piece_transcrite(dossier: Path, markdown: Path, capsys):
    """La recherche trouve la pièce dès l'enregistrement d'un mot de sa transcription."""
    _enregistrer(dossier, capsys, markdown)
    resultats = _json(capsys, "chercher", "spectromètre", "--dossier", str(dossier))["resultats"]
    assert [Path(r["piece"]).as_posix() for r in resultats] == [SCAN]
    assert "spectromètre" in resultats[0]["passage"]


def test_inventaire_identifie_la_piece_transcrite(dossier: Path, markdown: Path, capsys):
    """L'inventaire affiche le statut « ok (transcription) » sur la ligne de la pièce."""
    _enregistrer(dossier, capsys, markdown)
    inventaire = (dossier / "01-pieces.md").read_text(encoding="utf-8")
    assert any(f"`dce/{SCAN}`" in ligne and "ok (transcription)" in ligne
               for ligne in inventaire.splitlines())


def _erreur(capsys, *arguments: str) -> str:
    resultat = _json(capsys, "transcription", *arguments, code=1)
    assert resultat["ok"] is False
    assert isinstance(resultat["erreur"], str) and resultat["erreur"].strip()
    return resultat["erreur"]


def test_enregistrer_refuse_d_ecraser_un_vrai_texte(dossier: Path, markdown: Path, capsys):
    """Un PDF porteur de texte est refusé et son contenu reste lisible tel quel."""
    cache = dossier / ".remporte" / "texte" / f"{PDF_LISIBLE}.md"
    avant = cache.read_bytes()
    etat = _etat(dossier)
    _erreur(capsys, "enregistrer", PDF_LISIBLE, str(markdown), "--dossier", str(dossier))
    assert cache.read_bytes() == avant
    assert not (dossier / ".remporte" / "transcriptions" / f"{PDF_LISIBLE}.md").exists()
    assert _etat(dossier) == etat


def test_enregistrer_peut_corriger_une_transcription(dossier: Path, markdown: Path, capsys):
    """Une transcription existante peut être remplacée et son ancien texte quitte l'index."""
    _enregistrer(dossier, capsys, markdown)
    correction = "Règlement de la consultation\n\nLe manomètre a été étalonné."
    markdown.write_text(correction, encoding="utf-8")
    _enregistrer(dossier, capsys, markdown)
    assert (dossier / ".remporte" / "transcriptions" / f"{SCAN}.md").read_text(
        encoding="utf-8"
    ) == correction
    assert _json(capsys, "chercher", "spectromètre", "--dossier", str(dossier))["resultats"] == []


@pytest.mark.parametrize("contenu", [b"", b" \t\n", b"\xff"], ids=["vide", "blanc", "non-utf8"])
def test_enregistrer_refuse_un_fichier_sans_texte_utf8(
    dossier: Path, markdown: Path, capsys, contenu: bytes,
):
    """Un fichier vide, blanc ou illisible en UTF-8 est refusé sans écrire de transcription."""
    markdown.write_bytes(contenu)
    _erreur(capsys, "enregistrer", FRAGMENT, str(markdown), "--dossier", str(dossier))
    assert not (dossier / ".remporte" / "transcriptions" / f"{SCAN}.md").exists()


def test_enregistrer_refuse_un_fichier_absent(dossier: Path, tmp_path: Path, capsys):
    """Un chemin vers un fichier absent donne une erreur d'usage en JSON."""
    _erreur(capsys, "enregistrer", FRAGMENT, str(tmp_path / "absent.md"),
            "--dossier", str(dossier))


@pytest.mark.parametrize("commande", ["preparer", "enregistrer"])
@pytest.mark.parametrize("fragment", [".pdf", "piece-introuvable"], ids=["ambigu", "absent"])
def test_transcription_refuse_un_fragment_sans_piece_unique(
    dossier: Path, markdown: Path, capsys, commande: str, fragment: str,
):
    """Une pièce ambiguë ou introuvable donne une erreur qui indique les candidats."""
    arguments = [str(markdown)] if commande == "enregistrer" else []
    erreur = _erreur(capsys, commande, fragment, *arguments, "--dossier", str(dossier))
    assert SCAN in erreur and PDF_LISIBLE in erreur


def test_preparer_refuse_une_piece_non_pdf(dossier: Path, capsys):
    """Une pièce texte est refusée avant tout rendu d'image."""
    _erreur(capsys, "preparer", "notice.txt", "--dossier", str(dossier))
    assert not (dossier / ".remporte" / "pages" / "notice.txt").exists()


@pytest.mark.parametrize("pages", ["1,,2", "0", "2-1", "3"],
                         ids=["syntaxe", "zero", "plage-decroissante", "hors-total"])
def test_preparer_refuse_une_selection_de_pages_invalide(dossier: Path, capsys, pages: str):
    """Une sélection invalide ou hors du PDF donne une erreur d'usage en JSON."""
    _erreur(capsys, "preparer", FRAGMENT, "--pages", pages, "--dossier", str(dossier))
    assert not (dossier / ".remporte" / "pages" / SCAN / "page-001.png").exists()


@pytest.fixture()
def long_dce(tmp_path: Path, capsys) -> Path:
    """Un dossier de réponse avec un scan de 52 pages."""
    source = tmp_path / "source"
    source.mkdir()
    ecrire_pdf(source / "volume.pdf", [""] * 52)
    return _initialiser(source, capsys)


@pytest.mark.parametrize(("options", "pages", "restantes"), [
    ((), list(range(1, 51)), "51-52"),
    (("--pages", "51-52"), [51, 52], None),
    (("--pages", "1-3,5"), [1, 2, 3, 5], None),
], ids=["lot-de-50", "suite", "plage-et-page"])
def test_preparer_rend_la_selection_jusqu_a_50_images(
    long_dce: Path, capsys, options: tuple[str, ...], pages: list[int], restantes: str | None,
):
    """Le rendu respecte les plages et signale les pages restant après le lot de 50."""
    rendu = _preparer(long_dce, capsys, *options, fragment="volume")
    assert rendu["ok"] is True
    assert rendu["pages_total"] == 52
    assert rendu["pages_restantes"] == restantes
    assert [image["page"] for image in rendu["images"]] == pages
    repertoire = long_dce.resolve() / ".remporte" / "pages" / "volume.pdf"
    attendues = {repertoire / f"page-{page:03d}.png" for page in pages}
    assert {Path(image["chemin"]) for image in rendu["images"]} == attendues
    assert set(repertoire.glob("*.png")) == attendues


def test_preparer_nomme_la_millieme_page_sur_quatre_chiffres(tmp_path: Path, capsys):
    """La millième page est rendue avec ses quatre chiffres dans le nom du PNG."""
    source = tmp_path / "source"
    source.mkdir()
    ecrire_pdf(source / "volume.pdf", [""] * 1000)
    dossier = _initialiser(source, capsys)
    rendu = _preparer(dossier, capsys, "--pages", "1000", fragment="volume")
    assert rendu["pages_total"] == 1000
    assert rendu["pages_restantes"] is None
    assert [image["page"] for image in rendu["images"]] == [1000]
    chemin = Path(rendu["images"][0]["chemin"])
    assert chemin == dossier.resolve() / ".remporte" / "pages" / "volume.pdf" / "page-1000.png"
    _verifier_png(chemin)


def test_init_forcer_garde_la_transcription(source: Path, dossier: Path, markdown: Path, capsys):
    """Réinitialiser avec la même source restaure le cache depuis la transcription durable."""
    _enregistrer(dossier, capsys, markdown)
    (dossier / ".remporte" / "texte" / f"{SCAN}.md").unlink()
    assert main(["init", str(source), "--dossier", str(dossier), "--forcer"]) == 0
    capsys.readouterr()
    piece = next(p for p in _etat(dossier)["pieces"] if p["chemin"] == SCAN)
    assert piece["origine"] == "transcription"
    assert piece["statut"] == "ok"
    assert piece["motif"] == MOTIF
    assert piece["type"] == "RC" and piece["indice"] == "contenu"
    assert main(["lire", FRAGMENT, "--dossier", str(dossier)]) == 0
    assert capsys.readouterr().out.strip() == TRANSCRIPTION


def test_init_forcer_retire_les_fichiers_de_transcription_d_une_piece_supprimee(
    source: Path, dossier: Path, markdown: Path, capsys,
):
    """Quand la pièce disparaît de la source, sa transcription et ses images sont retirées."""
    rendu = _preparer(dossier, capsys, "--pages", "1")
    _enregistrer(dossier, capsys, markdown)
    image = Path(rendu["images"][0]["chemin"])
    transcription = dossier / ".remporte" / "transcriptions" / f"{SCAN}.md"
    assert image.is_file() and transcription.is_file()
    (source / SCAN).unlink()
    assert main(["init", str(source), "--dossier", str(dossier), "--forcer"]) == 0
    assert not image.exists()
    assert not transcription.exists()


def test_pieces_json_signale_uniquement_le_scan(dossier: Path, capsys):
    """Seul le PDF scanné reçoit la clé JSON « a_transcrire »."""
    sortie = _json(capsys, "pieces", "--dossier", str(dossier))
    signalements = {p["chemin"]: p["a_transcrire"] for p in sortie["pieces"] if "a_transcrire" in p}
    assert set(signalements) == {SCAN}
    assert signalements[SCAN] is True


def test_inventaire_renvoie_au_guide_sur_la_ligne_du_scan(dossier: Path):
    """L'inventaire renvoie au guide de transcription sur la ligne du scan."""
    lignes = (dossier / "01-pieces.md").read_text(encoding="utf-8").splitlines()
    renvois = [ligne for ligne in lignes if RENVOI in ligne]
    assert len(renvois) == 1
    assert f"`dce/{SCAN}`" in renvois[0] and renvois[0].endswith(RENVOI)


def test_pieces_texte_renvoie_au_guide_sur_la_ligne_du_scan(dossier: Path, capsys):
    """Le CLI ajoute le renvoi au guide à la ligne d'avertissement du scan."""
    assert main(["pieces", "--dossier", str(dossier)]) == 0
    renvois = [ligne.strip() for ligne in capsys.readouterr().out.splitlines() if RENVOI in ligne]
    assert len(renvois) == 1
    assert renvois[0].startswith(f"! dce/{SCAN}") and renvois[0].endswith(RENVOI)


@pytest.fixture()
def base_entreprise(tmp_path: Path, monkeypatch, capsys) -> tuple[Path, Path]:
    """Un espace de travail fictif avec un scan et un index isolé sous ressources."""
    espace = tmp_path / "espace"
    assert main(["espace", str(espace)]) == 0
    capsys.readouterr()
    ressources = espace / "ressources"
    (ressources / "preuves").mkdir()
    ecrire_pdf(ressources / DOCUMENT, [""])
    ecrire_pdf(ressources / PDF_LISIBLE, [TEXTE_PDF])
    (ressources / "preuves" / "attestation.txt").write_text("Document fictif.", encoding="utf-8")
    base = ressources / "index-isole"
    monkeypatch.setenv("REMPORTE_BASE", str(base))
    monkeypatch.chdir(espace / "DCEs")
    return ressources, base


def test_base_indexer_signale_les_scans_par_chemin_relatif_trie(base_entreprise, capsys):
    """L'indexeur signale les PDF scannés de ressources, hors index, dans l'ordre des chemins."""
    ressources, base = base_entreprise
    ecrire_pdf(ressources / "annonce.pdf", [""])
    base.mkdir()
    ecrire_pdf(base / "copie-indexee.pdf", [""])
    sortie = _json(capsys, "base", "indexer")
    assert sortie["a_transcrire"] == ["annonce.pdf", DOCUMENT]


def test_base_indexer_affiche_les_scans_en_mode_texte(base_entreprise, capsys):
    """En mode texte, l'indexeur affiche le guide et le chemin du scan non lu."""
    assert main(["base", "indexer"]) == 0
    lignes = [ligne.strip() for ligne in capsys.readouterr().out.splitlines()]
    titre = "PDF scannés non lus (remporte guide transcription) :"
    assert titre in lignes
    assert lignes[lignes.index(titre) + 1] == DOCUMENT


def test_preparer_base_rend_les_images_dans_l_index(base_entreprise, capsys):
    """Préparer dans l'espace trouve le PDF dans ressources et rend son PNG dans la base."""
    _, base = base_entreprise
    rendu = _json(capsys, "transcription", "preparer", "ATTESTATION", "--base")
    repertoire = base.resolve() / "pages" / DOCUMENT
    assert rendu["ok"] is True
    assert rendu["document"] == DOCUMENT
    assert rendu["pages_total"] == 1
    assert rendu["pages_restantes"] is None
    assert Path(rendu["transcription"]) == repertoire / "transcription.md"
    assert [image["page"] for image in rendu["images"]] == [1]
    chemin = Path(rendu["images"][0]["chemin"])
    assert chemin == repertoire / "page-001.png"
    _verifier_png(chemin)


def test_enregistrer_base_indexe_la_transcription(base_entreprise, capsys):
    """La transcription préparée dans la base est indexée aussitôt et le scan est signalé comme lu."""
    _, base = base_entreprise
    rendu = _json(capsys, "transcription", "preparer", "ATTESTATION", "--base")
    texte = "L'étalonnage du spectromètre a été contrôlé."
    brouillon = Path(rendu["transcription"])
    brouillon.write_text(texte, encoding="utf-8")
    resultat = _json(capsys, "transcription", "enregistrer", "ATTESTATION", str(brouillon), "--base")
    assert resultat["ok"] is True
    assert resultat["document"] == DOCUMENT
    assert resultat["caracteres"] == len(texte)
    assert type(resultat["passages"]) is int and resultat["passages"] > 0
    assert (base / "transcriptions" / f"{DOCUMENT}.md").read_text(encoding="utf-8") == texte
    resultats = _json(capsys, "base", "chercher", "spectromètre")["resultats"]
    assert [(r["piece"], r["passage"]) for r in resultats] == [(DOCUMENT, texte)]
    assert _json(capsys, "base", "indexer")["a_transcrire"] == []
    assert (base / "texte" / f"{DOCUMENT}.md").read_text(encoding="utf-8") == texte


def test_enregistrer_base_refuse_d_ecraser_un_vrai_texte(base_entreprise, markdown: Path, capsys):
    """Le texte d'origine d'un document de la base ne peut pas être remplacé par une transcription."""
    _, base = base_entreprise
    _erreur(capsys, "enregistrer", PDF_LISIBLE, str(markdown), "--base")
    assert not (base / "transcriptions" / f"{PDF_LISIBLE}.md").exists()


@pytest.mark.parametrize("fragment", ["attestation", "hors-ressources"], ids=["ambigu", "absent"])
def test_preparer_base_refuse_un_fragment_sans_document_unique(
    base_entreprise, capsys, fragment: str,
):
    """La recherche en base refuse un fragment ambigu et ignore les PDF du dossier d'index."""
    ressources, base = base_entreprise
    ecrire_pdf(ressources / "seconde-attestation.pdf", [""])
    base.mkdir()
    ecrire_pdf(base / "hors-ressources.pdf", [""])
    _erreur(capsys, "preparer", fragment, "--base")


@pytest.mark.parametrize("commande", ["preparer", "enregistrer"])
def test_transcription_base_exige_un_espace(
    tmp_path: Path, monkeypatch, markdown: Path, capsys, commande: str,
):
    """Les deux commandes avec --base exigent un espace même si REMPORTE_BASE est défini."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REMPORTE_BASE", str(tmp_path / "base"))
    arguments = [str(markdown)] if commande == "enregistrer" else []
    erreur = _erreur(capsys, commande, "attestation", *arguments, "--base")
    assert "lancez la commande dans l'espace de travail" in erreur.lower()


def test_guide_transcription_affiche_la_marche_a_suivre(capsys):
    """Le guide indique les commandes pour préparer et enregistrer une transcription."""
    assert main(["guide", "transcription"]) == 0
    guide = capsys.readouterr().out
    assert "remporte transcription preparer" in guide
    assert "remporte transcription enregistrer" in guide


def test_aide_transcription_presente_les_deux_actions(capsys):
    """L'aide présente l'objet de la transcription et décrit les deux sous-commandes."""
    with pytest.raises(SystemExit) as sortie:
        main(["transcription", "--help"])
    assert sortie.value.code == 0
    aide = " ".join(capsys.readouterr().out.split())
    assert "lire un PDF scanné à partir des images de ses pages" in aide
    assert "rendre les pages d'un PDF en images" in aide
    assert "enregistrer la transcription comme texte de la pièce" in aide
