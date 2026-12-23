"""Tests de `remporte chiffrage controler` et des « Paramètres de chiffrage ».

Le dossier de réponse (espace de travail, lots retenus), le bordereau fabriqué par
openpyxl et le relevé des postes viennent des aides de `test_chiffrage_preparer.py` ;
le tarif importé dans la base des prix de l'espace, de celles de
`test_prix_import.py`. `choix.json`, `prix-corriges.json` et `arbitrages-prix.json`
sont écrits par le test, comme le ferait l'agent. Données fictives seulement.

Chaque contrôle se vérifie par son message exact, son niveau, son poste, le code
retour et l'état de `controles.json` ; la base des prix, la fiche, le bordereau et
les fichiers de l'agent gardent leur empreinte sha256 d'un appel à l'autre.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from test_chiffrage_preparer import (
    CHEMIN_POSTES, ENTETE, correspondance, deposer_bordereau, ecrire_json, feuille,
    preparer,
)
from test_chiffrage_preparer import reponse as reponse
from test_livraison_lot import choisir_lots, empreinte, empreintes_dossier
from test_prix_import import (
    LIGNES_BASE, correspondance_base, deposer_tarif, fabriquer_correspondance,
    importer_tarif_base,
)

from remporte.cli import main

# ---------------------------------------------------------------------------
# Données fictives : bordereau, tarif, fiche
# ---------------------------------------------------------------------------

DOSSIER_LOT = "chiffrage/lot-02"
CHEMIN_BORDEREAU = "dce/DPGF lot 02.xlsx"
CHEMIN_CONTROLES = f"{DOSSIER_LOT}/controles.json"
TARIF = "tarif-exemple.xlsx"
DATE_TARIF = (date.today() - timedelta(days=30)).isoformat()

# Onglet « DPGF » du bordereau, 7 colonnes A à G ; en-tête en ligne 2.
LIGNES_BORDEREAU = [
    ["Bordereau de prix — Lot 02 (fictif)", None] + [None] * 5,           # 1 titre
    ENTETE,                                                                  # 2 en-tête
    ["1.1", "Installation de chantier", "u", 1, None, "=D3*E3", None],     # 3
    ["2.1", "2.1 Distribution", None, None, None, None, None],             # 4 chapitre
    ["2.1.1", "Câble U1000 R2V 3G2,5 sous fourreau", "ml", 120, None, "=D5*E5", None],
    ["2.1.2", "Boîte de dérivation étanche", "u", 12, None, "=D6*E6", 42.5],  # 6 imposé
    ["2.1.3", "Prise de courant 16 A", "u", 40, None, "=D7*E7", None],     # 7
    [None, "Sous-total 2.1", None, None, None, "=SUM(F5:F7)", None],       # 8 total
    ["2.2", "2.2 Éclairage", None, None, None, None, None],                # 9 chapitre
    ["2.2.1", "Luminaire LED 20 W", "u", 8, None, "=D10*E10", None],       # 10
    ["2.2.2", "Sonnerie de porte (fournie par le lot 01)", "u", "PM", None, None, None],
    ["2.3", "2.3 Appareillage", None, None, None, None, None],             # 12 chapitre
    ["2.3.1", "Interrupteur va-et-vient étanche", "u", 6, None, "=D13*E13", None],
    ["2.3.2", "Tableau électrique général", "u", 1, None, "=D14*E14", None],
    ["2.3.3", "Réglage et essais", "Ens. pl.", 1, None, None, None],       # 15 unité inconnue
    ["2.3.4", "Réglage des protections (déplacement)", None, 1, None, "=D16*E16", None],
    [None, "Total HT", None, None, None, "=SUM(F5:F16)", None],            # 17 total
]
POSTES = ["1.1", "2.1.1", "2.1.2", "2.1.3", "2.2.1", "2.2.2", "2.3.1", "2.3.2", "2.3.3", "2.3.4"]
CHIFFRES = [p for p in POSTES if p != "2.2.2"]        # tout sauf le poste pour mémoire
DESIGNATIONS = {ligne[0]: ligne[1] for ligne in LIGNES_BORDEREAU if ligne[0]}
ACHAT = ["2.1.1", "2.1.3", "2.2.1"]                    # postes chiffrés par un prix d'achat

# Sources dans la base (lignes Excel 4, 5 et 8 du tarif de `test_prix_import`).
CABLE = {"fichier": TARIF, "onglet": "Tarif", "ligne": 4}
PRISE = {"fichier": TARIF, "onglet": "Tarif", "ligne": 5}
LUMINAIRE = {"fichier": TARIF, "onglet": "Tarif", "ligne": 8}
SRC_CABLE = f"{TARIF}, onglet Tarif, ligne 4"
SRC_PRISE = f"{TARIF}, onglet Tarif, ligne 5"
SRC_LUMINAIRE = f"{TARIF}, onglet Tarif, ligne 8"

PARAMETRES = {"taux_horaire_ht": "48 €", "remise_pct": "30 %", "coefficient": "1,35"}
LIBELLES = {"taux_horaire_ht": "Taux horaire HT (€) facturé",
            "remise_pct": "Remise matières (%)", "coefficient": "Coefficient de vente"}
CLES_CONTROLES = {"version", "lot", "controle_le", "bloquant", "bordereau", "type",
                  "parametres", "total_ht", "total_complet", "provisions_ht",
                  "manque_a_gagner_ht", "estimations_ht", "resume", "lignes", "constats",
                  "empreinte"}
CLES_LIGNE = {"poste", "designation", "unite", "quantite", "pour_memoire",
              "pu_entreprise_ht", "prix_impose_ht", "pu_ht", "montant_ht",
              "manque_a_gagner_ht", "provision", "statut", "composants"}
CLES_COMPOSANT = {"type", "libelle", "nature", "reference", "unite", "source", "date_tarif",
                  "prix_source_ht", "quantite_par_ouvrage", "heures", "vente_ht", "hypothese"}
CLES_CONSTAT = {"niveau", "code", "poste", "message"}
CLES_RESUME = {"postes", "chiffres", "pour_memoire", "provisions", "estimations",
                "bloquants", "alertes"}

JUSTIFICATION = "Tarif habituel de l'entreprise, validé par M. Martin le 28/11."
PRECISION = "Temps donné par M. Martin le 28/11"
CORRECTIONS = {"version": 1, "corrections": [
    {"id": "C1", "designation": "Interrupteur va-et-vient étanche posé", "unite": "u",
     "prix_unitaire_ht": 38.5, "nature": "vente_fourni_pose", "auteur": "Camille Exemple",
     "date": "2026-11-30", "precision": "Prix pratiqué sur un chantier récent (fictif)."}]}
AUCUN_ACCORD = {"version": 1, "accords": []}


# ---------------------------------------------------------------------------
# Fabriques : choix.json, prix-corriges.json, arbitrages-prix.json, fiche
# ---------------------------------------------------------------------------

def prix(source: dict, designation: str, pu, **complements) -> dict:
    """Composant « prix » : la source recopiée du résultat de `prix chercher`."""
    return {"type": "prix", "source": dict(source), "designation": designation,
            "prix_unitaire_ht": pu, "hypothese": None, **complements}


def prix_corrige(correction: str, **complements) -> dict:
    return {"type": "prix_corrige", "correction": correction, "hypothese": None, **complements}


def pose(heures: float, precision: str = PRECISION) -> dict:
    return {"type": "pose", "heures": heures, "origine": "utilisateur", "precision": precision}


def provision(montant: float, hypothese: str, *, origine: str = "utilisateur",
              precision: str = "Montant donné par M. Martin le 28/11", **complements) -> dict:
    return {"type": "provision", "montant_ht": montant, "hypothese": hypothese,
            "origine": origine, "precision": precision, **complements}


def choix(poste: str, composants: list, **complements) -> dict:
    donnees = {"poste": poste, "composants": composants, "quantite": None,
               "origine_quantite": None, "justification": JUSTIFICATION,
               "question_acheteur": None}
    donnees.update(complements)
    return donnees


def choix_nominal() -> dict:
    """Les choix de l'agent pour les neuf postes chiffrés du bordereau de test
    (le poste pour mémoire n'a pas de choix) : deux prix d'achat, un prix
    corrigé, quatre provisions, deux poses."""
    return {"version": 1, "choix": [
        choix("1.1", [provision(350, "Installation de chantier selon le CCTP, à confirmer par devis.")]),
        choix("2.1.1", [prix(CABLE, "Câble U1000 R2V 3G2,5", 1.125), pose(0.08)]),
        choix("2.1.2", [provision(40, "Boîte étanche posée, enveloppe donnée par l'utilisateur.")]),
        choix("2.1.3", [prix(PRISE, "Prise de courant 16 A", 4.2)]),
        choix("2.2.1", [prix(LUMINAIRE, "Luminaire LED 20 W", 89.5)]),
        choix("2.3.1", [prix_corrige("C1")]),
        choix("2.3.2", [provision(1850, "Tableau selon le schéma unifilaire du bureau d'études.")]),
        choix("2.3.3", [provision(120, "Essais réalisés par un organisme agréé, forfait habituel.")],
              question_acheteur={"question": "Les essais sont-ils réalisés par le bureau de contrôle ?",
                                 "hypothese": "Essais réalisés par notre lot."}),
        choix("2.3.4", [pose(2)]),
    ]}


def remplacer(donnees: dict, poste: str, **complements) -> dict:
    """Choix nominal dont le choix d'un poste reçoit des champs (composants,
    justification…) ; `composants`, `quantite`… remplacent ceux d'origine."""
    for c in donnees["choix"]:
        if c["poste"] == poste:
            c.update(complements)
            return donnees
    raise AssertionError(poste)


def retirer(donnees: dict, poste: str) -> dict:
    donnees["choix"] = [c for c in donnees["choix"] if c["poste"] != poste]
    return donnees


def accord(prix_impose: float, reponse: str = "Accepter le PU imposé de 42,50 € pour ce lot.",
           auteur: str = "Camille Exemple") -> dict:
    return {"version": 1, "accords": [{"poste": "3.1", "prix_impose_ht": prix_impose,
                                       "reponse": reponse, "auteur": auteur,
                                       "date": "2026-11-30"}]}


FICHE_EN_TETE = """# Fiche entreprise

> Fiche fictive de test.

## Identité

| | |
|---|---|
| Raison sociale | Entreprise Exemple |

## Moyens

Locaux et matériel (fictif).

"""


def fiche(**valeurs) -> str:
    """Fiche entreprise : deux sections sans effet sur le chiffrage, puis
    « Paramètres de chiffrage » ; un paramètre non donné garde « à remplir »."""
    lignes = ["## Paramètres de chiffrage", "",
              "Valeurs données par l'entreprise, jamais estimées par l'agent.", "",
              "| Paramètre | Valeur |", "|---|---|"]
    lignes += [f"| {libelle} | {valeurs.get(cle, '<!-- à remplir -->')} |"
               for cle, libelle in LIBELLES.items()]
    return FICHE_EN_TETE + "\n".join(lignes) + "\n"


def espace_de(dossier: Path) -> Path:
    """Espace de travail qui contient le dossier de réponse (`DCEs/<dossier>`)."""
    return dossier.parent.parent


def ecrire_fiche(dossier: Path, texte: str) -> Path:
    chemin = espace_de(dossier) / "ressources" / "fiche-entreprise.md"
    chemin.write_text(texte, encoding="utf-8")
    return chemin


def base_des_prix(dossier: Path) -> Path:
    return espace_de(dossier) / "ressources" / ".index" / "prix.sqlite"


# ---------------------------------------------------------------------------
# Aides d'appel
# ---------------------------------------------------------------------------

def importer(capsys, monkeypatch, dossier: Path, *, nom: str = TARIF, lignes=None,
             date_tarif: str = "__defaut__", nature: str = "achat_fourniture",
             **feuille) -> Path:
    """Dépose (ou remplace) un tarif dans `ressources/prix/` de l'espace et
    l'importe ; les commandes `prix` lisent l'espace depuis le répertoire courant."""
    racine = espace_de(dossier)
    with monkeypatch.context() as m:
        m.chdir(racine)
        tarif = deposer_tarif(racine, nom=nom, lignes=lignes)
        corr = fabriquer_correspondance(
            racine / f"corr-{nom}.json",
            {**correspondance_base(date_tarif=date_tarif, **feuille), "nature": nature})
        importer_tarif_base(capsys, tarif, corr)
    capsys.readouterr()
    return tarif


def relevé(capsys, dossier: Path, lignes=None, *, entete: int = 2, type_: str = "DPGF",
           colonnes=None, nom: str = "DPGF lot 02.xlsx") -> Path:
    """Dépose un bordereau sous dce/ (celui de test par défaut) et relève les
    postes du lot 02 ; un bordereau réduit porte son en-tête en ligne 1."""
    bordereau = deposer_bordereau(dossier, LIGNES_BORDEREAU if lignes is None else lignes, nom=nom)
    corr = ecrire_json(dossier / "corr-bordereau.json", correspondance(
        type_=type_, feuilles=[feuille(ligne_entete=entete, colonnes=colonnes)]))
    code, _ = preparer(capsys, dossier, "--correspondance", str(corr), bordereau=bordereau)
    assert code == 0
    return bordereau


def controler(capsys, dossier: Path, *, lot: str | None = "02",
              en_json: bool = True) -> tuple[int, dict | str]:
    """Appelle `chiffrage controler` et rend (code, objet JSON de stdout ou texte)."""
    argv = ["chiffrage", "controler"]
    if lot is not None:
        argv += ["--lot", lot]
    argv += ["--dossier", str(dossier)] + (["--json"] if en_json else [])
    code = main(argv)
    brut = capsys.readouterr()
    assert "Traceback" not in brut.out + brut.err
    if en_json:
        assert brut.err == "", brut.err
        return code, json.loads(brut.out)
    assert brut.err == "", brut.err
    return code, brut.out


def controle(capsys, dossier: Path, donnees: dict | None = None, *,
             corrections: dict | None = CORRECTIONS, accords: dict | None = AUCUN_ACCORD,
             lot: str = "02") -> tuple[int, dict]:
    """Écrit les fichiers de l'agent puis contrôle ; rend (code, objet JSON)."""
    ecrire_fichiers_de_l_agent(dossier, donnees, corrections=corrections, accords=accords)
    return controler(capsys, dossier, lot=lot)


def ecrire_fichiers_de_l_agent(dossier: Path, donnees: dict | None = None, *,
                               corrections: dict | None = CORRECTIONS,
                               accords: dict | None = AUCUN_ACCORD) -> None:
    """choix.json, prix-corriges.json et arbitrages-prix.json du lot 02, comme
    l'agent les écrit (`None` : fichier absent)."""
    cible = dossier / DOSSIER_LOT
    ecrire_json(cible / "choix.json", choix_nominal() if donnees is None else donnees)
    if corrections is None:
        (cible / "prix-corriges.json").unlink(missing_ok=True)
    else:
        ecrire_json(cible / "prix-corriges.json", corrections)
    if accords is None:
        (cible / "arbitrages-prix.json").unlink(missing_ok=True)
    else:
        ecrire_json(cible / "arbitrages-prix.json", accords)


def lire_controles(dossier: Path) -> dict:
    """controles.json, en contrôlant sa forme (UTF-8, indentation 2, saut final)."""
    texte = (dossier / CHEMIN_CONTROLES).read_text(encoding="utf-8")
    donnees = json.loads(texte)
    assert texte == json.dumps(donnees, ensure_ascii=False, indent=2) + "\n"
    return donnees


def refuser(capsys, dossier: Path, *options: str, erreur: str | None = None,
            fragment: str | None = None, en_json: bool = True, lot: str | None = "02") -> str:
    """Refus attendu : code 1, rien d'écrit ; en JSON `{"ok": false, "erreur": …}`
    sur stdout, sinon « Erreur : … » sur stderr. Rend le message."""
    avant = empreintes_dossier(dossier)
    argv = ["chiffrage", "controler"]
    if lot is not None:
        argv += ["--lot", lot]
    argv += ["--dossier", str(dossier), *options] + (["--json"] if en_json else [])
    code = main(argv)
    brut = capsys.readouterr()
    assert code == 1, f"code {code}, attendu 1"
    assert "Traceback" not in brut.out + brut.err
    if en_json:
        donnees = json.loads(brut.out)
        assert set(donnees) == {"ok", "erreur"}, donnees
        assert donnees["ok"] is False
        assert brut.err == ""
        message = donnees["erreur"]
    else:
        assert brut.out == "", brut.out
        assert brut.err.startswith("Erreur : "), brut.err
        message = brut.err[len("Erreur : "):].rstrip("\n")
    if erreur is not None:
        assert message == erreur, message
    if fragment is not None:
        assert fragment in message, message
    assert empreintes_dossier(dossier) == avant
    return message


def lignes_de(donnees: dict) -> dict[str, dict]:
    return {ligne["poste"]: ligne for ligne in donnees["lignes"]}


def constats(donnees: dict, code: str | None = None, niveau: str | None = None) -> list[dict]:
    return [c for c in donnees["constats"]
            if (code is None or c["code"] == code) and (niveau is None or c["niveau"] == niveau)]


def verifie_constat(donnees: dict, code: str, niveau: str, poste: str | None,
                    message: str) -> dict:
    """Le constat de ce code sur ce poste est unique et vaut exactement celui
    attendu (niveau, code, poste, message — et rien d'autre)."""
    trouves = [c for c in donnees["constats"] if c["code"] == code and c["poste"] == poste]
    assert len(trouves) == 1, trouves
    assert trouves[0] == {"niveau": niveau, "code": code, "poste": poste, "message": message}
    return trouves[0]


def empreintes_canoniques(lignes: list, total) -> set[str]:
    """sha256 du JSON canonique de {"lignes", "total_ht"} (clés triées, séparateurs
    compacts), avec et sans échappement des caractères non ASCII."""
    objet = {"lignes": lignes, "total_ht": total}
    return {
        hashlib.sha256(json.dumps(objet, sort_keys=True, separators=(",", ":"),
                                  ensure_ascii=ascii_).encode("utf-8")).hexdigest()
        for ascii_ in (True, False)
    }


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def lot(reponse: Path, monkeypatch, capsys) -> Path:
    """Dossier de réponse du lot 02 : postes relevés, tarif importé dans la base
    des prix de l'espace, fiche avec les trois paramètres ; répertoire courant
    hors de l'espace (l'espace se trouve depuis le dossier de réponse)."""
    relevé(capsys, reponse)
    importer(capsys, monkeypatch, reponse)
    ecrire_fiche(reponse, fiche(**PARAMETRES))
    capsys.readouterr()
    return reponse


# ---------------------------------------------------------------------------
# Le gabarit de la fiche et la lecture des paramètres
# ---------------------------------------------------------------------------

def test_gabarit_gagne_la_section_parametres_de_chiffrage_apres_moyens(tmp_path: Path):
    """La fiche créée par `remporte espace` porte, après « Moyens », la section
    « Paramètres de chiffrage » et ses trois libellés (dont « Taux horaire HT (€)
    facturé »), à remplir ; les sections existantes sont inchangées et dans
    l'ordre ; sans valeur, les trois paramètres sont absents."""
    from remporte.chiffrage import lire_parametres

    racine = tmp_path / "Espace"
    assert main(["espace", str(racine)]) == 0
    texte = (racine / "ressources" / "fiche-entreprise.md").read_text(encoding="utf-8")
    titres = [ligne[3:] for ligne in texte.splitlines() if ligne.startswith("## ")]
    assert titres == ["Identité", "Chiffres", "Métier", "Références", "Équipe clé",
                      "Certifications, qualifications, assurances", "Moyens",
                      "Paramètres de chiffrage"]
    section = texte.split("## Paramètres de chiffrage", 1)[1]
    for libelle in LIBELLES.values():
        assert f"| {libelle} | <!-- à remplir --> |" in section, libelle
    assert "| Raison sociale | <!-- à remplir --> |" in texte   # sections existantes
    assert lire_parametres(texte) == {"taux_horaire_ht": None, "remise_pct": None,
                                      "coefficient": None}


def test_lire_parametres_lit_la_section_et_les_trois_valeurs():
    from remporte.chiffrage import lire_parametres

    texte = fiche(taux_horaire_ht="48 €", remise_pct="30 %", coefficient="1,35")
    assert lire_parametres(texte) == {"taux_horaire_ht": 48.0, "remise_pct": 30.0,
                                      "coefficient": 1.35}


def test_lire_parametres_reconnait_les_libelles_et_garde_la_premiere_ligne():
    """Libellés en minuscules sans accents : « commence par » ; seule la première
    ligne reconnue compte ; la section s'arrête au titre suivant ; `€`, `%` et les
    commentaires HTML sont retirés de la valeur."""
    from remporte.chiffrage import lire_parametres

    texte = FICHE_EN_TETE + """## Paramètres de chiffrage

| Paramètre | Valeur |
|---|---|
| TAUX HORAIRE HT (€) facturé | 52,50 € |
| Remise matières (%) | <!-- accordée par M. Martin --> 12,5 % |
| Coefficient de vente | 1,2 |
| Remise matières (%) — ancien tarif | 30 % |
| Taux horaire HT (€) facturé (marge) | 60 € |
| Remise déplacement (%) | 10 % |

## Autre section

| Paramètre | Valeur |
|---|---|
| Taux horaire HT (€) facturé | 99 € |
"""
    assert lire_parametres(texte) == {"taux_horaire_ht": 52.5, "remise_pct": 12.5,
                                      "coefficient": 1.2}


def test_lire_parametres_valeur_vide_ou_commentee_absente():
    from remporte.chiffrage import lire_parametres

    texte = fiche(taux_horaire_ht="48 €", remise_pct="", coefficient="à demander")
    assert lire_parametres(texte) == {"taux_horaire_ht": 48.0, "remise_pct": None,
                                      "coefficient": None}
    assert lire_parametres(fiche(coefficient="-"))["coefficient"] is None


def test_lire_parametres_bornes_et_fiche_sans_section():
    """Remise 0 % et 99,9 % : dans les bornes, lues comme telles (0 n'est pas
    « absent ») ; fiche vide ou sans section : les trois paramètres sont absents."""
    from remporte.chiffrage import lire_parametres

    assert lire_parametres(fiche(remise_pct="0 %"))["remise_pct"] == 0.0
    assert lire_parametres(fiche(remise_pct="99,9 %"))["remise_pct"] == 99.9
    attendu = {"taux_horaire_ht": None, "remise_pct": None, "coefficient": None}
    assert lire_parametres("") == attendu
    assert lire_parametres(FICHE_EN_TETE + "## Paramètres de vente\n\n| Taux horaire | 48 € |\n") == attendu
    assert lire_parametres(FICHE_EN_TETE) == attendu


# ---------------------------------------------------------------------------
# Prérequis : dossier de réponse, lot, dossier du lot, choix
# ---------------------------------------------------------------------------

def test_hors_dossier_de_reponse_rend_le_code_2(tmp_path: Path, monkeypatch, capsys):
    """Sans dossier de réponse : code 2 et le message existant, avant tout autre
    contrôle ; rien n'est créé."""
    monkeypatch.chdir(tmp_path)
    cible = tmp_path / "ailleurs"
    message = (f"pas de dossier de réponse (.remporte/etat.json) dans {cible} "
               "ni au-dessus. Lancez `remporte init <DCE>` d'abord.")
    for argv in (["chiffrage", "controler", "--lot", "02", "--dossier", str(cible), "--json"],
                 ["chiffrage", "controler", "--lot", "02", "--dossier", str(cible)],
                 ["chiffrage", "controler", "--dossier", str(cible)]):
        code = main(argv)
        brut = capsys.readouterr()
        assert code == 2, (argv, code)
        assert "Traceback" not in brut.out + brut.err
        if "--json" in argv:
            assert json.loads(brut.out) == {"ok": False, "erreur": message}
            assert brut.err == ""
        else:
            assert brut.out == ""
            assert brut.err == "Erreur : " + message + "\n"
    assert list(tmp_path.iterdir()) == []


def test_lot_absent_est_exige_avec_la_liste_des_lots_retenus(reponse: Path, capsys):
    choisir_lots(reponse, "02,05")
    capsys.readouterr()
    refuser(capsys, reponse, lot=None, erreur="Indiquez le lot avec --lot (lots retenus : 02, 05).")


@pytest.mark.parametrize("lot", ["05", "9"], ids=["du tri non retenu", "hors du tri"])
def test_lot_non_retenu_est_refuse(reponse: Path, capsys, lot: str):
    refuser(capsys, reponse, lot=lot, erreur=f"Le lot {lot} n'a pas été retenu.")


def test_dossier_du_lot_absent_demande_de_relever_les_postes(reponse: Path, capsys):
    """Sans dossier de chiffrage, ou sans postes.json : même refus, rien d'écrit."""
    message = ("Relevez d'abord les postes du lot 02 avec `remporte chiffrage preparer "
               "--lot 02 --bordereau <fichier>`.")
    refuser(capsys, reponse, erreur=message, en_json=False)
    assert not (reponse / "chiffrage").exists()
    (reponse / "chiffrage" / "lot-02").mkdir(parents=True)
    refuser(capsys, reponse, erreur=message)
    assert list((reponse / "chiffrage" / "lot-02").iterdir()) == []


def test_choix_absent_dit_ou_ecrire_les_choix(lot: Path, capsys):
    refuser(capsys, lot, erreur="Écrivez d'abord les choix de prix du lot 02 dans "
                                "chiffrage/lot-02/choix.json (`remporte guide chiffrage`).")
    assert not (lot / CHEMIN_CONTROLES).exists()


def test_dossier_de_chiffrage_inaccessible(reponse: Path, capsys):
    (reponse / "chiffrage").write_text("pas un dossier", encoding="utf-8")
    refuser(capsys, reponse, erreur="Le dossier de chiffrage du lot 02 est inaccessible.")
    assert (reponse / "chiffrage").read_text(encoding="utf-8") == "pas un dossier"


def test_erreurs_de_structure_de_choix_json(lot: Path, capsys):
    """JSON illisible, liste « choix » manquante, version autre que 1, composant
    sans type connu ou champ obligatoire manquant ou invalide : code 1, le
    message exact, controles.json inchangé ; le premier défaut du fichier est rendu."""
    code, _ = controle(capsys, lot)
    assert code == 0
    avant = empreinte(lot / CHEMIN_CONTROLES)
    cible = lot / DOSSIER_LOT / "choix.json"

    def cas(contenu, erreur=None, fragment=None):
        cible.write_text(contenu, encoding="utf-8")
        refuser(capsys, lot, erreur=erreur, fragment=fragment)
        assert empreinte(lot / CHEMIN_CONTROLES) == avant

    def choix_casse(poste, composants, **suite):
        return json.dumps({"version": 1, "choix": [dict(choix(poste, composants), **suite)]})

    cas("{pas du json", fragment="choix.json illisible : ")
    cas(json.dumps({"version": 1}), erreur="choix.json : la liste « choix » manque.")
    cas(json.dumps({"version": 1, "choix": "aucun"}), erreur="choix.json : la liste « choix » manque.")
    cas(json.dumps({"version": 2, "choix": []}), erreur="choix.json : version 1 attendue.")
    cas(choix_casse("2.1.1", [dict(pose(1), type="forfait")]),
        erreur="choix.json, poste 2.1.1 : type manquant ou invalide.")
    cas(choix_casse("2.1.1", [{k: v for k, v in prix(CABLE, "Câble", 1.125).items() if k != "designation"}]),
        erreur="choix.json, poste 2.1.1 : designation manquant ou invalide.")
    cas(choix_casse("2.1.1", [prix(CABLE, "Câble", "cher")]),
        erreur="choix.json, poste 2.1.1 : prix_unitaire_ht manquant ou invalide.")
    cas(choix_casse("2.1.1", [prix({**CABLE, "ligne": None}, "Câble", 1.125)]),
        erreur="choix.json, poste 2.1.1 : source manquant ou invalide.")
    cas(choix_casse("2.1.1", [prix(CABLE, "Câble", 1.125, quantite_par_ouvrage=0)]),
        erreur="choix.json, poste 2.1.1 : quantite_par_ouvrage manquant ou invalide.")
    cas(choix_casse("2.1.1", [{k: v for k, v in pose(1).items() if k != "heures"}]),
        erreur="choix.json, poste 2.1.1 : heures manquant ou invalide.")
    cas(choix_casse("2.1.1", [pose(0)]),
        erreur="choix.json, poste 2.1.1 : heures manquant ou invalide.")
    cas(choix_casse("2.1.1", [{**pose(1), "origine": "deviné"}]),
        erreur="choix.json, poste 2.1.1 : origine manquant ou invalide.")
    cas(choix_casse("2.1.1", [provision(0, "hypothèse")]),
        erreur="choix.json, poste 2.1.1 : montant_ht manquant ou invalide.")
    cas(choix_casse("2.1.1", [{k: v for k, v in provision(10, "hypothèse").items() if k != "precision"}]),
        erreur="choix.json, poste 2.1.1 : precision manquant ou invalide.")
    cas(json.dumps({"version": 1, "choix": [choix("2.1.3", [prix(PRISE, "Prise", 4.2)]),
                                            choix("2.1.1", [{k: v for k, v in pose(1).items() if k != "heures"}]),
                                            choix("2.2.1", [prix(LUMINAIRE, "Luminaire", 89.5)])]}),
        fragment="choix.json, poste 2.1.1 : ")
    cas(json.dumps({"version": 2, "choix": []}))
    refuser(capsys, lot, en_json=False, fragment="choix.json : ")


def test_origine_de_la_quantite_obligatoire_des_que_la_quantite_est_donnee(lot: Path, capsys):
    cas = json.dumps({"version": 1, "choix": [choix("2.1.3", [prix(PRISE, "Prise", 4.2)],
                                                   quantite=35)]})
    (lot / DOSSIER_LOT / "choix.json").write_text(cas, encoding="utf-8")
    refuser(capsys, lot, erreur="choix.json, poste 2.1.3 : origine_quantite manquant ou invalide.")


@pytest.mark.parametrize("champ,correction", [
    ("auteur", {k: v for k, v in CORRECTIONS["corrections"][0].items() if k != "auteur"}),
    ("date", {**CORRECTIONS["corrections"][0], "date": "30/11/2026"}),
    ("unite", {**CORRECTIONS["corrections"][0], "unite": "sacoche"}),
    ("prix_unitaire_ht", {**CORRECTIONS["corrections"][0], "prix_unitaire_ht": 0}),
    ("nature", {**CORRECTIONS["corrections"][0], "nature": "divers"}),
], ids=["auteur", "date", "unite", "prix", "nature"])
def test_erreurs_de_structure_de_prix_corriges(lot: Path, capsys, champ: str, correction: dict):
    """Un champ obligatoire manque ou est invalide dans une correction : code 1,
    message exact, rien d'écrit."""
    ecrire_fichiers_de_l_agent(lot)
    ecrire_json(lot / DOSSIER_LOT / "prix-corriges.json",
                {"version": 1, "corrections": [correction]})
    refuser(capsys, lot, erreur=f"prix-corriges.json, correction C1 : {champ} manquant ou invalide.")
    assert not (lot / CHEMIN_CONTROLES).exists()


def test_prix_corriges_et_arbitrages_illisibles_ou_mauvaise_version(lot: Path, capsys):
    """JSON illisible ou version autre que 1 d'un fichier facultatif : code 1,
    le fichier est nommé, rien d'écrit."""
    ecrire_fichiers_de_l_agent(lot)
    for nom, liste in (("prix-corriges.json", "corrections"), ("arbitrages-prix.json", "accords")):
        chemin = lot / DOSSIER_LOT / nom
        chemin.write_text("{pas du json", encoding="utf-8")
        message = refuser(capsys, lot, fragment=nom + " illisible")
        assert message.startswith(nom), message
        chemin.write_text(json.dumps({"version": 2, liste: []}), encoding="utf-8")
        message = refuser(capsys, lot, fragment="version 1")
        assert message.startswith(nom), message
        chemin.unlink()
    assert not (lot / CHEMIN_CONTROLES).exists()


# ---------------------------------------------------------------------------
# Le bordereau de test et le cas nominal : calcul, controles.json, sorties
# ---------------------------------------------------------------------------

def test_le_bordereau_de_test_releve_les_dix_postes_attendus(lot: Path):
    """Contrat du bordereau de test : dix postes dans l'ordre, un pour mémoire,
    un prix imposé, deux unités non reconnues, aucun poste sans quantité."""
    postes = json.loads((lot / CHEMIN_POSTES).read_text(encoding="utf-8"))
    assert [p["id"] for p in postes["postes"]] == POSTES
    assert [p["id"] for p in postes["postes"] if p["pour_memoire"]] == ["2.2.2"]
    assert [p["id"] for p in postes["postes"] if p["prix_impose"] is not None] == ["2.1.2"]
    assert postes["postes"][1]["unite_normalisee"] == "m"          # 2.1.1 : ml → m
    assert postes["postes"][5]["quantite"] is None                 # 2.2.2 : PM
    assert postes["correspondance"]["type"] == "DPGF"
    assert postes["bordereau"] == CHEMIN_BORDEREAU


def test_calcul_d_une_ligne_arrondie_au_centime_avant_le_total(lot: Path, capsys):
    """Tarif d'achat 1,125 €/m, remise 30 %, coefficient 1,35, pose 0,08 h à
    48 € : PU = arrondi(1,063125 + 3,84) = 4,90 € ; 120 m → 588,00 €. Le
    coefficient ne s'applique pas à la pose ; l'arrondi tombe sur le PU de la
    ligne, pas seulement sur le total."""
    code, donnees = controle(capsys, lot)
    assert code == 0, donnees
    ligne = lignes_de(donnees)["2.1.1"]
    assert ligne["pu_entreprise_ht"] == 4.9          # 6,25 si le coefficient touche la pose
    assert ligne["pu_ht"] == 4.9
    assert ligne["montant_ht"] == 588.0              # 588,38 si l'arrondi tombe sur le total
    cable, pose_ = ligne["composants"]
    assert cable == {"type": "prix", "libelle": "Câble U1000 R2V 3G2,5",
                     "nature": "achat_fourniture", "reference": "R2V3G25", "unite": "m",
                     "source": CABLE, "date_tarif": DATE_TARIF, "prix_source_ht": 1.125,
                     "quantite_par_ouvrage": 1, "heures": None, "vente_ht": 1.063125,
                     "hypothese": None}
    assert pose_["type"] == "pose" and pose_["heures"] == 0.08 and pose_["vente_ht"] == 3.84
    assert pose_["prix_source_ht"] is None


def test_arrondi_par_ligne_trois_postes_de_0_334(reponse: Path, capsys, monkeypatch):
    """Trois postes de quantité 1 chiffrés par un prix de vente de 0,334 € :
    PU 0,33 € chacun, total 0,99 € et non 1,00 €."""
    relevé(capsys, reponse, [ENTETE, *[[str(i), f"Article {i} (fictif)", "u", 1, None, None, None]
                                      for i in (1, 2, 3)]], entete=1)
    lignes = [["A1", "Divers", "Article 1 (fictif)", "u", 0.334],
              ["A2", "Divers", "Article 2 (fictif)", "u", 0.334],
              ["A3", "Divers", "Article 3 (fictif)", "u", 0.334]]
    importer(capsys, monkeypatch, reponse, lignes=lignes, nature="vente_fourniture")
    ecrire_fiche(reponse, fiche())
    donnees = {"version": 1, "choix": [
        choix(str(i), [prix({"fichier": TARIF, "onglet": "Tarif", "ligne": 3 + i},
                            f"Article {i} (fictif)", 0.334)]) for i in (1, 2, 3)]}
    code, resultat = controle(capsys, reponse, donnees)
    assert code == 0, resultat
    assert [l["pu_entreprise_ht"] for l in resultat["lignes"]] == [0.33, 0.33, 0.33]
    assert [l["montant_ht"] for l in resultat["lignes"]] == [0.33, 0.33, 0.33]
    assert resultat["total_ht"] == 0.99           # 1,0 si l'on sommait avant d'arrondir
    assert resultat["constats"] == []


def test_cas_nominal_sans_constat_code_zero_et_controles_json_conforme(lot: Path, capsys):
    """Neuf postes chiffrés, un pour mémoire, aucun constat : code 0 ; le fichier
    suit le schéma (clés, lignes dans l'ordre du bordereau, statuts, composants) ;
    totaux, provisions et resume exacts ; empreinte = sha256 du JSON canonique
    des lignes et du total."""
    code, donnees = controle(capsys, lot)
    assert code == 0, donnees
    fichier = lire_controles(lot)
    # La sortie ajoute le total en lettres ; controles.json ne le porte pas.
    assert donnees == {"ok": True, "fichier": CHEMIN_CONTROLES, **fichier,
                       "total_ht_en_lettres": "quatre mille cinq cent quatre-vingts euros et "
                                              "quarante-quatre centimes"}
    assert set(fichier) == CLES_CONTROLES
    assert fichier["version"] == 1 and fichier["lot"] == "02"
    assert fichier["bloquant"] is False
    assert fichier["bordereau"] == CHEMIN_BORDEREAU and fichier["type"] == "DPGF"
    assert fichier["parametres"] == {"taux_horaire_ht": 48.0, "remise_pct": 30.0,
                                     "coefficient": 1.35}
    datetime.fromisoformat(fichier["controle_le"])     # AAAA-MM-JJTHH:MM:SS
    assert fichier["total_ht"] == 4580.44
    assert fichier["total_complet"] is True
    assert fichier["provisions_ht"] == 2830.0
    assert fichier["manque_a_gagner_ht"] == 0.0
    assert fichier["resume"] == {"postes": 10, "chiffres": 9, "pour_memoire": 1,
                                 "provisions": 4, "estimations": 0, "bloquants": 0, "alertes": 0}
    assert fichier["constats"] == []
    attendus = {  # poste: (pu entreprise, pu ht, montant, provision)
        "1.1": (350.0, 350.0, 350.0, True),
        "2.1.1": (4.9, 4.9, 588.0, False),
        "2.1.2": (40.0, 42.5, 510.0, True),        # prix imposé supérieur : imposé appliqué
        "2.1.3": (3.97, 3.97, 158.8, False),
        "2.2.1": (84.58, 84.58, 676.64, False),
        "2.2.2": (None, None, None, False),        # pour mémoire, sans choix
        "2.3.1": (38.5, 38.5, 231.0, False),
        "2.3.2": (1850.0, 1850.0, 1850.0, True),
        "2.3.3": (120.0, 120.0, 120.0, True),
        "2.3.4": (96.0, 96.0, 96.0, False),
    }
    assert [l["poste"] for l in fichier["lignes"]] == POSTES
    for ligne in fichier["lignes"]:
        assert set(ligne) == CLES_LIGNE, ligne["poste"]
        pu, pu_ht, montant, provision_ = attendus[ligne["poste"]]
        assert (ligne["pu_entreprise_ht"], ligne["pu_ht"], ligne["montant_ht"],
                ligne["provision"]) == (pu, pu_ht, montant, provision_), ligne
        assert ligne["designation"] == DESIGNATIONS[ligne["poste"]]
        assert ligne["prix_impose_ht"] == (42.5 if ligne["poste"] == "2.1.2" else None)
        assert ligne["manque_a_gagner_ht"] is None
        assert ligne["statut"] == ("pour_memoire" if ligne["poste"] == "2.2.2" else "ok")
        assert all(set(c) == CLES_COMPOSANT for c in ligne["composants"]), ligne
    assert lignes_de(fichier)["2.2.2"]["composants"] == []
    assert lignes_de(fichier)["2.2.2"]["pour_memoire"] is True
    assert lignes_de(fichier)["2.1.1"]["unite"] == "ml"
    assert lignes_de(fichier)["2.1.1"]["quantite"] == 120
    assert lignes_de(fichier)["2.3.1"]["composants"][0]["nature"] == "vente_fourni_pose"
    assert lignes_de(fichier)["2.3.1"]["composants"][0]["vente_ht"] == 38.5
    assert fichier["empreinte"] in empreintes_canoniques(fichier["lignes"], fichier["total_ht"])


def test_choix_vide_bloque_chaque_poste_a_chiffrer(lot: Path, capsys):
    """`choix` vide : un `sans_prix` par poste non pour mémoire (pas sur le
    poste pour mémoire), neuf contrôles bloquants au singulier et au pluriel."""
    code, donnees = controle(capsys, lot, {"version": 1, "choix": []})
    assert code == 1
    assert donnees["ok"] is False
    assert donnees["erreur"] == "Le chiffrage du lot 02 a 9 contrôles bloquants."
    fichier = lire_controles(lot)
    assert fichier["bloquant"] is True
    assert [c["poste"] for c in constats(fichier, "sans_prix", "bloquant")] == CHIFFRES
    assert fichier["resume"]["bloquants"] == 9
    assert all(ligne["montant_ht"] is None for ligne in fichier["lignes"])


def test_json_de_sortie_avec_et_sans_bloquant(lot: Path, capsys):
    """Sans bloquant : `ok: true` et `fichier` précèdent l'objet de controles.json ;
    avec : `ok: false`, `erreur` compte les bloquants, le reste identique au fichier."""
    code, donnees = controle(capsys, lot)
    assert code == 0 and donnees["ok"] is True and donnees["fichier"] == CHEMIN_CONTROLES
    code, donnees = controle(capsys, lot, retirer(choix_nominal(), "2.3.4"))
    assert code == 1
    assert donnees["ok"] is False
    assert donnees["erreur"] == "Le chiffrage du lot 02 a 1 contrôle bloquant."
    for cle in CLES_CONTROLES:
        assert donnees[cle] == lire_controles(lot)[cle], cle


def test_ordre_des_constats(lot: Path, capsys):
    """Bloquants d'abord puis alertes ; dans chaque groupe, constats sans poste
    d'abord, puis ordre des postes du bordereau, puis ordre du tableau."""
    bordereau = lot / CHEMIN_BORDEREAU
    lignes = [list(l) for l in LIGNES_BORDEREAU]
    lignes[6][1] = "Prise de courant 16 A (modifiée par l'acheteur)"
    deposer_bordereau(lot, lignes)
    donnees = retirer(choix_nominal(), "2.3.4")
    remplacer(donnees, "2.1.3", justification="",
              composants=[prix({"fichier": "tarif-absent.xlsx", "onglet": "Tarif", "ligne": 1},
                               "Prise de courant 16 A", 4.2)])
    remplacer(donnees, "2.1.1", quantite=100, origine_quantite="M. Martin le 28/11")
    code, resultat = controle(capsys, lot, donnees)
    assert code == 1
    assert [(c["niveau"], c["code"], c["poste"]) for c in resultat["constats"]] == [
        ("bloquant", "bordereau_modifie", None),
        ("bloquant", "sans_justification", "2.1.3"),
        ("bloquant", "source_introuvable", "2.1.3"),
        ("bloquant", "sans_prix", "2.3.4"),
        ("alerte", "quantite_modifiee", "2.1.1"),
    ]


def test_sortie_texte_sans_bloquant(lot: Path, capsys):
    ecrire_fichiers_de_l_agent(lot)
    code, texte = controler(capsys, lot, en_json=False)
    assert code == 0
    lignes = texte.splitlines()
    assert lignes[0] == "Lot 02 : total 4 580,44 € HT, dont provisions 2 830,00 € HT."
    assert "Aucun point bloquant." in lignes
    assert "À lever avant le classeur :" not in lignes
    i = lignes.index("Postes les plus lourds :")
    assert lignes[i + 1:i + 6] == [
        "- 2.3.2 Tableau électrique général : 1 850,00 € HT",
        "- 2.2.1 Luminaire LED 20 W : 676,64 € HT",
        "- 2.1.1 Câble U1000 R2V 3G2,5 sous fourreau : 588,00 € HT",
        "- 2.1.2 Boîte de dérivation étanche : 510,00 € HT",
        "- 1.1 Installation de chantier : 350,00 € HT",
    ]
    assert lignes[-1] == "Contrôles : chiffrage/lot-02/controles.json"


def test_sortie_texte_avec_bloquants_et_alertes(lot: Path, capsys):
    """Total incomplet, un tiret par bloquant puis par alerte, les cinq postes
    les plus lourds, le fichier des contrôles."""
    donnees = retirer(choix_nominal(), "2.3.4")
    donnees["choix"].append(choix("9.9", [provision(10, "Poste disparu du bordereau.")]))
    ecrire_fichiers_de_l_agent(lot, donnees)
    code, texte = controler(capsys, lot, en_json=False)
    assert code == 1
    assert texte.splitlines() == [
        "Lot 02 : total 4 484,44 € HT (incomplet : 1 poste sans prix), "
        "dont provisions 2 830,00 € HT.",
        "À lever avant le classeur :",
        "- Poste 2.3.4 : aucun prix ni provision pour « Réglage des protections "
        "(déplacement) ». Une absence de prix ne peut pas devenir zéro.",
        "À vérifier :",
        "- Poste 9.9 : ce poste n'est plus dans le bordereau : son choix est ignoré.",
        "Postes les plus lourds :",
        "- 2.3.2 Tableau électrique général : 1 850,00 € HT",
        "- 2.2.1 Luminaire LED 20 W : 676,64 € HT",
        "- 2.1.1 Câble U1000 R2V 3G2,5 sous fourreau : 588,00 € HT",
        "- 2.1.2 Boîte de dérivation étanche : 510,00 € HT",
        "- 1.1 Installation de chantier : 350,00 € HT",
        "Contrôles : chiffrage/lot-02/controles.json",
    ]


def test_immutabilite_base_fiche_bordereau_et_fichiers_de_l_agent(lot: Path, capsys,
                                                                   monkeypatch):
    """La base des prix garde son empreinte sha256 et `prix etat --json` rend la
    même chose avant et après ; fiche, bordereau, postes.json et fichiers de
    l'agent sont inchangés, que le contrôle réussisse ou bloque ; seul
    controles.json est ajouté ou réécrit."""
    racine = espace_de(lot)

    def etat_des_prix() -> dict:
        with monkeypatch.context() as m:
            m.chdir(racine)
            code, donnees = main(["prix", "etat", "--json"]), json.loads(capsys.readouterr().out)
        assert code == 0
        return donnees

    etat_avant = etat_des_prix()
    ecrire_fichiers_de_l_agent(lot)
    base = empreinte(base_des_prix(lot))
    avant = empreintes_dossier(racine)
    code, _ = controler(capsys, lot)
    assert code == 0
    apres = empreintes_dossier(racine)
    assert set(apres) - set(avant) == {f"DCEs/reponse/{CHEMIN_CONTROLES}"}
    assert all(apres[nom] == avant[nom] for nom in avant)
    ecrire_fichiers_de_l_agent(lot, retirer(choix_nominal(), "2.1.3"))
    avant = empreintes_dossier(racine)
    code, _ = controler(capsys, lot)
    assert code == 1
    apres = empreintes_dossier(racine)
    assert set(apres) == set(avant)
    assert all(apres[nom] == avant[nom] for nom in avant if not nom.endswith("controles.json"))
    assert empreinte(base_des_prix(lot)) == base
    assert not base_des_prix(lot).with_name("prix.sqlite-journal").exists()
    assert etat_des_prix() == etat_avant


def test_espace_de_travail_trouve_depuis_le_dossier_de_reponse(lot: Path, capsys,
                                                                monkeypatch):
    """`--dossier` donne le même résultat depuis l'espace, depuis le dossier de
    réponse lui-même et depuis ailleurs : la base et la fiche de l'espace du
    dossier de réponse servent partout."""
    attendu = None
    ecrire_fichiers_de_l_agent(lot)
    for courant in (espace_de(lot), lot, lot.parent.parent.parent / "ailleurs"):
        courant.mkdir(exist_ok=True)
        monkeypatch.chdir(courant)
        code, donnees = controler(capsys, lot)
        assert code == 0, donnees
        donnees.pop("controle_le")
        if attendu is None:
            attendu = donnees
        assert donnees == attendu


# ---------------------------------------------------------------------------
# Le bordereau
# ---------------------------------------------------------------------------

def test_bordereau_modifie_bloque_et_demande_un_nouveau_releve(lot: Path, capsys):
    lignes = [list(l) for l in LIGNES_BORDEREAU]
    lignes[6][1] = "Prise de courant 16 A (modifiée par l'acheteur)"
    deposer_bordereau(lot, lignes)
    code, donnees = controle(capsys, lot)
    assert code == 1
    fichier = lire_controles(lot)
    verifie_constat(fichier, "bordereau_modifie", "bloquant", None,
                    "Le bordereau a changé depuis le relevé des postes : relancez "
                    '`remporte chiffrage preparer --lot 02 --bordereau '
                    f'"{CHEMIN_BORDEREAU}"`.')
    assert fichier["constats"][0]["code"] == "bordereau_modifie"
    assert fichier["bordereau"] == CHEMIN_BORDEREAU


def test_bordereau_introuvable_bloque_comme_modifie(lot: Path, capsys):
    (lot / CHEMIN_BORDEREAU).unlink()
    code, donnees = controle(capsys, lot)
    assert code == 1
    verifie_constat(lire_controles(lot), "bordereau_modifie", "bloquant", None,
                    "Le bordereau a changé depuis le relevé des postes : relancez "
                    '`remporte chiffrage preparer --lot 02 --bordereau '
                    f'"{CHEMIN_BORDEREAU}"`.')


# ---------------------------------------------------------------------------
# Les contrôles, un test par code
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("forme", ["sans choix", "choix sans composant"],
                         ids=["sans choix", "composants vides"])
def test_sans_prix_bloque_et_laisse_la_ligne_sans_montant(lot: Path, capsys, forme: str):
    """Poste non pour mémoire sans choix, ou choix sans composant : bloquant,
    code 1, controles.json écrit avec `bloquant: true`, la ligne reste sans
    prix ni montant (jamais 0 €), le total s'en passe et reste incomplet."""
    donnees = (retirer(choix_nominal(), "2.3.4") if forme == "sans choix"
               else remplacer(choix_nominal(), "2.3.4", composants=[]))
    code, resultat = controle(capsys, lot, donnees)
    assert code == 1
    fichier = lire_controles(lot)
    verifie_constat(fichier, "sans_prix", "bloquant", "2.3.4",
                    "Poste 2.3.4 : aucun prix ni provision pour « Réglage des protections "
                    "(déplacement) ». Une absence de prix ne peut pas devenir zéro.")
    ligne = lignes_de(fichier)["2.3.4"]
    assert (ligne["pu_entreprise_ht"], ligne["pu_ht"], ligne["montant_ht"]) == (None, None, None)
    assert ligne["statut"] == "bloque"
    assert fichier["bloquant"] is True
    assert fichier["total_ht"] == 4484.44
    assert fichier["total_complet"] is False
    assert fichier["resume"]["chiffres"] == 8
    assert resultat["erreur"] == "Le chiffrage du lot 02 a 1 contrôle bloquant."


def test_prix_nul_bloque(lot: Path, capsys, monkeypatch):
    """Un prix d'achat si faible que le PU de la ligne tombe à 0,00 € : bloquant."""
    importer(capsys, monkeypatch, lot, nom="tarif-menu.xlsx",
             lignes=[["VIS1", "Quincaillerie", "Vis autoperceuse", "1000 u", 2]])
    donnees = remplacer(choix_nominal(), "2.1.3", composants=[
        prix({"fichier": "tarif-menu.xlsx", "onglet": "Tarif", "ligne": 4},
             "Vis autoperceuse", 0.002)])
    code, resultat = controle(capsys, lot, donnees)
    assert code == 1
    fichier = lire_controles(lot)
    verifie_constat(fichier, "prix_nul", "bloquant", "2.1.3",
                    "Poste 2.1.3 : prix unitaire nul. Une absence de prix ne peut pas "
                    "devenir zéro.")
    assert lignes_de(fichier)["2.1.3"]["statut"] == "bloque"
    assert resultat["erreur"] == "Le chiffrage du lot 02 a 1 contrôle bloquant."


def test_choix_en_double_bloque(lot: Path, capsys):
    donnees = choix_nominal()
    donnees["choix"].insert(4, choix("2.1.3", [prix(LUMINAIRE, "Luminaire LED 20 W", 89.5)]))
    code, _ = controle(capsys, lot, donnees)
    assert code == 1
    verifie_constat(lire_controles(lot), "choix_en_double", "bloquant", "2.1.3",
                    "Poste 2.1.3 : deux choix pour ce poste : n'en gardez qu'un.")


def test_poste_inconnu_est_une_alerte(lot: Path, capsys):
    """Choix pour un id absent de postes.json : alerte, choix ignoré, code 0."""
    donnees = choix_nominal()
    donnees["choix"].append(choix("9.9", [provision(10, "Poste disparu du bordereau.")]))
    code, resultat = controle(capsys, lot, donnees)
    assert code == 0, resultat
    fichier = lire_controles(lot)
    verifie_constat(fichier, "poste_inconnu", "alerte", "9.9",
                    "Poste 9.9 : ce poste n'est plus dans le bordereau : son choix est ignoré.")
    assert [l["poste"] for l in fichier["lignes"]] == POSTES
    assert fichier["resume"]["alertes"] == 1 and fichier["resume"]["bloquants"] == 0
    assert fichier["total_ht"] == 4580.44


def test_sans_justification_bloque(lot: Path, capsys):
    code, _ = controle(capsys, lot, remplacer(choix_nominal(), "2.1.3", justification=""))
    assert code == 1
    verifie_constat(lire_controles(lot), "sans_justification", "bloquant", "2.1.3",
                    "Poste 2.1.3 : dites pourquoi ce prix a été retenu (justification).")


def test_provision_sans_hypothese_bloque(lot: Path, capsys):
    donnees = remplacer(choix_nominal(), "1.1", composants=[provision(350, "")])
    code, _ = controle(capsys, lot, donnees)
    assert code == 1
    verifie_constat(lire_controles(lot), "provision_sans_hypothese", "bloquant", "1.1",
                    "Poste 1.1 : provision sans hypothèse : écrivez ce qu'elle suppose, "
                    "elle reste un prix à confirmer par devis.")


@pytest.mark.parametrize("avec_source", [False, True], ids=["sans source", "avec source"])
def test_provision_sans_origine(lot: Path, capsys, avec_source: bool):
    """Provision « prix voisin » : sans source lisible dans la base, bloquant ;
    avec sa source, la provision vaut son montant × quantité par ouvrage."""
    composants = [provision(3.5, "Prix voisin du câble, à confirmer par devis.",
                            origine="prix_voisin", precision="Proche du câble de la base")]
    if avec_source:
        composants[0].update(source=CABLE, quantite_par_ouvrage=2)
    code, resultat = controle(capsys, lot, remplacer(choix_nominal(), "2.1.3", composants=composants))
    fichier = lire_controles(lot)
    if avec_source:
        assert code == 0, resultat
        assert constats(fichier, "provision_sans_origine") == []
        ligne = lignes_de(fichier)["2.1.3"]
        assert (ligne["pu_entreprise_ht"], ligne["montant_ht"], ligne["provision"]) == (7.0, 280.0, True)
        return
    assert code == 1
    verifie_constat(fichier, "provision_sans_origine", "bloquant", "2.1.3",
                    "Poste 2.1.3 : provision sans origine : indiquez le prix voisin de la "
                    "base qui la fonde, ou le montant donné par l'utilisateur.")


@pytest.mark.parametrize("quantite_par_ouvrage", [None, 2], ids=["sans quantité", "avec quantité"])
def test_unite_incompatible(lot: Path, capsys, quantite_par_ouvrage):
    """Prix en `u` sur un poste en `ml` (unité normalisée `m`) sans quantité par
    ouvrage : bloquant ; avec une quantité par ouvrage, accepté."""
    composants = [prix(PRISE, "Prise de courant 16 A", 4.2)]
    if quantite_par_ouvrage is not None:
        composants[0]["quantite_par_ouvrage"] = quantite_par_ouvrage
    code, resultat = controle(capsys, lot, remplacer(choix_nominal(), "2.1.1", composants=composants))
    fichier = lire_controles(lot)
    if quantite_par_ouvrage is not None:
        assert code == 0, resultat
        assert constats(fichier, "unite_incompatible") == []
        assert lignes_de(fichier)["2.1.1"]["pu_entreprise_ht"] == 7.94   # 4,2 × 0,7 × 1,35 × 2
        return
    assert code == 1
    verifie_constat(fichier, "unite_incompatible", "bloquant", "2.1.1",
                    f"Poste 2.1.1 : unité incompatible : poste en m, prix en u ({SRC_PRISE}). "
                    "Si ce prix n'est qu'une partie de l'ouvrage, indiquez sa quantité "
                    "par ouvrage.")


def test_poste_en_ml_et_prix_aux_100_m_sont_dans_la_meme_unite(lot: Path, capsys):
    """Sabotage « comparer les textes bruts » : `ml` (poste) et `100 m` (prix)
    ne se compareraient pas ; normalisés, les deux sont en `m` : aucun constat."""
    code, resultat = controle(capsys, lot, remplacer(choix_nominal(), "2.1.1", composants=[
        prix(CABLE, "Câble U1000 R2V 3G2,5", 1.125)]))
    assert code == 0, resultat
    assert constats(resultat, "unite_incompatible") == [] and constats(resultat, "unite_poste_inconnue") == []
    assert lignes_de(resultat)["2.1.1"]["composants"][0]["unite"] == "m"


@pytest.mark.parametrize("quantite_par_ouvrage", [None, 1], ids=["sans quantité", "avec quantité"])
def test_unite_poste_inconnue(lot: Path, capsys, quantite_par_ouvrage):
    composants = [prix(PRISE, "Prise de courant 16 A", 4.2)]
    if quantite_par_ouvrage is not None:
        composants[0]["quantite_par_ouvrage"] = quantite_par_ouvrage
    code, resultat = controle(capsys, lot, remplacer(choix_nominal(), "2.3.3", composants=composants))
    fichier = lire_controles(lot)
    if quantite_par_ouvrage is not None:
        assert code == 0, resultat
        assert constats(fichier, "unite_poste_inconnue") == []
        return
    assert code == 1
    verifie_constat(fichier, "unite_poste_inconnue", "bloquant", "2.3.3",
                    "Poste 2.3.3 : unité du bordereau non reconnue (« Ens. pl. ») : indiquez "
                    "la quantité par ouvrage de chaque prix, ou retenez une provision.")


@pytest.mark.parametrize("nature_composant", ["prix", "prix_corrige"])
def test_fourni_pose_avec_pose_bloque(lot: Path, capsys, monkeypatch, nature_composant: str):
    """Un composant fourni-posé (de la base ou corrigé) et une pose dans le même
    poste : bloquant, jamais additionnés."""
    donnees = choix_nominal()
    if nature_composant == "prix":
        importer(capsys, monkeypatch, lot, nom="tarif-pose.xlsx", nature="vente_fourni_pose",
                 lignes=[["FP1", "Appareillage", "Prise encastrée posée", "u", 38.5]])
        composants = [prix({"fichier": "tarif-pose.xlsx", "onglet": "Tarif", "ligne": 4},
                           "Prise encastrée posée", 38.5), pose(0.5)]
        poste = "2.1.3"
    else:
        composants = [prix_corrige("C1"), pose(0.5)]
        poste = "2.3.1"
    remplacer(donnees, poste, composants=composants)
    code, _ = controle(capsys, lot, donnees)
    assert code == 1
    verifie_constat(lire_controles(lot), "fourni_pose_avec_pose", "bloquant", poste,
                    f"Poste {poste} : Le fourni-posé comprend déjà la pose.")


def manquant(poste: str, libelle: str) -> str:
    return (f"Poste {poste} : paramètre manquant : {libelle}. Demandez-le à l'utilisateur "
            "et complétez la section « Paramètres de chiffrage » de la fiche entreprise.")


@pytest.mark.parametrize("fiche_,postes", [
    (fiche(taux_horaire_ht="48 €"), {"2.1.3": ["remise matières", "coefficient de vente"],
                                     "2.2.1": ["remise matières", "coefficient de vente"]}),
    (fiche(), {"2.1.1": ["taux horaire HT"], "2.3.4": ["taux horaire HT"],
               "2.1.3": ["remise matières", "coefficient de vente"],
               "2.2.1": ["remise matières", "coefficient de vente"]}),
], ids=["seul le taux horaire", "fiche sans valeurs"])
def test_parametre_manquant(lot: Path, capsys, fiche_: str, postes: dict):
    """Paramètre nécessaire absent : bloquant, un constat par poste qui en a
    besoin et par paramètre ; une pose n'exige que le taux horaire, un achat la
    remise et le coefficient, un prix corrigé ou une provision rien."""
    ecrire_fiche(lot, fiche_)
    donnees = remplacer(choix_nominal(), "2.1.1", composants=[pose(0.08)])
    code, resultat = controle(capsys, lot, donnees)
    assert code == 1
    trouves = constats(resultat, "parametre_manquant", "bloquant")
    assert sorted((c["poste"], c["message"]) for c in trouves) == sorted(
        (poste, manquant(poste, libelle)) for poste, libelles in postes.items()
        for libelle in libelles)


def test_parametre_manquant_fiche_absente(lot: Path, capsys):
    """Fiche absente de l'espace : les trois paramètres sont absents, chaque
    poste exige ce dont il a besoin."""
    (espace_de(lot) / "ressources" / "fiche-entreprise.md").unlink()
    code, resultat = controle(capsys, lot)
    assert code == 1
    trouves = constats(resultat, "parametre_manquant", "bloquant")
    assert sorted((c["poste"], c["message"]) for c in trouves) == sorted(
        (poste, manquant(poste, libelle))
        for poste, libelles in {"2.1.1": ["taux horaire HT", "remise matières",
                                           "coefficient de vente"],
                                "2.1.3": ["remise matières", "coefficient de vente"],
                                "2.2.1": ["remise matières", "coefficient de vente"],
                                "2.3.4": ["taux horaire HT"]}.items()
        for libelle in libelles)
    assert resultat["parametres"] == {"taux_horaire_ht": None, "remise_pct": None,
                                      "coefficient": None}


def test_parametre_invalide(lot: Path, capsys):
    """Paramètre hors bornes : bloquant, un constat par poste qui l'utilise,
    avec le libellé et la valeur de la fiche."""
    ecrire_fiche(lot, fiche(**{**PARAMETRES, "remise_pct": "120 %"}))
    code, resultat = controle(capsys, lot)
    assert code == 1
    trouves = constats(resultat, "parametre_invalide", "bloquant")
    assert [c["poste"] for c in trouves] == ACHAT
    for c in trouves:
        assert c["message"].startswith("Poste " + c["poste"] + " : paramètre invalide dans la "
                                       "fiche entreprise : remise matières = "), c
        assert "120" in c["message"]


def test_seuls_des_prix_de_vente_n_exigent_aucun_parametre(lot: Path, capsys):
    """Fiche sans aucune valeur et seulement des prix de vente (prix corrigés) :
    aucun constat de paramètre, code 0."""
    ecrire_fiche(lot, fiche())
    donnees = {"version": 1, "choix": [
        choix(poste, [prix_corrige("C1", quantite_par_ouvrage=1)]) for poste in CHIFFRES]}
    code, resultat = controle(capsys, lot, donnees)
    assert code == 0, resultat
    assert constats(resultat, niveau="bloquant") == []
    assert [c["code"] for c in constats(resultat) if c["code"].startswith("parametre")] == []
    assert resultat["parametres"] == {"taux_horaire_ht": None, "remise_pct": None,
                                      "coefficient": None}
    assert resultat["total_ht"] == 7363.0                # 38,50 × 178 + 42,50 × 12


def test_quantite_manquante_puis_retenue_au_choix(lot: Path, capsys):
    """Poste sans quantité dans le bordereau : bloquant sans `quantite` au
    choix ; avec une quantité retenue et son origine, la ligne est chiffrée."""
    lignes = [list(l) for l in LIGNES_BORDEREAU]
    lignes[13][3] = None                                  # 2.3.2 sans quantité
    relevé(capsys, lot, lignes)        # même bordereau, même nom : postes.json remplacé
    code, resultat = controle(capsys, lot)
    assert code == 1
    verifie_constat(resultat, "quantite_manquante", "bloquant", "2.3.2",
                    "Poste 2.3.2 : quantité absente du bordereau : indiquez la quantité "
                    "retenue et son origine.")
    assert lignes_de(resultat)["2.3.2"]["montant_ht"] is None
    code, resultat = controle(capsys, lot, remplacer(
        choix_nominal(), "2.3.2", quantite=1, origine_quantite="Un seul tableau au CCTP"))
    assert code == 0, resultat
    assert constats(resultat, "quantite_manquante") == []
    ligne = lignes_de(resultat)["2.3.2"]
    assert (ligne["quantite"], ligne["montant_ht"]) == (1, 1850.0)


def test_quantite_modifiee_est_une_alerte(lot: Path, capsys):
    """Quantité du choix différente de celle du bordereau : alerte, la quantité
    retenue sert au montant, code 0."""
    donnees = remplacer(choix_nominal(), "2.1.3", quantite=35,
                        origine_quantite="M. Martin le 28/11")
    code, resultat = controle(capsys, lot, donnees)
    assert code == 0, resultat
    verifie_constat(resultat, "quantite_modifiee", "alerte", "2.1.3",
                    "Poste 2.1.3 : quantité retenue 35 au lieu de 40 au bordereau "
                    "(M. Martin le 28/11).")
    ligne = lignes_de(resultat)["2.1.3"]
    assert (ligne["quantite"], ligne["montant_ht"], ligne["statut"]) == (35, 138.95, "alerte")
    assert resultat["total_ht"] == 4560.59


@pytest.mark.parametrize("cas,postes,src", [
    ("base absente", ACHAT, {"2.1.1": SRC_CABLE, "2.1.3": SRC_PRISE, "2.2.1": SRC_LUMINAIRE}),
    ("ligne ignorée", ["2.1.1"], {"2.1.1": SRC_CABLE}),
    ("fichier jamais importé", ["2.1.3"], {"2.1.3": "tarif-inconnu.xlsx, onglet Tarif, ligne 4"}),
    ("CSV jamais importé", ["2.1.3"], {"2.1.3": "tarif.csv, ligne 2"}),
])
def test_source_introuvable_bloque(lot: Path, capsys, monkeypatch, cas: str, postes: list,
                                   src: dict):
    """Base absente (jamais recréée), ligne retirée du tarif par un réimport,
    fichier ou CSV jamais importé : la source (fichier, onglet, ligne) ne se
    retrouve pas dans la base — bloquant, par poste qui l'utilise."""
    donnees = choix_nominal()
    if cas == "base absente":
        base_des_prix(lot).unlink()
    elif cas == "ligne ignorée":
        lignes = [list(l) for l in LIGNES_BASE]
        lignes[0][4] = None                               # la ligne 4 n'est plus importée (sans prix)
        lignes[3][4] = 310.0                              # l'échantillon garde assez de prix valides
        importer(capsys, monkeypatch, lot, lignes=lignes)
    elif cas == "fichier jamais importé":
        remplacer(donnees, "2.1.3", composants=[
            prix({"fichier": "tarif-inconnu.xlsx", "onglet": "Tarif", "ligne": 4},
                 "Prise de courant 16 A", 4.2)])
    else:
        remplacer(donnees, "2.1.3", composants=[
            prix({"fichier": "tarif.csv", "onglet": None, "ligne": 2},
                 "Prise de courant 16 A", 4.2)])
    code, resultat = controle(capsys, lot, donnees)
    assert code == 1
    trouves = constats(resultat, "source_introuvable", "bloquant")
    assert [c["poste"] for c in trouves] == postes
    for c in trouves:
        assert c == {"niveau": "bloquant", "code": "source_introuvable", "poste": c["poste"],
                     "message": f"Poste {c['poste']} : prix introuvable dans la base "
                                f"({src[c['poste']]}). "
                                "Le fichier a peut-être été réimporté ou retiré : cherchez "
                                "de nouveau ce prix (`remporte prix chercher`)."}
    if cas == "base absente":
        assert not base_des_prix(lot).exists()


def test_source_changee_bloque(lot: Path, capsys, monkeypatch):
    """Réimport avec une autre désignation sur la même ligne : bloquant ; casse
    et espaces ne comptent pas."""
    lignes = [list(l) for l in LIGNES_BASE]
    lignes[0][2] = "Câble U1000 R2V 3G2,5 (nouveau conditionnement)"
    importer(capsys, monkeypatch, lot, lignes=lignes)
    code, _ = controle(capsys, lot)
    assert code == 1
    verifie_constat(lire_controles(lot), "source_changee", "bloquant", "2.1.1",
                    "Poste 2.1.1 : la ligne 4 de tarif-exemple.xlsx ne porte plus "
                    "« Câble U1000 R2V 3G2,5 » mais « Câble U1000 R2V 3G2,5 (nouveau "
                    "conditionnement) » : cherchez de nouveau ce prix.")
    lignes[0][2] = "CÂBLE  U1000 R2V 3G2,5"
    importer(capsys, monkeypatch, lot, lignes=lignes)
    code, resultat = controle(capsys, lot)
    assert code == 0, resultat
    assert constats(resultat, "source_changee") == []


def test_prix_different_source_bloque_puis_alerte_avec_hypothese(lot: Path, capsys,
                                                                   monkeypatch):
    """Réimport avec un prix changé sur la même ligne (1,50 € au lieu de
    1,125 €) : le choix qui dit 1,40 € bloque sans hypothèse ; avec une
    hypothèse, alerte et prix du choix appliqué."""
    lignes = [list(l) for l in LIGNES_BASE]
    lignes[0][4] = 150.0
    importer(capsys, monkeypatch, lot, lignes=lignes)
    donnees = remplacer(choix_nominal(), "2.1.1", composants=[
        prix(CABLE, "Câble U1000 R2V 3G2,5", 1.4), pose(0.08)])
    code, _ = controle(capsys, lot, donnees)
    assert code == 1
    verifie_constat(lire_controles(lot), "prix_different_source", "bloquant", "2.1.1",
                    f"Poste 2.1.1 : prix appliqué 1,40 € HT au lieu de 1,50 € HT ({SRC_CABLE}) "
                    "sans hypothèse.")
    donnees["choix"][1]["composants"][0]["hypothese"] = "Tarif négocié par M. Martin le 28/11"
    code, resultat = controle(capsys, lot, donnees)
    assert code == 0, resultat
    verifie_constat(resultat, "prix_different_source", "alerte", "2.1.1",
                    f"Poste 2.1.1 : prix appliqué 1,40 € HT au lieu de 1,50 € HT ({SRC_CABLE}) "
                    ": Tarif négocié par M. Martin le 28/11.")
    ligne = lignes_de(resultat)["2.1.1"]
    assert (ligne["pu_entreprise_ht"], ligne["montant_ht"], ligne["statut"]) == (5.16, 619.2, "alerte")
    assert ligne["composants"][0]["vente_ht"] == 1.323        # 1,40 × 0,7 × 1,35, le prix du choix
    assert ligne["composants"][0]["hypothese"] == "Tarif négocié par M. Martin le 28/11"


@pytest.mark.parametrize("corrections", [None, {"version": 1, "corrections": []}],
                         ids=["sans fichier", "sans correction"])
def test_correction_inconnue_bloque(lot: Path, capsys, corrections):
    code, _ = controle(capsys, lot, remplacer(choix_nominal(), "2.3.1",
                                              composants=[prix_corrige("C9")]),
                       corrections=corrections)
    assert code == 1
    verifie_constat(lire_controles(lot), "correction_inconnue", "bloquant", "2.3.1",
                    "Poste 2.3.1 : correction de prix inconnue : C9.")


def test_source_modifiee_est_une_alerte(lot: Path, capsys):
    """Tarif modifié sur le disque depuis son import (sans réimport) : une
    alerte par poste qui en tire un prix, sans blocage."""
    lignes = [list(l) for l in LIGNES_BASE]
    lignes[0][4] = 118.0
    deposer_tarif(espace_de(lot), lignes=lignes)
    code, resultat = controle(capsys, lot)
    assert code == 0, resultat
    trouves = constats(resultat, "source_modifiee", "alerte")
    assert [c["poste"] for c in trouves] == ACHAT
    assert {c["message"] for c in trouves} == {
        f"Poste {p} : tarif-exemple.xlsx a changé depuis son import : réimportez-le "
        "(`remporte prix importer`) puis relancez le contrôle." for p in ACHAT}
    assert lignes_de(resultat)["2.1.1"]["composants"][0]["prix_source_ht"] == 1.125   # prix importé


def test_tarif_ancien_est_une_alerte_sans_blocage(lot: Path, capsys, monkeypatch):
    """Tarif daté de plus de 365 jours : alerte (message de la base des prix),
    code 0 ; à 365 jours jour pour jour, aucune alerte."""
    ancien = date.today() - timedelta(days=400)
    importer(capsys, monkeypatch, lot, date_tarif=ancien.isoformat())
    code, resultat = controle(capsys, lot)
    assert code == 0, resultat
    trouves = constats(resultat, "tarif_ancien", "alerte")
    assert [c["poste"] for c in trouves] == ACHAT
    assert {c["message"] for c in trouves} == {
        f"Poste {p} : Tarif du {ancien:%d/%m/%Y}, plus de 12 mois : prix à confirmer "
        "auprès du fournisseur." for p in ACHAT}
    assert lignes_de(resultat)["2.1.1"]["composants"][0]["date_tarif"] == ancien.isoformat()
    assert lignes_de(resultat)["2.1.1"]["pu_entreprise_ht"] == 4.9
    limite = date.today() - timedelta(days=365)
    importer(capsys, monkeypatch, lot, date_tarif=limite.isoformat())
    code, resultat = controle(capsys, lot)
    assert code == 0 and constats(resultat, "tarif_ancien") == []


@pytest.mark.parametrize("sans_prix", [False, True], ids=["avec accords vides", "sans fichier"])
def test_prix_impose_inferieur_sans_accord_bloque(reponse: Path, capsys, sans_prix: bool):
    """Prix imposé 42,50 € < prix de l'entreprise 48,10 € sur 120 m : bloquant,
    message exact avec le manque à gagner, `pu_ht` reste à 48,10."""
    relevé(capsys, reponse, [ENTETE, ["3.1", "Câble de garde solaire", "m", 120, None, None, 42.5]], entete=1)
    ecrire_fiche(reponse, fiche())
    donnees = {"version": 1, "choix": [choix("3.1", [provision(48.1, "Câble selon devis du fournisseur.")])]}
    code, resultat = controle(capsys, reponse, donnees, accords=None if sans_prix else AUCUN_ACCORD)
    assert code == 1
    fichier = lire_controles(reponse)
    verifie_constat(fichier, "prix_impose_sans_accord", "bloquant", "3.1",
                    "Poste 3.1 : prix imposé par l'acheteur de 42,50 € HT inférieur à votre prix "
                    "de 48,10 € HT : manque à gagner 672,00 € HT sur 120 m. Pour l'accepter, "
                    "l'utilisateur écrit « Accepter le PU imposé de 42,50 € pour ce lot. »")
    ligne = lignes_de(fichier)["3.1"]
    assert (ligne["pu_entreprise_ht"], ligne["prix_impose_ht"], ligne["pu_ht"],
            ligne["montant_ht"], ligne["manque_a_gagner_ht"], ligne["statut"]) == (
        48.1, 42.5, 48.1, 5772.0, None, "bloque")
    assert fichier["manque_a_gagner_ht"] == 0.0 and fichier["total_ht"] == 5772.0


@pytest.mark.parametrize("reponse_", [
    "Accepter le PU imposé de 42,50 € pour ce lot.",
    "Accepter le PU imposé de 42.50 € HT pour ce lot",
    "  accepter   le  pu  imposé  de  42,5 € pour  ce  lot.  ",
], ids=["phrase exacte", "point décimal et HT", "casse et espaces"])
def test_prix_impose_accepte_par_un_accord_valide(reponse: Path, capsys, reponse_: str):
    """Accord valide : `pu_ht` = prix imposé, manque à gagner calculé, alerte
    `prix_impose_accepte`, code 0 ; la phrase tolère casse, espaces, point
    final, `€ HT` et l'écriture du montant."""
    relevé(capsys, reponse, [ENTETE, ["3.1", "Câble de garde solaire", "m", 120, None, None, 42.5]], entete=1)
    ecrire_fiche(reponse, fiche())
    donnees = {"version": 1, "choix": [choix("3.1", [provision(48.1, "Câble selon devis du fournisseur.")])]}
    code, resultat = controle(capsys, reponse, donnees, accords=accord(42.5, reponse_))
    assert code == 0, resultat
    verifie_constat(resultat, "prix_impose_accepte", "alerte", "3.1",
                    "PU imposé de 42,50 € HT accepté par Camille Exemple le 30/11/2026 : "
                    "manque à gagner 672,00 € HT.")
    assert constats(resultat, niveau="bloquant") == []
    ligne = lignes_de(resultat)["3.1"]
    assert (ligne["pu_entreprise_ht"], ligne["pu_ht"], ligne["montant_ht"],
            ligne["manque_a_gagner_ht"], ligne["statut"]) == (48.1, 42.5, 5100.0, 672.0, "alerte")
    assert (resultat["total_ht"], resultat["manque_a_gagner_ht"]) == (5100.0, 672.0)


@pytest.mark.parametrize("accord_,motif", [
    (accord(42.5, "oui"), "la phrase attendue est « Accepter le PU imposé de 42,50 € pour ce lot. »"),
    (accord(42.5, "D'accord."), "la phrase attendue est « Accepter le PU imposé de 42,50 € pour ce lot. »"),
    (accord(40.0), "il porte sur 40,00 € HT"),
    (accord(42.5, auteur=""), "l'auteur manque"),
], ids=["oui", "d'accord", "montant différent", "auteur vide"])
def test_accord_invalide_bloque(reponse: Path, capsys, accord_: dict, motif: str):
    """Un accord qui ne vaut pas (phrase non reconnue, montant différent, auteur
    vide) : bloquant, le prix de l'entreprise reste appliqué."""
    relevé(capsys, reponse, [ENTETE, ["3.1", "Câble de garde solaire", "m", 120, None, None, 42.5]], entete=1)
    ecrire_fiche(reponse, fiche())
    donnees = {"version": 1, "choix": [choix("3.1", [provision(48.1, "Câble selon devis du fournisseur.")])]}
    code, resultat = controle(capsys, reponse, donnees, accords=accord_)
    assert code == 1
    verifie_constat(resultat, "accord_invalide", "bloquant", "3.1",
                    f"Poste 3.1 : l'accord enregistré ne vaut pas pour le prix imposé de "
                    f"42,50 € HT : {motif}.")
    assert constats(resultat, "prix_impose_accepte") == []
    assert lignes_de(resultat)["3.1"]["pu_ht"] == 48.1
    assert resultat["manque_a_gagner_ht"] == 0.0


def test_bpu_sans_quantite(reponse: Path, capsys):
    """BPU : ni `quantite_manquante` ni montant ; prix imposé inférieur sans
    quantité : « écart de … par … »."""
    colonnes = {"numero": "A", "designation": "B", "unite": "C", "prix_unitaire": "D",
                "prix_impose": "E"}
    relevé(capsys, reponse, [["N°", "Désignation", "Unité", "Prix unitaire HT", "Prix imposé HT"],
                             ["1.1", "Prise de courant 16 A", "u", None, 42.5]],
           entete=1,
           type_="BPU", colonnes=colonnes)
    ecrire_fiche(reponse, fiche())
    donnees = {"version": 1, "choix": [choix("1.1", [provision(48.1, "Prix pratiqué (fictif).")])]}
    code, resultat = controle(capsys, reponse, donnees)
    assert code == 1
    verifie_constat(resultat, "prix_impose_sans_accord", "bloquant", "1.1",
                    "Poste 1.1 : prix imposé par l'acheteur de 42,50 € HT inférieur à votre prix "
                    "de 48,10 € HT : écart de 5,60 € HT par u. Pour l'accepter, l'utilisateur "
                    "écrit « Accepter le PU imposé de 42,50 € pour ce lot. »")
    assert constats(resultat, "quantite_manquante") == []
    ligne = lignes_de(resultat)["1.1"]
    assert (ligne["quantite"], ligne["montant_ht"]) == (None, None)
    assert resultat["type"] == "BPU" and resultat["total_ht"] is None


@pytest.mark.parametrize("champ", ["question", "hypothese"])
def test_question_sans_hypothese_bloque(lot: Path, capsys, champ: str):
    question = {"question": "Le coffret de chantier est-il fourni par le lot 1 ?",
                "hypothese": "Coffret fourni et posé par notre lot."}
    question[champ] = ""
    code, _ = controle(capsys, lot, remplacer(choix_nominal(), "2.3.2", question_acheteur=question))
    assert code == 1
    verifie_constat(lire_controles(lot), "question_sans_hypothese", "bloquant", "2.3.2",
                    "Poste 2.3.2 : question à l'acheteur sans hypothèse retenue en attendant "
                    "sa réponse.")


def test_coefficient_bas_est_une_alerte_sans_poste(lot: Path, capsys):
    ecrire_fiche(lot, fiche(**{**PARAMETRES, "coefficient": "0,9"}))
    code, resultat = controle(capsys, lot)
    assert code == 0, resultat
    verifie_constat(resultat, "coefficient_bas", "alerte", None,
                    "Coefficient de vente inférieur à 1 : les fournitures sont vendues sous "
                    "leur prix d'achat remisé.")
    assert resultat["parametres"]["coefficient"] == 0.9
    assert resultat["total_ht"] == 4260.12          # 0,9 appliqué aux achats


def test_pour_memoire_chiffre_est_une_alerte(lot: Path, capsys):
    """Un poste pour mémoire qui a un choix : son prix est calculé, sa ligne
    reste sans montant et hors total, alerte."""
    donnees = choix_nominal()
    donnees["choix"].append(choix("2.2.2", [prix(PRISE, "Prise de courant 16 A", 4.2)]))
    code, resultat = controle(capsys, lot, donnees)
    assert code == 0, resultat
    verifie_constat(resultat, "pour_memoire_chiffre", "alerte", "2.2.2",
                    "Poste 2.2.2 : poste pour mémoire chiffré : vérifiez que l'acheteur "
                    "attend un prix.")
    ligne = lignes_de(resultat)["2.2.2"]
    assert (ligne["pour_memoire"], ligne["statut"], ligne["montant_ht"]) == (True, "pour_memoire", None)
    assert ligne["pu_entreprise_ht"] == 3.97
    assert resultat["total_ht"] == 4580.44


# ---------------------------------------------------------------------------
# CLI commun
# ---------------------------------------------------------------------------

def test_arguments_refuses_par_argparse_sont_rapportes_en_francais(reponse: Path, capsys):
    message = ("Arguments de la commande chiffrage invalides. Consultez "
               "`remporte chiffrage --help`.")
    base = ["--dossier", str(reponse)]
    for argv in (["chiffrage", "controler", "--lot", "02", "--inconnue", *base],
                 ["chiffrage", "controler", "--lot", "02", "--inconnue", "--json", *base]):
        code = main(argv)
        brut = capsys.readouterr()
        assert code == 1, (argv, code)
        assert "Traceback" not in brut.out + brut.err
        if "--json" in argv:
            assert json.loads(brut.out) == {"ok": False, "erreur": message}
            assert brut.err == ""
        else:
            assert brut.out == ""
            assert brut.err == "Erreur : " + message + "\n"


def test_aide_en_francais(capsys):
    with pytest.raises(SystemExit) as sortie:
        main(["chiffrage", "controler", "-h"])
    assert sortie.value.code == 0
    aide = capsys.readouterr().out
    assert aide.startswith("Utilisation : remporte chiffrage controler")
    for option in ("--lot", "--dossier", "--json"):
        assert option in aide, option
    for anglais in ("usage:", "show this help", "positional arguments"):
        assert anglais not in aide, anglais
