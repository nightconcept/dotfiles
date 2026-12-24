-- Machine-wide settings: what WinUtil's winutil-config.json applied, now declared.
-- Yuki records each value it replaces; removing a line puts the old value back.
-- HKLM values, services, features and power are applied by one elevated yuki
-- (silent on celes, where UAC prompts are off).
local tweaks = require("yuki.tweaks")

yuki.system(tweaks.telemetry())              -- WPFTweaksTele
yuki.system(tweaks.activity_history())       -- WPFTweaksAH
yuki.system(tweaks.location())               -- WPFTweaksLoc
yuki.system(tweaks.services())               -- WPFTweaksServices
yuki.system(tweaks.hibernate_off())          -- WPFTweaksHiber
yuki.system(tweaks.storage_sense_off())      -- WPFTweaksStorage
yuki.system(tweaks.classic_context_menu())   -- WPFTweaksRightClickMenu (after an Explorer restart)
yuki.system(tweaks.game_dvr_off())           -- WPFTweaksDVR
yuki.system(tweaks.uac_prompts_off())        -- WPFTweaksDisableUAC; EnableLUA stays 1
yuki.system(tweaks.search_suggestions_off()) -- WPFFeatureDisableSearchSuggestions
yuki.system(tweaks.wsl())                    -- WPFFeaturewsl

-- Windows 11's newer defaults (not in WinUtil's list).
yuki.system(tweaks.copilot_off())
yuki.system(tweaks.recall_off())
yuki.system(tweaks.start_ads_off())
yuki.system(tweaks.bloat_apps())
-- Danny's call (2026-12-16): Phone Link and Teams go; the Xbox apps stay (Steam and Game Pass
-- games use Xbox Identity and Gaming Services).
yuki.system({
  appx_remove = {
    "Microsoft.YourPhone",          -- Phone Link
    "MicrosoftWindows.CrossDevice", -- Phone Link's cross-device service
    "MSTeams",                      -- Teams
  },
})

-- Dropped from WinUtil's list:
--   WPFTweaksOO    O&O ShutUp10++: replaced by the explicit tweaks above.
--   WPFTweaksWifi  Wi-Fi Sense: removed from Windows.
--   WPFTweaksHome  HomeGroup: removed from Windows.
