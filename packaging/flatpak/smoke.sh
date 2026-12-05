#!/usr/bin/env bash
# Launch test for the Flatpak build: run the installed app under X (Xvfb when there is no
# display), with a uQ theme in ~/.local/state/uq/theme, and check that it opens a window, that
# it is still running after uqd-style theme swaps, and save a screenshot of each theme.
# Usage: smoke.sh APP_ID|./App.AppImage OUT_DIR [-- app args]. An AppImage (any program file)
# runs as it is; an app ID through flatpak. Needs xdotool, xwd and ImageMagick.
set -eu
app=$1 out=$2; shift 2; [ "${1:-}" = "--" ] && shift
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out"
if [ -z "${DISPLAY:-}" ]; then
    Xvfb :77 -screen 0 1280x800x24 >/dev/null 2>&1 & xvfb=$!
    export DISPLAY=:77; sleep 1
fi
unset WAYLAND_DISPLAY
uq="$HOME/.local/state/uq"
put_theme() { # like uqd: fill a staging folder, then rename it over theme/
    rm -rf "$uq/theme.staging"; mkdir -p "$uq/theme.staging"
    cp "$here/theme/$1.json" "$uq/theme.staging/tokens.json"
    [ -d "$uq/theme" ] && mv "$uq/theme" "$uq/theme.old"
    mv "$uq/theme.staging" "$uq/theme"; rm -rf "$uq/theme.old"
}
had_uq=0; [ -e "$uq" ] && had_uq=1
put_theme dark
if [ -f "$app" ]; then
    APPIMAGE_EXTRACT_AND_RUN=1 setsid "$app" "$@" >"$out/run.log" 2>&1 & pid=$!
else
    flatpak run "$app" "$@" >"$out/run.log" 2>&1 & pid=$!
fi
cleanup() {
    if [ -f "$app" ]; then kill -- "-$pid" 2>/dev/null || true; else flatpak kill "$app" 2>/dev/null || true; fi
    kill "${xvfb:-}" 2>/dev/null || true
    [ "$had_uq" = 1 ] || rm -rf "$uq"
}
trap cleanup EXIT
win=
for _ in $(seq 60); do
    [ -f "$app" ] || win=$(xdotool search --onlyvisible --pid "$(pgrep -f -n "bwrap.*$app" || echo 0)" 2>/dev/null | head -n1 || true)
    [ -n "$win" ] || win=$(xdotool search --onlyvisible --name . 2>/dev/null | head -n1 || true)
    [ -n "$win" ] && break
    kill -0 "$pid" 2>/dev/null || { echo "smoke: $app exited early"; cat "$out/run.log"; exit 1; }
    sleep 0.5
done
[ -n "$win" ] || { echo "smoke: $app opened no window"; cat "$out/run.log"; exit 1; }
sleep 3
xwd -root -silent | convert xwd:- "$out/dark.png"
put_theme light; sleep 3
xwd -root -silent | convert xwd:- "$out/light.png"
kill -0 "$pid" 2>/dev/null || { echo "smoke: $app died after the theme changed"; cat "$out/run.log"; exit 1; }
if cmp -s <(convert "$out/dark.png" -scale 64x40 rgb:-) <(convert "$out/light.png" -scale 64x40 rgb:-); then
    echo "smoke: the window did not change with the theme" >&2; [ "${SMOKE_THEME:-1}" = 0 ] || exit 1
fi
echo "smoke: $app opened window $win and followed the theme; screenshots in $out"
