#!/usr/bin/env sh
# Build both nodes, start two emulators with co-simulation sockets, and
# attach the plant. Ctrl-C stops everything.
#
#   ./scripts/run-sim.sh --rate 1 --seed 1
#
set -e
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)

pio run -d "$root/firmware" -e nodea -e nodeb
"$root/scripts/merge-emu.sh" nodea
"$root/scripts/merge-emu.sh" nodeb

esp-emu --chip esp32 --firmware "$root/firmware/.pio/build/nodea/merged.bin" \
    --net user --cosim-tcp 127.0.0.1:5591 &
emu_a=$!
esp-emu --chip esp32 --firmware "$root/firmware/.pio/build/nodeb/merged.bin" \
    --net user --cosim-tcp 127.0.0.1:5592 &
emu_b=$!

cleanup() {
    kill "$emu_a" "$emu_b" 2>/dev/null || true
    wait "$emu_a" "$emu_b" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

PYTHONPATH="$root/plant${PYTHONPATH:+:$PYTHONPATH}" python -m sogal_sim.bridge "$@"
