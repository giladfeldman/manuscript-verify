# Export a .docx to PDF with hidden Word, with all tracked changes accepted (in a temporary copy) or shown as markup.
# Never opens a visible window; never writes to the input file.
# Usage: powershell -NoProfile -NonInteractive -WindowStyle Hidden -File docx_to_pdf.ps1 -In <docx> -Out <pdf> [-Markup]
param([Parameter(Mandatory = $true)][string]$In, [Parameter(Mandatory = $true)][string]$Out, [switch]$Markup)
$ErrorActionPreference = 'Stop'
# Word is single-instance over COM: with the user's Word open, New-Object would attach to that Word, and Visible/Quit
# would hide or close the user's documents. Refuse instead.
if (Get-Process -Name WINWORD -ErrorAction SilentlyContinue) {
    Write-Output "WORD_OPEN: Word is running (with your documents); not rendering. Run again when Word is closed."
    exit 3
}
$inFull = (Resolve-Path -LiteralPath $In).Path
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("mv-render-" + [guid]::NewGuid().ToString('N') + ".docx")
Copy-Item -LiteralPath $inFull -Destination $tmp
$word = $null; $doc = $null; $ours = @()
try {
    $before = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | ForEach-Object Id)
    $word = New-Object -ComObject Word.Application
    # the Word process THIS script started (none of the user's: the script refuses to run while Word is open)
    $ours = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id } | ForEach-Object Id)
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open($tmp, $false, $false, $false)
    if ($Markup) {
        $doc.ActiveWindow.View.RevisionsFilter.Markup = 2      # wdRevisionsMarkupAll
        $doc.ActiveWindow.View.RevisionsFilter.View = 0        # wdRevisionsViewFinal
    } else {
        $doc.Revisions.AcceptAll()
        $doc.TrackRevisions = $false
    }
    $outFull = [IO.Path]::GetFullPath($Out)
    $doc.ExportAsFixedFormat($outFull, 17)                     # wdExportFormatPDF
    Write-Output "pdf: $outFull"
} finally {
    # Word's Close/Quit take their optional arguments BY REFERENCE: in Windows PowerShell 5.1 a plain 0 throws
    # "Argument: '1' should be a System.Management.Automation.PSReference", Quit never ran and a hidden Word stayed
    # behind. Pass [ref], and let each step run even if the one before it fails.
    $dns = 0                                                   # wdDoNotSaveChanges
    try { if ($doc) { $doc.Close([ref]$dns) } } catch { Write-Output "close failed: $($_.Exception.Message)" }
    try { if ($word) { $word.Quit([ref]$dns); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($word) } } catch { Write-Output "quit failed: $($_.Exception.Message)" }
    # Word can take 10+ s to exit after Quit: wait up to 15 s, then stop only the hidden Word this
    # script started, by the id recorded above
    for ($i = 0; $i -lt 15 -and @($ours | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue }).Count; $i++) { Start-Sleep -Seconds 1 }
    if (-not $ours.Count) { Write-Output "note: could not identify the Word process this script started" }
    foreach ($id in $ours) {
        $p = Get-Process -Id $id -ErrorAction SilentlyContinue
        if ($p -and $p.ProcessName -eq 'WINWORD' -and $p.MainWindowHandle -eq 0) { Stop-Process -Id $id -Force; Write-Output "stopped hidden Word $id" }
    }
    # the temporary copy only, by its literal generated name
    if ((Test-Path -LiteralPath $tmp) -and ((Split-Path $tmp -Leaf) -like 'mv-render-*.docx')) { Remove-Item -LiteralPath $tmp }
}
