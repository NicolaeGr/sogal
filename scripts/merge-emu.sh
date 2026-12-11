#!/usr/bin/env sh
set -e
env=$1
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
build="$root/firmware/.pio/build/$env"
out="$build/merged.bin"
# esptool >= 4.7; on older versions use merge_bin / --flash_mode
esptool --chip esp32 merge-bin -o "$out" \
    --flash-mode dio --flash-freq 40m --flash-size 4MB \
    0x1000 "$build/bootloader.bin" \
    0x8000 "$build/partitions.bin" \
    0x10000 "$build/firmware.bin"
echo "load this into esp-emu: firmware/.pio/build/$env/merged.bin"
