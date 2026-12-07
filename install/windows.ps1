# Installa (o aggiorna) Sottovoce su Windows 10/11, in una riga (PowerShell):
#
#   irm https://raw.githubusercontent.com/AleFlu/Sottovoce/main/install/windows.ps1 | iex
#
# Scarica l'ultima versione dalla pagina Releases, la mette in
# %LOCALAPPDATA%\Programs\Sottovoce (niente permessi di amministratore) e crea i
# collegamenti nel menu Start e sul desktop. Per provarlo: $env:SOTTOVOCE_URL (zip),
# $env:SOTTOVOCE_DIR (cartella), $env:SOTTOVOCE_NO_OPEN = "1" (niente collegamenti né avvio).
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'   # con la barra Invoke-WebRequest è molto più lento

    $url = if ($env:SOTTOVOCE_URL) { $env:SOTTOVOCE_URL } else {
        'https://github.com/AleFlu/Sottovoce/releases/latest/download/Sottovoce-Windows.zip' }
    $dest = if ($env:SOTTOVOCE_DIR) { $env:SOTTOVOCE_DIR } else {
        Join-Path $env:LOCALAPPDATA 'Programs\Sottovoce' }

    if (Get-Process -Name Sottovoce -ErrorAction SilentlyContinue) {
        Write-Host 'Sottovoce è aperta: chiudila e rilancia il comando.'
        return
    }

    $zip = Join-Path ([IO.Path]::GetTempPath()) 'Sottovoce.zip'
    Write-Host 'Scarico Sottovoce…'
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    # .NET invece di Expand-Archive: il modulo Archive cambia fra Windows PowerShell e
    # PowerShell 7 e, se si mescolano (PSModulePath ereditato), Expand-Archive fallisce
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($zip, $dest)
    Remove-Item $zip
    Get-ChildItem $dest -Recurse -File | Unblock-File
    $exe = Join-Path $dest 'Sottovoce.exe'
    if (-not (Test-Path $exe)) { throw "Il file scaricato non contiene Sottovoce.exe." }
    Write-Host "Sottovoce è in $dest."

    if ($env:SOTTOVOCE_NO_OPEN) { return }
    $shell = New-Object -ComObject WScript.Shell
    foreach ($dir in @([Environment]::GetFolderPath('Programs'),
                       [Environment]::GetFolderPath('Desktop'))) {
        $link = $shell.CreateShortcut((Join-Path $dir 'Sottovoce.lnk'))
        $link.TargetPath = $exe
        $link.WorkingDirectory = $dest
        $link.Save()
    }
    Start-Process $exe
}
