@echo off
reg delete "HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate" /f
reg delete "HKLM\SOFTWARE\Policies\Microsoft\Windows\DriverSearching" /v SearchOrderConfig /f
reg add "HKLM\SYSTEM\CurrentControlSet\Services\WaaSMedicSvc" /v Start /t REG_DWORD /d 3 /f
sc config wuauserv start= demand
sc config UsoSvc start= delayed-auto
for %%t in ("\Microsoft\Windows\WindowsUpdate\Scheduled Start" "\Microsoft\Windows\UpdateOrchestrator\Schedule Scan" "\Microsoft\Windows\UpdateOrchestrator\Schedule Scan Static Task" "\Microsoft\Windows\UpdateOrchestrator\Reboot_AC" "\Microsoft\Windows\UpdateOrchestrator\Reboot_Battery" "\Microsoft\Windows\UpdateOrchestrator\USO_UxBroker") do schtasks /change /tn %%t /enable
sc config DoSvc start= delayed-auto
powershell -NoProfile -Command "Get-NetFirewallRule -Group 'Block WU' | Remove-NetFirewallRule"
sc start UsoSvc
