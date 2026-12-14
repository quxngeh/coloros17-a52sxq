#!/system/bin/sh
# Read-only. Run in KernelSU after reboot, and again after a manual launch.
pkg=com.oplus.camera
sdk=com.oplus.camera.unit.sdk
base=/product/app/OplusCamera
failed=0
problem() {
    echo "FAIL  $*"
    failed=1
}
echo "SELinux  $(getenforce)"
[ "$(getenforce)" = Enforcing ] || problem 'Expected Enforcing'
for path in "$base/OplusCamera.apk" "/product/framework/$sdk.jar" \
    /product/etc/permissions/a52sxq-oplus-camera.xml "$base/lib/arm64/libmmkv.so"; do
    [ -r "$path" ] || problem "Missing $path"
done
pm list libraries | grep -Fx "library:$sdk" || problem 'SDK registration missing'
pm path "$pkg" | grep -Fx "package:$base/OplusCamera.apk" || problem 'Camera package missing or shadowed'
pm path org.lineageos.aperture || problem 'Aperture not found'
echo 'PackageManager resolution and runtime permissions'
dumpsys package "$pkg" | grep -E 'usesLibraryFiles|camera\.unit\.sdk|nativeLibraryDir|android.permission.(CAMERA|RECORD_AUDIO): granted' | head -20
echo 'Recent camera service events'
dumpsys media.camera | grep -F "$pkg" | head -8
echo 'Recent camera errors in the current log buffers (may include earlier attempts)'
logcat -b main -b system -b crash -d -t 8000 | \
    grep -Ei 'AndroidRuntime.*(com\.oplus\.(camera|ocs)|CameraAdapterUtils)|avc: *denied.*opluscamera_app|[ EW] (ApsUtils|AlgoSwitchConfig|Camera2Impl|CameraUnit|ApsAdapterImpl|CameraConfig)[ :]|(linker|nativeloader).*OplusCamera.*failed' | tail -25
if [ "$failed" = 0 ]; then
    echo 'Basic package and SDK checks passed. Capture requires a manual test.'
else
    echo 'Check the product mount and reboot status before testing.'
fi
exit "$failed"
