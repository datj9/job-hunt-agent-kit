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

- Start from `templates/cv-template.html`. It is built to be ATS-safe; keep its structure, CSS, and headings. Replace all fictional content, including contact details and link targets. Use the user's own HTML CV only as a source of content, not of layout.
- Pick the base CV in `base-cv/` that best matches the role, and pull content from the user's other CVs when they hold a relevant real detail (for example a phone number, a LinkedIn URL, or a numbered result).
- Rephrase bullets to use the JD's terminology where it truthfully describes the same work.
- Trim bullets that don't matter for this role. Keep the CV to one or two pages.
- Prefer readable spacing for human readers and allow the CV to run to 2 pages. Don't shrink fonts, spacing, or margins to cram it onto one page. Use 10.5–11pt body text with 1.4–1.45 line-height, about 14–16px above each section heading, about 8–10px between roles, 2–3px between bullets, and 16–18mm page margins. If page 2 would hold only a few lines, nudge the spacing within these ranges or move a page break to the start of a role. Check the preview of every page.
- Don't add anything that isn't in the base CV or confirmed by the user.
- Save as `applications/<Name>_<Company>_<Role>_CV.html`, using underscores for spaces.
- Export to PDF with headless Chrome and `--no-pdf-header-footer` (see `docs/setup.md`).
- Only if the application form requires Word, also export an optional `.docx` from the same HTML with `python3 scripts/export_docx.py applications/<Name>_<Company>_<Role>_CV.html`.

### ATS checklist

Check every item before handing the CV back:

1. **Contact line.** Plain text near the top, under the name (and headline, if used), in this order: `email | phone | LinkedIn | GitHub | city`. Write the city only, for example `Ho Chi Minh City`, so the line fits. Email, LinkedIn, and GitHub can be clickable links if the visible text stays the same. Use only contact details that appear in the user's own files. If one is missing everywhere, leave it out and tell the user. Never invent one. Don't put contact details in a header, footer, icon, or image.
2. **Standard headings.** `Summary`, `Skills`, `Experience`, `Projects`, `Education`. Omit `Projects` if the user has no relevant projects. For Vietnamese CVs, use `Tóm tắt`, `Kỹ năng`, `Kinh nghiệm làm việc`, `Dự án`, and `Học vấn`. Don't rename them (no "Technical Skills" table title, no "Selected Project").
3. **Summary of 70 words or fewer.** Two to four sentences: role and years, the most relevant work for this JD, and the JD keywords that are true.
4. **Single column.** No `<table>`, no CSS grid or columns, no flex or grid layouts, including inline styles, no floats, no absolutely positioned elements, no `<header>`/`<footer>`, and no `@page` margin boxes that print a running footer or page numbers.
5. **Role lines.** `Job Title, Company | MMM YYYY – MMM YYYY | City`, with `Present` (or `Hiện tại`) for a current role, all on one line in reading order. List roles newest first. Don't give dated sub-headings inside a role (for example a project line ending in `Dec 2025 – Present`); a parser can read them as separate jobs and decide the order is wrong.
6. **Bullets.** Achievements go in `<ul><li>`, never in `<p>` paragraphs. Keep the template's `li::before` bullet, because Chrome's default list marker is not written into the PDF text and parsers then see plain lines. Keep each bullet to two lines or fewer.
7. **3 to 5 bullets for each of the 2 most recent roles.** If the CV has only one role, the same applies to that role. Older roles can have fewer. If a recent role has more than 5, merge or trim the least relevant ones.
8. **Quantify with real numbers only.** Aim for at least 40% of experience bullets to contain a real number (a count, volume, team or repo count, or similar). Digits in technology names and versions, such as `S3`, `K8s`, or `OAuth 2.0`, do not count. Take numbers from the user's existing CVs. Never invent or estimate a number, percentage, or multiplier. If a bullet has no real number behind it, leave it unquantified.
9. **Skills as text lines.** One line per category, `**Category:** item, item, item`. No skills table.
10. **Plain characters.** Use the en dash only in date ranges. Avoid arrows (`→`), decorative symbols, and icon fonts. Write "then" or a comma instead of an arrow.
11. **Keywords.** Mirror the JD's exact keyword spellings where they truthfully describe the user's work (for example `NodeJS`, `ReactJS`, `RESTful APIs`, `JavaScript`). Put the most important ones in the summary, skills, and recent bullets. If the user may have a skill that no CV mentions, ask before adding it. List unsupported JD keywords as gaps. Keep the list of keywords from step 3 and pass any terms the script may not know with `--keywords`.
12. **No hidden text.** Don't hide keywords with white or tiny text, `display: none`, or any other invisible styling.
13. **Headline.** Set the headline under the name to the JD's job title if that title truthfully describes the user. Otherwise use the closest real title. Never change the actual job titles in Experience.
14. **Acronyms.** For relevant acronyms, write both forms once: `CI/CD (continuous integration and delivery)`, `AWS (Amazon Web Services)`.
15. **Full employer names and titles.** Write out complete job titles and use the employer's full name, including `Inc.`, `Co.`, `Ltd`, or `LLC`, when the user's files or the user give it. Don't guess a legal suffix or expand an abbreviated title unless you know the full one.
16. **Document title and template data.** Update `<title>` to `<Name> - <Role> - CV`; Chrome saves it as the PDF's document title. Remove every placeholder from the template, including link targets.
17. **File limits.** Keep the PDF under 2.5 MB and at most 2 pages.

### Required check

Render the PDF, then run:

```bash
python3 scripts/ats_check.py applications/<Name>_<Company>_<Role>_CV.pdf --jd jobs/<company>.md --keywords "<keyword>,<keyword>"
```

Replace the `--keywords` value with the keywords listed in step 3, or omit that option to use only the script's built-in terms.

The script scores contact details, headings, summary length, role order, bullets per recent role, quantified bullets, paragraph blocks, layout, leftover template data, hidden text, file limits, and JD keyword coverage. The CV passes when the score is at least 85 and every required rule (marked `*`) passes: email, phone, standard headings, reverse-chronological roles, layout, no template data, no hidden text, and PDF size and page limits.

Review the other rules too, and fix what can be fixed truthfully. Keyword coverage, including alias-only matches, is for review; missing keywords don't fail the CV by themselves. If coverage is below 50%, the script prints a warning; report that warning to the user. Add a missing keyword or exact spelling only when it truthfully describes the user's work. If the score stays below 85 or a required rule can't pass without inventing something, stop and explain why. If the script exits with 64, fix the command, file path, or dependency before rerunning. Report the final score with the draft.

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
- the `ats_check.py` score and any rule that still fails, with the reason
- a list of any JD keywords you left out because the base CV doesn't support them
- the proposed tracking updates: the `applied.jsonl` entry with status `cv-ready`, and the issue label change to `cv-ready`

Wait for the user to approve. Don't send anything, submit anything, or push repo changes without their go-ahead. When they confirm they applied, record it with status `applied`.
