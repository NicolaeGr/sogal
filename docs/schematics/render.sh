#!/usr/bin/env sh
# Regenerate the Fritzing sketches and export their schematic views.
#   ./render.sh            -> out/node_a.fzz, out/node_a_schematic.svg/.png, ...
# Needs: python3, Fritzing, xvfb-run, rsvg-convert (all in nixpkgs).
set -e
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out="$here/out"
mkdir -p "$out"
rm -f "$out"/*_breadboard.svg "$out"/*_pcb.svg
for n in node_a node_b; do
    [ -f "$here/$n.py" ] && python3 "$here/$n.py" "$out/$n.fzz"
done
# Fritzing exports every sketch in the folder, then crashes on exit; the
# files are complete by then, so the exit status is ignored.
env -u WAYLAND_DISPLAY xvfb-run -a -s '-screen 0 1920x1080x24' Fritzing -svg "$out" >/dev/null 2>&1 || true
rm -f "$out"/*_breadboard.svg "$out"/*_pcb.svg
for f in "$out"/*_schematic.svg; do
    # Fritzing marks every plain bend with a small dot (r=10); keep only
    # the junction dots (r=20) so a dot always means a connection.
    sed -i 's|<circle [^>]* r="10" [^>]*/>||g' "$f"
    rsvg-convert -z 2.5 -b white "$f" -o "${f%.svg}.png"
done
ls "$out"
