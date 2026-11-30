# Données et confidentialité

<p align="center">
  <a href="README.md">Accueil</a> ·
  <a href="TOOLS.md">Outils</a> ·
  <a href="README-TECH.md">Fonctionnement technique</a> ·
  <a href="docs/integrations.md">Installation</a> ·
  <strong>Confidentialité</strong> ·
  <a href="CONTRIBUTING.md">Contribuer</a>
</p>

Ce document décrit ce que deviennent vos données quand vous utilisez le CLI `remporte` et ses
extensions publiées dans ce dépôt : plugin Claude Code, plugin Codex, extension Gemini CLI,
compétences pour Hermes, OpenClaw et Pi, paquets Muse et ChatGPT Work, archive portable. Il
vaut pour le paquet PyPI `remporte`.

## En bref

> [!NOTE]
> - **Le plugin et le CLI ne font aucun appel réseau.** Aucune télémétrie, aucune mesure
>   d'utilisation, aucun compte, aucune clé.
> - **Ils mettent des outils à la disposition de votre agent IA** : des commandes et des
>   instructions qui s'exécutent dans l'environnement où vous les lancez.
> - **Le traitement de vos documents par l'IA est fait par votre agent**, selon votre contrat
>   avec son éditeur. Remporte ne reçoit rien.

## Votre agent IA

Les documents que votre agent lit sont traités par le modèle qu'il utilise (Claude, GPT,
Gemini ou un autre), dans les conditions de son éditeur et de votre abonnement. Remporte ne
reçoit pas ces échanges et n'y a pas accès. Pour savoir où vont ces données, combien de temps
elles sont conservées et si elles servent à entraîner des modèles, reportez-vous aux
conditions de votre fournisseur.

## Ce qui sort de votre environnement

- **Du fait du plugin ou du CLI : rien.**
- **À l'installation**, votre agent ou vous téléchargez le CLI depuis PyPI
  (`uv tool install remporte`) et le plugin depuis GitHub. Ces téléchargements suivent les
  conditions de PyPI et de GitHub.

## Ce que fait l'outil

### Fichiers lus

- Il lit les fichiers que vous lui indiquez : les pièces du DCE et les documents de votre
  entreprise.

### Fichiers écrits

- Il écrit ses résultats dans l'espace de travail que vous avez choisi : `ressources/` pour
  la fiche entreprise et les documents de l'entreprise, `DCEs/` pour un dossier par
  consultation (analyse, plan, sections du mémoire, pages HTML, matrice de conformité).
- Pour un PDF scanné, il rend les pages en images dans ce même espace, que votre agent lit
  pour en écrire le texte.
- Il construit un index de recherche de ces documents, dans `ressources/.index/` de l'espace
  de travail, ou dans `~/.remporte/base/` hors d'un espace.

### Opérations sur votre poste

- `remporte convertir` lance LibreOffice, s'il est installé, sur le fichier à convertir,
  dans le même environnement. `remporte lots rapport --ouvrir` ouvre la page du rapport dans
  votre navigateur.
- À l'installation des compétences portables, le script `install_skills.py` les copie dans
  le dossier de l'agent que vous lui indiquez, et seulement avec l'option `--apply`.
- Il ne lit rien et n'écrit rien ailleurs.

Le plugin ne contient ni hook, ni serveur MCP, ni programme qui se lance tout seul : il ne
fait rien tant que votre agent n'appelle pas une de ses commandes.

## Remporte, le logiciel

Remporte, le logiciel en ligne, est un produit distinct de ce dépôt. Les données qu'une
entreprise y dépose relèvent de son contrat et de la
[politique de confidentialité de Remporte](https://remporte.fr/politique-confidentialite/).
Rien dans ce dépôt ne s'y connecte.

## Contact

- Questions sur vos données, signalement d'un problème de sécurité : contact@remporte.fr
- Bugs et aide à l'utilisation :
  [issues GitHub](https://github.com/Remporte-dev/remporte-appels-offres/issues)

Éditeur : Flowt (Remporte).

---

## English summary

- **The plugin and the `remporte` CLI make no network calls**: no telemetry, no usage
  analytics, no account, no key.
- They provide tools to your AI agent: commands and instructions that run where you launch
  them. They read the files you point them to and write only to your chosen workspace
  (`ressources/`, `DCEs/`, a local search index in `ressources/.index/` or `~/.remporte/base/`).
- `remporte convertir` runs LibreOffice locally if it is installed; `remporte lots rapport
  --ouvrir` opens a local page in your browser.
- No hooks, no MCP server, nothing runs on its own.
- Installation downloads the CLI from PyPI and the plugin from GitHub.
- Your documents are processed by your own AI agent under its provider's terms; Remporte has
  no access to those exchanges.
- The Remporte online application is a separate product, governed by its own privacy policy:
  https://remporte.fr/politique-confidentialite/. Nothing in this repository connects to it.
- Contact: contact@remporte.fr (data and security), GitHub issues (support).
