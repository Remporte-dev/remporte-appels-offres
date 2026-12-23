"""Le CLI ne fait aucun appel réseau : aucun module de `src/remporte/` n'importe de
bibliothèque réseau (règle de CONTRIBUTING.md, « Périmètre de l'outil »).

Ce que ce test voit : les `import` et `from … import` écrits dans le code, y compris
ceux placés dans une fonction. Il lit l'arbre syntaxique, rien n'est exécuté.

Ce qu'il ne voit PAS, et qu'il ne faut donc pas lire comme une garantie complète :
- un import fait à la volée (`__import__("socket")`, `importlib.import_module(nom)`) ;
- un programme lancé par `subprocess` (par exemple `curl`) ;
- ce que fait une dépendance installée.
`subprocess` (conversion.py) et `webbrowser` (lots.py, page locale en `file://`) restent
volontairement hors de la liste : ils ne sont pas des bibliothèques réseau en eux-mêmes.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SOURCES = Path(__file__).resolve().parent.parent / "src" / "remporte"

# Modules dont l'import est refusé, avec leurs sous-modules (`http` couvre `http.client`).
# `urllib.parse` reste permis : c'est du découpage de chaînes, pas du réseau.
MODULES_RESEAU = frozenset(
    {
        "socket",
        "ssl",
        "http",
        "urllib.request",
        "urllib3",
        "ftplib",
        "smtplib",
        "poplib",
        "imaplib",
        "nntplib",
        "telnetlib",
        "xmlrpc",
        "requests",
        "httpx",
        "aiohttp",
        "websockets",
        "websocket",
        "paramiko",
    }
)


def _est_reseau(nom: str) -> bool:
    return any(nom == m or nom.startswith(m + ".") for m in MODULES_RESEAU)


def modules_reseau_importes(source: str) -> list[str]:
    """Noms de modules réseau importés par un code source, dans l'ordre du fichier."""
    trouves: list[str] = []
    for noeud in ast.walk(ast.parse(source)):
        if isinstance(noeud, ast.Import):
            noms = [alias.name for alias in noeud.names]
        elif isinstance(noeud, ast.ImportFrom) and noeud.level == 0 and noeud.module:
            # `from urllib import request` importe `urllib.request` : on teste chaque nom.
            noms = [noeud.module] + [f"{noeud.module}.{alias.name}" for alias in noeud.names]
        else:
            continue
        trouves.extend(n for n in noms if _est_reseau(n))
    return trouves


@pytest.mark.parametrize(
    "source",
    [
        "import socket",
        "import ssl",
        "import http.client",
        "from http import server",
        "import urllib.request",
        "from urllib.request import urlopen",
        "from urllib import request",
        "import requests",
        "import httpx as h",
        "from smtplib import SMTP",
        "def f():\n    import socket\n",
    ],
)
def test_detecte_un_import_reseau(source):
    assert modules_reseau_importes(source)


@pytest.mark.parametrize(
    "source",
    [
        "import json",
        "from urllib.parse import urlsplit",
        "from urllib import parse",
        "import subprocess",
        "import webbrowser",
        "from . import socket_utils",
        "x = 'import socket'",
    ],
)
def test_laisse_passer_le_reste(source):
    assert modules_reseau_importes(source) == []


def test_aucun_module_du_cli_n_importe_de_bibliotheque_reseau():
    fichiers = sorted(SOURCES.rglob("*.py"))
    assert fichiers, f"aucun fichier Python sous {SOURCES}"
    fautifs = {
        fichier.relative_to(SOURCES).as_posix(): trouves
        for fichier in fichiers
        if (trouves := modules_reseau_importes(fichier.read_text(encoding="utf-8")))
    }
    assert not fautifs, f"import réseau dans le CLI : {fautifs}"
