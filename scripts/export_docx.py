#!/usr/bin/env python3
"""Export a CV made from templates/cv-template.html to a single-column Word file.

Use this only when an application form requires a Word document.
Standard library only.

Usage:
  python3 scripts/export_docx.py applications/cv.html [-o applications/cv.docx]

Exit codes: 0 success, 64 usage or file error.
"""
import argparse
import os
import sys
import zipfile
from html.parser import HTMLParser
from xml.sax.saxutils import escape

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


class CVParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_body = False
        self.in_title = False
        self.title = ""
        self.blocks = []
        self.current = None
        self.bold = 0
        self.italic = 0
        self.links = []
        self.urls = []
        self.lang = "en"

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html" and a.get("lang"):
            self.lang = a["lang"]
        elif tag == "title":
            self.in_title = True
        elif tag == "body":
            self.in_body = True
        if not self.in_body:
            return
        if tag in ("table", "img", "header", "footer", "script"):
            raise ValueError(f"unsupported <{tag}> element; use the single-column CV template")
        if tag in ("h1", "h2", "h3", "p", "li"):
            self.finish()
            style = a.get("style") or ""
            self.current = {
                "tag": tag,
                "class": (a.get("class") or "").split(),
                "break": "break-before" in style and "page" in style or "page-break-before" in style and "always" in style,
                "runs": [],
            }
        elif tag in ("strong", "b"):
            self.bold += 1
        elif tag in ("em", "i"):
            self.italic += 1
        elif tag == "a":
            href = a.get("href") or ""
            if href.startswith(("https://", "http://", "mailto:", "tel:")):
                self.urls.append(href)
                self.links.append(len(self.urls))
            else:
                self.links.append(None)
        elif tag == "br" and self.current is not None:
            self.current["runs"].append({"break": True})

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if not self.in_body:
            return
        if tag in ("h1", "h2", "h3", "p", "li"):
            self.finish()
        elif tag in ("strong", "b"):
            self.bold = max(0, self.bold - 1)
        elif tag in ("em", "i"):
            self.italic = max(0, self.italic - 1)
        elif tag == "a" and self.links:
            self.links.pop()
        elif tag == "body":
            self.finish()
            self.in_body = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.in_body and self.current is None and data.strip():
            snippet = " ".join(data.split())[:60]
            raise ValueError(
                f"text outside a supported block would be lost: '{snippet}'. "
                "Put it inside h1, h2, h3, p, or li.")
        if self.in_body and self.current is not None:
            self.current["runs"].append({
                "text": data,
                "bold": self.bold > 0,
                "italic": self.italic > 0,
                "link": self.links[-1] if self.links else None,
            })

    def finish(self):
        if self.current is None:
            return
        block = self.current
        self.current = None
        # Collapse HTML whitespace across runs, keeping one space between words.
        runs = []
        pending_space = False
        for run in block["runs"]:
            if run.get("break"):
                pending_space = False
                runs.append(run)
                continue
            text = run["text"]
            if not text:
                continue
            leading = text[0].isspace()
            trailing = text[-1].isspace()
            core = " ".join(text.split())
            if not core:
                pending_space = bool(runs)
                continue
            if runs and not runs[-1].get("break") and (pending_space or leading):
                core = " " + core
            runs.append(dict(run, text=core))
            pending_space = trailing
        if runs:
            block["runs"] = runs
            self.blocks.append(block)


def paragraph(block):
    tag, classes = block["tag"], block["class"]
    style = {"h1": "Title", "h2": "Heading1", "h3": "Heading2"}.get(tag, "Normal")
    if "role" in classes:
        style = "CVRole"
    elif "contact" in classes:
        style = "CVContact"
    elif "headline" in classes:
        style = "CVHeadline"
    props = [f'<w:pStyle w:val="{style}"/>']
    if block["break"]:
        props.append("<w:pageBreakBefore/>")
    if tag == "li":
        props.append('<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>')

    out = []
    for run in block["runs"]:
        if run.get("break"):
            out.append("<w:r><w:br/></w:r>")
            continue
        fmt = ""
        if run["bold"]:
            fmt += "<w:b/>"
        if run["italic"]:
            fmt += "<w:i/>"
        xml = f'<w:r><w:rPr>{fmt}</w:rPr><w:t xml:space="preserve">{escape(run["text"])}</w:t></w:r>'
        if run["link"]:
            xml = f'<w:hyperlink r:id="rIdLink{run["link"]}">{xml}</w:hyperlink>'
        out.append(xml)
    return "<w:p><w:pPr>" + "".join(props) + "</w:pPr>" + "".join(out) + "</w:p>"


def style(sid, name, size=22, before=0, after=60, bold=False, color="1A1A1A", keep=False):
    return (
        f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/>'
        + ("" if sid == "Normal" else '<w:basedOn w:val="Normal"/>')
        + f'<w:pPr>{"<w:keepNext/>" if keep else ""}<w:spacing w:before="{before}" w:after="{after}" w:line="348" w:lineRule="auto"/></w:pPr>'
        + f'<w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
        + ('<w:b/>' if bold else "")
        + f'<w:color w:val="{color}"/></w:rPr></w:style>'
    )


def export(src, dest):
    parser = CVParser()
    with open(src, encoding="utf-8") as f:
        parser.feed(f.read())
    parser.finish()
    if not parser.blocks:
        raise ValueError("no CV content found in the HTML body")

    margin = round(17 / 25.4 * 1440)
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>'
        + "".join(paragraph(b) for b in parser.blocks)
        + f'<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        + f'<w:pgMar w:top="{margin}" w:right="{margin}" w:bottom="{margin}" w:left="{margin}" w:header="0" w:footer="0" w:gutter="0"/>'
        + '</w:sectPr></w:body></w:document>'
    )
    styles = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="{W}">'
        + f'<w:docDefaults><w:rPrDefault><w:rPr><w:lang w:val="{escape(parser.lang, {chr(34): "&quot;"})}"/></w:rPr></w:rPrDefault></w:docDefaults>'
        + style("Normal", "Normal", after=80)
        + style("Title", "Title", size=40, after=40, bold=True, color="14233C", keep=True)
        + style("CVHeadline", "CV Headline", size=24, after=60, color="1F3A5F", keep=True)
        + style("CVContact", "CV Contact", size=20, after=0)
        + style("Heading1", "heading 1", size=24, before=240, after=90, bold=True, color="1F3A5F", keep=True)
        + style("Heading2", "heading 2", size=22, before=160, after=40, bold=True, keep=True)
        + style("CVRole", "CV Role", before=150, after=30, bold=True, keep=True)
        + "</w:styles>"
    )
    numbering = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering xmlns:w="{W}">'
        '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
        '<w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="270" w:hanging="180"/></w:pPr></w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
    )
    rels = [
        '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
        '<Relationship Id="rIdNumbering" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>',
    ]
    for i, url in enumerate(parser.urls, 1):
        rels.append(
            f'<Relationship Id="rIdLink{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
            f'Target="{escape(url, {chr(34): "&quot;"})}" TargetMode="External"/>'
        )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '</Types>'
    )
    package_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '</Relationships>'
    )
    core = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:title>{escape(parser.title.strip())}</dc:title></cp:coreProperties>'
    )
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", package_rels)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", styles)
        z.writestr("word/numbering.xml", numbering)
        z.writestr("word/_rels/document.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(rels) + "</Relationships>")
        z.writestr("docProps/core.xml", core)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{self.prog}: error: {message}", file=sys.stderr)
        sys.exit(64)


def main():
    ap = Parser(description="Export a CV HTML file to Word (.docx)")
    ap.add_argument("html")
    ap.add_argument("-o", "--output", help="output path (defaults to the HTML path with .docx)")
    args = ap.parse_args()
    dest = args.output or os.path.splitext(args.html)[0] + ".docx"
    try:
        if os.path.abspath(dest) == os.path.abspath(args.html):
            raise ValueError("output path must differ from the input HTML")
        export(args.html, dest)
    except (OSError, UnicodeError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 64
    print(dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
