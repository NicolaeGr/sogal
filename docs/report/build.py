#!/usr/bin/env python3
"""Build the year-project report (Word + PDF) from the faculty template.

    python3 docs/report/build.py [--results DIR] [--out DIR]

The template's title page and "Sarcină tehnică" are kept and filled in; the
body after CUPRINS is replaced by the content in continut.py. LibreOffice
renders the PDF; the page numbers it lands on are written back into the table
of contents, and the document is rendered a second time.
"""

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TEMPLATE = ROOT / "references" / "Proiect de An IC 2022.docx"
sys.path.insert(0, str(HERE))
import continut  # noqa: E402

FONT = "Times New Roman"
MONO = "Courier New"
TEXT_W_CM = 16.0
MAX_H_CM = 23.0
EMU_PER_CM = 360000
TEXT_W_DXA = 9355

R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
IMG_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"


# ---------------------------------------------------------------- runs

def rpr(size=24, bold=False, italic=False, mono=False):
    f = MONO if mono else FONT
    return ('<w:rPr><w:rFonts w:ascii="%s" w:hAnsi="%s" w:cs="%s" w:eastAsia="%s"/>%s%s'
            '<w:sz w:val="%d"/><w:szCs w:val="%d"/><w:lang w:val="ro-RO"/></w:rPr>'
            % (f, f, f, f, "<w:b/>" if bold else "", "<w:i/>" if italic else "", size, size))


def run(text, **kw):
    return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr(**kw), escape(text))


INLINE = re.compile(r"(\*\*.+?\*\*|`.+?`|\*.+?\*)")


def rich(text, size=24, bold=False):
    out = []
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**"):
            out.append(run(part[2:-2], size=size, bold=True))
        elif part.startswith("`"):
            out.append(run(part[1:-1], size=size - 2, mono=True, bold=bold))
        elif part.startswith("*") and len(part) > 2:
            out.append(run(part[1:-1], size=size, italic=True, bold=bold))
        else:
            out.append(run(part, size=size, bold=bold))
    return "".join(out)


def para(inner, jc="both", first=709, before=0, after=120, line=300, left=0,
         style=None, extra="", hanging=0):
    st = '<w:pStyle w:val="%s"/>' % style if style else ""
    if hanging:
        ind = '<w:ind w:left="%d" w:hanging="%d"/>' % (left, hanging)
    elif first or left:
        ind = '<w:ind w:left="%d" w:firstLine="%d"/>' % (left, first)
    else:
        ind = ""
    return ('<w:p><w:pPr>%s%s<w:spacing w:before="%d" w:after="%d" w:line="%d" w:lineRule="auto"/>'
            '%s<w:jc w:val="%s"/></w:pPr>%s</w:p>' % (st, extra, before, after, line, ind, jc, inner))


# ---------------------------------------------------------------- document

class Doc:
    def __init__(self, word_dir: Path):
        self.word = word_dir
        self.parts = []
        self.images = []          # (rid, src path)
        self.toc = []             # (level, text)
        self.next_rid = 1000
        self.next_img = 1
        self.lists = []           # numIds of decimal lists to create

    def h1(self, text, page_break=True):
        self.toc.append((1, text))
        pb = "<w:pageBreakBefore/>" if page_break else ""
        self.parts.append(
            '<w:p><w:pPr><w:pStyle w:val="Heading1"/>%s<w:spacing w:before="0" w:after="360"/>'
            '<w:jc w:val="center"/></w:pPr>%s</w:p>' % (pb, run(text, size=28, bold=True)))

    def h2(self, text):
        self.toc.append((2, text))
        self.parts.append(
            '<w:p><w:pPr><w:pStyle w:val="Heading2"/><w:keepNext/><w:spacing w:before="240" w:after="120"/>'
            '<w:ind w:firstLine="709"/><w:jc w:val="left"/></w:pPr>%s</w:p>' % run(text, size=24, bold=True))

    def p(self, text, **kw):
        self.parts.append(para(rich(text), **kw))

    def bullets(self, items, numbered=False):
        if numbered:
            num_id = 900 + len(self.lists) + 2
            self.lists.append(num_id)
        else:
            num_id = 900
        for it in items:
            self.parts.append(para(
                rich(it), first=0, after=60, left=1069, hanging=360,
                extra='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="%d"/></w:numPr>' % num_id))

    def caption(self, label, text, keep_next=False):
        kn = "<w:keepNext/>" if keep_next else ""
        self.parts.append(para(run(label + ".", bold=True) + run(" " + text),
                               jc="center", first=0, before=60, after=240, extra=kn))

    def landscape_images(self, figs):
        self.parts.append("<!--SECT:portrait-->")
        for i, (path, label, text) in enumerate(figs):
            if i:
                self.page_break()
            self.image(path, label, text, width_cm=25.0, max_h_cm=14.5)
        self.parts.append("<!--SECT:landscape-->")

    def image(self, path: Path, label, text, width_cm=TEXT_W_CM, max_h_cm=MAX_H_CM):
        w, h = png_size(path)
        cx = width_cm * EMU_PER_CM
        cy = cx * h / w
        if cy > max_h_cm * EMU_PER_CM:
            cy = max_h_cm * EMU_PER_CM
            cx = cy * w / h
        rid = "rId%d" % self.next_rid
        self.next_rid += 1
        n = self.next_img
        self.next_img += 1
        self.images.append((rid, path, n))
        drawing = (
            '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
            '<wp:extent cx="%d" cy="%d"/><wp:docPr id="%d" name="Figura %d"/>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:nvPicPr><pic:cNvPr id="%d" name="img%d.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            '<pic:blipFill><a:blip r:embed="%s"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
            '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
            % (cx, cy, 5000 + n, n, n, n, rid, cx, cy))
        self.parts.append(para(drawing, jc="center", first=0, before=120, after=0, line=240,
                               extra="<w:keepNext/>"))
        self.caption(label, text)

    def table(self, label, text, header, rows, widths):
        total = sum(widths)
        widths = [round(w * TEXT_W_DXA / total) for w in widths]
        self.caption(label, text, keep_next=True)

        keep = len(rows) <= 18

        def cell(t, w, head, last=False):
            shade = '<w:shd w:val="clear" w:color="auto" w:fill="E7E6E6"/>' if head else ""
            kn = "<w:keepNext/>" if keep and not last else ""
            paras = "".join(
                para(rich(line, size=22, bold=head), jc="left", first=0, after=0, line=240,
                     extra=kn)
                for line in str(t).split("\n"))
            return ('<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>%s</w:tc>'
                    % (w, shade, paras))

        b = "".join('<w:%s w:val="single" w:sz="4" w:space="0" w:color="000000"/>' % s
                    for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
        xml = ['<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:jc w:val="center"/>'
               '<w:tblBorders>%s</w:tblBorders><w:tblLayout w:type="fixed"/>'
               '<w:tblCellMar><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar>'
               '</w:tblPr><w:tblGrid>%s</w:tblGrid>'
               % (sum(widths), b, "".join('<w:gridCol w:w="%d"/>' % w for w in widths))]
        xml.append('<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>%s</w:tr>'
                   % "".join(cell(h, w, True) for h, w in zip(header, widths)))
        for i, r in enumerate(rows):
            last = i == len(rows) - 1
            xml.append('<w:tr><w:trPr><w:cantSplit/></w:trPr>%s</w:tr>'
                       % "".join(cell(c, w, False, last) for c, w in zip(r, widths)))
        xml.append("</w:tbl>")
        self.parts.append("".join(xml))
        self.parts.append(para("", first=0, after=120))

    def code(self, title, text):
        self.parts.append(para(run(title, size=22, bold=True, mono=True), jc="left", first=0,
                               before=240, after=60, extra="<w:keepNext/>"))
        lines = text.rstrip("\n").split("\n")
        for i, line in enumerate(lines):
            self.parts.append(para(run(line.replace("\t", "    "), size=18, mono=True) if line else "",
                                   jc="left", first=0, after=160 if i == len(lines) - 1 else 0,
                                   line=240))

    def page_break(self):
        self.parts.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')


def png_size(path: Path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


# ---------------------------------------------------------------- template edits

def replace_in_runs(xml: str, old: str, new: str) -> str:
    """Replace text that may be split across runs of one paragraph."""
    def fix(pm):
        p = pm.group(0)
        ts = list(re.finditer(r"(<w:t(?: [^>]*)?>)([^<]*)(</w:t>)", p))
        joined = "".join(m.group(2) for m in ts)
        k = joined.find(escape(old))
        if k < 0:
            return p
        end = k + len(escape(old))
        texts = [m.group(2) for m in ts]
        pos = 0
        for i, t in enumerate(texts):
            s, e = pos, pos + len(t)
            pos = e
            if s <= k < e:
                texts[i] = t[:k - s] + escape(new) + (t[end - s:] if end <= e else "")
            elif k < s and e <= end:
                texts[i] = ""
            elif k < s < end < e:
                texts[i] = t[end - s:]
        out, last = [], 0
        for m, t in zip(ts, texts):
            out.append(p[last:m.start()])
            out.append('<w:t xml:space="preserve">%s</w:t>' % t)
            last = m.end()
        out.append(p[last:])
        return "".join(out)
    return re.sub(r"<w:p[ >].*?</w:p>", fix, xml, flags=re.S)


def toc_xml(entries, pages):
    tabs = ('<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="%d"/></w:tabs>' % TEXT_W_DXA)
    out = []
    for i, (lvl, text) in enumerate(entries):
        r = []
        if i == 0:
            r.append('<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
                     '<w:r><w:instrText xml:space="preserve"> TOC \\o "1-2" \\h \\z \\u </w:instrText></w:r>'
                     '<w:r><w:fldChar w:fldCharType="separate"/></w:r>')
        r.append(run(text, size=24))
        r.append('<w:r>%s<w:tab/></w:r>' % rpr())
        r.append(run(str(pages.get(i, "")), size=24))
        if i == len(entries) - 1:
            r.append('<w:r><w:fldChar w:fldCharType="end"/></w:r>')
        ind = 0 if lvl == 1 else 440
        out.append('<w:p><w:pPr><w:pStyle w:val="TOC%d"/>%s<w:spacing w:after="60"/>'
                   '<w:ind w:left="%d"/></w:pPr>%s</w:p>' % (lvl, tabs, ind, "".join(r)))
    return "".join(out)


STYLE_H2 = ('<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/>'
            '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/>'
            '<w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:rFonts w:ascii="Times New Roman" '
            'w:hAnsi="Times New Roman" w:cs="Times New Roman"/><w:b/><w:sz w:val="24"/>'
            '<w:lang w:val="ro-RO"/></w:rPr></w:style>')
STYLE_TOC2 = ('<w:style w:type="paragraph" w:styleId="TOC2"><w:name w:val="toc 2"/>'
              '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="39"/>'
              '<w:unhideWhenUsed/><w:pPr><w:spacing w:after="60"/><w:ind w:left="440"/></w:pPr></w:style>')


def section_break(final_sect: str, landscape: bool) -> str:
    """Paragraph that ends the current section; it carries that section's layout."""
    s = final_sect[:final_sect.index("</w:sectPr>") + len("</w:sectPr>")]
    s = re.sub(r"<w:sectPr[^>]*>", "<w:sectPr>", s, count=1)
    if landscape:
        s = re.sub(r"<w:pgSz[^>]*/>", '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>', s)
        s = re.sub(r"<w:pgMar[^>]*/>", '<w:pgMar w:top="1701" w:right="1134" w:bottom="850" '
                   'w:left="1134" w:header="426" w:footer="500" w:gutter="0"/>', s)
    s = s.replace("<w:pgSz", '<w:type w:val="nextPage"/><w:pgSz', 1)
    return "<w:p><w:pPr>%s</w:pPr></w:p>" % s


def numbering_xml(xml, decimal_ids):
    lvl_b = ('<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="–"/>'
             '<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="1069" w:hanging="360"/></w:pPr>'
             '<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/></w:rPr></w:lvl>')
    lvl_d = ('<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/>'
             '<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="1069" w:hanging="360"/></w:pPr></w:lvl>')
    absn = ('<w:abstractNum w:abstractNumId="900"><w:multiLevelType w:val="singleLevel"/>%s</w:abstractNum>'
            '<w:abstractNum w:abstractNumId="901"><w:multiLevelType w:val="singleLevel"/>%s</w:abstractNum>'
            % (lvl_b, lvl_d))
    nums = '<w:num w:numId="900"><w:abstractNumId w:val="900"/></w:num>'
    for n in decimal_ids:
        nums += ('<w:num w:numId="%d"><w:abstractNumId w:val="901"/><w:lvlOverride w:ilvl="0">'
                 '<w:startOverride w:val="1"/></w:lvlOverride></w:num>' % n)
    first_num = xml.find("<w:num ")
    xml = xml[:first_num] + absn + xml[first_num:]
    return xml.replace("</w:numbering>", nums + "</w:numbering>")


def assemble(tpl_dir: Path, out_docx: Path, doc: Doc, pages, fields):
    work = Path(tempfile.mkdtemp(prefix="raport-"))
    shutil.copytree(tpl_dir, work, dirs_exist_ok=True)
    w = work / "word"

    d = (w / "document.xml").read_text(encoding="utf8")
    body_start = d.index("<w:body>") + len("<w:body>")
    cuprins = d.index(">CUPRINS<")
    front_end = d.index("</w:p>", cuprins) + len("</w:p>")
    sect = re.search(r"<w:sectPr[^>]*>(?:(?!<w:sectPr).)*?</w:sectPr>\s*</w:body>", d, re.S).group(0)
    front = d[body_start:front_end]
    for old, new in fields:
        front = replace_in_runs(front, old, new)
    front = continut.ajusteaza_front(front)
    body = toc_xml(doc.toc, pages) + "".join(doc.parts)
    body = body.replace("<!--SECT:portrait-->", section_break(sect, False))
    body = body.replace("<!--SECT:landscape-->", section_break(sect, True))
    d = d[:body_start] + front + body + sect + d[d.index("</w:body>") + len("</w:body>"):]
    if 'xmlns:wp="' not in d[:3000]:
        raise SystemExit("template lacks the wp namespace")
    (w / "document.xml").write_text(d, encoding="utf8")

    # relationships: drop images no longer referenced, add ours
    rels_p = w / "_rels" / "document.xml.rels"
    rels = rels_p.read_text(encoding="utf8")
    for m in re.finditer(r'<Relationship [^>]*Id="([^"]+)"[^>]*Type="%s"[^>]*Target="([^"]+)"[^>]*/>'
                         % re.escape(IMG_REL), rels):
        if 'r:embed="%s"' % m.group(1) not in d and 'r:id="%s"' % m.group(1) not in d:
            rels = rels.replace(m.group(0), "")
            (w / m.group(2)).unlink(missing_ok=True)
    add = []
    for rid, src, n in doc.images:
        shutil.copy(src, w / "media" / ("raport%d.png" % n))
        add.append('<Relationship Id="%s" Type="%s" Target="media/raport%d.png"/>' % (rid, IMG_REL, n))
    rels_p.write_text(rels.replace("</Relationships>", "".join(add) + "</Relationships>"), encoding="utf8")

    ct_p = work / "[Content_Types].xml"
    ct = ct_p.read_text(encoding="utf8")
    if 'Extension="png"' not in ct:
        ct = ct.replace("<Default ", '<Default Extension="png" ContentType="image/png"/><Default ', 1)
    ct_p.write_text(ct, encoding="utf8")

    st_p = w / "styles.xml"
    st = st_p.read_text(encoding="utf8")
    if 'w:styleId="Heading2"' not in st:
        st = st.replace("</w:styles>", STYLE_H2 + "</w:styles>")
    if 'w:styleId="TOC2"' not in st:
        st = st.replace("</w:styles>", STYLE_TOC2 + "</w:styles>")
    st_p.write_text(st, encoding="utf8")
    nb_p = w / "numbering.xml"
    nb_p.write_text(numbering_xml(nb_p.read_text(encoding="utf8"), doc.lists), encoding="utf8")

    core_p = work / "docProps" / "core.xml"
    core = core_p.read_text(encoding="utf8")
    core = re.sub(r"<dc:creator>.*?</dc:creator>", "<dc:creator>%s</dc:creator>" % escape(continut.AUTOR), core)
    core = re.sub(r"<cp:lastModifiedBy>.*?</cp:lastModifiedBy>",
                  "<cp:lastModifiedBy>%s</cp:lastModifiedBy>" % escape(continut.AUTOR), core)
    core_p.write_text(core, encoding="utf8")

    out_docx.unlink(missing_ok=True)
    with zipfile.ZipFile(out_docx, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(work.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(work).as_posix())
    shutil.rmtree(work)


def to_pdf(docx: Path, out_dir: Path):
    profile = Path(tempfile.mkdtemp(prefix="lo-profile-"))
    try:
        subprocess.run(["soffice", "-env:UserInstallation=file://%s" % profile, "--headless",
                        "--convert-to", "pdf", "--outdir", str(out_dir), str(docx)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return out_dir / (docx.stem + ".pdf")


def tool(name):
    found = shutil.which(name)
    if found:
        return found
    import glob
    hits = sorted(glob.glob("/nix/store/*-poppler-utils-*/bin/" + name))
    if not hits:
        raise SystemExit(name + " not found (poppler-utils)")
    return hits[-1]


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def find_pages(pdf: Path, toc):
    txt = subprocess.run([tool("pdftotext"), "-layout", str(pdf), "-"], check=True,
                         capture_output=True, text=True).stdout
    pages = [norm(p) for p in txt.split("\f")]
    start = next(i for i, p in enumerate(pages) if "CUPRINS" in p) + 1
    # skip the pages the TOC itself fills
    while start < len(pages) and pages[start].count("....") > 3:
        start += 1
    found, cur = {}, start
    for i, (_, text) in enumerate(toc):
        key = norm(text)
        if key == "SARCINĂ TEHNICĂ":
            found[i] = next(j for j, p in enumerate(pages) if key in p) + 1
            continue
        for j in range(cur, len(pages)):
            if key in pages[j]:
                found[i] = j + 1
                cur = j
                break
    return found, len(pages)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(ROOT / "docs" / "results"))
    ap.add_argument("--out", default=str(HERE / "out"))
    ap.add_argument("--template", default=str(TEMPLATE))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    tpl = Path(tempfile.mkdtemp(prefix="tpl-"))
    with zipfile.ZipFile(a.template) as z:
        z.extractall(tpl)

    def build():
        doc = Doc(tpl / "word")
        continut.scrie(doc, ROOT, Path(a.results))
        return doc

    docx = out / "Raport Proiect de An.docx"
    doc = build()
    assemble(tpl, docx, doc, {}, continut.CAMPURI)
    pages, _ = find_pages(to_pdf(docx, out), doc.toc)
    for _ in range(2):
        doc = build()
        assemble(tpl, docx, doc, pages, continut.CAMPURI)
        new, n = find_pages(to_pdf(docx, out), doc.toc)
        if new == pages:
            break
        pages = new
    shutil.rmtree(tpl)
    missing = [doc.toc[i][1] for i in range(len(doc.toc)) if i not in pages]
    print("%s: %d pages" % (docx.with_suffix(".pdf"), n))
    if missing:
        print("not found in PDF:", missing)


if __name__ == "__main__":
    main()
