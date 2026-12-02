"""Retrouver une pièce par fragment (spécification 1.1.1, cas A).

`remporte pieces` affiche `dce/<chemin>` : ce chemin, tel quel, doit retrouver
la pièce avec `lire`, `cadre` et `transcription preparer`, avec ou sans
majuscules, avec des séparateurs Windows, et quelle que soit la forme Unicode
(NFC ou NFD) du fragment et du nom enregistré.
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

import pytest
from conftest import ecrire_pdf

from remporte.cli import main

CHEMIN_PLAN = "plans/Plan-masse.txt"
CHEMIN_SCAN = "annexes/Scan-Été.pdf"
CHEMIN_CRT = "annexes/CRT.txt"
CHEMIN_NOTE = "annexes/Note-Été.txt"
TEXTE_PLAN = "Plan de masse du site (fictif)."
TEXTE_RC = "Règlement de la consultation du marché (fictif)."
TEXTE_NOTE = "Note d'été (fictif)."
TEXTE_FICHE = "Fiche d'été (fictif)."


def nfc(texte: str) -> str:
    return unicodedata.normalize("NFC", texte)


def nfd(texte: str) -> str:
    return unicodedata.normalize("NFD", texte)


def _etat(dossier: Path) -> dict:
    return json.loads((dossier / ".remporte" / "etat.json").read_text(encoding="utf-8"))


def _ajouter_piece(dossier: Path, chemin: str, texte: str) -> None:
    """Inscrit une pièce dans etat.json avec son cache de lecture, sous la forme
    Unicode exacte de `chemin` (ce qu'un etat.json écrit ailleurs peut contenir)."""
    etat = _etat(dossier)
    etat["pieces"].append({
        "chemin": chemin, "type": "AUTRE", "indice": "aucun", "statut": "ok",
        "pages": None, "texte": len(texte), "motif": None,
    })
    (dossier / ".remporte" / "etat.json").write_text(
        json.dumps(etat, ensure_ascii=False, indent=2), encoding="utf-8")
    cache = dossier / ".remporte" / "texte" / (chemin + ".md")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(texte, encoding="utf-8")


def _chemin_affiche(dossier: Path, capsys, morceau: str) -> str:
    """Colonne « Pièce » de `remporte pieces` pour la pièce nommée par `morceau`."""
    assert main(["pieces", "--dossier", str(dossier)]) == 0
    lignes = [ligne for ligne in capsys.readouterr().out.splitlines()
              if "dce/" in ligne and morceau in ligne]
    assert len(lignes) == 1, lignes
    return lignes[0].split()[-1]


@pytest.fixture()
def dossier(tmp_path: Path, capsys) -> Path:
    """Dossier de réponse initialisé par le CLI depuis un petit DCE en dossier.

    Deux plans (fragment « PLAN » ambigu), un CRT, un PDF scanné au nom composé
    (NFC) et une note au nom décomposé (NFD), comme un nom copié sous macOS."""
    source = tmp_path / "DCE"
    (source / "annexes").mkdir(parents=True)
    (source / "plans").mkdir()
    (source / "RC.txt").write_text(TEXTE_RC, encoding="utf-8")
    (source / CHEMIN_PLAN).write_text(TEXTE_PLAN, encoding="utf-8")
    (source / "plans" / "Plan-interfaces.txt").write_text(
        "Plan d'interfaces (fictif).", encoding="utf-8")
    (source / CHEMIN_CRT).write_text(
        "# Cadre de réponse\n\n"
        "Le candidat décrit son organisation.\n"
        "Le candidat fournit trois références.\n"
        "Le candidat justifie ses moyens.\n", encoding="utf-8")
    ecrire_pdf(source / nfc(CHEMIN_SCAN), ["", ""])
    (source / nfd(CHEMIN_NOTE)).write_text(TEXTE_NOTE, encoding="utf-8")
    dossier = tmp_path / "reponse"
    assert main(["init", str(source), "--dossier", str(dossier)]) == 0
    capsys.readouterr()
    return dossier


# ---------------------------------------------------------------------------
# A1 — le chemin affiché par `remporte pieces` retrouve la pièce
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("variante", [
    "tel qu'affiché", "majuscules", "point-slash", "séparateurs Windows",
])
def test_lire_trouve_la_piece_par_le_chemin_affiche_par_pieces(
        dossier: Path, capsys, variante: str):
    chemin = _chemin_affiche(dossier, capsys, "Plan-masse")
    fragments = {
        "tel qu'affiché": chemin,
        "majuscules": chemin.replace("dce/", "DCE/", 1),
        "point-slash": "./" + chemin,
        "séparateurs Windows": chemin.replace("/", "\\"),
    }
    assert main(["lire", fragments[variante], "--dossier", str(dossier)]) == 0
    assert capsys.readouterr().out.strip() == TEXTE_PLAN


def test_lire_par_type_de_piece(dossier: Path, capsys):
    """`remporte lire rc` compare toujours le type de pièce au fragment."""
    assert main(["lire", "RC", "--dossier", str(dossier)]) == 0
    assert capsys.readouterr().out.strip() == TEXTE_RC


# ---------------------------------------------------------------------------
# A2 — fragment et chemin en formes Unicode différentes (NFC / NFD)
# ---------------------------------------------------------------------------

def test_fragment_nfd_trouve_une_piece_nfc(dossier: Path, capsys):
    """Sabotage couvert : ne normaliser que le chemin des pièces."""
    _ajouter_piece(dossier, nfc("annexes/Fiche-Été.txt"), TEXTE_FICHE)
    fragment = "dce/" + nfd("annexes/Fiche-Été.txt")
    assert not unicodedata.is_normalized("NFC", fragment)
    assert main(["lire", fragment, "--dossier", str(dossier)]) == 0
    assert capsys.readouterr().out.strip() == TEXTE_FICHE


def test_fragment_nfc_trouve_une_piece_dont_le_chemin_est_nfd(dossier: Path, capsys):
    """Sabotage couvert : ne normaliser que le fragment."""
    chemins = {p["chemin"] for p in _etat(dossier)["pieces"]}
    assert nfd(CHEMIN_NOTE) in chemins  # nom décomposé, tel qu'inscrit par init
    assert not unicodedata.is_normalized("NFC", nfd(CHEMIN_NOTE))
    assert main(["lire", nfc("dce/" + CHEMIN_NOTE), "--dossier", str(dossier)]) == 0
    assert capsys.readouterr().out.strip() == TEXTE_NOTE


# ---------------------------------------------------------------------------
# A3 — cadre et transcription preparer partagent la recherche
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("fragment", "chemin"), [
    (f"dce/{CHEMIN_CRT}", CHEMIN_CRT),
    (nfc(f"dce/{CHEMIN_NOTE}"), nfd(CHEMIN_NOTE)),
], ids=["préfixe dce/", "fragment NFC, chemin NFD"])
def test_cadre_trouve_la_piece_par_le_chemin_affiche(
        dossier: Path, capsys, fragment: str, chemin: str):
    assert main(["cadre", fragment, "--dossier", str(dossier)]) == 0
    sortie = capsys.readouterr().out
    assert sortie.startswith(f"Cadre de réponse — dce/{chemin}")


@pytest.mark.parametrize("fragment", [
    f"DCE/{CHEMIN_SCAN}",
    "dce/" + nfd(CHEMIN_SCAN),
], ids=["préfixe DCE/", "fragment NFD"])
def test_transcription_preparer_trouve_la_piece_par_le_chemin_affiche(
        dossier: Path, capsys, fragment: str):
    assert main(["transcription", "preparer", fragment,
                 "--dossier", str(dossier), "--json"]) == 0
    rendu = json.loads(capsys.readouterr().out)
    assert rendu["ok"] is True
    assert nfc(rendu["piece"]) == f"dce/{CHEMIN_SCAN}"


@pytest.fixture()
def ressources(tmp_path: Path, monkeypatch, capsys) -> Path:
    """Un espace de travail dont ressources/ porte deux PDF : l'un au nom
    composé (NFC), l'autre au nom décomposé (NFD)."""
    espace = tmp_path / "espace"
    assert main(["espace", str(espace)]) == 0
    capsys.readouterr()
    ressources = espace / "ressources"
    (ressources / "preuves").mkdir()
    ecrire_pdf(ressources / nfc("preuves/Attestation-Été.pdf"), [""])
    ecrire_pdf(ressources / nfd("preuves/Reçu-Été.pdf"), [""])
    monkeypatch.setenv("REMPORTE_BASE", str(ressources / "index-isole"))
    monkeypatch.chdir(espace / "DCEs")
    return ressources


@pytest.mark.parametrize(("fragment", "document"), [
    (nfd("ressources/preuves/Attestation-Été.pdf"), nfc("preuves/Attestation-Été.pdf")),
    (nfc("ressources/preuves/Reçu-Été.pdf"), nfd("preuves/Reçu-Été.pdf")),
], ids=["fragment NFD, document NFC", "fragment NFC, document NFD"])
def test_transcription_preparer_base_trouve_le_pdf_avec_le_prefixe_ressources(
        ressources: Path, capsys, fragment: str, document: str):
    assert main(["transcription", "preparer", fragment, "--base", "--json"]) == 0
    rendu = json.loads(capsys.readouterr().out)
    assert rendu["ok"] is True
    assert nfc(rendu["document"]) == nfc(document)


# ---------------------------------------------------------------------------
# A4 — messages inchangés
# ---------------------------------------------------------------------------

def test_lire_fragment_ambigu_et_absent_gardent_leurs_messages(dossier: Path, capsys):
    assert main(["lire", "PLAN", "--dossier", str(dossier)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "2 pièces contiennent « PLAN » :",
        "  dce/plans/Plan-interfaces.txt",
        f"  dce/{CHEMIN_PLAN}",
        "Précisez le fragment.",
    ]
    assert main(["lire", "zxqwj", "--dossier", str(dossier)]) == 1
    lignes = capsys.readouterr().out.splitlines()
    assert lignes[:2] == ["Aucune pièce dont le chemin contient « zxqwj ».", "Pièces du dossier :"]
    assert lignes[2:] == [f"  dce/{p['chemin']}" for p in _etat(dossier)["pieces"]]
