-- What celes starts at sign-in and boot: Danny's choices of 2026-12-16.
-- The apps stay installed. Run entries are turned off the way Task Manager does it (a "disabled"
-- StartupApproved value), so an app that writes its Run value again on update stays off.
-- Delete a line and `yuki rebuild` to put it back as it was. Capture from before:
-- %USERPROFILE%\.yuki\pre-startup-2026-12-16\.

-- Game launchers (2026-12-16): open them by hand. Battle.net has no autostart on celes.
yuki.startup {
  disable = {
    "Steam",
    "EADM", -- EA app
    "RiotClient",
    "com.overwolf.curseforge",
  },
}

-- Citrix Workspace and Zoom VDI (2026-12-16): only when a remote session needs them.
yuki.startup {
  disable = {
    { "InstallHelper", from = "hklm32" },
    { "AnalyticsSrv", from = "hklm32" },
    { "ConnectionCenter", from = "hklm32" },
    { "Redirector", from = "hklm32" },
    { "CtxsDPS", from = "hklm32" },
  },
}
yuki.system {
  services = {
    CtxsDPS = "manual",
    CWAUpdaterService = "manual",
    ZoomCptServiceForVDIPluginMgmt = "manual",
  },
}

-- AMD extras (2026-12-16). Radeon Software's own tray (task \StartCN, `Radeonsoftware.exe
-- atlogon`) stays: the driver UI, Alt+R and tuning profiles need it. \StartDVR starts ReLive's
-- recording and overlay server (AMDRSServ).
yuki.startup {
  disable = {
    "AMDNoiseSuppression",
    { "StartAUEP", from = "hklm" }, -- AMD User Experience Program
  },
}
yuki.system {
  services = { AUEPLauncher = "disabled" },
  tasks = { ["\\StartDVR"] = "disabled" },
}

-- Small extras (2026-12-16). "Teams" points at the removed MSTeams; "deviceTRUST Client User"
-- has an empty command.
yuki.startup {
  disable = {
    "MicrosoftEdgeAutoLaunch_5F60DA7BCEEB13A141FAB5B1FBBDC1E2",
    "Teams",
    { "Adobe CCXProcess", from = "hklm32" },
    { "deviceTRUST Client User", from = "hklm" },
  },
}

-- Background services (2026-12-16): G Hub, NordVPN and PostgreSQL no longer start at boot.
-- G Hub starts its updater itself when opened, and its tray starts lghub_agent, so no tray at
-- sign-in means no agent. Only administrators may start NordVPN's and PostgreSQL's services:
-- from an elevated shell (`Start-Service nordvpn-service`) or services.msc when needed.
yuki.startup { disable = { "LGHUB" } }
yuki.system {
  services = {
    LGHUBUpdaterService = "manual",
    ["nordvpn-service"] = "manual",
    NordUpdaterService = "manual",
    ["postgresql-x64-17"] = "manual",
  },
}

-- Kept, untouched: NZXT CAM, WSL, Google Drive, Discord, Samsung Magician, Arke, SecurityHealth.
