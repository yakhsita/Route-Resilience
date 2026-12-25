# Updates the table of contents, lists of figures/tables and page numbers in Word, then exports
# the report body and the filled college cover/certificate to PDF.
$root = "D:\Route-Resilience\report"
$w = New-Object -ComObject Word.Application; $w.Visible = $false; $w.DisplayAlerts = 0
try {
  $d = $w.Documents.Open("$root\Route_Resilience_Mini_Project_Report.docx")
  foreach ($n in @(-20, -21)) {          # wdStyleTOC1, wdStyleTOC2
    $st = $d.Styles.Item($n)
    $st.Font.Name = "Times New Roman"; $st.Font.Size = 12
    $st.ParagraphFormat.LineSpacingRule = 0; $st.ParagraphFormat.SpaceAfter = 3; $st.ParagraphFormat.SpaceBefore = 0
  }
  $d.Fields.Update() | Out-Null
  foreach ($t in $d.TablesOfContents) { $t.Update() }
  $d.Repaginate()
  foreach ($t in $d.TablesOfContents) { $t.UpdatePageNumbers() }
  "body pages: " + $d.ComputeStatistics(2)
  $d.Save()
  $d.ExportAsFixedFormat("$root\report_body.pdf", 17)
  $d.Close()
  $c = $w.Documents.Open("$root\cover_certificate.docx")
  "cover pages: " + $c.ComputeStatistics(2)
  $c.ExportAsFixedFormat("$root\cover_certificate.pdf", 17)
  $c.Close(0)
} finally { $w.Quit() }
