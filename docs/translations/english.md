# Remporte CLI: save time on your answers to public tenders

*English translation of the [README](../../README.md). The French version is the reference.
The method, the skills and every document the tool produces are in French.*

<p align="center">
  <a href="#how-does-it-work-in-practice"><b>How it works</b></a> ·
  <a href="#the-workflow"><b>The workflow</b></a> ·
  <a href="#what-you-receive-at-the-end"><b>What you receive</b></a> ·
  <a href="../integrations.md"><b>Installation</b></a> ·
  <a href="#documentation-in-french"><b>Documentation</b></a>
  <br>
  <a href="../../README.md">Version française</a>
</p>

A repository of skills (plugin or local CLI) that lets your AI assist you with your answers
to French public tenders (*appels d'offres*).

If you use a general-purpose AI tool on its own to answer your tenders, you are likely to run
into several problems tied to the constraints of the exercise: the size of the documents, and
exposing your company context, your tools, methods and internal references, to name only a
few. This repository aims to address these problems for companies starting to answer public
tenders, and to serve as a base for more ambitious projects.

A tool by [Remporte](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=readme&utm_content=english),
the tender response software.

## How does it work in practice?

1. **You download this plugin and connect it to your AI agent.** Ask the agent to do it:
   everything is documented in this repository and designed to be installed in a single
   request.

   > « Installe Remporte CLI en suivant https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/integrations.md » (install Remporte CLI by following this guide)

2. **You set the tool up**, and it creates its own working folder on your computer:
   « Mets Remporte en route » (set Remporte up). You can then start using Remporte CLI.
3. **To answer a tender, give it the location of the tender documents (*DCE*) on your
   computer**, and it answers: « Aide-moi à répondre à cet appel d'offres :
   ~/Téléchargements/DCE-voirie.zip » (help me answer this tender).

Manual installation, agent by agent: [installation guide](../integrations.md) (in French).

<details>
<summary><b>What happens during installation</b></summary>

Your agent first checks that it can run commands and read and write files. It then installs
two things, each with your consent:

- **the `remporte` tool**, a small program downloaded from PyPI. If `uv`, the component that
  installs it, is missing, the agent offers to install it too: it goes into your home folder,
  with no administrator rights;
- **the Remporte plugin** in your agent: the skills that give it the tender response method
  and, in Claude Code, four sub-agents (reading the *DCE*, drafting, review, consistency
  check).

Nothing runs in the background and no account is created: the plugin only acts when you ask
it something. You then reopen your agent so that it loads the plugin.

</details>

<details>
<summary><b>What happens during setup</b></summary>

« Mets Remporte en route »: the agent guides you one step at a time.

1. **The workspace.** It asks where to create it: `~/Remporte` by default, or a folder shared
   with your team (Drive, SharePoint). It creates two folders there:

   ```
   Remporte/
     ressources/                your documents and the company profile
       prix/                    your supplier price lists and past filled-in bills of quantities
     DCEs/
       2026-05-mairie-voirie/   one folder per tender
         dce/                   the tender documents
         analyse/               one analysis per chosen lot
         chiffrage/             the pricing of each chosen lot
         reponse/               the documents to submit
   ```

2. **Your documents.** It asks you to put in `ressources/` what you use to answer tenders:
   references of past contracts (client, amount, year, contact), CVs of the people you put
   forward, certifications, qualifications and insurance, past proposals (winning ones
   preferably), brochure, turnover and headcount. Word, PDF, Excel and text are read; a
   scanned PDF is transcribed by your agent if it can read images.
3. **The index.** It indexes these documents so it can search them, and tells you how many
   passages it found.
4. **The company profile.** It fills it in from your documents: company name, SIRET number,
   turnover for the last three years, headcount, references, CVs, certifications. Each value
   cites its source document. It shows you what it found and what is missing; you dictate the
   rest or add the document. It invents nothing: a value you do not give stays « à compléter »
   (to be completed).

Every agent reads this profile before working: it feeds the *DC1* and *DC2* forms, the
go/no-go and the staffing part of the proposal. Each new tender then finds your evidence
without you having to provide it again.

</details>

> [!NOTE]
> **Privacy notice.** Everything happens on your computer. We have no access to any of your
> data: the tool sends no information to our servers. Only your AI agent sends what it reads
> to its model provider, under the terms of your subscription. Trust does not exclude
> verification: we invite you to audit this code before installing it. Details:
> [data and privacy](../../PRIVACY.md) (English summary at the end).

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

Pricing can come before the go/no-go if you want the price first.

> [!IMPORTANT]
> As long as a review reports a blocking issue, nothing goes to the buyer.

## What remains your decision

The lots, the go/no-go, the prices, whether to write a proposal and its outline. The agent
recommends, you decide. It never sets a price: it enters yours and checks the totals.

The proposal is not mandatory. Once the price is set, the agent reminds you what the
consultation rules say about it and lets you decide.

## What you receive at the end

<table>
<tr>
<th align="left">For the buyer · <code>reponse/</code></th>
<th align="left">For you · <code>export/</code></th>
</tr>
<tr>
<td valign="top">Everything that goes to the buyer. Proposal, price schedule, commitment form, imposed files, <i>DC1</i>, <i>DC2</i>, <i>DC4</i>. For a contract split into lots, one folder per chosen lot: <code>reponse/Lot &lt;id&gt; - &lt;title&gt;/</code>.</td>
<td valign="top">Your working documents. <code>analyse.html</code> (analysis and go/no-go, readable by a manager), <code>feuille-de-route.html</code> (progress, sections, gaps to fill), <code>dossier.html</code> and <code>matrice-conformite.xlsx</code> (each requirement and the section that addresses it).</td>
</tr>
</table>

Your agent produces the Word proposal with its own tools, in your company template if you
give it one.

## Special cases

| Case | What the agent does |
|---|---|
| **Imposed response framework (*CRT*)** | The proposal follows its structure exactly. When requirements are numbered, the tool lists those that no section addresses yet. A proposal that misses a requirement loses points without anyone noticing. |
| **Imposed Excel or Word file** | The agent answers in the buyer's own file, without changing its structure or formulas. |
| **Scanned PDFs** | The tool renders each page as an image. If your agent can read images, it transcribes them, and the document can then be read and searched like the others. It tells you which documents come from a scan, so you can check the amounts on the original. |
| **Old `.doc` and `.xls` formats** | Read like the others. When they must be filled in, the tool makes an editable copy in the current format in the submission folder. |
| **Page limit** | Detected in the *DCE* and recalled during drafting. |
| **Oral presentation** | Outline based on the criteria, slides in the company template, likely questions from the buyer. |
| **Visuals** | Schedule, organisation chart, method diagram, to insert in the proposal. |
| **Private contracts** | Analysis, outline, drafting and review work. *DC1*, *DC2* and *DC4* only apply to public procurement. |

## Limits

- Finding tenders is out of scope: the tool starts from the *DCE* you already have.
- Claude Code and Codex are checked on every change on macOS, Linux and Windows. The other
  agents receive the same method but have not all been tried in a real session.

## Documentation (in French)

| Document | Content |
|---|---|
| [TOOLS.md](../../TOOLS.md) | skills, sub-agents, CLI commands, method guides |
| [README-TECH.md](../../README-TECH.md) | how the tool works, files written, security, bundled dependencies, releases |
| [docs/integrations.md](../integrations.md) | installation and updates, agent by agent |
| [CONTRIBUTING.md](../../CONTRIBUTING.md) | contributors and contribution rules |
| [REMPORTE.md](../../REMPORTE.md) | what Remporte, the online software, adds to the CLI, for teams that bid often |

## A question, a blocker?

- **The CLI tutorial**, step by step (in French): [remporte.fr/outils/agent-ia/tutoriel](https://remporte.fr/outils/agent-ia/tutoriel/?utm_source=github&utm_medium=readme&utm_content=aide-en).
  It is under construction: video tutorials are being prepared.
- **By email**: contributeurs@open.remporte.fr. Tell us your agent, your system (Windows, macOS or
  Linux) and the message displayed.
- **On GitHub**: open an [issue](https://github.com/Remporte-dev/remporte-appels-offres/issues), with no real *DCE* and no company document.

## Licence

[MIT](../../LICENSE). © Flowt (Remporte).
