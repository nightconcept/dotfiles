# Windows desktop (celes)

How celes' desktop is declared with Yuki, what is applied, and how to undo it. The plan and
its phases are Yuki's `project/proposals/windows-desktop.md`.

## Fresh machine

1. In Windows PowerShell, run `windows/install-windows.ps1` (from a copy of this repo, or
   fetched raw). It installs PowerShell 7, Git and the VC++ runtime with winget, clones this repo
   to `~/git/dotfiles`, and installs Scoop.
2. It then installs the Yuki release pinned in the script (`$YukiVersion`, now 0.3.2): Yuki's
   `scripts/install-yuki.ps1` from that tag downloads the release zip and puts `yuki.exe` in
   `~/.local/bin` (added to the user PATH). It skips the install when `yuki --version` reports
   that version or a newer one; it installs over an older Yuki, or one whose version it can't
   read (builds before 0.3.1 have no `--version`; a pre-release such as 0.3.2-rc.1 counts as
   unreadable). After installing over a from-source build
   (`cargo install --root ~/.local`), it drops yuki-cli's records from `~/.local/.crates.toml`
   and `.crates2.json`, so `cargo uninstall yuki-cli` can't delete the release's `yuki.exe`.
   When it skips, it still drops yuki-cli records whose version differs from what `yuki.exe`
   reports; a record of the same version stays, since it may be the `yuki.exe` in place.
3. It runs `yuki rebuild` in `windows/`: packages, config files, the desktop and the machine
   settings. The elevated part asks for one UAC prompt on a fresh machine (prompts are still on
   then); later rebuilds are silent.
4. It finishes with the PowerShell profile and Terminal-Icons.
5. Manual, only to build Rust code (Yuki from source and other crates): Scoop's `rustup` needs the
   MSVC linker, which nothing installs. In an elevated shell run

   ```powershell
   winget install --id Microsoft.VisualStudio.2022.BuildTools -e --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
   ```

   It is not in `packages/winget.lua`: Yuki's winget packages take an id only, with no
   `--override` for the VCTools workload, and a bare install has no compiler.

To move to a newer Yuki, cut a Yuki release and change `$YukiVersion` in the script with the
config change that needs it.

## Files

- `windows/yuki/system.lua`: machine settings from `yuki.tweaks` (what WinUtil applied).
- `windows/yuki/packages/winget.lua`: winget apps.
- `windows/yuki/desktop.lua`: the Arke fort package, `yuki.shell { file_manager = "arke" }`,
  `yuki.startup` (Arke in the background at sign-in) and `yuki.taskbar` (the taskbar pins).
- `windows/yuki/startup.lua`: what celes doesn't start at sign-in or boot (`yuki.startup {
  disable }`, services, `\StartDVR`), Danny's 2026-12-16 choices. See Startup below.
- `windows/bench/celes-<date>-<label>.toml`: `yuki bench` results, one per phase. Run
  `yuki bench --label <phase>` from `windows/` and commit the file with the change.

## Applied on celes (2026-12-15)

Phases 0–2. Yuki recorded each value's prior state in `%USERPROFILE%\.yuki\state.toml`
(`[[registry]]`); all seven were absent before.

| Value | Data |
|---|---|
| `HKCU\Software\Classes\Folder\shell\open\command` (default), `DelegateExecute` | `"…\.yuki\apps\arke\current\arke.exe" "%1"`, empty (Arke's class since 2026-12-16, below) |
| `HKCU\Software\Classes\Folder\shell\explore\command` (default), `DelegateExecute` | same |
| `HKCU\Software\Classes\CLSID\{52205fd8-5dfb-447d-801a-d0b52f2e83e1}\shell\opennewwindow\command` (default), `DelegateExecute` | `"…\arke.exe" --home`, empty |
| `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` `Arke` | `"…\arke.exe" --background` |

Arke 0.13.2 is installed at `%USERPROFILE%\.yuki\apps\arke` (portable exe, SHA-256 checked
against the release's `.sha256`), with a Yuki Apps Start menu shortcut.

Not applied: no restore point, nothing elevated, no HKLM values, WinUtil untouched.

## Undo

- **Back to File Explorer:** delete the `yuki.shell` block (and the `yuki.startup` line) in
  `desktop.lua`, then `yuki rebuild`. Yuki restores each value (all were absent) and deletes
  the keys it created. `yuki diff` previews it.
- **Without Yuki:** `%USERPROFILE%\.yuki\pre-desktop-2026-12-15\` holds `reg export`s of
  `HKCU\Software\Classes\Folder` and the `Run` key from before, the old `state.toml` and the
  previous `yuki.exe`. Delete `HKCU\Software\Classes\Folder\shell`,
  `HKCU\Software\Classes\CLSID\{52205fd8-5dfb-447d-801a-d0b52f2e83e1}` and the `Run\Arke` value.
- **Folders won't open at all:** `arke --restore-explorer` does not apply (Arke didn't register
  these; Yuki did). Use the step above, from Task Manager › Run new task › `regedit`.

## Known issues

- Arke's automatic updates (`update_auto`, on) replace the exe inside the Yuki install. Turn
  them off in Arke (Settings › About and updates) and update through Snowfort.
- The taskbar's File Explorer icon bypasses the handler, so `yuki.taskbar` pins Arke and not
  File Explorer.
- Arke's taskbar ID (`Koimsurai.Arke.<hash>`, the hash from the exe's path) is declared as the
  arke package's `app_id` in `desktop.lua`, and Yuki writes it into the Yuki Apps shortcut, so
  the pin and Arke's windows share one button. If Arke changes the ID (a new path, a new
  scheme), they split again: read `taskbar_pins_id` in `%APPDATA%\Arke\settings.json`, update
  `app_id` and bump the pin's `generation`.
- Win+E: this build (26300) sends Win+E straight to File Explorer, skipping the registered
  handler. Only Arke's keyboard hook catches it, and Arke runs it only with "Open folders in
  Arke" and "Win+E opens Arke" both on (`open_folders_in_arke`, `win_e_opens_arke`). Arke
  rewrites its settings file, so Yuki doesn't own it: `open_folders_in_arke` was set to true
  once by hand on 2026-12-16 (Arke quit with `arke --quit`, the file edited, Arke started
  again; the file before is in `.yuki\pre-taskbar-2026-12-16\arke-settings.before-win-e.json`).
  `arke.log` then says "Win+E hook: on". On a new machine, turn it on in Arke's settings.
- `yuki bench` reads sign-in time from the Diagnostics-Performance log, which needs
  administrator rights: run `yuki bench --elevated` (it reads the log through Yuki's elevated
  child) or run it from an elevated shell. Unelevated runs record it as unavailable, as every
  phase file up to phase 4 does.
- The phase bench files (baseline to phase 4) were all taken without a reboot between phases:
  services set to disabled or manual kept running, so they understate the change. Only a
  bench after a restart shows the full effect, and the sign-in time is always the last boot's that
  Windows logged: event 100 is not written on every boot. On celes the latest is from
  2025-11-30 (`boot_at` in `celes-2026-12-16-review-fix.toml`), so that sign-in time predates
  all of this work. Check `boot_at` before comparing.

## Phase 3: system settings (2026-12-16)

`windows/yuki/system.lua` replaces WinUtil (`winutils/winutil-config.json` is deleted and
`install-windows.ps1` no longer runs WinUtil). Each WinUtil tweak is one `yuki.tweaks` call; the
file says which. Dropped: O&O ShutUp10++ (the explicit tweaks replace it), Wi-Fi Sense and
HomeGroup (gone from Windows). `windows/yuki/packages/winget.lua` declares WinUtil's install
list that is on celes (Firefox, VirtualBox, Steam, Ubisoft Connect); the winget backend is on.

Applied with restore point #199 "Before Yuki phase 3" taken first. What changed (everything
else was already set and was adopted):

- Services to disabled: DiagTrack (was automatic), WerSvc, lfsvc, SharedAccess, CscService
  (manual). To manual: StorSvc, MapsBroker (automatic, delayed). They keep running until the
  next boot. If WSL or Hyper-V networking misbehaves after a boot, re-enable SharedAccess first.
- Hibernation off (`powercfg /hibernate off`; it was on).
- HKLM: telemetry, activity history, location (`Deny`), Maps updates, Defender sample
  submission off, Game DVR policy, hibernate flyout, Bing suggestions policy.
- HKCU: privacy and input values, Storage Sense off, Game DVR off.
- `EnableLUA` stays 1 (declared since the review fixes, so drift to 0 is fixed); UAC prompts
  were already off and are now declared.
- WSL and VirtualMachinePlatform were already on: no restart needed.

`yuki system restore` was tested on celes (everything went back), then `yuki rebuild` applied
it again. After that round trip `HibernateEnabled` (absent before) is recorded as 1 before the
Yuki write, since `powercfg /hibernate on` writes it.

### Undo

- One tweak: delete its line in `system.lua`, `yuki rebuild`. Yuki writes back the recorded
  value; Store apps are not reinstalled.
- Everything: `yuki system restore` (HKCU and HKLM values, services, power, features), then
  remove the lines so the next rebuild doesn't re-apply them. It writes back the value each item
  had before Yuki's first write. On celes that is mostly **WinUtil's** state, not Windows': most
  tweaks were already set by WinUtil and were adopted, so their recorded prior is the tweak
  value itself and restore changes nothing for them. Only the items Yuki changed (the services
  above, hibernation, `DisableWindowsConsumerFeatures`, the Copilot and Recall policies and the
  other new writes) go back. Store apps are never reinstalled.
- Back to Windows' own values: `yuki system restore --windows-defaults` (run it in `windows/`;
  it reads the tweaks). Where a tweak gives Windows' value (policies absent, UAC prompting again,
  `ConsentPromptBehaviorAdmin=5`, Start suggestions on, Game DVR on, DiagTrack automatic,
  hibernation on and so on) that is written instead. Values that depend on choices made during
  Windows setup (telemetry level, location, advertising ID, inking) and StorSvc have none: they
  get the recorded prior. Preview with `--dry-run`.
- Without Yuki: System Restore point #199.
- `yuki system status` lists each managed item, its prior value, and whether it still holds.

## Phase 4: Windows 11 defaults and removals (2026-12-16)

- `system.lua` adds `copilot_off`, `recall_off`, `start_ads_off` and `bloat_apps`. New writes:
  the Copilot and Recall (WindowsAI) machine policies, `DisableWindowsConsumerFeatures` (was 0),
  `ShowCopilotButton=0`. The other Start values were already off. Every app in `bloat_apps`
  (Clipchamp, Bing News and Weather, Copilot and the like) was already gone: they are now kept
  absent. Kept: Phone Link, Cross Device, the Xbox apps, and Teams (`MSTeams`, installed).
- `packages/winget.lua` keeps `Microsoft.OneDrive` absent (it was not installed: no exe, no
  folder, no account, so no local-only files to check), and Scoop's `flow-launcher` and `arke`.
  Yuki uninstalled Flow Launcher 2.1.4 and Scoop's Arke 0.12.1; Scoop's `pre_uninstall` ran
  `arke --uninstall --keep-settings`, which left Yuki's handler values alone (no drift) and
  `%APPDATA%\Arke` in place. Yuki's Arke 0.13.2 now runs and opens folders.
- winget has `upgrade = false`: `winget upgrade --all` covers every app on the machine.

Undo: delete a tweak line and `yuki rebuild` (Store apps are not reinstalled); delete a name
from `remove` to stop keeping it absent (Yuki never reinstalls it). `scoop install
extras/flow-launcher` brings Flow Launcher back. Registry exports from just before:
`%USERPROFILE%\.yuki\pre-desktop-2026-12-15\{folder,run}-before-phase4.reg`.

## Review fixes (2026-12-16)

- `install-windows.ps1` installs the pinned Yuki release and runs `yuki rebuild` (see Fresh
  machine); it used to install the v0.3.0 release, which can't load this config, and ran a bare
  `yuki`.
- Yuki's elevated child refuses a plan file whose SHA-256 isn't the one on its command line,
  refuses protected HKLM keys (Image File Execution Options, Run keys, Winlogon `Shell` and
  `Userinit`, `AppInit_DLLs`, `SOFTWARE\Classes`, LSA, anything under `Services` but a Win32
  service's `Start`), and its result is checked before it reaches `state.toml`.
- `packages/winget.lua` adds the rest of WinUtil's install list: EA app
  (`ElectronicArts.EADesktop`) and Samsung Magician (`XPDDT99J9GKB5C`, from the Microsoft Store
  source; WinUtil's `Samsung.SamsungMagician` is no longer in winget's).
- Declared what was installed but not declared, so nothing removes it: Scoop `helix` and
  `reasonix`, npm `@openrig/cli` and `mcp-chrome-bridge`. Erlang was already declared. Later on 2026-12-16 Danny dropped
  helix and reasonix, and Phone Link and Teams; the Xbox apps stay.
- `EnableLUA = 1` is declared (`tweaks.uac_prompts_off`).

## Taskbar pins (2026-12-16)

`yuki.taskbar` in `desktop.lua` declares the pins, left to right: Firefox (`308046B0AF4A39CB`),
then Arke (`%APPDATA%\...\Yuki Apps\Arke.lnk`). These were the pins before. The old Arke pin
pointed at Scoop's Arke, which had been uninstalled, and showed a blank icon. It was unpinned by
hand before the first apply, and Arke is now pinned through Yuki's shortcut.

How it works (Yuki PRD §5.7.5): Yuki writes `%USERPROFILE%\.yuki\taskbar\LayoutModification.xml`
(`PinListPlacement="Replace"`, `PinGeneration="1"` on each pin). The elevated yuki sets
`HKCU\Software\Policies\Microsoft\Windows\Explorer` `StartLayoutFile` (the XML) and
`LockedStartLayout = 1` (both were absent). The rebuild then restarts the Explorer that owns the
taskbar. No sign-out is needed. Pins can still be added, removed and moved by hand, and a pin
removed by hand stays removed. This was tested on celes by unpinning a policy pin and restarting
Explorer. Windows applies the layout again only when the XML changes.

Undo:

- **With Yuki:** delete the `yuki.taskbar` block and `yuki rebuild` (or `yuki system restore`).
  Yuki removes the two policy values, puts back the `Taskband` values and pinned shortcuts it
  recorded before the first layout (`.yuki\taskbar\prior`, `[taskbar]` in `state.toml`), and
  restarts Explorer.
- **Without Yuki:** `%USERPROFILE%\.yuki\pre-taskbar-2026-12-16\` holds `Taskband.reg`, the
  `TaskBar` and `ImplicitAppShortcuts` folders, the previous `yuki.exe`, and before and after
  screenshots. Delete the two policy values, and Windows' `LayoutXMLLastModified`,
  `EnterprisePinData` and `EnterprisePinDataVersion` under `Taskband`. End Explorer by its PID, run
  `reg import Taskband.reg`, and copy the folders back into
  `%APPDATA%\Microsoft\Internet Explorer\Quick Launch\User Pinned`. If Windows doesn't
  restart Explorer, start `explorer.exe`.

`yuki diff` now also lists the Scoop packages `cleanup = "zap"` would remove.

### Review fixes (2026-12-16)

- Explorer restarts only when the layout or the policy changed and the policy now names the
  layout (a declined UAC prompt leaves Explorer alone). It is asked to exit like "Exit
  Explorer" (never `taskkill /F`), and started again only if Windows doesn't. On celes
  `SeparateProcess` is 0, so folder windows live in the taskbar's Explorer: with one open, or
  with no taskbar (SSH), Yuki doesn't restart and says the pins apply at the next Explorer
  restart or sign-in.
- The record of the taskbar before Yuki is saved to `state.toml` as soon as it is taken.
  Undo puts it back while Explorer is down and keeps the record until that worked; with a
  folder window open it waits for the next rebuild. Pins made by hand while the layout is on
  are not in the record and go on undo.
- The Arke pin is generation 2, so Windows pins the shortcut again now that it carries Arke's
  ID. The first rebuild with it (2026-12-16) left Explorer alone, a File Explorer window being
  open.
- `yuki.shell { file_manager = "arke" }` now writes Arke's COM mode, the values Arke writes
  itself with "Open folders in Arke" on: `HKCU\Software\Classes\CLSID\{8F3B6C21-4E7A-4D2B-9C5E-A1D04F7E3340}\LocalServer32`
  = `"…\arke.exe"`, and `DelegateExecute` = that class on the `open` and `explore` verbs. So
  turning that Arke setting on (for Win+E) causes no drift. Arke keeps its own backup in
  `%APPDATA%\Arke\folder-handler-backup.json`; to go back to File Explorer, turn the setting off
  in Arke as well as deleting the `yuki.shell` line, or Arke registers itself again at its next
  start.

## Startup (2026-12-16)

`windows/yuki/startup.lua` stops what Danny doesn't need at sign-in and boot. The apps stay
installed. Run entries are disabled as Task Manager does it: Yuki writes `03` and 11 zero bytes
(`REG_BINARY`) to `Explorer\StartupApproved\Run` (HKCU), or to `Run` or `Run32` in HKLM through
the elevated yuki (`yuki.startup { disable }`, Yuki b0094da). The Run values stay, so an app
that writes its value again on update stays off. Every value was absent before, which Windows
reads as enabled.

- HKCU Run off: Steam, EADM, RiotClient, com.overwolf.curseforge, AMDNoiseSuppression,
  MicrosoftEdgeAutoLaunch_5F60…, Teams (points at the removed MSTeams), LGHUB.
- HKLM Run off: StartAUEP, deviceTRUST Client User (empty command). HKLM WOW6432Node Run off:
  InstallHelper, AnalyticsSrv, ConnectionCenter, Redirector, CtxsDPS, Adobe CCXProcess.
- Services to manual (were automatic): CtxsDPS, CWAUpdaterService,
  ZoomCptServiceForVDIPluginMgmt, LGHUBUpdaterService, nordvpn-service, NordUpdaterService.
  AUEPLauncher to disabled (was automatic, delayed).
- Task `\StartDVR` (ReLive's AMDRSServ) disabled. `\StartCN` stays: it runs
  `Radeonsoftware.exe atlogon`, the Radeon tray that the driver UI, Alt+R and tuning profiles need.
- Battle.net has no autostart (no Run value, task or setting); it had been opened by hand.
- PostgreSQL 17 uninstalled (2026-12-16, unused). Its data folder is kept in
  `D:\archive\postgresql17-data-2026-12-16`.
- Kept: NZXT CAM, WSL, Google Drive, Discord, Samsung Magician, Arke, SecurityHealth.

Nothing was stopped: it all applies at the next sign-in or boot. Only administrators may start
NordVPN's services: start them from an elevated shell
(`Start-Service nordvpn-service`) or services.msc when needed. Any user may start
LGHUBUpdaterService, so G Hub starts it itself. `bench/celes-2026-12-16-startup.toml` was taken
before a reboot (its sign-in time is from 2025-11-30): only a bench after a reboot shows the gain.

Undo: delete a line (or the `require("yuki.startup")`) and `yuki rebuild`; `yuki system restore`
also puts back the HKLM values, services and the task. Without Yuki,
`%USERPROFILE%\.yuki\pre-startup-2026-12-16\` holds `reg export`s of the Run and StartupApproved
keys and of each service key, the two tasks' XML, `services.csv`, the old `state.toml` and the
previous `yuki.exe`: delete the StartupApproved values listed above, run
`sc config <name> start= auto` (AUEPLauncher: `delayed-auto`) and
`schtasks /change /tn \StartDVR /enable`.

## T3 Code (2026-12-23)

Celes runs a T3 Code server so other devices can pair with it and drive its agents (Claude Code,
Codex, Pi). Docs: https://github.com/pingdotgg/t3code/tree/main/docs/user.

- **Install:** `t3` is in `yuki/packages/npm.lua`. The npm package downloads T3's own
  executable to `~/.t3/runtime/versions/<version>/`. Update with `t3 update`.
- **Service:** `t3 up --lan --no-connect --yes` installed the Task Scheduler task
  `t3code-CELES-Danny`. It runs windowless while Danny is signed in, restarts itself, and listens on
  port 3773 (`http://192.168.1.135:3773`). T3 Connect, T3's cloud relay, is off.
- **Settings:** `~/.t3/service.env` holds `T3CODE_LAN=true` and `T3CODE_TELEMETRY_ENABLED=false`.
  Run `t3 service restart` after editing it.
- **Desktop app:** `t3code` from Scoop's extras bucket (`yuki/packages/scoop.lua`). Its manifest
  moves `~/.t3` into `~/scoop/persist/t3code/user` and leaves a junction at `~/.t3`. It does the
  same with `%APPDATA%\t3code`, moving it to `persist\app`. Its `post_install` deletes `~/.t3`
  with `Remove-Item -Recurse` after copying it. On 2026-12-23 that ran while the server held files
  open, so the delete stopped part way, `service.env` was lost from `~/.t3` and no junction was made.
  It was repaired by hand: stop the task, robocopy the remnant over the persist copy, remove it and
  make the junction. Because `post_install` runs again on update, the package is **held**
  (`scoop hold t3code`). To update it:
  1. Stop the service: `schtasks /End /TN t3code-CELES-Danny`.
  2. Run `scoop unhold t3code; scoop update t3code; scoop hold t3code`.
  3. Check that `~/.t3` is still a junction to the persist folder and still holds `service.env`.
  4. Run `t3 service restart`.

  `scoop uninstall t3code` deletes `~/.t3`. Run `t3 service uninstall` first.
- **Desktop app as a client:** the background service owns `~/.t3`, so the desktop app's own local
  server refuses to start. The app then shows "This T3 home is unavailable" and quits. To avoid
  that, `~/.t3/userdata/desktop-settings.json` holds `"localEnvironmentEnabled": false`, which is the
  documented "Desktop app as a remote only" mode. The app then starts no server of its own, and
  pairs with the service like any other device: run `t3 pair` and open its `t3code://pair?...` app
  link. One server, with the same threads everywhere.
- **Firewall:** Danny allowed `t3.exe` at Windows' prompt (2026-12-23), so LAN access works.
  `windows/t3-firewall.ps1` is the fallback, run elevated. It removes the Block
  rules that Windows' prompt left for `t3.exe`, then allows TCP 3773 from 192.168.1.0/24. The
  network profile is Public, and devices on the tailnet arrive through Rinoa's subnet route.
  Run it again after a `t3 update` if Windows prompts and blocks again.
- **Pair:** `t3 pair` prints a one-time pairing URL and QR code in the terminal. Treat it like a password.
  `t3 auth session list` and `t3 auth session revoke <id>` manage paired devices. A session unused
  for 30 days must pair again.
- **Undo:** `t3 service uninstall`, `scoop uninstall t3code`, delete the firewall rules for
  `t3.exe`, and drop `t3` from npm.lua and `t3code` from scoop.lua.
