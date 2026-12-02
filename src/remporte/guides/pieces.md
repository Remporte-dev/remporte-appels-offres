# Étape « pieces » — l'inventaire du DCE

`remporte init` a déjà rangé et converti les pièces, et écrit `01-pieces.md`.

1. Lis `01-pieces.md`.
2. Une pièce « à transcrire » est un PDF scanné : transcris-la avant d'aller
   plus loin (`remporte guide transcription`). Si une pièce est « illisible »,
   ou si tu ne sais pas lire les images, dis-le à l'utilisateur tout de suite :
   il faudra une version texte. Si c'est le RC ou le CCTP, c'est bloquant pour
   l'analyse. Si `01-pieces.md` liste des fichiers du DCE non extraits, dis-le
   aussi tout de suite, avec le remède que donne `remporte init` : sans eux, la
   réponse serait incomplète.
3. Si le RC manque, demande-le avant d'aller plus loin : sans lui, on ne
   connaît ni les critères ni les pièces à remettre.
4. Les anciens formats Word et Excel (`.doc`, `.xls`) sont lus comme les
   autres. Si l'un d'eux est à remplir, `remporte convertir` en fait une
   copie modifiable dans le dossier de remise (`remporte guide excel`).
5. Lance `remporte formats` : limite de pages, soutenance, fichier Excel ou
   Word à compléter. Chaque constat change la façon de répondre :
   `remporte guide formats`.
6. Passe à l'étape suivante : `remporte guide analyse`.
