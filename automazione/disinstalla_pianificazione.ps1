# Toglie le attività create da installa_pianificazione.ps1 (stesso prefisso). Non tocca altre attività.
#   powershell -ExecutionPolicy Bypass -File disinstalla_pianificazione.ps1 [-Prefisso GestionaleING]
param([string]$Prefisso = 'GestionaleING')

foreach ($giro in @('mattina', 'sera')) {
    $nome = "$Prefisso – $giro"
    if (Get-ScheduledTask -TaskName $nome -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $nome -Confirm:$false
        Write-Output "Tolta: $nome"
    } else {
        Write-Output "Non presente: $nome"
    }
}
