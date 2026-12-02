# Remplir un bordereau de prix (BPU, DPGF, DQE)

> Puissance de modèle conseillée : standard (`remporte guide modeles`).

Remplir le tableur est simple ; ce qui coûte un marché, c'est une ligne
oubliée, une formule cassée, un prix à 0 € ou un total qui contredit l'acte
d'engagement. **Les prix viennent de l'entreprise** : de sa base des prix, de
ce que l'utilisateur te dit, ou d'une provision qu'il accepte. Tu ne fixes
aucun prix toi-même, ni aucun temps de pose.

L'aide des commandes (`remporte chiffrage --help`) et ce guide suffisent : ne
lis pas le code du CLI.

## Comprendre la pièce

- **DPGF** (prix global et forfaitaire) : quantités × prix unitaires, le total
  est le montant de l'offre. Le risque sur les quantités est pour l'entreprise.
- **BPU** (prix unitaires) : des prix sans quantités, payés à la quantité
  commandée ; typique des accords-cadres à bons de commande. Pièce
  contractuelle pour toute la durée du marché.
- **DQE** (quantités estimatives) : les quantités de l'acheteur appliquées au
  BPU, pour noter le prix. Il compare, le BPU facture.

## 1. Relever les postes

Un bordereau en `.xls` : `remporte chiffrage preparer` dit quoi faire. Avec
LibreOffice, `remporte convertir "dce/<fichier>" --lot <id>` garde les
formules de l'acheteur. Sans LibreOffice, demande à l'utilisateur d'ouvrir le
fichier dans Excel et de l'enregistrer au format .xlsx dans le dossier du lot.
N'ouvre jamais toi-même Excel, Word ou une autre application du poste.

`remporte chiffrage preparer --lot <id> --bordereau "<fichier>"` montre les
onglets et les premières lignes. Propose la correspondance dans un fichier
JSON : onglet, ligne d'en-tête, colonnes du numéro, de la désignation, de
l'unité, de la quantité, du prix unitaire, du montant et, s'il y en a, du prix
imposé par l'acheteur ; type DPGF, DQE ou BPU. Relance avec
`--correspondance <fichier>`. Le CLI range les postes dans
`chiffrage/lot-<id>/postes.json` et met à part les titres de chapitre, les
sous-totaux et les lignes « pour mémoire ».

Relis ce qu'il signale : postes sans quantité, unités non reconnues, numéros en
double, prix imposés. Un relevé faux fausse tout le reste.

## 2. Chercher les prix de l'entreprise

Pour chaque poste : `remporte prix chercher "<désignation>" --unite <unité>`.
Les tarifs ou anciens bordereaux de l'entreprise ne sont pas encore importés :
propose de les importer (`remporte guide prix`).

Lis la nature de chaque prix avant de t'en servir :
- un **prix d'achat** passe par la remise matières et le coefficient de vente
  de l'entreprise ; il ne se reporte jamais tel quel ;
- un **prix de vente** (ancien bordereau) se reprend tel quel ;
- un prix **fourni-posé** comprend déjà la pose : n'y ajoute pas d'heures.

## 3. Choisir, poste par poste

Écris `chiffrage/lot-<id>/choix.json` : pour chaque poste, le ou les prix
retenus avec leur source telle que la rend `remporte prix chercher` (fichier,
onglet, ligne), la quantité par ouvrage quand un prix n'est qu'une partie de
l'ouvrage (15 m de câble pour une prise), les heures de pose, et en une phrase
pourquoi ce prix convient.

- **Heures de pose** : seulement celles que l'utilisateur donne, ou celles
  d'un ancien bordereau de l'entreprise ; dis qui les a données et quand.
  Sans heures, ne les estime pas : retiens une provision.
- **Faute de prix** : une provision, avec son montant et l'hypothèse qu'elle
  suppose. Elle apparaît comme « Prix à confirmer par devis ». Son origine dit
  d'où vient le montant :
  - `utilisateur` : il te l'a donné ; écris qui et quand ;
  - `prix_voisin` : un prix voisin de la base, cité ;
  - `estimation_assistant` : ni l'un ni l'autre, tu proposes un montant ;
    écris sur quoi tu le fondes. Le contrôle bloque tant que l'utilisateur ne
    l'a pas accepté.
- **Prix appliqué différent de sa source** (référence voisine, quantité de
  conditionnement) : écris l'hypothèse, sinon le contrôle bloque.
- **Prix corrigé par l'utilisateur** : enregistre-le dans
  `chiffrage/lot-<id>/prix-corriges.json` avec son nom et la date, et cite-le
  dans le choix.
- **Question que seul l'acheteur peut trancher** : écris-la sur le poste avec
  l'hypothèse retenue en attendant. Elle ira dans `questions-acheteur.md`.

Les paramètres (taux horaire, remise matières, coefficient de vente) sont dans
la fiche entreprise, section « Paramètres de chiffrage ». S'il en manque un,
demande-le à l'utilisateur et complète la fiche ; ne l'invente jamais.

## 4. Contrôler

`remporte chiffrage controler --lot <id>` calcule chaque ligne et le total, et
bloque tant qu'il reste un poste sans prix, un prix à 0 €, une unité qui ne
correspond pas, une provision sans hypothèse, un fourni-posé avec des heures en
plus, un prix qui diffère de sa source sans hypothèse, ou un prix imposé par
l'acheteur plus bas que le prix de l'entreprise sans accord. Un tarif de plus
de 12 mois donne une alerte : signale-le, sans bloquer.

**Prix imposé plus bas que le prix de l'entreprise** : présente à
l'utilisateur le prix imposé, son prix, et le manque à gagner que donne le
contrôle. Il accepte en écrivant exactement la phrase indiquée, par exemple
« Accepter le PU imposé de 42,50 € pour ce lot. ». Recopie sa phrase, son nom
et la date dans `chiffrage/lot-<id>/arbitrages-prix.json`. « Oui » ne suffit
pas. Sans cet accord, la ligne reste à son prix et le contrôle bloque.

**Provisions estimées par toi** : présente-les poste par poste, avec leur
montant et leur fondement, puis le total que donne le contrôle. L'utilisateur
remplace celles qu'il veut par ses propres montants (origine `utilisateur`).
Pour le reste, il écrit exactement la phrase indiquée, par exemple « Accepter
les estimations de l'assistant pour 9 600,00 € sur ce lot. ». Recopie sa
phrase, son nom et la date dans `arbitrages-prix.json`, clé `estimations`. Une
estimation changée après son accord demande un nouvel accord.

## 5. Soumettre à l'utilisateur

Présente d'abord le total, puis les points à lever, puis les alertes, puis les
postes les plus lourds, dans cet ordre. Pour chaque provision, dis ce qui
manque pour en faire un prix ferme et qui peut le lever. Applique ses
corrections, puis relance le contrôle.

## 6. Produire le classeur, puis remplir la pièce

`remporte chiffrage classeur --lot <id>` écrit `chiffrage.xlsx` (paramètres,
détail de chaque prix avec sa source, bordereau, hypothèses, journal) et
`questions-acheteur.md`. Il refuse tant qu'un contrôle bloque. Il range le
classeur précédent dans `anciens/`, où l'utilisateur a pu l'annoter : ne
supprime jamais ce dossier.

Puis reporte les prix du classeur dans une copie de la pièce de l'acheteur,
dans le dossier de remise du lot (`remporte livraison dossier --lot <id>`) ;
l'original reste dans `dce/`.

- **Ne modifie pas la trame** : ni ligne ajoutée, supprimée ou renommée, ni
  onglet, ni formule, ni cellule verrouillée. Remplis seulement les cellules
  prévues pour le candidat, en nombres.
- Une anomalie de la trame (formule manquante, total faux, ligne en double)
  devient une question à l'acheteur. Ne la corrige jamais toi-même.
- Le dossier de remise ne contient que les pièces à remettre : ni copie
  vierge, ni brouillon, ni script.
- Une ligne « pour mémoire » : suis la consigne du RC, sans l'effacer.

Enfin `remporte chiffrage verifier --lot <id> "<copie>"` compare la copie au
classeur : même prix ligne par ligne, aucune ligne vide ni à 0 €, total égal à
la somme des lignes, formules de l'acheteur présentes. Rien ne se remet tant
qu'elle signale un écart bloquant. Si elle dit que les formules n'ont pas de
valeur calculée, demande à l'utilisateur d'ouvrir le fichier et de
l'enregistrer dans Excel ou LibreOffice.

## Contrôler avant de rendre

- Le total du DPGF (ou du DQE) est celui de l'acte d'engagement ; le RC dit
  quelle pièce prévaut en cas d'écart.
- Chaque poste du CCTP a son prix, et chaque prix couvre la prestation décrite.
- Signale à l'utilisateur les prix très bas (risque d'offre anormalement
  basse) et les écarts forts entre lignes proches (prix déséquilibrés,
  repérables par l'acheteur).
- Les prix cités dans le mémoire (`sections/`) sont les mêmes que dans le
  bordereau.

Rends la copie remplie, le classeur, les questions à l'acheteur et la liste des
points à vérifier par l'utilisateur.
