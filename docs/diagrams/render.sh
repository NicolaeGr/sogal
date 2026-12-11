#!/usr/bin/env sh
# Render every docs/diagrams/*.d2 (except the shared style.d2) to
# out/<name>.svg and out/<name>.png. Needs d2 and rsvg-convert.
set -e
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$here/out"
for f in "$here"/[0-9]*.d2; do
    n=$(basename "$f" .d2)
    d2 --bundle=true --elk-nodeNodeBetweenLayers 28 --elk-edgeNodeBetweenLayers 18 "$f" "$here/out/$n.svg" >/dev/null
    # theme 0 draws borders in blue; the report is black on white
    sed -i 's/#0D32B2/#222222/g' "$here/out/$n.svg"
    rsvg-convert -z 1.5 -b white "$here/out/$n.svg" -o "$here/out/$n.png"
done
ls "$here/out"
