"""Interface en ligne de commande `remporte`.

Sortie texte lisible par défaut, `--json` pour un objet JSON unique sur stdout.
Codes retour : 0 succès, 1 erreur d'usage, 2 dossier de réponse introuvable.
"""

from __future__ import annotations

import argparse
import importlib.resources
import json
import re
import sys
import unicodedata
from pathlib import Path

from remporte import __version__
from remporte import (
    cadre, candidature, charte, chiffrage, conversion, espace, export, formats, inventaire,
    lecture, livraison, lots, prix, recherche, transcription, travail,
)
from remporte.chemins import diagnostic_chemin_trop_long


def main(argv: list[str] | None = None) -> int:
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            pass
    arguments = sys.argv[1:] if argv is None else argv
    commande = arguments[0] if arguments else None
    parser = _construire_parser(_PARSEURS_SOUS_COMMANDES.get(commande, _Parseur))
    try:
        args = parser.parse_args(arguments)
    except espace.Erreur as erreur:
        args = argparse.Namespace(commande=commande, json="--json" in arguments)
        return _signaler_erreur(args, str(erreur))
    if getattr(args, "func", None) is None:
        parser.print_help()
        return 1
    try:
        return args.func(args)
    except (espace.Erreur, transcription.Erreur) as erreur:
        return _signaler_erreur(args, str(erreur))
    except Exception as erreur:  # noqa: BLE001 — jamais de trace Python brute
        diagnostic = diagnostic_chemin_trop_long(erreur)
        message = diagnostic or f"{type(erreur).__name__}: {erreur}"
        return _signaler_erreur(args, message)


# ---------------------------------------------------------------------------
# Parseur en français
# ---------------------------------------------------------------------------

# Messages d'argparse reconnus, sous leurs formes de Python 3.10 à 3.14. Un
# message absent de cette liste reste tel qu'argparse l'a écrit.
_TRADUCTIONS_ARGPARSE = (
    (re.compile(r"the following arguments are required: (?P<noms>.+)"),
     lambda m: ("arguments obligatoires manquants : " if "," in m["noms"]
                else "argument obligatoire manquant : ") + m["noms"]),
    (re.compile(r"argument (?P<arg>.+?): invalid choice: (?P<valeur>.+?)"
                r"(?:, maybe you meant (?P<suggestion>.+?)\?)?"
                r" \(choose from (?P<choix>.+)\)"),
     lambda m: f"{m['arg']} : choix inconnu {m['valeur']}"
               + (f" (vouliez-vous dire {m['suggestion']} ?)" if m["suggestion"] else "")
               + f" ; choix possibles : {m['choix']}"),
    (re.compile(r"unrecognized arguments: (?P<noms>.+)"),
     lambda m: f"arguments non reconnus : {m['noms']}"),
    (re.compile(r"argument (?P<arg>.+?): expected one argument"),
     lambda m: f"{m['arg']} : une valeur est attendue"),
    (re.compile(r"argument (?P<arg>.+?): invalid int value: (?P<valeur>.+)"),
     lambda m: f"{m['arg']} : nombre entier attendu, reçu {m['valeur']}"),
    (re.compile(r"ambiguous option: (?P<option>\S+) could match (?P<choix>.+)"),
     lambda m: f"option ambiguë : {m['option']} peut désigner {m['choix']}"),
)


def _traduire_erreur_argparse(message: str) -> str:
    for motif, traduction in _TRADUCTIONS_ARGPARSE:
        correspondance = motif.fullmatch(message)
        if correspondance:
            return traduction(correspondance)
    return message


class _FormateurAide(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        if prefix is None:
            prefix = "Utilisation : "
        super().add_usage(usage, actions, groups, prefix)


class _Parseur(argparse.ArgumentParser):
    """ArgumentParser dont l'aide et les refus sont en français.

    Une saisie refusée sort en code 1 (erreur d'usage), jamais en 2 : le code 2
    signifie « dossier de réponse introuvable » pour les commandes.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("formatter_class", _FormateurAide)
        super().__init__(*args, **kwargs)
        self._positionals.title = "arguments"
        self._optionals.title = "options"
        for action in self._actions:
            if isinstance(action, argparse._HelpAction):
                action.help = "afficher cette aide et quitter"

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"Erreur : {self.prog} : {_traduire_erreur_argparse(message)}\n"
                     f"Aide : {self.prog} -h\n")


# ---------------------------------------------------------------------------
# Construction du parseur
# ---------------------------------------------------------------------------

class _ParseurSousCommandes(_Parseur):
    """Groupe de sous-commandes : tout refus d'argparse (option inconnue, action
    absente) donne un message unique, sans usage ni trace."""

    commande: str

    def error(self, message: str) -> None:
        raise espace.Erreur(f"Arguments de la commande {self.commande} invalides. "
                            f"Consultez `remporte {self.commande} --help`.")


class _ParseurPrix(_ParseurSousCommandes):
    commande = "prix"


class _ParseurChiffrage(_ParseurSousCommandes):
    commande = "chiffrage"


_PARSEURS_SOUS_COMMANDES = {"prix": _ParseurPrix, "chiffrage": _ParseurChiffrage}


def _construire_parser(classe=None) -> argparse.ArgumentParser:
    communes = argparse.ArgumentParser(add_help=False)
    communes.add_argument(
        "--json", action="store_true",
        help="sortie JSON unique sur stdout",
    )
    avec_dossier = argparse.ArgumentParser(add_help=False)
    avec_dossier.add_argument(
        "--dossier", metavar="CHEMIN",
        help="dossier de réponse (défaut : trouvé en remontant depuis le "
             "répertoire courant)",
    )

    parser = (classe or _Parseur)(
        prog="remporte",
        description="Répondre à un appel d'offres publics avec votre agent IA : "
                    "lecture du DCE, analyse, plan, rédaction, export.",
    )
    parser.add_argument("--version", action="version",
                        version=f"remporte {__version__}",
                        help="afficher la version et quitter")
    sous = parser.add_subparsers(dest="commande", metavar="commande")

    p = sous.add_parser(
        "init", parents=[communes],
        help="initialiser un dossier de réponse depuis un DCE (zip ou dossier)",
    )
    p.add_argument("source", metavar="DCE")
    p.add_argument(
        "--dossier", metavar="CHEMIN",
        help="dossier de réponse (défaut : <nom>-reponse/ dans le répertoire courant)",
    )
    p.add_argument(
        "--forcer", action="store_true",
        help="réindexer un dossier existant sans toucher aux fichiers remplis",
    )
    p.set_defaults(func=_cmd_init)

    p = sous.add_parser("etat", parents=[communes, avec_dossier],
                        help="état d'avancement des étapes")
    p.set_defaults(func=_cmd_etat)

    p_lots = sous.add_parser("lots", help="répartir les pièces et choisir les lots du marché")
    sous_lots = p_lots.add_subparsers(dest="sous_commande", metavar="action", required=True)
    pl = sous_lots.add_parser("enregistrer", parents=[communes, avec_dossier],
                              help="valider le tri des pièces et compléter l'inventaire")
    pl.set_defaults(func=_cmd_lots_enregistrer)
    pl = sous_lots.add_parser("choisir", parents=[communes, avec_dossier],
                              help="enregistrer les lots retenus et préparer leur analyse")
    pl.add_argument("--lots", default="", metavar="LISTE",
                    help="lots retenus, séparés par des virgules")
    pl.add_argument("--par", default="", metavar="NOM", help="nom de la personne qui choisit")
    pl.set_defaults(func=_cmd_lots_choisir)
    pl = sous_lots.add_parser("rapport", parents=[communes, avec_dossier],
                              help="présenter les lots et leurs questions à l'acheteur")
    pl.add_argument("--ouvrir", action="store_true", help="ouvrir le rapport dans le navigateur")
    pl.set_defaults(func=_cmd_lots_rapport)

    p = sous.add_parser("pieces", parents=[communes, avec_dossier],
                        help="inventaire des pièces du DCE")
    p.set_defaults(func=_cmd_pieces)

    p = sous.add_parser("lire", parents=[communes, avec_dossier],
                        help="texte converti d'une pièce (chemin contenant le "
                             "fragment, insensible à la casse)")
    p.add_argument("fragment", metavar="FRAGMENT")
    p.add_argument("--page", type=int, default=None, metavar="N",
                   help="ne rendre que la page N (PDF uniquement)")
    p.add_argument("--tout", action="store_true",
                   help="rendre tout le texte même d'une pièce longue")
    p.set_defaults(func=_cmd_lire)

    avec_base = argparse.ArgumentParser(add_help=False)
    avec_base.add_argument("--base", action="store_true",
                           help="chercher dans les documents de l'entreprise")
    p_trans = sous.add_parser("transcription", help=GUIDES_ANNEXES["transcription"],
                              description=GUIDES_ANNEXES["transcription"])
    sous_trans = p_trans.add_subparsers(dest="sous_commande", metavar="action", required=True)
    pt = sous_trans.add_parser("preparer", parents=[communes, avec_dossier, avec_base],
                               help="rendre les pages d'un PDF en images")
    pt.add_argument("fragment", metavar="FRAGMENT")
    pt.add_argument("--pages", metavar="LISTE", help="pages à rendre, par exemple 1-5,8")
    pt.set_defaults(func=_cmd_transcription)
    pt = sous_trans.add_parser("enregistrer", parents=[communes, avec_dossier, avec_base],
                               help="enregistrer la transcription comme texte de la pièce")
    pt.add_argument("fragment", metavar="FRAGMENT")
    pt.add_argument("fichier", metavar="FICHIER", type=Path)
    pt.set_defaults(func=_cmd_transcription)

    p = sous.add_parser("chercher", parents=[communes, avec_dossier],
                        help="retrouver un passage dans tout le DCE")
    p.add_argument("requete", metavar="TERMES")
    p.add_argument("--limite", type=int, default=5)
    p.set_defaults(func=_cmd_chercher)

    p = sous.add_parser("formats", parents=[communes, avec_dossier],
                        help="formats attendus par l'acheteur : soutenance, "
                             "pages, cadres Excel/Word à compléter")
    p.set_defaults(func=_cmd_formats)

    p_liv = sous.add_parser("livraison", help="pièces à remettre")
    sous_liv = p_liv.add_subparsers(dest="sous_commande", metavar="action", required=True)
    pl = sous_liv.add_parser("dossier", parents=[communes, avec_dossier],
                             help="trouver ou créer le dossier de remise")
    pl.add_argument("--lot", metavar="ID", help="numéro du lot retenu")
    pl.set_defaults(func=_cmd_livraison_dossier)
    pl = sous_liv.add_parser("controler", parents=[communes, avec_dossier],
                             help="contrôler le dossier de remise avant le dépôt (noms, tailles, "
                                  "formats, fichiers parasites), sans ouvrir aucune pièce")
    pl.add_argument("--lot", metavar="ID", help="numéro du lot retenu")
    pl.add_argument("--taille-max", metavar="MO",
                    help="taille maximale d'un fichier, en Mo (1 Mo = 1 048 576 octets)")
    pl.add_argument("--taille-totale-max", metavar="MO",
                    help="taille maximale de l'ensemble du dossier, en Mo")
    pl.add_argument("--formats", metavar="EXT,EXT",
                    help="extensions admises, par exemple pdf,docx,xlsx")
    pl.add_argument("--piece", action="append", metavar="NOM",
                    help="pièce exigée, par le nom exact du fichier dans le dossier de remise "
                         "(à répéter) ; un fichier non listé est signalé")
    pl.set_defaults(func=_cmd_livraison_controler)

    p = sous.add_parser("convertir", parents=[communes],
                        help="créer une copie modifiable d'un fichier .doc ou .xls")
    p.add_argument("fichier", metavar="FICHIER", type=Path)
    p.add_argument("--lot", metavar="ID", help="numéro du lot retenu")
    p.add_argument("--sortie", metavar="CHEMIN", type=Path, help="chemin de la copie")
    p.set_defaults(func=_cmd_convertir)

    p_cand = sous.add_parser("candidature", help="formulaires DC1/DC2/DC4 officiels")
    sous_cand = p_cand.add_subparsers(dest="sous_commande", metavar="action",
                                      required=True)
    pc = sous_cand.add_parser("preparer", parents=[communes, avec_dossier],
                              help="créer candidature/valeurs.json (jamais "
                                   "remplacé s'il existe)")
    pc.set_defaults(func=_cmd_candidature_preparer)
    pc = sous_cand.add_parser("remplir", parents=[communes, avec_dossier],
                              help="écrire DC1, DC2 et DC4 (si sous-traitance) "
                                   "dans le dossier de remise")
    pc.add_argument("--lot", metavar="ID", help="numéro du lot retenu")
    pc.add_argument("--remplacer", action="store_true",
                    help="confirmer le remplacement des formulaires existants")
    pc.set_defaults(func=_cmd_candidature_remplir)

    p = sous.add_parser("cadre", parents=[communes, avec_dossier],
                        help="trame de réponse imposée par l'acheteur (CRT)")
    p.add_argument("fragment", nargs="?", default=None, metavar="FRAGMENT",
                   help="pièce à analyser (défaut : la pièce classée CRT)")
    p.add_argument("--couverture", action="store_true",
                   help="exigences numérotées qu'aucune section ne cite encore")
    p.set_defaults(func=_cmd_cadre)

    p_base = sous.add_parser("base", parents=[communes],
                             help="base d'informations de l'entreprise")
    sous_base = p_base.add_subparsers(dest="sous_commande", metavar="action",
                                      required=True)
    pb = sous_base.add_parser("indexer", parents=[communes],
                              help="convertir et indexer un dossier de documents")
    pb.add_argument("source", metavar="DOSSIER", nargs="?", default=None,
                    help="défaut : ressources/ de l'espace de travail")
    pb.set_defaults(func=_cmd_base_indexer)
    pb = sous_base.add_parser("chercher", parents=[communes],
                              help="chercher dans la base entreprise")
    pb.add_argument("requete", metavar="TERMES")
    pb.add_argument("--limite", type=int, default=5)
    pb.set_defaults(func=_cmd_base_chercher)

    p = sous.add_parser("prix", help="base des prix de l'entreprise")
    actions = p.add_subparsers(dest="sous_commande", metavar="action", required=True)
    pp = actions.add_parser("apercu", parents=[communes],
                            help="voir le contenu d'un tarif ou d'un bordereau")
    pp.add_argument("fichier", metavar="FICHIER")
    pp.add_argument("--lignes", type=int, default=15, metavar="N",
                    help="lignes non vides par onglet (de 1 à 100, défaut 15)")
    pp = actions.add_parser("importer", parents=[communes], help="importer des prix HT")
    pp.add_argument("fichier", nargs="?", metavar="FICHIER")
    pp.add_argument("--correspondance", type=Path, metavar="FICHIER",
                    help="correspondance des colonnes validée")
    pp.add_argument("--tout", action="store_true", help="réimporter les fichiers à correspondance")
    actions.add_parser("etat", parents=[communes], help="voir les fichiers importés et à importer")
    pp = actions.add_parser("chercher", parents=[communes], help="chercher des prix et leur source")
    pp.add_argument("texte", nargs="?", default="", metavar="TEXTE")
    pp.add_argument("--unite", help="garder les prix de cette unité")
    pp.add_argument("--reference", help="début de la référence")
    pp.add_argument("--fournisseur", help="tout ou partie du nom du fournisseur")
    pp.add_argument("--nature", help="nature du prix")
    pp.add_argument("--limite", type=int, default=10, metavar="K",
                    help="nombre de résultats (de 1 à 100, défaut 10)")
    p.set_defaults(func=_cmd_prix)

    p = sous.add_parser("chiffrage", help="chiffrage d'un lot : postes du bordereau, prix, classeur")
    actions = p.add_subparsers(dest="sous_commande", metavar="action", required=True)
    pc = actions.add_parser("preparer", parents=[communes, avec_dossier],
                            help="relever les postes du bordereau de l'acheteur")
    pc.add_argument("--lot", metavar="ID", help="numéro du lot retenu")
    pc.add_argument("--bordereau", metavar="FICHIER",
                    help="bordereau de l'acheteur (.xlsx ou .xlsm) sous dce/ ou reponse/")
    pc.add_argument("--correspondance", type=Path, metavar="FICHIER",
                    help="onglet, ligne d'en-tête et colonnes du bordereau (JSON)")
    pc.set_defaults(func=_cmd_chiffrage_preparer)
    pc = actions.add_parser("controler", parents=[communes, avec_dossier],
                            help="contrôler les choix de prix du lot et calculer le total")
    pc.add_argument("--lot", metavar="ID", help="numéro du lot retenu")
    pc.set_defaults(func=_cmd_chiffrage_controler)
    pc = actions.add_parser("classeur", parents=[communes, avec_dossier],
                            help="produire le classeur de chiffrage et les questions à l'acheteur")
    pc.add_argument("--lot", metavar="ID", help="numéro du lot retenu")
    pc.set_defaults(func=_cmd_chiffrage_classeur)
    pc = actions.add_parser("verifier", parents=[communes, avec_dossier],
                            help="vérifier la copie remplie de la pièce de l'acheteur "
                                 "contre le chiffrage")
    pc.add_argument("--lot", metavar="ID", help="numéro du lot retenu")
    pc.add_argument("fichier", nargs="?", metavar="FICHIER", type=Path,
                    help="copie remplie de la pièce de l'acheteur (.xlsx ou .xlsm)")
    pc.add_argument("--correspondance", type=Path, metavar="FICHIER",
                    help="onglet, ligne d'en-tête et colonnes de la copie (JSON), si sa "
                         "mise en page diffère du bordereau relevé")
    pc.set_defaults(func=_cmd_chiffrage_verifier)

    p = sous.add_parser("guide", help="méthode d'une étape (sans argument : liste)")
    p.add_argument("etape", nargs="?", default=None, metavar="ETAPE")
    p.set_defaults(func=_cmd_guide)

    p = sous.add_parser(
        "exporter", parents=[communes, avec_dossier],
        help="produire dossier.html et les documents de travail "
             "(analyse, feuille de route, matrice de conformité)",
    )
    p.add_argument(
        "--formats",
        default="html,analyse,feuille,matrice", metavar="LISTE",
        help="formats parmi html,analyse,feuille,matrice (défaut : tous)",
    )
    p.set_defaults(func=_cmd_exporter)

    p = sous.add_parser("espace", parents=[communes],
                        help="créer un espace de travail : ressources/ et DCEs/")
    p.add_argument("chemin", nargs="?", default=".", metavar="CHEMIN",
                   help="défaut : le répertoire courant")
    p.set_defaults(func=_cmd_espace)

    p = sous.add_parser("fiche", parents=[communes],
                        help="fiche entreprise lue par les agents (créée par /remporte:init)")
    p.add_argument("--creer", action="store_true",
                   help="créer la fiche depuis le gabarit si elle n'existe pas")
    p.set_defaults(func=_cmd_fiche)

    p = sous.add_parser("html", parents=[communes],
                        help="mettre un fichier markdown en page HTML (charte Remporte)")
    p.add_argument("source", metavar="FICHIER.md")
    p.add_argument("-o", "--sortie", default=None, metavar="FICHIER.html",
                   help="défaut : même nom, extension .html")
    p.set_defaults(func=_cmd_html)


    return parser


# ---------------------------------------------------------------------------
# Aides
# ---------------------------------------------------------------------------

def _sortie_json(objet) -> None:
    print(json.dumps(objet, ensure_ascii=False, indent=2, allow_nan=False))


def _signaler_erreur(args, message: str, code: int = 1) -> int:
    commandes_json = {"init", "etat", "lots", "livraison", "convertir", "candidature",
                      "exporter", "transcription", "prix", "chiffrage"}
    if getattr(args, "json", False) and args.commande in commandes_json:
        _sortie_json({"ok": False, "erreur": message})
    else:
        print(f"Erreur : {message}", file=sys.stderr)
    return code


def _dossier_reponse(args) -> Path | None:
    """Dossier de réponse explicite ou trouvé en remontant depuis le cwd."""
    if getattr(args, "dossier", None):
        candidat = Path(args.dossier)
        if (candidat / ".remporte" / "etat.json").is_file():
            return candidat
        return None
    return espace.trouver_dossier(Path.cwd())


def _dossier_ou_code(args) -> tuple[Path | None, int]:
    dossier = _dossier_reponse(args)
    if dossier is None:
        cible = getattr(args, "dossier", None) or str(Path.cwd())
        code = _signaler_erreur(
            args, f"pas de dossier de réponse (.remporte/etat.json) dans {cible} "
            "ni au-dessus. Lancez `remporte init <DCE>` d'abord.",
            code=2,
        )
        return None, code
    return dossier, 0


def _etat_json(dossier: Path) -> dict | None:
    chemin = dossier / ".remporte" / "etat.json"
    if not chemin.exists():
        return None
    return json.loads(chemin.read_text(encoding="utf-8"))


def _nombre(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _tableau_texte(en_tetes: list[str], lignes: list[list[str]]) -> str:
    largeurs = [len(entete) for entete in en_tetes]
    for ligne in lignes:
        for i, cellule in enumerate(ligne):
            largeurs[i] = max(largeurs[i], len(cellule))

    def _ligne(cellules: list[str]) -> str:
        return "  ".join(
            cellule.ljust(largeurs[i]) for i, cellule in enumerate(cellules)
        ).rstrip()

    sortie = [_ligne(en_tetes), "  ".join("-" * l for l in largeurs)]
    sortie += [_ligne(ligne) for ligne in lignes]
    return "\n".join(sortie)


def _lire_ressource(*parties: str) -> str | None:
    ressource = importlib.resources.files("remporte")
    for partie in parties:
        ressource = ressource / partie
    if not ressource.is_file():
        return None
    return ressource.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------

def _cmd_init(args) -> int:
    source = Path(args.source)
    if not source.exists():
        # Selon la version de Python, exists() peut masquer une erreur de longueur.
        try:
            source.stat()
        except (OSError, ValueError) as erreur:
            if diagnostic_chemin_trop_long(erreur):
                raise
        raise espace.Erreur(f"source introuvable : {source}")
    racine = travail.trouver_espace()
    nom = source.stem or source.name
    if args.dossier:
        dossier = Path(args.dossier)
    elif racine is not None:
        dossier = racine / travail.DCES / nom
    else:
        dossier = Path.cwd() / f"{nom}-reponse"
    if not args.json:
        print(f"Initialisation depuis {source}…")
    donnees = espace.initialiser(source, dossier, forcer=args.forcer)
    if args.json:
        _sortie_json({"ok": True, **donnees})
        return 0
    pieces = donnees["pieces"]
    lues = sum(1 for p in pieces if p["statut"] == "ok")
    print(f"Dossier de réponse : {dossier}")
    print(f"Pièces : {len(pieces)} ({lues} converties)")
    if donnees["non_extraits"]:
        _afficher_non_extraits(donnees["non_extraits"])
    if donnees["retirees"]:
        print(f"Pièces retirées ({len(donnees['retirees'])}) :")
        for chemin in donnees["retirees"]:
            print(f"  dce/{chemin}")
    for message in inventaire.pieces_attendues_absentes({p["type"] for p in pieces}):
        print(f"  ! {message}")
    a_remplir = sorted({p["type"] for p in pieces} & espace.PIECES_REMPLISSABLES)
    if a_remplir:
        print(f"  Pièces à remplir dans le format de l'acheteur ({', '.join(a_remplir)}) : "
              "voir 01-pieces.md")
    print("Suite : remporte etat")
    return 0


def _afficher_non_extraits(non_extraits: list[dict]) -> None:
    """Fichiers que l'import n'a pas pu écrire, et la marche à suivre quand c'est
    une question de longueur de chemin."""
    pluriel = "s" if len(non_extraits) > 1 else ""
    print(f"  ! {len(non_extraits)} fichier{pluriel} du DCE non extrait{pluriel} : "
          "la réponse serait incomplète.")
    for entree in non_extraits:
        print(f"    - {entree['nom']} : {entree['motif']}")
    if any(e["motif"] == lecture.MOTIF_CHEMIN_TROP_LONG for e in non_extraits):
        print("    Raccourcissez ces noms ou placez l'espace de travail plus près de la racine "
              "du disque, puis relancez remporte init --forcer.")


def _cmd_etat(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    etat = espace.etat(dossier)
    if args.json:
        _sortie_json({"ok": True, **etat})
        return 0
    print(f"Dossier : {etat['dossier']}")
    for nom in espace.ETAPES:
        if nom == "analyse":
            print(f"  {etat['lots']['message']}")
            continue
        info = etat["etapes"][nom]
        detail = "" if info["marqueurs"] is None else f" ({info['marqueurs']} restants)"
        print(f"  {nom:<10} [{info['etat']}]{detail}")
    if etat["prochaine"]:
        print(f"Prochaine étape : {etat['prochaine']}")
        print(f"  {etat['commande']}")
    else:
        print("Toutes les étapes sont faites.")
    return 0


def _cmd_lots_enregistrer(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    resultat = lots.enregistrer(dossier)
    if args.json:
        _sortie_json({"ok": True, **resultat})
    else:
        print(f"Tri enregistré pour les lots {', '.join(resultat['lots'])}.")
        if "message" in resultat:
            print(resultat["message"])
    return 0


def _cmd_lots_choisir(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    resultat = lots.choisir(dossier, args.lots, args.par)
    if args.json:
        _sortie_json({"ok": True, **resultat})
    else:
        print(f"Lots retenus : {', '.join(resultat['choix']['retenus'])}.")
    return 0


def _cmd_lots_rapport(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    resultat = lots.rapport(dossier, ouvrir=args.ouvrir)
    if args.json:
        _sortie_json({"ok": True, **resultat})
    else:
        print(f"Rapport des lots : {resultat['html']}")
        if "message" in resultat:
            print(resultat["message"])
        for identifiant, problemes in resultat["problemes"].items():
            print(f"  Lot {identifiant}, analyse en cours")
            for probleme in problemes:
                print(f"    - {probleme}")
    return 0


def _cmd_pieces(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    donnees = _etat_json(dossier)
    if donnees is None:
        print(
            f"Erreur : {dossier} n'a pas d'inventaire (etat.json absent). "
            "Relancez `remporte init`.",
            file=sys.stderr,
        )
        return 1
    pieces = donnees["pieces"]
    try:
        tri = lots.lire(dossier)
    except espace.Erreur:
        tri = None
    libelles = lots.colonne_lot(tri)
    scans = {p["chemin"] for p in pieces
             if transcription.a_transcrire(Path(p["chemin"]), p["statut"], p["pages"])}
    if args.json:
        _sortie_json({"pieces": [
            {**p, "lot": libelles.get(f"dce/{p['chemin']}"),
             **({"a_transcrire": True} if p["chemin"] in scans else {})}
            for p in pieces
        ], "non_extraits": espace.fichiers_non_extraits(donnees)})
        return 0
    lignes = [
        [p["type"], libelles.get(f"dce/{p['chemin']}", "—"), p["statut"],
         str(p["pages"]) if p["pages"] is not None else "—",
         _nombre(p["texte"]) if p["texte"] else "0", f"dce/{p['chemin']}"]
        for p in pieces
    ]
    print(_tableau_texte(
        ["Type", "Lot", "Statut", "Pages", "Texte", "Pièce"], lignes
    ))
    for p in pieces:
        if p["statut"] != "ok":
            renvoi = transcription.RENVOI if p["chemin"] in scans else ""
            print(f"  ! dce/{p['chemin']} : {p['statut']} — {p['motif']}{renvoi}")
    for entree in espace.fichiers_non_extraits(donnees):
        print(f"  ! non extrait : {entree['nom']} — {entree['motif']}")
    return 0


def _page_du_texte(texte: str, numero: int) -> str | None:
    parties = re.split(r"<!-- page (\d+) -->", texte)
    if numero == 1:
        return parties[0].strip() or None
    for i in range(1, len(parties), 2):
        if int(parties[i]) == numero:
            return parties[i + 1].strip() or None
    return None


def _normaliser(texte: str) -> str:
    """Forme Unicode composée, « / » pour séparateur, minuscules : un chemin se
    compare à un fragment copié sous macOS (forme décomposée) ou depuis Windows
    (`\\`)."""
    return unicodedata.normalize("NFC", texte).replace("\\", "/").lower()


def _fragment_normalise(demande: str, racine: str = "dce/") -> str:
    """Fragment tel qu'il se compare aux chemins : `_normaliser`, sans « ./ » ni
    le préfixe de la racine (« dce/ » des pièces, « ressources/ » de la base)."""
    fragment = _normaliser(demande).strip()
    for prefixe in ("./", racine):
        if fragment.startswith(prefixe):
            fragment = fragment[len(prefixe):]
    return fragment


def _chercher_piece(pieces: list[dict], demande: str) -> tuple[dict | None, str]:
    fragment = _fragment_normalise(demande)
    # `remporte lire rc` doit trouver « Reglement de la consultation.pdf » :
    # un type de pièce connu se cherche d'abord dans l'inventaire.
    candidats = [p for p in pieces if p.get("type", "").lower() == fragment]
    if not candidats:
        candidats = [p for p in pieces if fragment in _normaliser(p["chemin"])]
    if len(candidats) == 1:
        return candidats[0], ""
    if not candidats:
        lignes = [f"Aucune pièce dont le chemin contient « {demande} ».", "Pièces du dossier :"]
        lignes += [f"  dce/{p['chemin']}" for p in pieces]
    else:
        lignes = [f"{len(candidats)} pièces contiennent « {demande} » :"]
        lignes += [f"  dce/{p['chemin']}" for p in candidats]
        lignes.append("Précisez le fragment.")
    return None, "\n".join(lignes)


def _cmd_lire(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    donnees = _etat_json(dossier)
    if donnees is None:
        print(
            f"Erreur : {dossier} n'a pas d'inventaire (etat.json absent). "
            "Relancez `remporte init`.",
            file=sys.stderr,
        )
        return 1
    piece, erreur = _chercher_piece(donnees["pieces"], args.fragment)
    if piece is None:
        print(erreur)
        return 1
    if piece["statut"] != "ok":
        print(f"dce/{piece['chemin']} : {piece['statut']} — "
              f"{piece['motif'] or 'texte indisponible'}")
        return 1
    cache = dossier / ".remporte" / "texte" / (piece["chemin"] + ".md")
    if cache.exists():
        texte = cache.read_text(encoding="utf-8", errors="replace")
    else:
        conversion = lecture.convertir(dossier / "dce" / piece["chemin"])
        if conversion.statut != "ok":
            print(f"dce/{piece['chemin']} : {conversion.statut} — "
                  f"{conversion.motif or 'texte indisponible'}")
            return 1
        texte = conversion.texte
    if args.page is not None:
        extrait = _page_du_texte(texte, args.page)
        if extrait is None:
            print(f"Page {args.page} absente de dce/{piece['chemin']}.")
            return 1
        print(extrait)
        return 0
    if len(texte) > _SEUIL_PIECE_LONGUE and not args.tout:
        print(_sommaire(texte, piece["chemin"]))
        return 0
    print(texte)
    return 0


# Au-delà, une pièce lue d'un bloc coûte cher à l'agent (un CCTP fait souvent
# plusieurs centaines de milliers de caractères) : on rend d'abord son sommaire.
_SEUIL_PIECE_LONGUE = 30_000


def _sommaire(texte: str, chemin: str) -> str:
    """Titres de la pièce (ou première ligne de chaque page d'un PDF), avec la
    façon de lire la suite sans tout charger."""
    taille = f"{len(texte):,}".replace(",", " ")
    lignes = [f"dce/{chemin} : {taille} caractères, pièce longue.", "Sommaire :"]
    titres = re.findall(r"^(#{1,3}) +(.+)$", texte, re.MULTILINE)
    if titres:
        for diese, titre in titres:
            lignes.append(f"{'  ' * (len(diese) - 1)}- {titre.strip()[:90]}")
    else:
        parties = re.split(r"<!-- page (\d+) -->", texte)
        pages = [("1", parties[0])] + list(zip(parties[1::2], parties[2::2]))
        repetees = _lignes_repetees([contenu for _, contenu in pages])
        for numero, contenu in pages:
            premiere = next(
                (l.strip() for l in contenu.splitlines()
                 if len(l.strip()) > 3 and _forme(l) not in repetees),
                "",
            )
            if premiere:
                lignes.append(f"  page {numero} : {premiere[:90]}")
    lignes += [
        "",
        "Pour lire sans tout charger : `remporte chercher \"<termes>\"` pour un passage,",
        "`remporte lire <pièce> --page N` pour une page, `--tout` pour l'ensemble.",
    ]
    return "\n".join(lignes)


def _forme(ligne: str) -> str:
    """Ligne sans chiffres ni blancs : « Page 3/185 » et « Page 4/185 » se valent."""
    return re.sub(r"[\d\s]+", "", ligne)


def _lignes_repetees(pages: list[str]) -> set[str]:
    """En-têtes et pieds de page : les lignes présentes sur au moins un tiers
    des pages."""
    compte: dict[str, int] = {}
    for contenu in pages:
        for forme in {_forme(l) for l in contenu.splitlines() if l.strip()}:
            compte[forme] = compte.get(forme, 0) + 1
    seuil = max(3, len(pages) // 3)
    return {forme for forme, nombre in compte.items() if nombre >= seuil}


def _indenter(texte: str) -> str:
    """Passage complet, indenté sous son rang : un extrait tronqué cachait les
    chiffres que l'agent venait chercher."""
    return "\n".join(f"   {ligne}" for ligne in texte.strip().splitlines())


def _cmd_chercher(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    if not (dossier / ".remporte" / "index.sqlite").exists():
        print(
            f"Erreur : aucun index dans {dossier}. Relancez `remporte init` "
            "pour indexer le DCE.",
            file=sys.stderr,
        )
        return 1
    resultats = recherche.chercher_dce(dossier, args.requete, args.limite)
    if args.json:
        _sortie_json({"resultats": resultats})
        return 0
    if not resultats:
        print(f"Aucun passage du DCE ne correspond à « {args.requete} ».")
        return 0
    for rang, resultat in enumerate(resultats, 1):
        print(f"{rang}. {resultat['piece']} (score {resultat['score']:.2f})")
        print(_indenter(resultat["passage"]))
        print()
    return 0


def _cmd_cadre(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    donnees = _etat_json(dossier)
    if donnees is None:
        print(
            f"Erreur : {dossier} n'a pas d'inventaire (etat.json absent). "
            "Relancez `remporte init`.",
            file=sys.stderr,
        )
        return 1
    pieces = donnees["pieces"]
    if args.fragment:
        fragment = _fragment_normalise(args.fragment)
        candidats = [p for p in pieces if fragment in _normaliser(p["chemin"])]
        if not candidats:
            print(f"Aucune pièce dont le chemin contient « {args.fragment} ».")
            return 1
        if len(candidats) > 1:
            print(f"{len(candidats)} pièces contiennent « {args.fragment} » :")
            for p in candidats:
                print(f"  dce/{p['chemin']}")
            return 1
    else:
        candidats = [p for p in pieces if p["type"] == "CRT"]
        if not candidats:
            print("Aucun CRT identifié dans ce dossier. Nommez la pièce : "
                  "remporte cadre <fragment>")
            for p in pieces:
                print(f"  [{p['type']}] dce/{p['chemin']}")
            return 1
        if len(candidats) > 1:
            print("Plusieurs pièces classées CRT :")
            for p in candidats:
                print(f"  dce/{p['chemin']}")
            print("Précisez : remporte cadre <fragment>")
            return 1
    piece = candidats[0]
    resultat = cadre.extraire_cadre(dossier / "dce" / piece["chemin"])
    resultat["piece"] = f"dce/{piece['chemin']}"
    if args.couverture:
        return _afficher_couverture(dossier, resultat, args.json)
    if args.json:
        _sortie_json(resultat)
        return 0
    print(f"Cadre de réponse — dce/{piece['chemin']} "
          f"(origine : {resultat['origine']}, {len(resultat['points'])} points)")
    if not resultat["points"]:
        print("  Aucune demande explicite au candidat trouvée dans cette pièce.")
        return 0
    for point in resultat["points"]:
        chapitre = f"  [{point['niveau']}]" if point["niveau"] else ""
        print(f"  {point['numero']}. {point['titre']}{chapitre}")
    print(f"Total : {len(resultat['points'])} points. Si votre affichage est tronqué, "
          "`remporte cadre --json` les rend tous.")
    return 0


def _afficher_couverture(dossier: Path, resultat: dict, en_json: bool) -> int:
    """Exigences numérotées du CRT qu'aucune section ne cite par son identifiant."""
    entrees = cadre.couverture(dossier, resultat)
    if entrees is None:
        print("Le contrôle de couverture demande un CRT à exigences numérotées "
              "(« PP 001 »…) ; celui-ci n'en a pas. Relisez-le point par point.")
        return 0
    total = len(entrees)
    absents = [entree["point"] for entree in entrees if not entree["couverte"]]
    if en_json:
        _sortie_json({"total": total, "absents": absents})
        return 0
    print(f"Exigences du CRT citées dans les sections : {total - len(absents)} sur {total}.")
    for point in absents:
        print(f"  absente : {point['titre']}")
    if absents:
        print("Citez l'identifiant (ex. « PP 009 ») dans la section qui y répond.")
    return 0


def _cmd_formats(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    donnees = _etat_json(dossier)
    if donnees is None:
        print(
            f"Erreur : {dossier} n'a pas d'inventaire (etat.json absent). "
            "Relancez `remporte init`.",
            file=sys.stderr,
        )
        return 1
    constats = formats.detecter(dossier, donnees["pieces"])
    if args.json:
        _sortie_json({"constats": constats})
        return 0
    if not constats:
        print("Aucune contrainte de forme détectée dans ce DCE.")
        return 0
    print(f"Formats attendus par l'acheteur ({len(constats)} constats) :")
    for constat in constats:
        print(f"- {formats.libelle(constat)}")
        print(f"  source : dce/{constat['piece']}")
        print(f"  « {constat['extrait']} »")
    return 0


def _cmd_livraison_dossier(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    chemin = livraison.dossier_lot(dossier, args.lot)
    if args.json:
        _sortie_json({"ok": True, "chemin": str(chemin)})
    else:
        print(chemin)
    return 0


def _cmd_livraison_controler(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    resultat = livraison.controler(
        dossier, args.lot, taille_max=args.taille_max,
        taille_totale_max=args.taille_totale_max, formats=args.formats, pieces=args.piece)
    if args.json:
        _sortie_json(resultat)
    else:
        n = len(resultat["fichiers"])
        print(f"Dossier de remise : {n} fichier{'s' if n > 1 else ''}, "
              f"{livraison._mo(resultat['total_octets'])}.")
        bloquants = [c["message"] for c in resultat["constats"] if c["niveau"] == "bloquant"]
        alertes = [c["message"] for c in resultat["constats"] if c["niveau"] == "alerte"]
        print("À lever avant le dépôt :" if bloquants else "Aucun point bloquant.")
        for message in bloquants:
            print(f"- {message}")
        if alertes:
            print("À vérifier :")
            for message in alertes:
                print(f"- {message}")
        print(f"Dossier : {resultat['dossier']}")
    return 0 if resultat["ok"] else 1


def _cmd_convertir(args) -> int:
    resultat = conversion.convertir(args.fichier, args.sortie, lot=args.lot)
    if args.json:
        _sortie_json({"ok": True, "fichier": str(resultat.fichier), "methode": resultat.methode,
                      "pertes": resultat.pertes, "conseil": resultat.conseil})
    else:
        print(f"Fichier produit : {resultat.fichier}")
        print(f"Méthode : {resultat.methode}")
        if resultat.pertes:
            print(f"Perdu : {resultat.pertes}")
            print(resultat.conseil)
    return 0


def _cmd_candidature_preparer(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    chemin = candidature.preparer(dossier)
    if args.json:
        _sortie_json({"valeurs": str(chemin)})
        return 0
    print(f"Valeurs de candidature : {chemin}")
    print("Renseignez chaque champ « valeur », puis : "
          "remporte candidature remplir")
    return 0


def _cmd_candidature_remplir(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    resultat = candidature.remplir(dossier, args.lot, remplacer=args.remplacer)
    if args.json:
        _sortie_json({"ok": True, **resultat})
        return 0
    for produit in resultat["produits"]:
        print(f"{produit['formulaire']} → {dossier / produit['chemin']}")
    for non_produit in resultat["non_produits"]:
        print(f"{non_produit['formulaire']} → non produit "
              f"({non_produit['motif']})")
    if "message" in resultat:
        print(resultat["message"])
    _afficher_champs(
        "Champs non remplis (complétez candidature/valeurs.json puis "
        "relancez) :", resultat["non_remplis"])
    _afficher_champs(
        "Optionnels laissés vides (sans objet si vous n'avez rien à dire) :",
        resultat["optionnels_vides"])
    _afficher_champs("À porter à la main dans le fichier :",
                     resultat["manuels"])
    for formulaire, anomalies in resultat["anomalies"].items():
        for var, message in anomalies.items():
            print(f"  ! {formulaire}/{var} : {message}")
    return 0


def _afficher_champs(titre: str, par_formulaire: dict) -> None:
    if not par_formulaire:
        return
    print(titre)
    for formulaire, variables in par_formulaire.items():
        print(f"  {formulaire} : {', '.join(variables)}")


def _cmd_transcription(args) -> int:
    preparer = args.sous_commande == "preparer"
    if args.base:
        racine = travail.trouver_espace()
        if racine is None:
            return _signaler_erreur(args, "Lancez la commande dans l'espace de travail.")
        source = racine / travail.RESSOURCES
        base = recherche.chemin_base()
        pdfs = [p.relative_to(source) for p in recherche.fichiers_base(source, base)
                if p.suffix.lower() == ".pdf"]
        fragment = _fragment_normalise(args.fragment, "ressources/")
        candidats = [p for p in pdfs if fragment in _normaliser(p.as_posix())]
        if len(candidats) != 1:
            chemins = "\n".join(p.as_posix() for p in candidats or pdfs)
            message = (f"Plusieurs PDF correspondent à « {args.fragment} ». Précisez le fragment."
                       if candidats else f"Aucun PDF ne correspond à « {args.fragment} ».")
            return _signaler_erreur(args, f"{message}\n{chemins}".rstrip())
        relatif = candidats[0]
        identite = {"document": relatif.as_posix()}
        resultat = (transcription.preparer(source / relatif, base, relatif, args.pages)
                    if preparer else transcription.enregistrer_base(source, base, relatif, args.fichier))
    else:
        dossier, code = _dossier_ou_code(args)
        if dossier is None:
            return code
        donnees = _etat_json(dossier)
        if donnees is None:
            return _signaler_erreur(args, "Inventaire absent. Relancez `remporte init`.")
        piece, erreur = _chercher_piece(donnees["pieces"], args.fragment)
        if piece is None:
            return _signaler_erreur(args, erreur)
        relatif = Path(piece["chemin"])
        if relatif.anchor or ".." in relatif.parts:
            return _signaler_erreur(args, f"Pièce hors du DCE : {piece['chemin']}.")
        if relatif.suffix.lower() != ".pdf":
            return _signaler_erreur(args, f"La pièce dce/{piece['chemin']} doit être un PDF.")
        identite = {"piece": f"dce/{piece['chemin']}"}
        resultat = (transcription.preparer(dossier / "dce" / relatif, dossier / ".remporte",
                                           relatif, args.pages)
                    if preparer else transcription.enregistrer(dossier, donnees, piece, args.fichier))
    if args.json:
        _sortie_json({"ok": True, **identite, **resultat})
    elif preparer:
        for image in resultat["images"]:
            print(f"Page {image['page']} : {image['chemin']}")
        if resultat["pages_restantes"]:
            print(f"Pages restantes à rendre avec --pages {resultat['pages_restantes']}")
        print(f"Écrivez la transcription dans {resultat['transcription']}, puis lancez "
              "`remporte transcription enregistrer`.")
    else:
        print(f"Transcription enregistrée pour {identite.get('piece') or identite['document']}.")
    return 0


def _cmd_base_indexer(args) -> int:
    racine = travail.trouver_espace()
    if args.source:
        source = Path(args.source)
    elif racine is not None:
        source = racine / travail.RESSOURCES
    else:
        print("Erreur : indiquez le dossier des documents de l'entreprise, ou "
              "lancez la commande dans un espace de travail (remporte espace).",
              file=sys.stderr)
        return 1
    if not source.is_dir():
        print(f"Erreur : source introuvable ou pas un dossier : {source}",
              file=sys.stderr)
        return 1
    base = recherche.chemin_base()
    scans: list[str] = []
    nombre = recherche.indexer_base(source, base, a_transcrire=scans)
    if args.json:
        _sortie_json({"base": str(base), "passages": nombre, "a_transcrire": scans})
        return 0
    print(f"Base : {base}")
    print(f"Passages indexés : {_nombre(nombre)}")
    if scans:
        print("PDF scannés non lus (remporte guide transcription) :")
        for chemin in scans:
            print(f"  {chemin}")
    return 0


def _cmd_base_chercher(args) -> int:
    base = recherche.chemin_base()
    if not (base / "index.sqlite").exists():
        print(
            f"Erreur : base absente dans {base}. Lancez d'abord "
            "`remporte base indexer <dossier>`.",
            file=sys.stderr,
        )
        return 1
    resultats = recherche.chercher_base(base, args.requete, args.limite)
    if args.json:
        _sortie_json({"resultats": resultats})
        return 0
    if not resultats:
        print(f"Aucun passage de la base ne correspond à « {args.requete} ».")
        return 0
    for rang, resultat in enumerate(resultats, 1):
        print(f"{rang}. {resultat['piece']} (score {resultat['score']:.2f})")
        print(_indenter(resultat["passage"]))
        print()
    return 0


def _cmd_prix(args) -> int:
    dossier = prix.dossier_prix()
    action = args.sous_commande
    if action == "apercu":
        if not 1 <= args.lignes <= 100:
            raise espace.Erreur("--lignes doit être compris entre 1 et 100.")
        resultat = prix.apercu(dossier, Path(args.fichier), args.lignes)
    elif action == "importer":
        if args.tout:
            if args.fichier is not None or args.correspondance is not None:
                raise espace.Erreur("--tout s'utilise seul.")
            resultat = prix.importer_tout(dossier)
        else:
            if not args.fichier:
                raise espace.Erreur("Indiquez un fichier de prix à importer ou utilisez --tout.")
            resultat = prix.importer(dossier, Path(args.fichier), args.correspondance)
    elif action == "etat":
        resultat = prix.etat(dossier)
    else:
        if not 1 <= args.limite <= 100:
            raise espace.Erreur("--limite doit être comprise entre 1 et 100.")
        resultat = prix.chercher(dossier, args.texte, unite=args.unite, reference=args.reference,
                                 fournisseur=args.fournisseur, nature=args.nature, limite=args.limite)
    if args.json:
        _sortie_json(resultat)
    else:
        _afficher_prix(action, resultat)
    return 0


def _afficher_prix(action: str, resultat: dict) -> None:
    if resultat.get("message"):
        print(resultat["message"])
    if action == "apercu":
        libelles = dict(zip(("prix", "designation", "reference", "unite", "fournisseur", "famille", "date"),
                            ("Prix", "Désignation", "Référence", "Unité", "Fournisseur", "Famille", "Date")))
        _afficher_apercu(resultat["feuilles"], libelles, resultat["fichier"])
    elif action == "importer":
        for fichier in resultat.get("fichiers", [resultat]):
            if not fichier["ok"]:
                print(f"{fichier['fichier']} — {fichier['erreur']}")
                continue
            print(f"{fichier['fichier']} — {fichier['importes']} prix importés, "
                  f"{fichier['ignorees']['total']} lignes ignorées")
            for cle in ("message", "alerte"):
                if fichier.get(cle) and (cle != "message" or fichier is not resultat):
                    print(fichier[cle])
        if resultat.get("sans_correspondance"):
            print("Sans correspondance : " + ", ".join(resultat["sans_correspondance"]))
    elif action == "etat":
        sources = resultat["sources"]
        print(_tableau_texte(["Fichier", "Prix", "État", "Date du tarif"], [
            [s["fichier"], _nombre(s["prix"]), s["etat"], s["date_tarif"]] for s in sources
        ]))
        for titre, fichiers in (
            ("À importer", resultat["a_importer"]),
            ("À réimporter", [s["fichier"] for s in sources if s["etat"] == "modifié depuis l'import"]),
        ):
            if fichiers:
                print(f"{titre} : " + ", ".join(fichiers))
        for source in sources:
            if source["alerte"]:
                print(f"{source['fichier']} — {source['alerte']}")
    else:
        if not resultat["resultats"]:
            print("Aucun prix ne correspond.")
        for trouve in resultat["resultats"]:
            source = trouve["source"]
            ligne = prix.citer_ligne(source["onglet"], source["ligne"])
            montant = f"{trouve['prix_unitaire_ht']:.4f}".rstrip("0").rstrip(".").replace(".", ",")
            alerte = f" — {trouve['alerte']}" if trouve["alerte"] else ""
            print(f"{trouve['designation']} — {montant} € HT / {trouve['unite']} "
                  f"({trouve['nature']}) — {source['fichier']}, {ligne}{alerte}")


def _afficher_apercu(feuilles: list[dict], libelles: dict[str, str], fichier: str) -> None:
    """Aperçu d'un classeur, onglet par onglet, avec ses colonnes candidates."""
    for feuille in feuilles:
        print(f"{feuille['onglet'] or fichier} — {feuille['lignes']} lignes, "
              f"{feuille['colonnes']} colonnes")
        print(f"En-tête probable : {feuille['ligne_entete_probable'] or 'aucun'}")
        candidats = ", ".join(f"{libelles[nom]} {col}"
                              for nom, col in feuille["colonnes_candidates"].items() if col)
        print(f"Colonnes candidates : {candidats or 'aucune'}")
        for ligne in feuille["apercu"]:
            cellules = " | ".join(f"{col} : {texte}" for col, texte in ligne["cellules"].items())
            print(f"Ligne {ligne['ligne']} : {cellules}")


def _cmd_chiffrage_preparer(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    resultat = chiffrage.preparer(dossier, args.lot, args.bordereau, args.correspondance)
    if args.json:
        _sortie_json(resultat)
    elif resultat["releve"]:
        _afficher_releve(resultat)
    else:
        libelles = {"prix_unitaire": "Prix unitaire", "montant": "Montant",
                    "prix_impose": "Prix imposé", "numero": "N°", "designation": "Désignation",
                    "unite": "Unité", "quantite": "Quantité"}
        _afficher_apercu(resultat["feuilles"], libelles, resultat["bordereau"])
        print(resultat["message"])
    return 0


def _afficher_releve(resultat: dict) -> None:
    postes = resultat["postes"]
    memoire = f", dont {resultat['pour_memoire']} pour mémoire" if resultat["pour_memoire"] else ""
    print(f"{postes} {'poste relevé' if postes == 1 else 'postes relevés'} dans "
          f"{resultat['bordereau']} ({resultat['type']}){memoire}.")
    if resultat["a_quantifier"]:
        print("Postes sans quantité : " + ", ".join(resultat["a_quantifier"]))
    if resultat["unites_inconnues"]:
        print("Unités non reconnues : " + ", ".join(
            f"{u['poste']} ({u['unite'] or 'sans unité'})" for u in resultat["unites_inconnues"]))
    if resultat["prix_imposes"]:
        print("Prix imposés par l'acheteur : " + ", ".join(resultat["prix_imposes"]))
    if resultat["alertes"]:
        print("Alertes : " + " ".join(resultat["alertes"]))
    print(f"Postes : {resultat['fichier']}")


def _cmd_chiffrage_controler(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    resultat = chiffrage.controler(dossier, args.lot)
    if args.json:
        _sortie_json(resultat)
    else:
        _afficher_controles(resultat)
    return 0 if resultat["ok"] else 1


def _afficher_controles(resultat: dict) -> None:
    """Total (incomplet s'il manque un prix), points à lever puis à vérifier,
    cinq postes les plus lourds, fichier des contrôles."""
    lignes = resultat["lignes"]
    sans_prix = sum(1 for ligne in lignes if not ligne["pour_memoire"] and ligne["pu_ht"] is None)
    if resultat["total_ht"] is None:
        total = "aucun total (BPU sans quantité)"
    else:
        incomplet = ""
        if sans_prix:
            pluriel = "s" if sans_prix > 1 else ""
            incomplet = f" (incomplet : {sans_prix} poste{pluriel} sans prix)"
        total = f"total {chiffrage.montant_fr(resultat['total_ht'])} € HT{incomplet}"
    estimations = (f", dont estimations de l'assistant "
                   f"{chiffrage.montant_fr(resultat['estimations_ht'])} € HT"
                   if resultat["estimations_ht"] > 0 else "")
    print(f"Lot {resultat['lot']} : {total}, dont provisions "
          f"{chiffrage.montant_fr(resultat['provisions_ht'])} € HT{estimations}.")
    bloquants = [c["message"] for c in resultat["constats"] if c["niveau"] == "bloquant"]
    alertes = [c["message"] for c in resultat["constats"] if c["niveau"] == "alerte"]
    if bloquants:
        print("À lever avant le classeur :")
        for message in bloquants:
            print(f"- {message}")
    else:
        print("Aucun point bloquant.")
    if alertes:
        print("À vérifier :")
        for message in alertes:
            print(f"- {message}")
    lourds = sorted((l for l in lignes if l["montant_ht"] is not None),
                    key=lambda l: -l["montant_ht"])[:5]
    if lourds:
        print("Postes les plus lourds :")
        for ligne in lourds:
            print(f"- {ligne['poste']} {ligne['designation']} : "
                  f"{chiffrage.montant_fr(ligne['montant_ht'])} € HT")
    print(f"Contrôles : {resultat['fichier']}")


def _cmd_chiffrage_classeur(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    resultat = chiffrage.classeur(dossier, args.lot)
    if args.json:
        _sortie_json(resultat)
    elif not resultat["ok"]:
        print(f"Erreur : {resultat['erreur']}", file=sys.stderr)
        for constat in resultat["constats"]:
            print(f"- {constat['message']}", file=sys.stderr)
    else:
        _afficher_classeur(resultat)
    return 0 if resultat["ok"] else 1


def _afficher_classeur(resultat: dict) -> None:
    """Classeur, questions à l'acheteur, total, puis l'ancien classeur conservé."""
    print(f"Classeur : {resultat['classeur']}")
    questions = resultat["questions_acheteur"]
    print(f"Questions à l'acheteur : {resultat['questions']} "
          f"({questions} question{'' if questions == 1 else 's'})")
    if resultat["total_ht"] is None:
        print("Total : aucun total (BPU sans quantité).")
    else:
        print(f"Total : {chiffrage.montant_fr(resultat['total_ht'])} € HT, dont provisions "
              f"{chiffrage.montant_fr(resultat['provisions_ht'])} € HT.")
    if resultat["archive"]:
        print(f"Ancien classeur conservé : {resultat['archive']}")


def _cmd_chiffrage_verifier(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    if args.fichier is None:
        # Argument obligatoire : son refus vient après le dossier de réponse.
        return _signaler_erreur(args, "Arguments de la commande chiffrage invalides. "
                                 "Consultez `remporte chiffrage --help`.")
    resultat = chiffrage.verifier(dossier, args.lot, str(args.fichier), args.correspondance)
    if args.json:
        _sortie_json(resultat)
    else:
        _afficher_verification(resultat)
    return 0 if resultat["ok"] else 1


def _afficher_verification(resultat: dict) -> None:
    """La copie et son nombre de lignes, les deux totaux, puis un tiret par écart
    bloquant puis par alerte, ou rien."""
    n = resultat["lignes_verifiees"]
    par = ("par numéro de poste" if resultat["correspondance_par"] == "numero"
           else "par ligne")
    print(f"Copie vérifiée : {resultat['fichier']} ({n} ligne{'' if n == 1 else 's'}, {par}).")
    if resultat["total_copie_ht"] is None:
        total = "Aucun total vérifié (BPU)."
        if resultat["total_chiffrage_ht"] is not None:
            total += (f" Total du chiffrage : "
                      f"{chiffrage.montant_fr(resultat['total_chiffrage_ht'])} € HT.")
    else:
        total = (f"Total de la copie : {chiffrage.montant_fr(resultat['total_copie_ht'])} € HT ; "
                f"total du chiffrage : "
                f"{chiffrage.montant_fr(resultat['total_chiffrage_ht'])} €.")
    print(total)
    bloquants = [c["message"] for c in resultat["constats"] if c["niveau"] == "bloquant"]
    alertes = [c["message"] for c in resultat["constats"] if c["niveau"] == "alerte"]
    if bloquants:
        print("Écarts bloquants :")
        for message in bloquants:
            print(f"- {message}")
    if alertes:
        print("À vérifier :")
        for message in alertes:
            print(f"- {message}")
    if not bloquants and not alertes:
        print("Aucun écart avec le chiffrage.")


GUIDES_ANNEXES = {
    "livrables": "quel livrable, quelle méthode (à lire en premier)",
    "formats": "limite de pages, fichier imposé, soutenance",
    "cadre-reponse": "répondre dans le cadre de réponse technique de l'acheteur",
    "chiffrage": "remplir un bordereau de prix (BPU, DPGF, DQE)",
    "prix": "importer et retrouver les prix de l'entreprise",
    "visuels": "planning, organigramme, schémas",
    "soutenance": "support préparé sur les fichiers de l'entreprise",
    "excel": "répondre dans un fichier Excel ou Word imposé",
    "candidature": "DC1, DC2, DC4",
    "style": "écrire comme l'entreprise parle de son métier",
    "modeles": "puissance de modèle et sous-agents par tâche",
    "transcription": "lire un PDF scanné à partir des images de ses pages",
}


def _cmd_guide(args) -> int:
    if not args.etape:
        print("Étapes du dossier de réponse :")
        for etape in espace.ETAPES:
            print(f"  remporte guide {etape}")
        print("Selon le dossier :")
        for nom, objet in GUIDES_ANNEXES.items():
            print(f"  remporte guide {nom:<14} {objet}")
        return 0
    if args.etape not in espace.ETAPES and args.etape not in GUIDES_ANNEXES:
        print(f"Erreur : guide inconnu « {args.etape} ».", file=sys.stderr)
        print("Guides : " + ", ".join([*espace.ETAPES, *GUIDES_ANNEXES]), file=sys.stderr)
        return 1
    contenu = _lire_ressource("guides", f"{args.etape}.md")
    if contenu is None:
        print(
            f"Pas encore de guide pour l'étape « {args.etape} » : il sera "
            "livré dans une prochaine version du paquet."
        )
        return 1
    print(contenu.rstrip())
    return 0


def _cmd_espace(args) -> int:
    resultat = travail.creer_espace(Path(args.chemin))
    if args.json:
        _sortie_json(resultat)
        return 0
    print(f"Espace de travail : {resultat['espace']}")
    for relatif in resultat["crees"]:
        print(f"  créé : {relatif}")
    print("Déposez les documents de l'entreprise dans ressources/, complétez "
          "ressources/fiche-entreprise.md, puis : remporte base indexer")
    return 0


def _cmd_fiche(args) -> int:
    fiche = recherche.chemin_fiche()
    if args.creer and not fiche.exists():
        fiche.parent.mkdir(parents=True, exist_ok=True)
        fiche.write_text(_lire_ressource("gabarits", "fiche-entreprise.md"), encoding="utf-8")
        print(f"Fiche créée : {fiche}")
        return 0
    if not fiche.exists():
        print(f"Pas encore de fiche entreprise ({fiche}). Lancez /remporte:init, "
              "ou `remporte fiche --creer`.")
        return 1
    texte = fiche.read_text(encoding="utf-8")
    if args.json:
        _sortie_json({"chemin": str(fiche), "texte": texte})
    else:
        print(f"<!-- {fiche} -->")
        print(texte.rstrip())
    return 0


def _cmd_html(args) -> int:
    source = Path(args.source)
    if not source.is_file():
        print(f"Erreur : fichier introuvable : {source}", file=sys.stderr)
        return 1
    sortie = Path(args.sortie) if args.sortie else source.with_suffix(".html")
    texte = source.read_text(encoding="utf-8", errors="replace")
    sortie.write_text(charte.page_depuis_markdown(texte), encoding="utf-8")
    if args.json:
        _sortie_json({"html": str(sortie)})
    else:
        print(f"html : {sortie}")
    return 0


def _cmd_exporter(args) -> int:
    dossier, code = _dossier_ou_code(args)
    if dossier is None:
        return code
    formats = {f.strip().lower() for f in args.formats.split(",") if f.strip()}
    if "docx" in formats:
        raise espace.Erreur("Le mémoire Word se produit avec votre agent, à partir de "
                            "sections/ (remporte guide export).")
    inconnus = formats - {"html", "analyse", "feuille", "matrice"}
    if inconnus:
        raise espace.Erreur(f"Formats inconnus : {', '.join(sorted(inconnus))} "
                            "(choix : html, analyse, feuille, matrice)")
    if not formats:
        formats = {"html", "analyse", "feuille", "matrice"}
    resultat = export.exporter(dossier, formats)
    message = resultat.pop("message", None)
    if args.json:
        chemins = {cle: str(valeur) if valeur else None for cle, valeur in resultat.items()}
        _sortie_json({"ok": True, **chemins, **({"message": message} if message else {})})
        return 0
    if message:
        print(message)
    for format_, chemin in resultat.items():
        print(f"{format_} : {chemin}" if chemin else f"{format_} : non produit")
    return 0
