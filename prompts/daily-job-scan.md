# Daily job scan

Use this as the prompt for a scheduled daily routine. The default time is 9:00 in the user's local time zone (cron: `0 9 * * *`). Adjust the boards, titles, and location in `profile.md`.

---

Run the daily job scan.

1. Read `AGENTS.md`, `profile.md`, and the base CV in `base-cv/`. Note the target roles, seniority, locations or remote preference, salary floor, and deal-breakers.

2. Search these boards for jobs posted in the last 24 to 48 hours that match the target roles:
   - LinkedIn
   - ITviec
   - JobsGo
   - TopCV
   - Optional: results from a crawler such as jobfit (RemoteOK, Remotive, We Work Remotely, Greenhouse, Lever, Ashby)

   If a board blocks automated access or needs a login you don't have, skip it and mention that in the report only when there is something else to report.

3. Remove duplicates:
   - Run `python3 scripts/check_duplicate.py check --company "<company>" --role "<role>" --url "<url>"` for each candidate.
   - Search the repository's GitHub Issues (open and closed) for the company name.
   - Merge the same job found on more than one board.
   - Drop anything already applied to, skipped, rejected, or in progress.

4. Score each remaining job from 0 to 100 using the scoring tool in use, or the rubric in `docs/setup.md`. For each job scoring at or above the strong-fit threshold (default 70), note:
   - company, role, location or remote, salary if listed
   - link and source board
   - score and the two or three strongest matches
   - the main gaps
   - closing date if listed

5. Report:
   - If there is at least one strong new match, send a short list sorted by score, with links. Ask which ones to tailor. Don't tailor anything yet.
   - If there are no strong new matches, send nothing.

6. Don't apply, send messages, or change the repository during the scan. Saving a JD to `jobs/<company>.md` or opening a `shortlisted` issue happens only after the user picks a job, and repo changes wait for their go-ahead unless they allowed direct updates.
