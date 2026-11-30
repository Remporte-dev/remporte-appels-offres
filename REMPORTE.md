# Remporte, le logiciel

Remporte CLI est gratuit et le reste. Il suffit pour préparer une réponse avec votre agent IA,
seul, sur votre ordinateur.

Pour les équipes qui répondent souvent, [Remporte, le logiciel de réponse aux appels
d'offres](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=remporte-md&utm_content=intro),
reprend tout ce que fait Remporte CLI et ajoute ce que ce dépôt ne contient pas : les données
de votre entreprise et de votre équipe, tenues à jour d'un appel d'offres à l'autre.

## Ce que le logiciel ajoute

**La conformité de vos chiffrages.** Vos bordereaux de prix (BPU, DPGF, DQE) sont contrôlés
face au DCE et à l'acte d'engagement : une ligne oubliée, une quantité qui ne correspond pas
au bordereau de l'acheteur, un total qui diffère de l'AE ressortent avant la remise.

**Vos catalogues de prestations et de prix.** Vous les retrouvez d'un marché à l'autre,
enrichis par la base de prix Remporte. Chaque prix porte sa source.

**Vos documents au format de votre entreprise.** Mémoires, supports de soutenance et pièces
sortent dans votre charte graphique, avec votre mise en page.

**Vos références et expériences.** Les marchés réalisés, les projets passés et les CV sont
mobilisés comme preuves, au bon endroit du mémoire.

**Les contraintes et les incohérences de l'acheteur.** Elles sont relevées dans le DCE : un
délai du CCAP qui contredit le planning du CCTP, une pièce exigée par le RC qui manque à la
liste du dossier.

**La base de connaissances de l'équipe.** Chacun travaille sur les mêmes documents, à jour,
plutôt que sur des copies dispersées.

## Les modules complémentaires

Le logiciel couvre le dossier de réponse. Les modules complémentaires couvrent le métier :
chacun traite la pièce qui coûte le plus de temps dans un secteur, à partir des dossiers
réels de l'entreprise. Ils tournent sur les serveurs de Remporte et s'activent sur le compte
de l'entreprise.

Chaque module a l'un de ces états :

- **disponible** : prêt à activer sur le compte de l'entreprise ;
- **en construction** : en cours avec un compte pilote, sur ses dossiers ;
- **réalisé en conseil** : déjà livré chez un client ;
- **à construire avec vous** : construit à partir de vos dossiers réels.

### Chiffrage sur plan

Chaque module lit la légende et les cotes des plans PDF, compte ou mesure, puis rapproche ses
quantités du DPGF ou du DQE de l'acheteur. Les règles de calcul de l'entreprise (cadences,
coûts, coefficients) s'appliquent ensuite aux quantités.

| Module | Ce qu'il fait | État |
|---|---|---|
| Électricité | Prises, luminaires, blocs de sécurité et postes RJ45 comptés ; câbles et goulottes estimés selon la NF C 15-100 | disponible |
| Plomberie | Appareils sanitaires comptés ; réseaux d'eau froide, d'eau chaude et d'évacuation mesurés par diamètre | à construire avec vous |
| Gros œuvre | Volumes de béton par ouvrage, coffrages, ratios d'acier, maçonneries, ouvertures déduites | à construire avec vous |
| Piscine | Terrassement du bassin, volume d'eau, liner ou carrelage, plages ; filtration dimensionnée selon le volume | à construire avec vous |

### Plans et 3D

| Module | Ce qu'il fait | État |
|---|---|---|
| Plans depuis la maquette 3D | Plans, coupes et vues tirés de la maquette numérique (BIM, IFC), avec les quantités | à construire avec vous |
| Plan 3D de l'ouvrage | Vue en trois dimensions construite à partir des plans du DCE : ouvrage, installation de chantier, phasage | à construire avec vous |
| Devis de pièces depuis la CAO | Matière, temps d'usinage et gamme estimés à partir du fichier 3D | à construire avec vous |

### Supports de l'offre

| Module | Ce qu'il fait | État |
|---|---|---|
| Présentation de l'offre | Diapositives de soutenance calées sur les critères du RC, infographie de synthèse, annexe HTML à parcourir | en construction |
| Vidéo | Présentation de l'offre ou mode opératoire animé, pour la soutenance | à construire avec vous |
| Cartes et plans annotés | Installation de chantier, sites et agences, itinéraires d'intervention | à construire avec vous |
| Planning visuel | Planning lisible d'un coup d'œil, tiré de celui de l'entreprise | à construire avec vous |

### Industrie et énergie

| Module | Ce qu'il fait | État |
|---|---|---|
| Matrice de conformité au CCTP | Chaque spécification reçoit sa réponse, conforme ou écart, avec la preuve | à construire avec vous |
| Coût du cycle de vie | Achat, maintenance, énergie et fin de vie sur la durée du marché | à construire avec vous |
| Plan qualité du marché | Plan d'assurance qualité et analyse de risques adaptés au marché | à construire avec vous |
| Engagement de performance | Situation de référence, économies garanties, méthode de mesure | à construire avec vous |
| Plan de maintenance | Gammes, fréquences et contrôles réglementaires tirés de l'inventaire des équipements | à construire avec vous |
| Photovoltaïque | Production estimée et implantation, au sol et en toiture | à construire avec vous |

### Santé et services

| Module | Ce qu'il fait | État |
|---|---|---|
| Conformité référence par référence | Cadre de réponse rempli depuis les fiches techniques, chaque valeur renvoyant à sa page | en construction |
| Équivalences de références | Bordereaux hospitaliers de milliers de lignes rapprochés du catalogue, codes CIP, UCD, LPP | à construire avec vous |
| Preuves réglementaires à jour | Marquage CE, classe MDR ou IVDR, fiches de sécurité, certificats, alerte avant expiration | à construire avec vous |
| Sécurité d'approvisionnement | Stocks, sites de fabrication, produits de substitution : le plan contre les ruptures | à construire avec vous |
| Effectifs depuis les surfaces | Des surfaces et des fréquences aux heures, aux équivalents temps plein et au prix | à construire avec vous |
| Reprise du personnel | Coût de reprise chiffré depuis la liste du personnel fournie au DCE | à construire avec vous |

### Tous secteurs

| Module | Ce qu'il fait | État |
|---|---|---|
| Critère environnemental | Empreinte carbone de l'offre : transport, matériaux, base de l'ADEME, fiches FDES | à construire avec vous |
| Clause d'insertion | Heures d'insertion à réaliser et organisation pour les tenir | à construire avec vous |
| Remporte dans les outils Microsoft | Remporte installé dans SharePoint, Copilot et Office 365, sous le contrôle de la DSI | réalisé en conseil |
| Analyse de PLU | Règles d'urbanisme applicables au projet, lues dans les pièces de la commune | réalisé en conseil |

### Comment un module se construit

1. Vous choisissez la pièce qui vous coûte le plus : le lot à métrer, le bordereau, le cadre
   de réponse.
2. Vous réunissez deux ou trois dossiers déjà rendus, avec leurs plans, leurs prix et le
   résultat obtenu.
3. Le module refait ces dossiers ; votre équipe compare avec son propre chiffrage.
4. Le module est mis en service dans Remporte, sur vos appels d'offres suivants.

### Tarification des modules

Tout module complémentaire est facturé en **licence et à l'usage**. Un module à construire
est facturé en plus pour son **développement et son déploiement**, puis en licence et à
l'usage comme les autres.

## Remporte CLI ou Remporte, le logiciel

| | Remporte CLI | Remporte, le logiciel |
|---|---|---|
| Lecture du DCE, analyse, go/no-go | oui | oui |
| Mémoire technique ou cadre de réponse de l'acheteur, rédigé et relu | oui | oui |
| Bordereaux de prix, planning, organigramme, soutenance, dans vos modèles | oui | oui |
| Formulaires DC1, DC2, DC4 | oui | oui |
| Analyse, feuille de route, matrice de conformité | oui | oui |
| Conformité des chiffrages face au DCE et à l'AE | non | oui |
| Catalogues de prix enrichis par la base de prix Remporte | non | oui |
| Documents au format de votre entreprise | non | oui |
| Références et expériences mobilisées comme preuves | non | oui |
| Contraintes et incohérences de l'acheteur détectées | non | oui |
| Base de connaissances partagée par l'équipe | non | oui |
| Où le travail se fait | sur votre ordinateur, avec votre agent IA | en ligne |
| Compte | aucun | oui |
| Licence | MIT, code ouvert | logiciel propriétaire |

## Essayer

Un appel d'offres pilote est offert avant tout engagement.

Présentation et prise de rendez-vous : [le CLI appels d'offres et Remporte, le
logiciel](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=remporte-md&utm_content=essayer#aller-plus-loin).
