#!/system/bin/sh
# Overlay the stock vendor Vulkan hw directory with the verified Adreno 6xx
# V@0615.77 Vulkan 1.3 driver and its renamed support libraries.

SRC=/system_ext/lib64/vulkan615
VENDOR_HW=/vendor/lib64/hw
DST=/dev/vk615_hw

if [ ! -d "$SRC" ] || [ ! -d "$VENDOR_HW" ] || [ -f "$VENDOR_HW/notgsl.so" ]; then
    exit 0
fi

mkdir -p "$DST"
chmod 0755 "$DST"
chcon u:object_r:same_process_hal_file:s0 "$DST" 2>/dev/null

cp -a "$VENDOR_HW"/* "$DST"/ 2>/dev/null || true
for src in "$SRC"/*.so; do
    [ -f "$src" ] || continue
    name=${src##*/}
    rm -f "$DST/$name"
    cp "$src" "$DST/$name" 2>/dev/null || true
done
chmod 0644 "$DST"/*.so 2>/dev/null
chcon -R u:object_r:same_process_hal_file:s0 "$DST" 2>/dev/null

if mount -o bind "$DST" "$VENDOR_HW"; then
    log -t a52sxq-vulkan-fix "bound Adreno V@0615.77 Vulkan driver over $VENDOR_HW"
else
    log -t a52sxq-vulkan-fix "bind mount failed"
fi
