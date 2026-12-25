# Lays out the report body in Word and records the page of every chapter, section, figure and
# table caption in report/build/body_pages.json (used for the contents and lists), and exports
# report/build/body.pdf.
$build = Join-Path $PSScriptRoot "build"
$w = New-Object -ComObject Word.Application; $w.Visible = $false; $w.DisplayAlerts = 0
try {
  $d = $w.Documents.Open("$build\body.docx")
  $d.Repaginate()
  $h = @(); $f = @(); $t = @()
  foreach ($p in $d.Paragraphs) {
    $s = $p.Style.NameLocal; $txt = $p.Range.Text.Trim()
    if (-not $txt) { continue }
    $pg = $p.Range.Information(1)   # wdActiveEndAdjustedPageNumber
    if ($s -eq "RR Heading 1") { $h += @{level = 1; text = $txt; page = $pg} }
    elseif ($s -eq "RR Heading 2") { $h += @{level = 2; text = $txt; page = $pg} }
    elseif ($s -eq "FigCap") { $f += @{text = $txt; page = $pg} }
    elseif ($s -eq "TabCap") { $t += @{text = $txt; page = $pg} }
  }
  $json = @{headings = $h; figures = $f; tables = $t} | ConvertTo-Json -Depth 4
  [System.IO.File]::WriteAllText("$build\body_pages.json", $json, (New-Object System.Text.UTF8Encoding($false)))
  "body: " + $d.ComputeStatistics(2) + " pages, " + $h.Count + " headings"
  $d.ExportAsFixedFormat("$build\body.pdf", 17)
  $d.Close(0)
} finally { $w.Quit() }
