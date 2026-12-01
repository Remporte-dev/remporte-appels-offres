# Remplir un bordereau de prix (BPU, DPGF, DQE)

> Puissance de modèle conseillée : standard (`remporte guide modeles`).

Remplir le tableur est simple ; ce qui coûte un marché, c'est une ligne
oubliée, une formule cassée ou un total qui contredit l'acte d'engagement.
**Les prix viennent de l'utilisateur** : tu ne fixes aucun prix toi-même.

## Comprendre la pièce

- **DPGF** (prix global et forfaitaire) : quantités × prix unitaires, le total
  est le montant de l'offre. Le risque sur les quantités est pour l'entreprise.
- **BPU** (prix unitaires) : des prix sans quantités, payés à la quantité
  commandée ; typique des accords-cadres à bons de commande. Pièce
  contractuelle pour toute la durée du marché.
- **DQE** (quantités estimatives) : les quantités de l'acheteur appliquées au
  BPU, pour noter le prix. Il compare, le BPU facture.

## Remplir

1. Travaille sur une copie dans le dossier de remise du lot
   (`remporte livraison dossier --lot <id>`) ; l'original reste dans `dce/`.
   Un bordereau en `.xls` se convertit d'abord avec
   `remporte convertir "dce/<fichier>" --lot <id>` ; si la conversion est
   simplifiée, ses formules sont perdues : recalcule chaque total et remets les
   formules de l'acheteur (`remporte guide excel`, « Ancien format »).
2. **Ne modifie pas la trame** : ni ligne ajoutée, supprimée ou renommée, ni
   onglet, ni formule, ni cellule verrouillée. Remplis seulement les cellules
   prévues pour le candidat.
3. Cherche d'abord les prix de l'entreprise dans sa base
   (`remporte prix chercher "<désignation>" --unite <unité>`, méthode :
   `remporte guide prix`). Ses tarifs ou anciens bordereaux ne sont pas encore
   importés : propose de les importer. Présente chaque prix trouvé avec sa
   source ; un prix d'achat ne se reporte jamais tel quel (remise,
   coefficient et temps de pose viennent de l'utilisateur). Faute de prix,
   demande-le à l'utilisateur. Reporte les prix retenus ligne par ligne.
   Aucune ligne vide : si une ligne ne le concerne pas, suis la consigne du
   RC, sans l'effacer.
4. Vérifie chaque total en le recalculant, et l'arrondi demandé.

## Contrôler avant de rendre

- Le total du DPGF (ou du DQE) est celui de l'acte d'engagement ; le RC dit
  quelle pièce prévaut en cas d'écart.
- Chaque poste du CCTP a son prix, et chaque prix couvre la prestation décrite.
- Signale à l'utilisateur les prix nuls ou très bas (risque d'offre
  anormalement basse) et les écarts forts entre lignes proches (prix
  déséquilibrés, repérables par l'acheteur).
- Les prix cités dans le mémoire (`sections/`) sont les mêmes que dans le
  bordereau.

Rends le fichier rempli et la liste des points à vérifier par l'utilisateur.
