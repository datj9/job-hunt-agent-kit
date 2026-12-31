#!/usr/bin/env python3
"""ATS readiness check for a CV PDF.

Usage:
  python3 scripts/ats_check.py CV.pdf [--jd jobs/company.md] [--keywords "Tableau,dbt"] [--html CV.html] [--json]

Extracts text with pdftotext (poppler) and scores the CV against a fixed set of
ATS rules. Standard library only, apart from the pdftotext binary.

Exit codes:
  0   score >= 85 and all required rules pass
  1   CV needs fixes
  64  usage or environment error (missing file, unreadable PDF, no pdftotext)
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from html.parser import HTMLParser

PASS_SCORE = 85
MAX_PDF_BYTES = 2_500_000
TOP_LINES = 10
SUMMARY_MAX_WORDS = 70
RECENT_MIN, RECENT_MAX = 3, 5
QUANTIFIED_MIN_SHARE = 0.40
PARAGRAPH_MAX_LINES = 2

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MONTH_RE = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
def date_pattern(p):
    return (
        r"(?:(?:tháng|thg\.?)\s*)?(?P<" + p + r"nm>0?[1-9]|1[0-2])\s*/\s*(?P<" + p + r"ny>(?:19|20)\d{2})"
        r"|(?:tháng|thg\.?)\s+(?P<" + p + r"vm>0?[1-9]|1[0-2])\s*(?:năm\s*|,)?\s*(?P<" + p + r"vy>(?:19|20)\d{2})"
        r"|(?:(?P<" + p + r"m>" + MONTH_RE + r")\s+)?(?P<" + p + r"y>(?:19|20)\d{2})"
    )


DATE_RANGE_RE = re.compile(
    "(?:" + date_pattern("s") + ")" + r"\s*(?:[-\u2013\u2014]|\bto\b|\bđến\b|\btới\b)\s*"
    r"(?:" + date_pattern("e") + r"|(?P<present>Present|Current|Now|Ongoing|Today|Hiện\s+tại|Hiện\s+nay|Nay|Bây\s+giờ))",
    re.I)
BULLET_RE = re.compile(r"^\s*(?:[\u2022\u2023\u25aa\u25cf\u25e6\u2043\u00b7\u2219\u25a0\u25cb*]|\-(?=\s)|\u2013(?=\s))\s*")

SECTION_PATTERNS = {
    "summary": r"(professional\s+summary|summary|profile|professional\s+profile|about(\s+me)?|career\s+summary|objective|tóm\s+tắt(\s+(chuyên\s+môn|hồ\s+sơ|bản\s+thân))?|giới\s+thiệu(\s+bản\s+thân)?|mục\s+tiêu(\s+nghề\s+nghiệp)?)",
    "skills": r"((technical|core|key)\s+skills|skills|skills\s*(&|and)\s*(tools|technologies)|technologies|technical\s+expertise|kỹ\s+năng(\s+(chuyên\s+môn|kỹ\s+thuật|chính))?)",
    "experience": r"((work|professional|employment|relevant)\s+(experience|history)|experience|work\s+history|employment|kinh\s+nghiệm(\s+(làm\s+việc|chuyên\s+môn|nghề\s+nghiệp))?)",
    "education": r"(education|education\s*(&|and)\s*(certifications|training)|academic\s+background|(trình\s+độ\s+)?học\s+vấn)",
    "projects": r"((selected|personal|side|key|open[\s-]source)\s+projects?|projects?|dự\s+án(\s+(cá\s+nhân|tiêu\s+biểu))?)",
}
OTHER_HEADINGS = r"(languages?|certifications?|awards|interests|references|publications|contact|activities|volunteer(ing)?|ngoại\s+ngữ|ngôn\s+ngữ|chứng\s+chỉ|giải\s+thưởng|sở\s+thích)"


def error(message):
    print("error: " + message, file=sys.stderr)
    sys.exit(64)


def extract_text(pdf):
    if not shutil.which("pdftotext"):
        error("pdftotext not found. Install poppler: brew install poppler (macOS) or sudo apt-get install poppler-utils (Debian/Ubuntu).")
    out = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True)
    if out.returncode != 0:
        error("pdftotext failed: " + out.stderr.strip())
    return unicodedata.normalize("NFC", out.stdout)


PAGE_NUMBER_RE = r"(?:(?:page|trang)\s+\d+(?:\s*(?:of|/)\s*\d+)?|\d{1,2}\s*/\s*\d{1,2})"
PAGE_MARK_RE = re.compile(
    r"file://|^" + PAGE_NUMBER_RE + r"$|\s{3,}" + PAGE_NUMBER_RE + r"$"
    r"|^\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}",
    re.I)


def clean_lines_and_markers(text):
    lines, markers = [], []
    for page in text.split("\f"):
        plines = page.split("\n")
        nonempty = [i for i, l in enumerate(plines) if l.strip()]
        edges = {nonempty[0], nonempty[-1]} if nonempty else set()
        for i, rawline in enumerate(plines):
            line = rawline.rstrip()
            st = line.strip()
            is_page = bool(re.match(r"^page\s+\d+(\s+of\s+\d+)?$", st, re.I)
                           or re.search(r"\s{3,}page\s+\d+\s+of\s+\d+\s*$", line, re.I))
            if not BULLET_RE.match(line) and ((i in edges and PAGE_MARK_RE.search(st)) or is_page):
                markers.append(st)
                continue
            lines.append(line)
    return lines, markers


def clean_lines(text):
    """Return layout lines with page numbers and running footers removed."""
    return clean_lines_and_markers(text)[0]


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
    return re.findall(r"[^\W_][\w'’+.#/-]*", text, flags=re.U)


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
    missing = [s for s in ("summary", "skills", "experience", "education") if s not in found]
    return found, missing


def check_summary(sections):
    for name, _, body in sections:
        if name == "summary":
            text = " ".join(l.strip() for l in body if l.strip())
            return len(words(text)), text
    return None, ""


def date_value(m, p, end=False):
    g = m.groupdict()
    if g.get(p + "ny"):
        return int(g[p + "ny"]) * 12 + int(g[p + "nm"])
    if g.get(p + "vy"):
        return int(g[p + "vy"]) * 12 + int(g[p + "vm"])
    mon = g.get(p + "m")
    month = MONTHS[mon[:3].lower()] if mon else (12 if end else 1)
    return int(g[p + "y"]) * 12 + month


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
        if (current is not None and not is_bullet and current["last"] == "bullet"
                and not prev_blank and (len(line) - len(line.lstrip())) > current["indent"]
                and (len(line) - len(line.lstrip())) >= 2):
            # A wrapped bullet can itself contain a date range; keep it in the bullet.
            current["bullets"][-1] += " " + s
            prev_blank = False
            continue
        m = DATE_RANGE_RE.search(s)
        if m and not is_bullet and len(re.sub(r'\s{2,}', ' ', s)) < 140:
            flush_block()
            start = date_value(m, "s")
            if m.group("present"):
                end = 9999 * 12
            else:
                end = date_value(m, "e", end=True)
            title = s[:m.start()].strip(" |,\u00b7-\u2013\u2014")
            current = {"title": title or s, "start": start, "end": end, "dates": m.group(0),
                       "bullets": [], "blocks": [], "last": None, "indent": len(line) - len(line.lstrip())}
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


TECH_NUMBER_RE = re.compile(
    r"(?<!\w)(?:OAuth|OpenID|React|Angular|Vue|Python|Java|Node(?:\.js)?|HTML|CSS|HTTP|ISO(?:/IEC)?|"
    r"TLS|SSL|ES|GPT|Web|Windows|Ubuntu|JavaScript|TypeScript|\.NET|ASP\.NET|Django|Laravel|"
    r"Spring(?:\s+Boot)?|PostgreSQL|MySQL|PHP|Ruby|Go|version|ver\.?|v)\s*-?\s*\d+(?:[.\-/]\d+)*(?:-[A-Z]+)?",
    re.I)


def quantified(bullet):
    """Count standalone quantities, not digits inside product names or versions."""
    text = TECH_NUMBER_RE.sub(" ", bullet)
    return bool(re.search(r"(?<![\w.])\d+(?:[.,]\d+)*(?:%|x|×|k|ms|min|kb|mb|gb|tb|m|s|h|bn|b|rps|qps)?(?!\w)", text, re.I))


def check_quantified(roles):
    bullets = [b for r in roles for b in r["bullets"]]
    q = [b for b in bullets if quantified(b)]
    share = len(q) / len(bullets) if bullets else 0.0
    return len(q), len(bullets), share


def check_paragraphs(roles):
    long_blocks = []
    for r in roles:
        for blk in r["blocks"]:
            if len(blk) > PARAGRAPH_MAX_LINES:
                long_blocks.append((r["title"], len(blk), blk[0][:80]))
    return long_blocks


def css_issues(decl, sel):
    decl = decl.lower()
    issues = []
    if "@bottom" in sel or "@top" in sel:
        issues.append(f"page margin box '{sel}' puts text in the header/footer")
    if re.search(r"display\s*:\s*(inline-)?(flex|grid)\b", decl):
        issues.append(f"flex or grid layout on '{sel}'")
    if re.search(r"(^|;)\s*columns?\s*:|column-count\s*:|column-width\s*:", decl):
        issues.append(f"CSS columns on '{sel}'")
    if re.search(r"position\s*:\s*(absolute|fixed)", decl):
        issues.append(f"positioned element '{sel}'")
    if re.search(r"float\s*:\s*(left|right)", decl):
        issues.append(f"float on '{sel}'")
    hidden = re.search(
        r"display\s*:\s*none|visibility\s*:\s*(hidden|collapse)|opacity\s*:\s*0(?:\.0+)?\s*(?:;|!|$)"
        r"|(?<![-\w])color\s*:\s*(?:white|transparent|#fff(?:fff)?(?:ff)?\b|rgba?\(\s*255\s*[, ]\s*255\s*[, ]\s*255"
        r"|rgba\([^)]*,\s*0(?:\.0+)?\s*\))", decl)
    tiny = False
    sizes = re.findall(r"(?<![-\w])font-size\s*:\s*(\d*\.?\d+)\s*(px|pt|em|rem|%)?", decl)
    sizes += [(a, b) for a, b in re.findall(r"(?<![-\w])font\s*:\s*(?:\w+\s+)*?(\d*\.?\d+)(px|pt|em|rem|%)", decl)]
    limits = {"px": 6, "pt": 6, "em": 0.5, "rem": 0.5, "%": 50, "": 1}
    for value, unit in sizes:
        if float(value) == 0 or float(value) < limits[unit]:
            tiny = True
    if hidden or tiny:
        issues.append(f"hidden or tiny text on '{sel}'")
    if re.search(r"text-indent\s*:\s*-\d{3,}", decl):
        issues.append(f"hidden text on '{sel}'")
    return issues


class LayoutParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.issues = []
        self.styles = []
        self.in_style = False
        self.in_title = False
        self.title = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        style = a.get("style") or ""
        if tag == "table":
            self.issues.append("<table> element (tables can scramble reading order)")
        if tag in ("header", "footer"):
            self.issues.append(f"<{tag}> element")
        if tag == "img":
            self.issues.append("<img> element (text in images is not parsed)")
        if tag in ("svg", "canvas"):
            self.issues.append(f"<{tag}> element")
        if "hidden" in a:
            self.issues.append(f"hidden attribute on <{tag}>")
        if a.get("color") and (a.get("color") or "").lower() in ("white", "#fff", "#ffffff", "transparent"):
            self.issues.append(f"hidden text color on <{tag}>")
        if style:
            self.issues.extend(css_issues(style, f"inline <{tag}>"))
        if tag == "style":
            self.in_style = True
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_style:
            self.styles.append(data)
        if self.in_title:
            self.title += data


def inspect_layout(html_path, text):
    issues = []
    p = LayoutParser()
    if html_path:
        with open(html_path, encoding="utf-8") as f:
            p.feed(f.read())
        issues.extend(p.issues)
        css = re.sub(r"/\*.*?\*/", "", "\n".join(p.styles), flags=re.S)
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            sel = re.sub(r"\s+", " ", m.group(1)).strip()
            issues.extend(css_issues(m.group(2), sel))

    lines, markers = clean_lines_and_markers(text)
    for marker in markers:
        issues.append(f"PDF header or footer: '{marker}'")
    gap_lines = [l for l in lines if re.search(r"\S\s{12,}\S", l) and not BULLET_RE.match(l)]
    if len(gap_lines) >= 4:
        issues.append(f"{len(gap_lines)} lines with wide column gaps in the PDF text")

    # Side-by-side tables or columns can also leave repeated smaller gaps.
    medium = [l for l in lines if re.search(r"\S\s{6,}\S", l) and not BULLET_RE.match(l)]
    if len(medium) >= 6 and len(gap_lines) < 4:
        issues.append(f"{len(medium)} lines with column gaps in the PDF text")

    def unique(items):
        out = []
        for item in items:
            if item not in out:
                out.append(item)
        return out

    issues = unique(issues)
    hidden = [i for i in issues if "hidden" in i]
    layout = [i for i in issues if "hidden" not in i]
    return layout, hidden, p.title


def placeholders(text, title=""):
    combined = text + "\n" + title
    found = []
    for pat in (r"\bexample\.(?:com|org|net)\b", r"/(?:in/)?example(?![\w-])",
                r"\bExample Software Co\b", r"\bSample Digital Agency\b", r"\bExample University\b",
                r"\[(?:your|insert)[^\]]*\]"):
        for m in re.finditer(pat, combined, re.I):
            if m.group(0) not in found:
                found.append(m.group(0))
    for m in re.finditer(r"(?<!\w)(?:\+?84|0)[\s\d().-]{7,}\d", combined):
        digits = re.sub(r"\D", "", m.group(0))
        if digits.startswith("84"):
            rest = digits[2:]
        else:
            rest = digits[1:]
        if len(rest) >= 7 and set(rest) == {"0"}:
            found.append(m.group(0).strip())
    name = re.search(r"\bAlex Tran\b", combined, re.I)
    if name:
        # The template's sample name is also a real person's name. Accept it when
        # the contact details have been replaced with real ones.
        contacts = re.findall(
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
            r"|(?:linkedin\.com/in/|github\.com/)[\w.-]+", combined, re.I)
        fake = [c for c in contacts if re.search(
            r"\bexample\.(?:com|org|net)\b|^github\.com/example$|^linkedin\.com/in/example$", c, re.I)]
        if not contacts or fake:
            found.insert(0, name.group(0))
    return found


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

SYNONYM_GROUPS = [
    ["Node.js", "NodeJS", "Node JS", "Node"],
    ["NestJS", "Nest.js"],
    ["React", "ReactJS", "React.js"],
    ["Go", "Golang"],
    ["PostgreSQL", "Postgres"],
    ["REST", "RESTful", "REST API", "RESTful API", "REST APIs", "RESTful APIs"],
    ["API", "APIs"],
    ["LLM", "LLMs"],
    ["RAG", "Retrieval-Augmented Generation", "Retrieval Augmented Generation"],
    ["Full-stack", "Fullstack", "Full stack"],
    ["Multi-tenant", "Multitenant", "Multi tenant"],
    ["CI/CD", "CICD", "CI CD", "continuous integration and delivery",
     "continuous integration and continuous delivery", "continuous integration and continuous deployment"],
    ["AWS", "Amazon Web Services"],
    ["GCP", "Google Cloud Platform"],
    ["Kubernetes", "K8s"],
    ["Container", "Containers"],
    [".NET", "dotnet"],
    ["GitLab CI", "GitLabCI", "GitLab-CI"],
    ["Sandbox", "Sandboxes"],
    ["Backend", "Back-end"],
    ["Frontend", "Front-end"],
    ["Agent", "Agents"],
]
# Related terms are reported only as alias matches, never as the requested keyword.
RELATED = {
    "containers": ["Docker"],
    "gitlab ci": ["GitLab"],
    "ai agents": ["agents", "agent", "agentic"],
    "agent": ["agentic"],
    "multi-tenant": ["tenancy"],
    ".net": ["ASP.NET"],
    "test-driven development": ["TDD"],
    "tdd": ["test-driven development"],
}

# Words that are also ordinary English. Only the product's capitalization counts.
AMBIGUOUS = {
    "make": ("Make", r"sure|it|the|a|an|use|decisions?|your|our|their|this|that|changes|sense|things|them|us|me|you|improvements|mistakes|room|time|every|each|better|progress|available|yourself|people|customers|users|more|new|something|anything"),
    "go": ("Go", r"the|to|back|ahead|beyond|from|through|into|out|above|a|an|away|live|deeper|further|extra|over|on|forward|deep|get|do|there|here|up|down|after|around|below|inside|outside|straight|fast|faster|home|beyond"),
    "rest": ("REST", r"of"),
    "express": ("Express", r"your|yourself|yourselves|our|their|my|his|her|ideas|opinions|interest|thoughts|views"),
    "swift": ("Swift", r"feedback|responses?|actions?|delivery|resolution|decisions?|adoption|communication|replies|support|progress|recovery|changes?"),
    "react": ("React", r"(?!)"),
    "notion": ("Notion", r"(?!)"),
    "helm": ("Helm", r"(?!)"),
}


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s).lower().replace("\u2011", "-")).strip()


GROUP_OF = {}
for group in SYNONYM_GROUPS:
    for member in group:
        GROUP_OF[norm(member)] = group


def group_id(term):
    group = GROUP_OF.get(norm(term))
    return norm(group[0]) if group else norm(term)


def aliases_of(term):
    group = GROUP_OF.get(norm(term), [])
    result = [g for g in group if norm(g) != norm(term)]
    candidates = [norm(term)] + [norm(g) for g in group]
    for c in candidates:
        for related in RELATED.get(c, []):
            if related not in result:
                result.append(related)
    return result


def find_term(haystack, term):
    """Return the match for a literal term, honoring capitalization of ambiguous words."""
    t = re.sub(r"\s+", " ", unicodedata.normalize("NFC", term).replace("\u2011", "-")).strip()
    h = re.sub(r"\s+", " ", unicodedata.normalize("NFC", haystack).replace("\u2011", "-"))
    if not t:
        return None
    pat = re.escape(t).replace(r"\ ", r"\s+")
    flag = re.I
    ambiguous = None
    low = t.lower()
    if low in AMBIGUOUS:
        ambiguous = AMBIGUOUS[low]
        pat = re.escape(ambiguous[0])
        flag = 0
    elif low.startswith("rest "):
        flag = 0
        # Allow any case for the words after REST, but keep REST uppercase.
        suffix = t[4:]
        pat = "REST" + "".join("(?i:" + re.escape(c) + ")" if c != " " else r"\s+" for c in suffix)
    before = r"(?<!\w)"
    after = r"(?![\w+#])"
    for m in re.finditer(before + pat + after, h, flags=flag):
        if ambiguous:
            following = re.match(r"\s+([\w-]+)", h[m.end():])
            if following and re.fullmatch(ambiguous[1], following.group(1), re.I):
                continue
        preceding, rest = h[:m.start()], h[m.end():]
        if low == "go" and re.match(r"[-\u2010-\u2015]", rest):
            continue
        if low == "make":
            before_list = re.search(r"(?:[,;/|]\s*|\b(?:and|or|và|hoặc)\s+)$", preceding, re.I)
            after_list = re.match(r"\s*(?:[,;/|]|\b(?:and|or|và|hoặc)\b)", rest, re.I)
            if not (before_list or after_list):
                continue
            # "Make architectural decisions, ..." is not a tool list.
            if not before_list and re.match(r"\s+[a-z]", rest) and not re.match(r"\s+(?:and|or|và|hoặc)\b", rest):
                continue
        return m
    return None


JD_METADATA_LABELS = "|".join([
    "Company", "Role", "URL", "Source", "Location", "Salary", "Posted", "Closes",
    "Language", "Saved", "Full JD", "Education", "Experience", "Type", "Apply",
    "Age", "Headcount", "Posting status", "Other listing", "Meaning of harness", r'Meaning of "[^"]+"',
])


def jd_body(jd_text):
    """Remove saved-file metadata and personal notes, keeping the actual job description."""
    text = unicodedata.normalize("NFC", jd_text).lstrip("\ufeff")
    text = re.sub(r"\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|$)", "", text, count=1, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.split(r"(?im)^#{1,6}\s*Match\s+notes\b.*$", text, maxsplit=1)[0]
    lines = text.splitlines()
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    has_title = i < len(lines) and bool(re.match(r"^#[ \t]+", lines[i]))
    if has_title:
        i += 1

    in_metadata = False
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        is_metadata = bool(re.match(
            r"^\s*[-*+]\s+(?:\*\*)?(?:" + JD_METADATA_LABELS + r")(?:\*\*\s*:|\s*:\s*\*\*|\s*:)",
            line, re.I))
        if is_metadata:
            in_metadata = True
            i += 1
            continue
        if in_metadata and re.match(r"^\s{2,}\S", line):
            i += 1
            continue
        break
    return "\n".join(lines[i:]).strip()


def parse_keywords(value):
    seen = set()
    out = []
    for item in value.split(","):
        item = item.strip()
        if item and group_id(item) not in seen:
            seen.add(group_id(item))
            out.append(item)
    return out


def without_company_name(jd_text, body):
    """Ignore a multiword employer name repeated in the body, such as "Acme Cloud"."""
    names = re.findall(
        r"(?im)^\s*[-*+]\s+(?:\*\*Company(?::\*\*|\*\*:)|Company:)\s*(.+?)\s*$", jd_text)
    front = re.match(r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n---", jd_text, re.S)
    if front:
        names += re.findall(r"(?m)^company:\s*[\"']?(.+?)[\"']?\s*$", front.group(1))
    for name in names:
        name = name.strip().strip('"')
        if len(name.split()) >= 2:
            body = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", " ", body)
    return body


def keyword_body(jd_text):
    return without_company_name(jd_text, jd_body(jd_text))


def jd_keywords(jd_text, extra=None):
    body = keyword_body(jd_text)
    found = []
    for term in TECH_TERMS:
        m = find_term(body, term)
        if not m:
            continue
        for alias in GROUP_OF.get(norm(term), []):
            if alias == "Node":
                continue
            alt = find_term(body, alias)
            if alt and alt.start() < m.start():
                m = alt
        actual = m.group(0)
        variants = GROUP_OF.get(norm(term)) or [term]
        canonical = next((v for v in [term] + variants if norm(v) == norm(actual)), actual)
        found.append((m.start(), canonical))
    found.sort(key=lambda x: x[0])

    pruned = []
    seen = set()
    for _, term in found:
        gid = group_id(term)
        if gid not in seen:
            seen.add(gid)
            pruned.append(term)

    result = []
    for t in pruned:
        longer = [
            u for u in pruned
            if group_id(u) != group_id(t)
            and any(re.search(r"(?<!\w)" + re.escape(norm(v)) + r"(?!\w)", norm(u))
                    for v in (GROUP_OF.get(norm(t)) or [t]))
        ]
        if longer and group_id(t) in ("api", "rest", "agent", "container", "llm", "sql"):
            continue
        result.append(t)
    present = {group_id(t) for t in result}
    for term in extra or []:
        if group_id(term) not in present:
            present.add(group_id(term))
            result.append(term)
    return result


def match_keywords(cv_text, kws, jd_text=None):
    matched, alias_only, missing = [], [], []
    body = keyword_body(jd_text) if jd_text else ""
    for k in kws:
        if find_term(cv_text, k):
            matched.append(k)
            continue
        # If the JD itself used another spelling and the CV uses that spelling, it is exact.
        variants = [a for a in GROUP_OF.get(norm(k), []) if norm(a) != norm(k)]
        shared = next((a for a in variants if body and find_term(body, a) and find_term(cv_text, a)), None)
        if shared:
            matched.append(shared)
            continue
        alias = next((a for a in aliases_of(k) if find_term(cv_text, a)), None)
        if alias:
            alias_only.append({"keyword": k, "cv": find_term(cv_text, alias).group(0)})
        else:
            missing.append(k)
    return matched, alias_only, missing


# ---------------------------------------------------------------- main

class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{self.prog}: error: {message}", file=sys.stderr)
        sys.exit(64)


def check_file(path, label):
    if not os.path.isfile(path):
        error(f"{label} file not found: {path}")


def pdf_metadata(pdf, text):
    """Read the PDF title and page count; fall back to pdftotext page breaks."""
    chunks = text.split("\f")
    if chunks and not chunks[-1].strip():
        chunks.pop()
    pages = len(chunks)
    title = ""
    if shutil.which("pdfinfo"):
        env = dict(os.environ, LC_ALL="C.UTF-8")
        out = subprocess.run(["pdfinfo", "-enc", "UTF-8", pdf], capture_output=True, text=True, env=env)
        if out.returncode == 0:
            m = re.search(r"^Pages:\s+(\d+)", out.stdout, re.M)
            if m:
                pages = int(m.group(1))
            m = re.search(r"^Title:\s*(.*)$", out.stdout, re.M)
            if m:
                title = m.group(1).strip()
    return pages, title


def main(argv=None):
    ap = Parser(description="ATS readiness check for a CV PDF",
                epilog="Exit codes: 0 pass, 1 CV needs fixes, 64 usage or environment error.")
    ap.add_argument("pdf")
    ap.add_argument("--jd", help="job description markdown file for keyword coverage")
    ap.add_argument("--keywords", help='additional comma-separated keywords, e.g. "Tableau,dbt"; usable without --jd')
    ap.add_argument("--html", help="source HTML, for table/column/header checks (defaults to PDF path with .html)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = ap.parse_args(argv)

    extra = []
    if args.keywords is not None:
        extra = parse_keywords(args.keywords)
        if not extra:
            ap.error("--keywords needs at least one comma-separated keyword")

    check_file(args.pdf, "PDF")
    html_path = args.html
    if html_path:
        check_file(html_path, "HTML")
    else:
        guess = os.path.splitext(args.pdf)[0] + ".html"
        html_path = guess if os.path.exists(guess) else None
    if args.jd:
        check_file(args.jd, "JD")

    try:
        return run(args, html_path, extra)
    except (OSError, UnicodeError) as e:
        error(str(e))


def run(args, html_path, extra):
    text = extract_text(args.pdf)
    lines = clean_lines(text)
    sections = split_sections(lines)
    results = []

    def add(rule, weight, frac, detail, required=False):
        status = "PASS" if frac >= 0.999 else ("PARTIAL" if frac > 0 else "FAIL")
        results.append({"rule": rule, "weight": weight, "fraction": round(frac, 3), "status": status,
                        "required": required, "detail": detail})

    contact = check_contact(lines)
    for key, w in (("email", 6), ("phone", 6), ("linkedin", 6)):
        ok, detail = contact[key]
        add(f"{key} in top {TOP_LINES} lines", w, 1.0 if ok else 0.0, detail, required=key in ("email", "phone"))

    found, missing = check_headings(sections)
    add("standard section headings", 10, (4 - len(missing)) / 4,
        "found: " + ", ".join(f"{k} ('{v}')" for k, v in found.items()) + (f"; missing: {', '.join(missing)}" if missing else ""),
        required=True)

    n_words, _ = check_summary(sections)
    if n_words is None:
        add("summary <= 70 words", 8, 0.0, "no Summary section found")
    else:
        add("summary <= 70 words", 8, 1.0 if 0 < n_words <= SUMMARY_MAX_WORDS else 0.0, f"{n_words} words")

    roles = experience_roles(sections)
    if not roles:
        add("reverse-chronological experience", 10, 0.0, "no dated roles found in Experience", required=True)
    else:
        probs = check_order(roles)
        add("reverse-chronological experience", 10, 1.0 if not probs else 0.0,
            f"{len(roles)} roles: " + "; ".join(f"{r['title']} [{r['dates']}]" for r in roles) +
            (" | out of order: " + "; ".join(probs) if probs else ""), required=True)

    recent = check_recent(roles)
    frac = sum(1 for _, _, ok in recent if ok) / len(recent) if recent else 0.0
    add("3-5 bullets in each of the recent roles", 12, frac,
        "; ".join(f"{t}: {n} bullets" for t, n, _ in recent) or "no roles")

    q, total, share = check_quantified(roles)
    add(">= 40% of experience bullets contain a number", 12,
        1.0 if share >= QUANTIFIED_MIN_SHARE else (share / QUANTIFIED_MIN_SHARE) * 0.5,
        f"{q}/{total} bullets ({share:.0%})")

    longs = check_paragraphs(roles)
    add("no paragraph blocks > 2 lines in Experience", 8, 1.0 if not longs else 0.0,
        "none" if not longs else "; ".join(f"{t}: {n} lines '{s}...'" for t, n, s in longs))

    layout, hidden, html_title = inspect_layout(html_path, text)
    add("no tables, columns, headers or footers", 10, 1.0 if not layout else 0.0,
        ("checked PDF and " + html_path + ": " if html_path else "PDF only: ") + ("clean" if not layout else "; ".join(layout)),
        required=True)

    pages, pdf_title = pdf_metadata(args.pdf, text)
    source = ""
    if html_path:
        with open(html_path, encoding="utf-8") as f:
            source = f.read()
    # Check link targets too; a visible link can hide a placeholder href.
    links = " ".join(re.findall(r"""href\s*=\s*["']([^"']*)["']""", source, re.I))
    left = placeholders(text + "\n" + links, html_title + "\n" + pdf_title)
    add("no leftover template data", 8, 0.0 if left else 1.0,
        ("replace with real data: " + ", ".join(left)) if left else "none", required=True)
    if html_path:
        add("no hidden text", 6, 0.0 if hidden else 1.0, "; ".join(hidden) if hidden else "none", required=True)
    else:
        results.append({"rule": "no hidden text", "weight": 0, "fraction": 0.0, "status": "SKIPPED",
                        "required": False, "detail": "not checked: no source HTML; pass --html to check it"})

    size = os.path.getsize(args.pdf)
    limits = []
    if size >= MAX_PDF_BYTES:
        limits.append(f"{size / 1_000_000:.2f} MB (must be under 2.5 MB)")
    if pages > 2:
        limits.append(f"{pages} pages (maximum 2)")
    if pages == 0 or not text.strip():
        limits.append("no extractable text")
    add("PDF under 2.5 MB and at most 2 pages", 6, 0.0 if limits else 1.0,
        "; ".join(limits) if limits else f"{pages} page(s), {size / 1000:.0f} KB", required=True)

    kw = None
    warnings = []
    if args.jd or extra:
        jd_text = ""
        if args.jd:
            with open(args.jd, encoding="utf-8-sig") as f:
                jd_text = f.read()
        kws = jd_keywords(jd_text, extra)
        if not kws:
            kw = {"coverage": None, "matched": [], "alias_only": [], "missing": []}
            results.append({"rule": "JD keyword coverage", "weight": 0, "fraction": 0.0, "status": "SKIPPED",
                            "required": False, "detail": 'not checked: no recognized keywords; pass --keywords "Tableau,dbt"'})
        else:
            matched, alias_only, missing_kw = match_keywords("\n".join(lines), kws, jd_text)
            cov = (len(matched) + 0.5 * len(alias_only)) / len(kws)
            kw = {"coverage": round(cov, 3), "matched": matched, "alias_only": alias_only, "missing": missing_kw}
            if cov < 0.50:
                warnings.append(
                    f"Low JD keyword coverage ({cov:.0%}). An ATS format pass does not mean this CV matches the job. "
                    "Review the missing keywords and add only those that truthfully describe the user's experience.")
            add("JD keyword coverage", 12, cov,
                f"{len(matched)}/{len(kws)} exact, {len(alias_only)} alias only ({cov:.0%})")

    total_w = sum(r["weight"] for r in results)
    score = round(100 * sum(r["weight"] * r["fraction"] for r in results) / total_w)
    failed = [r["rule"] for r in results if r["required"] and r["status"] != "PASS"]
    ok = score >= PASS_SCORE and not failed

    if args.json:
        print(json.dumps({"pdf": args.pdf, "score": score, "pass": ok, "failed_required": failed,
                          "rules": results, "keywords": kw, "warnings": warnings}, indent=2, ensure_ascii=False))
    else:
        print(f"ATS check: {args.pdf}")
        print(f"Score: {score}/100  ({'PASS' if ok else 'FAIL'}; target >= {PASS_SCORE} and all required rules pass)")
        if failed:
            print("Required rules failing: " + ", ".join(failed))
        for warning in warnings:
            print("WARNING: " + warning)
        print()
        for r in results:
            pts = r["weight"] * r["fraction"]
            mark = "*" if r["required"] else " "
            print(f"  [{r['status']:<7}]{mark}{r['rule']:<48} {pts:4.1f}/{r['weight']:<3} {r['detail']}")
        print("\n  * required rule")
        if kw and kw["coverage"] is not None:
            print("\n  JD keywords matched: " + (", ".join(kw["matched"]) or "none"))
            print("  JD keywords alias only: " +
                  (", ".join(f"{a['keyword']} (CV: {a['cv']})" for a in kw["alias_only"]) or "none"))
            print("  JD keywords missing: " + (", ".join(kw["missing"]) or "none"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
