"""Chaque skill impose la version minimale du CLI : celle du plugin.

La version `V` se lit dans `plugin/plugin.json` : jamais en dur ici. Les phrases attendues
sont recopiées de la spécification, `V` remplacé par cette version. Chaque skill est un cas
paramétré ; les conditions 1 et 2 passent par la même fonction de contrôle, `exiger_phrase`,
que le sabotage appelle avec une autre version.
"""

import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
PLUGIN = RACINE / "plugin"
SKILLS = PLUGIN / "skills"
MANIFESTE = PLUGIN / "plugin.json"
GUIDE_INSTALLATION = RACINE / "docs" / "integrations.md"
SCRIPT = RACINE / "scripts" / "package_skills.py"

# Les phrases de la spécification, `V` remplacé par la version du manifeste.
PHRASE_SKILL = (
    "Avant la première commande, lance `remporte --version` : il faut Remporte CLI {V} ou plus "
    "récent. S'il manque, propose la mise en route de Remporte et attends la fin de "
    "l'installation. S'il est plus ancien, propose `uv tool install --upgrade remporte`, "
    "attends l'accord de l'utilisateur, puis reprends."
)
PHRASE_INIT = (
    "Lance `remporte --version`. Il faut Remporte CLI {V} ou plus récent. Si la commande répond "
    "avec cette version ou une plus récente, passe à l'étape 2. Si elle est plus ancienne, "
    "propose `uv tool install --upgrade remporte`, attends l'accord de l'utilisateur, puis passe "
    "à l'étape 2."
)
PHRASE_GUIDE = (
    "Quand le plugin est plus récent que l'outil, votre agent vous propose lui-même la mise à "
    "jour de l'outil avant de continuer."
)
SECTION_GUIDE = "## 5. Mettre à jour"
ANCRE_GUIDE = "Les commandes de mise à jour se lancent dans le terminal."

# Une version citée sous la forme « Remporte CLI x.y.z ou plus récent ».
VERSION_CITEE = re.compile(r"Remporte CLI (\d+\.\d+\.\d+) ou plus récent")

SKILLS_TOUTES = sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md"))
SKILLS_HORS_INIT = [nom for nom in SKILLS_TOUTES if nom != "init"]


# ---------------------------------------------------------------------------
# Fonctions de contrôle : c'est elles que les tests et le sabotage appellent.
# ---------------------------------------------------------------------------

def version_du_plugin() -> str:
    manifeste = json.loads(MANIFESTE.read_text(encoding="utf-8"))
    return manifeste["version"]


def phrase_attendue(nom: str, version: str) -> str:
    """La phrase que `nom` doit porter : celle de l'étape 1 pour `init`, la phrase commune
    pour toute autre skill."""
    modele = PHRASE_INIT if nom == "init" else PHRASE_SKILL
    return modele.format(V=version)


def exiger_phrase(texte: str, nom: str, version: str) -> None:
    """Conditions 1 et 2 : `texte` porte la phrase attendue exactement une fois, avec
    `version`, sur une seule ligne. Lève AssertionError sinon."""
    fois = texte.count(phrase_attendue(nom, version))
    assert fois == 1, (
        f"{nom} : « Remporte CLI {version} ou plus récent » figure {fois} fois "
        f"(il la faut exactement 1 fois, sur une seule ligne)"
    )


def versions_citees(texte: str) -> list[str]:
    """Condition 3 : les versions citées sous « Remporte CLI x.y.z ou plus récent »."""
    return VERSION_CITEE.findall(texte)


def lire_skill(nom: str) -> str:
    return (SKILLS / nom / "SKILL.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Garde-fou : les cas paramétrés ne sont pas vides.
# ---------------------------------------------------------------------------

def test_le_plugin_comporte_une_skill_init_et_au_moins_une_autre():
    assert "init" in SKILLS_TOUTES
    assert SKILLS_HORS_INIT


# ---------------------------------------------------------------------------
# Condition 1 : chaque skill sauf init porte la phrase, exactement une fois.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("nom", SKILLS_HORS_INIT)
def test_skill_exige_la_version_du_plugin_exactement_une_fois(nom):
    exiger_phrase(lire_skill(nom), nom, version_du_plugin())


# ---------------------------------------------------------------------------
# Condition 2 : init, étape 1.
# ---------------------------------------------------------------------------

def test_init_exige_la_version_du_plugin_a_l_etape_1():
    exiger_phrase(lire_skill("init"), "init", version_du_plugin())


# ---------------------------------------------------------------------------
# Condition 3 : aucune skill ne cite une autre version.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("nom", SKILLS_TOUTES)
def test_skill_ne_cite_aucune_autre_version_que_celle_du_plugin(nom):
    assert set(versions_citees(lire_skill(nom))) - {version_du_plugin()} == set()


# ---------------------------------------------------------------------------
# Condition 4 : les skills autonomes empaquetées gardent la phrase.
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def archive_portable(tmp_path_factory):
    """L'archive portable des skills autonomes, construite une fois pour le module."""
    sortie = tmp_path_factory.mktemp("skills-autonomes") / "portable.zip"
    subprocess.run(
        [sys.executable, str(SCRIPT), "--platform", "portable", "--output", str(sortie)],
        cwd=RACINE, capture_output=True, text=True, check=True,
    )
    with zipfile.ZipFile(sortie) as archive:
        yield archive


@pytest.mark.parametrize("nom", SKILLS_TOUTES)
def test_skill_autonome_empaquetee_garde_la_phrase(nom, archive_portable):
    chemin = f"remporte/skills/remporte-{nom}/SKILL.md"
    exiger_phrase(archive_portable.read(chemin).decode("utf-8"), nom, version_du_plugin())


# ---------------------------------------------------------------------------
# Condition 5 : le guide d'installation.
# ---------------------------------------------------------------------------

def test_guide_d_installation_annonce_la_mise_a_jour_de_l_outil_par_l_agent():
    texte = GUIDE_INSTALLATION.read_text(encoding="utf-8")
    assert SECTION_GUIDE in texte
    section = texte.split(SECTION_GUIDE, 1)[1].split("\n## ", 1)[0]
    assert ANCRE_GUIDE in section
    apres_ancre = section.split(ANCRE_GUIDE, 1)[1]
    jusqu_au_titre_suivant = re.split(r"(?m)^#{1,6} ", apres_ancre, maxsplit=1)[0]
    assert PHRASE_GUIDE in jusqu_au_titre_suivant


# ---------------------------------------------------------------------------
# Preuve que le contrôle détecte le sabotage de la spécification : le manifeste
# annonce une autre version, les skills n'ont pas changé. Rien n'est modifié dans
# le dépôt : le contrôle est appelé avec une autre version.
# ---------------------------------------------------------------------------

def version_suivante(version: str) -> str:
    """Une autre version que `version`, de la même forme x.y.z."""
    majeur, mineur, correctif = (int(n) for n in version.split("."))
    return f"{majeur}.{mineur}.{correctif + 1}"


# Skill fictive sous laquelle le sabotage et le doublon passent par le contrôle : toute
# skill sauf init a la même phrase.
SKILL_EXEMPLE = "exemple"


def skill_conforme(version: str) -> str:
    """Une skill qui respecte la condition 1 pour `version` : la phrase exacte, une fois,
    sur une seule ligne, avant la ligne « Exécute les commandes… »."""
    return (
        "---\nname: exemple\ndescription: Exemple.\n---\n\n"
        "# Exemple\n\n"
        f"{phrase_attendue(SKILL_EXEMPLE, version)}\n\n"
        "Exécute les commandes depuis le dossier de réponse (celui qui contient `.remporte/`).\n"
    )


def test_sabotage_manifeste_augmente_sans_toucher_aux_skills_fait_echouer_le_controle():
    version = version_du_plugin()
    autre = version_suivante(version)
    texte = skill_conforme(version)

    # Les skills à jour de leur manifeste passent.
    exiger_phrase(texte, SKILL_EXEMPLE, version)

    # Le manifeste annonce une version plus récente, les skills n'ont pas changé.
    avec_autre = rf"{SKILL_EXEMPLE} : « Remporte CLI {re.escape(autre)} ou plus récent » figure 0 fois"
    with pytest.raises(AssertionError, match=avec_autre):
        exiger_phrase(texte, SKILL_EXEMPLE, autre)


def test_une_skill_qui_porte_la_phrase_deux_fois_est_refusee():
    version = version_du_plugin()
    phrase = phrase_attendue(SKILL_EXEMPLE, version)
    doublee = skill_conforme(version).replace(phrase, f"{phrase}\n{phrase}")
    with pytest.raises(AssertionError, match=rf"{SKILL_EXEMPLE} : .* figure 2 fois"):
        exiger_phrase(doublee, SKILL_EXEMPLE, version)
