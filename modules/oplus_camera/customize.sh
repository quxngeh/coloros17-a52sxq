#!/system/bin/sh
[ "$BOOTMODE" = true ] || abort 'Install in KernelSU Manager on the running ROM.'
[ "$KSU" = true ] || abort 'Requires KernelSU with product mounting support.'
[ "$(getprop ro.product.vendor.device)" = a52sxq ] || abort 'Requires Samsung a52sxq.'
[ "$(getprop ro.build.version.sdk)" = 37 ] || abort 'Requires ColorOS 17 on Android 17.'
[ "$(getenforce)" = Enforcing ] || abort 'Requires SELinux Enforcing.'
[ -d /my_product/product_overlay/framework ] || abort 'Missing ColorOS product overlay.'

# Refuse to replace a ROM copy or collide with a user-installed Camera.
# An upgrade can see the previous module mounted until the next reboot.
previous=/data/adb/modules/a52sxq_oplus_camera/system/product
if [ ! -f "$previous/app/OplusCamera/OplusCamera.apk" ]; then
    if [ -e /product/app/OplusCamera ] || pm path com.oplus.camera 2>/dev/null | grep -q '^package:'; then
        abort 'An existing OplusCamera was found. Resolve that conflict first.'
    fi
    if pm list libraries | grep -q '^library:com\.oplus\.camera\.unit\.sdk$'; then
        abort 'Camera Unit SDK already registered. Check your ROM and modules.'
    fi
fi
ui_print 'Verifying signed donor payload and app-local libraries...'
(cd "$MODPATH" && sha256sum -c payload.sha256 >/dev/null) || abort 'Payload verification failed.'
set_perm_recursive "$MODPATH/system" 0 0 0755 0644 u:object_r:system_file:s0 || abort 'Cannot label product files.'
set_perm "$MODPATH/action.sh" 0 0 0755
ui_print 'Reboot to register the SDK. Keep Aperture as the default.'
ui_print 'Run Action after reboot to check the mount. No permission grants are automated.'
