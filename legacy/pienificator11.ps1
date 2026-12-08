#Requires -RunAsAdministrator
param([switch]$removeOneDrive, [switch]$noRestorePoint, [switch]$noExplorerRestart)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
Start-Transcript "$PSScriptRoot\pienificator11.log" -Append | Out-Null

$defHive = $false
function setReg($path, $name, $value, $type = 'DWord') {
    $paths = @($path)
    if ($defHive -and $path -like 'HKCU:\*') { $paths += $path -replace '^HKCU:', 'Registry::HKEY_USERS\pienDefault' }
    foreach ($p in $paths) {
        if (-not (Test-Path $p)) { New-Item $p -Force | Out-Null }
        if ($name -eq '(default)') { Set-Item $p -Value $value } else { New-ItemProperty $p -Name $name -Value $value -PropertyType $type -Force | Out-Null }
    }
}
function setMany($path, $values) { foreach ($k in $values.Keys) { setReg $path $k $values[$k] } }
function step($name) { Write-Host "`n=== $name" -ForegroundColor Cyan }

step 'restore point'
if (-not $noRestorePoint) {
    setReg 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore' SystemRestorePointCreationFrequency 0
    try {
        Enable-ComputerRestore -Drive "$env:SystemDrive\" -ErrorAction Stop
        Checkpoint-Computer -Description 'pienificator11' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop
    } catch { Write-Warning "restore point failed: $_" }
}

reg load HKU\pienDefault "$env:SystemDrive\Users\Default\NTUSER.DAT" | Out-Null
$defHive = $LASTEXITCODE -eq 0

step 'appx'
$keep = 'Microsoft\.WindowsStore|Microsoft\.StorePurchaseApp|Microsoft\.DesktopAppInstaller|Microsoft\.VCLibs|Microsoft\.UI\.Xaml|Microsoft\.NET\.Native|Microsoft\.WindowsAppRuntime|Microsoft\.Services\.Store|XboxIdentityProvider'
$junk = @(
    'Microsoft.Copilot', 'Microsoft.Windows.Ai.Copilot.Provider', 'Microsoft.Bing*', 'Microsoft.GetHelp', 'Microsoft.Getstarted',
    'Microsoft.MicrosoftOfficeHub', 'Microsoft.MicrosoftSolitaireCollection', 'Microsoft.People', 'Microsoft.PowerAutomateDesktop',
    'Microsoft.Todos', 'Microsoft.WindowsFeedbackHub', 'Microsoft.WindowsMaps', 'Microsoft.YourPhone', 'Microsoft.ZuneVideo',
    'Microsoft.549981C3F5F10', 'Microsoft.OutlookForWindows', 'Microsoft.windowscommunicationsapps', 'Microsoft.Windows.DevHome',
    'Microsoft.GamingApp', 'Microsoft.XboxGamingOverlay', 'Microsoft.XboxGameOverlay', 'Microsoft.XboxSpeechToTextOverlay',
    'Microsoft.Xbox.TCUI', 'Microsoft.MixedReality.Portal', 'Microsoft.SkypeApp', 'Microsoft.MicrosoftJournal', 'Microsoft.Edge.GameAssist',
    'MicrosoftCorporationII.QuickAssist', 'MicrosoftCorporationII.MicrosoftFamily', 'MicrosoftWindows.CrossDevice',
    'MicrosoftWindows.Client.WebExperience', 'Clipchamp.Clipchamp', 'MSTeams', 'MicrosoftTeams'
)
$prov = Get-AppxProvisionedPackage -Online
foreach ($j in $junk) {
    Get-AppxPackage -AllUsers $j | Where-Object Name -notmatch $keep | ForEach-Object {
        Write-Host "remove $($_.Name)"
        try { Remove-AppxPackage -Package $_.PackageFullName -AllUsers -ErrorAction Stop } catch { Write-Warning "$($_.Exception.Message)" }
    }
    $prov | Where-Object { $_.DisplayName -like $j -and $_.DisplayName -notmatch $keep } | ForEach-Object {
        Write-Host "deprovision $($_.DisplayName)"
        Remove-AppxProvisionedPackage -Online -AllUsers -PackageName $_.PackageName -ErrorAction SilentlyContinue | Out-Null
    }
}
Remove-Item 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\Orchestrator\UScheduler_Oobe\OutlookUpdate', 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\Orchestrator\UScheduler_Oobe\DevHomeUpdate' -Recurse -Force -ErrorAction SilentlyContinue

step 'copilot / recall / ai'
setReg 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot' TurnOffWindowsCopilot 1
setReg 'HKCU:\Software\Policies\Microsoft\Windows\WindowsCopilot' TurnOffWindowsCopilot 1
setMany 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsAI' @{ DisableAIDataAnalysis = 1; AllowRecallEnablement = 0; DisableClickToDo = 1 }
setMany 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Paint' @{ DisableCocreator = 1; DisableGenerativeFill = 1; DisableImageCreator = 1 }
setReg 'HKLM:\SOFTWARE\Policies\WindowsNotepad' DisableAIFeatures 1
$recall = Get-WindowsOptionalFeature -Online -FeatureName Recall -ErrorAction SilentlyContinue
if ($recall -and $recall.State -eq 'Enabled') { Disable-WindowsOptionalFeature -Online -FeatureName Recall -NoRestart | Out-Null }

step 'telemetry'
setMany 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DataCollection' @{ AllowTelemetry = 0; DoNotShowFeedbackNotifications = 1; LimitDiagnosticLogCollection = 1; DisableOneSettingsDownloads = 1; AllowDeviceNameInTelemetry = 0 }
setReg 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\AdvertisingInfo' DisabledByGroupPolicy 1
setMany 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\System' @{ EnableActivityFeed = 0; PublishUserActivities = 0; UploadUserActivities = 0 }
setReg 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\AppCompat' AITEnable 0
setReg 'HKLM:\SOFTWARE\Policies\Microsoft\SQMClient\Windows' CEIPEnable 0
setReg 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Error Reporting' Disabled 1
setReg 'HKCU:\Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo' Enabled 0
setReg 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Privacy' TailoredExperiencesWithDiagnosticDataEnabled 0
setMany 'HKCU:\Software\Microsoft\InputPersonalization' @{ RestrictImplicitTextCollection = 1; RestrictImplicitInkCollection = 1 }
setReg 'HKCU:\Software\Microsoft\Personalization\Settings' AcceptedPrivacyPolicy 0
setReg 'HKCU:\Software\Microsoft\Siuf\Rules' NumberOfSIUFInPeriod 0
foreach ($s in 'DiagTrack', 'dmwappushservice') {
    Stop-Service $s -Force -ErrorAction SilentlyContinue
    Set-Service $s -StartupType Disabled -ErrorAction SilentlyContinue
}
foreach ($t in @(
    '\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser',
    '\Microsoft\Windows\Application Experience\ProgramDataUpdater',
    '\Microsoft\Windows\Customer Experience Improvement Program\Consolidator',
    '\Microsoft\Windows\Customer Experience Improvement Program\UsbCeip',
    '\Microsoft\Windows\DiskDiagnostic\Microsoft-Windows-DiskDiagnosticDataCollector',
    '\Microsoft\Windows\Feedback\Siuf\DmClient',
    '\Microsoft\Windows\Feedback\Siuf\DmClientOnScenarioDownload',
    '\Microsoft\Windows\Windows Error Reporting\QueueReporting',
    '\Microsoft\Windows\Autochk\Proxy'
)) {
    $path = $t.Substring(0, $t.LastIndexOf('\') + 1)
    $name = $t.Substring($t.LastIndexOf('\') + 1)
    Disable-ScheduledTask -TaskPath $path -TaskName $name -ErrorAction SilentlyContinue | Out-Null
}

step 'ads / suggestions / spotlight'
$cdm = @{ ContentDeliveryAllowed = 0; FeatureManagementEnabled = 0; OemPreInstalledAppsEnabled = 0; PreInstalledAppsEnabled = 0; PreInstalledAppsEverEnabled = 0
    SilentInstalledAppsEnabled = 0; SoftLandingEnabled = 0; SystemPaneSuggestionsEnabled = 0; RotatingLockScreenEnabled = 0; RotatingLockScreenOverlayEnabled = 0
    SubscribedContentEnabled = 0 }
foreach ($id in 310093, 338387, 338388, 338389, 338393, 353694, 353696, 353698, 88000326) { $cdm["SubscribedContent-$($id)Enabled"] = 0 }
setMany 'HKCU:\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager' $cdm
setMany 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\CloudContent' @{ DisableWindowsConsumerFeatures = 1; DisableSoftLanding = 1; DisableCloudOptimizedContent = 1; DisableConsumerAccountStateContent = 1 }
setMany 'HKCU:\Software\Policies\Microsoft\Windows\CloudContent' @{ DisableSpotlightCollectionOnDesktop = 1; DisableWindowsSpotlightFeatures = 1; DisableTailoredExperiencesWithDiagnosticData = 1; DisableThirdPartySuggestions = 1 }
setReg 'HKCU:\Software\Microsoft\Windows\CurrentVersion\UserProfileEngagement' ScoobeSystemSettingEnabled 0
setReg 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Notifications\Settings\Windows.SystemToast.Suggested' Enabled 0
setReg 'HKLM:\SOFTWARE\Policies\Microsoft\Dsh' AllowNewsAndInterests 0
setReg 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Chat' ChatIcon 3

step 'search'
setMany 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Search' @{ AllowCortana = 0; DisableWebSearch = 1; ConnectedSearchUseWeb = 0; EnableDynamicContentInWSB = 0 }
setReg 'HKCU:\Software\Policies\Microsoft\Windows\Explorer' DisableSearchBoxSuggestions 1
setMany 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Search' @{ BingSearchEnabled = 0; SearchboxTaskbarMode = 1 }
setReg 'HKCU:\Software\Microsoft\Windows\CurrentVersion\SearchSettings' IsDynamicSearchBoxEnabled 0

step 'shell like 10'
setMany 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' @{ TaskbarAl = 0; TaskbarMn = 0; ShowCopilotButton = 0; Start_IrisRecommendations = 0
    Start_AccountNotifications = 0; ShowSyncProviderNotifications = 0; HideFileExt = 0; LaunchTo = 1 }
setReg 'HKCU:\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32' '(default)' ''

step 'edge'
setMany 'HKLM:\SOFTWARE\Policies\Microsoft\Edge' @{ HubsSidebarEnabled = 0; StartupBoostEnabled = 0; HideFirstRunExperience = 1; EdgeShoppingAssistantEnabled = 0
    PersonalizationReportingEnabled = 0; ShowMicrosoftRewards = 0; DiagnosticData = 0; ShowRecommendationsEnabled = 0 }

step 'windows update (store-safe)'
$wu = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'
Remove-ItemProperty $wu -Name DoNotConnectToWindowsUpdateInternetLocations, UpdateServiceUrlAlternate -ErrorAction SilentlyContinue
setReg $wu WUServer 'http://127.0.0.1:1' 'String'
setReg $wu WUStatusServer 'http://127.0.0.1:1' 'String'
setMany $wu @{ ExcludeWUDriversInQualityUpdate = 1; SetDisableUXWUAccess = 1 }
setMany "$wu\AU" @{ UseWUServer = 1; NoAutoUpdate = 1; NoAutoRebootWithLoggedOnUsers = 1 }
setReg 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DriverSearching' SearchOrderConfig 0
setReg 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization' DODownloadMode 0
Get-NetFirewallRule -Group 'Block WU' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Stop-Service UsoSvc -Force -ErrorAction SilentlyContinue
Set-Service UsoSvc -StartupType Disabled -ErrorAction SilentlyContinue
setReg 'HKLM:\SYSTEM\CurrentControlSet\Services\WaaSMedicSvc' Start 4

if ($removeOneDrive) {
    step 'onedrive'
    Get-Process OneDrive -ErrorAction SilentlyContinue | Stop-Process -Force
    $od = @("$env:SystemRoot\System32\OneDriveSetup.exe", "$env:SystemRoot\SysWOW64\OneDriveSetup.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($od) { Start-Process $od '/uninstall' -Wait } else { winget uninstall --id Microsoft.OneDrive -e --silent --accept-source-agreements }
    if ($defHive) { Remove-ItemProperty 'Registry::HKEY_USERS\pienDefault\Software\Microsoft\Windows\CurrentVersion\Run' -Name OneDriveSetup -ErrorAction SilentlyContinue }
}

if ($defHive) { [gc]::Collect(); Start-Sleep 1; reg unload HKU\pienDefault | Out-Null }
if (-not $noExplorerRestart) { Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue }
step 'done, reboot recommended'
Stop-Transcript | Out-Null
