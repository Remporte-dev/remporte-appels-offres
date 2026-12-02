"""Cas propres à Windows : chemin trop profond signalé « introuvable » (code 3),
et dossier source dont un sous-dossier ne peut pas être créé."""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path

from remporte import lecture
from remporte.chemins import diagnostic_chemin_trop_long
from remporte.cli import main


class _ErreurWindows3(OSError):
    """OSError portant le code Windows 3 (chemin introuvable), sur tout système."""

    winerror = 3


def _profond(longueur: int) -> str:
    chemin = "C:\\Remporte\\DCEs\\dce"
    while len(chemin) < longueur:
        chemin += "\\dossier-profond"
    return chemin + "\\Annexe.pdf"


def test_code_windows_3_sur_chemin_long_est_un_chemin_trop_long():
    erreur = _ErreurWindows3(2, "Le chemin d'accès spécifié est introuvable", _profond(300))
    assert diagnostic_chemin_trop_long(erreur)


def test_code_windows_3_sur_chemin_court_reste_introuvable():
    erreur = _ErreurWindows3(2, "Le chemin d'accès spécifié est introuvable", "C:\\dce\\Annexe.pdf")
    assert diagnostic_chemin_trop_long(erreur) is None


def _source_avec_sous_dossier_refuse(tmp_path: Path, monkeypatch) -> Path:
    source = tmp_path / "dce-source"
    (source / "lisible").mkdir(parents=True)
    (source / "lisible" / "RC.txt").write_text("Règlement de la consultation.", encoding="utf-8")
    (source / "profond" / "niveau").mkdir(parents=True)
    (source / "profond" / "niveau" / "Annexe.txt").write_text("Annexe rangée profond.", encoding="utf-8")
    (source / "Z dernier.txt").write_text("Cahier des clauses.", encoding="utf-8")
    vrai_mkdir = os.mkdir

    def mkdir(chemin, *args, **kwargs):
        if "profond" in os.fspath(chemin) and "dce-source" not in os.fspath(chemin):
            raise _ErreurWindows3(2, "Le chemin d'accès spécifié est introuvable", os.fspath(chemin))
        return vrai_mkdir(chemin, *args, **kwargs)

    monkeypatch.setattr(os, "mkdir", mkdir)
    return source


def test_dossier_source_sous_dossier_impossible_saute_ses_fichiers(tmp_path, monkeypatch):
    source = _source_avec_sous_dossier_refuse(tmp_path, monkeypatch)
    cible = tmp_path / "cible"

    fichiers, complet, non_extraits = lecture.decompresser_avec_etat(source, cible)

    obtenus = sorted(p.relative_to(cible).as_posix() for p in fichiers)
    assert obtenus == ["Z dernier.txt", "lisible/RC.txt"]
    assert complet is False
    assert non_extraits == [{"nom": "profond/niveau/Annexe.txt",
                             "motif": "Le chemin d'accès spécifié est introuvable"}]


def test_init_sur_dossier_source_sous_dossier_impossible_sort_en_zero(tmp_path, monkeypatch, capsys):
    source = _source_avec_sous_dossier_refuse(tmp_path, monkeypatch)
    dossier = tmp_path / "reponse"

    code = main(["init", str(source), "--dossier", str(dossier), "--json"])

    assert code == 0
    donnees = json.loads(capsys.readouterr().out)
    assert [e["nom"] for e in donnees["non_extraits"]] == ["profond/niveau/Annexe.txt"]
    assert sorted(p["chemin"] for p in donnees["pieces"]) == ["Z dernier.txt", "lisible/RC.txt"]


def test_nom_trop_long_rejete_par_la_bibliotheque_c_de_windows():
    """Sous Windows, `open` passe par la bibliothèque C : un composant de plus de
    255 caractères y sort en EINVAL (« Invalid argument »), sans code Windows."""
    nom = "C:\\Remporte\\DCEs\\dce\\DCE\\Plan-" + "a" * 300 + ".pdf"
    erreur = OSError(errno.EINVAL, "Invalid argument", nom)
    assert diagnostic_chemin_trop_long(erreur)


def test_argument_invalide_sur_nom_court_reste_tel_quel():
    erreur = OSError(errno.EINVAL, "Invalid argument", "C:\\dce\\Plan:v2.pdf")
    assert diagnostic_chemin_trop_long(erreur) is None
