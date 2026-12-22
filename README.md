# Remporte CLI : gagnez du temps sur vos réponses à appels d'offres

<p align="center"><img src="https://raw.githubusercontent.com/Remporte-dev/remporte-appels-offres/main/docs/remporte-cli.png" alt="Remporte CLI : le CLI appels d'offres pour votre agent IA, du DCE au mémoire technique, avec Claude Code, Codex ou Gemini CLI" width="100%"></p>

<p align="center">
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/actions/workflows/tests.yml"><img src="https://github.com/Remporte-dev/remporte-appels-offres/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="https://pypi.org/project/remporte/"><img src="https://img.shields.io/pypi/v/remporte?color=1d2b50" alt="PyPI"></a>
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/LICENSE"><img src="https://img.shields.io/badge/licence-MIT-1d2b50" alt="Licence MIT"></a>
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-1d2b50" alt="Python 3.10+"></a>
</p>

<p align="center">
  <a href="#comment-ça-fonctionne-concrètement-"><b>Comment ça fonctionne</b></a> ·
  <a href="#le-parcours"><b>Le parcours</b></a> ·
  <a href="#ce-que-vous-recevez-à-la-fin"><b>Ce que vous recevez</b></a> ·
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/integrations.md"><b>Installation</b></a> ·
  <a href="#documentation"><b>Documentation</b></a>
  <br>
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/translations/english.md">English</a> ·
  <a href="https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/translations/spanish.md">Español</a>
</p>

Répertoire de skills (plugin ou CLI local) permettant à votre IA de vous accompagner dans vos
réponses à appels d'offres.

Si vous utilisez un outil IA généraliste seul pour répondre à vos appels d'offres, vous
risquez de rencontrer plusieurs problématiques liées aux contraintes de l'exercice : la
taille des documents, l'exposition de votre contexte entreprise, de vos outils, méthodes et
références internes, pour n'en citer que quelques-unes. Ce répertoire vise à apporter une
réponse à ces problèmes pour les entreprises qui se lancent dans la réponse aux appels
d'offres, et à servir de base à des projets plus ambitieux.

Un outil de [Remporte](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=readme&utm_content=entete),
le logiciel de réponse aux appels d'offres.

## Comment ça fonctionne concrètement ?

1. **Vous téléchargez ce plugin et le connectez à votre agent IA.** Demandez-lui de le faire :
   tout est documenté dans ce répertoire et pensé pour être installé en une demande.

   > « Installe Remporte CLI en suivant https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/integrations.md »

2. **Vous instanciez l'outil**, qui crée son répertoire de travail dédié sur votre
   ordinateur : « Mets Remporte en route ». Vous pouvez alors commencer à utiliser
   Remporte CLI.
3. **Pour répondre à un appel d'offres, donnez-lui la référence du DCE sur votre poste**, et
   il y répond : « Aide-moi à répondre à cet appel d'offres : ~/Téléchargements/DCE-voirie.zip ».

<details>
<summary><b>Ce qui se passe à l'installation</b></summary>

Votre agent vérifie d'abord qu'il peut lancer des commandes et lire et écrire des fichiers.
Puis il installe deux choses, chacune après votre accord :

- **l'outil `remporte`**, un petit programme téléchargé depuis PyPI. S'il manque `uv`, le
  composant qui l'installe, l'agent vous le propose aussi : il s'installe dans votre dossier
  personnel, sans droits administrateur ;
- **le plugin Remporte** dans votre agent : les skills qui lui donnent la méthode de réponse
  aux appels d'offres et, dans Claude Code, quatre sous-agents (lecture du DCE, rédaction,
  relecture, contrôle de cohérence).

Rien ne tourne en arrière-plan et aucun compte n'est créé : le plugin n'agit que lorsque vous
lui demandez quelque chose. Vous rouvrez ensuite votre agent pour qu'il le charge.

</details>

<details>
<summary><b>Ce qui se passe à la mise en route</b></summary>

« Mets Remporte en route » : l'agent vous accompagne une étape à la fois.

1. **L'espace de travail.** Il vous demande où le créer : `~/Remporte` par défaut, ou un
   dossier partagé avec votre équipe (Drive, SharePoint). Il y crée deux dossiers :

   ```
   Remporte/
     ressources/                vos documents et la fiche entreprise
       prix/                    vos tarifs fournisseurs et anciens bordereaux remplis
     DCEs/
       2026-05-mairie-voirie/   un dossier par appel d'offres
         dce/                   les pièces du DCE
         analyse/               une analyse par lot retenu
         chiffrage/             le chiffrage de chaque lot retenu
         reponse/               les pièces à remettre
   ```

2. **Vos documents.** Il vous demande de déposer dans `ressources/` ce qui sert à répondre :
   références de marchés (client, montant, année, contact), CV des personnes que vous mettez
   en avant, certifications, qualifications et assurances, anciens mémoires (gagnés de
   préférence), plaquette, chiffres d'affaires et effectifs. Word, PDF, Excel et texte sont
   lus ; un PDF scanné, votre agent le transcrit s'il sait lire les images.
3. **L'index.** Il indexe ces documents pour pouvoir y chercher, et vous dit combien de
   passages il a trouvés.
4. **La fiche entreprise.** Il la remplit à partir de vos documents : raison sociale, SIRET,
   chiffres d'affaires des trois derniers exercices, effectifs, références, CV,
   certifications. Chaque valeur cite son document source. Il vous montre ce qu'il a trouvé
   et ce qui manque ; vous dictez le reste ou ajoutez le document. Il n'invente rien : une
   valeur que vous ne donnez pas reste « à compléter ».

Tous les agents lisent cette fiche avant de travailler : elle alimente les DC1 et DC2, le
go/no-go et les moyens humains du mémoire. Chaque nouvel appel d'offres retrouve ainsi vos
preuves sans que vous ayez à les redonner.

</details>

Installation à la main, agent par agent : [guide d'installation](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/integrations.md).

> [!NOTE]
> **Avis de confidentialité.** Tout se passe sur votre ordinateur. Nous n'avons accès à aucune
> de vos données : l'outil ne renvoie aucune information vers nos serveurs. Seul votre agent
> IA transmet ce qu'il lit à son fournisseur de modèle, selon les conditions de votre
> abonnement. La confiance n'excluant pas le contrôle, nous vous invitons à auditer ce code
> avant de l'installer pour vous en convaincre. Détails : [données et confidentialité](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/PRIVACY.md).

---

## Le parcours

<p align="center"><img src="https://raw.githubusercontent.com/Remporte-dev/remporte-appels-offres/main/docs/remporte-parcours.png" alt="Le parcours en quatre temps. Lire le DCE : pièces et index, tri des lots, vous décidez des lots retenus. Analyser : analyse de chaque lot, questions à l'acheteur, vous décidez du go ou no-go. Préparer l'offre : vous décidez de vos prix et du mémoire, puis rédaction et relecture. Contrôler et remettre : DC1, DC2, DC4 et fichiers imposés, contrôle de cohérence, remise." width="100%"></p>

L'agent lit tout le DCE avant de vous poser la moindre question. Il vous présente ensuite
l'acheteur, l'objet, les lots avec son avis sur chacun et la date limite de remise, et vous
propose une date interne trois jours ouvrés avant.

| Étape | Ce que fait l'agent | Ce que vous obtenez |
|---|---|---|
| Pièces | Inventorie les pièces (RC, CCAP, CCTP, CRT, AE, BPU, DPGF…), signale celles qu'il ne peut pas lire et les formats imposés | `01-pieces.md` |
| Index et tri des lots | Résume chaque pièce, la range dans son lot ou dans les pièces communes, donne un avis sur chaque lot au regard de votre métier | `00-index.md`, `memoire/lots.json` |
| Choix des lots | Vous présente le marché et enregistre les lots que vous retenez, même quand il n'y en a qu'un | `memoire/rapport-lots.html` |
| Analyse par lot | Relève les critères pondérés, les pièces à remettre, les incohérences entre pièces et les questions à poser à l'acheteur, chaque point avec sa source dans le DCE | `analyse/lot-<id>.md` et `.json` |
| Go/no-go | Prépare la décision de répondre et la liste de ce qu'il faut réunir | `03-go-no-go.md` |
| Chiffrage | Remplit le bordereau de l'acheteur (BPU, DPGF, DQE) avec vos prix, sans toucher à sa trame ni à ses formules, puis contrôle les totaux | `reponse/` |
| Plan | Cale la trame du mémoire sur le cadre de réponse imposé, ou à défaut sur les critères du RC | `04-plan.md` |
| Rédaction | Écrit le mémoire section par section, avec les preuves tirées de vos documents | `sections/` |
| Relectures | Fait relire chaque étape par un agent qui ne l'a pas produite, puis le mémoire avec la grille de notation de l'acheteur | `relectures/`, `05-relecture.md` |
| Cohérence | Recoupe montants, délais, effectifs, sous-traitants et engagements d'une pièce à l'autre | `06-coherence.md` |
| Candidature et remise | Remplit DC1, DC2 et DC4 sur les formulaires officiels, prépare les fichiers imposés, liste ce que vous devez encore fournir ou signer | `candidature/valeurs.json`, `reponse/`, `export/` |

Le chiffrage peut passer avant le go/no-go si vous voulez le prix d'abord.

> [!IMPORTANT]
> Tant qu'une relecture signale un point bloquant, rien ne part chez l'acheteur.

## Ce qui reste votre décision

Les lots, le go/no-go, les prix, le choix de faire un mémoire et son plan. L'agent
recommande, vous décidez. Il ne fixe aucun prix : il reporte les vôtres et contrôle les
totaux.

Le mémoire n'est pas obligatoire. Une fois le prix arrêté, l'agent vous rappelle ce que le
règlement de la consultation en dit et vous laisse trancher.

## Ce que vous recevez à la fin

<table>
<tr>
<th align="left">Pour l'acheteur · <code>reponse/</code></th>
<th align="left">Pour vous · <code>export/</code></th>
</tr>
<tr>
<td valign="top">Tout ce qui part chez l'acheteur. Mémoire, bordereau de prix, acte d'engagement,
fichiers imposés, DC1, DC2, DC4. Pour un marché alloti, un dossier par lot retenu :
<code>reponse/Lot &lt;id&gt; - &lt;intitulé&gt;/</code>.</td>
<td valign="top">Vos documents de travail. <code>analyse.html</code> (analyse et go/no-go, lisibles par
un dirigeant), <code>feuille-de-route.html</code> (avancement, sections, trous à combler),
<code>dossier.html</code> et <code>matrice-conformite.xlsx</code> (chaque exigence et la section qui
la traite).</td>
</tr>
</table>

Le mémoire Word est produit par votre agent, avec ses propres outils, dans le modèle de
votre entreprise si vous lui en donnez un.

## Les cas particuliers

| Cas | Ce que fait l'agent |
|---|---|
| **Cadre de réponse imposé (CRT)** | Le mémoire reprend sa structure à l'identique. Quand les exigences sont numérotées, l'outil liste celles qu'aucune section ne traite encore. Un mémoire qui oublie une exigence perd des points sans que personne ne le remarque. |
| **Fichier Excel ou Word imposé** | L'agent répond dans le fichier de l'acheteur, sans changer sa structure ni ses formules. |
| **PDF scannés** | L'outil rend chaque page en image. Si votre agent sait lire les images, il les transcrit, et la pièce se lit et se cherche ensuite comme les autres. Il vous dit quelles pièces viennent d'un scan, pour que vous vérifiiez les montants sur l'original. |
| **Anciens formats `.doc` et `.xls`** | Lus comme les autres. Quand il faut les remplir, l'outil en fait une copie modifiable au format récent dans le dossier de remise. |
| **Limite de pages** | Repérée dans le DCE et rappelée à la rédaction. |
| **Soutenance orale** | Déroulé calé sur les critères, support dans le modèle de l'entreprise, questions probables de l'acheteur. |
| **Visuels** | Planning, organigramme, schéma de méthode, à insérer dans le mémoire. |
| **Marchés privés** | Analyse, plan, rédaction et relecture fonctionnent. Les DC1, DC2 et DC4 ne concernent que la commande publique. |

## Limites

- La recherche d'appels d'offres n'est pas couverte : l'outil part du DCE que vous avez déjà.
- Claude Code et Codex sont vérifiés à chaque modification sur macOS, Linux et Windows. Les
  autres agents reçoivent la même méthode mais n'ont pas tous été essayés en session réelle.

## Documentation

| Document | Pour qui | Contenu |
|---|---|---|
| [TOOLS.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/TOOLS.md) | celui qui veut savoir ce que l'agent a sous la main | compétences, sous-agents, commandes du CLI, guides de méthode |
| [README-TECH.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/README-TECH.md) | celui qui installe, audite ou modifie l'outil | fonctionnement interne, fichiers écrits, sécurité, dépendances embarquées, publication |
| [docs/integrations.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/integrations.md) | celui qui installe | installation et mise à jour, agent par agent |
| [PRIVACY.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/PRIVACY.md) | votre DSI, votre direction | ce que deviennent vos données |
| [CONTRIBUTING.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/CONTRIBUTING.md) | celui qui veut contribuer | contributeurs et règles de contribution |
| [REMPORTE.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/REMPORTE.md) | les équipes qui répondent souvent | ce que Remporte, le logiciel, ajoute au CLI |
| [AGENTS.md](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/AGENTS.md) | les agents IA et les contributeurs qui modifient le dépôt | règles de documentation |
| [English](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/translations/english.md), [Español](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/translations/spanish.md) | lecteurs non francophones | ce README traduit |

## Une question, un blocage ?

- **Le tutoriel du CLI**, pas à pas : [remporte.fr/outils/agent-ia/tutoriel](https://remporte.fr/outils/agent-ia/tutoriel/?utm_source=github&utm_medium=readme&utm_content=aide). Il
  est en construction : des tutoriels vidéo sont en préparation.
- **Par mail** : contributeurs@open.remporte.fr. Indiquez votre agent, votre système (Windows,
  macOS ou Linux) et le message affiché.
- **Sur GitHub** : ouvrez une [issue](https://github.com/Remporte-dev/remporte-appels-offres/issues), sans DCE réel ni document d'entreprise.

## Licence

[MIT](https://github.com/Remporte-dev/remporte-appels-offres/blob/main/LICENSE). © Flowt (Remporte).
