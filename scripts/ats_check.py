#!/usr/bin/env python3
"""ATS readiness check for a CV PDF.

Usage:
  python3 scripts/ats_check.py CV.pdf [--jd jobs/company.md] [--html CV.html] [--json]

Extracts text with pdftotext (poppler) and scores the CV against a fixed set of
ATS rules. Standard library only, apart from the pdftotext binary.

Exit code: 0 if the score is at least 85 and no rule fails, 1 otherwise.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser

PASS_SCORE = 85
TOP_LINES = 10
SUMMARY_MAX_WORDS = 70
RECENT_MIN, RECENT_MAX = 3, 5
QUANTIFIED_MIN_SHARE = 0.40
PARAGRAPH_MAX_LINES = 2

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MONTH_RE = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
DATE_RANGE_RE = re.compile(
    r"(?:(?P<sm>" + MONTH_RE + r")\s+)?(?P<sy>(?:19|20)\d\d)\s*(?:[-\u2013\u2014]|\bto\b)\s*"
    r"(?:(?:(?P<em>" + MONTH_RE + r")\s+)?(?P<ey>(?:19|20)\d\d)|(?P<present>Present|Current|Now|Ongoing|Today))",
    re.I)
BULLET_RE = re.compile(r"^\s*(?:[\u2022\u2023\u25aa\u25cf\u25e6\u2043\u00b7\u2219\u25a0\u25cb*]|\-(?=\s)|\u2013(?=\s))\s*")

SECTION_PATTERNS = {
    "summary": r"(professional\s+summary|summary|profile|professional\s+profile|about(\s+me)?|career\s+summary|objective)",
    "skills": r"((technical|core|key)\s+skills|skills|skills\s*(&|and)\s*(tools|technologies)|technologies|technical\s+expertise)",
    "experience": r"((work|professional|employment|relevant)\s+(experience|history)|experience|work\s+history|employment)",
    "education": r"(education|education\s*(&|and)\s*(certifications|training)|academic\s+background)",
    "projects": r"((selected|personal|side|key|open[\s-]source)\s+projects?|projects?)",
}
OTHER_HEADINGS = r"(languages?|certifications?|awards|interests|references|publications|contact|activities|volunteer(ing)?)"


def extract_text(pdf):
    if not shutil.which("pdftotext"):
        sys.exit("pdftotext not found. Install poppler-utils.")
    out = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit("pdftotext failed: " + out.stderr.strip())
    return out.stdout


def clean_lines(text):
    """Return layout lines with page numbers and running footers removed."""
    lines = []
    for raw in text.replace("\f", "\n").split("\n"):
        line = raw.rstrip()
        s = line.strip()
        if re.match(r"^page\s+\d+(\s+of\s+\d+)?$", s, re.I):
            continue
        # running footer such as "Dat Nguyen - Full-Stack Engineer      Page 2 of 2"
        if re.search(r"\s{3,}page\s+\d+\s+of\s+\d+\s*$", line, re.I):
            continue
        lines.append(line)
    return lines


def heading_of(line):
    s = line.strip()
    if not s or len(s) > 45 or BULLET_RE.match(line):
        return None
    core = s.rstrip(":").strip()
    for name, pat in SECTION_PATTERNS.items():
        if re.fullmatch(pat, core, re.I):
            return name, core
    if re.fullmatch(OTHER_HEADINGS, core, re.I):
        return "other", core
    return None


def split_sections(lines):
    sections = []  # (name, heading text, [lines])
    current = ("top", "", [])
    for line in lines:
        h = heading_of(line)
        if h:
            sections.append(current)
            current = (h[0], h[1], [])
        else:
            current[2].append(line)
    sections.append(current)
    return sections


def words(text):
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9'’+.#/-]*", text)


# ---------------------------------------------------------------- rules

def check_contact(lines):
    nonempty = [l for l in lines if l.strip()]
    top = "\n".join(nonempty[:TOP_LINES])
    email = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", top)
    phone = re.search(r"(?<!\d)(\+?\d[\d\s().-]{7,}\d)(?!\d)", top)
    if phone and len(re.sub(r"\D", "", phone.group(1))) < 9:
        phone = None
    linkedin = re.search(r"(linkedin\.com/in/[\w%-]+)", top, re.I)
    anywhere = "\n".join(lines)
    res = {}
    for key, m, pat in (("email", email, r"@"), ("phone", phone, None), ("linkedin", linkedin, r"linkedin\.com")):
        if m:
            res[key] = (True, m.group(0).strip())
        else:
            later = re.search(pat, anywhere, re.I) if pat else None
            res[key] = (False, "found lower in the CV, move it to the top" if later else "not found")
    return res


def check_headings(sections):
    found = {}
    for name, heading, _ in sections:
        if name not in ("top", "other") and name not in found:
            found[name] = heading
    missing = [s for s in ("summary", "skills", "experience", "education", "projects") if s not in found]
    return found, missing


def check_summary(sections):
    for name, _, body in sections:
        if name == "summary":
            text = " ".join(l.strip() for l in body if l.strip())
            return len(words(text)), text
    return None, ""


def parse_date(mon, year, end=False):
    y = int(year)
    if mon:
        m = MONTHS[mon[:3].lower()]
    else:
        m = 12 if end else 1
    return y * 12 + m


def experience_roles(sections):
    """Parse roles in the Experience section.

    Returns a list of dicts: title, start, end, bullets, and paragraph blocks.
    """
    body = []
    for name, _, lines in sections:
        if name == "experience":
            body = lines
            break
    roles = []
    current = None
    pending_block = []

    def flush_block():
        nonlocal pending_block
        if current is not None and pending_block:
            current["blocks"].append(pending_block)
        pending_block = []

    prev_blank = True
    for line in body:
        s = line.strip()
        if not s:
            flush_block()
            prev_blank = True
            continue
        is_bullet = bool(BULLET_RE.match(line))
        m = DATE_RANGE_RE.search(s)
        if m and not is_bullet and len(re.sub(r'\s{2,}', ' ', s)) < 140:
            flush_block()
            start = parse_date(m.group("sm"), m.group("sy"))
            if m.group("present"):
                end = 9999 * 12
            else:
                end = parse_date(m.group("em"), m.group("ey"), end=True)
            title = s[:m.start()].strip(" |,\u00b7-\u2013\u2014")
            if not title and roles and not roles[-1]["title"]:
                pass
            current = {"title": title or s, "start": start, "end": end, "dates": m.group(0),
                       "bullets": [], "blocks": [], "last": None}
            roles.append(current)
            prev_blank = False
            continue
        if current is None:
            prev_blank = False
            continue
        if is_bullet:
            flush_block()
            current["bullets"].append(BULLET_RE.sub("", line).strip())
            current["last"] = "bullet"
        elif current["last"] == "bullet" and not prev_blank and (len(line) - len(line.lstrip())) >= 2:
            # wrapped continuation of the previous bullet
            current["bullets"][-1] += " " + s
        else:
            pending_block.append(s)
            current["last"] = "block"
        prev_blank = False
    flush_block()
    return roles


def check_order(roles):
    problems = []
    for a, b in zip(roles, roles[1:]):
        if b["start"] > a["start"] or (b["start"] == a["start"] and b["end"] > a["end"]):
            problems.append(f"'{b['title']}' ({b['dates']}) comes after '{a['title']}' ({a['dates']})")
    return problems


def check_recent(roles):
    out = []
    for r in roles[:2]:
        n = len(r["bullets"])
        out.append((r["title"], n, RECENT_MIN <= n <= RECENT_MAX))
    return out


def check_quantified(roles):
    bullets = [b for r in roles for b in r["bullets"]]
    q = [b for b in bullets if re.search(r"\d", b)]
    share = len(q) / len(bullets) if bullets else 0.0
    return len(q), len(bullets), share


def check_paragraphs(roles):
    long_blocks = []
    for r in roles:
        for blk in r["blocks"]:
            if len(blk) > PARAGRAPH_MAX_LINES:
                long_blocks.append((r["title"], len(blk), blk[0][:80]))
    return long_blocks


class LayoutParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.issues = []
        self.styles = []
        self.in_style = False
        self.li_depth = 0
        self.p_in_li = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        style = (a.get("style") or "").lower()
        if tag in ("table", "thead", "tbody", "tr", "td", "th"):
            if tag == "table":
                self.issues.append("<table> element (tables can scramble reading order)")
        if tag in ("header", "footer"):
            self.issues.append(f"<{tag}> element")
        if tag == "img":
            self.issues.append("<img> element (text in images is not parsed)")
        if tag in ("svg", "canvas"):
            self.issues.append(f"<{tag}> element")
        if re.search(r"position\s*:\s*(absolute|fixed)", style):
            self.issues.append("inline position:absolute/fixed")
        if re.search(r"float\s*:\s*(left|right)", style):
            self.issues.append("inline float")
        if tag == "style":
            self.in_style = True
        if tag == "li":
            self.li_depth += 1

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False
        if tag == "li" and self.li_depth:
            self.li_depth -= 1

    def handle_data(self, data):
        if self.in_style:
            self.styles.append(data)


def check_layout(html_path, pdf_lines):
    issues = []
    if html_path:
        p = LayoutParser()
        with open(html_path, encoding="utf-8") as f:
            p.feed(f.read())
        issues.extend(p.issues)
        css = "\n".join(p.styles)
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            sel, decl = re.sub(r'\s+', ' ', m.group(1)).strip(), m.group(2).lower()
            if "@bottom" in sel or "@top" in sel:
                issues.append(f"page margin box '{sel}' puts text in the header/footer")
            if re.search(r"display\s*:\s*(inline-)?grid", decl):
                issues.append(f"display:grid on '{sel}'")
            if re.search(r"(^|;)\s*columns\s*:|column-count\s*:", decl):
                issues.append(f"CSS columns on '{sel}'")
            if re.search(r"position\s*:\s*(absolute|fixed)", decl):
                issues.append(f"positioned element '{sel}'")
            if re.search(r"float\s*:\s*(left|right)", decl):
                issues.append(f"float on '{sel}'")
            if re.search(r"display\s*:\s*(inline-)?flex", decl):
                # flex is fine for a contact line; flag it when it pushes items apart
                if "space-between" in decl or "space-around" in decl:
                    issues.append(f"flex row with space-between on '{sel}' (date pushed to the right edge)")
    # PDF heuristic: lines with a wide internal gap between two text runs, outside skills lines
    gap_lines = [l for l in pdf_lines if re.search(r"\S\s{12,}\S", l) and not BULLET_RE.match(l)]
    if len(gap_lines) >= 4 and not html_path:
        issues.append(f"{len(gap_lines)} lines with wide column gaps in the PDF text")
    seen, uniq = set(), []
    for i in issues:
        if i not in seen:
            seen.add(i)
            uniq.append(i)
    return uniq


# ---------------------------------------------------------------- JD keywords

TECH_TERMS = [
    "Python", "TypeScript", "JavaScript", "Node.js", "NodeJS", "Node JS", "NestJS", "Nest.js", "Express",
    "React", "ReactJS", "React.js", "Next.js", "Vue", "Angular", "React Native", "HTML", "CSS", "Tailwind",
    "Java", "Golang", "Go", "C#", ".NET", "ASP.NET", "ASP.NET Core", "PHP", "Laravel", "Ruby", "Ruby on Rails",
    "Kotlin", "Swift", "Scala", "Rust", "C++",
    "PostgreSQL", "Postgres", "MySQL", "MongoDB", "Redis", "SQL", "NoSQL", "Elasticsearch", "DynamoDB",
    "GraphQL", "REST", "RESTful", "RESTful APIs", "REST APIs", "API", "APIs", "OpenAPI", "Swagger", "Webhooks",
    "WebSockets", "gRPC", "Microservices", "SOA", "Modular Monolith", "Multi-tenant", "SaaS", "Event-driven",
    "Kafka", "RabbitMQ", "SQS", "BullMQ", "Message queues", "Distributed systems",
    "Docker", "Kubernetes", "Container", "Containers", "Terraform", "Infrastructure-as-code", "Helm",
    "AWS", "GCP", "Azure", "Azure OpenAI", "Cloud", "Lambda", "Cloud Run", "Serverless",
    "CI/CD", "GitLab CI", "GitHub Actions", "Jenkins", "Git", "DevOps", "Linux",
    "Jest", "Vitest", "Playwright", "pytest", "TDD", "Unit testing", "Testing", "Agile", "Scrum", "SDLC",
    "OWASP", "Application security", "Secure coding", "IAM", "OAuth", "RBAC", "Access control",
    "LLM", "LLMs", "LLM APIs", "OpenAI", "Anthropic", "Claude", "LangChain", "RAG", "Retrieval-Augmented Generation",
    "Prompt engineering", "Context window", "Agent", "Agents", "Agentic", "AI agents", "Agent frameworks",
    "MCP", "Evals", "Evaluation", "Guardrails", "Sandbox", "Sandboxes", "Embeddings", "Vector database",
    "n8n", "Zapier", "Make", "Workflow orchestration", "Automation", "Prototyping", "Product discovery",
    "Acceptance criteria", "Stakeholders", "Documentation", "Technical writing", "Notion", "Confluence", "Jira",
    "ERP", "CRM", "HRM", "WMS", "DMS", "Data pipelines", "ETL", "Analytics", "Integration", "System integration",
    "System design", "Architecture", "Platform engineering", "Static code analysis", "AST", "Compiler",
    "Mentoring", "Code review", "English", "Full-stack", "Fullstack", "Backend", "Frontend",
]
ALIASES = {
    "node.js": ["nodejs", "node js", "node"],
    "nodejs": ["node.js", "node js", "node"],
    "react": ["reactjs", "react.js"],
    "reactjs": ["react", "react.js"],
    "nestjs": ["nest.js"],
    "postgresql": ["postgres"],
    "restful": ["rest", "restful apis", "rest apis"],
    "restful apis": ["rest apis", "restful", "rest api", "restful api"],
    "rest apis": ["restful apis", "rest", "restful"],
    "apis": ["api"],
    "api": ["apis"],
    "llm": ["llms"],
    "llms": ["llm"],
    "golang": ["go"],
    "rag": ["retrieval-augmented generation", "retrieval augmented generation"],
    "retrieval-augmented generation": ["rag"],
    "agents": ["agent", "agentic"],
    "agent": ["agents", "agentic"],
    "ai agents": ["agent", "agents", "agentic"],
    "containers": ["container", "docker"],
    "container": ["containers", "docker"],
    "full-stack": ["fullstack", "full stack"],
    "fullstack": ["full-stack", "full stack"],
    "multi-tenant": ["multitenant", "multi tenant", "tenancy"],
    "ci/cd": ["cicd", "ci cd"],
    "gitlab ci": ["gitlabci", "gitlab"],
    ".net": ["dotnet", "asp.net"],
}


def norm(s):
    return re.sub(r"\s+", " ", s.lower().replace("\u2011", "-")).strip()


def contains_term(haystack, term):
    t = norm(term)
    h = norm(haystack)
    variants = [t] + ALIASES.get(t, [])
    for v in variants:
        pat = re.escape(v).replace(r"\ ", r"[\s-]+")
        if re.search(r"(?<![a-z0-9])" + pat + r"(?![a-z0-9+#])", h):
            return True
    return False


def jd_keywords(jd_text):
    # drop YAML front matter
    jd_text = re.sub(r"\A---.*?---\s*", "", jd_text, flags=re.S)
    found = []
    for term in TECH_TERMS:
        if contains_term(jd_text, term) and term not in found:
            # skip a term that is only part of a longer found term (e.g. REST inside RESTful APIs)
            found.append(term)
    pruned = []
    for t in found:
        longer = [u for u in found if u != t and re.search(r"(?<![a-z0-9])" + re.escape(norm(t)) + r"(?![a-z0-9])", norm(u))]
        if longer and norm(t) in ("api", "apis", "rest", "agent", "agents", "container", "containers", "llm", "sql"):
            continue
        pruned.append(t)
    return pruned


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="ATS readiness check for a CV PDF")
    ap.add_argument("pdf")
    ap.add_argument("--jd", help="job description markdown file for keyword coverage")
    ap.add_argument("--html", help="source HTML, for table/column/header checks (defaults to PDF path with .html)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = ap.parse_args()

    html_path = args.html
    if not html_path:
        guess = os.path.splitext(args.pdf)[0] + ".html"
        html_path = guess if os.path.exists(guess) else None

    text = extract_text(args.pdf)
    lines = clean_lines(text)
    sections = split_sections(lines)
    results = []  # (rule, weight, fraction, status, detail)

    def add(rule, weight, frac, detail):
        status = "PASS" if frac >= 0.999 else ("PARTIAL" if frac > 0 else "FAIL")
        results.append({"rule": rule, "weight": weight, "fraction": round(frac, 3), "status": status, "detail": detail})

    contact = check_contact(lines)
    for key, w in (("email", 6), ("phone", 6), ("linkedin", 6)):
        ok, detail = contact[key]
        add(f"{key} in top {TOP_LINES} lines", w, 1.0 if ok else 0.0, detail)

    found, missing = check_headings(sections)
    add("standard section headings", 10, (5 - len(missing)) / 5,
        "found: " + ", ".join(f"{k} ('{v}')" for k, v in found.items()) + (f"; missing: {', '.join(missing)}" if missing else ""))

    n_words, _ = check_summary(sections)
    if n_words is None:
        add("summary <= 70 words", 8, 0.0, "no Summary section found")
    else:
        add("summary <= 70 words", 8, 1.0 if n_words <= SUMMARY_MAX_WORDS else 0.0, f"{n_words} words")

    roles = experience_roles(sections)
    if not roles:
        add("reverse-chronological experience", 10, 0.0, "no dated roles found in Experience")
    else:
        probs = check_order(roles)
        add("reverse-chronological experience", 10, 1.0 if not probs else 0.0,
            f"{len(roles)} roles: " + "; ".join(f"{r['title']} [{r['dates']}]" for r in roles) +
            (" | out of order: " + "; ".join(probs) if probs else ""))

    recent = check_recent(roles)
    if len(recent) < 2:
        frac = 0.0
    else:
        frac = sum(1 for _, _, ok in recent if ok) / 2
    add("3-5 bullets in each of 2 most recent roles", 12, frac,
        "; ".join(f"{t}: {n} bullets" for t, n, _ in recent) or "no roles")

    q, total, share = check_quantified(roles)
    add(">= 40% of experience bullets contain a number", 12,
        1.0 if share >= QUANTIFIED_MIN_SHARE else (share / QUANTIFIED_MIN_SHARE) * 0.5,
        f"{q}/{total} bullets ({share:.0%})")

    longs = check_paragraphs(roles)
    add("no paragraph blocks > 2 lines in Experience", 8, 1.0 if not longs else 0.0,
        "none" if not longs else "; ".join(f"{t}: {n} lines '{s}...'" for t, n, s in longs))

    layout = check_layout(html_path, lines)
    add("no tables, columns, headers or footers", 10, 1.0 if not layout else 0.0,
        ("checked " + html_path + ": " if html_path else "PDF only: ") + ("clean" if not layout else "; ".join(layout)))

    kw = None
    if args.jd:
        with open(args.jd, encoding="utf-8") as f:
            kws = jd_keywords(f.read())
        cv_text = "\n".join(lines)
        matched = [k for k in kws if contains_term(cv_text, k)]
        missing_kw = [k for k in kws if k not in matched]
        cov = len(matched) / len(kws) if kws else 1.0
        kw = {"coverage": round(cov, 3), "matched": matched, "missing": missing_kw}
        add("JD keyword coverage", 12, cov, f"{len(matched)}/{len(kws)} ({cov:.0%})")

    total_w = sum(r["weight"] for r in results)
    score = round(100 * sum(r["weight"] * r["fraction"] for r in results) / total_w)
    failed = [r["rule"] for r in results if r["status"] != "PASS"]
    ok = score >= PASS_SCORE and not failed

    if args.json:
        print(json.dumps({"pdf": args.pdf, "score": score, "pass": ok, "rules": results, "keywords": kw}, indent=2, ensure_ascii=False))
    else:
        print(f"ATS check: {args.pdf}")
        print(f"Score: {score}/100  ({'PASS' if ok else 'FAIL'}; target >= {PASS_SCORE} with no failing rule)\n")
        for r in results:
            pts = r["weight"] * r["fraction"]
            print(f"  [{r['status']:<7}] {r['rule']:<48} {pts:4.1f}/{r['weight']:<3} {r['detail']}")
        if kw:
            print("\n  JD keywords matched: " + ", ".join(kw["matched"]))
            print("  JD keywords missing: " + ", ".join(kw["missing"]))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
