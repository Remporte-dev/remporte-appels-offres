# Remporte CLI : répondre aux appels d'offres publics avec votre agent IA

<p align="center"><img src="https://raw.githubusercontent.com/Remporte-dev/remporte-appels-offres/main/docs/remporte-cli.png" alt="Remporte CLI : le CLI appels d'offres pour votre agent IA, du DCE au mémoire technique, avec Claude Code, Codex ou Gemini CLI" width="100%"></p>

[![Tests](https://github.com/Remporte-dev/remporte-appels-offres/actions/workflows/tests.yml/badge.svg)](https://github.com/Remporte-dev/remporte-appels-offres/actions/workflows/tests.yml)
[![PyPI](https://img.shields.io/pypi/v/remporte?color=1d2b50)](https://pypi.org/project/remporte/)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-1d2b50)](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-1d2b50)](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/pyproject.toml)

Remporte CLI aide votre agent IA (Claude Code, Codex, Gemini CLI, Pi…) à préparer la réponse
à un marché public français : lecture du DCE, choix des lots, analyse, go/no-go, chiffrage,
mémoire technique, relectures, contrôle de cohérence, formulaires DC1, DC2 et DC4. Gratuit,
open source, sans compte.

Vous donnez le DCE à votre agent et vous lui demandez, en français : « Aide-moi à répondre à
cet appel d'offres ». Vous n'avez aucune commande à taper. L'agent lit toutes les pièces,
suit une méthode écrite par des gens qui répondent à des appels d'offres, vous fait décider
aux moments qui comptent et produit un dossier que vous relisez avant de le remettre.

Un outil de [Remporte](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=readme&utm_content=entete),
le logiciel de réponse aux appels d'offres.

---

## Le parcours

```mermaid
flowchart LR
    DCE[DCE.zip] --> P[pièces et index] --> T[tri des lots]
    T --> C{vous choisissez<br/>les lots}
    C --> A[analyse de chaque lot<br/>et questions à l'acheteur]
    A --> G{go / no-go}
    G -->|go| CH[chiffrage<br/>avec vos prix]
    CH --> M{mémoire ?}
    M -->|oui| PL[plan] --> R[rédaction] --> RL[relecture]
    M -->|non| AP[autres pièces]
    RL --> AP
    AP --> CO[contrôle de cohérence] --> E[remise]
    B[(vos documents<br/>ressources/)] -.-> R
```

L'agent lit tout le DCE avant de vous poser la moindre question. Il vous présente ensuite
l'acheteur, l'objet, les lots avec son avis sur chacun et la date limite de remise, et vous
propose une date interne trois jours ouvrés avant.

| Étape | Ce que fait l'agent | Ce que vous obtenez |
|---|---|---|
| Pièces | Inventorie les pièces (RC, CCAP, CCTP, CRT, AE, BPU, DPGF…), signale celles qu'il ne peut pas lire et les formats imposés | `01-pieces.md` |
| Index et tri des lots | Résume chaque pièce, la range dans son lot ou dans les pièces communes, donne un avis sur chaque lot au regard de votre métier | `00-index.md`, `memoire/lots.json` |
| Choix des lots | Vous présente le marché et enregistre les lots que vous retenez, même quand il n'y en a qu'un | `memoire/rapport-lots.html` |
| Analyse par lot | Relève les critères pondérés, les pièces à remettre, les incohérences entre pièces et les questions à poser à l'acheteur, chaque point avec sa source dans le DCE | `analyse/lot-<id>.md` et `.json` |
| Go/no-go | Prépare la décision de répondre et la liste de ce qu'il faut réunir | `03-go-no-go.md` |
| Chiffrage | Remplit le bordereau de l'acheteur (BPU, DPGF, DQE) avec vos prix, sans toucher à sa trame ni à ses formules, puis contrôle les totaux | `reponse/` |
| Plan | Cale la trame du mémoire sur le cadre de réponse imposé, ou à défaut sur les critères du RC | `04-plan.md` |
| Rédaction | Écrit le mémoire section par section, avec les preuves tirées de vos documents | `sections/` |
| Relectures | Fait relire chaque étape par un agent qui ne l'a pas produite, puis le mémoire avec la grille de notation de l'acheteur | `relectures/`, `05-relecture.md` |
| Cohérence | Recoupe montants, délais, effectifs, sous-traitants et engagements d'une pièce à l'autre | `06-coherence.md` |
| Candidature et remise | Remplit DC1, DC2 et DC4 sur les formulaires officiels, prépare les fichiers imposés, liste ce que vous devez encore fournir ou signer | `candidature/valeurs.json`, `reponse/`, `export/` |

Le chiffrage peut passer avant le go/no-go si vous voulez le prix d'abord. Tant qu'une
relecture signale un point bloquant, rien ne part chez l'acheteur.

## Ce qui reste votre décision

Les lots, le go/no-go, les prix, le choix de faire un mémoire et son plan. L'agent
recommande, vous décidez. Il ne fixe aucun prix : il reporte les vôtres et contrôle les
totaux.

Le mémoire n'est pas obligatoire. Une fois le prix arrêté, l'agent vous rappelle ce que le
règlement de la consultation en dit et vous laisse trancher.

## Ce que vous recevez à la fin

- **`reponse/`** : tout ce qui part chez l'acheteur. Mémoire, bordereau de prix, acte
  d'engagement, fichiers imposés, DC1, DC2, DC4. Pour un marché alloti, un dossier par lot
  retenu : `reponse/Lot <id> - <intitulé>/`.
- **`export/`** : vos documents de travail. `analyse.html` (analyse et go/no-go, lisibles par
  un dirigeant), `feuille-de-route.html` (avancement, sections, trous à combler),
  `dossier.html` et `matrice-conformite.xlsx` (chaque exigence et la section qui la traite).

Le mémoire Word est produit par votre agent, avec ses propres outils, dans le modèle de
votre entreprise si vous lui en donnez un.

## Les cas particuliers

- **Cadre de réponse imposé (CRT)** : le mémoire reprend sa structure à l'identique. Quand
  les exigences sont numérotées, l'outil liste celles qu'aucune section ne traite encore. Un
  mémoire qui oublie une exigence perd des points sans que personne ne le remarque.
- **Fichier Excel ou Word imposé** : l'agent répond dans le fichier de l'acheteur, sans
  changer sa structure ni ses formules.
- **Anciens formats `.doc` et `.xls`** : lus comme les autres. Quand il faut les remplir,
  l'outil en fait une copie modifiable au format récent dans le dossier de remise.
- **Limite de pages** : repérée dans le DCE et rappelée à la rédaction.
- **Soutenance orale** : déroulé calé sur les critères, support dans le modèle de
  l'entreprise, questions probables de l'acheteur.
- **Visuels** : planning, organigramme, schéma de méthode, à insérer dans le mémoire.
- **Marchés privés** : analyse, plan, rédaction et relecture fonctionnent. Les DC1, DC2 et
  DC4 ne concernent que la commande publique.

## Vos documents d'entreprise

```
Remporte/
  ressources/                vos références, CV, certifications, anciens mémoires
                             et fiche-entreprise.md
  DCEs/
    2026-05-mairie-voirie/   un dossier par appel d'offres
      dce/                   les pièces du DCE
      analyse/               une analyse par lot retenu
      reponse/               les pièces à remettre
```

À la première utilisation, l'agent prépare cet espace, indexe vos documents et construit la
fiche entreprise que liront tous les agents. Chaque nouveau DCE retrouve ainsi vos preuves
sans que vous ayez à les redonner.

## Démarrer

```bash
uv tool install --upgrade remporte     # ou : pipx install remporte
```

**Claude Code**, dans une conversation :

```
/plugin marketplace add Remporte-dev/remporte-appels-offres
/plugin install remporte@remporte
```

**Codex**, dans le terminal :

```bash
codex plugin marketplace add Remporte-dev/remporte-appels-offres
codex plugin add remporte@remporte
```

Puis demandez à votre agent :

- « Aide-moi à répondre à cet appel d'offres : ~/Téléchargements/DCE-voirie.zip »
- « Je prends le lot 3 » ou « Reprends le dossier voirie »
- « Vérifie que chaque exigence du cadre de réponse est traitée dans le mémoire »
- « Remplis le DC1 et le DC2 pour ce marché »

Gemini CLI, Hermes, OpenClaw, Pi, Muse, ChatGPT Work et tout agent qui sait lancer une
commande : [guide d'installation par agent](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/integrations.md).

Python 3.10 ou plus récent ; `uv` l'installe s'il manque. Votre agent doit avoir son propre
abonnement ou sa clé : Remporte CLI n'en fournit pas.

## Limites

- Les PDF scannés, sans texte, ne sont pas lus : l'inventaire les signale.
- La recherche d'appels d'offres n'est pas couverte : l'outil part du DCE que vous avez déjà.
- Claude Code et Codex sont vérifiés à chaque modification sur macOS, Linux et Windows. Les
  autres agents reçoivent la même méthode mais n'ont pas tous été essayés en session réelle.

## Confidentialité

L'outil travaille sur les fichiers de l'environnement où vous le lancez, sur votre poste ou
dans le cloud. Il ne fait aucun appel réseau et n'envoie rien à Remporte. Les documents que
lit votre agent sont traités par son fournisseur de modèle, selon ses conditions.
Détails : [données et confidentialité](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/PRIVACY.md).

## Remporte, le logiciel

Remporte CLI est gratuit et le reste. Pour les équipes qui répondent souvent, Remporte, le
logiciel en ligne, ajoute ce que ce dépôt ne contient pas : contrôle de conformité des
chiffrages, base de prix sourcée, documents au format de votre entreprise, base de
connaissances partagée par l'équipe. Présentation :
[remporte.fr/outils/agent-ia](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=readme&utm_content=logiciel#aller-plus-loin).

## Documentation

| Document | Pour qui | Contenu |
|---|---|---|
| [TOOLS.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/TOOLS.md) | celui qui veut savoir ce que l'agent a sous la main | compétences, sous-agents, commandes du CLI, guides de méthode |
| [README-TECH.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/README-TECH.md) | celui qui installe, audite ou modifie l'outil | fonctionnement interne, fichiers écrits, sécurité, dépendances embarquées, publication |
| [docs/integrations.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/integrations.md) | celui qui installe | installation et mise à jour, agent par agent |
| [PRIVACY.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/PRIVACY.md) | votre DSI, votre direction | ce que deviennent vos données |
| [CONTRIBUTING.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/CONTRIBUTING.md) | celui qui veut contribuer | contributeurs et règles de contribution |

## In English

**Remporte CLI** is an open-source command-line tool and agent plugin that helps an AI agent
(Claude Code, Codex, Gemini CLI, Pi) answer **French public procurement tenders** (*appels
d'offres*, *marchés publics*). You hand the tender documents (DCE) to your agent and ask in
plain French; there is no command to type. The agent reads the DCE, sorts it by lot, lets you
choose the lots, extracts weighted award criteria, requirements and questions for the buyer,
fills the price schedule with your prices, drafts the technical proposal (*mémoire
technique*) from your company documents, checks coverage of every numbered requirement, fills
the official DC1, DC2 and DC4 forms and cross-checks the whole bid for inconsistencies. The
CLI needs no account and makes no network calls. The method and outputs are in French.
Technical overview: [README-TECH.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/README-TECH.md).

## Licence

[MIT](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/LICENSE). © Flowt (Remporte).
