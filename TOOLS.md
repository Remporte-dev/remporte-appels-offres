# Les outils intégrés

<p align="center">
  <a href="README.md">Accueil</a> ·
  <strong>Outils</strong> ·
  <a href="README-TECH.md">Fonctionnement technique</a> ·
  <a href="docs/integrations.md">Installation</a> ·
  <a href="PRIVACY.md">Confidentialité</a> ·
  <a href="CONTRIBUTING.md">Contribuer</a>
</p>

[Compétences](#1-les-compétences) · [Sous-agents](#2-les-sous-agents) · [Commandes du CLI](#3-les-commandes-du-cli) · [Guides de méthode](#4-les-guides-de-méthode) · [Économiser son abonnement](#économiser-son-abonnement)

Ce que votre agent a sous la main quand il prépare une réponse avec Remporte. Vous n'avez
rien à retenir ici : l'agent choisit l'outil. Ce document sert à savoir ce qu'il sait faire,
et à vérifier ce qu'il a fait.

Quatre familles d'outils :

1. les [**compétences**](#1-les-compétences), qui donnent la méthode à l'agent ;
2. les [**sous-agents**](#2-les-sous-agents), à qui l'agent confie une tâche précise (Claude Code seulement) ;
3. les [**commandes du CLI**](#3-les-commandes-du-cli) `remporte`, qui font sans modèle tout ce qui peut l'être ;
4. les [**guides de méthode**](#4-les-guides-de-méthode), que l'agent lit au moment de chaque étape.

Le fonctionnement interne de ces outils est décrit dans [README-TECH.md](README-TECH.md).

## 1. Les compétences

Douze compétences, livrées dans le plugin Claude Code et Codex et dans les archives des
autres agents. Dans les archives autonomes (Gemini CLI, Hermes, OpenClaw, Pi, archive
portable), chaque nom prend le préfixe `remporte-` : `remporte-repondre-ao`, `remporte-init`…

| Compétence | Quand l'agent s'en sert |
|---|---|
| `repondre-ao` | **La porte d'entrée.** Un DCE à traiter, un dossier à reprendre, un lot choisi, une pièce à produire : elle reconnaît la demande et oriente vers la bonne méthode |
| `init` | Mise en route, une fois par environnement : vérifie l'outil, indexe les documents de l'entreprise, construit la fiche entreprise |
| `lecture-dce` | Index du DCE, tri des lots, choix des lots par l'utilisateur, analyse de chaque lot retenu avec ses questions à l'acheteur |
| `memoire-technique` | Mémoire sans cadre imposé : plan calé sur les critères pondérés du RC, rédaction, relecture, document Word dans le modèle de l'entreprise |
| `cadre-reponse` | Mémoire dans le cadre de réponse technique (CRT) de l'acheteur : structure reprise à l'identique, chaque exigence traitée, couverture vérifiée |
| `redaction-section` | Une section du mémoire, à partir du plan, du DCE et des preuves de l'entreprise |
| `relecture-ao` | Relecture par un agent qui n'a pas écrit : le mémoire avec la grille de l'acheteur, une étape avant la suivante, ou le dossier entier avant la remise |
| `chiffrage` | Bordereau de prix (BPU, DPGF, DQE) rempli dans le fichier de l'acheteur avec les prix de l'utilisateur, totaux et acte d'engagement contrôlés |
| `fichier-impose` | Questionnaire, annexe ou tout fichier Excel ou Word de l'acheteur, rempli sans toucher à sa structure ni à ses formules |
| `candidature` | DC1, DC2 et DC4 remplis depuis la fiche entreprise, liste des pièces à fournir (attestations, K-bis, assurance) |
| `visuels` | Planning, organigramme, schéma de méthode, dans le modèle de l'entreprise |
| `soutenance` | Soutenance orale : déroulé calé sur les critères, support PowerPoint, questions probables de l'acheteur |

Pour appeler une compétence par son nom :

| Agent | Porte d'entrée | Mise en route |
|---|---|---|
| Claude Code | `/remporte:repondre-ao` | `/remporte:init` |
| Codex | `$remporte:repondre-ao` | `$remporte:init` |
| Hermes | `/remporte-repondre-ao` | `/remporte-init` |
| Pi | `/skill:remporte-repondre-ao` | `/skill:remporte-init` |
| Gemini CLI, OpenClaw | « Utilise la compétence remporte-repondre-ao » | « Utilise la compétence remporte-init » |

Les procédures partagées par plusieurs compétences sont dans
[`plugin/references/`](plugin/references/) : lecture du DCE, rédaction d'une section,
relecture du mémoire, relecture d'une étape, contrôle de cohérence du dossier.

## 2. Les sous-agents

Quatre sous-agents, livrés dans le plugin Claude Code. Ils servent à lire une seule fois les
pièces volumineuses, à rédiger en parallèle et à faire relire par un agent qui n'a pas
écrit. Dans les autres agents, la porte d'entrée confie ces tâches à un sous-agent générique
quand la plateforme en propose un, ou l'agent les fait lui-même dans le même ordre.

| Sous-agent | Rôle | Écrit |
|---|---|---|
| `lecteur-dce` | Lit RC, CCAP, CCTP, CRT et annexes pour toute l'équipe. Un appel pour l'index et le tri des lots, puis un appel par lot retenu | `00-index.md`, `memoire/lots.json`, `analyse/lot-<id>.md` et `.json` |
| `redacteur-section` | Rédige une section du mémoire. Un appel par section ; plusieurs tournent en parallèle | `sections/<section>.md` |
| `relecteur` | Relit sans l'avoir produit le mémoire terminé, avec la grille de l'acheteur, ou une étape avant que la suivante ne parte. Ne modifie rien | `05-relecture.md`, `relectures/<étape>.md` |
| `controleur-coherence` | Recoupe le dossier entier avant la remise : mémoire, bordereau, AE, DC1, DC2, DC4, planning. Ne modifie rien | `06-coherence.md` |

## 3. Les commandes du CLI

Ces commandes sont les outils de l'agent : c'est lui qui les lance. Vous pouvez les utiliser
vous-même, dans un terminal.

**Options communes.** `--json` rend un objet JSON unique sur la sortie standard, pour qu'un
agent le lise sans ambiguïté. `--dossier CHEMIN` désigne le dossier de réponse ; sans elle,
la commande le trouve en remontant depuis le répertoire courant.

### Espace de travail et base de l'entreprise

| Commande | Rôle | Options |
|---|---|---|
| `remporte espace [CHEMIN]` | Créer l'espace de travail : `ressources/` et `DCEs/` | `--json` |
| `remporte base indexer [DOSSIER]` | Convertir et indexer les documents de l'entreprise (par défaut `ressources/`) ; liste les PDF scannés à transcrire | `--json` |
| `remporte base chercher "<termes>"` | Chercher dans les documents de l'entreprise | `--limite N`, `--json` |
| `remporte fiche` | Lire la fiche entreprise que consultent tous les agents | `--creer` (depuis le gabarit, si elle n'existe pas), `--json` |

### Base des prix de l'entreprise

| Commande | Rôle | Options |
|---|---|---|
| `remporte prix apercu <FICHIER>` | Montrer les onglets et les premières lignes d'un tarif ou d'un ancien bordereau, avant de l'importer | `--lignes N`, `--json` |
| `remporte prix importer <FICHIER>` | Importer un tarif fournisseur ou un ancien bordereau rempli ; chaque prix garde sa source (fichier, onglet, ligne) | `--correspondance FICHIER`, `--tout`, `--json` |
| `remporte prix etat` | Fichiers importés, nombre de prix, tarifs anciens ou modifiés depuis leur import | `--json` |
| `remporte prix chercher "<texte>"` | Chercher un prix de l'entreprise, avec sa source | `--unite`, `--reference`, `--fournisseur`, `--nature`, `--limite N`, `--json` |

### Dossier de réponse

| Commande | Rôle | Options |
|---|---|---|
| `remporte init <DCE>` | Créer un dossier de réponse depuis un zip ou un dossier | `--dossier`, `--forcer` (réindexer sans toucher aux fichiers déjà remplis), `--json` |
| `remporte etat` | Avancement, lot par lot, et prochaine étape | `--dossier`, `--json` |
| `remporte guide [ÉTAPE]` | Méthode d'une étape ; sans argument, la liste des guides | |

### Lecture du DCE

| Commande | Rôle | Options |
|---|---|---|
| `remporte pieces` | Inventaire des pièces : type, indice, pièces illisibles | `--dossier`, `--json` |
| `remporte lire <FRAGMENT>` | Texte d'une pièce désignée par un morceau de son nom ; sommaire si elle est longue | `--page N` (PDF), `--tout`, `--dossier`, `--json` |
| `remporte chercher "<termes>"` | Retrouver un passage dans tout le DCE, accents ignorés | `--limite N`, `--dossier`, `--json` |
| `remporte formats` | Contraintes de forme trouvées dans le DCE : soutenance, limite de pages, classeur ou cadre Word à compléter, chacune avec sa source | `--dossier`, `--json` |
| `remporte cadre [FRAGMENT]` | Trame du cadre de réponse imposé (par défaut la pièce classée CRT) | `--couverture` (exigences numérotées qu'aucune section ne cite), `--dossier`, `--json` |

### Lots

| Commande | Rôle | Options |
|---|---|---|
| `remporte lots enregistrer` | Valider le tri des pièces par lot écrit par l'agent et compléter l'inventaire | `--dossier`, `--json` |
| `remporte lots choisir` | Enregistrer les lots retenus et préparer leur analyse | `--lots "1,3"`, `--par "<nom>"`, `--dossier`, `--json` |
| `remporte lots rapport` | Page de synthèse des lots et des questions à l'acheteur | `--ouvrir` (dans le navigateur), `--dossier`, `--json` |

### Pièces à remettre

| Commande | Rôle | Options |
|---|---|---|
| `remporte livraison dossier` | Trouver ou créer le dossier de remise du marché, ou d'un lot | `--lot ID`, `--dossier`, `--json` |
| `remporte livraison controler` | Contrôler le dossier de remise avant le dépôt, sans ouvrir aucune pièce ni rien modifier : pièces exigées présentes (par leur nom exact), tailles, extensions admises, fichiers parasites et verrous d'Office signalés (jamais supprimés), liens symboliques non suivis | `--lot ID`, `--taille-max MO`, `--taille-totale-max MO`, `--formats EXT,EXT`, `--piece NOM` (à répéter), `--dossier`, `--json` |
| `remporte convertir <FICHIER>` | Copie modifiable (`.xlsx`, `.docx`) d'une pièce `.xls` ou `.doc` à remplir, dans le dossier de remise | `--lot ID`, `--sortie CHEMIN`, `--json` |
| `remporte candidature preparer` | Créer `candidature/valeurs.json`, une entrée par formulaire ; jamais remplacé s'il existe | `--dossier`, `--json` |
| `remporte candidature remplir` | Écrire DC1, DC2 et, s'il y a sous-traitance, DC4 dans le dossier de remise | `--lot ID`, `--remplacer`, `--dossier`, `--json` |

### Chiffrage d'un lot

| Commande | Rôle | Options |
|---|---|---|
| `remporte chiffrage preparer` | Relever les postes du bordereau de l'acheteur (BPU, DPGF, DQE) | `--lot ID`, `--bordereau FICHIER`, `--correspondance FICHIER`, `--dossier`, `--json` |
| `remporte chiffrage controler` | Contrôler les prix retenus, calculer chaque ligne et le total ; bloque sur un poste sans prix, un prix à 0 €, une provision ou un prix imposé non acceptés par l'utilisateur | `--lot ID`, `--dossier`, `--json` |
| `remporte chiffrage classeur` | Écrire le classeur de chiffrage (paramètres, détail des prix avec leur source, bordereau, hypothèses, journal) et les questions à l'acheteur | `--lot ID`, `--dossier`, `--json` |
| `remporte chiffrage verifier <FICHIER>` | Comparer la copie remplie de la pièce de l'acheteur au classeur, sans rien modifier | `--lot ID`, `--correspondance FICHIER`, `--dossier`, `--json` |

### PDF scannés

| Commande | Rôle | Options |
|---|---|---|
| `remporte transcription preparer <FRAGMENT>` | Rendre les pages d'un PDF en images PNG, que l'agent lit pour écrire la transcription ; au plus 50 par appel | `--pages "1-5,8"`, `--base` (document de l'entreprise), `--dossier`, `--json` |
| `remporte transcription enregistrer <FRAGMENT> <FICHIER.md>` | Enregistrer la transcription comme texte de la pièce : elle se lit, se cherche et figure dans l'inventaire ; refusé sur une pièce qui a déjà un vrai texte | `--base`, `--dossier`, `--json` |

### Mise en page

| Commande | Rôle | Options |
|---|---|---|
| `remporte exporter` | Produire `dossier.html`, `analyse.html`, `feuille-de-route.html` et `matrice-conformite.xlsx` | `--formats html,analyse,feuille,matrice`, `--dossier`, `--json` |
| `remporte html <FICHIER.md>` | Mettre n'importe quel markdown en page HTML | `-o FICHIER.html`, `--json` |

`remporte --help` et `remporte <commande> --help` donnent la liste à jour.

## 4. Les guides de méthode

`remporte guide <nom>` affiche la méthode d'une étape. L'agent la lit au moment où il en a
besoin, plutôt que de tout charger au départ.

**Les étapes du dossier**, dans l'ordre : `pieces`, `analyse`, `go-no-go`, `plan`,
`redaction`, `relecture`, `export`.

**Selon le dossier :**

| Guide | Sujet |
|---|---|
| `livrables` | Quel livrable, quelle méthode. À lire en premier |
| `formats` | Limite de pages, fichier imposé, soutenance |
| `cadre-reponse` | Répondre dans le cadre de réponse technique de l'acheteur |
| `prix` | Importer les tarifs et anciens bordereaux de l'entreprise, puis y chercher ses prix |
| `chiffrage` | Remplir un bordereau de prix (BPU, DPGF, DQE) |
| `excel` | Répondre dans un fichier Excel ou Word imposé |
| `candidature` | DC1, DC2, DC4 |
| `visuels` | Planning, organigramme, schémas |
| `soutenance` | Support préparé sur les fichiers de l'entreprise |
| `style` | Écrire comme l'entreprise parle de son métier |
| `modeles` | Puissance de modèle utile à chaque tâche, et quand confier une tâche à un modèle léger |
| `transcription` | Lire un PDF scanné à partir des images de ses pages |

## Économiser son abonnement

- Une pièce longue se lit par son sommaire, puis page par page : sur un CCTP réel de
  523 000 caractères, le sommaire en fait 13 900.
- Les gros documents sont lus une seule fois, par un sous-agent, qui écrit un index que
  réutilisent toutes les étapes suivantes. Seuls les lots retenus sont analysés.
- `remporte guide modeles` indique la puissance de modèle utile à chaque étape. Un modèle de
  milieu de gamme suffit pour lire et rédiger ; la relecture et le go/no-go gagnent à un
  modèle plus fort.
