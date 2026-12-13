#!/system/bin/sh
[ "$BOOTMODE" = true ] || abort 'Install from the root manager in Android, not recovery.'
[ "$(getprop ro.product.vendor.device)" = a52sxq ] || abort 'Requires a52sxq.'
[ "$(getprop ro.build.version.sdk)" = 37 ] || abort 'Requires Android 17.'
[ ! -f /odm/etc/audio_effects.xml ] || abort 'ODM effects override detected.'
[ ! -f /my_product/app/AudioEffectCenter/AudioEffectCenter.apk ] || abort 'Requires FODv2 ROM without Audiox.'
if grep -q '<oplus-feature name="oplus.software.audio.audiox_support"' /my_product/etc/permissions/oplus.product.features_audiox.xml 2>/dev/null; then
  abort 'Active Audiox feature detected; flash the FODv2 ROM.'
fi
check_hash() {
  [ -r "$1" ] || abort "Missing $1"
  actual=$(sha256sum "$1") || abort "Cannot verify $1"
  [ "${actual%% *}" = "$2" ] || abort "Unexpected $1; check ROM and other audio modules."
}
check_hash /vendor/lib/soundfx/libswdap.so d40cee7e9f0e5972ad1a721954b4c63d2cfddda1f09707b7c50391f697b31f09
check_hash /vendor/etc/dolby/dax-default.xml 3078d0dd44cf9a41a7eb6a60b5f35f4e882f49de595169f9f65e7ec3930f2b49
check_hash /vendor/firmware/dax_param.bin ce794290cad3b4d0eb3c863c140fe72342e48611078038db91337345975a312f
cfg=/vendor/etc/audio_effects.xml
current=$(sha256sum "$cfg") || abort 'Cannot verify vendor effects.'
case "${current%% *}" in
  7dc84485903fb675a8713eef62908dda0d6804de2a220902456a5ad1374176fc|d1fa1e82457469389f3c581037188418b2a89c45a08117a3f795406e1b8cf75b) ;;
  *) abort 'Unexpected audio effects. Check other audio modules.' ;;
esac
set_perm "$MODPATH/system/vendor/etc/audio_effects.xml" 0 0 0644 u:object_r:vendor_configs_file:s0 || abort 'Vendor XML labelling failed.'
set_perm "$MODPATH/system/vendor/etc/dax3_media_codecs_dolby_audio.xml" 0 0 0644 u:object_r:vendor_configs_file:s0 || abort 'Dolby codec XML labelling failed.'
set_perm "$MODPATH/system/vendor/etc/media_codecs_yupik_v1.xml" 0 0 0644 u:object_r:vendor_configs_file:s0 || abort 'Vendor codecs XML labelling failed.'
set_perm "$MODPATH/system/system_ext/bin/a52sxq-dolby-c2-service" 0 2000 0755 u:object_r:system_file:s0 || abort 'C2 service labelling failed.'
ui_print 'Installing A52Dax update to /data/app...'
pm install -r -d "$MODPATH/A52Dax-update.apk" || abort 'Failed to install A52Dax update APK.'
rm -f "$MODPATH/A52Dax-update.apk"
ui_print 'Reboot, then run Action to verify and restore the native Dolby QS tile.'
