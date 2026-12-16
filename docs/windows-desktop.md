# Windows desktop (celes)

How celes' desktop is declared with Yuki, what is applied, and how to undo it. The plan and
its phases are Yuki's `project/proposals/windows-desktop.md`.

## Files

- `windows/yuki/desktop.lua`: the Arke fort package, `yuki.shell { file_manager = "arke" }` and
  `yuki.startup` (Arke in the background at sign-in).
- `windows/bench/celes-<date>-<label>.toml`: `yuki bench` results, one per phase. Run
  `yuki bench --label <phase>` from `windows/` and commit the file with the change.

## Applied on celes (2026-12-15)

Phases 0–2. Yuki recorded each value's prior state in `%USERPROFILE%\.yuki\state.toml`
(`[[registry]]`); all seven were absent before.

| Value | Data |
|---|---|
| `HKCU\Software\Classes\Folder\shell\open\command` (default), `DelegateExecute` | `"…\.yuki\apps\arke\current\arke.exe" "%1"`, empty |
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

- Arke is also installed by Scoop (0.12.1, from Arke's own bucket, not in `scoop.lua`), and that
  copy is the one running now. The Yuki copy hands folders to it until the next sign-in, when
  the `Run` entry starts the Yuki copy. Both share `%APPDATA%\Arke`. Remove the Scoop copy with
  `scoop uninstall arke` once the Yuki one runs.
- Arke's automatic updates (`update_auto`, on) replace the exe inside the Yuki install. Turn
  them off in Arke (Settings › About and updates) and update through Snowfort.
- The taskbar's File Explorer icon bypasses the handler: unpin it and pin Arke.
- Win+E: on Windows builds that send Win+E straight to File Explorer, the registered handler is
  skipped. Arke takes Win+E with a hook only when its own "Win+E opens Arke" setting is on.
- `yuki bench` reads sign-in time from the Diagnostics-Performance log, which needs an
  elevated shell; unelevated runs record it as unavailable.

## Phase 3 notes (needs Danny's go-ahead)

Values confirmed on celes, read-only, 2026-12-15:

| Value | Live |
|---|---|
| `HKCU\System\GameConfigStore\GameDVR_Enabled` | `1` (DWORD): Game DVR is on |
| `HKCU\System\GameConfigStore\GameDVR_FSEBehaviorMode` | `0` |
| `HKLM\SOFTWARE\Policies\Microsoft\Windows\GameDVR\AllowGameDVR` | absent (key absent) |
| `HKLM\…\Policies\System\EnableLUA` | `1` (keep: `0` stops Store apps) |
| `HKLM\…\Policies\System\ConsentPromptBehaviorAdmin` | `0` (prompts off) |
| `HKLM\…\Policies\System\PromptOnSecureDesktop` | `0` |
| `HKLM\…\Policies\System\ConsentPromptBehaviorUser` | `3` |

So `tweaks.uac_prompts_off()` already matches celes (it will be adopted, no write), and
`tweaks.game_dvr()` will set `GameDVR_Enabled=0` and create the `AllowGameDVR=0` policy.
