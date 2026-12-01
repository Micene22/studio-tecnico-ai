# Crea le due attività dell'Utilità di pianificazione di Windows per il giro automatico (compito 7).
#
#   "GestionaleING – mattina"  ogni giorno alle 06:00  -> giro.ps1 -Giro mattina (LM Studio, ricerca, coda schede)
#   "GestionaleING – sera"     ogni giorno alle 22:00  -> giro.ps1 -Giro sera    (coda schede)
#
# Regole: solo quando l'utente è connesso (nessuna password salvata); se un orario è saltato (PC spento) parte appena
# possibile; nessuna riattivazione del PC dalla sospensione; nessun privilegio elevato; un'istanza alla volta.
# Da lanciare dall'utente (non serve "Esegui come amministratore"):
#   powershell -ExecutionPolicy Bypass -File installa_pianificazione.ps1
# Per le prove: -Prefisso "GestionaleING-PROVA" e poi disinstalla_pianificazione.ps1 con lo stesso prefisso.
param(
    [string]$Prefisso = 'GestionaleING',
    [string]$OraMattina = '06:00',
    [string]$OraSera = '22:00'
)

$ErrorActionPreference = 'Stop'
$Script = Join-Path $PSScriptRoot 'giro.ps1'
if (-not (Test-Path $Script)) { throw "giro.ps1 non trovato accanto a questo script: $Script" }
$Utente = "$env:USERDOMAIN\$env:USERNAME"

$principale = New-ScheduledTaskPrincipal -UserId $Utente -LogonType Interactive -RunLevel Limited
$impostazioni = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$impostazioni.WakeToRun = $false

foreach ($giro in @(@{ Nome = 'mattina'; Ora = $OraMattina }, @{ Nome = 'sera'; Ora = $OraSera })) {
    $nome = "$Prefisso – $($giro.Nome)"
    $azione = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory (Split-Path -Parent $PSScriptRoot) `
        -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Giro {1}' -f $Script, $giro.Nome)
    $orario = New-ScheduledTaskTrigger -Daily -At $giro.Ora
    Register-ScheduledTask -TaskName $nome -Action $azione -Trigger $orario -Principal $principale `
        -Settings $impostazioni -Description "Gestionale gare: giro automatico ($($giro.Nome))" -Force | Out-Null
    $info = Get-ScheduledTaskInfo -TaskName $nome
    Write-Output ("Installata: {0} · prossima esecuzione {1}" -f $nome, $info.NextRunTime)
}
Write-Output "Per toglierle: disinstalla_pianificazione.ps1 -Prefisso '$Prefisso'"
