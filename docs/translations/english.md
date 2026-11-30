# Remporte CLI: answer French public tenders with your AI agent

*English translation of the [README](../../README.md). The French version is the reference.
The method, the skills and every document the tool produces are in French.*

Remporte CLI helps your AI agent (Claude Code, Codex, Gemini CLI, Pi…) prepare a bid for a
French public procurement contract (*marché public*): reading the tender documents (*DCE*),
choosing the lots, analysis, go/no-go, pricing, technical proposal (*mémoire technique*),
reviews, consistency check, and the official *DC1*, *DC2* and *DC4* application forms. Free,
open source, no account needed.

You hand the *DCE* to your agent and ask, in French: « Aide-moi à répondre à cet appel
d'offres » (help me answer this tender). There is no command to type. The agent reads every
document, follows a method written by people who answer tenders, asks you to decide at the
moments that matter, and produces a bid that you review before submitting it.

A tool by [Remporte](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=readme&utm_content=english),
the tender response software.

---

## The workflow

```mermaid
flowchart LR
    DCE[DCE.zip] --> P[documents and index] --> T[lot sorting]
    T --> C{you choose<br/>the lots}
    C --> A[analysis of each lot<br/>and questions for the buyer]
    A --> G{go / no-go}
    G -->|go| CH[pricing<br/>with your prices]
    CH --> M{proposal?}
    M -->|yes| PL[outline] --> R[drafting] --> RL[review]
    M -->|no| AP[other documents]
    RL --> AP
    AP --> CO[consistency check] --> E[submission]
    B[(your documents<br/>ressources/)] -.-> R
```

The agent reads the whole *DCE* before asking you anything. It then presents the buyer, the
purpose of the contract, the lots with its opinion on each, and the submission deadline, and
suggests an internal deadline three working days earlier.

| Step | What the agent does | What you get |
|---|---|---|
| Documents | Lists the documents (*RC* consultation rules, *CCAP* and *CCTP* administrative and technical specifications, *CRT* response framework, *AE* commitment form, *BPU* and *DPGF* price schedules…), flags those it cannot read and the formats the buyer imposes | `01-pieces.md` |
| Index and lot sorting | Summarises each document, assigns it to its lot or to the common documents, gives an opinion on each lot in light of your trade | `00-index.md`, `memoire/lots.json` |
| Choosing the lots | Presents the contract and records the lots you choose, even when there is only one | `memoire/rapport-lots.html` |
| Analysis per lot | Lists the weighted award criteria, the documents to submit, inconsistencies between documents and the questions to ask the buyer, each point with its source in the *DCE* | `analyse/lot-<id>.md` and `.json` |
| Go/no-go | Prepares the decision to bid and the list of what you need to gather | `03-go-no-go.md` |
| Pricing | Fills the buyer's price schedule (*BPU*, *DPGF*, *DQE*) with your prices, without touching its layout or formulas, then checks the totals | `reponse/` |
| Outline | Bases the proposal outline on the imposed response framework, or failing that on the award criteria of the *RC* | `04-plan.md` |
| Drafting | Writes the proposal section by section, with evidence taken from your documents | `sections/` |
| Reviews | Has each step reviewed by an agent that did not produce it, then the proposal scored against the buyer's grid | `relectures/`, `05-relecture.md` |
| Consistency | Cross-checks amounts, deadlines, staffing, subcontractors and commitments from one document to another | `06-coherence.md` |
| Application and submission | Fills *DC1*, *DC2* and *DC4* on the official forms, prepares the imposed files, lists what you still have to provide or sign | `candidature/valeurs.json`, `reponse/`, `export/` |

Pricing can come before the go/no-go if you want the price first. As long as a review
reports a blocking issue, nothing goes to the buyer.

## What remains your decision

The lots, the go/no-go, the prices, whether to write a proposal and its outline. The agent
recommends, you decide. It never sets a price: it enters yours and checks the totals.

The proposal is not mandatory. Once the price is set, the agent reminds you what the
consultation rules say about it and lets you decide.

## What you receive at the end

- **`reponse/`**: everything that goes to the buyer. Proposal, price schedule, commitment
  form, imposed files, *DC1*, *DC2*, *DC4*. For a contract split into lots, one folder per
  chosen lot: `reponse/Lot <id> - <title>/`.
- **`export/`**: your working documents. `analyse.html` (analysis and go/no-go, readable by a
  manager), `feuille-de-route.html` (progress, sections, gaps to fill), `dossier.html` and
  `matrice-conformite.xlsx` (each requirement and the section that addresses it).

Your agent produces the Word proposal with its own tools, in your company template if you
give it one.

## Special cases

- **Imposed response framework (*CRT*)**: the proposal follows its structure exactly. When
  requirements are numbered, the tool lists those that no section addresses yet. A proposal
  that misses a requirement loses points without anyone noticing.
- **Imposed Excel or Word file**: the agent answers in the buyer's own file, without changing
  its structure or formulas.
- **Old `.doc` and `.xls` formats**: read like the others. When they must be filled in, the
  tool makes an editable copy in the current format in the submission folder.
- **Page limit**: detected in the *DCE* and recalled during drafting.
- **Oral presentation**: outline based on the criteria, slides in the company template,
  likely questions from the buyer.
- **Visuals**: schedule, organisation chart, method diagram, to insert in the proposal.
- **Private contracts**: analysis, outline, drafting and review work. *DC1*, *DC2* and *DC4*
  only apply to public procurement.

## Your company documents

```
Remporte/
  ressources/                your references, CVs, certifications, past proposals
                             and fiche-entreprise.md (company profile)
  DCEs/
    2026-05-mairie-voirie/   one folder per tender
      dce/                   the tender documents
      analyse/               one analysis per chosen lot
      reponse/               the documents to submit
```

On first use, the agent prepares this workspace, indexes your documents and builds the
company profile that every agent reads. Each new tender then finds your evidence without
you having to provide it again.

## Getting started

```bash
uv tool install --upgrade remporte     # or: pipx install remporte
```

**Claude Code**, in a conversation:

```
/plugin marketplace add Remporte-dev/remporte-appels-offres
/plugin install remporte@remporte
```

**Codex**, in the terminal:

```bash
codex plugin marketplace add Remporte-dev/remporte-appels-offres
codex plugin add remporte@remporte
```

Then ask your agent, in French:

- « Aide-moi à répondre à cet appel d'offres : ~/Téléchargements/DCE-voirie.zip » (help me
  answer this tender)
- « Je prends le lot 3 » (I'll take lot 3) or « Reprends le dossier voirie » (resume the road
  works bid)
- « Vérifie que chaque exigence du cadre de réponse est traitée dans le mémoire » (check that
  every requirement of the response framework is covered in the proposal)
- « Remplis le DC1 et le DC2 pour ce marché » (fill in the DC1 and DC2 for this contract)

Gemini CLI, Hermes, OpenClaw, Pi, Muse, ChatGPT Work and any agent that can run a command:
[installation guide per agent](../integrations.md) (in French).

Python 3.10 or later; `uv` installs it if missing. Your agent needs its own subscription or
key: Remporte CLI does not provide one.

## Limits

- Scanned PDFs with no text are not read: the document list flags them.
- Finding tenders is out of scope: the tool starts from the *DCE* you already have.
- Claude Code and Codex are checked on every change on macOS, Linux and Windows. The other
  agents receive the same method but have not all been tried in a real session.

## Privacy

The tool works on the files of the environment where you run it, on your computer or in the
cloud. It makes no network calls and sends nothing to Remporte. The documents your agent
reads are processed by its model provider, under that provider's terms.
Details: [data and privacy](../../PRIVACY.md) (English summary at the end).

## Remporte, the software

Remporte CLI is free and stays free. For teams that bid often, Remporte, the online
software, adds what this repository does not contain: compliance checks on pricing, a
sourced price database, documents in your company's format, a knowledge base shared by the
team. Overview (in French):
[remporte.fr/outils/agent-ia](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=readme&utm_content=english-logiciel#aller-plus-loin).

## Documentation (in French)

| Document | Content |
|---|---|
| [TOOLS.md](../../TOOLS.md) | skills, sub-agents, CLI commands, method guides |
| [README-TECH.md](../../README-TECH.md) | how the tool works, files written, security, bundled dependencies, releases |
| [docs/integrations.md](../integrations.md) | installation and updates, agent by agent |
| [CONTRIBUTING.md](../../CONTRIBUTING.md) | contributors and contribution rules |

## Licence

[MIT](../../LICENSE). © Flowt (Remporte).
