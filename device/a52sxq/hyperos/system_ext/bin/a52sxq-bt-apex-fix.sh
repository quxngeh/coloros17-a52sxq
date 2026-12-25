#!/system/bin/sh
# Copy the Bluetooth APEX arm64 libraries into a writable directory with
# symlinks dereferenced, then bind it over the APEX lib64 directory.  On this
# merged-system_ext build the btconfigstore library symlink resolves through
# /system/system_ext, which is outside the com_android_bt linker namespace.

SRC=/apex/com.android.bt/lib64
DST=/dev/bt_lib64

i=0
while [ ! -d "$SRC" ] && [ "$i" -lt 50 ]; do
    sleep 0.1
    i=$((i + 1))
done

if [ ! -d "$SRC" ]; then
    log -t a52sxq-bt-apex-fix "$SRC not present"
    exit 0
fi

if grep -q " $SRC tmpfs " /proc/mounts 2>/dev/null; then
    exit 0
fi

mkdir -p "$DST"
chmod 0755 "$DST"
chcon u:object_r:system_lib_file:s0 "$DST" 2>/dev/null

copied=0
for src in "$SRC"/*; do
    [ -f "$src" ] || continue
    name=${src##*/}
    tmp="$DST/.copying.$name"
    if cat "$src" > "$tmp" && mv "$tmp" "$DST/$name"; then
        chmod 0644 "$DST/$name"
        chcon u:object_r:system_lib_file:s0 "$DST/$name" 2>/dev/null
        copied=$((copied + 1))
    else
        rm -f "$tmp" "$DST/$name"
    fi
done

if [ "$copied" -eq 0 ]; then
    log -t a52sxq-bt-apex-fix "no Bluetooth APEX libraries copied"
    exit 0
fi

mount -o bind "$DST" "$SRC" && \
    log -t a52sxq-bt-apex-fix "bound $DST over $SRC ($copied libraries)"

for target in /apex/com.android.bt@*/lib64; do
    [ -d "$target" ] || continue
    [ "$target" = "$SRC" ] && continue
    mount -o bind "$DST" "$target" && \
        log -t a52sxq-bt-apex-fix "bound $DST over $target"
done
