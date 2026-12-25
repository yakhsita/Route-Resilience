"""Fills the college's cover-page and certificate template for this project.
Input: report/cover_template_original.docx (the department template, unchanged)
Output: report/build/cover_certificate.docx
"""
import copy, sys
import docx
import docx.oxml
import docx.text.paragraph
from docx.oxml.ns import qn
from docx.table import Table

TITLE = ("Route Resilience: Disruption-Aware Urban Routing with Network Vulnerability Analysis "
         "and Satellite Road Extraction")
STUDENTS = [("YAKHSITA HANSDAH", "1DA24CS220"), ("SINCHANA NARASIMHA MURTHY", "1DA24CS190"), ("DHANYASHREE G M", "1DA24CS233")]

d = docx.Document("report/cover_template_original.docx")
els = list(d.element.body.iterchildren())

def runs(el):
    return list(el.iter(qn("w:r")))

def set_runs(el, texts):
    """Put texts into the element's runs in order (keeping each run's formatting); blank the rest."""
    rs = [r for r in runs(el) if r.find(qn("w:t")) is not None]
    for i, r in enumerate(rs):
        t = r.find(qn("w:t")); t.text = texts[i] if i < len(texts) else ""
        t.set(qn("xml:space"), "preserve")

def replace_run(el, old, new):
    for r in runs(el):
        t = r.find(qn("w:t"))
        if t is not None and t.text == old:
            t.text = new; t.set(qn("xml:space"), "preserve"); return
    raise SystemExit(f"run not found: {old!r}")

# ---- cover (template page 1)
set_runs(els[9], ["“", TITLE, "”"])
names = Table(els[19], d)
while len(names.rows) < len(STUDENTS):
    names._tbl.append(copy.deepcopy(names.rows[0]._tr))
for row, (name, usn) in zip(names.rows, STUDENTS):
    set_runs(row.cells[0].paragraphs[0]._p, [name]); set_runs(row.cells[1].paragraphs[0]._p, [usn])
set_runs(els[21], ["For the academic year 2026-27"])
set_runs(els[22], [""])
set_runs(els[24], ["Dr. Srinivasa A. H."])
set_runs(els[25], ["Associate Professor, Dept. of CSE,"])

# ---- certificate
cert = els[72]
replace_run(cert, "Title of the project", TITLE)
replace_run(cert, "Name1", "Yakhsita Hansdah, Sinchana Narasimha Murthy")
replace_run(cert, "Name2", "Dhanyashree G M")
replace_run(cert, "USN1", "1DA24CS220, 1DA24CS190")
replace_run(cert, "USN2", "1DA24CS233")
sig = Table(els[74], d)
people = [
    ["Dr. Srinivasa A. H.,", "Associate Professor,", "Dept. of CSE,", "Dr.AIT, Bengaluru – 56."],
    ["Dr. Leena Giri G.,", "Professor & Head,", "Dept. of CSE,", "Dr.AIT, Bengaluru – 56."],
    ["Dr. Ajay Prakash B V,", "Professor,", "School of CSE,", "Dr.AIT, Bengaluru – 56."],
]
people.append(["Dr. Mahalinga V. Mandi,", "Principal,", "Dr.AIT, Bengaluru – 56."])
for cell, lines in zip(sig.rows[2].cells[:4], people):
    for p, line in zip(cell.paragraphs, lines):
        set_runs(p._p, [line])

# ---- the longer title, third student and longer certificate need room:
#      drop some empty spacer paragraphs, and the template's filled-in example (page 2: elements 31-60)
spacers = [8, 10, 12, 64, 66, 69, 71, 73, 75]
assert all(not "".join(t.text or "" for t in els[i].iter(qn("w:t"))).strip() for i in spacers)
for el in [els[i] for i in spacers] + els[31:61]:
    el.getparent().remove(el)

# ---- room to sign: space above the signature lines, and lines for the viva-voce examiners
from docx.shared import Pt
for cell in sig.rows[0].cells:
    cell.paragraphs[0].paragraph_format.space_before = Pt(24)
tabs = els[77].find(qn("w:pPr")).find(qn("w:tabs"))
for i, n in ((78, "1."), (80, "2.")):
    ppr = els[i].find(qn("w:pPr"))
    if ppr is None:
        ppr = docx.oxml.OxmlElement("w:pPr"); els[i].insert(0, ppr)
    if tabs is not None and ppr.find(qn("w:tabs")) is None:
        ppr.append(copy.deepcopy(tabs))
    set_runs(els[i], [f"{n} __________________________\t__________________"])
    docx.text.paragraph.Paragraph(els[i], d).paragraph_format.space_before = Pt(10)
els[79].getparent().remove(els[79])  # blank line between the two examiner lines (spacing replaces it)

# Cover keeps the college's blue border; the certificate gets the report's grey border.
# A section break after the cover (a copy of the document's section properties) separates the two.
final_sect = d.element.body.find(qn("w:sectPr"))
cover_sect = copy.deepcopy(final_sect)
ppr = els[30].find(qn("w:pPr"))
if ppr is None:
    ppr = docx.oxml.OxmlElement("w:pPr"); els[30].insert(0, ppr)
ppr.append(cover_sect)
for side in final_sect.find(qn("w:pgBorders")):
    # the template's art border ignores colour, so use a plain double line in dark grey
    side.set(qn("w:val"), "thickThinSmallGap"); side.set(qn("w:sz"), "24")
    side.set(qn("w:color"), "404040"); side.attrib.pop(qn("w:themeColor"), None)
d.save("report/build/cover_certificate.docx")
print("saved report/build/cover_certificate.docx")
