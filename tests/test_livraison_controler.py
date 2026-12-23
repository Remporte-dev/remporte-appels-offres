"""Tests de `remporte livraison controler` : le dossier de remise avant le dépôt.

Le contrôle est mécanique : noms, tailles, extensions, fichiers parasites. Il n'ouvre
aucune pièce, ne modifie rien, ne suit aucun lien symbolique. Les limites du règlement
de consultation et les pièces exigées (par leur nom exact) viennent de l'agent, en
arguments. Les fichiers d'essai sont fabriqués par les tests (données fictives).
"""

from __future__ import annotations

import builtins
import json
import os
from pathlib import Path

import pytest
from test_livraison_lot import (
    choisir_lots, empreintes_dossier, enregistrer_tri, tri_alloti,
)
from test_livraison_lot import dossier as dossier

from remporte import livraison
from remporte.cli import main

MO = 1024 * 1024
DOSSIER_LOT = "Lot 02 - Électricité courants forts"


@pytest.fixture()
def remise(dossier: Path, capsys) -> Path:
    """Dossier de remise du lot 02 (lot retenu par la commande de choix), créé par
    `livraison dossier`, avec trois pièces fabriquées."""
    enregistrer_tri(dossier, tri_alloti())
    choisir_lots(dossier, "02")
    assert main(["livraison", "dossier", "--lot", "02", "--dossier", str(dossier)]) == 0
    capsys.readouterr()
    cible = dossier / "reponse" / DOSSIER_LOT
    for nom, taille in (("DC1.pdf", 100), ("Mémoire technique.pdf", 2000), ("DPGF.xlsx", 300)):
        (cible / nom).write_bytes(b"x" * taille)
    return cible


def controler(capsys, dossier: Path, *options: str, en_json: bool = True):
    argv = ["livraison", "controler", "--lot", "02", "--dossier", str(dossier), *options]
    code = main(argv + (["--json"] if en_json else []))
    brut = capsys.readouterr()
    assert brut.err == "" or not en_json, brut.err
    assert "Traceback" not in brut.out + brut.err
    return code, (json.loads(brut.out) if en_json else brut.out)


def codes(donnees: dict, niveau: str | None = None) -> list[tuple[str, str | None]]:
    return [(c["code"], c["fichier"]) for c in donnees["constats"]
            if niveau is None or c["niveau"] == niveau]


def refuser(capsys, dossier: Path, *options: str, erreur: str) -> None:
    avant = empreintes_dossier(dossier)
    code, donnees = controler(capsys, dossier, *options)
    assert code == 1
    assert donnees == {"ok": False, "erreur": erreur}
    assert empreintes_dossier(dossier) == avant


def test_dossier_conforme_sans_constat(dossier: Path, remise: Path, capsys):
    code, donnees = controler(
        capsys, dossier, "--taille-max", "2", "--taille-totale-max", "5",
        "--formats", "pdf,xlsx", "--piece", "DC1.pdf", "--piece", "Mémoire technique.pdf",
        "--piece", "DPGF.xlsx")
    assert code == 0, donnees
    assert donnees["ok"] is True and donnees["constats"] == []
    assert donnees["fichiers"] == [
        {"nom": "DC1.pdf", "taille_octets": 100},
        {"nom": "DPGF.xlsx", "taille_octets": 300},
        {"nom": "Mémoire technique.pdf", "taille_octets": 2000}]
    assert donnees["total_octets"] == 2400
    assert donnees["dossier"] == str(remise.resolve())
    assert set(donnees) == {"ok", "dossier", "fichiers", "total_octets", "parasites",
                            "liens_symboliques", "constats"}


def test_sans_argument_le_dossier_est_seulement_liste(dossier: Path, remise: Path, capsys):
    (remise / "plan.dwg").write_bytes(b"x" * (50 * MO))
    code, donnees = controler(capsys, dossier)
    assert code == 0 and donnees["constats"] == []
    assert len(donnees["fichiers"]) == 4


def test_piece_exigee_absente_bloque_par_son_nom_exact(dossier: Path, remise: Path, capsys):
    """Le nom se compare exactement : aucune piece n'est devinée d'après un mot."""
    code, donnees = controler(capsys, dossier, "--piece", "DC1.pdf", "--piece", "DC2.pdf",
                              "--piece", "dpgf.xlsx")
    assert code == 1
    assert donnees["erreur"] == "Le dossier de remise a 2 points bloquants."
    assert codes(donnees, "bloquant") == [("piece_absente", "DC2.pdf"),
                                          ("piece_absente", "dpgf.xlsx")]
    # Les fichiers présents mais non attendus sont signalés, sans bloquer.
    assert codes(donnees, "alerte") == [("fichier_inattendu", "DPGF.xlsx"),
                                        ("fichier_inattendu", "Mémoire technique.pdf")]
    assert donnees["constats"][0]["message"] == "Pièce exigée absente : DC2.pdf."


def test_sans_piece_exigee_aucun_fichier_n_est_inattendu(dossier: Path, remise: Path, capsys):
    _, donnees = controler(capsys, dossier)
    assert not [c for c in donnees["constats"] if c["code"] == "fichier_inattendu"]


def test_piece_dans_un_sous_dossier_par_son_chemin_relatif(dossier: Path, remise: Path, capsys):
    (remise / "Annexes").mkdir()
    (remise / "Annexes" / "Plan.pdf").write_bytes(b"x")
    for nom, attendu in (("Annexes/Plan.pdf", 0), ("Annexes\\Plan.pdf", 0), ("Plan.pdf", 1)):
        code, donnees = controler(capsys, dossier, "--piece", nom)
        assert (code == 1) == bool(attendu), (nom, donnees["constats"])


def test_taille_d_un_fichier_a_la_limite_et_au_dessus(dossier: Path, remise: Path, capsys):
    (remise / "Juste.pdf").write_bytes(b"x" * (2 * MO))
    (remise / "Trop.pdf").write_bytes(b"x" * (2 * MO + 1))
    code, donnees = controler(capsys, dossier, "--taille-max", "2")
    assert code == 1
    assert codes(donnees, "bloquant") == [("fichier_trop_gros", "Trop.pdf")]
    assert donnees["constats"][0]["message"] == (
        "Fichier trop gros : Trop.pdf (2,1 Mo pour 2 Mo au plus).")


def test_taille_totale_du_dossier(dossier: Path, remise: Path, capsys):
    (remise / "Gros.pdf").write_bytes(b"x" * (3 * MO))
    code, donnees = controler(capsys, dossier, "--taille-totale-max", "2,5")
    assert code == 1
    assert codes(donnees, "bloquant") == [("total_trop_gros", None)]
    assert donnees["constats"][0]["message"] == "Dossier trop gros : 3,1 Mo pour 2,5 Mo au plus."


def test_formats_admis_par_l_extension_sans_tenir_compte_de_la_casse(
        dossier: Path, remise: Path, capsys):
    (remise / "Plan.DWG").write_bytes(b"x")
    (remise / "Lisezmoi").write_bytes(b"x")
    (remise / "Scan.PDF").write_bytes(b"x")
    (remise / "Archive.tar.gz").write_bytes(b"x")
    code, donnees = controler(capsys, dossier, "--formats", ".PDF, xlsx")
    assert code == 1
    assert codes(donnees, "bloquant") == [
        ("format_non_admis", "Archive.tar.gz"), ("format_non_admis", "Lisezmoi"),
        ("format_non_admis", "Plan.DWG")]
    messages = {c["fichier"]: c["message"] for c in donnees["constats"]}
    assert messages["Lisezmoi"] == "Format non admis : Lisezmoi (sans extension)."
    assert messages["Plan.DWG"] == "Format non admis : Plan.DWG (.dwg)."


PARASITES = {
    "~$DPGF.xlsx": "verrou_office", ".~lock.Memo.odt#": "verrou_office",
    ".DS_Store": "fichier_parasite", "._DC1.pdf": "fichier_parasite",
    "Thumbs.db": "fichier_parasite", "desktop.ini": "fichier_parasite",
    "brouillon.TMP": "fichier_parasite",
}


def test_fichiers_parasites_signales_ecartes_et_jamais_supprimes(
        dossier: Path, remise: Path, capsys):
    for nom in PARASITES:
        (remise / nom).write_bytes(b"x" * (3 * MO))
    (remise / "__MACOSX").mkdir()
    (remise / "__MACOSX" / "DC1.pdf").write_bytes(b"x")
    avant = empreintes_dossier(dossier)
    code, donnees = controler(capsys, dossier, "--taille-max", "1", "--formats", "pdf,xlsx",
                              "--taille-totale-max", "1")
    assert code == 0, donnees
    assert donnees["total_octets"] == 2400                 # aucun parasite n'est compté
    assert [f["nom"] for f in donnees["fichiers"]] == [
        "DC1.pdf", "DPGF.xlsx", "Mémoire technique.pdf"]
    assert {p["nom"]: p["code"] for p in donnees["parasites"]} == {
        **PARASITES, "__MACOSX/": "fichier_parasite"}
    assert sorted(codes(donnees, "alerte")) == sorted(
        [(code_, nom) for nom, code_ in PARASITES.items()]
        + [("fichier_parasite", "__MACOSX/")])
    assert not codes(donnees, "bloquant")
    messages = {c["fichier"]: c["message"] for c in donnees["constats"]}
    assert messages["~$DPGF.xlsx"] == (
        "Verrou d'Office oublié (fichier ouvert dans Word, Excel ou PowerPoint) : "
        "~$DPGF.xlsx (écarté du contrôle, non supprimé).")
    assert empreintes_dossier(dossier) == avant            # rien n'a bougé
    assert all((remise / nom).exists() for nom in PARASITES)


def test_lien_symbolique_signale_sans_etre_suivi(dossier: Path, remise: Path, tmp_path: Path,
                                                 capsys):
    exterieur = tmp_path / "exterieur"
    exterieur.mkdir()
    (exterieur / "Secret.pdf").write_bytes(b"x" * (9 * MO))
    try:
        os.symlink(exterieur, remise / "Dossier lié", target_is_directory=True)
        os.symlink(exterieur / "Secret.pdf", remise / "Pièce liée.pdf")
    except (OSError, NotImplementedError):
        pytest.skip("liens symboliques indisponibles sur ce système")
    code, donnees = controler(capsys, dossier, "--taille-max", "1")
    assert code == 0, donnees
    assert donnees["total_octets"] == 2400
    assert sorted(lien["nom"] for lien in donnees["liens_symboliques"]) == [
        "Dossier lié", "Pièce liée.pdf"]
    assert sorted(codes(donnees, "alerte")) == [
        ("lien_symbolique", "Dossier lié"), ("lien_symbolique", "Pièce liée.pdf")]
    assert not [f for f in donnees["fichiers"] if "Secret" in f["nom"]]


def test_aucune_piece_n_est_ouverte(dossier: Path, remise: Path, capsys, monkeypatch):
    """Le contrôle ne lit que les noms et les tailles : ouvrir un fichier du dossier
    de remise fait échouer le test."""
    (remise / "~$DPGF.xlsx").write_bytes(b"x")
    ouvrir = builtins.open
    racine = str(remise.resolve())

    def interdit(fichier, *args, **kwargs):
        if str(fichier).startswith(racine):
            raise AssertionError(f"pièce ouverte : {fichier}")
        return ouvrir(fichier, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", interdit)
    code, donnees = controler(capsys, dossier, "--formats", "pdf,xlsx", "--taille-max", "1")
    assert code == 0, donnees


def test_le_dossier_n_est_jamais_modifie(dossier: Path, remise: Path, capsys):
    (remise / "~$DPGF.xlsx").write_bytes(b"x")
    avant = empreintes_dossier(dossier)
    for options in ((), ("--piece", "Absente.pdf"), ("--taille-max", "0,0001")):
        controler(capsys, dossier, *options)
        assert empreintes_dossier(dossier) == avant


@pytest.mark.parametrize("options, erreur", [
    (("--taille-max", "0"), "--taille-max invalide : 0 (attendu : un nombre de Mo supérieur à "
                            "0, par exemple 5 ou 2,5)."),
    (("--taille-max", "gros"), "--taille-max invalide : gros (attendu : un nombre de Mo "
                               "supérieur à 0, par exemple 5 ou 2,5)."),
    (("--taille-totale-max", "-3"), "--taille-totale-max invalide : -3 (attendu : un nombre de "
                                    "Mo supérieur à 0, par exemple 5 ou 2,5)."),
    (("--formats", "pdf,;"), "--formats invalide : pdf,; (attendu : des extensions séparées "
                             "par des virgules, par exemple pdf,docx,xlsx)."),
    (("--formats", ","), "--formats invalide : , (attendu : des extensions séparées par des "
                         "virgules, par exemple pdf,docx,xlsx)."),
    (("--piece", "../DC1.pdf"), "--piece invalide : '../DC1.pdf' (attendu : le nom exact du "
                                "fichier, relatif au dossier de remise)."),
    (("--piece", "/etc/passwd"), "--piece invalide : '/etc/passwd' (attendu : le nom exact du "
                                 "fichier, relatif au dossier de remise)."),
    (("--piece", "A//B.pdf"), "--piece invalide : 'A//B.pdf' (attendu : le nom exact du "
                              "fichier, relatif au dossier de remise)."),
])
def test_arguments_invalides_refuses_sans_rien_ecrire(dossier: Path, remise: Path, capsys,
                                                      options, erreur):
    refuser(capsys, dossier, *options, erreur=erreur)


def test_dossier_de_remise_absent_est_refuse(dossier: Path, capsys):
    enregistrer_tri(dossier, tri_alloti())
    choisir_lots(dossier, "02")
    capsys.readouterr()
    refuser(capsys, dossier, erreur="Le dossier de remise n'existe pas : créez-le avec "
                                    "`remporte livraison dossier`.")


def test_lot_non_retenu_est_refuse(dossier: Path, remise: Path, capsys):
    code, donnees = controler(capsys, dossier)             # le lot 02 est retenu : passe
    assert code == 0
    code = main(["livraison", "controler", "--lot", "05", "--dossier", str(dossier), "--json"])
    assert code == 1
    assert json.loads(capsys.readouterr().out) == {
        "ok": False, "erreur": "Le lot 05 n'a pas été retenu."}


def test_sortie_texte(dossier: Path, remise: Path, capsys):
    (remise / "~$DPGF.xlsx").write_bytes(b"x")
    code, texte = controler(capsys, dossier, "--piece", "DC1.pdf", "--piece", "DC2.pdf",
                            en_json=False)
    assert code == 1
    assert texte.splitlines() == [
        "Dossier de remise : 3 fichiers, 0,1 Mo.",
        "À lever avant le dépôt :",
        "- Pièce exigée absente : DC2.pdf.",
        "À vérifier :",
        "- Fichier présent, non attendu : DPGF.xlsx.",
        "- Fichier présent, non attendu : Mémoire technique.pdf.",
        "- Verrou d'Office oublié (fichier ouvert dans Word, Excel ou PowerPoint) : "
        "~$DPGF.xlsx (écarté du contrôle, non supprimé).",
        f"Dossier : {remise.resolve()}",
    ]


def test_mo_arrondi_vers_le_haut():
    assert livraison._mo(0) == "0 Mo"
    assert livraison._mo(1) == "0,1 Mo"
    assert livraison._mo(2 * MO) == "2 Mo"
    assert livraison._mo(2 * MO + 1) == "2,1 Mo"
    assert livraison._mo(5 * MO // 2) == "2,5 Mo"
