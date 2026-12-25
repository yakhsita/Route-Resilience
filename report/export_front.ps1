# Exports the filled cover/certificate and front matter (report/build/*.docx) to PDF.
$build = Join-Path $PSScriptRoot "build"
$w = New-Object -ComObject Word.Application; $w.Visible = $false; $w.DisplayAlerts = 0
try {
  foreach ($n in @("cover_certificate", "front_matter")) {
    $c = $w.Documents.Open("$build\$n.docx")
    "$n`: " + $c.ComputeStatistics(2) + " pages"
    $c.ExportAsFixedFormat("$build\$n.pdf", 17)
    $c.Close(0)
  }
} finally { $w.Quit() }
