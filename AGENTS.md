# Consignes pour les agents qui modifient ce dépôt

<p align="center">
  <a href="README.md">Accueil</a> ·
  <a href="TOOLS.md">Outils</a> ·
  <a href="README-TECH.md">Fonctionnement technique</a> ·
  <a href="docs/integrations.md">Installation</a> ·
  <a href="PRIVACY.md">Confidentialité</a> ·
  <a href="CONTRIBUTING.md">Contribuer</a>
</p>

[Chaque information a une seule maison](#1-chaque-information-a-une-seule-maison) · [Vérifier avant d'écrire](#2-vérifier-avant-décrire) · [Mettre la doc à jour](#3-mettre-la-doc-à-jour-dans-la-même-pull-request) · [Traductions](#4-traductions) · [Versions et liens](#5-versions-et-liens) · [Offre commerciale](#6-offre-commerciale) · [Registre](#7-registre) · [Contraintes vérifiées](#8-contraintes-vérifiées-par-les-tests) · [Avant de rendre](#9-avant-de-rendre)

Ce fichier s'adresse aux agents IA (Codex, Claude Code, Gemini CLI…) et aux contributeurs
qui modifient le code ou la documentation de Remporte CLI. Il porte les règles de
documentation du dépôt. Les règles de contribution (périmètre de l'outil, code, tests,
dépendances, données) sont dans [CONTRIBUTING.md](CONTRIBUTING.md), le fonctionnement interne
dans [README-TECH.md](README-TECH.md).

À ne pas confondre : les `AGENTS.md`, `CLAUDE.md` et `GEMINI.md` que le CLI pose dans un
espace de travail ou un dossier de réponse viennent de `src/remporte/gabarits/`. Ils guident
l'agent de l'utilisateur pendant une réponse à appel d'offres, pas le développement du dépôt.

## 1. Chaque information a une seule maison

| Document | Lecteur | Contient | Ne contient pas |
|---|---|---|---|
| `README.md` | l'utilisateur, responsable AO ou dirigeant | le fonctionnel : à quoi sert l'outil, installation en une demande, ce qui se passe à l'installation et à la mise en route, avis de confidentialité, parcours, décisions de l'utilisateur, livrables, cas particuliers, limites | commandes d'installation (guide d'installation), commandes détaillées, fonctionnement interne, dépendances, offre commerciale |
| `REMPORTE.md` | équipes qui répondent souvent | Remporte, le logiciel : ce qu'il ajoute au CLI, comparatif, essai | |
| `TOOLS.md` | qui veut savoir ce que l'agent a sous la main | compétences, sous-agents, commandes et options, guides de méthode | installation, fonctionnement interne |
| `README-TECH.md` | qui installe, audite ou modifie | fonctionnement interne, fichiers écrits, sécurité, dépendances et licences, archives, tests, publication | parcours utilisateur |
| `docs/integrations.md` | qui installe, et l'agent à qui on demande d'installer | installation par l'agent, installation à la main agent par agent, exemples de demandes, mise à jour | construction des archives |
| `docs/translations/` | lecteur non francophone | le README traduit : `english.md`, `spanish.md` | contenu absent du README français |
| `PRIVACY.md` | DSI, direction | ce que deviennent les données | |
| `CONTRIBUTING.md` | contributeur | contributeurs, règles de contribution | règles de documentation (ici) |
| `plugin/README.md` | catalogue de plugins | résumé du plugin, dépendance au CLI | le reste : il renvoie au dépôt |
| `src/remporte/guides/` | l'agent de l'utilisateur | la méthode de chaque étape | |

Ailleurs que dans sa maison, une information se résume en une ligne avec un lien. Si vous
écrivez deux fois la même chose, l'une des deux finira fausse.

## 2. Vérifier avant d'écrire

- **Aucune fonction annoncée qui n'est pas livrée.** Une phrase sur ce que fait l'outil se
  vérifie dans le code de la branche, pas dans une ancienne doc ni dans une intention.
- Les commandes et options de `TOOLS.md` se relèvent dans `remporte --help` et
  `remporte <commande> --help`.
- Les licences de `README-TECH.md` se relèvent dans les métadonnées des paquets installés.
- Une affirmation chiffrée (taille, borne, seuil) cite la valeur du code.

## 3. Mettre la doc à jour dans la même pull request

| Changement | Documents à mettre à jour |
|---|---|
| Commande ou option ajoutée, renommée, retirée | `TOOLS.md` ; `README.md` si l'utilisateur voit la différence |
| Compétence ou sous-agent | `TOOLS.md`, `plugin/README.md` si le nombre change, `docs/integrations.md` si le nom d'appel change |
| Étape du parcours, livrable, cas particulier | `README.md` et les traductions |
| Fichier écrit, format lu, borne de sécurité | `README-TECH.md` ; `PRIVACY.md` si l'outil lit ou écrit à un nouvel endroit |
| Dépendance | tableau des dépendances de `README-TECH.md`, licence comprise |
| Installation, nouvelle plateforme | `docs/integrations.md` ; `README.md` pour Claude Code et Codex seulement |
| Contributeur dont la pull request est fusionnée | tableau de `CONTRIBUTING.md` |

## 4. Traductions

- Le français fait foi. `docs/translations/english.md` et `spanish.md` traduisent le README,
  sans rien ajouter ni retirer.
- Toute modification du README met à jour les deux traductions dans la même pull request.
- Les termes métier français restent en français, en italique, expliqués à leur première
  apparition : *DCE*, *mémoire technique*, *DC1*… L'utilisateur les retrouve tels quels dans
  les pièces de l'acheteur.
- `TOOLS.md`, `README-TECH.md` et les guides ne sont pas traduits : la méthode et les
  documents produits sont en français.

## 5. Versions et liens

- Aucun numéro de version dans la doc. Il n'apparaît que dans `pyproject.toml`, les trois
  manifestes du plugin et `releases/`.
- Les liens de téléchargement pointent sur `releases/latest/download/remporte-<plateforme>.zip`.
  Chaque release publie donc, en plus des archives versionnées, une copie de chacune sans
  numéro de version : la page du site en dépend.
- `README.md` sert aussi de page PyPI, où les liens relatifs ne marchent pas : ses liens
  vers le dépôt sont des adresses GitHub complètes.
- Les liens vers remporte.fr portent leurs paramètres `utm_source=github` et
  `utm_content=<endroit>`.

## 6. Offre commerciale

- Remporte, le logiciel, est présenté dans `REMPORTE.md` et nulle part ailleurs dans le dépôt :
  le README et les traductions y renvoient par une ligne. Ce fichier ne reprend que ce que la
  page du site annonce, et chaque lien vers le site porte ses paramètres `utm`.
- GitHub marque tous les liens d'un README en `nofollow` : inutile de chercher à les rendre
  suivis par les moteurs depuis le dépôt.
- Aucune compétence, aucun sous-agent, aucun guide ne renvoie vers une offre, un rendez-vous
  ou remporte.fr. Un test le vérifie pour `plugin/skills/` et `plugin/agents/`.

## 7. Registre

- Tout ce que lit l'utilisateur (README, compétences, guides, gabarits, messages du CLI) est
  en français, dans le vocabulaire des marchés publics. Pas de jargon de développeur : l'agent
  reprend le registre de ses consignes quand il parle à l'utilisateur.
- Phrases affirmatives, sujet qui agit, chiffres plutôt qu'adjectifs. Pas de tiret cadratin.
- Les commits, les tests et la doc décrivent le comportement de l'outil. Ils ne racontent pas
  comment il a été développé, ni avec quels outils internes.
- Aucun nom de client, aucun DCE réel, aucune donnée personnelle : un test vérifie l'absence
  des noms de clients connus dans le code et la doc.

## 8. Contraintes vérifiées par les tests

- `plugin/README.md` garde une section `## Exemples` d'au moins trois demandes.
- Tout lien relatif d'un fichier markdown du plugin pointe vers un fichier qui existe une
  fois l'archive construite : pas de lien vers un dossier.
- Chaque `remporte guide <nom>` cité par une compétence ou un guide existe.

## 9. Avant de rendre

```bash
uv run pytest -q
grep -rn "$(printf '\342\200\224')" README.md TOOLS.md README-TECH.md CONTRIBUTING.md AGENTS.md PRIVACY.md docs plugin/README.md
```

Relisez aussi les liens que vous avez ajoutés : chaque cible doit exister.
