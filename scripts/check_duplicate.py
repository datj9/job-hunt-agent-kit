#!/usr/bin/env python3
"""Check and record job applications in applied.jsonl (standard library only).

Examples:
  python3 scripts/check_duplicate.py check --company "Acme Cloud" --role "Senior Fullstack Engineer"
  python3 scripts/check_duplicate.py check --url "https://example.com/jobs/123?utm_source=x"
  python3 scripts/check_duplicate.py add --company "Acme Cloud" --role "Backend Engineer" \
      --url "https://example.com/jobs/456" --source linkedin --status applied

Exit codes for "check":
  0  no match
  1  duplicate (same URL, or same company and same role)
  2  possible duplicate (same company with a different role, or a similar role title)
  64 usage error or unreadable file

Exit codes for "add":
  0  entry appended
  1  not appended because it is a duplicate (use --force to append anyway)
  64 usage error or unreadable file
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit

STATUSES = [
    "shortlisted",
    "cv-ready",
    "applied",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
    "skipped",
]

TRACKING_PARAMS = re.compile(r"^(utm_.*|fbclid|gclid|ref|refid|trackingid|trk|si|img_index)$", re.I)

COMPANY_SUFFIXES = {
    "inc", "llc", "ltd", "co", "corp", "corporation", "company", "jsc", "joint", "stock",
    "tnhh", "cp", "cong", "ty", "vietnam", "vn", "pte", "gmbh",
}

ROLE_NOISE = {"senior", "sr", "junior", "jr", "middle", "mid", "lead", "staff", "principal", "i", "ii", "iii"}

EXIT_OK = 0
EXIT_DUPLICATE = 1
EXIT_POSSIBLE = 2
EXIT_ERROR = 64


def strip_accents(text):
    text = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def words(text):
    text = strip_accents(text or "").lower()
    text = re.sub(r"[^a-z0-9+#]+", " ", text)
    return [w for w in text.split() if w]


def norm_company(name):
    tokens = [w for w in words(name) if w not in COMPANY_SUFFIXES]
    return " ".join(tokens) or " ".join(words(name))


def norm_role(role):
    return " ".join(words(role))


def role_core(role):
    """Role title without seniority words, used for 'possible duplicate' checks."""
    return " ".join(w for w in words(role) if w not in ROLE_NOISE)


def norm_url(url):
    url = (url or "").strip()
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/")
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING_PARAMS.match(k)]
    query.sort()
    result = host + path
    if query:
        result += "?" + urlencode(query)
    return result


def load_records(path):
    records = []
    if not os.path.exists(path):
        return records
    with open(path, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno}: invalid JSON ({exc.msg})") from exc
            if not isinstance(rec, dict):
                raise ValueError(f"{path}:{lineno}: expected a JSON object")
            rec["_line"] = lineno
            records.append(rec)
    return records


def classify(records, company, role, url):
    """Return (level, matches). level is 'duplicate', 'possible', or 'none'."""
    n_url = norm_url(url)
    n_company = norm_company(company)
    n_role = norm_role(role)
    core = role_core(role)

    duplicates, possibles = [], []
    for rec in records:
        same_url = bool(n_url) and norm_url(rec.get("url", "")) == n_url
        same_company = bool(n_company) and norm_company(rec.get("company", "")) == n_company
        same_role = bool(n_role) and norm_role(rec.get("role", "")) == n_role
        similar_role = bool(core) and role_core(rec.get("role", "")) == core

        if same_url or (same_company and same_role):
            duplicates.append(rec)
        elif same_company or (similar_role and not n_company):
            possibles.append(rec)
        elif same_company is False and similar_role and n_role and norm_role(rec.get("role", "")) != n_role:
            # Same core title with different seniority, different company: ignore.
            pass

    if duplicates:
        return "duplicate", duplicates
    if possibles:
        return "possible", possibles
    return "none", []


def public(rec):
    return {k: v for k, v in rec.items() if k != "_line"}


def print_matches(matches):
    for rec in matches:
        line = rec.get("_line", "?")
        print(
            f"  line {line}: {rec.get('company', '')} | {rec.get('role', '')} | "
            f"{rec.get('status', '')} | {rec.get('date', '')} | {rec.get('url', '')}"
        )


def cmd_check(args):
    if not (args.company or args.role or args.url):
        print("error: provide at least one of --company, --role, --url", file=sys.stderr)
        return EXIT_ERROR
    records = load_records(args.file)
    level, matches = classify(records, args.company, args.role, args.url)
    if args.json:
        print(json.dumps({"result": level, "matches": [public(m) for m in matches]}, ensure_ascii=False, indent=2))
    elif level == "duplicate":
        print(f"DUPLICATE: {len(matches)} matching record(s) in {args.file}")
        print_matches(matches)
    elif level == "possible":
        print(f"POSSIBLE DUPLICATE: {len(matches)} record(s) for the same company in {args.file}")
        print_matches(matches)
    else:
        print(f"NO MATCH in {args.file}")
    return {"duplicate": EXIT_DUPLICATE, "possible": EXIT_POSSIBLE, "none": EXIT_OK}[level]


def valid_date(value):
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"date must be YYYY-MM-DD, got {value!r}")
    return value


def cmd_add(args):
    records = load_records(args.file)
    level, matches = classify(records, args.company, args.role, args.url)
    if level == "duplicate" and not args.force:
        print(f"NOT ADDED: duplicate of an existing record in {args.file}", file=sys.stderr)
        print_matches(matches)
        return EXIT_DUPLICATE
    if level == "possible":
        print(f"note: {len(matches)} existing record(s) for the same company:", file=sys.stderr)
        print_matches(matches)

    entry = {
        "company": args.company,
        "role": args.role,
        "url": args.url or "",
        "source": args.source or "",
        "date": args.date or dt.date.today().isoformat(),
        "status": args.status,
        "cv_file": args.cv_file or "",
        "notes": args.notes or "",
    }

    needs_newline = False
    if os.path.exists(args.file) and os.path.getsize(args.file) > 0:
        with open(args.file, "rb") as fh:
            fh.seek(-1, os.SEEK_END)
            needs_newline = fh.read(1) != b"\n"

    directory = os.path.dirname(os.path.abspath(args.file))
    os.makedirs(directory, exist_ok=True)
    with open(args.file, "a", encoding="utf-8") as fh:
        if needs_newline:
            fh.write("\n")
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    print(f"ADDED to {args.file}: {json.dumps(entry, ensure_ascii=False)}")
    return EXIT_OK


class Parser(argparse.ArgumentParser):
    """Argument parser whose usage errors exit with 64, so they don't look like a 'possible duplicate' (2)."""

    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{self.prog}: error: {message}", file=sys.stderr)
        sys.exit(EXIT_ERROR)


def build_parser():
    parser = Parser(
        prog="check_duplicate.py",
        description="Check whether a job is already in applied.jsonl, or append a new record.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            '  python3 scripts/check_duplicate.py check --company "Acme Cloud" --role "Senior Fullstack Engineer"\n'
            '  python3 scripts/check_duplicate.py check --url "https://example.com/jobs/123?utm_source=x"\n'
            '  python3 scripts/check_duplicate.py add --company "Acme Cloud" --role "Backend Engineer" --source linkedin --status applied\n'
            "\n"
            "check exit codes: 0 no match, 1 duplicate, 2 possible duplicate, 64 error\n"
            "add exit codes:   0 added, 1 duplicate (not added), 64 error"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--file", default="applied.jsonl", help="path to applied.jsonl (default: ./applied.jsonl)")
        p.add_argument("--company", default="", help="company name")
        p.add_argument("--role", default="", help="role title")
        p.add_argument("--url", default="", help="job posting URL")

    p_check = sub.add_parser("check", help="look for an existing record")
    common(p_check)
    p_check.add_argument("--json", action="store_true", help="print the result as JSON")
    p_check.set_defaults(func=cmd_check)

    p_add = sub.add_parser("add", help="append a record unless it is a duplicate")
    common(p_add)
    p_add.add_argument("--source", default="", help="linkedin, itviec, jobsgo, topcv, referral, ...")
    p_add.add_argument("--date", type=valid_date, help="YYYY-MM-DD (default: today)")
    p_add.add_argument("--status", default="applied", choices=STATUSES, help="default: applied")
    p_add.add_argument("--cv-file", default="", help="path to the CV sent")
    p_add.add_argument("--notes", default="", help="free-text notes")
    p_add.add_argument("--force", action="store_true", help="append even if it is a duplicate")
    p_add.set_defaults(func=cmd_add)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "add" and not (args.company and args.role):
        parser.error("add requires --company and --role")
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
