import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unicodedata
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ats_check as ats
import export_docx

CHROME = next(
    (shutil.which(c) for c in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(c)),
    None,
)
if not CHROME:
    mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if os.path.exists(mac):
        CHROME = mac

CV = """Linh Pham
linh@mail.test | +84 912 345 678 | linkedin.com/in/linhpham | Ho Chi Minh City

Summary
Backend engineer building payment services in Python.

Skills
Languages: Python, SQL

Experience
Backend Engineer, Northwind Co. | Jan 2023 – Present | Ho Chi Minh City
• Built APIs used by 12 internal teams.
• Added indexes to reduce database load.
• Reviewed code with other engineers.

Education
B.Sc. Computer Science | 2016 – 2020
"""

VI_CV = """Linh Phạm
linh@mail.test | +84 912 345 678 | linkedin.com/in/linhpham | Hồ Chí Minh

Tóm tắt
Kỹ sư phần mềm có kinh nghiệm phát triển hệ thống thanh toán.

Kỹ năng
Ngôn ngữ: Python, SQL

Kinh nghiệm làm việc
Kỹ sư phần mềm, Công ty Bắc | Tháng 1/2023 – Hiện tại | Hồ Chí Minh
• Xây dựng API cho 12 nhóm nội bộ.
• Tối ưu cơ sở dữ liệu.
• Kiểm tra mã nguồn cùng đồng nghiệp.

Lập trình viên, Công ty Nam | 06/2020 – 12/2022 | Hồ Chí Minh
• Phát triển 3 ứng dụng web.
• Viết kiểm thử tự động.
• Hướng dẫn nhân viên mới.

Học vấn
Đại học Bách khoa | 2016 – 2020
"""


def filled_template():
    """Fill the shipped template with fictional data for testing only."""
    s = (ROOT / "templates/cv-template.html").read_text(encoding="utf-8")
    replacements = [
        ("Alex Tran", "Linh Pham"),
        ("alex@example.com", "linh@mail.test"),
        ("+84 00 000 0000", "+84 912 345 678"),
        ("linkedin.com/in/example", "linkedin.com/in/linhpham"),
        ("github.com/example", "github.com/linhpham"),
        ("Example Software Co.", "Northwind Software Co."),
        ("Sample Digital Agency", "Contoso Digital Agency"),
        ("Example University", "Contoso University"),
    ]
    for old, new in replacements:
        s = s.replace(old, new)
    return s


class TempCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def run_text(self, text=CV, html=None, jd=None, extra=(), size=None):
        pdf = self.tmp / "cv.pdf"
        pdf.write_bytes(b"%PDF-1.4 test")
        if size:
            with pdf.open("r+b") as f:
                f.truncate(size)
        h = self.tmp / "cv.html"
        if html is not None:
            h.write_text(html, encoding="utf-8")
        elif h.exists():
            h.unlink()
        args = [str(pdf), "--json", *extra]
        if jd is not None:
            j = self.tmp / "jd.md"
            j.write_text(jd, encoding="utf-8")
            args += ["--jd", str(j)]
        out = io.StringIO()
        with mock.patch.object(ats, "extract_text", return_value=unicodedata.normalize("NFC", text)), \
             mock.patch.object(ats, "pdf_metadata", side_effect=lambda p, t: (
                 len(t.rstrip("\f").split("\f")), "")), \
             contextlib.redirect_stdout(out):
            code = ats.main(args)
        return code, json.loads(out.getvalue())

    def rule(self, result, name):
        return next(r for r in result["rules"] if r["rule"] == name)


class ParsingTests(TempCase):
    def test_sections_and_contact(self):
        lines = CV.splitlines()
        sections = ats.split_sections(lines)
        found, missing = ats.check_headings(sections)
        self.assertEqual(missing, [])
        self.assertNotIn("projects", found)
        contact = ats.check_contact(lines)
        self.assertTrue(contact["email"][0])
        self.assertEqual(contact["phone"][1], "+84 912 345 678")
        self.assertTrue(contact["linkedin"][0])

    def test_wrapped_bullet_with_dates_stays_in_bullet(self):
        text = CV.replace(
            "• Added indexes to reduce database load.",
            "• Led the database work during the\n  2024 - 2025 migration to the new stack.")
        roles = ats.experience_roles(ats.split_sections(text.splitlines()))
        self.assertEqual(len(roles), 1)
        self.assertEqual(len(roles[0]["bullets"]), 3)
        self.assertIn("2024 - 2025 migration", roles[0]["bullets"][1])

    def test_next_role_after_bullet_without_blank_line(self):
        text = """Experience
Backend Engineer, Northwind Co. | Jan 2023 – Present
• Built APIs.
Developer, Contoso Ltd | Jan 2020 – Dec 2022
• Built websites.
"""
        roles = ats.experience_roles(ats.split_sections(text.splitlines()))
        self.assertEqual(len(roles), 2)

    def test_vietnamese(self):
        code, result = self.run_text(unicodedata.normalize("NFD", VI_CV))
        self.assertEqual(code, 0, result)
        summary = self.rule(result, "summary <= 70 words")
        self.assertEqual(summary["detail"], "13 words")
        roles = ats.experience_roles(ats.split_sections(VI_CV.splitlines()))
        self.assertEqual([r["dates"] for r in roles], ["Tháng 1/2023 – Hiện tại", "06/2020 – 12/2022"])
        for dates in ("Tháng 3 2021 đến nay", "2021 tới hiện tại", "tháng 3 năm 2021 – tháng 5 năm 2022"):
            self.assertIsNotNone(ats.DATE_RANGE_RE.search(dates), dates)

    def test_optional_projects_and_single_role(self):
        code, result = self.run_text()
        self.assertEqual(code, 0, result)
        self.assertEqual(self.rule(result, "standard section headings")["status"], "PASS")
        self.assertEqual(self.rule(result, "3-5 bullets in each of the recent roles")["status"], "PASS")

    def test_quantification_ignores_technology_numbers(self):
        for text in (
            "Deployed services on EC2 and S3.",
            "Implemented OAuth2 and OAuth 2.0.",
            "Managed K8s clusters.",
            "Migrated to Python 3 and React 19.",
            "Followed ISO 27001 and TLS 1.3.",
        ):
            self.assertFalse(ats.quantified(text), text)
        for text in ("Built APIs for 14 services.", "Handled ~100 reports/day.",
                     "Cut load time by 30%.", "Moved S3 data for 7 teams.", "Saved $1,200 per month.",
                     "Reduced p95 latency from 800ms to 200ms.", "Stored 50GB.", "Migrated 2TB.",
                     "Cut the job to 12min.", "Processed $3B in payments.", "Handled 500rps."):
            self.assertTrue(ats.quantified(text), text)


class KeywordTests(TempCase):
    def test_only_jd_body_is_used(self):
        jd = (ROOT / "templates/example-jd.md").read_text(encoding="utf-8")
        jd += "\n- **Gaps:** Kafka, Terraform\n"
        kws = ats.jd_keywords(jd)
        for term in ("Cloud", "Agent", "AI agents", "Kafka", "Terraform"):
            self.assertNotIn(term, kws)
        self.assertIn("TypeScript", kws)
        self.assertIn("PostgreSQL", kws)

    def test_front_matter_and_raw_jd(self):
        jd = "---\ncompany: Acme Cloud\n---\n# Acme Cloud - Rust Engineer\n\n- **Source:** Docker\n\n## Requirements\nPython and cloud services.\n"
        self.assertEqual(ats.jd_keywords(jd), ["Python", "Cloud"])
        self.assertEqual(ats.jd_keywords("- Python\n- Docker"), ["Python", "Docker"])

    def test_ambiguous_words(self):
        jd = "We make tools... Go the extra mile... the rest of the team... express your ideas... Swift feedback"
        self.assertEqual(ats.jd_keywords(jd), [])
        kws = ats.jd_keywords("We use Go, Make, REST, Express, and Swift.")
        for term in ("Go", "Make", "REST", "Express", "Swift"):
            self.assertIn(term, kws)

    def test_aliases_grouped_and_reported_separately(self):
        kws = ats.jd_keywords("Node.js, NodeJS, React, ReactJS, Full-stack, Fullstack, Containers")
        self.assertEqual(kws, ["Node.js", "React", "Full-stack", "Containers"])
        matched, aliases, missing = ats.match_keywords("NodeJS, React, Full-stack, Docker, GitLab", kws + ["GitLab CI"])
        self.assertEqual(matched, ["React", "Full-stack"])
        self.assertEqual(
            aliases,
            [{"keyword": "Node.js", "cv": "NodeJS"},
             {"keyword": "Containers", "cv": "Docker"},
             {"keyword": "GitLab CI", "cv": "GitLab"}],
        )
        self.assertEqual(missing, [])

    def test_no_recognized_keywords_is_not_checked(self):
        _, base = self.run_text()
        _, result = self.run_text(jd="We need Tableau and dbt.")
        rule = self.rule(result, "JD keyword coverage")
        self.assertEqual(rule["status"], "SKIPPED")
        self.assertEqual(rule["weight"], 0)
        self.assertIsNone(result["keywords"]["coverage"])
        self.assertEqual(result["score"], base["score"])

    def test_custom_keywords(self):
        _, result = self.run_text(jd="We need Tableau and dbt.", extra=["--keywords", "Tableau,dbt,Python,C++"])
        self.assertEqual(result["keywords"]["matched"], ["Python"])
        self.assertEqual(result["keywords"]["missing"], ["Tableau", "dbt", "C++"])
        _, result = self.run_text(extra=["--keywords", "Python"])
        self.assertEqual(result["keywords"]["coverage"], 1.0)

    def test_missing_keywords_do_not_fail_passing_cv(self):
        code, result = self.run_text(jd="Python and Kafka")
        self.assertGreaterEqual(result["score"], 85)
        self.assertEqual(code, 0)
        self.assertEqual(result["keywords"]["missing"], ["Kafka"])


    def test_more_ambiguous_words_and_restful(self):
        jd = "Make architectural decisions. Go-to-market experience. React to changing priorities. react to feedback. A notion of ownership. Take the helm."
        kws = ats.jd_keywords(jd)
        for term in ("Make", "Go", "Notion", "Helm"):
            self.assertNotIn(term, kws)
        self.assertEqual(ats.jd_keywords("Able to react to changing priorities and explain the notion of ownership; take the helm."), [])
        self.assertEqual(ats.jd_keywords("Go-to-market experience with Python"), ["Python"])
        self.assertEqual(ats.jd_keywords("React, Notion, Helm"), ["React", "Notion", "Helm"])
        self.assertEqual(ats.jd_keywords("Tools: n8n, Zapier, Make, or similar"), ["n8n", "Zapier", "Make"])
        self.assertEqual(ats.jd_keywords("Use Zapier and Make."), ["Zapier", "Make"])
        self.assertEqual(ats.jd_keywords("Restful APIs"), ["RESTful", "APIs"])

    def test_only_known_metadata_labels_are_removed(self):
        jd = "# Job\n\n- **Must have:** Python, Go, Kafka\n"
        self.assertEqual(ats.jd_keywords(jd), ["Python", "Go", "Kafka"])
        jd = ("# Job\n\n- **Company:** Acme Cloud\n- **Source**: Docker\n"
              "- **Meaning of \"harness\":** Rust\n\n- **Must have:** Python\n")
        self.assertEqual(ats.jd_keywords(jd), ["Python"])


class GateTests(TempCase):
    def test_required_rules_fail(self):
        cases = {
            "email": CV.replace("linh@mail.test", ""),
            "phone": CV.replace("+84 912 345 678", ""),
            "heading": CV.replace("\nEducation\n", "\nLearning\n"),
            "order": CV.replace(
                "\nEducation",
                "\nLead Engineer, Contoso Ltd | Jan 2024 – Present | Ho Chi Minh City\n• Managed 2 engineers.\n\nEducation"),
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                code, result = self.run_text(text)
                self.assertEqual(code, 1)
                self.assertTrue(result["failed_required"])

    def test_pdf_headers_and_footers(self):
        for footer in ("Page 1 of 1", "1/1", "file:///tmp/cv.html"):
            with self.subTest(footer=footer):
                code, result = self.run_text(CV + footer + "\n", html="<html><body></body></html>")
                self.assertEqual(code, 1)
                self.assertEqual(self.rule(result, "no tables, columns, headers or footers")["status"], "FAIL")

    def test_flex_grid_and_hidden_text(self):
        for html in (
            "<style>.role { display: flex; }</style>",
            '<div style="display:grid">Skills</div>',
        ):
            code, result = self.run_text(html=html)
            self.assertEqual(code, 1)
            self.assertEqual(self.rule(result, "no tables, columns, headers or footers")["status"], "FAIL")
        for html in (
            '<p style="color: #fff; font-size: 1px">Kafka</p>',
            "<style>.x { display: none }</style>",
            "<p hidden>Kafka</p>",
        ):
            code, result = self.run_text(html=html)
            self.assertEqual(code, 1)
            self.assertEqual(self.rule(result, "no hidden text")["status"], "FAIL")
        code, result = self.run_text(html="<style>body { color: #1a1a1a; background-color: white; font-size: 11pt; }</style>")
        self.assertEqual(code, 0, result)

    def test_placeholders(self):
        self.assertTrue(ats.placeholders("Linh Pham", "Alex Tran - CV"))
        for value in ("alex@example.com", "linkedin.com/in/example", "Alex Tran", "+84 00 000 0000", "0000000000"):
            with self.subTest(value=value):
                self.assertTrue(ats.placeholders(value))
        self.assertEqual(ats.placeholders(CV), [])

    def test_file_limits(self):
        code, result = self.run_text(CV + "\fSecond\fThird\f")
        self.assertEqual(code, 1)
        self.assertIn("3 pages", self.rule(result, "PDF under 2.5 MB and at most 2 pages")["detail"])
        code, result = self.run_text(size=2_500_000)
        self.assertEqual(code, 1)
        self.assertIn("2.50 MB", self.rule(result, "PDF under 2.5 MB and at most 2 pages")["detail"])

    def test_usage_and_environment_errors_exit_64(self):
        script = str(ROOT / "scripts/ats_check.py")
        pdf = self.tmp / "cv.pdf"
        pdf.write_bytes(b"not a pdf")
        commands = [
            [],
            [str(self.tmp / "missing.pdf")],
            [str(pdf), "--jd", str(self.tmp / "missing.md")],
            [str(pdf), "--html", str(self.tmp / "missing.html")],
            [str(pdf), "--keywords", ","],
        ]
        for args in commands:
            with self.subTest(args=args):
                p = subprocess.run([sys.executable, script, *args], capture_output=True, text=True)
                self.assertEqual(p.returncode, 64, p.stderr)
                self.assertNotIn("Traceback", p.stderr)
        with mock.patch.object(ats.shutil, "which", return_value=None):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                ats.extract_text(str(pdf))
            self.assertEqual(cm.exception.code, 64)
            self.assertIn("brew install poppler", err.getvalue())
        if shutil.which("pdftotext"):
            p = subprocess.run([sys.executable, script, str(pdf)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 64, p.stderr)
            self.assertNotIn("Traceback", p.stderr)

    def test_docx_export(self):
        src = self.tmp / "cv.html"
        dest = self.tmp / "cv.docx"
        src.write_text(filled_template(), encoding="utf-8")
        export_docx.export(str(src), str(dest))
        with zipfile.ZipFile(dest) as z:
            xml = z.read("word/document.xml").decode("utf-8")
            links = z.read("word/_rels/document.xml.rels").decode("utf-8")
        self.assertIn("Linh Pham", xml)
        self.assertIn("<w:numPr>", xml)
        self.assertNotIn("<w:tbl>", xml)
        self.assertIn("mailto:linh@mail.test", links)


    def test_page_edges_keep_content(self):
        for line in (
            "• Provided 24/7 on-call support for the payment platform.",
            "Provided 24/7 on-call support for the payment platform.",
            "9/10 satisfaction score",
            "Ranked on page 1 of Google",
        ):
            with self.subTest(line=line):
                lines, markers = ats.clean_lines_and_markers(line + "\nMiddle\n" + line)
                self.assertEqual(markers, [])
                self.assertEqual(lines[0], line)
                self.assertEqual(lines[-1], line)
        for footer in ("1/2", "Page 2", "Page 2 of 2", "Dat Nguyen     1/2",
                       "file:///tmp/cv.html     1/2",
                       "12/31/26, 11:03 AM     Linh Pham - CV"):
            with self.subTest(footer=footer):
                _, markers = ats.clean_lines_and_markers("Linh Pham\n" + footer)
                self.assertEqual(markers, [footer])

    def test_hidden_text_skipped_without_html(self):
        _, result = self.run_text()
        rule = self.rule(result, "no hidden text")
        self.assertEqual(rule["status"], "SKIPPED")
        self.assertEqual(rule["weight"], 0)
        _, result = self.run_text(html="<html><body></body></html>")
        self.assertEqual(self.rule(result, "no hidden text")["status"], "PASS")

    def test_low_keyword_coverage_warns_without_failing(self):
        cv = CV.replace("Added indexes", "Added 3 indexes")
        code, result = self.run_text(cv, html="<html><body></body></html>", jd="Kafka, Terraform, Tableau")
        self.assertEqual(code, 0)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("Low JD keyword coverage", result["warnings"][0])
        _, result = self.run_text(jd="Python and SQL")
        self.assertEqual(result["warnings"], [])

    def test_real_name_and_example_project(self):
        real = CV.replace("Linh Pham", "Alex Tran") + "\ngithub.com/linh/example-service"
        self.assertEqual(ats.placeholders(real, "Alex Tran - CV"), [])
        self.assertIn("Alex Tran", ats.placeholders("Alex Tran\nalex@example.com"))

    def test_docx_rejects_text_outside_blocks(self):
        src = self.tmp / "cv.html"
        dest = self.tmp / "cv.docx"
        src.write_text(filled_template().replace("</body>", "<div>Available from February 2027</div></body>"),
                       encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Available from February 2027"):
            export_docx.export(str(src), str(dest))
        self.assertFalse(dest.exists())


@unittest.skipUnless(CHROME and shutil.which("pdftotext"), "needs Chrome/Chromium and poppler")
class EndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.temp.name)
        cls.filled = cls.render("filled", filled_template())
        cls.original = cls.render("original", (ROOT / "templates/cv-template.html").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    @classmethod
    def render(cls, name, content, headers=False):
        html = cls.dir / (name + ".html")
        pdf = cls.dir / (name + ".pdf")
        html.write_text(content, encoding="utf-8")
        cmd = [CHROME, "--headless", "--disable-gpu", "--print-to-pdf=" + str(pdf)]
        if not headers:
            cmd.append("--no-pdf-header-footer")
        subprocess.run(cmd + [str(html)], check=True, capture_output=True, timeout=60)
        return pdf

    def check(self, pdf):
        p = subprocess.run(
            [sys.executable, str(ROOT / "scripts/ats_check.py"), str(pdf),
             "--jd", str(ROOT / "templates/example-jd.md"), "--json"],
            capture_output=True, text=True)
        self.assertIn(p.returncode, (0, 1), p.stderr)
        return p.returncode, json.loads(p.stdout)

    def test_filled_template_passes_example_jd(self):
        code, result = self.check(self.filled)
        self.assertEqual(code, 0, json.dumps(result, indent=2, ensure_ascii=False))
        self.assertGreaterEqual(result["score"], 85)
        text = ats.extract_text(str(self.filled))
        contact = [l for l in text.splitlines() if "linh@mail.test" in l][0]
        self.assertIn("Ho Chi Minh City", contact)
        self.assertRegex(text, re.compile(r"•\s+Led the rewrite"))

    def test_unfilled_template_fails(self):
        code, result = self.check(self.original)
        self.assertEqual(code, 1)
        self.assertIn("no leftover template data", result["failed_required"])

    def test_browser_print_headers_fail_even_with_html(self):
        pdf_dir = self.dir
        content = (pdf_dir / "filled.html").read_text(encoding="utf-8")
        pdf = self.render("headers", content, headers=True)
        code, result = self.check(pdf)
        self.assertEqual(code, 1)
        self.assertIn("no tables, columns, headers or footers", result["failed_required"])


if __name__ == "__main__":
    unittest.main()
