# Builds Paper_and_Report/Route_Resilience_Mini_Project_Report.pdf: the college cover page and
# certificate, the department's front matter, and the report body, in one PDF.
# Needs Microsoft Word and Python with python-docx, matplotlib and pymupdf.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File report\build.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot; Push-Location (Split-Path $root)
try {
  New-Item -ItemType Directory -Force "$root\build" | Out-Null
  python report/make_report_figs.py;  if ($LASTEXITCODE) { throw "figures failed" }
  python report/build_report.py;      if ($LASTEXITCODE) { throw "body failed" }
  & "$root\measure_body.ps1"
  python report/fill_cover.py;        if ($LASTEXITCODE) { throw "cover failed" }
  python report/fill_front.py;        if ($LASTEXITCODE) { throw "front matter failed" }
  & "$root\export_front.ps1"
  python report/merge_pdf.py;         if ($LASTEXITCODE) { throw "merge failed" }
  Remove-Item -Recurse -Force "$root\build"                     # intermediate files
} finally { Pop-Location }
