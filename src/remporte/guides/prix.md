# La base des prix de l'entreprise

> Puissance de modèle conseillée : standard (`remporte guide modeles`).

Les prix de l'entreprise sont dans ses fichiers : tarifs de ses fournisseurs,
anciens bordereaux remplis, grilles de prix. Une fois importés, tu les
retrouves en quelques secondes, chacun avec sa source. **Tu ne fixes aucun
prix toi-même** : la base te donne ceux de l'entreprise, rien d'autre.

## Ce qui entre dans la base

- **Tarif fournisseur** : prix d'achat, souvent avant la remise de
  l'entreprise. Nature `achat_fourniture` (fourniture seule) ou
  `achat_fourni_pose`.
- **Ancien bordereau rempli** (BPU, DPGF, DQE d'un marché passé) : prix de
  vente, souvent fourni-posé. Nature `vente_fourni_pose` ou
  `vente_fourniture`.

Les fichiers se rangent dans `ressources/prix/` de l'espace de travail
(`.xlsx`, `.xls`, `.ods`, `.csv`). Un fichier donné ailleurs y est copié à
l'import.

## Importer un fichier

1. Montre le fichier : `remporte prix apercu "<fichier>" --json`. Tu y lis
   les onglets, les premières lignes, la ligne d'en-tête probable et les
   colonnes candidates.
2. Écris la correspondance dans un fichier JSON hors de `ressources/prix/`
   (si une correspondance est déjà validée, l'aperçu la rend) :

   ```json
   {"prix_ht": true,
    "nature": "achat_fourniture",
    "fournisseur": "Fournisseur Exemple",
    "date_tarif": "2026-09-01",
    "feuilles": [
      {"onglet": "Tarif", "ligne_entete": 3,
       "colonnes": {"designation": "C", "prix": "F", "reference": "A",
                    "unite": "D", "famille": "B", "fournisseur": null,
                    "date": null}}]}
   ```

   Les colonnes sont des lettres. `designation` et `prix` sont obligatoires ;
   sans colonne d'unité, donne l'unité commune du tarif dans la feuille
   (`"unite": "m"`). `nature` vaut `achat_fourniture`, `achat_fourni_pose`,
   `vente_fourniture` ou `vente_fourni_pose`. Un CSV n'a pas d'onglet
   (`"onglet": null`). `fournisseur` et `date_tarif` servent quand les
   colonnes ne les donnent pas.
   - Prends le **prix net HT** de l'entreprise, pas le prix public, quand le
     tarif donne les deux, sauf si l'utilisateur dit le contraire.
   - **Prix HT seulement.** Si le fichier n'affiche qu'un prix TTC, ne le
     convertis pas : demande un tarif HT.
   - Un prix donné pour 100 m ou pour 100 pièces : soit l'unité le dit
     (`100 m`), soit indique `quantite_tarifee`.
   - Dans un ancien bordereau, la colonne prix est le **prix unitaire**,
     jamais le total de la ligne.
3. **Soumets la correspondance à l'utilisateur** en une phrase par point :
   « Dans votre tarif, je prends la désignation en colonne B, le prix net HT
   en colonne F, l'unité en colonne D ; ce sont des prix d'achat de fourniture,
   tarif du 1er septembre 2026. » Il la valide une fois par fichier ; la même
   resservira pour la version suivante du même tarif.
4. Importe : `remporte prix importer "<fichier>" --correspondance <json>`.
   Le CLI contrôle les premières lignes et refuse une correspondance qui ne
   tient pas : relis l'aperçu, corrige, recommence. Les lignes écartées
   (titres de chapitre, « sur devis », unité inconnue) sont comptées avec
   leur motif : dis à l'utilisateur combien de prix sont entrés et pourquoi
   certains n'y sont pas.

`remporte prix etat` liste les fichiers importés, ceux à importer et ceux
modifiés depuis l'import. Après une mise à jour d'un tarif déjà importé :
`remporte prix importer "<fichier>"` reprend la correspondance validée ;
`remporte prix importer --tout` reprend tous les fichiers.

## Chercher un prix

`remporte prix chercher "<désignation>" --unite <unité> --json` rend les
prix candidats, chacun avec son fichier, son onglet et sa ligne. Filtres
utiles : `--reference`, `--fournisseur`, `--nature`.

- Cite toujours la source d'un prix que tu proposes : « 4,20 € HT la pièce,
  tarif Fournisseur Exemple de septembre 2026, ligne 12 ».
- **Un prix d'achat n'est pas un prix de vente.** Il ne se reporte jamais
  tel quel dans un bordereau : il faut la remise, le coefficient et le temps
  de pose de l'entreprise, que seul l'utilisateur donne.
- **Un fourni-posé comprend déjà la pose** : n'y ajoute pas de temps de
  pose.
- Un tarif de plus de 12 mois porte une alerte : dis-le à l'utilisateur, le
  prix est à confirmer auprès du fournisseur.
- Un fichier modifié depuis son import porte `source_modifiee` : propose de
  le réimporter avant de t'en servir.
- Aucun prix trouvé : dis-le, et demande le prix à l'utilisateur. N'en
  propose pas un de mémoire.
