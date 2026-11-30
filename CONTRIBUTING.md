# Contribuer à Remporte CLI

Les signalements, les retours d'usage et les propositions de code sont bienvenus. Ce
document dit qui a contribué et comment proposer une modification.

## Contributeurs

| Contributeur | Rôle |
|---|---|
| Romain Fumeron ([@romain-flw](https://github.com/romain-flw)), Remporte | Mainteneur : conception, méthode, code |
| Équipe Remporte ([@Remporte-dev](https://github.com/Remporte-dev)) | Publication des versions |

Chaque contributeur dont une pull request est fusionnée ajoute son nom à ce tableau, dans
cette même pull request, avec son compte GitHub et ce qu'il a apporté.

## Signaler un problème

- **Un bug ou une question d'usage** : ouvrez une
  [issue](https://github.com/Remporte-dev/remporte-appels-offres/issues). Indiquez la
  version (`remporte --version`), votre système, votre agent et la commande ou la demande
  qui a posé problème.
- **Une faille de sécurité** : écrivez à contact@remporte.fr, pas dans une issue publique.
- **Jamais de DCE réel ni de document d'entreprise** dans une issue : décrivez la pièce
  (format, nombre de pages, ce qui coince) ou fabriquez un exemple.

## Proposer une modification

1. Pour un changement de comportement ou une nouvelle commande, ouvrez d'abord une issue :
   on se met d'accord sur le besoin avant le code.
2. Forkez le dépôt et travaillez sur une branche.
3. Lancez les tests :

   ```bash
   git clone https://github.com/Remporte-dev/remporte-appels-offres && cd remporte-appels-offres
   uv run pytest -q
   ```

4. Ouvrez une pull request vers `main`. L'intégration continue doit être verte sur macOS,
   Linux et Windows avant toute fusion.

Le fonctionnement interne est décrit dans [README-TECH.md](README-TECH.md).

## Règles

**Périmètre de l'outil**

- Le CLI ne fait aucun appel réseau : ni télémétrie, ni mesure d'utilisation, ni
  téléchargement. Le plugin ne contient ni hook, ni serveur MCP, ni processus qui se lance
  seul.
- Le CLI ne contient aucun modèle. Ce qui se fait de façon sûre sans modèle (conversion,
  recherche, contrôle, mise en page) va dans le CLI ; le jugement et l'écriture restent à
  l'agent, guidés par les compétences.
- La méthode a une seule source : `plugin/skills/` et `plugin/references/`, plus les guides
  de `src/remporte/guides/`. Les archives par agent sont générées par `scripts/`, jamais
  modifiées à la main.
- Pas d'interrupteur ni de réglage qui fait coexister deux versions d'un même comportement.
  Quand un comportement en remplace un autre, l'ancien part dans la même pull request, avec
  ses tests.

**Code et tests**

- Chaque changement de comportement arrive avec le test qui le prouve.
- Le code doit tourner sous Python 3.10 à 3.13, sur macOS, Linux et Windows : chemins,
  encodages et fins de ligne compris.
- Les sorties `--json` restent un objet JSON unique sur la sortie standard. Un champ
  existant ne change ni de nom ni de sens sans issue préalable : des agents les lisent.

**Dépendances**

- Licences permissives uniquement : MIT, BSD, Apache-2.0, ISC, PSF, MPL-2.0, LGPL.
- Refusées : AGPL, GPL seule, SSPL, BSL, Elastic, Commons Clause, licences non
  commerciales. `pymupdf` (AGPL) est exclu pour cette raison.
- Toute nouvelle dépendance se discute dans l'issue, licence à l'appui.

**Données**

- Aucun DCE réel, aucun document d'entreprise, aucun nom de client ni donnée personnelle
  dans le dépôt, y compris dans les tests. Les pièces d'essai sont fabriquées. Un test
  vérifie l'absence des noms de clients connus.

**Textes**

- Tout ce que lit l'utilisateur ou l'agent (compétences, guides, gabarits, messages du CLI)
  est en français, dans le vocabulaire des marchés publics : DCE, RC, mémoire technique,
  bordereau de prix. Pas de jargon de développeur : l'agent reprend le registre de ses
  consignes quand il parle à l'utilisateur.
- Les compétences et les sous-agents ne renvoient vers aucune offre commerciale.

**Commits et licence**

- Messages de commit en français, qui décrivent le comportement obtenu.
- En contribuant, vous acceptez que votre contribution soit publiée sous la
  [licence MIT](LICENSE) du projet.
