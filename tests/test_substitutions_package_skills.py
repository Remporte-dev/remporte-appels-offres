"""Chaque substitution de `scripts/package_skills.py` s'applique à au moins une compétence.

Une substitution qui ne s'applique plus à rien est du code mort : elle laisse croire que
le texte des compétences porte encore la forme qu'elle réécrit. Ce test lit le compte
d'applications tenu par le script pendant un export réel du plugin et nomme celles qui
n'ont rien changé.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]

# Clés d'en-tête propres à Claude Code qu'une compétence peut porter un jour : la
# substitution les retire de l'archive portable, aucune compétence actuelle ne les a.
# `tests/test_portable_skills.py` vérifie qu'elles ne sortent pas dans l'archive.
GARDES_D_ENTETE = frozenset({
    "entete-argument-hint",
    "entete-disable-model-invocation",
    "entete-appel-qualifie",
})


def _charger_script():
    spec = importlib.util.spec_from_file_location(
        "package_skills_sous_test", RACINE / "scripts" / "package_skills.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    return module


@pytest.fixture()
def script():
    return _charger_script()


def test_compte_une_substitution_qui_ne_s_applique_a_rien(script):
    assert script._re("a", r"absent", "x", "texte") == "texte"
    assert script._texte("b", "absent", "x", "texte") == "texte"
    assert script._re("c", r"te", "x", "texte") == "xxx"
    assert script.APPLICATIONS["a"] == 0
    assert script.APPLICATIONS["b"] == 0
    assert script.APPLICATIONS["c"] == 2


def test_toutes_les_substitutions_s_appliquent_a_une_competence(script, tmp_path):
    script.APPLICATIONS.clear()
    script.build_archive("portable", tmp_path / "portable.zip")
    mortes = sorted(nom for nom, nombre in script.APPLICATIONS.items()
                    if nombre == 0 and nom not in GARDES_D_ENTETE)
    assert not mortes, (
        "substitution(s) de scripts/package_skills.py sans effet sur les compétences : "
        + ", ".join(mortes))
    assert GARDES_D_ENTETE <= set(script.APPLICATIONS)
