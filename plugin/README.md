# Remporte : répondre aux appels d'offres publics avec un agent IA

Plugin gratuit et open source pour préparer la réponse à un marché public français : lecture
du DCE, choix des lots, analyse, go/no-go, chiffrage, mémoire technique, relectures, contrôle
de cohérence, formulaires DC1, DC2 et DC4.

Il sert à Claude Code, Cowork, Codex et ChatGPT Work, dans un environnement où l'agent peut
lancer des commandes et lire et écrire les fichiers.

## Exemples

- **« Aide-moi à répondre à cet appel d'offres : ~/Téléchargements/DCE-voirie.zip »** : lit les
  pièces, présente les lots et la date de remise, puis analyse les lots que vous retenez.
- **« Prépare Remporte pour mon entreprise »** : prépare l'espace de travail et la fiche
  entreprise.
- **« Je prends le lot 3 »** ou **« Reprends le dossier voirie »** : poursuit la réponse là où
  elle en est.
- **« Vérifie que chaque exigence du cadre de réponse est traitée dans le mémoire »**.
- **« Remplis le DC1 et le DC2 pour ce marché »**.

## Contenu et dépendance

> [!IMPORTANT]
> Le plugin s'appuie sur l'outil `remporte`, qu'il n'installe pas. La mise en route vérifie
> sa présence avec `remporte --version` et propose `uv tool install --upgrade remporte` après
> votre accord.

Douze compétences, dont la porte d'entrée `repondre-ao` et la mise en route `init`, quatre
sous-agents Claude Code et les procédures partagées dans `references/`, dont la
[lecture du DCE](references/lecture-dce.md). Ni hook
ni serveur MCP. Le détail : [TOOLS.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/TOOLS.md).

L'outil ne fait aucun appel réseau. Les documents que lit votre agent sont traités par son
fournisseur de modèle, selon ses conditions :
[données et confidentialité](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/PRIVACY.md).

## En savoir plus

- Documentation et code source : https://github.com/Remporte-dev/remporte-appels-offres
- Licence : MIT. Édité par Remporte (Flowt).
