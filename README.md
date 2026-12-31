# job-hunt-agent-kit

A small, reusable workflow for running an AI agent as a job-application assistant. It scans job boards, scores how well each job fits your CV, tailors a CV and outreach for the jobs worth applying to, and keeps a record so you never apply to the same job twice.

It works with any coding or chat agent that can read files and follow instructions: Grok Bot, Claude Code, Cursor, Codex, or a plain LLM chat where you paste the prompts.

The agent chats with you in whatever language you prefer (Vietnamese, English, or anything else). Documents you send to employers, such as CVs, cover letters, and recruiter messages, follow the language of the job description.

## The workflow

[![job-hunt-agent-kit workflow: daily scan, deduplication gate, CV–JD match and gap analysis, humanizer tailoring, review and approval, tracking](docs/assets/workflow-diagram.svg)](docs/workflow-diagram.html)

Diagram drawn with [Archify](https://github.com/tt-a1i/archify). Click it to open the [interactive version](docs/workflow-diagram.html), or see the [diagram source](docs/workflow-diagram.json).

<details>
<summary>Mermaid source</summary>

```mermaid
flowchart LR
    A["1. Daily scan<br/>LinkedIn, ITviec, JobsGo, TopCV<br/>(+ optional jobfit crawler)"] --> D{"Already in<br/>applied.jsonl<br/>or Issues?"}
    D -- yes --> X["Skip"]
    D -- no --> B["2. Score CV vs JD<br/>weighted match + gap analysis"]
    B -- weak fit --> X
    B -- strong fit --> C["3. Tailor<br/>CV (HTML/PDF), cover letter,<br/>self-intro, recruiter message"]
    C --> R["You review<br/>and send yourself"]
    R --> T["4. Track<br/>applied.jsonl + GitHub Issues<br/>shortlisted → cv-ready → applied<br/>→ interview → offer"]
    T -.-> D
```

</details>

### Stage 1: Daily job scan

Once a day (the default routine runs at 9:00 local time), the agent checks LinkedIn, ITviec, JobsGo, and TopCV for roles that match your target titles and location. If you use a crawler such as [jobfit](#optional-jobfit), it can also pull from RemoteOK, Remotive, We Work Remotely, Greenhouse, Lever, and Ashby.

Every candidate is checked against `applied.jsonl` and your GitHub Issues before it reaches you. If nothing new and strong turns up, the agent stays quiet.

Prompt: [`prompts/daily-job-scan.md`](prompts/daily-job-scan.md)

### Stage 2: Match scoring and gap analysis

Each job gets a score from 0 to 100 based on how well your CV matches the job description. The default rubric weights required skills highest, then experience level, nice-to-have skills, domain, and location or work setup. The agent also lists the gaps: requirements you don't meet, and keywords from the JD that your CV doesn't use yet.

You can score by hand with the rubric in [`docs/setup.md`](docs/setup.md#scoring-rubric), or plug in a scoring tool.

### Stage 3: Tailored CV and outreach

For jobs you decide to pursue, the agent produces:

- a tailored CV as HTML, ready to print to PDF, named like `Alex_Tran_Acme_Cloud_Senior_Fullstack_Engineer_CV.html`
- a cover letter
- a short self-introduction (for application forms or a first call)
- a recruiter message, if you want one

The writing follows the rules in [blader/humanizer](https://github.com/blader/humanizer): plain sentences, specific details from your real experience, and none of the stock phrasing that makes text read as AI-written.

**No fabricated experience.** The agent may reorder, trim, and rephrase what is already in your base CV. It may not add tools, metrics, titles, degrees, or dates that aren't there. If a JD asks for something you lack, it says so in the gap list instead of writing it into the CV.

Before handing back the CV, the agent runs `scripts/ats_check.py` on the PDF. It needs Python 3 and `pdftotext` from poppler; see [`docs/setup.md`](docs/setup.md#check-the-pdf-for-ats-readiness).

Prompt: [`prompts/tailor-cv-and-outreach.md`](prompts/tailor-cv-and-outreach.md)

### Stage 4: Deduplication and tracking

Two records keep track of everything:

- `applied.jsonl`: one JSON object per line for every job you applied to, skipped, or were rejected from. See [`templates/applied.example.jsonl`](templates/applied.example.jsonl).
- GitHub Issues: one issue per job, labeled with its stage: `shortlisted` → `cv-ready` → `applied` → `interview` → `offer`. See [`.github/ISSUE_TEMPLATE/job-application.md`](.github/ISSUE_TEMPLATE/job-application.md).

[`scripts/check_duplicate.py`](scripts/check_duplicate.py) checks a company, role, or URL against `applied.jsonl` and appends new entries. It uses only the Python standard library.

## Repository layout

```
job-hunt-agent-kit/
├── AGENTS.md                     # Instructions the agent reads first
├── README.md
├── docs/
│   ├── setup.md                  # Private repo, labels, PDF export, scoring, routine
│   ├── workflow-diagram.html     # Interactive workflow diagram (Archify)
│   ├── workflow-diagram.json     # Archify source for the diagram
│   └── assets/workflow-diagram.svg
├── prompts/
│   ├── daily-job-scan.md
│   └── tailor-cv-and-outreach.md
├── templates/
│   ├── cv-template.html
│   ├── cover-letter-template.html
│   ├── example-jd.md             # Format for jobs/<company>.md
│   └── applied.example.jsonl
├── scripts/
│   ├── ats_check.py              # Check a CV PDF for ATS parsing problems
│   ├── check_duplicate.py
│   └── export_docx.py            # Optional Word export
├── tests/
│   └── test_ats_check.py
└── .github/
    └── ISSUE_TEMPLATE/
        └── job-application.md
```

After setup, your personal tracking repo adds these (all git-ignored here, so they don't end up in a public copy by accident):

```
├── profile.md                    # Your targets, preferences, base CV pointer
├── base-cv/                      # Your real base CVs
├── jobs/<company>.md             # Saved job descriptions
├── applications/                 # Tailored CVs and letters
└── applied.jsonl
```

## Quick start

> **Keep your personal data in a private repository.** Your CV, contact details, saved JDs, and `applied.jsonl` belong in a private repo. A fork of a public repository on GitHub is also public, so don't fork this kit and then commit your CV to the fork. Create a new private repository instead and copy the kit into it.

1. Create a **private** repository, for example `your-name/job-hunt`.
2. Copy this kit into it:

   ```bash
   git clone https://github.com/<owner>/job-hunt-agent-kit.git
   cd job-hunt-agent-kit
   git remote set-url origin git@github.com:<you>/job-hunt.git
   git push -u origin main
   ```

3. Copy `templates/applied.example.jsonl` to `applied.jsonl` and delete the example lines.
4. Add your base CV under `base-cv/` and write a short `profile.md` with your target roles, locations, and salary expectations.
5. Create the stage labels in your private repo (`shortlisted`, `cv-ready`, `applied`, `interview`, `offer`).
6. Point your agent at the repo. Agents that read `AGENTS.md` pick up the rules automatically.
7. Optional: schedule `prompts/daily-job-scan.md` as a daily routine.

Full instructions are in [`docs/setup.md`](docs/setup.md).

## Rules the agent follows

- It checks `applied.jsonl` and Issues before recommending or tailoring any job.
- It never invents experience, metrics, or qualifications.
- It drafts emails and recruiter messages for you to review. It never sends them.
- It prepares changes to your tracking repo and waits for your go-ahead before pushing, unless you tell it otherwise.

## Optional: jobfit

jobfit is an optional Python pipeline that crawls job boards, scores CV–JD fit from 0 to 100, analyzes skill gaps and ATS keywords, and suggests study material. The kit works without it; the scoring rubric in `docs/setup.md` covers the same steps by hand.

## Credits

Writing rules are adapted from [blader/humanizer](https://github.com/blader/humanizer) (MIT).

## License

[MIT](LICENSE)
