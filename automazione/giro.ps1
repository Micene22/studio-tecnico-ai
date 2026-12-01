# Giro automatico del gestionale gare (compito 7). Lo lancia il pianificatore interno (gare/pianificatore.py,
# avviato da Avvia_gestionale.bat) oppure lo si lancia a mano. Scrive solo dentro CodeMVP\logs: nessuna modifica
# al sistema (PowerShell con -ExecutionPolicy Bypass vale solo per questo processo).
#
#   giro.ps1 -Giro mattina   06:00: avvia LM Studio e carica il modello, ricerca TED (7 giorni) con salvataggio e
#                            valutazione rapida, poi un giro della coda delle schede
#   giro.ps1 -Giro sera      22:00: solo la coda delle schede (sera e notte i modelli Flash rispondono meglio)
#
# - Usa sempre il Python della .venv e percorsi ricavati dalla posizione dello script: funziona da qualunque cartella.
# - Log giornalieri in CodeMVP\logs\giro_<AAAAMMGG>_<mattina|sera>.log, cancellati dopo 30 giorni.
# - Una sola esecuzione per volta (file di blocco logs\giro.lock con il PID): se un giro è ancora in corso, esce subito.
# - Riepilogo dell'ultimo giro in logs\ultimo_giro_<mattina|sera>.json: lo legge il cruscotto.
# - Se LM Studio non parte, la ricerca va avanti e la valutazione rapida resta "da valutare".
param(
    [Parameter(Mandatory = $true)][ValidateSet('mattina', 'sera')][string]$Giro,
    [int]$GiorniLog = 30
)

$ErrorActionPreference = 'Continue'
$Radice = Split-Path -Parent $PSScriptRoot                # ...\CodeMVP
$Python = Join-Path $Radice '.venv\Scripts\python.exe'
$Logs = Join-Path $Radice 'logs'
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
$Log = Join-Path $Logs ("giro_{0}_{1}.log" -f (Get-Date -Format 'yyyyMMdd'), $Giro)
$Blocco = Join-Path $Logs 'giro.lock'
$Riepilogo = Join-Path $Logs ("ultimo_giro_{0}.json" -f $Giro)

function Scrivi([string]$testo) {
    ('{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $testo) | Out-File -FilePath $Log -Append -Encoding utf8
}

function Esegui([string]$nome, [string[]]$argomenti) {
    # comando Python con l'uscita nel log (UTF-8); restituisce il codice di uscita
    Scrivi "--- $nome"
    & $Python @argomenti 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath $Log -Append -Encoding utf8
    $codice = $LASTEXITCODE
    Scrivi "--- ${nome}: codice di uscita $codice"
    return $codice
}

function Leggi-Env([string]$chiave) {
    $file = Join-Path $Radice '.env'
    if (-not (Test-Path $file)) { return $null }
    foreach ($riga in Get-Content $file -Encoding utf8) {
        if ($riga -match "^\s*$chiave\s*=\s*(.*)$") { return $Matches[1].Trim() }
    }
    return $null
}

# ---- blocco: una sola esecuzione per volta
if (Test-Path $Blocco) {
    $pidVecchio = (Get-Content $Blocco -ErrorAction SilentlyContinue | Select-Object -First 1)
    $vivo = $false
    if ($pidVecchio -match '^\d+$') { $vivo = [bool](Get-Process -Id ([int]$pidVecchio) -ErrorAction SilentlyContinue) }
    $vecchio = ((Get-Date) - (Get-Item $Blocco).LastWriteTime).TotalHours -gt 6
    if ($vivo -and -not $vecchio) {
        Scrivi "Un giro è ancora in corso (PID $pidVecchio): esco."
        exit 0
    }
    Scrivi "File di blocco rimasto da un giro interrotto (PID $pidVecchio): lo sostituisco."
}
Set-Content -Path $Blocco -Value $PID -Encoding ascii

$inizio = Get-Date
$esiti = [ordered]@{}
try {
    Set-Location $Radice
    $env:PYTHONIOENCODING = 'utf-8'
    $env:PYTHONUNBUFFERED = '1'
    Scrivi "=== Giro $Giro (PID $PID) ==="
    if (-not (Test-Path $Python)) { throw "Python della .venv non trovato: $Python" }

    if ($Giro -eq 'mattina') {
        # LM Studio: server e modello. Se non parte, si va avanti lo stesso.
        $lms = (Get-Command lms -ErrorAction SilentlyContinue).Source
        if (-not $lms) { $lms = Join-Path $env:USERPROFILE '.lmstudio\bin\lms.exe' }
        $modello = Leggi-Env 'MODELLO_LOCALE'
        if (Test-Path $lms) {
            Scrivi "--- LM Studio: avvio del server e caricamento di $modello"
            & $lms server start 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath $Log -Append -Encoding utf8
            if ($modello) {
                & $lms load $modello --gpu max -y 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath $Log -Append -Encoding utf8
            }
            $esiti['lm_studio'] = $LASTEXITCODE
        } else {
            Scrivi "LM Studio (lms) non trovato: la valutazione rapida resterà 'da valutare'."
            $esiti['lm_studio'] = -1
        }
        $esiti['ricerca'] = Esegui 'Ricerca TED (7 giorni) con salvataggio e valutazione rapida' @('-m', 'gare.cerca', '--giorni', '7', '--salva', '--valuta')
    }
    $esiti['coda_schede'] = Esegui 'Coda delle schede' @('-m', 'gare.coda_schede')
}
catch {
    Scrivi "ERRORE: $($_.Exception.Message)"
    $esiti['errore'] = $_.Exception.Message
}
finally {
    $fine = Get-Date
    $errori = @($esiti.GetEnumerator() | Where-Object { $_.Key -ne 'lm_studio' -and "$($_.Value)" -ne '0' })
    $riassunto = [ordered]@{
        giro   = $Giro
        inizio = $inizio.ToString('s')
        fine   = $fine.ToString('s')
        esito  = $(if ($errori.Count -eq 0) { 'ok' } else { 'errori' })
        passi  = $esiti
        log    = $Log
    }
    ($riassunto | ConvertTo-Json -Depth 3) | Out-File -FilePath $Riepilogo -Encoding utf8
    Scrivi "=== Fine giro ${Giro}: $($riassunto.esito) in $([int]($fine - $inizio).TotalMinutes) minuti ==="
    Remove-Item $Blocco -ErrorAction SilentlyContinue
    # log più vecchi di 30 giorni
    Get-ChildItem $Logs -Filter 'giro_*.log' | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$GiorniLog) } |
        Remove-Item -ErrorAction SilentlyContinue
}
