"""Joins cover + certificate, front matter and report body into the single report PDF."""
import pymupdf
out = pymupdf.open()
for part in ("cover_certificate", "front_matter", "body"):
    out.insert_pdf(pymupdf.open(f"report/build/{part}.pdf"))
out.set_metadata({"title": "Route Resilience: Mini-Project Report",
                  "author": "Yakhsita Hansdah, Sinchana Narasimha Murthy, Dhanyashree G M"})
out.save("Paper_and_Report/Route_Resilience_Mini_Project_Report.pdf", garbage=3, deflate=True)
print("report:", len(out), "pages -> Paper_and_Report/Route_Resilience_Mini_Project_Report.pdf")
