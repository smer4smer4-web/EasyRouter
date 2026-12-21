param([string]$Router,[ValidateSet('plan','check','install','verify','compact','mini','mini-check','rollback')][string]$Action='install',[string]$Backup)
$ErrorActionPreference='Stop'
if(!$Router){$Router=Read-Host 'Введите локальный IPv4-адрес роутера из LuCI'}
$ip=[ipaddress]::Parse($Router)
if($ip.AddressFamily -ne 'InterNetwork' -or $ip.IPAddressToString -notmatch '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)'){throw 'Требуется частный IPv4-адрес роутера'}
$Router=$ip.IPAddressToString
$bytes=[Convert]::FromBase64String('PAYLOAD64')
$sha=[Security.Cryptography.SHA256]::Create()
try{$sum=[BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','')}finally{$sha.Dispose()}
if($sum -ne 'DIGEST'){throw 'Повреждён установщик'}
if($Action -eq 'rollback'){
 if($Backup -cnotmatch '\A/root/(?:er16-[a-zA-Z0-9_-]{8}|easy-(?:compact|mini)\.[a-zA-Z0-9]{6})/?\z'){throw 'Нужен путь из строки Backup'}
 $Action+=' '+$Backup.TrimEnd('/')
}
$remote='set -eu; umask 077; d=$(mktemp -d /tmp/easyssh.XXXXXX); cd $d; trap ''rm -f app.sh; cd /; rmdir $d'' EXIT; cat >app.sh; echo ''DIGEST  app.sh'' | sha256sum -c -; sh app.sh '+$Action
$psi=New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName=(Get-Command ssh.exe -CommandType Application).Source
$psi.WorkingDirectory=$PSScriptRoot
$psi.UseShellExecute=$false
$psi.RedirectStandardInput=$true
$psi.Arguments='-T -o ConnectTimeout=10 -o ServerAliveInterval=20 -o StrictHostKeyChecking=ask -o UserKnownHostsFile=./EasyRouter.known_hosts root@'+$Router+' "'+$remote+'"'
$proc=New-Object System.Diagnostics.Process
$proc.StartInfo=$psi
try{
 [void]$proc.Start()
 try{$proc.StandardInput.BaseStream.Write($bytes,0,$bytes.Length)}finally{$proc.StandardInput.BaseStream.Close()}
 $proc.WaitForExit()
 if($proc.ExitCode -ne 0){throw 'Операция остановлена. Проверьте вывод SSH выше.'}
 if($Action -notlike 'rollback*' -and $Action -notin @('plan','check','mini-check')){Write-Host "Панель http://$Router/easy/"}
}finally{$proc.Dispose()}
