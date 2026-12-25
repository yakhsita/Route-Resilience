"""Puts the college cover page and certificate in front of the report body: one PDF for submission."""
import os, pymupdf
os.makedirs("Paper_and_Report", exist_ok=True)
out = pymupdf.open()
for part in ("report/cover_certificate.pdf", "report/report_body.pdf"):
    out.insert_pdf(pymupdf.open(part))
out.save("Paper_and_Report/Route_Resilience_Mini_Project_Report.pdf", garbage=3, deflate=True)
print("pages:", len(out))
