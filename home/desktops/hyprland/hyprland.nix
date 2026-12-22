{
  config,
  lib,
  pkgs,
  ...
}: {
  config = lib.mkIf (config.desktops.hyprland.enable or false) {
    # Hyprland 0.57 (NixOS 27.05) reads only ~/.config/hypr/hyprland.lua: it removed the
    # hyprlang hyprland.conf and the legacy `hyprctl dispatch <name> <args>` syntax. With
    # configType = "hyprlang", Hyprland found no hyprland.lua, wrote its stock example
    # config and ran that instead (2026-12-21). The config below is the old hyprlang one,
    # rewritten in the Lua API. Check it with `Hyprland --verify-config -c <file>`.
    wayland.windowManager.hyprland = {
      enable = true;
      configType = "lua";
      xwayland.enable = true;

      extraConfig = ''
        local mod = "SUPER"

        -- Default applications
        local terminal = "ghostty"
        local filemanager = "thunar"
        local applauncher = "rofi -show drun"
        local browser = "firefox"

        -- Screenshot commands
        local shot_region = "grimblast copy area"
        local shot_window = "grimblast copy active"
        local shot_screen = "grimblast copy output"

        -- Tokyo Night colors
        local c = {
          bg = "rgba(1a1b26ff)",
          bg_dark = "rgba(16161eff)",
          bg_highlight = "rgba(292e42ff)",
          terminal_black = "rgba(414868ff)",
          fg = "rgba(c0caf5ff)",
          fg_dark = "rgba(a9b1d6ff)",
          fg_gutter = "rgba(3b4261ff)",
          dark3 = "rgba(545c7eff)",
          comment = "rgba(565f89ff)",
          dark5 = "rgba(737aa2ff)",
          blue0 = "rgba(3d59a1ff)",
          blue = "rgba(7aa2f7ff)",
          cyan = "rgba(7dcfffff)",
          blue1 = "rgba(2ac3deff)",
          blue2 = "rgba(0db9d7ff)",
          blue5 = "rgba(89ddffff)",
          blue6 = "rgba(b4f9f8ff)",
          blue7 = "rgba(394b70ff)",
          magenta = "rgba(bb9af7ff)",
          magenta2 = "rgba(ff007cff)",
          purple = "rgba(9d7cd8ff)",
          orange = "rgba(ff9e64ff)",
          yellow = "rgba(e0af68ff)",
          green = "rgba(9ece6aff)",
          green1 = "rgba(73dacaff)",
          green2 = "rgba(41a6b5ff)",
          teal = "rgba(1abc9cff)",
          red = "rgba(f7768eff)",
          red1 = "rgba(db4b4bff)",
        }

        -- Monitor configuration (can be customized per-host)
        hl.monitor({ output = "", mode = "preferred", position = "auto", scale = 1 })

        -- Environment variables
        hl.env("HYPRCURSOR_SIZE", "24")
        hl.env("XCURSOR_SIZE", "24")
        hl.env("QT_CURSOR_SIZE", "24")
        hl.env("ELECTRON_OZONE_PLATFORM_HINT", "auto")

        hl.config({
          input = {
            kb_layout = "us",
            follow_mouse = 2,
            float_switch_override_focus = 2,
            sensitivity = 0,
            touchpad = {
              natural_scroll = true,
              middle_button_emulation = false, -- no middle-click emulation
              tap_to_click = true,
              clickfinger_behavior = false, -- no multi-finger click behaviours
            },
          },

          general = {
            gaps_in = 3,
            gaps_out = 6,
            border_size = 3,
            col = {
              active_border = { colors = { c.blue, c.cyan }, angle = 45 },
              inactive_border = c.bg_highlight,
            },
            layout = "dwindle",
            snap = {
              enabled = true,
            },
          },

          decoration = {
            active_opacity = 1.0,
            rounding = 4,
            blur = {
              size = 15,
              passes = 2,
              xray = true,
            },
            shadow = {
              enabled = false,
            },
          },

          animations = {
            enabled = true,
          },

          dwindle = {
            special_scale_factor = 0.8,
            preserve_split = true,
          },

          master = {
            new_status = "master",
            special_scale_factor = 0.8,
          },

          group = {
            col = {
              border_active = c.blue,
              border_inactive = c.dark3,
              border_locked_active = c.magenta,
              border_locked_inactive = c.dark5,
            },
            groupbar = {
              font_family = "Fira Sans",
              text_color = c.fg,
              col = {
                active = c.blue,
                inactive = c.dark3,
                locked_active = c.magenta,
                locked_inactive = c.dark5,
              },
            },
          },

          misc = {
            font_family = "Fira Sans",
            splash_font_family = "Fira Sans",
            disable_hyprland_logo = true,
            col = {
              splash = c.blue,
            },
            background_color = c.bg,
            enable_swallow = true,
            swallow_regex = "^(cachy-browser|firefox|nautilus|nemo|thunar|btrfs-assistant.)$",
            focus_on_activate = true,
            vrr = 2,
          },

          render = {
            direct_scanout = true,
          },

          binds = {
            allow_workspace_cycles = true,
            workspace_back_and_forth = true,
            workspace_center_on = 1,
            movefocus_cycles_fullscreen = true,
            window_direction_monitor_fallback = true,
          },
        })

        -- Animations
        hl.curve("overshot", { type = "bezier", points = { { 0.13, 0.99 }, { 0.29, 1.1 } } })
        hl.animation({ leaf = "windowsIn", enabled = true, speed = 4, bezier = "overshot", style = "slide" })
        hl.animation({ leaf = "windowsOut", enabled = true, speed = 5, bezier = "default", style = "popin 80%" })
        hl.animation({ leaf = "border", enabled = true, speed = 5, bezier = "default" })
        hl.animation({ leaf = "workspacesIn", enabled = true, speed = 6, bezier = "overshot", style = "slide" })
        hl.animation({ leaf = "workspacesOut", enabled = true, speed = 6, bezier = "overshot", style = "slidefade 80%" })

        -- Gestures: 3-finger horizontal swipe switches workspaces, vertical toggles the
        -- special workspace.
        hl.gesture({ fingers = 3, direction = "horizontal", action = "workspace" })
        hl.gesture({ fingers = 3, direction = "vertical", action = "special", workspace_name = "special" })

        -- Autostart. waybar is started by home-manager's systemd service.
        hl.on("hyprland.start", function()
          hl.exec_cmd("swaybg -o '*' -i ${../../../wallpaper/laptop.jpg} -m fill")
          hl.exec_cmd("mako")
          hl.exec_cmd("nm-applet --indicator")
          hl.exec_cmd([[mkfifo /tmp/$HYPRLAND_INSTANCE_SIGNATURE.wob && tail -f /tmp/$HYPRLAND_INSTANCE_SIGNATURE.wob | wob]])
          hl.exec_cmd("${pkgs.kdePackages.polkit-kde-agent-1}/libexec/polkit-kde-authentication-agent-1")
          hl.exec_cmd("systemctl --user import-environment")
          hl.exec_cmd("dbus-update-activation-environment --systemd")
          hl.exec_cmd("hypridle-wrapper")
        end)

        -- Key bindings
        hl.bind(mod .. " + Return", hl.dsp.exec_cmd(terminal))
        hl.bind(mod .. " + T", hl.dsp.exec_cmd(filemanager))
        hl.bind(mod .. " + B", hl.dsp.exec_cmd(browser))
        hl.bind(mod .. " + SHIFT + B", hl.dsp.exec_cmd("wofi-bluetooth")) -- Bluetooth menu
        hl.bind(mod .. " + Q", hl.dsp.window.close())
        hl.bind(mod .. " + SHIFT + M", hl.dsp.exec_cmd([[loginctl terminate-user ""]]))
        hl.bind(mod .. " + E", hl.dsp.exec_cmd("${pkgs.vscode}/bin/code"))
        hl.bind(mod .. " + SHIFT + V", hl.dsp.window.float({ action = "toggle" }))
        hl.bind(mod .. " + Space", hl.dsp.exec_cmd(applauncher))
        hl.bind(mod .. " + F", hl.dsp.window.fullscreen({ mode = "fullscreen" }))
        hl.bind(mod .. " + Y", hl.dsp.window.pin())
        hl.bind(mod .. " + J", hl.dsp.layout("togglesplit"))

        -- Screenshots
        hl.bind("Print", hl.dsp.exec_cmd(shot_region))
        hl.bind("CTRL + Print", hl.dsp.exec_cmd(shot_window))
        hl.bind("ALT + Print", hl.dsp.exec_cmd(shot_screen))

        -- Grouping
        hl.bind(mod .. " + K", hl.dsp.group.toggle())
        hl.bind(mod .. " + Tab", hl.dsp.group.next())

        -- Cycle through the workspaces with windows
        hl.bind("ALT + Tab", hl.dsp.focus({ workspace = "m+1" }))
        hl.bind("ALT + SHIFT + Tab", hl.dsp.focus({ workspace = "m-1" }))

        -- Focus movement, vim-style jkl;
        hl.bind(mod .. " + J", hl.dsp.focus({ direction = "left" }))
        hl.bind(mod .. " + K", hl.dsp.focus({ direction = "down" }))
        hl.bind(mod .. " + L", hl.dsp.focus({ direction = "up" }))
        hl.bind(mod .. " + semicolon", hl.dsp.focus({ direction = "right" }))

        -- Gaps
        hl.bind(mod .. " + SHIFT + G", function()
          hl.config({ general = { gaps_out = 5, gaps_in = 3 } })
        end)
        hl.bind(mod .. " + G", function()
          hl.config({ general = { gaps_out = 0, gaps_in = 0 } })
        end)

        -- Playback control
        hl.bind("XF86AudioPlay", hl.dsp.exec_cmd("playerctl play-pause"))
        hl.bind("XF86AudioNext", hl.dsp.exec_cmd("playerctl next"))
        hl.bind("XF86AudioPrev", hl.dsp.exec_cmd("playerctl previous"))

        -- Lock screen
        hl.bind(mod .. " + L", hl.dsp.exec_cmd("hyprlock"))

        -- Power menu (logout/restart/shutdown), and reload waybar
        hl.bind(mod .. " + BackSpace", hl.dsp.exec_cmd("wlogout"))
        hl.bind(mod .. " + O", hl.dsp.exec_cmd("pkill -SIGUSR2 -x waybar"))

        -- Window movement
        hl.bind(mod .. " + SHIFT + J", hl.dsp.window.move({ direction = "left" }))
        hl.bind(mod .. " + SHIFT + K", hl.dsp.window.move({ direction = "down" }))
        hl.bind(mod .. " + SHIFT + L", hl.dsp.window.move({ direction = "up" }))
        hl.bind(mod .. " + SHIFT + semicolon", hl.dsp.window.move({ direction = "right" }))

        -- Quick resize with keyboard
        hl.bind(mod .. " + ALT + J", hl.dsp.window.resize({ x = -15, y = 0, relative = true }))
        hl.bind(mod .. " + ALT + K", hl.dsp.window.resize({ x = 0, y = 15, relative = true }))
        hl.bind(mod .. " + ALT + L", hl.dsp.window.resize({ x = 0, y = -15, relative = true }))
        hl.bind(mod .. " + ALT + semicolon", hl.dsp.window.resize({ x = 15, y = 0, relative = true }))

        -- Workspaces 1-10: switch, move to, and move to silently
        for i = 1, 10 do
          local key = tostring(i % 10) -- workspace 10 is key 0
          hl.bind(mod .. " + " .. key, hl.dsp.focus({ workspace = tostring(i) }))
          hl.bind(mod .. " + CTRL + " .. key, hl.dsp.window.move({ workspace = tostring(i), follow = true }))
          hl.bind(mod .. " + SHIFT + " .. key, hl.dsp.window.move({ workspace = tostring(i), follow = false }))
        end

        -- Workspace navigation
        hl.bind(mod .. " + period", hl.dsp.focus({ workspace = "e+1" }))
        hl.bind(mod .. " + comma", hl.dsp.focus({ workspace = "e-1" }))
        hl.bind(mod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }))
        hl.bind(mod .. " + mouse_up", hl.dsp.focus({ workspace = "e-1" }))
        hl.bind(mod .. " + slash", hl.dsp.focus({ workspace = "previous" }))

        -- Special workspaces
        hl.bind(mod .. " + minus", hl.dsp.window.move({ workspace = "special:special", follow = true }))
        hl.bind(mod .. " + equal", hl.dsp.workspace.toggle_special("special"))
        hl.bind(mod .. " + F1", hl.dsp.workspace.toggle_special("scratchpad"))
        hl.bind(mod .. " + ALT + SHIFT + F1", hl.dsp.window.move({ workspace = "special:scratchpad", follow = false }))

        -- Resize mode
        hl.bind(mod .. " + R", hl.dsp.submap("resize"))
        hl.define_submap("resize", function()
          hl.bind("j", hl.dsp.window.resize({ x = -15, y = 0, relative = true }))
          hl.bind("k", hl.dsp.window.resize({ x = 0, y = 15, relative = true }))
          hl.bind("l", hl.dsp.window.resize({ x = 0, y = -15, relative = true }))
          hl.bind("semicolon", hl.dsp.window.resize({ x = 15, y = 0, relative = true }))
          hl.bind("Escape", hl.dsp.submap("reset"))
        end)

        -- Volume and brightness: repeat while held, work on the lock screen
        local held = { repeating = true, locked = true }
        local vol_up = "wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 5%+ && pkill -RTMIN+8 waybar"
        local vol_down = "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%- && pkill -RTMIN+8 waybar"
        local mute = "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle && pkill -RTMIN+8 waybar"
        local mic_mute = "wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle && pkill -RTMIN+8 waybar"
        hl.bind("XF86AudioRaiseVolume", hl.dsp.exec_cmd(vol_up), held)
        hl.bind("XF86AudioLowerVolume", hl.dsp.exec_cmd(vol_down), held)
        hl.bind("XF86AudioMute", hl.dsp.exec_cmd(mute), held)
        hl.bind("F3", hl.dsp.exec_cmd(vol_up), held)
        hl.bind("F2", hl.dsp.exec_cmd(vol_down), held)
        hl.bind("F1", hl.dsp.exec_cmd(mute), held)
        hl.bind("F4", hl.dsp.exec_cmd(mic_mute), held)
        hl.bind("XF86MonBrightnessUp", hl.dsp.exec_cmd("brightnessctl s +5%"), held)
        hl.bind("XF86MonBrightnessDown", hl.dsp.exec_cmd("brightnessctl s 5%-"), held)
        hl.bind("F7", hl.dsp.exec_cmd("brightnessctl s +5%"), held)
        hl.bind("F6", hl.dsp.exec_cmd("brightnessctl s 5%-"), held)

        -- Mouse: move and resize windows
        hl.bind(mod .. " + mouse:272", hl.dsp.window.drag(), { mouse = true })
        hl.bind(mod .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })

        -- Logind handles lid close based on external power. On lid open, turn the screen
        -- back on; the wiki asks for a short timer rather than dpms straight from a bind.
        hl.bind("switch:off:Lid Switch", function()
          hl.timer(function()
            hl.dispatch(hl.dsp.dpms({ action = "on" }))
          end, { timeout = 500, type = "oneshot" })
        end, { locked = true })

        -- Window rules (from CachyOS)
        local function rule(match, effects)
          effects.match = match
          hl.window_rule(effects)
        end

        -- Float necessary windows
        rule({ class = "^(org.pulseaudio.pavucontrol)" }, { float = true })
        rule({ class = "^()$", title = "^(Picture in picture)$" }, { float = true })
        rule({ class = "^()$", title = "^(Save File)$" }, { float = true })
        rule({ class = "^()$", title = "^(Open File)$" }, { float = true })
        rule({ class = "^(LibreWolf)$", title = "^(Picture-in-Picture)$" }, { float = true })
        rule({ class = "^(blueman-manager)$" }, { float = true })
        rule({ class = "^(xdg-desktop-portal-gtk|xdg-desktop-portal-kde|xdg-desktop-portal-hyprland)(.*)$" }, { float = true })
        rule({ class = "^(polkit-gnome-authentication-agent-1|hyprpolkitagent|org.org.kde.polkit-kde-authentication-agent-1)(.*)$" }, { float = true })
        rule({ class = "^(CachyOSHello)$" }, { float = true })
        rule({ class = "^(zenity)$" }, { float = true })
        rule({ class = "^()$", title = "^(Steam - Self Updater)$" }, { float = true })

        -- Opacity
        rule({ class = "^(thunar|nemo)$" }, { opacity = "0.92" })
        rule({ class = "^(discord|armcord|webcord)$" }, { opacity = "0.96" })
        rule({ title = "^(QQ|Telegram)$" }, { opacity = "0.95" })
        rule({ title = "^(NetEase Cloud Music Gtk4)$" }, { opacity = "0.95" })

        -- Picture-in-Picture
        rule({ title = "^(Picture-in-Picture)$" }, {
          float = true,
          size = { 960, 540 },
          move = { "monitor_w*0.25", "monitor_h*0.25" },
        })

        -- Media and file manager windows
        rule({ title = "^(imv|mpv|danmufloat|termfloat|nemo|ncmpcpp)$" }, {
          float = true,
          size = { 960, 540 },
          move = { "monitor_w*0.25", "monitor_h*0.25" },
        })
        rule({ title = "^(danmufloat)$" }, { pin = true })
        rule({ title = "^(danmufloat|termfloat)$" }, { rounding = 5 })

        -- Animations
        rule({ class = "^(kitty|Alacritty)$" }, { animation = "slide right" })
        rule({ class = "^(org.mozilla.firefox)$" }, { no_blur = true })

        -- Floating window decorations on workspaces 1-10
        rule({ float = true, workspace = "w[fv1-10]" }, { border_size = 2, border_color = c.cyan, rounding = 8 })

        -- Tiled window decorations on workspaces 1-10
        rule({ float = false, workspace = "f[1-10]" }, { border_size = 3, rounding = 4 })

        -- Workspace rules: smart gaps
        hl.workspace_rule({ workspace = "w[tv1-10]", gaps_out = 5, gaps_in = 3 })
        hl.workspace_rule({ workspace = "f[1]", gaps_out = 5, gaps_in = 3 })

        -- Layer rules
        hl.layer_rule({ match = { namespace = "logout_dialog" }, animation = "slide top" })
        hl.layer_rule({ match = { namespace = "waybar" }, animation = "slide down" })
        hl.layer_rule({ match = { namespace = "wallpaper" }, animation = "fade 50%" })
        hl.layer_rule({ match = { namespace = "rofi" }, blur = true, ignore_alpha = 0 })
      '';
    };
  };
}
