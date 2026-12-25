"""Builds the Mini-Project (CSM506) report for Route Resilience as a Word file.

Formatting follows the department guide: A4, 1.5 line spacing, 1.5" margins,
Times New Roman, chapter titles 18 pt, sections 16 pt, subsections 14 pt, text 12 pt.
Run from the repository root:  python report/build_report.py
"""
import sys
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

OUT = sys.argv[1] if len(sys.argv) > 1 else "report/Route_Resilience_Mini_Project_Report.docx"
FONT = "Times New Roman"
TEXT_W = 5.27  # A4 width 8.27" minus 1.5" + 1.5" margins

# Details still to be confirmed by the team are highlighted in yellow.
PH = {
    "usn1": "1DA24CS220", "usn2": "1DA24CS190", "usn3": "1DA24CS233",
    "guide": "Dr. Srinivasa A. H.", "guide_desig": "Associate Professor, Dept. of CSE",
    "hop": "Dr. Leena Giri G.", "hos": "Dr. Ajay Prakash B V", "principal": "Dr. Mahalinga V. Mandi",
}
AUTHORS = [("Yakhsita Hansdah", "usn1"), ("Sinchana Narasimha Murthy", "usn2"), ("Dhanyashree G M", "usn3")]
TITLE = "ROUTE RESILIENCE: DISRUPTION-AWARE URBAN ROUTING WITH NETWORK VULNERABILITY ANALYSIS AND SATELLITE ROAD EXTRACTION"
YEAR = "2026–27"

doc = Document()

# ---------------------------------------------------------------- styles
def set_font(style_or_run_font, size=None, bold=None, italic=None):
    f = style_or_run_font
    f.name = FONT
    if size: f.size = Pt(size)
    if bold is not None: f.bold = bold
    if italic is not None: f.italic = italic
    f.color.rgb = RGBColor(0, 0, 0)


def force_font(element):
    """Make Times New Roman win over theme fonts for every script."""
    rpr = element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts"); rpr.insert(0, rfonts)
    for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        rfonts.attrib.pop(qn("w:" + a), None)
    for a in ("ascii", "hAnsi", "eastAsia", "cs"):
        rfonts.set(qn("w:" + a), FONT)


normal = doc.styles["Normal"]
set_font(normal.font, 12)
force_font(normal.element)
normal.paragraph_format.line_spacing = 1.5
normal.paragraph_format.space_after = Pt(6)
normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

for name, size, align, before, after in (("Heading 1", 18, WD_ALIGN_PARAGRAPH.CENTER, 0, 18),
                                         ("Heading 2", 16, WD_ALIGN_PARAGRAPH.LEFT, 12, 6),
                                         ("Heading 3", 14, WD_ALIGN_PARAGRAPH.LEFT, 10, 4)):
    st = doc.styles[name]
    set_font(st.font, size, bold=True, italic=False)
    force_font(st.element)
    pf = st.paragraph_format
    pf.alignment = align; pf.space_before = Pt(before); pf.space_after = Pt(after)
    pf.keep_with_next = True; pf.line_spacing = 1.15
    if name == "Heading 1":
        pf.page_break_before = True


def para_style(name, size, bold=False, italic=False, align=WD_ALIGN_PARAGRAPH.CENTER, before=0, after=6, spacing=1.0):
    st = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    st.base_style = normal
    set_font(st.font, size, bold=bold, italic=italic)
    st.paragraph_format.alignment = align
    st.paragraph_format.space_before = Pt(before); st.paragraph_format.space_after = Pt(after)
    st.paragraph_format.line_spacing = spacing
    return st


para_style("FigCap", 11, bold=True, before=4, after=12)
para_style("TabCap", 11, bold=True, before=10, after=4).paragraph_format.keep_with_next = True
para_style("FrontHead", 18, bold=True, after=18, spacing=1.15)
para_style("Cell", 11, align=WD_ALIGN_PARAGRAPH.LEFT, after=0)
para_style("Center", 12, after=0, spacing=1.15)
para_style("Ref", 12, align=WD_ALIGN_PARAGRAPH.LEFT, after=4, spacing=1.15)
para_style("Code", 10, align=WD_ALIGN_PARAGRAPH.LEFT, after=0, spacing=1.0).font.name = "Courier New"

# numbering for bullets / numbered lists, via the default template's list styles
BULLET, NUMBER = "List Bullet", "List Number"
for s in (BULLET, NUMBER):
    st = doc.styles[s]; set_font(st.font, 12); force_font(st.element)
    st.paragraph_format.line_spacing = 1.5; st.paragraph_format.space_after = Pt(2)
    st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

# ---------------------------------------------------------------- page setup
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)
for m in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
    setattr(sec, m, Inches(1.5))
sec.header_distance = sec.footer_distance = Inches(0.6)


def add_field(paragraph, instr, placeholder=""):
    def fld(t):
        r = OxmlElement("w:r"); e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), t); r.append(e); return r
    paragraph._p.append(fld("begin"))
    r = OxmlElement("w:r"); it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = f" {instr} "; r.append(it)
    paragraph._p.append(r)
    paragraph._p.append(fld("separate"))
    if placeholder:
        paragraph.add_run(placeholder)
    paragraph._p.append(fld("end"))


def page_numbers(section, fmt, start=None, title_page=False):
    sp = section._sectPr
    pg = sp.find(qn("w:pgNumType"))
    if pg is None:
        pg = OxmlElement("w:pgNumType"); sp.append(pg)
    pg.set(qn("w:fmt"), fmt)
    if start is not None:
        pg.set(qn("w:start"), str(start))
    section.different_first_page_header_footer = title_page
    section.footer.is_linked_to_previous = False
    fp = section.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_field(fp, "PAGE", "1")
    for r in fp.runs: set_font(r.font, 12)


# ---------------------------------------------------------------- content helpers
def P(text="", style=None, bold=False, italic=False, align=None, size=None, after=None):
    p = doc.add_paragraph(style=style)
    if text:
        add_text(p, text, bold=bold, italic=italic, size=size)
    if align is not None: p.alignment = align
    if after is not None: p.paragraph_format.space_after = Pt(after)
    return p


def add_text(p, text, bold=False, italic=False, size=None):
    """Adds text; **bold** spans and {placeholder} keys are honoured."""
    import re
    for part in re.split(r"(\*\*.+?\*\*|\{\w+\})", text):
        if not part: continue
        if part.startswith("**"):
            for sub in re.split(r"(\{\w+\})", part[2:-2]):
                if not sub: continue
                if sub.startswith("{") and sub[1:-1] in PH:
                    r = p.add_run(PH[sub[1:-1]])
                else:
                    r = p.add_run(sub)
                r.bold = True; r.italic = italic or None
                if size: r.font.size = Pt(size)
            continue
        elif part.startswith("{") and part[1:-1] in PH:
            r = p.add_run(PH[part[1:-1]]); r.bold = bold or None
        else:
            r = p.add_run(part); r.bold = bold or None
        r.italic = italic or None
        if size: r.font.size = Pt(size)
    return p


def H1(text): return doc.add_heading(text, level=1)
def H2(text): return doc.add_heading(text, level=2)
def H3(text): return doc.add_heading(text, level=3)
def bullets(items, style=BULLET):
    for it in items: add_text(doc.add_paragraph(style=style), it)


def figure(path, caption, width=TEXT_W):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True; p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.0
    p.add_run().add_picture(path, width=Inches(width))
    doc.add_paragraph(caption, style="FigCap")


def shade(cell, hexcolor):
    tcpr = cell._tc.get_or_add_tcPr(); s = OxmlElement("w:shd")
    s.set(qn("w:val"), "clear"); s.set(qn("w:color"), "auto"); s.set(qn("w:fill"), hexcolor); tcpr.append(s)


def table(caption, header, rows, widths, center_cols=()):
    doc.add_paragraph(caption, style="TabCap")
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for ri, row in enumerate([header] + rows):
        tr = t.rows[ri]._tr; trpr = tr.get_or_add_trPr(); cs = OxmlElement("w:cantSplit"); trpr.append(cs)
        if ri == 0:
            th = OxmlElement("w:tblHeader"); trpr.append(th)
        for ci, val in enumerate(row):
            c = t.cell(ri, ci); c.width = Inches(widths[ci]); c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cp = c.paragraphs[0]; cp.style = doc.styles["Cell"]
            add_text(cp, str(val), bold=(ri == 0))
            if ri == 0 or ci in center_cols: cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if ri == 0: shade(c, "D9D9D9")
    spacer = doc.add_paragraph(); spacer.paragraph_format.space_after = Pt(0); spacer.paragraph_format.line_spacing = 0.8
    return t


def page_break():
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def college_header(p_after=6):
    P("DR. AMBEDKAR INSTITUTE OF TECHNOLOGY", "Center", bold=True, size=16)
    P("(An Autonomous Institution Affiliated to Visvesvaraya Technological University, Belagavi)", "Center", size=11)
    P("Bengaluru – 560056", "Center", size=11, after=6)
    P("SCHOOL OF COMPUTER SCIENCE AND ENGINEERING", "Center", bold=True, size=13)
    P("Computer Science & Engineering Programme", "Center", bold=True, size=12, after=p_after)


# Cover page and certificate come from the college template (report/fill_cover.py) and are
# placed in front of this document's PDF by report/finalize_in_word.ps1.
front = doc.sections[0]
page_numbers(front, "lowerRoman", start=1)

H1("ACKNOWLEDGEMENT").paragraph_format.page_break_before = False
for t in (
    "The satisfaction that accompanies the successful completion of any task would be incomplete without mentioning the "
    "people who made it possible. We take this opportunity to express our gratitude to everyone who supported us.",
    "We express our sincere thanks to **{principal}**, Principal, Dr. Ambedkar Institute of Technology, for providing an "
    "excellent environment and the facilities needed to carry out this project.",
    "We are grateful to **{hos}**, Professor, School of Computer Science and Engineering (HOS), and to **{hop}**, "
    "Professor and Head, Department of Computer Science and Engineering (HOP), for their encouragement and support.",
    "We are deeply indebted to our guide, **{guide}**, {guide_desig}, for the "
    "valuable guidance, constant supervision and constructive suggestions given throughout the project.",
    "We thank the Mini-Project coordinators and all the teaching and non-teaching staff of the School of Computer Science "
    "and Engineering for their help. We also acknowledge the OpenStreetMap contributors, Esri and its imagery providers, "
    "and TomTom, whose open data and developer services made this work possible.",
    "Finally, we thank our parents and friends for their moral support and encouragement.",
):
    P(t)
P("", after=24)
for name, key in AUTHORS:
    P(f"{name}  ({{{key}}})", align=WD_ALIGN_PARAGRAPH.RIGHT, after=0)

H1("ABSTRACT")
for t in (
    "Urban road networks in fast-growing cities such as Bengaluru are disrupted every day by accidents, waterlogging, "
    "long-running construction and, in extreme cases, floods. Popular navigation services react to traffic speed, but they "
    "do not explain why a route was changed, how fragile a neighbourhood's street network is, or how the physical road has "
    "changed over the years.",
    "This project presents **Route Resilience**, an installable web application that brings three capabilities together. "
    "First, a disruption-aware route planner avoids community-reported hazards and live TomTom traffic incidents for walking, "
    "cycling, two-wheeler and car trips, with turn-by-turn navigation and automatic re-planning. Second, a network "
    "vulnerability analyser downloads the OpenStreetMap road network of any chosen area, samples 160 trips, closure-tests the "
    "most-used road links and finds single points of failure. Third, a U-Net neural network, written from scratch and "
    "trained on dated satellite imagery from Esri World Imagery Wayback, extracts roads at two capture dates and flags road "
    "segments whose visibility has changed.",
    "Tested on two Bengaluru neighbourhoods it never saw during training, the 1.8 million-parameter model reaches a relaxed "
    "F1 score of 0.735 on 2026 imagery and 0.753 on 2013 imagery. Training on both old and new imagery raised the older-imagery "
    "score from 0.655 to 0.753. Three case studies on real disruptions, the Ejipura flyover works in Bengaluru and the "
    "September 2024 Nakkhu river flood in Lalitpur, Nepal, show detours of 21–55 % and a drop in model-observed road "
    "visibility at every affected road. The application keeps working with a slow or missing internet connection, runs on "
    "computers and phones, and passes all 183 automated tests.",
):
    P(t)
P("**Keywords:** road network resilience, disruption-aware routing, graph vulnerability, U-Net, satellite imagery, "
  "change detection, OpenStreetMap, progressive web application", after=0)

P("TABLE OF CONTENTS", "FrontHead").paragraph_format.page_break_before = True
add_field(doc.add_paragraph(), 'TOC \\o "1-2" \\h \\z \\u', "Right-click and choose Update Field to build the table of contents.")
P("LIST OF FIGURES", "FrontHead").paragraph_format.page_break_before = True
add_field(doc.add_paragraph(), 'TOC \\h \\z \\t "FigCap,1"', "Right-click and choose Update Field.")
P("", after=12)
P("LIST OF TABLES", "FrontHead")
add_field(doc.add_paragraph(), 'TOC \\h \\z \\t "TabCap,1"', "Right-click and choose Update Field.")

# ================================================================ main body, arabic page numbers
body = doc.add_section(WD_SECTION.NEW_PAGE)
page_numbers(body, "decimal", start=1)

# ---------------------------------------------------------------- Chapter 1
H1("Chapter 1: Introduction").paragraph_format.page_break_before = False
H2("1.1 Background")
P("Road disruptions in Indian cities are frequent and often long-lived. A single flyover project can occupy a carriageway "
  "for years, monsoon rain floods underpasses within hours, and a minor accident can block a narrow residential road. "
  "Commercial navigation apps adapt to measured traffic speed, but they give travellers little explanation of why a route "
  "changed and give planners no view of which roads a neighbourhood depends on. At the same time, free archives of dated "
  "satellite imagery and open map data such as OpenStreetMap (OSM) make it possible to study how roads change over time.")
H2("1.2 Problem Statement")
P("To design and build an application that (i) plans routes that avoid reported hazards and live traffic incidents for "
  "different modes of travel and explains each reroute; (ii) analyses the street network of any user-selected area to "
  "identify critical roads and single points of failure; and (iii) uses deep learning on dated satellite imagery to detect "
  "where the physical road has changed, while continuing to work under poor internet connectivity.")
H2("1.3 Objectives")
bullets([
    "To plan disruption-aware routes for walking, cycling, two-wheeler and car trips using community reports and TomTom live incidents.",
    "To provide turn-by-turn navigation that re-plans automatically when the user moves or the incident picture changes.",
    "To measure the resilience of any area's road network through trip sampling, road-closure tests and bridge detection.",
    "To train a U-Net model that extracts roads from satellite images of two different dates and to compare the dates road by road.",
    "To demonstrate the system on real disruptions in Bengaluru and Nepal using dated imagery and news records.",
    "To make the application installable on phones and usable offline through fallbacks.",
])
H2("1.4 Scope of the Project")
P("The application covers Bengaluru for routing, with an offline main-road network as a fallback, and any location in the "
  "world for the network and imagery analysis. Live data is only as complete as its providers: an empty incident feed does "
  "not mean every road is open. Satellite road predictions are observations of imagery and are never treated as proof that "
  "a road is open or closed. The system is a student prototype and is not intended for emergency dispatch.")
H2("1.5 Organisation of the Report")
P("Chapter 2 reviews related work. Chapter 3 lists the requirements. Chapter 4 describes the system design and Chapter 5 its "
  "implementation. Chapter 6 covers testing and Chapter 7 presents the results. The report ends with applications, the "
  "conclusion with future enhancements, and the references.")

# ---------------------------------------------------------------- Chapter 2
H1("Chapter 2: Literature Survey")
H2("2.1 Road Network Vulnerability")
P("Jenelius et al. [1] define the importance of a road link as the increase in travel cost when that link is removed, and "
  "Mattsson and Jenelius [2] review research on the vulnerability and resilience of transport systems. Betweenness "
  "centrality [3] is often used to estimate how many trips depend on a link, while the bridges of a graph [4] are links "
  "whose removal disconnects the network. OSMnx [5] made it practical to build analysable street graphs from OpenStreetMap "
  "[6]. These methods usually run offline on one study area; our analyser applies them interactively to any area.")
H2("2.2 Road Extraction from Satellite Imagery")
P("Mnih and Hinton [7] first trained road detectors on aerial images using labels taken from maps. Encoder–decoder networks "
  "then became the standard approach: the U-Net [8], its residual version for roads [9] and D-LinkNet [10], which won the "
  "DeepGlobe road extraction challenge [11]. These works evaluate images of a single date. We train on two capture dates "
  "per area to reduce the difference between old and new satellite sensors, and we use the model to compare the dates.")
H2("2.3 Routing and Navigation")
P("Shortest paths are computed with Dijkstra's algorithm [12], and OSRM [13] offers fast routing on OpenStreetMap data. "
  "Commercial navigation systems use live traffic but do not expose network fragility or imagery evidence to the user.")
table("Table 2.1: Summary of the literature survey", ["Work", "Method", "Gap addressed in this project"], [
    ["Jenelius et al. [1]", "Link importance from cost increase on removal", "Made interactive for any area by sampling trips"],
    ["Freeman [3]; Tarjan [4]", "Betweenness centrality; bridge detection", "Combined with closure tests and a 250 m cut-off rule"],
    ["Boeing (OSMnx) [5]", "Street graphs from OpenStreetMap", "Used with a 500 m buffer to avoid edge effects"],
    ["Mnih and Hinton [7]", "Road detection with map-derived labels", "Labels drawn at road-class widths with an ignore band"],
    ["Ronneberger et al. (U-Net) [8]", "Encoder–decoder segmentation", "Small CPU-trainable U-Net applied to two image dates"],
    ["Zhou et al. (D-LinkNet) [10]", "Road extraction on single-date imagery", "Multi-date training and road-by-road change detection"],
    ["Luxen and Vetter (OSRM) [13]", "Fast routing on OSM data", "Wrapped with hazard avoidance and an offline fallback"],
], [1.55, 1.85, 1.87])

# ---------------------------------------------------------------- Chapter 3
H1("Chapter 3: Requirement Specifications")
H2("3.1 Functional Requirements")
bullets([
    "**FR1:** The user shall search places by name or address, use the current location, or click the map to set the start and destination.",
    "**FR2:** The system shall plan a route for the chosen mode and avoid open incident reports and severe live incidents, showing the route before and after any reroute.",
    "**FR3:** The user shall report an accident, flooding, construction or other issue on the map; routes shall avoid it at once.",
    "**FR4:** The system shall provide turn-by-turn navigation with arrival time and re-plan during the journey.",
    "**FR5:** For any area and radius (600 m, 1 km or 1.5 km), the system shall compute critical roads, closure effects and single points of failure.",
    "**FR6:** The system shall fetch dated satellite imagery, extract roads with the U-Net and report road-by-road changes.",
    "**FR7:** The user shall be able to sign in, add guardians and share a live location link during navigation, and reach emergency numbers through an SOS menu.",
])
H2("3.2 Non-Functional Requirements")
bullets([
    "**Availability:** the planner, place search and analyser shall keep working without internet using stored data.",
    "**Performance:** a route shall be planned in a few seconds; long analyses run as background jobs with step-by-step progress.",
    "**Usability:** the interface shall adapt to desktop, tablet and phone screens and support light and dark themes.",
    "**Security:** passwords shall be hashed, sessions protected and API keys kept on the server.",
    "**Honesty of output:** model predictions shall be labelled as observations, never as proof of road status.",
])
H2("3.3 Hardware Requirements")
table("Table 3.1: Hardware requirements", ["Component", "Minimum specification"], [
    ["Processor", "64-bit dual-core CPU (no GPU needed; the U-Net is trained on CPU)"],
    ["Memory", "8 GB RAM"],
    ["Storage", "2 GB free disk space for the code, model, imagery and caches"],
    ["Client device", "Any computer or smartphone with a modern browser"],
    ["Network", "Internet connection for live data and first-time imagery download (optional afterwards)"],
], [1.5, 3.77])
H2("3.4 Software Requirements")
table("Table 3.2: Software requirements", ["Category", "Software"], [
    ["Operating system", "Windows 10/11, macOS or Linux"],
    ["Language", "Python 3.12 or later; JavaScript (ES2020) for the front end"],
    ["Graph and geometry", "NetworkX, OSMnx, Shapely, pyproj, NumPy, SciPy"],
    ["Machine learning", "PyTorch (CPU build), Pillow"],
    ["Database", "SQLite (built into Python)"],
    ["Testing", "pytest"],
    ["Browser", "Chrome, Edge, Firefox or Safari"],
    ["Development tools", "Visual Studio Code, Git and GitHub"],
], [1.5, 3.77])
H2("3.5 External Data and Services")
table("Table 3.3: External data sources and services", ["Service", "Use in the project"], [
    ["OpenStreetMap (Overpass API)", "Road network of any area; training labels for the U-Net"],
    ["OSRM / Valhalla", "Route alternatives for walking, cycling and driving"],
    ["Photon", "Place and address search"],
    ["TomTom Traffic Incidents API", "Live accidents, closures, floods, roadworks and jams (optional key)"],
    ["Esri World Imagery Wayback", "Dated satellite imagery since 2014, with capture-date metadata"],
], [2.1, 3.17])

# ---------------------------------------------------------------- Chapter 4
H1("Chapter 4: System Design")
H2("4.1 System Architecture")
P("Figure 4.1 shows the architecture. A single Python process serves both the REST API and the static front end. The "
  "browser client contains five screens. The server contains the journey service for routing, the route-scoring logic, "
  "the network-resilience module and the area-analysis job that runs the imagery and U-Net pipeline. Long-running work runs "
  "in background threads, and the browser polls its progress.")
figure("paper/fig/architecture.png", "Figure 4.1: System architecture of Route Resilience")
H2("4.2 Module Design")
bullets([
    "**Route planner and navigation:** geocoding, route alternatives, hazard avoidance, live-traffic ranking and turn-by-turn guidance.",
    "**Incident reports:** creation, validation and status changes (new, confirmed, resolved) stored in SQLite.",
    "**City roads analyser:** a five-step job (roads, network, imagery, U-Net, change) whose results are saved for reuse.",
    "**Case studies:** real disruptions shown on two dated images with the modelled closure, the reroute and U-Net results.",
    "**Accounts, sharing and SOS:** sign-in, guardians, live location links and one-tap emergency numbers.",
])
H2("4.3 Route Planning Flow")
P("Figure 4.2 shows how a route is planned. Online routing services are tried first, with an offline Dijkstra router as the "
  "fallback. Each candidate route is matched against open reports and live incidents, a detour is requested if the preferred "
  "route crosses a hazard, and the candidates are ranked before the result is shown.")
figure("report/fig/route_flow.png", "Figure 4.2: Flowchart of disruption-aware route planning", width=3.2)
H2("4.4 Area Analysis Pipeline")
figure("report/fig/area_pipeline.png", "Figure 4.3: Five-step pipeline of the City roads analyser")
H2("4.5 U-Net Model Design")
P("The road-extraction model (Figure 4.4) is a U-Net with four encoder levels of 16, 32, 64 and 128 channels, a 256-channel "
  "bottleneck and a matching decoder with bilinear up-sampling. Skip connections pass fine detail from the encoder to the "
  "decoder. Each block applies two 3×3 convolutions with batch normalisation and ReLU. The output is one logit per pixel, "
  "converted to a road probability with a sigmoid. The model has 1.8 million parameters.")
figure("report/fig/unet.png", "Figure 4.4: Architecture of the U-Net used for road extraction", width=4.4)
H2("4.6 Database and API Design")
table("Table 4.1: Database tables (SQLite)", ["Table", "Main fields"], [
    ["hazards", "id, category, description, latitude, longitude, status (new / confirmed / resolved), timestamps"],
    ["users", "id, email, PBKDF2 password hash, profile JSON (name, guardians with share flag)"],
    ["account_sessions", "SHA-256 hash of session token, user id, expiry time"],
], [1.5, 3.77])
table("Table 4.2: Main REST API endpoints", ["Endpoint", "Purpose"], [
    ["POST /api/routes", "Plan a route for a start, destination and mode"],
    ["POST /api/geocode, /api/reverse", "Place search and reverse geocoding"],
    ["GET/POST /api/hazards", "List and create incident reports"],
    ["POST /api/live/incidents", "TomTom incidents and open reports in a map area"],
    ["POST /api/areas/analyse", "Start (or reuse) an area analysis job"],
    ["GET /api/areas/jobs/<id>", "Step-by-step progress of a job"],
    ["POST /api/route/analysis", "Critical roads and U-Net visibility along a route"],
    ["POST /api/share/start, /update", "Start and update live location sharing"],
], [2.3, 2.97])

# ---------------------------------------------------------------- Chapter 5
H1("Chapter 5: Implementation")
H2("5.1 Technology Stack")
P("The server is written in Python using the standard-library HTTP server, so it starts with one command "
  "(python web_app.py) and needs no web framework. NetworkX handles graphs, Shapely and pyproj handle geometry, and SQLite "
  "stores reports and accounts. The front end is plain JavaScript with a hand-written SVG map engine and CSS design tokens "
  "for light and dark themes, so no build step is needed. The U-Net is written in PyTorch. The code base has about 7,700 "
  "lines across the server, machine-learning and front-end modules.")
H2("5.2 Disruption-Aware Routing")
P("The journey service asks OSRM for route alternatives, falls back to Valhalla, and finally to an offline Dijkstra router "
  "built on a packed Bengaluru main-road network. Every open report is treated as an obstacle: if the preferred route passes "
  "near one, the router is asked again with avoidance polygons around it. Live TomTom incidents are matched to each route by "
  "geometric proximity. Routes are ranked first by the number of road closures on them, then by the penalised length")
P("C(r) = L(r) + Σ c_k", "Center", italic=True, after=6)
P("where L(r) is the route length in metres and c_k is a penalty for each incident on the route: 500 m for an accident, "
  "700 m for flooding and 120 m multiplied by the delay level for a traffic jam. Travel times use typical city speeds of "
  "5, 14, 24 and 20 km/h for walking, cycling, two-wheeler and car. During navigation the route is re-planned every 50 m and "
  "whenever incidents near the route change.")
H2("5.3 Network Resilience Analysis")
P("For a chosen centre and radius, OSM roads from motorway to residential level are downloaded with a 500 m buffer so that "
  "edge roads are not mistaken for dead ends. The closure test works as follows:")
bullets([
    "Sample 160 trips between junctions at least 400 m apart and route each by shortest length.",
    "Count how many trips use each road link and select the 12 most-used links.",
    "Remove each selected link in turn and re-route the trips that used it.",
    "Record trips that can no longer be completed and the mean and worst detour percentage.",
    "Mark a link as a single point of failure if it is a bridge of the graph whose removal cuts off at least 250 m of road.",
], style=NUMBER)
P("The mean detour for a closed link is the average of (new length − old length) / old length × 100 over the affected trips. "
  "Robustness is the share of sampled trips still possible after the worst single closure.")
H2("5.4 U-Net Training")
P("Imagery is taken from Esri World Imagery Wayback at zoom level 17 (about 1.16 m per pixel). For each area, the capture "
  "date, sensor and resolution are read from Esri's metadata service, and cloudy releases are skipped. Training labels are "
  "drawn from OSM road centre-lines at typical widths for each road class (for example 12 m for primary and 6 m for "
  "residential roads), with a 2-pixel ignore band at label edges.")
bullets([
    "**Training areas:** Koramangala, Jayanagar, Indiranagar, Malleshwaram, HSR Layout and Rajajinagar, each with its newest image (8 Jan 2026) and oldest clear image (11 Jan 2013).",
    "**Validation:** the eastern 20 % strip of each training area, used to choose the best epoch and threshold.",
    "**Testing:** BTM Layout and Basavanagudi, never seen during training.",
    "**Training settings:** 256-pixel random crops with flips, rotations and colour jitter; loss = binary cross-entropy + Dice; AdamW optimiser with a one-cycle learning rate; 18 epochs of 320 crops, batch size 8; 23 minutes on a laptop CPU.",
])
H2("5.5 Change Detection")
P("Images from different dates can be offset by several metres. The offset is estimated by phase correlation of edge "
  "images using the Fourier transform, and the older image is shifted to match. Each OSM road link is sampled every 2 "
  "pixels, and its visibility on each date is the share of samples where the model predicts road. A link is labelled "
  "newly visible (at least 50 % now and under 25 % before), no longer visible (the reverse), visible in both, not detected "
  "or partial. Flags are leads to check on the ground, because a flyover deck, trees or shadows can hide a road that is still open.")
H2("5.6 Front End, Offline Operation and Security")
bullets([
    "**Responsive PWA:** three layouts (desktop, tablet, phone with a bottom tab bar), a web manifest and a service worker that caches the app shell and up to 600 map tiles, so it installs on Android and iPhone.",
    "**Offline fallbacks:** an offline router, a built-in list of 100 Bengaluru places, cached road downloads, and shipped road data for the analyser; imagery steps are skipped with a clear note when there is no connection.",
    "**Security:** PBKDF2-SHA256 password hashing (600,000 iterations), session tokens stored as SHA-256 hashes in HttpOnly SameSite cookies, rejection of cross-origin requests, a 1 MB request limit, and a TomTom key that never leaves the server. Live-location links use 128-bit random tokens and expire after 3 hours.",
])

# ---------------------------------------------------------------- Chapter 6
H1("Chapter 6: System Testing")
H2("6.1 Testing Approach")
P("The project uses automated unit and integration tests written with pytest. Tests run fully offline: they use synthetic "
  "road graphs, fake TomTom responses and temporary databases, so they give the same result on any computer. The PyTorch "
  "tests are skipped automatically if PyTorch is not installed. The complete suite of **183 tests passed in 21.5 seconds** "
  "on the development laptop.")
table("Table 6.1: Summary of the automated test suite", ["Area tested", "Test files", "Tests"], [
    ["Graph algorithms: routing, single and multiple closures, criticality, resilience, vulnerability, heatmaps", "13", "107"],
    ["OSM graph loading, OSM routing and road-selection API", "3", "25"],
    ["Live traffic, travel modes and hazard avoidance", "1", "13"],
    ["Offline search, routing and analysis", "2", "10"],
    ["City roads analyser: graph building, metrics, change detection", "1", "8"],
    ["U-Net inference, configuration and georeferencing", "2", "12"],
    ["Incident reports and live location sharing", "2", "8"],
    ["**Total**", "**24**", "**183**"],
], [3.47, 0.9, 0.9], center_cols=(1, 2))
H2("6.2 Sample Test Cases")
table("Table 6.2: Sample test cases", ["ID", "Test case", "Expected result", "Result"], [
    ["T1", "Plan a route when an open report lies on the shortest path", "Route avoids the report without being asked", "Pass"],
    ["T2", "A resolved report lies on the route", "No reroute is made", "Pass"],
    ["T3", "TomTom reports a closure on one alternative", "The open alternative is chosen", "Pass"],
    ["T4", "Close one direction of a two-way road", "Reverse direction still routes; a detour is found", "Pass"],
    ["T5", "Routing service blocked (no internet)", "Offline main-road router is used", "Pass"],
    ["T6", "Area analysis with no network", "Stops quickly, uses cached or stored roads, skips imagery", "Pass"],
    ["T7", "Report with invalid location or category", "Report is rejected", "Pass"],
    ["T8", "Synthetic graph with a bridge link", "Single point of failure is detected", "Pass"],
    ["T9", "Predict a mask on an image larger than one tile", "Tiles are blended; output keeps image size", "Pass"],
    ["T10", "Save TomTom key", "Key is validated and never returned to the browser", "Pass"],
], [0.45, 2.0, 2.15, 0.67], center_cols=(0, 3))

# ---------------------------------------------------------------- Chapter 7
H1("Chapter 7: Results and Discussions")
H2("7.1 Application Screens")
P("Figure 7.1 shows the route planner after a reroute, with the before and after maps, the route analysis and the live "
  "traffic panel. Figures 7.2 and 7.3 show the City roads analyser.")
figure("doc/screenshots/01-planner-reroute.png", "Figure 7.1: Route planner showing a reroute around a reported incident")
figure("doc/screenshots/06-analyser-resilience.png", "Figure 7.2: City roads analyser – network resilience results")
figure("doc/screenshots/07-analyser-imagery.png", "Figure 7.3: U-Net road masks on 2013 and 2026 satellite imagery")
H2("7.2 Network Analysis of Koramangala")
P("Table 7.1 shows the analysis of a 1 km radius around Koramangala. The grid is dense and well connected: after the worst "
  "single closure every sampled trip was still possible, so closures cause detours rather than disconnection. The most "
  "critical link, a 42 m stretch of Sri Rama Temple Road used by 41 of the 160 trips, causes a mean detour of 25.6 % and "
  "up to 110.8 % for one trip. The largest of the ten single points of failure, a 112 m residential road, cuts off 5.7 km "
  "of road and 64 junctions. Figure 7.4 shows the effect of closing individual one-way road segments on the full "
  "Koramangala graph.")
table("Table 7.1: Network analysis of Koramangala (1 km radius)", ["Metric", "Value", "Metric", "Value"], [
    ["Road length", "93.8 km", "Sampled trips", "160"],
    ["Intersections", "891", "Links closure-tested", "12"],
    ["Road segments", "1,498", "Robustness", "100 %"],
    ["Dead ends", "175", "Worst mean detour", "25.6 %"],
    ["Link–node ratio", "1.34", "Worst single-trip detour", "110.8 %"],
    ["Circuity", "1.31", "Single points of failure", "10"],
], [1.35, 0.95, 1.95, 1.02], center_cols=(1, 3))
figure("paper/fig/impact_heatmaps.png", "Figure 7.4: Simulated road-closure impact: (A) journeys disconnected, (B) extra travel distance")
H2("7.3 U-Net Road Extraction Results")
P("Table 7.2 compares two models on the unseen test areas. The first model, trained only on 2026 imagery, scored well on "
  "new images but poorly on 2013 images, because it over-predicted roads on the older sensor. Adding each area's older image "
  "to training raised the 2013 score from 0.655 to 0.753 for a drop of only 0.011 on 2026 images. Figure 7.5 shows the "
  "training curve; epoch 14 gave the best validation score.")
table("Table 7.2: U-Net results on test areas (BTM Layout, Basavanagudi)", ["Training data", "Test imagery", "Relaxed F1", "Precision", "Recall", "IoU"], [
    ["Newest + older", "2026", "**0.735**", "0.679", "0.801", "0.351"],
    ["Newest + older", "2013", "**0.753**", "0.710", "0.802", "0.388"],
    ["Newest only", "2026", "0.746", "0.676", "0.834", "0.363"],
    ["Newest only", "2013", "0.655", "0.546", "0.818", "0.293"],
], [1.25, 0.95, 0.85, 0.8, 0.72, 0.7], center_cols=(1, 2, 3, 4, 5))
figure("paper/fig/training_curve.png", "Figure 7.5: Training loss and validation F1 score per epoch", width=4.2)
H2("7.4 Case Studies")
P("Three documented disruptions were reproduced on dated imagery. In each case the affected road is treated as fully closed, "
  "the trip is re-routed on the OSM graph, and the U-Net is run around the site without being told where the change is "
  "(Table 7.3, Figure 7.6).")
bullets([
    "**Case 1 – Mahayogi Vemana Road, Bengaluru:** the Ejipura elevated corridor, under construction since 2017 [14], now runs above the road.",
    "**Case 2 – Inner Ring Road at Sony World Junction:** the same corridor lifts over the junction towards Ejipura.",
    "**Case 3 – Nakkhu Khola Corridor Marg, Lalitpur, Nepal:** on 27–28 September 2024 the Nakkhu river overflowed and buried the road under water and mud [15].",
])
table("Table 7.3: Case study results", ["Case", "Imagery", "Trip length (km)", "Detour", "Road visible"], [
    ["1. Mahayogi Vemana Rd", "2016 → 2026", "1.72 → 2.66", "+55 %", "66 % → 51 %"],
    ["2. Inner Ring Road", "2016 → 2026", "1.10 → 1.44", "+32 %", "55 % → 37 %"],
    ["3. Nakkhu Corridor, Nepal", "2024 → 2025", "2.35 → 2.84", "+21 %", "31 % → 25 %"],
], [1.5, 1.05, 1.05, 0.62, 1.05], center_cols=(1, 2, 3, 4))
figure("paper/fig/case_studies.png", "Figure 7.6: Case studies: (a) trip length before and after, (b) road visible to the U-Net", width=4.2)
H2("7.5 Discussion")
P("Both Bengaluru roads now under the flyover deck lose visibility, and the separate 1 km Koramangala analysis listed the "
  "same stretches as no longer visible (Inner Ring Road 100 % → 0 %, Mahayogi Vemana Road 91 % → 16 %). In Nepal the model "
  "works outside the city it was trained on and agrees much less with OSM (F1 0.39), so that case relies mainly on the news "
  "record and the reroute. The main limitations are that the model learns OpenStreetMap's idea of a road, roads under trees "
  "are often missed, predicted masks are not used for routing, live data is only as complete as its providers, and travel "
  "times use typical rather than live speeds.")

# ---------------------------------------------------------------- Applications, conclusion, references
H1("Applications")
bullets([
    "**Commuters, riders, cyclists and pedestrians:** mode-specific routes that avoid accidents, waterlogging and roadworks, with a reason for every reroute.",
    "**Urban planners and traffic police:** identifying critical roads and single points of failure before planning closures or diversions.",
    "**Disaster management:** testing which roads a flood or landslide would cut, and comparing pre- and post-event imagery.",
    "**Infrastructure monitoring:** spotting roads that changed between satellite captures, such as new flyovers.",
    "**Personal safety:** live location sharing with guardians and one-tap emergency numbers.",
])

conc = H1("Conclusion and Future Enhancement")
conc.paragraph_format.page_break_before = False
conc.paragraph_format.space_before = Pt(6)
H2("Conclusion")
P("Route Resilience combines three usually separate views of a city's roads – live disruption-aware routing, structural "
  "vulnerability analysis and satellite evidence of physical change – in one installable application that keeps working "
  "with poor connectivity. Training on both old and new imagery made a small U-Net, trained on a laptop CPU, usable across a "
  "13-year gap between sensors, and road-by-road change detection independently highlighted the roads affected by real "
  "construction. All 183 automated tests pass.")
H2("Future Enhancement")
bullets([
    "Fine-tune the U-Net on imagery from other cities, and detect flood extent from radar (SAR) imagery.",
    "Convert predicted masks into graphs to find unmapped roads; use live traffic speeds for travel times.",
])

H1("References")
for i, ref in enumerate([
    "E. Jenelius, T. Petersen and L.-G. Mattsson, “Importance and exposure in road network vulnerability analysis,” Transportation Research Part A, vol. 40, no. 7, pp. 537–560, 2006.",
    "L.-G. Mattsson and E. Jenelius, “Vulnerability and resilience of transport systems – A discussion of recent research,” Transportation Research Part A, vol. 81, pp. 16–34, 2015.",
    "L. C. Freeman, “A set of measures of centrality based on betweenness,” Sociometry, vol. 40, no. 1, pp. 35–41, 1977.",
    "R. E. Tarjan, “A note on finding the bridges of a graph,” Information Processing Letters, vol. 2, no. 6, pp. 160–161, 1974.",
    "G. Boeing, “OSMnx: New methods for acquiring, constructing, analyzing, and visualizing complex street networks,” Computers, Environment and Urban Systems, vol. 65, pp. 126–139, 2017.",
    "M. Haklay and P. Weber, “OpenStreetMap: User-generated street maps,” IEEE Pervasive Computing, vol. 7, no. 4, pp. 12–18, 2008.",
    "V. Mnih and G. E. Hinton, “Learning to detect roads in high-resolution aerial images,” in Proc. European Conference on Computer Vision (ECCV), 2010, pp. 210–223.",
    "O. Ronneberger, P. Fischer and T. Brox, “U-Net: Convolutional networks for biomedical image segmentation,” in Proc. MICCAI, 2015, pp. 234–241.",
    "Z. Zhang, Q. Liu and Y. Wang, “Road extraction by deep residual U-Net,” IEEE Geoscience and Remote Sensing Letters, vol. 15, no. 5, pp. 749–753, 2018.",
    "L. Zhou, C. Zhang and M. Wu, “D-LinkNet: LinkNet with pretrained encoder and dilated convolution for high resolution satellite imagery road extraction,” in Proc. IEEE CVPR Workshops, 2018, pp. 182–186.",
    "I. Demir et al., “DeepGlobe 2018: A challenge to parse the Earth through satellite images,” in Proc. IEEE CVPR Workshops, 2018, pp. 172–181.",
    "E. W. Dijkstra, “A note on two problems in connexion with graphs,” Numerische Mathematik, vol. 1, pp. 269–271, 1959.",
    "D. Luxen and C. Vetter, “Real-time routing with OpenStreetMap data,” in Proc. 19th ACM SIGSPATIAL GIS, 2011, pp. 513–516.",
    "“Delays, debt, disputes: Inside the saga of Bengaluru’s Ejipura flyover,” The News Minute. [Online]. Available: https://www.thenewsminute.com/karnataka/delays-debt-disputes-inside-the-saga-of-bengalurus-ejipura-flyover",
    "“Life a struggle for Nakkhu flood victims as mud clogs streets,” The Kathmandu Post, 4 Oct. 2024. [Online]. Available: https://kathmandupost.com/national/2024/10/04/life-a-struggle-for-nakkhu-flood-victims-as-mud-clogs-streets",
], 1):
    p = doc.add_paragraph(style="Ref")
    p.paragraph_format.left_indent = Inches(0.4); p.paragraph_format.first_line_indent = Inches(-0.4)
    p.add_run(f"[{i}]\t{ref}")

BORDER = ('<w:pgBorders xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" w:offsetFrom="page">'
          + "".join(f'<w:{e} w:val="twistedLines1" w:sz="18" w:space="24" w:color="5B9BD5"/>' for e in ("top", "left", "bottom", "right"))
          + '</w:pgBorders>')
from docx.oxml import parse_xml
for section in doc.sections:
    sp = section._sectPr
    for old in sp.findall(qn("w:pgBorders")): sp.remove(old)
    # schema order: pgBorders comes after pgMar and before pgNumType
    anchor = sp.find(qn("w:pgMar"))
    anchor.addnext(parse_xml(BORDER))
doc.save(OUT)
print("saved", OUT)
