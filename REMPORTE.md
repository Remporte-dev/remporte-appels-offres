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

**Le travail à plusieurs.** Votre équipe avance sur le même dossier de réponse, dans le
logiciel, sans s'échanger de fichiers par mail.

**Les autorisations et les accès.** Vous décidez qui voit et qui modifie quoi : les dossiers,
la base de connaissances, les prix.

**Des agents autonomes.** Ils prennent un dossier en charge sur les serveurs de Remporte,
de la lecture du DCE aux pièces de l'offre, et vous rendent la main pour valider.

**L'amélioration continue.** Les corrections de votre équipe et les résultats de vos offres
servent aux réponses suivantes.

**La sécurité de vos données.** Les modèles d'IA sont hébergés en Europe, les serveurs en
France.

**Un support sous 24 h.** Une question ou un blocage : l'équipe Remporte vous répond dans la
journée.

## Les modules complémentaires

Le logiciel couvre le dossier de réponse. Les modules complémentaires couvrent le métier :
chacun traite la pièce qui coûte le plus de temps dans un secteur, à partir des dossiers
réels de l'entreprise. Ils tournent sur les serveurs de Remporte et s'activent sur le compte
de l'entreprise ; un module activé ajoute ses fonctions à l'API de l'entreprise.

Présentation détaillée : [les modules complémentaires de
Remporte](https://remporte.fr/modules-complementaires/?utm_source=github&utm_medium=remporte-md&utm_content=modules).

### Chiffrage sur plan

Chaque module lit la légende et les cotes des plans PDF, compte ou mesure, puis rapproche ses
quantités du DPGF ou du DQE de l'acheteur. Les règles de calcul de l'entreprise (cadences,
coûts, coefficients) s'appliquent ensuite aux quantités.

| Module | Ce qu'il fait |
|---|---|
| Électricité | Prises, luminaires, blocs de sécurité et postes RJ45 comptés ; câbles et goulottes estimés selon la NF C 15-100 |
| Plomberie | Appareils sanitaires comptés ; réseaux d'eau froide, d'eau chaude et d'évacuation mesurés par diamètre |
| Gros œuvre | Volumes de béton par ouvrage, coffrages, ratios d'acier, maçonneries, ouvertures déduites |
| Piscine | Terrassement du bassin, volume d'eau, liner ou carrelage, plages ; filtration dimensionnée selon le volume |
| VRD | Déblais et remblais, voiries et surfaces par revêtement, réseaux d'eaux pluviales, d'eaux usées, d'eau potable et gaines mesurés par diamètre, regards comptés |

### Plans et 3D

| Module | Ce qu'il fait |
|---|---|
| Plans depuis la maquette 3D | Plans, coupes et vues tirés de la maquette numérique (BIM, IFC), avec les quantités |
| Plan 3D de l'ouvrage | Vue en trois dimensions construite à partir des plans du DCE : ouvrage, installation de chantier, phasage |
| Devis de pièces depuis la CAO | Matière, temps d'usinage et gamme estimés à partir du fichier 3D |

### Supports de l'offre

| Module | Ce qu'il fait |
|---|---|
| Présentation de l'offre | Diapositives de soutenance calées sur les critères du RC, infographie de synthèse, annexe HTML à parcourir |
| Vidéo | Présentation de l'offre ou mode opératoire animé, pour la soutenance |
| Cartes et plans annotés | Installation de chantier, sites et agences, itinéraires d'intervention |
| Planning visuel | Planning lisible d'un coup d'œil, tiré de celui de l'entreprise |

### Industrie

| Module | Ce qu'il fait |
|---|---|
| Matrice de conformité au CCTP | Chaque spécification reçoit sa réponse, conforme ou écart, avec la preuve |
| Fiches techniques sur mesure | Fiche technique du produit configuré pour le marché, tirée des exigences du CCTP et des données de conception de l'entreprise, dans son modèle |
| Coût du cycle de vie | Achat, maintenance, énergie et fin de vie sur la durée du marché |
| Plan qualité du marché | Plan d'assurance qualité et analyse de risques adaptés au marché |

### Énergie

| Module | Ce qu'il fait |
|---|---|
| Engagement de performance | Situation de référence, économies garanties, méthode de mesure |
| Plan de maintenance | Gammes, fréquences et contrôles réglementaires tirés de l'inventaire des équipements |
| Photovoltaïque | Production estimée et implantation, au sol et en toiture |

### Santé et services

| Module | Ce qu'il fait |
|---|---|
| Conformité référence par référence | Cadre de réponse rempli depuis les fiches techniques, chaque valeur renvoyant à sa page |
| Équivalences de références | Bordereaux hospitaliers de milliers de lignes rapprochés du catalogue, codes CIP, UCD, LPP |
| Preuves réglementaires à jour | Marquage CE, classe MDR ou IVDR, fiches de sécurité, certificats, alerte avant expiration |
| Sécurité d'approvisionnement | Stocks, sites de fabrication, produits de substitution : le plan contre les ruptures |
| Effectifs depuis les surfaces | Des surfaces et des fréquences aux heures, aux équivalents temps plein et au prix |
| Reprise du personnel | Coût de reprise chiffré depuis la liste du personnel fournie au DCE |

### Tous secteurs

| Module | Ce qu'il fait |
|---|---|
| Critère environnemental | Empreinte carbone de l'offre : transport, matériaux, base de l'ADEME, fiches FDES |
| Clause d'insertion | Heures d'insertion à réaliser et organisation pour les tenir |
| Remporte dans les outils Microsoft | Remporte installé dans SharePoint, Copilot et Office 365, sous le contrôle de la DSI |
| Analyse de PLU | Règles d'urbanisme applicables au projet, lues dans les pièces de la commune |

### Comment un module se construit

1. Vous choisissez la pièce qui vous coûte le plus : le lot à métrer, le bordereau, le cadre
   de réponse.
2. Vous réunissez deux ou trois dossiers déjà rendus, avec leurs plans, leurs prix et le
   résultat obtenu.
3. Le module refait ces dossiers ; votre équipe compare avec son propre chiffrage.
4. Le module est mis en service dans Remporte, sur vos appels d'offres suivants.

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
| Travail à plusieurs sur un même dossier | non | oui |
| Autorisations et accès par personne | non | oui |
| Agents autonomes | non, votre agent IA travaille avec vous | oui, sur les serveurs de Remporte |
| Amélioration continue à partir de vos corrections et de vos résultats | non | oui |
| Où le travail se fait | sur votre ordinateur, avec votre agent IA | en ligne |
| Où sont vos données | sur votre ordinateur ; votre agent IA envoie ce qu'il lit à son fournisseur de modèle | serveurs en France, modèles d'IA en Europe |
| Support | tickets GitHub | équipe Remporte, réponse sous 24 h |
| Compte | aucun | oui |
| Licence | MIT, code ouvert | logiciel propriétaire |

## Essayer

Un appel d'offres pilote est offert avant tout engagement.

Présentation et prise de rendez-vous : [le CLI appels d'offres et Remporte, le
logiciel](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=remporte-md&utm_content=essayer#aller-plus-loin).
