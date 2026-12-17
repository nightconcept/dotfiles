##################################################
# Configure permissions for the rest of the script
##################################################

# Set PowerShell execution policy to RemoteSigned for the current user
$ExecutionPolicy = Get-ExecutionPolicy -Scope CurrentUser
if ($ExecutionPolicy -eq "RemoteSigned") {
    Write-Verbose "Execution policy is already set to RemoteSigned for the current user, skipping..." -Verbose
}
else {
    Write-Verbose "Setting execution policy to RemoteSigned for the current user..." -Verbose
    Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
}
###############################################
# Install prerequisites with winget (idempotent)
###############################################
# PowerShell 7 is usually missing on a fresh Windows install.
if (-not (Get-Command -Name 'pwsh' -ErrorAction SilentlyContinue)) {
    Write-Verbose "Installing PowerShell 7..." -Verbose
    winget install --id Microsoft.PowerShell --source winget --accept-package-agreements --accept-source-agreements
}
# Git is needed to fetch this repo (yuki.lua lives in it).
if (-not (Get-Command -Name 'git' -ErrorAction SilentlyContinue)) {
    Write-Verbose "Installing Git..." -Verbose
    winget install --id Git.Git --source winget --accept-package-agreements --accept-source-agreements
}
# yuki needs the Visual C++ 2015-2022 runtime (vcruntime140.dll). Install it before yuki.
Write-Verbose "Installing Visual C++ Redistributable (vcruntime140)..." -Verbose
winget install --id Microsoft.VCRedist.2015+.x64 --source winget --accept-package-agreements --accept-source-agreements

# Pick up PATH changes from the installers in this session.
$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')

#################################
# Fetch the dotfiles repo with git
#################################
$dotfilesDir = Join-Path $HOME 'git\dotfiles'
if (Test-Path (Join-Path $dotfilesDir '.git')) {
    Write-Verbose "Updating $dotfilesDir..." -Verbose
    git -C $dotfilesDir pull --ff-only
}
else {
    New-Item -ItemType Directory -Path (Split-Path $dotfilesDir) -Force | Out-Null
    Write-Verbose "Cloning dotfiles to $dotfilesDir..." -Verbose
    git clone https://forge.solivan.dev/nightconcept/dotfiles $dotfilesDir
}

###############
# Install Scoop
###############
if ([bool](Get-Command -Name 'scoop' -ErrorAction SilentlyContinue)) {
    Write-Verbose "Scoop is already installed, skip installation." -Verbose
}
else {
    Write-Verbose "Installing Scoop..." -Verbose
    Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser; Invoke-RestMethod -Uri https://get.scoop.sh | Invoke-Expression
}

#################################
# Install Yuki, a pinned release
#################################
# Yuki's install-yuki.ps1, taken from the same tag, puts the release's yuki.exe in ~/.local/bin
# and adds that to the user PATH. Bump $YukiVersion when the config needs a newer Yuki.
$YukiVersion = '0.3.1'
$yukiBin = Join-Path $HOME '.local\bin'
$yukiExe = Join-Path $yukiBin 'yuki.exe'
# Builds before 0.3.1 have no --version: they fail here and get replaced.
$installedYuki = if (Test-Path $yukiExe) { (& $yukiExe --version 2>$null) -join '' } else { '' }
if ($installedYuki -eq "yuki $YukiVersion") {
    Write-Verbose "Yuki $YukiVersion is already installed, skipping..." -Verbose
}
else {
    Write-Verbose "Installing Yuki v$YukiVersion..." -Verbose
    $installYuki = Invoke-RestMethod -Uri "https://forge.solivan.dev/nightconcept/yuki/raw/tag/v$YukiVersion/scripts/install-yuki.ps1"
    & ([scriptblock]::Create($installYuki)) -Version "v$YukiVersion" -InstallDir $yukiBin
    $installedYuki = (& $yukiExe --version 2>$null) -join ''
    if ($installedYuki -ne "yuki $YukiVersion") { throw "Installing Yuki $YukiVersion failed (found '$installedYuki')." }
}
if ($env:Path -notlike "*$yukiBin*") {
    $env:Path = "$env:Path;$yukiBin"
}

##############################################
# Build the desktop: packages, config, tweaks
##############################################
# Run yuki from the cloned repo's windows/ directory. One elevated child applies machine
# settings: one UAC prompt here, none on later runs (tweaks.uac_prompts_off).
$yukiDir = Join-Path $dotfilesDir 'windows'
if (Test-Path (Join-Path $yukiDir 'yuki.lua')) {
    Push-Location $yukiDir
    yuki rebuild
    Pop-Location
} else {
    Write-Warning "Could not find yuki.lua in $yukiDir. Please run yuki rebuild manually."
}

#######
# Interactive section where the user is expected to interact or things won't work right
# Manually edited scripts
#######

# install contexts (interactive) - SKIPPED: the .reg files were not found and may have been removed
#Invoke-Item "$HOME/scoop/apps/vscode/current/install-context.reg" -Confirm
#Invoke-Item "$HOME/scoop/apps/vscode/current/install-associations.reg" -Confirm
#Invoke-Item "$HOME/scoop/apps/7zip/current/install-context.reg" -Confirm

#########################
# Install non-Scoop tools
#########################

##################################
# Install Powershell configuration
##################################

# Powershell config
# reference: https://github.com/ChrisTitusTech/powershell-profile
#If the file does not exist, create it.
if (!(Test-Path -Path $PROFILE -PathType Leaf)) {
    try {
        # Detect Version of Powershell & Create Profile directories if they do not exist.
        if ($PSVersionTable.PSEdition -eq "Core" ) { 
            if (!(Test-Path -Path ($env:userprofile + "\Documents\Powershell"))) {
                New-Item -Path ($env:userprofile + "\Documents\Powershell") -ItemType "directory"
            }
        }
        elseif ($PSVersionTable.PSEdition -eq "Desktop") {
            if (!(Test-Path -Path ($env:userprofile + "\Documents\WindowsPowerShell"))) {
                New-Item -Path ($env:userprofile + "\Documents\WindowsPowerShell") -ItemType "directory"
            }
        }

        Copy-Item -Path (Join-Path $dotfilesDir 'windows\powershell\Microsoft.PowerShell_profile.ps1') -Destination $PROFILE -Force
        Write-Host "The profile @ [$PROFILE] has been created."
        write-host "if you want to add any persistent components, please do so at
        [$HOME\Documents\PowerShell\Profile.ps1] as there is an updater in the installed profile 
        which uses the hash to update the profile and will lead to loss of changes"
    }
    catch {
        throw $_.Exception.Message
    }
}
# If the file already exists, show the message and do nothing.
 else {
		 Get-Item -Path $PROFILE | Move-Item -Destination oldprofile.ps1 -Force
		 Copy-Item -Path (Join-Path $dotfilesDir 'windows\powershell\Microsoft.PowerShell_profile.ps1') -Destination $PROFILE -Force
		 Write-Host "The profile @ [$PROFILE] has been created and old profile removed."
         write-host "Please back up any persistent components of your old profile to [$HOME\Documents\PowerShell\Profile.ps1]
         as there is an updater in the installed profile which uses the hash to update the profile 
         and will lead to loss of changes"
 }
& $profile

# Terminal Icons Install
Install-Module -Name Terminal-Icons -Repository PSGallery -Force

# Copy Config (TODO: UNTESTED)
$username = $env:Danny
$targetPath = "C:\Users\$username"
$githubRepoUrl = "https://github.com/nightconcept/dotfiles"
$sourceFolderInRepo = ".config"
$zipFileName = "dotfiles.zip"
$extractedFolderName = "dotfiles-main" # The name of the extracted root folder

# Construct the URL to download the repository as a ZIP file
$zipUrl = "$githubRepoUrl/archive/refs/heads/main.zip"

# Define the full path to the downloaded ZIP file
$zipFilePath = Join-Path -Path $env:TEMP -ChildPath $zipFileName

# Define the full path to the extracted source folder
$extractedSourcePath = Join-Path -Path $env:TEMP -ChildPath "$extractedFolderName/$sourceFolderInRepo"

# Define the full path to the target .config folder
$targetConfigPath = Join-Path -Path $targetPath -ChildPath ".config"

# Create the target .config directory if it doesn't exist
if (-not (Test-Path -Path $targetConfigPath -PathType Container)) {
    try {
        Write-Host "Creating target directory: '$targetConfigPath'"
        New-Item -Path $targetConfigPath -ItemType Directory -Force | Out-Null
    }
    catch {
        Write-Error "Error creating target directory: $($_.Exception.Message)"
        exit
    }
}

# Download the GitHub repository as a ZIP file
try {
    Write-Host "Downloading repository ZIP file from '$zipUrl' to '$zipFilePath'"
    Invoke-WebRequest -Uri $zipUrl -OutFile $zipFilePath
}
catch {
    Write-Error "Error downloading ZIP file: $($_.Exception.Message)"
    exit
}

# Extract the ZIP file
try {
    Write-Host "Extracting ZIP file to '$env:TEMP'"
    Expand-Archive -Path $zipFilePath -DestinationPath $env:TEMP -Force
}
catch {
    Write-Error "Error extracting ZIP file: $($_.Exception.Message)"
    exit
}

# Copy the desired folder from the extracted location to the target
if (Test-Path -Path $extractedSourcePath -PathType Container) {
    try {
        Write-Host "Copying contents from '$extractedSourcePath' to '$targetConfigPath'"
        Get-ChildItem -Path $extractedSourcePath -Recurse | Copy-Item -Destination $targetConfigPath -Force
        Write-Host "Successfully copied contents of '$sourceFolderInRepo' to '$targetConfigPath'"
    }
    catch {
        Write-Error "Error copying files: $($_.Exception.Message)"
    }
}
else {
    Write-Warning "The folder '$sourceFolderInRepo' was not found in the extracted ZIP file."
}

# Clean up the downloaded ZIP file and extracted folder
try {
    Remove-Item -Path $zipFilePath -Force
    Remove-Item -Path (Join-Path -Path $env:TEMP -ChildPath $extractedFolderName) -Recurse -Force
    Write-Host "Cleaned up temporary files."
}
catch {
    Write-Warning "Error during cleanup: $($_.Exception.Message)"
}

##############
# Done
##############
# Tweaks, packages and the desktop are declared in windows/yuki.lua (WinUtil is no longer used).
Write-Host "Done. After changing windows/yuki, run ``yuki rebuild`` from the dotfiles windows folder."