# Tailor a CV and outreach for one job

Use this when the user picks a job to apply for, or sends a JD and asks for a tailored application.

---

Prepare a tailored application for this job: <JD text, link, or path to jobs/<company>.md>

## 1. Check history

- Run `python3 scripts/check_duplicate.py check --company "<company>" --role "<role>" --url "<url>"`.
- Search GitHub Issues for the company.
- If the job was already applied to or skipped, tell the user and stop unless they want to continue anyway.

## 2. Read the inputs

- The full JD. Save it to `jobs/<company>.md` using `templates/example-jd.md` if it isn't saved yet.
- The base CV in `base-cv/` that best matches the role (for example fullstack, backend, or AI engineer).
- `profile.md` for tone and preferences.

## 3. Analyze the JD

Write a short analysis for the user:

- Role, seniority, location or remote policy, language of the JD
- Must-have requirements
- Nice-to-have requirements
- Keywords an ATS or recruiter is likely to look for
- Match score (0 to 100) and how it breaks down
- Where the base CV matches, with the specific CV line for each match
- Gaps: requirements not met, and keywords missing from the CV that the user might still be able to claim (ask before adding those)

## 4. Tailor the CV

- Start from `templates/cv-template.html` or from the user's own HTML CV if they have one.
- Reorder sections and bullets so the most relevant experience comes first.
- Rephrase bullets to use the JD's terminology where it truthfully describes the same work.
- Trim bullets that don't matter for this role. Keep the CV to one or two pages.
- Keep the layout single-column and free of tables, images, and text boxes so ATS parsers can read it.
- Don't add anything that isn't in the base CV or confirmed by the user.
- Save as `applications/<Name>_<Company>_<Role>_CV.html`, using underscores for spaces.
- If asked, export to PDF (see `docs/setup.md`).

## 5. Write the cover letter

- Use `templates/cover-letter-template.html`.
- Three or four short paragraphs: why this role, the one or two experiences that fit it best with concrete details, and a plain closing line.
- Under 300 words.
- Save as `applications/<Name>_<Company>_<Role>_Cover_Letter.html`.

## 6. Write a self-introduction

- 60 to 100 words, first person, suitable for an application form or the start of a screening call.
- Mention current focus, the most relevant experience, and what the user wants next.

## 7. Draft a recruiter message (if wanted)

- Under 120 words, for LinkedIn or email.
- Say which role, one concrete reason the user fits, and a simple question or next step.
- No sign-off name unless the user asks.

## 8. Edit for voice

Apply the writing rules in `AGENTS.md` (adapted from https://github.com/blader/humanizer). Then check every claim against the base CV.

## 9. Hand back for review

Show the user:

- the match analysis and gaps
- the tailored CV, cover letter, self-introduction, and recruiter message
- a list of any JD keywords you left out because the base CV doesn't support them
- the proposed tracking updates: the `applied.jsonl` entry with status `cv-ready`, and the issue label change to `cv-ready`

Wait for the user to approve. Don't send anything, submit anything, or push repo changes without their go-ahead. When they confirm they applied, record it with status `applied`.
