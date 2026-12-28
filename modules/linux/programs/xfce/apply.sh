#!/bin/sh
# Apply terra's XFCE settings for the deploying user. Safe to run repeatedly.
# Needs the user's session bus; restarts the panel only when the pin is added.
set -eu
export LC_ALL=C
XDG_RUNTIME_DIR=/run/user/$(id -u)
export XDG_RUNTIME_DIR
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
if [ ! -S "$XDG_RUNTIME_DIR/bus" ]; then
  echo "WARNING: no session bus; log in to XFCE and deploy again" >&2
  exit 0
fi

# A tap of the Windows key sends Alt+F1 (applications menu). xcape leaves
# Super+E, Super+R and the other combinations alone.
mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/xcape-super.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Windows key opens the applications menu
Exec=xcape -e "Super_L=Alt_L|F1"
OnlyShowIn=XFCE;
DESKTOP

# Dragging a window to a side edge tiles it instead of changing workspace.
xfconf-query -c xfwm4 -p /general/tile_on_move -n -t bool -s true
xfconf-query -c xfwm4 -p /general/wrap_windows -n -t bool -s false

panel_pid=$(pgrep -u "$(id -u)" -x xfce4-panel | head -n 1 || true)
if [ -n "$panel_pid" ]; then
  # DISPLAY and XAUTHORITY of the running desktop, for deploys over SSH.
  eval "$(tr '\0' '\n' < "/proc/$panel_pid/environ" |
    sed -n "s/^\(DISPLAY\|XAUTHORITY\)=\(.*\)/export \1='\2'/p")"
  if command -v xcape >/dev/null && ! pgrep -u "$(id -u)" -x xcape >/dev/null; then
    xcape -e 'Super_L=Alt_L|F1'
  fi
fi

# Pin Ghostty to the bottom panel (panel-2), after its last launcher.
panel_dir="$HOME/.config/xfce4/panel"
if grep -qs '^Exec=/usr/bin/ghostty' "$panel_dir"/launcher-*/*.desktop; then
  exit 0
fi
ids=$(xfconf-query -c xfce4-panel -p /panels/panel-2/plugin-ids | grep -E '^[0-9]+$') || {
  echo "WARNING: no panel-2; Ghostty not pinned" >&2
  exit 0
}
new=$(($(xfconf-query -c xfce4-panel -l |
  sed -n 's|^/plugins/plugin-\([0-9]*\)$|\1|p' | sort -n | tail -n 1) + 1))
after=
for id in $ids; do
  if [ "$(xfconf-query -c xfce4-panel -p "/plugins/plugin-$id")" = launcher ]; then
    after=$id
  fi
done

mkdir -p "$panel_dir/launcher-$new"
cp /usr/share/applications/com.mitchellh.ghostty.desktop "$panel_dir/launcher-$new/"
xfconf-query -c xfce4-panel -p "/plugins/plugin-$new" -n -t string -s launcher
xfconf-query -c xfce4-panel -p "/plugins/plugin-$new/items" -n -a \
  -t string -s com.mitchellh.ghostty.desktop

set --
for id in $ids; do
  set -- "$@" -t int -s "$id"
  if [ "$id" = "$after" ]; then
    set -- "$@" -t int -s "$new"
  fi
done
if [ -z "$after" ]; then
  set -- "$@" -t int -s "$new"
fi
xfconf-query -c xfce4-panel -p /panels/panel-2/plugin-ids -a "$@"

if [ -n "$panel_pid" ]; then
  xfce4-panel --restart
fi
