# Installer Remporte dans son agent

<p align="center">
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/README.md">Accueil</a> ·
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/TOOLS.md">Outils</a> ·
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/README-TECH.md">Fonctionnement technique</a> ·
  <strong>Installation</strong> ·
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/PRIVACY.md">Confidentialité</a> ·
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/CONTRIBUTING.md">Contribuer</a>
</p>

[Installation par votre agent](#installation-par-votre-agent) · [Préparer le poste](#1-préparer-le-poste) · [Claude Code](#2-claude-code) · [Codex](#3-codex) · [Autres agents](#4-les-autres-agents) · [Exemples de demandes](#exemples-de-demandes) · [Mettre à jour](#5-mettre-à-jour) · [Sources des formats](#sources-des-formats)

Toutes les plateformes reçoivent la même méthode. Ce qui change d'un agent à l'autre : le
format d'installation, la façon d'appeler une compétence par son nom, et l'accès aux
fichiers.

Sur toutes les plateformes, vous ne tapez aucune commande Remporte : vous donnez le chemin du
DCE à l'agent et vous lui demandez :

> Aide-moi à répondre à cet appel d'offres.

La compétence `repondre-ao` prend le relais. La liste des compétences et des commandes est dans
[TOOLS.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/TOOLS.md).

| Agent | Ce qui est livré | Vérifié |
|---|---|---|
| [Claude Code (et Cowork)](#2-claude-code) | plugin : douze compétences, quatre sous-agents | à chaque modification, sur macOS, Linux et Windows |
| [Codex](#3-codex) | plugin : douze compétences | à chaque modification, sur macOS, Linux et Windows |
| [ChatGPT Work](#muse-et-chatgpt-work-dans-le-cloud) | plugin Codex ou paquet cloud avec le CLI | non essayé en session réelle |
| [Gemini CLI](#gemini-cli) | extension : douze compétences et `GEMINI.md` | non essayé en session réelle |
| [Hermes Agent, OpenClaw, Pi](#hermes-openclaw-et-pi) | douze compétences autonomes | non essayé en session réelle |
| [Muse](#muse-et-chatgpt-work-dans-le-cloud) | paquet cloud : CLI, compétences, `DEMARRAGE.md` | non essayé en session réelle |
| [Autres agents](#un-autre-agent) | archive portable de compétences | selon l'agent |

Les quatre sous-agents ne sont livrés que dans Claude Code. Ailleurs, l'agent confie ces
étapes à un sous-agent générique quand la plateforme en propose un, ou les fait lui-même
dans le même ordre.

## Installation par votre agent

Cette section s'adresse à l'agent IA à qui l'utilisateur a demandé « Installe Remporte CLI en
suivant ce guide ».

> [!IMPORTANT]
> Demandez l'accord de l'utilisateur avant chaque installation.

1. **Le CLI.** Vérifiez `remporte --version`. S'il manque, lancez
   `uv tool install --upgrade remporte` (ou `pipx install remporte`). Si `uv` manque aussi,
   proposez son installation selon [sa documentation](https://docs.astral.sh/uv/getting-started/installation/).
2. **Le plugin ou les compétences**, selon l'agent que vous êtes :
   - Claude Code : `claude plugin marketplace add Remporte-dev/remporte-appels-offres`, puis
     `claude plugin install remporte@remporte` ;
   - Codex : `codex plugin marketplace add Remporte-dev/remporte-appels-offres`, puis
     `codex plugin add remporte@remporte` ;
   - autre agent : téléchargez son archive et suivez la [section 4](#4-les-autres-agents).
3. **La suite.** Dites à l'utilisateur de rouvrir l'agent pour charger le plugin, puis de
   demander « Mets Remporte en route » : la mise en route crée l'espace de travail, indexe
   les documents de l'entreprise et construit la fiche entreprise.

## 1. Préparer le poste

Installez votre agent et connectez-le à un modèle avec sa procédure officielle : Remporte ne
fournit ni abonnement ni clé. Sans modèle connecté, les compétences sont visibles mais
l'agent ne peut pas travailler.

Installez [uv](https://docs.astral.sh/uv/getting-started/installation/) si nécessaire, puis
le CLI dans le terminal :

```bash
uv tool install --upgrade remporte     # ou : pipx install remporte
remporte --version
```

Python 3.10 ou plus récent ; `uv` l'installe s'il manque.

Le plugin et les compétences n'installent pas le CLI : il doit être présent dans
l'environnement de l'agent.

<details>
<summary>Facultatif : préparez l'espace de travail vous-même</summary>

Sinon, l'agent le propose à la première utilisation.

Dans le terminal :

```bash
remporte espace ~/Remporte
cd ~/Remporte
# déposez vos références, CV, certifications et anciens mémoires dans ressources/
remporte base indexer
```

Ouvrez ensuite votre agent dans `~/Remporte` : les nouveaux DCE y sont rangés dans `DCEs/`
et retrouvent les documents de l'entreprise.

</details>

## 2. Claude Code

Dans une conversation Claude Code :

```text
/plugin marketplace add Remporte-dev/remporte-appels-offres
/plugin install remporte@remporte
```

Demandez « Aide-moi à répondre à cet appel d'offres : /chemin/vers/DCE.zip ». Pour appeler
les compétences par leur nom : `/remporte:repondre-ao`, et `/remporte:init` pour la mise en
route.

## 3. Codex

Dans le terminal :

```bash
codex plugin marketplace add Remporte-dev/remporte-appels-offres
codex plugin add remporte@remporte
```

Ouvrez Codex dans `~/Remporte` et demandez « Aide-moi à répondre à cet appel d'offres :
/chemin/vers/DCE.zip ». Pour appeler les compétences par leur nom, dans la conversation et
non dans le terminal : `$remporte:repondre-ao` et `$remporte:init`.

Dans l'application ChatGPT de bureau, le catalogue `.agents/plugins/marketplace.json` peut
être choisi comme source locale dans l'annuaire des plugins, quand cette option est
proposée.

## 4. Les autres agents

Téléchargez l'archive de votre agent dans la
[dernière release](https://github.com/Remporte-dev/remporte-appels-offres/releases/latest) :

| Agent | Archive |
|---|---|
| Gemini CLI | [`remporte-gemini.zip`](https://github.com/Remporte-dev/remporte-appels-offres/releases/latest/download/remporte-gemini.zip) |
| Hermes | [`remporte-hermes.zip`](https://github.com/Remporte-dev/remporte-appels-offres/releases/latest/download/remporte-hermes.zip) |
| OpenClaw | [`remporte-openclaw.zip`](https://github.com/Remporte-dev/remporte-appels-offres/releases/latest/download/remporte-openclaw.zip) |
| Pi | [`remporte-pi.zip`](https://github.com/Remporte-dev/remporte-appels-offres/releases/latest/download/remporte-pi.zip) |
| Muse | [`remporte-muse.zip`](https://github.com/Remporte-dev/remporte-appels-offres/releases/latest/download/remporte-muse.zip) |
| ChatGPT Work | [`remporte-chatgpt-work.zip`](https://github.com/Remporte-dev/remporte-appels-offres/releases/latest/download/remporte-chatgpt-work.zip) |
| Autre agent | [`remporte-portable.zip`](https://github.com/Remporte-dev/remporte-appels-offres/releases/latest/download/remporte-portable.zip) |

Décompressez-la dans un nouveau dossier. Dans ces archives, chaque compétence porte le
préfixe `remporte-` : la porte d'entrée s'appelle `remporte-repondre-ao`, la mise en route
`remporte-init`.

### Gemini CLI

Le manifeste `gemini-extension.json` est à la racine du dossier décompressé.

Dans le terminal :

```bash
gemini extensions install /chemin/vers/remporte
```

Redémarrez Gemini, vérifiez que l'extension est active, puis demandez « Aide-moi à répondre
à cet appel d'offres : /chemin/vers/DCE.zip ». Si Gemini ne choisit pas la compétence de
lui-même : « Utilise la compétence remporte-repondre-ao avec ce DCE ». Le CLI pose aussi un
`GEMINI.md` dans l'espace et dans chaque dossier de réponse.

L'installation depuis l'adresse Git du dépôt n'est pas proposée : le manifeste Gemini n'est
que dans l'archive.

### Hermes, OpenClaw et Pi

Dans le terminal, depuis le dossier `remporte/` de l'archive, affichez d'abord ce qui sera
installé :

```bash
python3 install_skills.py --source ./skills --destination ~/.hermes/skills
# OpenClaw : --destination ~/.openclaw/skills
# Pi : --destination ~/.pi/agent/skills
```

Ajoutez `--apply` pour installer. Le script refuse d'écraser une compétence déjà présente et
ne modifie pas les réglages de l'agent. Rechargez les compétences ou ouvrez une nouvelle
session, puis vérifiez : `hermes skills list --source local`, `openclaw skills list` (ou
`openclaw skills check`), ou le catalogue de compétences de Pi.

| Agent | Porte d'entrée | Mise en route |
|---|---|---|
| Hermes | `/remporte-repondre-ao` | `/remporte-init` |
| OpenClaw | demande naturelle, ou la compétence `remporte-repondre-ao` par son nom | `remporte-init` |
| Pi | `/skill:remporte-repondre-ao` | `/skill:remporte-init` |

Avec OpenClaw, ouvrez l'espace qui contient à la fois `ressources/` et `DCEs/` : depuis un
seul dossier de réponse, l'accès aux documents de l'entreprise peut être bloqué.

Dans le terminal :

```bash
openclaw agent exec --cwd "$HOME/Remporte" \
  "Utilise remporte-repondre-ao : aide-moi à répondre à cet appel d'offres, /chemin/vers/DCE.zip"
```

Avec Pi, les compétences se chargent aussi sans installation : `pi --skill /chemin/vers/remporte/skills`.

### Muse et ChatGPT Work dans le cloud

Le paquet cloud contient le CLI de la même version, les compétences et `DEMARRAGE.md`.
Transférez-le dans l'environnement de l'agent, puis demandez-lui dans la conversation :

> Décompresse le paquet Remporte dans un nouveau dossier et lis son fichier DEMARRAGE.md.
> Vérifie les accès aux commandes et aux fichiers avant de commencer. Accompagne-moi pour la
> mise en route, puis pour répondre à mon DCE.

L'agent vérifie la présence du CLI et propose d'installer le fichier `.whl` fourni, qui peut
télécharger ses dépendances Python.

> [!IMPORTANT]
> Les documents de l'entreprise et le DCE doivent être déposés dans ce même environnement :
> un chemin de votre ordinateur ne lui donne pas accès au fichier. Une conversation ChatGPT
> sans accès aux commandes ne peut pas faire ce parcours.

### Un autre agent

Tout agent qui sait lancer une commande et lire un fichier `AGENTS.md` peut s'en servir :
installez le CLI, créez l'espace (`remporte espace`), puis `remporte init <DCE>`. Chaque
dossier contient un `AGENTS.md` (et un `CLAUDE.md` et un `GEMINI.md`) qui donne la marche à
suivre à l'agent. L'archive portable fournit en plus les compétences au format Agent Skills.

## Exemples de demandes

Une fois le plugin installé, parlez à votre agent en français :

- « Mets Remporte en route »
- « Aide-moi à répondre à cet appel d'offres : ~/Téléchargements/DCE-voirie.zip »
- « Je prends le lot 3 » ou « Reprends le dossier voirie »
- « Vérifie que chaque exigence du cadre de réponse est traitée dans le mémoire »
- « Remplis le DC1 et le DC2 pour ce marché »

## 5. Mettre à jour

Les commandes de mise à jour se lancent dans le terminal. Quand le plugin est plus récent que l'outil, votre agent vous propose lui-même la mise à jour de l'outil avant de continuer.

### Le CLI

```bash
uv tool install --upgrade remporte
```

### Claude Code

```bash
claude plugin marketplace update remporte
claude plugin update remporte@remporte --scope user
```

Si le plugin a été installé pour un projet seulement, lancez la mise à jour depuis ce projet
avec le périmètre `project` ou `local`.

### Codex

```bash
codex plugin marketplace upgrade remporte
codex plugin remove remporte@remporte
codex plugin add remporte@remporte
```

### Compétences autonomes

Sauvegardez puis retirez les anciens dossiers `remporte-*` avant
d'installer la nouvelle archive, le script refusant de les écraser. Le dossier
`remporte-nouvel-ao`, s'il est encore présent, est à retirer : `remporte-repondre-ao` le
remplace.

Rouvrez l'agent après la mise à jour. Vos dossiers d'entreprise et de réponse restent dans
votre espace de travail.

## Sources des formats

[Gemini extensions](https://geminicli.com/docs/extensions/reference/),
[contexte Gemini](https://geminicli.com/docs/cli/gemini-md/),
[Hermes Skills](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills/),
[OpenClaw Skills](https://docs.openclaw.ai/tools/skills),
[Muse](https://muse.ai/platform/docs),
[Pi Skills](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/skills.md).

La construction des archives est décrite dans [README-TECH.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/README-TECH.md#plugin-et-archives).
