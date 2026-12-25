"""Fills the department's front-matter template (acknowledgements, abstract, table of contents,
list of figures, list of tables) using the page numbers Word measured in the report body.
Input: report/front_template_original.docx, report/build/body_pages.json
Output: report/build/front_matter.docx
"""
import copy, json
import docx
import docx.shared
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run

GREY = "404040"
# the contents table needs two pages (iii-iv); the lists of figures and tables share page v
FRONT_PAGES = {"ACKNOWLEDGEMENT": "i", "ABSTRACT": "ii", "LIST OF FIGURES": "v", "LIST OF TABLES": "v"}
ABSTRACT = (
    "Urban road networks are vital for transport, public services and emergency response, yet satellite road maps "
    "miss roads hidden by trees, shadows or buildings, and navigation apps say little about how fragile a street "
    "network is. Route Resilience is an installable web application that combines satellite road extraction, "
    "graph-based criticality analysis and disruption-aware routing for Bengaluru. A U-Net model extracts roads from "
    "satellite imagery at two dates and flags roads whose visibility has changed, reaching a relaxed F1 score of "
    "0.735 (2026) and 0.753 (2013) on unseen areas. The road network is modelled as a weighted graph; shortest-path "
    "trips, bridge detection and simulated closures find critical links and single points of failure. Routes avoid "
    "reported hazards and live traffic incidents, and case studies in Bengaluru and Nepal show detours of 21–55 %. "
    "The system passes 183 automated tests and is a planning aid, not a source of verified real-time road conditions.")
STUDENTS = ["Yakhsita Hansdah (1DA24CS220)", "Sinchana Narasimha Murthy (1DA24CS190)", "Dhanyashree G M (1DA24CS233)"]

pages = json.load(open("report/build/body_pages.json", encoding="utf-8"))
d = docx.Document("report/front_template_original.docx")
els = list(d.element.body.iterchildren())

def text_runs(el):
    return [r for r in el.iter(qn("w:r")) if r.find(qn("w:t")) is not None]

def set_runs(el, texts):
    for i, r in enumerate(text_runs(el)):
        t = r.find(qn("w:t")); t.text = texts[i] if i < len(texts) else ""; t.set(qn("xml:space"), "preserve")

def replace_run(el, old, new):
    for r in text_runs(el):
        t = r.find(qn("w:t"))
        if t.text == old:
            t.text = new; t.set(qn("xml:space"), "preserve"); return
    raise SystemExit(f"run not found: {old!r}")

def cell_text(tc, text, like=None, bold=False):
    """Write text into a table cell, copying run formatting from `like` (a w:r) when the cell is empty."""
    p = tc.find(qn("w:p"))
    rs = [r for r in p.findall(qn("w:r"))]
    if rs:
        set_runs(p, [text]); return
    r = copy.deepcopy(like) if like is not None else OxmlElement("w:r")
    for t in r.findall(qn("w:t")): r.remove(t)
    rpr = r.find(qn("w:rPr"))
    if rpr is not None and not bold:
        for b in rpr.findall(qn("w:b")) + rpr.findall(qn("w:bCs")): rpr.remove(b)
    t = OxmlElement("w:t"); t.text = text; t.set(qn("xml:space"), "preserve"); r.append(t); p.append(r)

# ---- acknowledgements (wording from the template; "We am" and "my guide" corrected)
replace_run(els[3], "Name of Principal", "Dr. Mahalinga V. Mandi")
replace_run(els[4], " am extremely grateful to ", " are extremely grateful to ")
replace_run(els[4], "Name of HOS", "Dr. Ajay Prakash B V")
replace_run(els[4], "Name of HOP", "Dr. Leena Giri G.")
replace_run(els[5], " highly indebted to my guide ", " highly indebted to our guide ")
replace_run(els[5], "Name of Guide", "Dr. Srinivasa A. H")
replace_run(els[5], "Designation", "Associate Professor")
names_tc = Table(els[10], d).rows[0]._tr.findall(qn("w:tc"))[1]
names_tbl = Table(els[10], d)
for tc, w in zip(names_tbl.rows[0]._tr.findall(qn("w:tc")), (2.6, 4.0)):  # widen the names column
    tcw = tc.find(qn("w:tcPr")).find(qn("w:tcW")); tcw.set(qn("w:w"), str(int(w * 1440))); tcw.set(qn("w:type"), "dxa")
for gc, w in zip(names_tbl._tbl.find(qn("w:tblGrid")).findall(qn("w:gridCol")), (2.6, 4.0)):
    gc.set(qn("w:w"), str(int(w * 1440)))
name_p = names_tc.find(qn("w:p")); Paragraph(name_p, d).alignment = 2  # right
run = Run(text_runs(name_p)[0], name_p); run.text = STUDENTS[0]
for s in STUDENTS[1:]:
    run.add_break(); run.add_text(s)

# ---- abstract
set_runs(els[23], [ABSTRACT])

# ---- table of contents
toc = Table(els[45], d)
rows = toc.rows
bold_run = text_runs(rows[0]._tr)[0]
for r in rows[:4]:
    tcs = r._tr.findall(qn("w:tc"))
    label = "".join(t.text for t in tcs[0].iter(qn("w:t"))).replace(" (if any)", "")
    set_runs(tcs[0].find(qn("w:p")), [label])
    cell_text(tcs[1], FRONT_PAGES[label], like=bold_run, bold=True)
chapter_proto, section_proto = copy.deepcopy(rows[5]._tr), copy.deepcopy(rows[6]._tr)
section_run = text_runs(rows[6]._tr)[0]
for r in rows[5:]:
    toc._tbl.remove(r._tr)
for item in pages["headings"]:
    tr = copy.deepcopy(chapter_proto if item["level"] == 1 else section_proto)
    tcs = tr.findall(qn("w:tc"))
    set_runs(tcs[-2].find(qn("w:p")), [item["text"]])
    cell_text(tcs[-1], str(item["page"]), like=bold_run if item["level"] == 1 else section_run, bold=item["level"] == 1)
    toc._tbl.append(tr)

# ---- lists of figures and tables
def fill_list(tbl_el, items, prefix):
    t = Table(tbl_el, d)
    proto = copy.deepcopy(t.rows[1]._tr)
    like = text_runs(t.rows[1]._tr)[0]
    for r in t.rows[1:]:
        t._tbl.remove(r._tr)
    for it in items:
        num, desc = it["text"].split(":", 1)
        tr = copy.deepcopy(proto); tcs = tr.findall(qn("w:tc"))
        set_runs(tcs[0].find(qn("w:p")), [f"{prefix} {num.split()[-1]}."])
        cell_text(tcs[1], desc.strip(), like=like); cell_text(tcs[2], str(it["page"]), like=like)
        t._tbl.append(tr)

fill_list(els[47], pages["figures"], "Fig")
fill_list(els[74], pages["tables"], "Table")

# ---- one page per item: explicit page breaks instead of the template's filler blank lines
for i in (21, 44, 46):
    Paragraph(els[i], d).paragraph_format.page_break_before = True
Paragraph(els[73], d).paragraph_format.space_before = docx.shared.Pt(30)  # list of tables follows on the same page
fillers = list(range(11, 21)) + list(range(24, 44)) + list(range(48, 73)) + list(range(75, 88))
for i in fillers:
    assert not "".join(t.text or "" for t in els[i].iter(qn("w:t"))).strip(), i
    els[i].getparent().remove(els[i])

# ---- grey border instead of blue
for b in d.element.body.iter(qn("w:pgBorders")):
    for side in b:
        side.set(qn("w:val"), "thickThinSmallGap"); side.set(qn("w:sz"), "24")
        side.set(qn("w:color"), GREY); side.attrib.pop(qn("w:themeColor"), None)

d.save("report/build/front_matter.docx")
print("saved report/build/front_matter.docx:", len(pages["headings"]), "headings,", len(pages["figures"]), "figures,", len(pages["tables"]), "tables")
