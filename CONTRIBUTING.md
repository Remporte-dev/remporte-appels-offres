# Contribuer à Remporte CLI

<p align="center">
  <a href="README.md">Accueil</a> ·
  <a href="TOOLS.md">Outils</a> ·
  <a href="README-TECH.md">Fonctionnement technique</a> ·
  <a href="docs/integrations.md">Installation</a> ·
  <a href="PRIVACY.md">Confidentialité</a> ·
  <strong>Contribuer</strong>
</p>

Les signalements, les retours d'usage et les propositions de code sont bienvenus. Ce
document dit qui a contribué et comment proposer une modification.

## Signaler un problème

> [!IMPORTANT]
> - **Une faille de sécurité** : écrivez à contact@remporte.fr, pas dans une issue publique.
> - **Jamais de DCE réel ni de document d'entreprise** dans une issue : décrivez la pièce
>   (format, nombre de pages, ce qui coince) ou fabriquez un exemple.

- **Un bug ou une question d'usage** : ouvrez une
  [issue](https://github.com/Remporte-dev/remporte-appels-offres/issues). Indiquez la
  version (`remporte --version`), votre système, votre agent et la commande ou la demande
  qui a posé problème.
- **Par mail** : contributeurs@open.remporte.fr, pour une question d'installation ou d'usage, ou
  avant de vous lancer dans une contribution. Les mêmes informations nous aident à répondre.

Le [tutoriel du CLI](https://remporte.fr/outils/agent-ia/tutoriel/?utm_source=github&utm_medium=contributing&utm_content=signaler),
en construction, reprend l'installation et le parcours pas à pas ; des tutoriels vidéo sont
en préparation.

## Proposer une modification

1. Pour un changement de comportement ou une nouvelle commande, ouvrez d'abord une issue :
   on se met d'accord sur le besoin avant le code.
2. Forkez le dépôt et travaillez sur une branche.
3. Lancez les tests :

   ```bash
   git clone https://github.com/Remporte-dev/remporte-appels-offres && cd remporte-appels-offres
   uv run pytest -q
   ```

4. Poussez la branche sur votre fork et ouvrez une pull request vers `main`. Dans sa
   description, dites quel comportement change et citez l'issue.
5. Un mainteneur approuve le lancement des tests : ceux d'une pull request venue d'un fork
   ne démarrent pas seuls. L'intégration continue doit être verte sur macOS, Linux et
   Windows avant toute fusion.
6. Un mainteneur relit tout le diff, vous répond dans la pull request, puis fusionne.

### Ce que contient une pull request

- Le code et le test qui prouve le changement.
- `TOOLS.md` si une commande ou une option change, `README-TECH.md` si le fonctionnement
  interne change.
- Votre ligne dans le tableau des contributeurs, plus bas.

Si vous contribuez de l'extérieur, une exception aux règles d'[AGENTS.md](AGENTS.md) : les
consignes lues par l'agent (`plugin/`, `src/remporte/guides/`), `README.md` et ses
traductions sont écrits par l'équipe Remporte après la fusion. Laissez-les tels quels et
signalez dans la pull request ce qu'il faudra y reporter.

Le fonctionnement interne est décrit dans [README-TECH.md](README-TECH.md). Les règles de
documentation (où écrire quoi, quoi mettre à jour dans la même pull request, traductions,
registre) sont dans [AGENTS.md](AGENTS.md) : les agents IA le lisent d'eux-mêmes, et il vaut
aussi pour les contributeurs humains.

## Règles

### Périmètre de l'outil

- Le CLI ne fait aucun appel réseau : ni télémétrie, ni mesure d'utilisation, ni
  téléchargement. Le plugin ne contient ni hook, ni serveur MCP, ni processus qui se lance
  seul.
- Le CLI ne contient aucun modèle. Ce qui se fait de façon sûre sans modèle (conversion,
  recherche, contrôle, mise en page) va dans le CLI ; le jugement et l'écriture restent à
  l'agent, guidés par les compétences.
- Le CLI n'apporte que ce que l'agent ne sait pas faire seul : le savoir-faire des appels
  d'offres (lecture et classement du DCE, cadre de réponse et couverture des exigences,
  méthode, formulaires DC1, DC2, DC4). Produire ou remplir un Word, un Excel ou un
  PowerPoint, l'agent le fait avec ses propres outils : une consigne dans un guide suffit, pas
  de commande. Exceptions : les pages HTML de travail et la matrice de conformité, dont la
  structure est imposée pour que l'utilisateur les lise sans suivre la conversation.
  Avant d'ajouter une commande, demandez-vous si l'agent sait déjà le faire seul.
- La méthode a une seule source : `plugin/skills/` et `plugin/references/`, plus les guides
  de `src/remporte/guides/`. Les archives par agent sont générées par `scripts/`, jamais
  modifiées à la main.
- Pas d'interrupteur ni de réglage qui fait coexister deux versions d'un même comportement.
  Quand un comportement en remplace un autre, l'ancien part dans la même pull request, avec
  ses tests.

### Code et tests

- Chaque changement de comportement arrive avec le test qui le prouve.
- Le code doit tourner sous Python 3.10 à 3.13, sur macOS, Linux et Windows : chemins,
  encodages et fins de ligne compris.
- Les sorties `--json` restent un objet JSON unique sur la sortie standard. Un champ
  existant ne change ni de nom ni de sens sans issue préalable : des agents les lisent.

### Dépendances

- Licences permissives uniquement : MIT, BSD, Apache-2.0, ISC, PSF, MPL-2.0, LGPL.
- Refusées : AGPL, GPL seule, SSPL, BSL, Elastic, Commons Clause, licences non
  commerciales. `pymupdf` (AGPL) est exclu pour cette raison.
- Toute nouvelle dépendance se discute dans l'issue, licence à l'appui.

### Données

- Aucun DCE réel, aucun document d'entreprise, aucun nom de client ni donnée personnelle
  dans le dépôt, y compris dans les tests. Les pièces d'essai sont fabriquées. Un test
  vérifie l'absence des noms de clients connus.

### Textes et documentation

- Les règles de documentation sont dans [AGENTS.md](AGENTS.md) : une seule maison par
  information, doc mise à jour dans la même pull request que le code, traductions, versions
  et liens, registre.

### Commits

- Messages de commit en français, qui décrivent le comportement obtenu.

## Contributeurs

| Contributeur | Rôle |
|---|---|
| Romain Fumeron ([@romain-flw](https://github.com/romain-flw)), Remporte | Mainteneur : conception, méthode, code |
| Équipe Remporte ([@Remporte-dev](https://github.com/Remporte-dev)) | Publication des versions |
| Freeztoz ([@Freeztoz](https://github.com/Freeztoz)) | Aide et messages d'erreur du CLI en français |
| [@victor-solowai](https://github.com/victor-solowai) | Test de garde de la règle « aucun appel réseau » |

Chaque contributeur dont une pull request est fusionnée ajoute son nom à ce tableau, dans
cette même pull request, avec son compte GitHub et ce qu'il a apporté.

## Licence

En contribuant, vous acceptez que votre contribution soit publiée sous la
[licence MIT](LICENSE) du projet.
