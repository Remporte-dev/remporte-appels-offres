# Remporte CLI : fonctionnement technique

<p align="center">
  <a href="README.md">Accueil</a> ·
  <a href="TOOLS.md">Outils</a> ·
  <strong>Fonctionnement technique</strong> ·
  <a href="docs/integrations.md">Installation</a> ·
  <a href="PRIVACY.md">Confidentialité</a> ·
  <a href="CONTRIBUTING.md">Contribuer</a>
</p>

[Fichiers écrits](#les-fichiers-écrits) · [Sécurité](#sécurité) · [Sorties et codes retour](#sorties-et-codes-retour) · [Dépendances](#dépendances-embarquées) · [Plugin et archives](#plugin-et-archives)

Ce document décrit comment l'outil est construit : partage du travail entre le CLI et
l'agent, fichiers écrits, lecture des pièces, sécurité, dépendances embarquées, tests et
publication. Le parcours vu par l'utilisateur est dans le [README](README.md), la liste des
outils dans [TOOLS.md](TOOLS.md).

## Principes

- **Le CLI ne raisonne pas, l'agent n'improvise pas.** Le CLI fait sans modèle tout ce qui
  peut l'être : décompression, conversion en texte, classement des pièces, recherche,
  validation des fichiers structurés, contrôle de couverture, remplissage des formulaires
  officiels, mise en page. L'agent garde la lecture, le jugement et l'écriture, et suit la
  méthode des compétences et des guides.
- **Aucun appel réseau.** Le CLI n'ouvre aucune connexion : ni télémétrie, ni mesure
  d'utilisation, ni compte, ni clé. Seule l'installation télécharge le paquet depuis PyPI et
  le plugin depuis GitHub.
- **Rien ne tourne tout seul.** Le plugin ne contient ni hook, ni serveur MCP, ni processus
  en tâche de fond. Il ne fait rien tant que l'agent n'appelle pas une commande.
- **Une seule source pour la méthode.** Les compétences (`plugin/skills/`) et leurs
  procédures (`plugin/references/`) servent à toutes les plateformes ; les archives par
  agent sont générées depuis cette source.
- **Des sorties lisibles par une machine.** Chaque commande accepte `--json` et rend alors
  un objet JSON unique sur la sortie standard.

## Organisation du dépôt

```
src/remporte/          le CLI (Python)
  guides/              méthode servie par `remporte guide`
  gabarits/            fichiers posés dans l'espace et dans chaque dossier de réponse
  cerfa/               formulaires officiels DC1, DC2, DC4 vierges et leur carte de champs
  kit_charte/          feuilles de style et polices des pages HTML
plugin/                le plugin, commun à Claude Code et Codex
  skills/              les douze compétences
  references/          les procédures partagées entre compétences
  agents/              les quatre sous-agents Claude Code
  .claude-plugin/, .codex-plugin/, plugin.json   manifestes
.claude-plugin/, .agents/plugins/   catalogues Claude Code et Codex
scripts/               construction des archives et installation des compétences portables
tests/                 tests automatiques
docs/                  guide d'installation par agent, image du README
  translations/        README traduit : english.md, spanish.md
releases/vX.Y.Z/       archives publiées pour chaque version
AGENTS.md              règles de documentation, lues par les agents qui modifient le dépôt
CLAUDE.md              renvoi vers AGENTS.md pour Claude Code
```

<details>
<summary>Modules du CLI</summary>

| Module | Rôle |
|---|---|
| `cli.py` | Interface en ligne de commande, sorties texte et JSON, codes retour |
| `travail.py` | Espace de travail (`ressources/`, `DCEs/`), repéré par le fichier `.remporte-espace` |
| `espace.py` | Dossier de réponse : création, état d'avancement, recherche du dossier courant |
| `lecture.py` | Décompression des archives et conversion des pièces en texte |
| `inventaire.py` | Classement des pièces par type et indice |
| `recherche.py` | Index et recherche plein texte du DCE et de la base entreprise |
| `lots.py` | Tri des pièces par lot, choix des lots, rapport des lots |
| `cadre.py` | Extraction du cadre de réponse imposé et contrôle de couverture |
| `formats.py` | Contraintes de forme trouvées dans le DCE |
| `livraison.py` | Dossier de remise du marché ou d'un lot |
| `conversion.py` | Copie modifiable d'une pièce `.doc` ou `.xls` |
| `transcription.py` | Pages des PDF scannés rendues en PNG, transcription enregistrée comme texte |
| `candidature.py` | Préparation et remplissage des DC1, DC2, DC4 |
| `export.py` | `dossier.html`, documents de travail, matrice de conformité |
| `charte.py` | Mise en page HTML d'un markdown |
| `ecritures.py` | Écriture des fichiers avec sauvegarde des originaux |
| `chemins.py` | Diagnostics propres aux systèmes de fichiers (chemins trop longs sous Windows) |

</details>

## Les fichiers écrits

### L'espace de travail

`remporte espace`

```
<espace>/
  AGENTS.md, CLAUDE.md, GEMINI.md   consignes de l'agent pour l'espace
  .remporte-espace                  repère de l'espace
  ressources/                       documents de l'entreprise, fiche-entreprise.md
    .index/                         index de recherche de la base entreprise, images et
                                    transcriptions des documents scannés
  DCEs/<appel d'offres>/            un dossier de réponse par consultation
```

Les commandes repèrent l'espace en remontant depuis le répertoire courant. Hors d'un
espace, la base entreprise est indexée dans `~/.remporte/base/` ; la variable
d'environnement `REMPORTE_BASE` désigne un autre emplacement.

### Le dossier de réponse

`remporte init`

```
<dossier>/
  AGENTS.md, CLAUDE.md, GEMINI.md   consignes de l'agent pour ce dossier
  00-index.md, 01-pieces.md, 03-go-no-go.md, 04-plan.md, 05-relecture.md, 06-coherence.md
  dce/                 pièces du DCE, décompressées
  memoire/             lots.json, rapport-lots.html
  analyse/             lot-<id>.md et lot-<id>.json par lot retenu
  sections/            le mémoire, une section par fichier
  relectures/          relecture de chaque étape
  candidature/         valeurs.json des DC1, DC2, DC4
  reponse/             pièces à remettre ; un sous-dossier par lot si le marché est alloti
  export/              documents de travail
  .remporte/           etat.json, texte/ (pièces converties), index.sqlite,
                       pages/ (images des PDF scannés), transcriptions/
```

Une étape écrite dans un gabarit markdown est faite quand il ne reste plus aucun marqueur
`<!-- à remplir -->`. `remporte etat` lit ces marqueurs et les fichiers JSON pour dire où en
est le dossier.

**Écriture des fichiers.** Les commandes qui produisent plusieurs fichiers les préparent
d'abord, sauvegardent les originaux qu'elles vont remplacer, puis les publient ensemble.
Un fichier que l'utilisateur a rempli n'est jamais écrasé sans demande explicite :
`init --forcer` réindexe sans toucher aux fichiers remplis, `candidature preparer` ne
remplace jamais `valeurs.json`, `candidature remplir` exige `--remplacer`.

## Lecture des pièces

| Format | Lu avec |
|---|---|
| PDF | `pypdfium2` |
| Word `.docx` | `python-docx` |
| Word `.doc` | `olefile` |
| Excel `.xlsx`, `.xlsm` | `openpyxl` |
| Excel `.xls` | `xlrd` |
| OpenDocument `.odt`, `.ods` | `odfpy` |
| PowerPoint `.pptx`, CSV, texte, markdown | bibliothèque standard |

- **Lignes masquées d'un bordereau.** Au relevé des postes (`chiffrage preparer`), une ligne
  masquée, filtrée ou repliée dans un plan est lue dans les balises `<row>` de l'onglet, par
  blocs et seulement jusqu'à la dernière ligne du relevé, sans ralentir la lecture des
  valeurs. Seuls `.xlsx` et `.xlsm` sont couverts : `.xls`, `.ods` et `.csv` ne signalent
  aucune ligne masquée.
- **Archives.** Un zip est décompressé, y compris les zips imbriqués, jusqu'à cinq niveaux.
- **Pièces scannées.** Un PDF qui rend moins de 50 caractères par page est signalé « à
  transcrire ». L'outil ne fait pas de reconnaissance de caractères : `remporte transcription
  preparer` rend les pages en PNG (150 dpi, plus grand côté borné à 2 000 pixels, 50 images
  par appel, écrites avec la bibliothèque standard), l'agent les lit s'il est multimodal et
  écrit le markdown, `remporte transcription enregistrer` en fait le texte de la pièce. Une
  transcription est conservée à part et reprise à chaque réinitialisation et réindexation ;
  elle ne remplace jamais un texte extrait du fichier.
- **Pièces longues.** Au-delà de 30 000 caractères, `remporte lire` rend d'abord le sommaire
  de la pièce, puis la page demandée.
- **Classement.** Chaque pièce reçoit un type (RC, CCAP, CCTP, CRT, AE, BPU, DPGF…) d'après
  son nom, puis, à défaut, d'après les 800 premiers caractères de son texte. Des motifs, pas
  de modèle.
- **Recherche.** Le texte est découpé en passages d'environ 1 200 caractères et indexé dans
  SQLite FTS5 (bibliothèque standard), accents ignorés. Même moteur pour le DCE et pour la
  base entreprise.
- **Cadre de réponse.** Deux voies : les paragraphes d'un style dédié dans le Word de
  l'acheteur, puis les phrases « le candidat… » dans le texte. Sous trois exigences
  trouvées, le cadre est jugé inexploitable et l'agent travaille sur les critères du RC.
- **Conversion `.doc` et `.xls`.** `remporte convertir` utilise LibreOffice s'il est
  installé sur le poste, pour une copie fidèle. Sinon, il recopie les valeurs d'un `.xls`
  (sans les formules) ou le texte d'un `.doc` (sans mise en page) et dit ce qui est perdu.

## Sécurité

Un DCE vient d'un tiers : ses fichiers ne doivent rien pouvoir exécuter ni faire sortir du
poste.

- **Décompression bornée** : 2 Go et 20 000 fichiers au plus, cinq niveaux d'imbrication.
  Les entrées qui tentent de sortir du dossier cible (zip slip) et les liens symboliques
  sont ignorés.
- **Conversion bornée** : 500 000 cellules par classeur, 3 000 pages par PDF.
- **Consignes cachées neutralisées** : un `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`,
  `copilot-instructions.md` ou un dossier caché (`.claude/`, `.codex/`…) apporté par le DCE
  est renommé avant que l'agent ne travaille dans le dossier. Son contenu reste lisible
  comme une pièce, mais l'agent ne le prend pas pour ses consignes.
- **Pages HTML sans contenu actif** : le markdown est converti sans HTML brut, chaque page
  porte une politique de sécurité de contenu, et ne charge aucune ressource réseau.
- **Matrice Excel sans formule** : un texte venu du DCE qui commence par `=` ne devient pas
  une formule.

Signaler une faille : contact@remporte.fr, pas dans une issue publique.

## Sorties et codes retour

- Sortie texte lisible par défaut ; `--json` pour un objet JSON unique sur la sortie
  standard. Une erreur sort aussi en JSON, `{"ok": false, "erreur": "…"}`, avec un
  code retour non nul.
- La console est forcée en UTF-8, y compris sous Windows, et les noms de fichiers d'un zip
  sans marque UTF-8 sont relus en UTF-8, avec repli sur le CP437.

| Code retour | Signification |
|---|---|
| `0` | Succès |
| `1` | Erreur d'usage |
| `2` | Dossier de réponse introuvable |

## Dépendances embarquées

Python 3.10 ou plus récent. Toutes les dépendances sont sous licence permissive.

| Paquet | Licence | Sert à |
|---|---|---|
| `pypdfium2` | BSD-3-Clause, Apache-2.0 (embarque PDFium) | lire les PDF |
| `python-docx` | MIT | lire et remplir les Word, dont les DC1, DC2, DC4 |
| `openpyxl` | MIT | lire les Excel récents, écrire la matrice de conformité |
| `xlrd` | BSD | lire les Excel `.xls` |
| `olefile` | BSD | lire les Word `.doc` |
| `odfpy` | au choix Apache-2.0, GPL ou LGPL ; utilisé sous Apache-2.0 | lire les OpenDocument |
| `markdown` | BSD-3-Clause | convertir le markdown en HTML |

Dépendances indirectes : `lxml` (BSD-3-Clause), `typing-extensions` (PSF-2.0) par
`python-docx` ; `et-xmlfile` (MIT) par `openpyxl` ; `defusedxml` (PSF) par `odfpy`.

**Embarqué dans le paquet** :

- formulaires officiels vierges DC1 (2019), DC2 (2023), DC4 (2023), et `cartes.json`, qui
  situe chaque champ dans le XML du formulaire ;
- polices Inter et JetBrains Mono (SIL Open Font License), intégrées aux pages HTML ;
- gabarits markdown des étapes, de la fiche entreprise et des consignes d'agent ;
- guides de méthode.

**Facultatif, hors du paquet** : LibreOffice, utilisé par `remporte convertir` s'il est
présent.

**Pour le développement** : `pytest`, `pyyaml`. Construction du paquet : `hatchling`.

## Plugin et archives

Le plugin (`plugin/`) sert tel quel à Claude Code et à Codex, chacun avec son manifeste. Il
ne contient pas le CLI : il vérifie sa présence avec `remporte --version` et propose son
installation après accord de l'utilisateur.

Les archives des autres agents sont générées depuis la même source.

- L'archive Claude contient les douze compétences et les quatre sous-agents ; l'archive
  OpenAI, les compétences sans les sous-agents.
- Les archives autonomes (Gemini, Hermes, OpenClaw, Pi, portable) préfixent chaque
  compétence par `remporte-` et copient ses procédures dans son propre `references/` : une
  compétence se copie seule.
- Les paquets cloud (Muse, ChatGPT Work) ajoutent le CLI de la même version et un
  `DEMARRAGE.md` ; ils refusent un CLI d'une autre version.
- Les scripts refusent d'écraser une archive existante et n'installent rien.
  `scripts/install_skills.py` n'écrit dans le dossier de compétences d'un agent qu'avec
  `--apply`, et refuse d'écraser une compétence déjà présente.

### Archives Claude et OpenAI

```bash
uv run python scripts/package_plugin.py --platform claude --output dist/remporte-claude.zip
uv run python scripts/package_plugin.py --platform openai --output dist/remporte-openai.zip
```

### Archives autonomes

```bash
uv run python scripts/package_skills.py --platform gemini --output dist/remporte-gemini.zip
uv run python scripts/package_skills.py --platform hermes --output dist/remporte-hermes.zip
uv run python scripts/package_skills.py --platform openclaw --output dist/remporte-openclaw.zip
uv run python scripts/package_skills.py --platform pi --output dist/remporte-pi.zip
uv run python scripts/package_skills.py --platform portable --output dist/remporte-portable.zip
```

### Paquets cloud

```bash
uv build --wheel --out-dir dist/cli
uv run python scripts/package_cloud.py --platform muse --wheel dist/cli/remporte-<version>-py3-none-any.whl --output dist/remporte-muse.zip
uv run python scripts/package_cloud.py --platform chatgpt-work --wheel dist/cli/remporte-<version>-py3-none-any.whl --output dist/remporte-chatgpt-work.zip
```

## Tests et intégration continue

```bash
uv run pytest -q
```

À chaque push sur `main` et à chaque pull request, GitHub Actions :

- lance les tests sous macOS, Linux et Windows, avec Python 3.10 et 3.13 ;
- installe réellement l'outil, crée et lit un dossier de réponse, puis installe le plugin
  dans Claude Code et dans Codex, sur les trois systèmes.

Une pull request qui ne modifie que la documentation (`README.md`, `README-TECH.md`,
`TOOLS.md`, `CONTRIBUTING.md`, `AGENTS.md`, `PRIVACY.md`, `REMPORTE.md`, `docs/`) garde ses
neuf contrôles, mais un seul travaille : la série complète sous Linux avec Python 3.13, qui
porte les tests de la documentation. Les huit autres répondent sans rien lancer. Dès qu'un
autre fichier est touché, `plugin/` et `src/` compris, tout se lance.

Les tests couvrent aussi le format des compétences pour chaque plateforme, les références
après copie isolée, les conflits d'installation, la cohérence entre le CLI et les
compétences, et l'absence de tout nom de client dans le dépôt.

## Publication

1. Monter la version dans `pyproject.toml`, dans les trois manifestes du plugin et dans la
   phrase « Remporte CLI X.Y.Z ou plus récent » des compétences (un test le vérifie).
2. Pousser l'étiquette `vX.Y.Z` sur `main` : `publication.yml` vérifie que l'étiquette
   correspond au paquet, relance les tests et publie sur PyPI par publication de confiance.
3. Créer la release GitHub avec les archives de `releases/vX.Y.Z/`, chacune aussi copiée
   sans numéro de version, pour que les liens `releases/latest/download/` restent stables.
