#!/bin/sh
# Builds a52sxq-dolby-c2-service against pulled Android 17 system libraries in
# /tmp/c2link (populate with adb pull of /system/lib64/{libcodec2_vndk,
# libbinder_ndk,liblog,libc++,libc,libm,libdl}.so and symlink
# libcodec2_aidl_V2.so from a52sxq_stock/dolby_c2/lib64/).
set -e
NDK="${ANDROID_NDK:-$HOME/Library/Android/sdk/ndk/27.1.12297006}"
TC="$NDK/toolchains/llvm/prebuilt/darwin-x86_64/bin"
LINK="${C2LINK_DIR:-/tmp/c2link}"
SYSROOT_LIB="$NDK/toolchains/llvm/prebuilt/darwin-x86_64/sysroot/usr/lib/aarch64-linux-android/34"
cd "$(dirname "$0")"
# Stub libSecC2ComponentStore.so: satisfies the decoders' DT_NEEDED soname and
# exports the single symbol they import plus A52sxqC2SetInnerStore.
"$TC/aarch64-linux-android34-clang++" -O2 -fPIC -shared -fno-exceptions     -fno-rtti -nostdinc++     -Wl,--no-undefined -Wl,--enable-new-dtags -Wl,-soname,libSecC2ComponentStore.so     -o libSecC2ComponentStore.so stub_sec_store.cpp -lc -ldl

"$TC/aarch64-linux-android34-clang++" -O2 -fno-exceptions -fno-rtti \
    -nostdinc++ -fvisibility=hidden -fstack-protector-strong \
    -Wl,--no-undefined -Wl,--enable-new-dtags \
    -Wl,-rpath,/system_ext/lib64/dolby_c2:/system/lib64 \
    -L"$LINK" -L"$SYSROOT_LIB" -L. \
    -o a52sxq-dolby-c2-service main.cpp \
    -lSecC2ComponentStore -lcodec2_aidl_V2 -lcodec2_vndk -lbinder_ndk -llog -lc++ -lc -lm -ldl
echo "built a52sxq-dolby-c2-service"
"$TC/llvm-readelf" -d a52sxq-dolby-c2-service | grep -E 'NEEDED|RUNPATH|RPATH'
