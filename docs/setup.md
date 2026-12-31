# Setup guide

This guide takes you from the public kit to a working private job-tracking repository with an agent and, if you want one, a daily scan.

## 1. Create your private tracking repository

Your CV, contact details, saved job descriptions, and application history are personal. Keep them in a **private** repository.

A fork of a public GitHub repository is public, and GitHub doesn't let you make a fork of a public repo private. So don't fork this kit for personal tracking. Create a new private repository and copy the files in:

```bash
# On GitHub, create a new PRIVATE repository, e.g. <you>/job-hunt. Don't add a README.

git clone https://github.com/<owner>/job-hunt-agent-kit.git
cd job-hunt-agent-kit
git remote set-url origin git@github.com:<you>/job-hunt.git
git push -u origin main
```

If you use the GitHub CLI:

```bash
gh repo create <you>/job-hunt --private
```

Check the visibility before you add any personal file:

```bash
gh repo view <you>/job-hunt --json visibility
```

## 2. Add your own files

```bash
cp templates/applied.example.jsonl applied.jsonl
```

Open `applied.jsonl` and delete the two example lines. If you have already applied to jobs, add one line per job (see [section 6](#6-record-and-check-applications)).

Create folders for your material:

```bash
mkdir -p base-cv jobs applications
```

- `base-cv/`: your real CV, ideally one version per target direction (fullstack, backend, AI engineer). HTML is easiest to tailor; PDF or Markdown also works as a source.
- `jobs/`: saved job descriptions, one file per job, following `templates/example-jd.md`.
- `applications/`: tailored CVs, cover letters, and outreach drafts.

Create `profile.md` with the information the agent needs to filter jobs:

```markdown
# Profile

- Target roles: Senior Fullstack Engineer, Backend Engineer
- Seniority: senior
- Location: Ho Chi Minh City; remote OK
- Salary floor: (optional)
- Deal-breakers: on-site 6 days a week, unpaid trial periods
- Boards: LinkedIn, ITviec, JobsGo, TopCV
- Strong-fit threshold: 70
- Chat language: Vietnamese
- Deliverable language: match the JD
- Repo updates: prepare and wait for my go-ahead
- Writing sample: (optional) paste a cover letter or message you wrote yourself
```

The `.gitignore` in this kit already ignores `profile.md`, `base-cv/`, `jobs/`, `applications/`, `applied.jsonl`, and PDF files. That protects the public kit from accidental commits. **In your private tracking repo, you want these files committed**, so edit `.gitignore` there and remove those lines (keep the secrets and OS junk lines).

## 3. Create the stage labels

Each job gets one GitHub Issue, and its label shows the stage:

`shortlisted` → `cv-ready` → `applied` → `interview` → `offer`

With the GitHub CLI, from inside your private repo:

```bash
gh label create shortlisted --color FBCA04 --description "Saved, worth a closer look"
gh label create cv-ready    --color 1D76DB --description "Tailored CV and outreach drafted"
gh label create applied     --color 0E8A16 --description "Application submitted"
gh label create interview   --color 5319E7 --description "Interview scheduled or in progress"
gh label create offer       --color B60205 --description "Offer received"
```

Or create them in the browser under **Issues → Labels → New label**.

The issue template at `.github/ISSUE_TEMPLATE/job-application.md` shows up as "Job application" when you open a new issue. Title issues `[Company] Role`.

## 4. Connect your agent

- **Agents that read `AGENTS.md`** (Codex, Cursor, and others): open the private repo in the agent. It reads `AGENTS.md` on its own.
- **Claude Code**: `AGENTS.md` works as-is if you ask Claude to read it, or copy it to `CLAUDE.md`.
- **Grok Bot**: give the bot `AGENTS.md` as its instructions and point it at your private repo.
- **Plain chat**: paste `AGENTS.md` at the start of the conversation, then paste the prompt you need from `prompts/`.

Tell the agent which language you want to chat in. Documents for employers follow the language of the JD.

## 5. Print HTML CVs to PDF

The templates are sized for A4. For US Letter, change `size: A4` to `size: Letter` in the `@page` rule.

**Chrome or Edge (manual):** open the HTML file, choose Print, set Destination to "Save as PDF", margins Default, and turn off headers and footers.

**Chrome headless:**

```bash
google-chrome --headless --disable-gpu --no-pdf-header-footer \
  --print-to-pdf=applications/Alex_Tran_Acme_Cloud_Senior_Fullstack_Engineer_CV.pdf \
  applications/Alex_Tran_Acme_Cloud_Senior_Fullstack_Engineer_CV.html
```

On macOS the binary is usually `/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome`.

**Playwright:**

```bash
npx playwright pdf --paper-format A4 applications/cv.html applications/cv.pdf
```

**WeasyPrint:**

```bash
weasyprint applications/cv.html applications/cv.pdf
```

After exporting, open the PDF and check that it is one or two pages, the text can be selected (so an ATS can read it), and no section is cut off.

Name files consistently so they are easy to find later:

```
<Name>_<Company>_<Role>_CV.pdf
<Name>_<Company>_<Role>_Cover_Letter.pdf
```

### Check the PDF for ATS readiness

`scripts/ats_check.py` extracts text from the PDF with `pdftotext`, which comes with poppler. The script itself uses only the Python standard library. If `pdfinfo` (also from poppler) is installed, it reads the page count and document title with it too.

Install poppler:

```bash
brew install poppler                 # macOS
sudo apt-get install poppler-utils   # Debian/Ubuntu
pdftotext -v
```

Run the check:

```bash
python3 scripts/ats_check.py applications/cv.pdf --jd jobs/acme-cloud.md
python3 scripts/ats_check.py applications/cv.pdf --jd jobs/acme-cloud.md --keywords "Tableau,dbt,Cypress"
python3 scripts/ats_check.py applications/cv.pdf --html applications/cv.html --json
```

The script also reads the HTML file next to the PDF if one exists. `--keywords` adds comma-separated terms and also works without `--jd`. If no JD keywords are recognized, keyword coverage is marked as not checked and left out of the score. Coverage below 50% produces a warning but does not by itself fail the CV. If there is no source HTML, the hidden-text check is marked as not checked.

A CV passes with at least 85/100 and all required rules passing. Exit codes: `0` pass, `1` CV needs fixes, `64` usage or environment error. The unmodified template fails because it contains placeholder data.

### Optional: export to Word

PDF is the default. If an application form requires Word, export the same HTML with:

```bash
python3 scripts/export_docx.py applications/cv.html
```

This writes `applications/cv.docx` using only the Python standard library. Open it and check the layout before sending.

### Run the tests

```bash
python3 -m unittest discover -s tests -v
```

The end-to-end tests render the template with Chrome or Chromium and need poppler. Those tests are skipped if the required tools are missing. GitHub Actions runs the same tests on pull requests and pushes to `main` (`.github/workflows/tests.yml`).

## 6. Record and check applications

`scripts/check_duplicate.py` needs Python 3.8 or newer and no extra packages.

Check before recommending or tailoring a job:

```bash
python3 scripts/check_duplicate.py check --company "Acme Cloud" --role "Senior Fullstack Engineer" --url "https://example.com/jobs/123"
```

| Exit code | Meaning |
|---|---|
| 0 | No match |
| 1 | Duplicate: same URL, or same company and same role |
| 2 | Possible duplicate: same company, different role |
| 64 | Usage error or unreadable file |

Matching ignores case, accents, common company suffixes (Inc, Ltd, JSC, Co.), `www.`, trailing slashes, and tracking parameters such as `utm_*`. Add `--json` for machine-readable output. Use `--file` to point at a file other than `./applied.jsonl`.

Record a job as soon as you apply, skip it, or hear back:

```bash
python3 scripts/check_duplicate.py add \
  --company "Acme Cloud" --role "Senior Fullstack Engineer" \
  --url "https://example.com/jobs/123" --source linkedin \
  --status applied --cv-file applications/Alex_Tran_Acme_Cloud_Senior_Fullstack_Engineer_CV.pdf \
  --notes "Applied on the company site"
```

`add` refuses to append a duplicate unless you pass `--force`. `--date` defaults to today. Allowed statuses: `shortlisted`, `cv-ready`, `applied`, `interview`, `offer`, `rejected`, `withdrawn`, `skipped`.

The script only reads `applied.jsonl`. Also search your GitHub Issues by company name, since a job can be shortlisted there before it is recorded in `applied.jsonl`.

### Record format

Each line of `applied.jsonl` is one JSON object:

| Field | Description |
|---|---|
| `company` | Company name |
| `role` | Job title as posted |
| `url` | Link to the posting |
| `source` | linkedin, itviec, jobsgo, topcv, referral, ... |
| `date` | YYYY-MM-DD of the latest status change |
| `status` | One of the statuses listed above |
| `cv_file` | Path to the CV you sent, or empty |
| `notes` | Anything worth remembering |

See `templates/applied.example.jsonl`.

## 7. Scoring rubric

Use this when you don't have a scoring tool. Score each area, multiply by its weight, and add the results. The total is out of 100.

| Area | Weight | How to score |
|---|---|---|
| Required skills | 40 | Share of must-have requirements your CV shows, times 40 |
| Experience level | 20 | 20 if your years and seniority match; 10 if slightly under; 0 if far off |
| Nice-to-have skills | 15 | Share of nice-to-haves your CV shows, times 15 |
| Domain | 10 | 10 if you have worked in the same domain; 5 if adjacent; 0 otherwise |
| Location and work setup | 10 | 10 if it matches your preference; 5 if workable; 0 if it breaks a deal-breaker |
| Language | 5 | 5 if you meet the language requirement; 0 otherwise |

Suggested reading: 70 and above is a strong fit, 50 to 69 is worth a look, below 50 is usually a skip. Change the threshold in `profile.md` if you want.

Then list:

- **Gaps:** requirements you don't meet.
- **Missing keywords:** JD terms that describe work you have done but that your CV doesn't use. These are candidates for rephrasing.
- **Unsupported keywords:** JD terms you can't back up. Leave these out of the CV.

### Optional: jobfit

jobfit is an optional Python pipeline that crawls RemoteOK, Remotive, We Work Remotely, and company ATS boards, scores CV–JD fit from 0 to 100, analyzes skill gaps and ATS keywords, and suggests study material. If you use it, feed its results into stage 1 and stage 2 and keep the deduplication step. The kit works without it.

## 8. Set up the daily scan routine

The prompt is in `prompts/daily-job-scan.md`. The default schedule is 9:00 in your local time zone, every day (`0 9 * * *`).

1. Fill in `profile.md` so the scan knows your targets.
2. Create a scheduled task in your agent platform that runs the prompt from the root of your private repo.
3. Make sure the agent can read `applied.jsonl` and list Issues in the private repo. Without that, it can't deduplicate.
4. Run it once by hand and check the output: it should skip jobs already in `applied.jsonl`, and it should say nothing when there are no strong matches.
5. Adjust the boards, the time, or the strong-fit threshold to taste. Running on weekdays only (`0 9 * * 1-5`) is a common choice.

Some boards limit automated access or require a login. If a board can't be read, the scan skips it rather than guessing.

## 9. Before you share anything

If you publish your own version of this kit, check that it contains no personal data:

```bash
git ls-files | grep -Ei 'applied\.jsonl$|profile\.md$|^base-cv/|^applications/|\.pdf$'
```

The command should print nothing.
