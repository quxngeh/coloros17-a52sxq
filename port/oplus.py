import glob
import xml.etree.ElementTree as ET
import io
import os
import re
import shutil
import struct
import tempfile
import zipfile
from collections.abc import Iterable

from port.core import fsops
from port.fs import unpack_filesystem
from port.fs.ext4 import Ext4Error, Ext4Filesystem

from port.core.binary import hexpatch, patch_elf_symbol, _elf64_symbol_file_offset
from port.core.context import PatchContext
from port.core.framework import edit_framework
from port.hardware import (  # noqa: F401
    ARM32_VENDOR_HAL_DIR,
    _A52DAX_AUDIO_EFFECTS_SHA256,
    _A52DAX_DAP_UUID,
    _A52DAX_FEATURES_XML,
    _A52DAX_PRIVAPP_XML,
    _A52DAX_SYSCONFIG_XML,
    _A52SXQ_BPF_HEXPATCHES,
    _A52SXQ_DOLBY_C2_FILE_CONTEXT,
    _A52SXQ_DOLBY_C2_RC,
    _A52SXQ_DOLBY_C2_VINTF,
    _A52SXQ_ENFORCING_CIL,
    _A52SXQ_FACE_GET_MODALITY_SMALI,
    _A52SXQ_FACE_SYNC_HELPER_SMALI,
    _A52SXQ_FACE_WAS_USER_DETECTED_SMALI,
    _A52SXQ_UDFPS_HELPER_RUNNABLE_SMALI,
    _A52SXQ_UDFPS_HELPER_SMALI,
    _ARM32_RUNTIME_FILES,
    _ARM32_SYSTEM_LIBS,
    _ARM64_MOV_W0_MINUS_10,
    _ARM64_MOV_W0_ZERO,
    _BIONIC_LIBS,
    _CARRIER_CONFIG_ENTRIES,
    _IMSMEDIA_AAUDIO_TIMEOUT_PATCHES,
    _MEGVII_SETPRIO_PROLOGUE,
    _SHARED_UID_ALLOWLIST,
    _SIGNATURE_ALLOWLIST_PACKAGES,
    _a52sxq_dax_audio_effects_overlay,
    _a52sxq_dolby_c2_media_codecs,
    _a52sxq_last_smali_dir,
    _adapt_a52sxq_face_sense_to_framework,
    _check_a52sxq_sense_smali,
    _ensure_llndk_camera_metadata,
    _ensure_zygote_and_mediaserver,
    _extract_apk_v2_cert_hex,
    _extract_files_from_apex_payload,
    _extract_tethering_apex_payload,
    _find_smali,
    _install_a52sxq_dolby,
    _install_a52sxq_dolby_c2,
    _install_a52sxq_face_unlock,
    _install_a52sxq_ims_and_nfc,
    _install_arm32_vendor_hal,
    _method_block,
    _patch_a52sxq_carrier_config,
    _patch_a52sxq_face_sense,
    _patch_a52sxq_imsmedia_aaudio_timeout,
    _patch_a52sxq_libui_fod_usage,
    _patch_a52sxq_usb_init,
    _patch_bluetooth_ldac,
    _patch_megvii_thread_priority,
    _patch_megvii_worker_affinity,
    _patch_shared_uid_allowlist,
    _patch_signature_permission_allowlist,
    _prepare_a52sxq_bpf_compat,
    _remove_stale_profiles,
    _replace_method_body,
    _resolve_bcond_drift,
)

# OnePlus 15 (24863) hardware-specific overlays and feature flags that break
# display geometry, haptics, or VRR on generic GSI target devices.
_OP15_DISPLAY_OVERLAYS = (
    "android_framework_res_overlay.display.product.24863.apk",
    "oplus_framework_res_overlay.display.product.24863.apk",
)

_DISABLE_FEATURES_BY_FILE = {
    "etc/permissions/oplus.product.display_features.xml": (
        "oplus.software.display.origin_roundcorner_support",
        "oplus.software.display.screen_select",
        "oplus.software.display.screen_heteromorphism",
        "oplus.software.display.oha_support",
        # Colour-mode palette is inert on this panel: the OPLUS bridge sets
        # mCurrentColorMode, but the Samsung QTI display HAL never advertises
        # the requested dataspace/intent, so SF logs "map unknown (DCI-P3
        # sRGB Full range)... to default color mode" and falls back to
        # NATIVE. wcg_2.0_support stays: the wide-colour path does work.
        "oplus.software.display.colormode_support",
        "oplus.software.display.cinema_mode_support",
        "oplus.software.display.colorful_mode_support",
        "oplus.software.display.colormode_calibrate_support",
        # Adaptive tone needs a proximity/dual-ALS feed
        # (proximity_sensor_support_for_intelligent_color_temperature);
        # the A52s has neither sensor, so the toggle could never act.
        "oplus.software.display.intelligent_color_temperature_support",
    ),
    "etc/permissions/oplus.feature.android.xml": (
        "oplus.software.vibrator_qcom_lmvibrator",
        "oplus.software.vibrator_lmvibrator",
        "oplus.software.vibrator_richctap",
        "oplus.hardware.vibrator_oplus_v1",
        "oplus.software.vibration_keyboard_convert",
        "oplus.hardware.vibrator_xlinear_type",
        "oplus.hardware.vibrator_style_switch",
        "oplus.software.vibrator_luxunvibrator",
    ),
    "etc/permissions/com.oppo.features_allnet_android.xml": (
        "oplus.software.vibrator_qcom_lmvibrator",
    ),
    "etc/permissions/oplus.product.feature_multimedia_unique.xml": (
        "oplus.software.audio.haptic_channel_support",
        "oplus.software.haptic_vibrator_v1.support",
        "oplus.software.video.sr_support",
        "oplus.software.video.osie_support",
        # Keep the refresh-rate page, but omit the donor's synthetic Auto entry.
        "oplus.software.display.refreshrate_default_smart",
        # The A52s panel has a single 1080p resolution; the OP15's
        # resolution-switch section is inert here, so hide it.
        "oplus.software.display.resolution_switch_support",
        "oplus.software.app_resolution_switch",
        "oplus.software.display.resolution_switch_disableauto_support",
    ),
}

_DISABLE_STD_FEATURES_BY_FILE = {
    "etc/permissions/oplus.product.feature_video_unique.xml": (
        "oplus.software.video.sr_support",
        "oplus.software.video.osie_support",
    ),
}

_OPLUS_PERF_INIT_HAL_SYM = (
    "_ZN6vendor5oplus8hardware11performance"
    "26OplusPerformanceController7initHalEv"
)

_STRIP_PROP_PREFIXES = (
    "persist.sys.force_sw_gles=",
    "dalvik.vm.heapsize=",
    "ro.sf.lcd_density=",
    "ro.oplus.sys.unirender.composeuni.enable=",
    "persist.sys.unirender.composeuni.enable=",
    "persist.sys.altair.composeuni.enable=",
    "ro.display.underscreen.lightsensor.",
    "ro.oplus.haptic.lra_",
    "ro.audio.spatializer_type=",
    "ro.audio.ihaladaptervendorextension_enabled=",
    "ro.oplus.audio.effect.type=",
    "ro.oplus.audio.product.para=",
    "ro.oplus.audio.holo_audio_version=",
    "ro.oplus.audio.support.stepless_volume=",
    "ro.oplus.audio.aidl_volume=",
    "ro.oplus.audio.game_low_latency=",
    "ro.oplus.audio.support.low_latency_game=",
    "ro.oplus.audio.support.low_latency_game_effect=",
    "ro.oplus.audio.support.low_latency_game_effect.show_ui=",
    "ro.oplus.audio.effect.speaker_geq=",
    "ro.oplus.audio.voip_record_white_app_support=",
    "ro.product.vendor.",
    "ro.product.odm.",
    "ro.vendor.build.",
    "ro.odm.build.",
)

_COLOR_MODE_THROW_RE = re.compile(
    r"^(    :cond_\d+\n)"
    r"    new-instance v0, Ljava/lang/IllegalArgumentException;\n"
    r".*?"
    r'    const-string v2, "Invalid colorMode: "\n'
    r".*?"
    r"    throw v0\n"
    r"(\.end method)",
    re.M | re.S,
)

_WAIT_FOR_SERVICE = (
    "Landroid/os/ServiceManager;->waitForService"
    "(Ljava/lang/String;)Landroid/os/IBinder;"
)
_WAIT_FOR_DECLARED_SERVICE = (
    "Landroid/os/ServiceManager;->waitForDeclaredService"
    "(Ljava/lang/String;)Landroid/os/IBinder;"
)
_CHECK_SERVICE = (
    "Landroid/os/ServiceManager;->checkService"
    "(Ljava/lang/String;)Landroid/os/IBinder;"
)
_KEEP_WAIT_SERVICES = {"installd", "cotaservice"}


def get_display_name(ctx: PatchContext) -> str | None:
    version = ctx.partition_prop("system").get_value(
        "ro.build.version.oplusrom"
    )
    if not version:
        return None
    version = version.split("V")[1]
    names = {
        "coloros": "ColorOS",
        "realmeui": "RealmeUI",
        "oxygenos": "OxygenOS",
    }
    return f"{names[ctx.rom_type]} [{version}]"


def patch_binder_monitor(ctx: PatchContext) -> None:
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        ctx.log("Skipping oplus binder monitor patch: no system_ext")
        return

    path = os.path.join(system_ext, "lib64", "liboplusbindermonitor.so")

    # cbnz x20, #0x18; mov w0, #0x40  ->  mov w0, #0x38
    # (purpose of the patch is no longer known)

    hexpatch(ctx, path, "D40000B500088052", "D40000B500078052")


def _patch_surfaceflinger_hwc(ctx: PatchContext) -> None:
    # OxygenOS 17 surfaceflinger sends an OPPO-specific HIDL HWC command
    # (0x8000000) that standard composer@2.4 HALs reject with BAD_PARAMETER,
    # leaving the display stuck on splash. Return early from that helper.
    sf = os.path.join(ctx.system_root(), "bin", "surfaceflinger")
    hexpatch(
        ctx,
        sf,
        "3F2303D5FD7BBEA9F44F01A9FD030091F303012A41008052F40300AAEB170094",
        "C0035FD6FD7BBEA9F44F01A9FD030091F303012A41008052F40300AAEB170094",
    )
    # It also writes composer 2.4 SET_LAYER_GENERIC_METADATA (0x40e0000) for
    # wide-colour/HDR content (e.g. Facebook). The a52sxq (PixelOS) SDM can't
    # parse it ("failed to parse command 0x40e0000, length 19"), every later
    # present fails NOT_VALIDATED and the whole screen freezes. Return from the
    # command writer (its only caller ignores the result).
    hexpatch(
        ctx,
        sf,
        "3F2303D5FD7BBCA9F70B00F9F65702A9F44F03A9FD030091F30300AAE00301AA",
        "C0035FD6FD7BBCA9F70B00F9F65702A9F44F03A9FD030091F30300AAE00301AA",
    )


def _patch_inputflinger_powerkey(ctx: PatchContext) -> None:
    # android::saupwkProcessKey in lib_inputflingerEx.so blocks InputReader
    # for ~75s on every KEY_POWER press calling AServiceManager_getService for
    # OPPO's absent IOplusProject HAL, triggering Watchdog soft-reboots.
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    path = os.path.join(system_ext, "lib64", "lib_inputflingerEx.so")
    process_patched = patch_elf_symbol(
        ctx, path, "_ZN7android16saupwkProcessKeyEib", "C0035FD6"
    )
    patch_elf_symbol(ctx, path, "_ZN7android12saupwkIMInitEv", "C0035FD6")
    if not process_patched:
        hexpatch(
            ctx,
            path,
            "3F2303D5FF8301D1FD7B03A9F52300F9F44F05A9FDC30091",
            "C0035FD6FF8301D1FD7B03A9F52300F9F44F05A9FDC30091",
        )


def _patch_oplus_performance_hal(ctx: PatchContext) -> None:
    # OplusPerformanceController::initHal() calls blocking
    # AServiceManager_getService("vendor.oplus.hardware.performance.IPerformance/default")
    # without caching failure, stalling mediaserver/audioserver/livepicker by
    # 5-15s on every ringtone, audio track, or video codec start on non-Oplus
    # vendors. Patch initHal() to immediately return false (mov w0, #0; ret).
    system = ctx.system_root()
    targets = [
        os.path.join(system, "lib64", "liboplusvideoboostservice.so"),
        os.path.join(system, "lib64", "oplus_performance_shared.so"),
    ]
    system_ext = ctx.partition_dirs.get("system_ext")
    if system_ext:
        targets.append(
            os.path.join(system_ext, "lib64", "libaudioclientextimpl.so")
        )
    lib_dirs = [os.path.join(system, "lib64")]
    if system_ext:
        lib_dirs.append(os.path.join(system_ext, "lib64"))
    symbol_bytes = _OPLUS_PERF_INIT_HAL_SYM.encode("ascii")
    for lib_dir in lib_dirs:
        for path in glob.glob(os.path.join(lib_dir, "*.so")):
            if path in targets:
                continue
            try:
                with open(path, "rb") as f:
                    if symbol_bytes not in f.read():
                        continue
            except OSError:
                continue
            targets.append(path)

    for path in targets:
        patch_elf_symbol(
            ctx, path, _OPLUS_PERF_INIT_HAL_SYM, "00008052C0035FD6"
        )


# Kernel 4.14 (Xiaomi Mi A3 / laurel_sprout) compatibility patches for Android 17
# com.android.tethering APEX binaries. Generated at build time from the ROM's own
# tethering APEX and bind-mounted only on ro.product.vendor.device=laurel_sprout
# via init.laurel_sprout.rc so newer-kernel GSI targets remain untouched.
_LAUREL_BPF_HEXPATCHES = {
    "bin/netbpfload": (
        "bin/netbpfload_laurel",
        0o755,
        (
            # Skip fstat().st_dev check ("file %s is on device %llu, while we are on
            # device %llu") which fails only because netbpfload is bind-mounted from
            # /system rather than residing on the /apex/com.android.tethering block dev.
            (
                "258340f99f0005eb41210054e11b40f93ffc00f1",
                "258340f99f0005eb1f2003d5e11b40f93ffc00f1",
            ),
            # Bypass hardcoded Android V+/25Q2/25Q4/26Q3 minimum kernel & LTS version
            # checks (4.19/5.4/5.10/5.15) while keeping all real BPF/BTF checks intact.
            (
                "bf2303d5c0035fd6690800d01f4910712971443948010054",
                "bf2303d5c0035fd6730800d0cb0000142971443948010054",
            ),
        ),
        None,
    ),
    "lib64/libnetd_updatable.so": (
        "lib64/libnetd_updatable_laurel.so",
        0o644,
        (
            # Bypass kernel < 4.19 and < 5.4 version gates in libnetd_updatable
            (
                "780000f01f491071c808005408b3403988080036",
                "780000f01f4910714600001408b3403988080036",
            ),
            (
                "687e12531f010571e81c0054680000f008714039",
                "687e12531f010571e7000014680000f008714039",
            ),
            # Skip 4.19+ cgroup_skb (prog_netd_{egress,ingress}_stats) attach & self-test;
            # 4.14 uses the loaded xtbpf, schedact_ingress_account, and cgroupsock progs.
            (
                "e0030391e60a009400e4006fc0ffffb000e43291",
                "e0030391e60a009438050014c0ffffb000e43291",
            ),
        ),
        None,
    ),
    "lib64/libservice-connectivity.so": (
        "lib64/libservice-connectivity_laurel.so",
        0o644,
        (
            # Ignore missing 5.8+ map_netd_local_net_note_op_ringbuf in
            # LocalNetEventHandler::GetRingbuf() instead of aborting system_server.
            (
                "e0000094e82340b9e8010035480000b008fd42f9",
                "e0000094e82340b91f2003d5480000b008fd42f9",
            ),
        ),
        # Stub LoopbackEventHandler::Start() -> return 0 (no 5.8+ netd ringbuf map)
        "_ZN7android3net12eventpolling20LoopbackEventHandler5StartEv",
    ),
}


def _set_prop_clean(path: str, key: str, value: str) -> None:
    if not os.path.isfile(path):
        return
    fsops.drop_lines(path, rf"^{re.escape(key)}=")
    fsops.append_text(path, f"{key}={value}")


def _partition_build_prop(ctx: PatchContext, partition: str) -> str | None:
    partition_dir = ctx.partition_dirs.get(partition)
    if not partition_dir:
        return None
    for rel_path in ("build.prop", os.path.join("etc", "build.prop")):
        path = os.path.join(partition_dir, rel_path)
        if os.path.isfile(path):
            return path
    return None


# Same stock build as the fingerprint in the bundled vendor/odm images.
_A52SXQ_INCREMENTAL = "A528BXXUAGXK8"
_A52SXQ_IDENTITY_PROPS = {
    "ro.product.brand": "samsung",
    "ro.product.manufacturer": "samsung",
    "ro.product.model": "SM-A528B",
    "ro.product.name": "a52sxqxx",
    "ro.product.device": "a52sxq",
    "ro.build.product": "a52sxq",
    "ro.build.flavor": "a52sxqxx-user",
    "ro.build.fingerprint": (
        "samsung/a52sxqxx/a52sxq:11/RP1A.200720.012/"
        f"{_A52SXQ_INCREMENTAL}:user/release-keys"
    ),
    "ro.build.description": (
        f"a52sxqxx-user 11 RP1A.200720.012 {_A52SXQ_INCREMENTAL} release-keys"
    ),
    "ro.build.version.incremental": _A52SXQ_INCREMENTAL,
}
_PARTITION_PRODUCT_PROP_RE = re.compile(
    r"^(ro\.product\.(?:system|system_ext|product|bootimage)\."
    r"(brand|manufacturer|model|name|device))=.*$",
    re.M,
)
_PARTITION_FINGERPRINT_RE = re.compile(
    r"^(ro\.(?:system|system_ext|product|bootimage)\.build\.fingerprint)="
    r"[^/\n]+/[^/\n]+/[^:\n]+:",
    re.M,
)


def _apply_a52sxq_identity(ctx: PatchContext) -> None:
    """Identify as the Samsung phone this is, not as the OnePlus donor.

    Oplus apps still see OnePlus, see _patch_a52sxq_oplus_brand. The ColorOS
    version props (ro.build.display.*, ro.build.version.ota) stay the donor's.
    Partition fingerprints keep the donor's build number: PackageManager
    detects a system update by comparing them.
    """
    forced = [os.path.join(ctx.system_root(), "build.prop")]
    my_manifest_prop = _partition_build_prop(ctx, "my_manifest")
    if my_manifest_prop:
        forced.append(my_manifest_prop)
    for path in forced:
        for key, value in _A52SXQ_IDENTITY_PROPS.items():
            _set_prop_clean(path, key, value)

    paths = list(forced)
    for partition in ctx.partition_dirs:
        if partition not in ("system", "vendor", "odm"):
            paths.append(_partition_build_prop(ctx, partition))
    for path in dict.fromkeys(paths):
        if not path or not os.path.isfile(path):
            continue
        with open(path, errors="surrogateescape", newline="") as f:
            text = f.read()
        new_text = _PARTITION_PRODUCT_PROP_RE.sub(
            lambda m: (
                f"{m[1]}={_A52SXQ_IDENTITY_PROPS['ro.product.' + m[2]]}"
            ),
            text,
        )
        new_text = _PARTITION_FINGERPRINT_RE.sub(
            r"\1=samsung/a52sxqxx/a52sxq:", new_text
        )
        if new_text != text:
            with open(path, "w", errors="surrogateescape", newline="") as f:
                f.write(new_text)
    ctx.log("Device identity: samsung SM-A528B (a52sxq)")


def _apply_a52sxq_device_info(ctx: PatchContext) -> None:
    system_prop = os.path.join(ctx.system_root(), "build.prop")
    my_product_prop = _partition_build_prop(ctx, "my_product")
    my_manifest_prop = _partition_build_prop(ctx, "my_manifest")

    screenhole_paths = [system_prop]
    if my_product_prop:
        screenhole_paths.append(my_product_prop)
    display_props = {
        "ro.oplus.display.screenhole.positon": "512,32:568,88",
        "persist.oplus.display.vrr": "0",
        "persist.oplus.display.vrr.adfr": "0",
        "persist.oplus.display.vrr.adfr.ept": "false",
        "persist.oplus.display.vrr.pdfr": "0",
        "debug.sf.oplus_display_trace.enable": "0",
        # Fixed 120 Hz: content-detection frame-rate overrides caused constant
        # 60<->120 mode switches and missed HWC frames on the S6E3FC3 panel.
        "ro.surface_flinger.enable_frame_rate_override": "false",
        "ro.surface_flinger.use_content_detection_for_refresh_rate": "false",
        "ro.surface_flinger.use_adpf_cpu_hint": "true",
        "vendor.fingerprint.aidl.support": "1",
        "persist.sys.block.fingerprint": "false",
        "persist.vendor.fingerprint.sensor_type": "optical",
        "persist.vendor.fingerprint.optical.iconlocation": "263",
        "persist.vendor.fingerprint.optical.iconsize": "238",
        # Centre + radius of the ET713 sensor; A52sxqUdfpsHelper reads this to
        # place the optical spot and to size its touch hit-test.
        "ro.vendor.fingerprint.sensor_location": "540|2137|119",
    }
    for path in dict.fromkeys(screenhole_paths):
        for key, value in display_props.items():
            _set_prop_clean(path, key, value)

    market_specs = {
        "ro.vendor.oplus.market.name": "Galaxy A52s 5G",
        "ro.vendor.oplus.market.enname": "Galaxy A52s 5G",
        "ro.product.marketname": "Galaxy A52s 5G",
        "ro.product.oplus.cpuinfo": "Snapdragon 778G 5G",
        "ro.product.cpuinfo": "Snapdragon 778G 5G",
        "ro.product.batterycapacity": "4500",
        "ro.product.screensize": "6.5",
        "ro.oplus.display.screenSizeInches.primary": "6.5",
        "ro.product.frontcamera": "32MP",
        "ro.product.backcamera": "64MP + 12MP + 5MP + 5MP",
        "ro.vendor.oplus.camera.frontCamSize": "32MP",
        "ro.vendor.oplus.camera.backCamSize": "64MP + 12MP + 5MP + 5MP",
    }
    spec_paths = [system_prop]
    if my_manifest_prop:
        spec_paths.append(my_manifest_prop)
    for path in dict.fromkeys(spec_paths):
        for key, value in market_specs.items():
            _set_prop_clean(path, key, value)

    my_stock_dir = ctx.partition_dirs.get("my_stock")
    if my_stock_dir:
        mydevices_perm_xml = os.path.join(
            my_stock_dir,
            "etc",
            "permissions",
            "privapp-permissions-oplus-product.xml",
        )
        if os.path.isfile(mydevices_perm_xml):
            with open(mydevices_perm_xml, "r", encoding="utf-8", newline="") as f:
                perm_text = f.read()
            pkg_tag = '<privapp-permissions package="com.heytap.mydevices">'
            assistant_perm = '<permission name="com.oplus.permission.safe.ASSISTANT"/>'
            pkg_idx = perm_text.find(pkg_tag)
            if pkg_idx != -1:
                close_idx = perm_text.find("</privapp-permissions>", pkg_idx)
                if close_idx != -1 and assistant_perm not in perm_text[pkg_idx:close_idx]:
                    newline = "\r\n" if "\r\n" in perm_text else "\n"
                    insert_str = f"\t\t{assistant_perm}{newline}\t"
                    perm_text = (
                        perm_text[:close_idx].rstrip("\t")
                        + insert_str
                        + perm_text[close_idx:]
                    )
                    with open(mydevices_perm_xml, "w", encoding="utf-8", newline="") as f:
                        f.write(perm_text)
                    ctx.log(
                        "privapp-permissions: granted ASSISTANT to com.heytap.mydevices"
                    )

    my_product_dir = ctx.partition_dirs.get("my_product")
    if my_product_dir:
        features_xml = os.path.join(
            my_product_dir,
            "etc",
            "permissions",
            "com.oppo.features_allnet_android.xml",
        )
        if os.path.isfile(features_xml):
            fsops.drop_lines(
                features_xml, "oppo.back.touch.fingerprint.sensor"
            )
        # Do not advertise the removed OPLUS AudioEffectCenter to Settings.
        for name, features in (
            ("oplus.product.features_audiox.xml", (
                "oplus.software.audio.audioeffect_support",
                "oplus.software.audio.audiox_support",
            )),
            ("oplus.product.feature_multimedia_unique.xml", (
                "oplus.software.audio.effect.combined",
            )),
        ):
            path = os.path.join(my_product_dir, "etc", "permissions", name)
            if os.path.isfile(path):
                for feature in features:
                    pattern = rf'<oplus-feature name="{re.escape(feature)}"\s*/>'
                    fsops.sub_lines(
                        path, pattern, f"<!-- disabled: {feature} -->"
                    )
        # dynamic_fps_switch stays declared: it is the main gate for Settings'
        # "Screen refresh rate" page (SysFeatureUtils.isSupportDynamicFpsMode).
        # Dropping it only hid the UI -- measured mode-change churn was
        # unchanged -- while it also left the refresh policy unconfigurable.
        # The 60/120 wobble is instead addressed on the SF side; the page
        # works with the panel's two modes once the donor's synthetic Auto
        # entry is omitted from the feature XMLs.

    # vendor.oplus.hardware.oplusSensor/ISensorFeature has no provider on
    # this device; declaring it makes servicemanager+init log an error
    # lookup every second.
    vintf_manifest = os.path.join(
        ctx.system_root(), "etc", "vintf", "manifest.xml"
    )
    if os.path.isfile(vintf_manifest):
        with open(vintf_manifest, "r", errors="surrogateescape") as f:
            manifest = f.read()
        new_manifest = re.sub(
            r"[ \t]*<hal format=\"aidl\">\s*"
            r"<name>vendor\.oplus\.hardware\.oplusSensor</name>.*?</hal>\n",
            "",
            manifest,
            flags=re.S,
        )
        if new_manifest != manifest:
            with open(vintf_manifest, "w", errors="surrogateescape") as f:
                f.write(new_manifest)
            ctx.log("vintf manifest: dropped oplusSensor HAL declaration")


def _prepare_laurel_bpf_compat(ctx: PatchContext) -> None:
    system = ctx.system_root()
    apex_dir = os.path.join(system, "apex")
    candidates = sorted(
        glob.glob(os.path.join(apex_dir, "*android.tethering*.apex"))
    )
    if not candidates:
        return

    with tempfile.TemporaryDirectory(prefix="tethering_bpf_") as tmp:
        payload_img = os.path.join(tmp, "apex_payload.img")
        if not _extract_tethering_apex_payload(candidates[0], payload_img):
            return

        staged: list[tuple[str, str, int]] = []
        try:
            with Ext4Filesystem(payload_img) as ext4:
                for apex_rel, (
                    sys_rel,
                    mode,
                    patches,
                    stub_sym,
                ) in _LAUREL_BPF_HEXPATCHES.items():
                    inode = ext4.lookup(apex_rel)
                    if not inode or not inode.is_file:
                        return
                    tmp_bin = os.path.join(tmp, os.path.basename(sys_rel))
                    with open(tmp_bin, "wb") as out_f:
                        ext4.write_file(inode, out_f)
                    with open(tmp_bin, "rb") as chk_f:
                        raw = chk_f.read()
                    for old_hex, _ in patches:
                        if bytes.fromhex(old_hex) not in raw:
                            return
                    for old_hex, new_hex in patches:
                        hexpatch(ctx, tmp_bin, old_hex, new_hex)
                    if stub_sym and not patch_elf_symbol(
                        ctx, tmp_bin, stub_sym, "00008052c0035fd6"
                    ):
                        return
                    staged.append(
                        (tmp_bin, os.path.join(system, sys_rel), mode)
                    )
        except (OSError, Ext4Error):
            return

        for src_path, dst_path, mode in staged:
            os.makedirs(os.path.dirname(dst_path), exist_ok=True)
            fsops.copy_file(src_path, dst_path)
            os.chmod(dst_path, mode)


def _clean_multimedia_daemon_list(ctx: PatchContext) -> None:
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    xml_path = os.path.join(system_ext, "etc", "Multimedia_Daemon_List.xml")
    if not os.path.isfile(xml_path):
        return
    with open(xml_path, "r") as f:
        text = f.read()
    text = re.sub(
        r"(<name>vendor\.media\.vpp\.(?:sr|osie)\.internal\.enable</name>\s*"
        r"<attribute>)1(</attribute>)",
        r"\g<1>0\g<2>",
        text,
    )
    text = re.sub(
        r"(<name>audioBoostEnable</name>\s*<attribute>)true(</attribute>)",
        r"\g<1>false\g<2>",
        text,
    )
    text = re.sub(
        r"<mediaserver-boost>.*?</mediaserver-boost>",
        "<mediaserver-boost>\n    </mediaserver-boost>",
        text,
        flags=re.S,
    )
    text = re.sub(
        r"<media-sched-boost>.*?</media-sched-boost>",
        "<media-sched-boost>\n    </media-sched-boost>",
        text,
        flags=re.S,
    )
    with open(xml_path, "w") as f:
        f.write(text)


# The A52s 5G has no wireless charging coil. Battery disables its reverse
# charging tile by itself once neither feature list declares support.
_A52SXQ_WIRELESS_CHARGING_FEATURES = (
    "oplus.power.onwirelesscharger.support",
    "oplus.power.wirelesschgwhenwired.support",
    "os.charge.settings.wirelesscharge.support",
    "os.charge.settings.wirelesscharging.power",
    "os.charge.settings.wirelesschargingcoil.position",
)


def _drop_wireless_charging_features(my_product: str) -> int:
    names = "|".join(map(re.escape, _A52SXQ_WIRELESS_CHARGING_FEATURES))
    pattern = re.compile(
        rf'<(?:app_feature|oplus-feature|feature)\s+name="({names})"[^>]*/>'
    )
    dropped = 0
    for sub in ("extension", "permissions"):
        for path in sorted(glob.glob(os.path.join(my_product, "etc", sub, "*.xml"))):
            with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
                text = f.read()
            text, count = pattern.subn(r"<!-- disabled: \1 -->", text)
            if count:
                with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                    f.write(text)
                dropped += count
    return dropped


def _clean_op15_overlays_and_features(ctx: PatchContext) -> None:
    my_product = ctx.partition_dirs.get("my_product")
    if not my_product:
        return

    overlay_dir = os.path.join(my_product, "overlay")
    for apk in _OP15_DISPLAY_OVERLAYS:
        fsops.rmrf(os.path.join(overlay_dir, apk))
    display_overlay_patterns = (
        "*framework_res_overlay.display.product*.apk",
        "*SystemUIResOverlay*.apk",
        "aon_framework_res_overlay.display.product.apk",
    )
    for pattern in display_overlay_patterns:
        for apk in glob.glob(os.path.join(overlay_dir, pattern)):
            ctx.log(
                f"Removing device-specific display overlay {os.path.basename(apk)}"
            )
            fsops.rmrf(apk)

    for rel_path, features in _DISABLE_FEATURES_BY_FILE.items():
        xml_path = os.path.join(my_product, rel_path)
        if not os.path.isfile(xml_path):
            continue
        for feat in features:
            pattern = rf'<oplus-feature name="{re.escape(feat)}"\s*/>'
            fsops.sub_lines(xml_path, pattern, f"<!-- disabled: {feat} -->")

    for rel_path, features in _DISABLE_STD_FEATURES_BY_FILE.items():
        xml_path = os.path.join(my_product, rel_path)
        if not os.path.isfile(xml_path):
            continue
        for feat in features:
            pattern = rf'<feature name="{re.escape(feat)}"\s*/>'
            fsops.sub_lines(xml_path, pattern, f"<!-- disabled: {feat} -->")

    dropped = _drop_wireless_charging_features(my_product)
    if dropped:
        ctx.log(f"Dropped {dropped} wireless charging feature entries")

    uni_xml = os.path.join(my_product, "etc", "sys_global_uni_render_list.xml")
    if os.path.isfile(uni_xml):
        fsops.sub_lines(
            uni_xml, r'<func_switch value="1"\s*/>', '<func_switch value="0"/>'
        )
        fsops.sub_lines(uni_xml, r'enable="1"', 'enable="0"')


def _strip_conflicting_props(prop_path: str) -> None:
    if not os.path.isfile(prop_path):
        return
    for prefix in _STRIP_PROP_PREFIXES:
        fsops.drop_lines(prop_path, f"^{re.escape(prefix)}")


def _clean_stock_system_props(ctx: PatchContext) -> None:
    system_prop = ctx.partition_prop("system")
    if system_prop and os.path.isfile(system_prop.path):
        bad_stock_lines = (
            r"^persist\.sys\.force_sw_gles=1$",
            r"^dalvik\.vm\.heapsize=36m$",
            r"^dalvik\.vm\.extra-opts=",
            r"^dalvik\.vm\.madvise\.(?:odexfile|vdexfile)\.size=104857600$",
            r"^ro\.sf\.lcd_density=560$",
        )
        for pat in bad_stock_lines:
            fsops.drop_lines(system_prop.path, pat)

    my_stock_prop = _partition_build_prop(ctx, "my_stock")
    if my_stock_prop and os.path.isfile(my_stock_prop):
        fsops.drop_lines(
            my_stock_prop,
            r"^dalvik\.vm\.madvise\.(?:odexfile|vdexfile)\.size=104857600$",
        )

    # traced crashloops on vsock://-1:2010 (no vsock on this kernel).
    product_prop = ctx.partition_prop("product")
    if product_prop and os.path.isfile(product_prop.path):
        fsops.drop_lines(product_prop.path, r"^traced\.relay_producer_port=")

    system_ext_prop = ctx.partition_prop("system_ext")
    if system_ext_prop and os.path.isfile(system_ext_prop.path):
        fsops.set_props(
            system_ext_prop.path,
            "ro.audio.ihaladaptervendorextension_enabled",
            "false",
        )
        # ColorOS profiling/diag daemons with no backend on this device:
        # horae + midasd spam logcat, ostatsd/ostats_pullerd/ostats_tpd poll
        # stats sockets that never appear, and the A2DP snooplog filter
        # costs CPU on every BT packet.
        for key, value in (
            ("persist.sys.horae.enable", "0"),
            ("persist.sys.midasd.enable", "0"),
            ("persist.sys.ostatsd.enable", "0"),
            ("persist.sys.ostats_pullerd.enable", "0"),
            ("persist.sys.ostats_tpd.enable", "0"),
            (
                "persist.bluetooth.snooplogfilter.profiles.a2dp.enabled",
                "false",
            ),
        ):
            if not fsops.set_props(system_ext_prop.path, key, value):
                fsops.append_text(system_ext_prop.path, f"{key}={value}")


def _stub_void_method(text: str, signature: str) -> tuple[str, bool]:
    pat = re.compile(
        rf"^(\.method [^\n]*{re.escape(signature)}\n)"
        r".*?"
        r"(\.end method)",
        re.M | re.S,
    )

    def repl(match: re.Match[str]) -> str:
        return (
            f"{match.group(1)}"
            "    .locals 0\n\n"
            "    return-void\n"
            f"{match.group(2)}"
        )

    new_text, count = pat.subn(repl, text, count=1)
    return new_text, count > 0


def _replace_wait_for_service(root: str) -> bool:
    changed = False
    call_re = re.compile(
        r'(const-string [vp]\d+, "([^"]+)"\n(?:\s*\n)*'
        r"\s*invoke-static \{[vp]\d+\}, )" + re.escape(_WAIT_FOR_SERVICE)
    )
    wait_calls = (_WAIT_FOR_SERVICE, _WAIT_FOR_DECLARED_SERVICE)
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            if not name.endswith(".smali"):
                continue
            path = os.path.join(dirpath, name)
            with open(path, "r") as f:
                text = f.read()
            if not any(call in text for call in wait_calls):
                continue

            if any(f'"{svc}"' in text for svc in _KEEP_WAIT_SERVICES):

                def repl(match: re.Match[str]) -> str:
                    if match.group(2) in _KEEP_WAIT_SERVICES:
                        return match.group(0)
                    return match.group(1) + _CHECK_SERVICE

                new_text = call_re.sub(repl, text)
            else:
                new_text = text.replace(_WAIT_FOR_SERVICE, _CHECK_SERVICE)
                new_text = new_text.replace(
                    _WAIT_FOR_DECLARED_SERVICE, _CHECK_SERVICE
                )

            if new_text != text:
                with open(path, "w") as f:
                    f.write(new_text)
                changed = True
    return changed


def _stub_void_method_overloads(
    text: str, method_name: str
) -> tuple[str, bool]:
    pat = re.compile(
        rf"^(\.method [^\n]*\b{re.escape(method_name)}\([^)\n]*\)V\n)"
        r".*?"
        r"^\.end method",
        re.M | re.S,
    )

    def repl(match: re.Match[str]) -> str:
        return f"{match.group(1)}    .locals 0\n\n    return-void\n.end method"

    new_text, count = pat.subn(repl, text)
    return new_text, count > 0


def _replace_constants_in_method(
    text: str, method_name: str, old_value: str, new_value: str
) -> tuple[str, bool]:
    pat = re.compile(
        rf"^\.method [^\n]*{re.escape(method_name)}\([^)\n]*\)[^\n]*\n"
        r".*?"
        r"^\.end method",
        re.M | re.S,
    )
    match = pat.search(text)
    if not match:
        return text, False
    block = match.group(0)
    new_block, count = re.subn(
        rf"(const/(?:4|16) v\d+, ){re.escape(old_value)}\b",
        rf"\g<1>{new_value}",
        block,
    )
    if not count:
        return text, False
    return text[: match.start()] + new_block + text[match.end() :], True


def _smali_field_type(text: str, field_name: str, default: str) -> str:
    match = re.search(
        rf"^\.field [^\n]*{re.escape(field_name)}:([^\s=]+)",
        text,
        re.M,
    )
    return match.group(1) if match else default


def _battery_helpers_smali(class_type: str, fields: dict[str, str]) -> str:
    def field(name: str) -> str:
        return f"{class_type}->{name}:{fields[name]}"

    def put_op(name: str) -> str:
        return "iput-boolean" if fields[name] == "Z" else "iput"

    notify = field("mBatteryNotifyCode")
    voltage = field("mChargerVoltage")
    fast_charger = field("mChargeFastCharger")
    technology = field("mChargerTechnology")
    fast_type = field("mFastChgType")
    wattage = field("mChargeWattage")
    cpa_wattage = field("mCPAChargeWattage")
    pps_ing = field("mPPSChgIng")
    pps_wattage = field("mPPSChgPowerWattage")
    fast_charger_put = put_op("mChargeFastCharger")
    pps_ing_put = put_op("mPPSChgIng")
    return f"""
.field private static sLastChargeCap:I = -0x1

.method private static readSysfsTrimmed(Ljava/lang/String;)Ljava/lang/String;
    .locals 3

    const-string v0, ""

    :try_start_0
    const/4 v1, 0x0

    new-array v1, v1, [Ljava/lang/String;

    invoke-static {{p0, v1}}, Ljava/nio/file/Paths;->get(Ljava/lang/String;[Ljava/lang/String;)Ljava/nio/file/Path;

    move-result-object v1

    invoke-static {{v1}}, Ljava/nio/file/Files;->readAllBytes(Ljava/nio/file/Path;)[B

    move-result-object v1

    new-instance v2, Ljava/lang/String;

    invoke-direct {{v2, v1}}, Ljava/lang/String;-><init>([B)V

    invoke-virtual {{v2}}, Ljava/lang/String;->trim()Ljava/lang/String;

    move-result-object v0
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :catch_0

    :catch_0
    return-object v0
.end method

.method private static getSamsungChargeTier()I
    .locals 2

    const-string v0, "/sys/class/power_supply/battery/hv_charger_status"

    invoke-static {{v0}}, {class_type}->readSysfsTrimmed(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    const-string v1, "3"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier2

    const-string v1, "4"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier2

    const-string v0, "/sys/class/power_supply/battery/online"

    invoke-static {{v0}}, {class_type}->readSysfsTrimmed(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    const-string v1, "27"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier2

    const-string v1, "35"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier2

    const-string v0, "/sys/class/power_supply/battery/hv_charger_status"

    invoke-static {{v0}}, {class_type}->readSysfsTrimmed(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    const-string v1, "1"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier1

    const-string v1, "2"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier1

    const/4 v0, 0x0

    return v0

    :cond_tier2
    const/4 v0, 0x2

    return v0

    :cond_tier1
    const/4 v0, 0x1

    return v0
.end method

.method private mysticPatchBatteryStateLocked(I)V
    .locals 2

    const/4 v0, 0x0

    iput v0, p0, {notify}

    if-nez p1, :cond_plugged

    iput v0, p0, {voltage}

    goto :cond_clear_fast

    :cond_plugged
    const/16 v0, 0x1388

    iput v0, p0, {voltage}

    invoke-static {{}}, {class_type}->getSamsungChargeTier()I

    move-result v0

    const/4 v1, 0x2

    if-eq v0, v1, :cond_tier2

    const/4 v1, 0x1

    if-eq v0, v1, :cond_tier1

    :cond_clear_fast
    const/4 v0, 0x0

    {fast_charger_put} v0, p0, {fast_charger}

    iput v0, p0, {technology}

    iput v0, p0, {fast_type}

    iput v0, p0, {wattage}

    iput v0, p0, {cpa_wattage}

    {pps_ing_put} v0, p0, {pps_ing}

    iput v0, p0, {pps_wattage}

    goto :cond_mystic_sync

    :cond_tier2
    const/4 v0, 0x1

    {fast_charger_put} v0, p0, {fast_charger}

    const/4 v0, 0x3

    iput v0, p0, {technology}

    const/4 v0, 0x2

    iput v0, p0, {fast_type}

    const/16 v0, 0x19

    iput v0, p0, {wattage}

    iput v0, p0, {cpa_wattage}

    const/4 v1, 0x1

    {pps_ing_put} v1, p0, {pps_ing}

    iput v0, p0, {pps_wattage}

    goto :cond_mystic_sync

    :cond_tier1
    const/4 v0, 0x1

    {fast_charger_put} v0, p0, {fast_charger}

    iput v0, p0, {technology}

    iput v0, p0, {fast_type}

    const/16 v0, 0xf

    iput v0, p0, {wattage}

    iput v0, p0, {cpa_wattage}

    const/4 v1, 0x0

    {pps_ing_put} v1, p0, {pps_ing}

    iput v1, p0, {pps_wattage}

    goto :cond_mystic_sync

    :cond_mystic_sync
    invoke-direct {{p0}}, {class_type}->mysticSyncSamsungChargeLimitLocked()V

    return-void
.end method

.method private static mysticWriteChargeCap(Ljava/lang/String;)V
    .locals 3

    :try_start_0
    new-instance v0, Ljava/io/FileOutputStream;

    const-string v1, "/sys/class/power_supply/battery/batt_full_capacity"

    invoke-direct {{v0, v1}}, Ljava/io/FileOutputStream;-><init>(Ljava/lang/String;)V

    invoke-virtual {{p0}}, Ljava/lang/String;->getBytes()[B

    move-result-object v1

    invoke-virtual {{v0, v1}}, Ljava/io/FileOutputStream;->write([B)V

    invoke-virtual {{v0}}, Ljava/io/FileOutputStream;->close()V
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :catch_0

    :catch_0
    return-void
.end method

.method private mysticSyncSamsungChargeLimitLocked()V
    .locals 4

    :try_start_0
    iget-object v0, p0, {class_type}->mContext:Landroid/content/Context;

    if-eqz v0, :cond_ret

    invoke-virtual {{v0}}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "regular_charge_protection_switch"

    const/4 v2, 0x0

    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v1

    if-nez v1, :cond_have_enabled

    const-string v1, "charge_protection_switch"

    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v1

    :cond_have_enabled
    if-nez v1, :cond_enabled

    const/4 v0, 0x0

    goto :cond_sync_cap

    :cond_enabled
    const-string v1, "regular_charge_battery_level"

    const/16 v2, 0x50

    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v0

    const/16 v1, 0x3c

    if-ge v0, v1, :cond_cap_done

    const/16 v0, 0x50

    :cond_cap_done
    :cond_sync_cap
    sget v1, {class_type}->sLastChargeCap:I

    if-eq v1, v0, :cond_ret

    sput v0, {class_type}->sLastChargeCap:I

    invoke-static {{v0}}, Ljava/lang/String;->valueOf(I)Ljava/lang/String;

    move-result-object v1

    invoke-static {{v1}}, {class_type}->mysticWriteChargeCap(Ljava/lang/String;)V

    :cond_ret
    :try_end_0
    .catchall {{:try_start_0 .. :try_end_0}} :catch_all

    return-void

    :catch_all
    return-void
.end method
"""


def _remove_icharger_log_spam(text: str) -> tuple[str, bool]:
    lines = text.splitlines(keepends=True)
    remove: set[int] = set()
    replacements: dict[int, str] = {}
    for i, line in enumerate(lines):
        if '"failed to get ICharger service"' not in line:
            continue
        reg_match = re.search(r"const-string(?:/jumbo)?\s+(v\d+),", line)
        if not reg_match:
            continue
        reg = reg_match.group(1)
        for j in range(i + 1, min(i + 7, len(lines))):
            invoke = lines[j]
            if invoke.startswith(".end method"):
                break
            if (
                "Landroid/util/Slog;->" not in invoke
                or "invoke-static" not in invoke
            ):
                continue
            regs_match = re.search(r"\{([^}]*)\}", invoke)
            if not regs_match:
                continue
            regs = [part.strip() for part in regs_match.group(1).split(",")]
            if reg not in regs:
                continue
            remove.add(i)
            remove.add(j)
            k = j + 1
            while k < len(lines) and not lines[k].strip():
                k += 1
            if k < len(lines) and lines[k].lstrip().startswith("move-result"):
                move_match = re.match(r"(\s*)move-result\s+(v\d+)", lines[k])
                if move_match:
                    replacements[k] = (
                        f"{move_match.group(1)}const/4 {move_match.group(2)}, 0x0\n"
                    )
            break
    if not remove:
        return text, False
    return "".join(
        replacements.get(i, line)
        for i, line in enumerate(lines)
        if i not in remove
    ), True


def _patch_battery_service_feature(out_dir: str, log) -> bool:
    target = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "oplus",
            "battery",
            "OplusBatteryServiceFeature.smali",
        ),
    ) or _find_smali(out_dir, "OplusBatteryServiceFeature.smali")
    if not target:
        log(
            "OplusBatteryServiceFeature.smali not found; skipping battery feature patch"
        )
        return False

    with open(target, "r") as f:
        text = f.read()
    original = text

    body = "    .locals 1\n\n    const/4 v0, 0x0\n\n    return v0"
    text, did = _replace_method_body(text, "ensureConnect()Z", body)
    if not did:
        log("ensureConnect()Z not found in OplusBatteryServiceFeature")

    for method in (
        "getPsyBatteryNotify",
        "getPsyUsbStatus",
        "getBattShortIcOtpStatus",
        "getPsyOtgOnline",
        "getBmsHeatingStatus",
    ):
        text, did = _replace_constants_in_method(text, method, "-0x1", "0x0")
        if not did:
            log(f"{method} fallback not found in OplusBatteryServiceFeature")
    text, did = _replace_constants_in_method(
        text, "getPsyBatteryShortStatus", "-0x1", "0x1"
    )
    if not did:
        log(
            "getPsyBatteryShortStatus fallback not found in OplusBatteryServiceFeature"
        )

    text, _ = _remove_icharger_log_spam(text)

    if text != original:
        with open(target, "w") as f:
            f.write(text)
        return True
    return False


def _insert_battery_patch_call(
    block: str, class_type: str
) -> tuple[str, bool]:
    call = (
        f"    invoke-direct {{p0, p2}}, {class_type}"
        "->mysticPatchBatteryStateLocked(I)V\n"
    )
    if "mysticPatchBatteryStateLocked(I)V" in block:
        return block, True

    for parameter, field_name in (
        ("p4", "mBatteryStatus"),
        ("p2", "mPlugType"),
    ):
        pattern = re.compile(
            rf"^[ \t]*iput\s+{parameter},\s*p0,\s*[^\n]*->{field_name}:I[^\n]*\n",
            re.M,
        )
        match = pattern.search(block)
        if match:
            return block[: match.end()] + call + block[match.end() :], True

    send_match = re.search(
        r"^[ \t]*invoke-[^\n]*sendAdditionalIntentLocked\(\)V[^\n]*\n",
        block,
        re.M,
    )
    if send_match:
        return block[: send_match.start()] + call + block[
            send_match.start() :
        ], True

    locals_match = re.search(r"^[ \t]*\.locals\s+\d+[^\n]*\n", block, re.M)
    if locals_match:
        return block[: locals_match.end()] + call + block[
            locals_match.end() :
        ], True

    return block, False


def _patch_oplus_battery_service(out_dir: str, log=print) -> bool:
    changed = _patch_battery_service_feature(out_dir, log)

    target = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "oplus",
            "battery",
            "OplusBatteryService.smali",
        ),
    ) or _find_smali(out_dir, "OplusBatteryService.smali")
    if not target:
        log(
            "OplusBatteryService.smali not found; skipping battery state patch"
        )
        return changed

    with open(target, "r") as f:
        text = f.read()
    original = text

    class_match = re.search(r"^\.class [^\n]* (L[^\s;]+;)", text, re.M)
    if not class_match:
        log("Could not determine OplusBatteryService class type")
        return changed
    class_type = class_match.group(1)

    field_defaults = {
        "mBatteryNotifyCode": "I",
        "mChargerVoltage": "I",
        "mChargeFastCharger": "Z",
        "mChargerTechnology": "I",
        "mFastChgType": "I",
        "mChargeWattage": "I",
        "mCPAChargeWattage": "I",
        "mPPSChgIng": "Z",
        "mPPSChgPowerWattage": "I",
    }
    missing = [
        name
        for name in field_defaults
        if not re.search(rf"^\.field [^\n]*{re.escape(name)}:", text, re.M)
    ]
    if missing:
        log(
            "OplusBatteryService fields missing; skipping state patch: "
            + ", ".join(missing)
        )
        return changed
    fields = {
        name: _smali_field_type(text, name, default)
        for name, default in field_defaults.items()
    }

    signature = "processAdditionalValuesLocked(IIII)V"
    match, _ = _method_block(text, signature)
    if not match:
        log(
            "processAdditionalValuesLocked(IIII)V not found in OplusBatteryService"
        )
        return changed

    if "mysticPatchBatteryStateLocked" not in text:
        helpers = _battery_helpers_smali(class_type, fields)
        end = text.rfind(".end class")
        if end != -1:
            text = (
                text[:end]
                + helpers
                + "\n.end class"
                + text[end + len(".end class") :]
            )
        else:
            text = text.rstrip() + "\n" + helpers

    if "mysticPatchBatteryStateLocked" not in match.group(0):
        block = match.group(0)
        new_block, inserted = _insert_battery_patch_call(block, class_type)
        if not inserted:
            log(
                "processAdditionalValuesLocked has no battery patch insertion point"
            )
        else:
            text = text[: match.start()] + new_block + text[match.end() :]

    if text != original:
        with open(target, "w") as f:
            f.write(text)
        changed = True
    return changed


def _patch_nfc_crash(ctx: PatchContext) -> None:
    apk_path = None
    for partition in ("system", "system_ext"):
        root = ctx.partition_dirs.get(partition)
        if not root:
            continue
        if partition == "system":
            root = ctx.system_root()
        candidate = os.path.join(root, "priv-app", "NfcNci", "NfcNci.apk")
        if os.path.isfile(candidate):
            apk_path = candidate
            break
    if not apk_path:
        return

    incompatible = False
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            for info in zf.infolist():
                if info.is_dir() or info.file_size > 32 * 1024 * 1024:
                    continue
                data = zf.read(info)
                if b"IOplusNfc" in data or b"NfcChipManager" in data:
                    incompatible = True
                    break
    except (OSError, zipfile.BadZipFile):
        return

    if incompatible:
        ctx.log("Removing incompatible Oplus NfcNci to prevent crash loop")
        fsops.rmrf(os.path.dirname(apk_path))


_OPLUS_OPEX_VENDOR_KEY = b"/vendor/etc/oplus_avb.pubkey"
_OPLUS_OPEX_SYSTEM_KEY = b"/system/etc/oplus_avb.pubkey"


def _fix_oplus_opex_avbkey(ctx: PatchContext) -> None:
    system = ctx.system_root()
    vendor = ctx.partition_dirs.get("vendor")

    vendor_key = (
        os.path.join(vendor, "etc", "oplus_avb.pubkey") if vendor else None
    )
    if not vendor_key or not os.path.isfile(vendor_key):
        return
    system_key = os.path.join(system, "etc", "oplus_avb.pubkey")
    fsops.copy_file(vendor_key, system_key)
    os.chmod(system_key, 0o644)
    ctx.log("Staged oplus_avb.pubkey in /system/etc for OPEX")

    targets = [os.path.join(system, "bin", "init")]
    system_ext = ctx.partition_dirs.get("system_ext")
    if system_ext:
        targets += [
            os.path.join(system_ext, "lib64", "libopex.so"),
            os.path.join(system_ext, "bin", "cotad"),
        ]
    for target in targets:
        if not os.path.isfile(target) or os.path.islink(target):
            continue
        with open(target, "rb") as f:
            data = f.read()
        if _OPLUS_OPEX_VENDOR_KEY not in data:
            continue
        data = data.replace(_OPLUS_OPEX_VENDOR_KEY, _OPLUS_OPEX_SYSTEM_KEY)
        with open(target, "wb") as f:
            f.write(data)
        ctx.log(
            "Redirected OPEX avbkey to /system/etc/oplus_avb.pubkey"
            f" in {os.path.basename(target)}"
        )


def _patch_a52sxq_vops_query(out_dir: str) -> bool:
    # Samsung has no OplusImsRadio. Mirror the missing-stub error before
    # queueRequest: the donor sends this error but never dequeues its token.
    path = _find_smali(out_dir, "com/oplus/ims/impl/OplusImsHal.smali")
    if not path:
        return False
    with open(path, encoding="utf-8") as f:
        text = f.read()
    signature = "queryVopsStatus(Landroid/os/Message;)V"
    match, _ = _method_block(text, signature)
    if not match or "->queueRequest(Lcom/oplus/ims/impl/IFRequest;)V" not in match.group(0):
        return False
    patched, changed = _replace_method_body(text, signature, '''    .locals 3

    if-eqz p1, :done
    new-instance v0, Lorg/codeaurora/ims/ImsRilException;
    const/4 v1, 0x1
    const-string v2, "RADIO_NOT_AVAILABLE"
    invoke-direct {v0, v1, v2}, Lorg/codeaurora/ims/ImsRilException;-><init>(ILjava/lang/String;)V
    const/4 v1, 0x0
    invoke-static {p1, v1, v0}, Landroid/os/AsyncResult;->forMessage(Landroid/os/Message;Ljava/lang/Object;Ljava/lang/Throwable;)Landroid/os/AsyncResult;
    invoke-virtual {p1}, Landroid/os/Message;->sendToTarget()V

    :done
    return-void''')
    if changed:
        with open(path, "w", encoding="utf-8") as f:
            f.write(patched)
    return changed


def _patch_a52sxq_ims_ext(ctx: PatchContext) -> None:
    ext = ctx.partition_dirs.get("system_ext")
    if not ext:
        return
    fw = os.path.join(ext, "framework")
    jar = os.path.join(fw, "oplus-ims-ext.jar")
    if os.path.isfile(jar) and edit_framework(jar, _patch_a52sxq_vops_query, no_debug_info=True):
        _remove_stale_profiles(jar)
        fsops.rmrf(jar + ".fsv_meta")
        fsops.rmrf(os.path.join(fw, "oat", "arm64", "oplus-ims-ext.*"))
        ctx.log("Skipped unsupported OPLUS VoPS query on a52sxq")


def _remove_a52sxq_wallet_quicklaunch(ctx: PatchContext) -> None:
    """Remove the OnePlus Wallet double-click-power quick-launch config.

    OplusWalletConfigParser only enables mWalletQuickLaunch when
    my_region/etc/extension/default_wallet_configuration.xml exists; dropping
    it (plus persist.sys.pkwallet.support=false in system.prop) keeps the
    power button double-press on the stock camera/gesture path."""
    removed = []
    for part, root in ctx.partition_dirs.items():
        if not part.startswith("my_"):
            continue
        target = os.path.join(
            root, "etc", "extension", "default_wallet_configuration.xml"
        )
        if os.path.isfile(target):
            fsops.rmrf(target)
            removed.append(part)
    if removed:
        ctx.log(
            "Removed default_wallet_configuration.xml from " + ", ".join(removed)
        )


_A52SXQ_UDFPS_HELPER_CLS = "Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;"
_A52SXQ_FP_PROVIDER_CLS = (
    "Lcom/android/server/biometrics/sensors/fingerprint/aidl/"
    "FingerprintServiceProviderExtImpl;"
)


def _inject_after_method_locals(
    text: str, signature: str, injection: str, min_locals: int = 0
):
    method_re = re.compile(
        r"(\.method public "
        + re.escape(signature)
        + r"\n    \.locals )(\d+)(\n)"
    )
    match = method_re.search(text)
    if not match:
        return text, False
    insertion_point = match.end(3)
    prefix = text[:insertion_point]
    if min_locals and int(match.group(2)) < min_locals:
        prefix = text[: match.start(2)] + str(min_locals) + match.group(3)
    new_text = prefix + injection + text[insertion_point:]
    return new_text, True


def _patch_a52sxq_udfps_bridge(out_dir: str) -> bool:
    provider = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "fingerprint",
            "aidl",
            "FingerprintServiceProviderExtImpl.smali",
        ),
    )
    udfps_helper = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "fingerprint",
            "UdfpsHelperExtImpl.smali",
        ),
    )
    if not provider or not udfps_helper:
        return False

    changed = False
    aidl_dir = os.path.dirname(provider)
    entries = [
        ("A52sxqUdfpsHelper.smali", _A52SXQ_UDFPS_HELPER_SMALI),
        (
            "A52sxqUdfpsHelper$1.smali",
            _A52SXQ_UDFPS_HELPER_RUNNABLE_SMALI,
        ),
    ]
    # Generated by a52sxq_fod/build.sh (javac/d8/baksmali); the main file
    # must exist or none of the wake classes are installed.
    fod_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "modules", "fod_wake", "smali",
    )
    wake_files = sorted(glob.glob(os.path.join(fod_dir, "A52sxqFodWake*.smali")))
    wake_main = os.path.join(fod_dir, "A52sxqFodWake.smali")
    if not os.path.isfile(wake_main):
        raise FileNotFoundError(wake_main)
    for wake_path in wake_files:
        with open(wake_path, "r") as f:
            entries.append((os.path.basename(wake_path), f.read()))
    for filename, content in entries:
        target = os.path.join(aidl_dir, filename)
        existing = None
        if os.path.isfile(target):
            with open(target, "r") as f:
                existing = f.read()
        if existing != content:
            with open(target, "w") as f:
                f.write(content)
            changed = True

    cls = _A52SXQ_FP_PROVIDER_CLS
    helper = _A52SXQ_UDFPS_HELPER_CLS
    entry_injection = (
        f"\n    iget-object v0, p0, {cls}->mContext:Landroid/content/Context;\n"
        f"\n    iget-object v1, p0, {cls}->mHandler:Landroid/os/Handler;\n"
        f"\n    iget-object v2, p0, {cls}->mScheduler:"
        "Lcom/android/server/biometrics/sensors/BiometricScheduler;\n"
        f"\n    invoke-static {{p0, v0, v1, v2}}, {helper}->ensureRegistered("
        f"{cls}Landroid/content/Context;Landroid/os/Handler;"
        "Lcom/android/server/biometrics/sensors/BiometricScheduler;)V\n"
    )

    with open(provider, "r") as f:
        text = f.read()
    # onSystemReady() is skipped when the fingerprint provider is not up yet
    # (seen after a system_server restart), and FingerprintServiceExtImpl
    # returns before the provider's authPreOperation() for keyguard clients.
    # closeFingerKeymodeIfOpen() runs ahead of that keyguard early return on
    # every authenticate, so the lock screen registers the helper too.
    # Without it only enrollment registered it, and fingerprint unlock stayed
    # dead until a finger was (re-)enrolled.
    for signature in (
        "onSystemReady()V",
        "enrollPreOperation(Landroid/os/IBinder;Ljava/lang/String;I)V",
        "authPreOperation(Landroid/os/IBinder;Ljava/lang/String;)V",
        "closeFingerKeymodeIfOpen()V",
    ):
        method_start = text.find(f".method public {signature}\n")
        if method_start == -1:
            continue
        method_end = text.find(".end method", method_start)
        if "A52sxqUdfpsHelper;->ensureRegistered" in text[method_start:method_end]:
            continue
        text, did = _inject_after_method_locals(
            text, signature, entry_injection, min_locals=3
        )
        changed = changed or did
    # Pre-light the spot as soon as enrollment starts so the first press
    # isn't captured before HBM is up.
    if f"{helper}->onEnrollStart()V" not in text:
        method_hdr = (
            ".method public enrollPreOperation(Landroid/os/IBinder;Ljava/lang/String;I)V"
        )
        start = text.find(method_hdr)
        if start != -1:
            end = text.find(".end method", start)
            body = text[start:end]
            ensure_call = (
                f"    invoke-static {{p0, v0, v1, v2}}, {helper}->ensureRegistered("
                f"{cls}Landroid/content/Context;Landroid/os/Handler;"
                "Lcom/android/server/biometrics/sensors/BiometricScheduler;)V\n"
            )
            if body.count(ensure_call) == 1:
                body = body.replace(
                    ensure_call,
                    ensure_call + f"\n    invoke-static {{}}, {helper}->onEnrollStart()V\n",
                    1,
                )
                text = text[:start] + body + text[end:]
                changed = True
    if "A52sxqUdfpsHelper;->onHalPointerDown" not in text:
        down_re = re.compile(
            r"(\.method public handleOnPointerDown\(\)Z\n.*?)"
            r"(    iput-boolean v0, p0, "
            + re.escape(cls)
            + r"->mIsTouchDownState:Z\n)",
            re.S,
        )
        match = down_re.search(text)
        if match:
            injection = (
                "\n    invoke-static {v2}, " + helper + "->onHalPointerDown("
                "Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V\n"
            )
            insert_at = match.end(2)
            text = text[:insert_at] + injection + text[insert_at:]
            changed = True

    # handleOnPointerUp: after move-result-object v1 (getCurrentClient)
    if "A52sxqUdfpsHelper;->onHalPointerUp" not in text:
        up_re = re.compile(
            r"(\.method public handleOnPointerUp\(\)Z\n.*?move-result-object v1\n)",
            re.S,
        )
        match = up_re.search(text)
        if match:
            injection = (
                "\n    invoke-static {v1}, " + helper + "->onHalPointerUp("
                "Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V\n"
            )
            insert_at = match.end(1)
            text = text[:insert_at] + injection + text[insert_at:]
            changed = True

    # Samsung's HAL does not implement the Oplus cmd-1010 transaction, so
    # ColorOS's getEnrollmentTotalTimes reads a garbage 0 and the enroll UI
    # never completes. Return the real per-finger capture count directly.
    if "cond_a52sxq_total_orig" not in text:
        total_injection = (
            "\n"
            '    const-string v0, "ro.vendor.fingerprint.type"\n'
            "\n"
            "    invoke-static {v0}, Landroid/os/SystemProperties;->get(Ljava/lang/String;)Ljava/lang/String;\n"
            "\n"
            "    move-result-object v0\n"
            "\n"
            '    const-string v1, "udfps_optical"\n'
            "\n"
            "    invoke-virtual {v1, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n"
            "\n"
            "    move-result v0\n"
            "\n"
            "    if-eqz v0, :cond_a52sxq_total_orig\n"
            "\n"
            "    const/16 v0, 0x14\n"
            "\n"
            "    return v0\n"
            "\n"
            "    :cond_a52sxq_total_orig\n"
        )
        text, did = _inject_after_method_locals(
            text,
            "getEnrollmentTotalTimes(I)I",
            total_injection,
            min_locals=2,
        )
        changed = changed or did

    # Successful authentication can retire the client before the TSP release.
    if ":cond_a52sxq_auth_not_done" not in text:
        auth_cleanup = (
            "\n    if-eqz p2, :cond_a52sxq_auth_not_done\n\n"
            "    move-object/from16 v0, p0\n\n"
            f"    iget-object v0, v0, {cls}->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;\n\n"
            f"    invoke-static {{v0}}, {helper}->cleanupAuthentication(Lcom/android/server/biometrics/sensors/BiometricScheduler;)V\n\n"
            "    :cond_a52sxq_auth_not_done\n"
        )
        text, did = _inject_after_method_locals(
            text,
            "onAuthenticated(IIILjava/util/ArrayList;)Z",
            auth_cleanup,
            min_locals=1,
        )
        changed = changed or did

    # Stale glow view / mask_brightness cleanup when a client leaves the
    # scheduler mid-touch (cancel auth, cancel enroll, enroll finished).
    if f"{helper}->forceCleanup()V" not in text:
        cleanup_injection = (
            f"\n    invoke-static {{}}, {helper}->forceCleanup()V\n"
        )
        for signature in (
            "handleCancelAuthentication(ILandroid/os/IBinder;)V",
            "handleCancelEnrollment(ILandroid/os/IBinder;)V",
        ):
            text, did = _inject_after_method_locals(
                text, signature, cleanup_injection
            )
            changed = changed or did

        enroll_done_injection = (
            "\n"
            "    if-nez p2, :cond_a52sxq_no_done\n"
            "\n"
            f"    invoke-static {{}}, {helper}->forceCleanup()V\n"
            "\n"
            "    :cond_a52sxq_no_done\n"
        )
        text, did = _inject_after_method_locals(
            text,
            "handleOnEnrollment(Landroid/hardware/fingerprint/Fingerprint;I)V",
            enroll_done_injection,
        )
        changed = changed or did

    with open(provider, "w") as f:
        f.write(text)

    # NOTE: the old UdfpsHelperExtImpl.lambda$writeLcdHighLightPath$0 hook was
    # removed on purpose: it raced the A52sxqUdfpsHelper pointer state machine
    # for mask_brightness ownership. A52sxqUdfpsHelper is now the sole owner.

    return changed


_A52SXQ_PLUS_KEY_SMALI = r""".class public Lcom/android/server/policy/A52sxqPlusKeyHelper;
.super Ljava/lang/Object;


# static fields
.field private static sChordActive:Z

.field private static sChordDownTime:J

.field private static sSwallowNextUp:Z

.field private static sVolDownDown:Z

.field private static sVolDownTime:J

.field private static sVolUpDown:Z

.field private static sVolUpTime:J


# direct methods
.method public static onKeyBeforeQueueing(Landroid/view/KeyEvent;ZIIZ)Z
    .locals 14

    move/16 v13, p2

    const/16 v0, 0x18

    if-eq v13, v0, :cond_key_ok

    const/16 v0, 0x19

    if-eq v13, v0, :cond_key_ok

    const/4 v0, 0x0

    return v0

    :cond_key_ok
    invoke-virtual {p0}, Landroid/view/KeyEvent;->getAction()I

    move-result v0

    invoke-virtual {p0}, Landroid/view/KeyEvent;->getRepeatCount()I

    move-result v1

    invoke-virtual {p0}, Landroid/view/KeyEvent;->getEventTime()J

    move-result-wide v2

    if-nez v0, :cond_not_down

    if-lez v1, :cond_no_repeat

    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    return v0

    :cond_no_repeat
    const/16 v0, 0x18

    if-eq v13, v0, :cond_set_vup

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownDown:Z

    sput-wide v2, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownTime:J

    goto :cond_chord_check

    :cond_set_vup
    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpDown:Z

    sput-wide v2, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpTime:J

    :cond_chord_check
    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpDown:Z

    if-eqz v0, :cond_false

    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownDown:Z

    if-eqz v0, :cond_false

    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    if-nez v0, :cond_false

    sget-wide v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpTime:J

    sget-wide v4, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownTime:J

    sub-long v0, v0, v4

    invoke-static {v0, v1}, Ljava/lang/Math;->abs(J)J

    move-result-wide v0

    const-wide/16 v4, 0xc8

    cmp-long v4, v0, v4

    if-gtz v4, :cond_false

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    sput-wide v2, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordDownTime:J

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sSwallowNextUp:Z

    :try_start_down
    new-instance v6, Landroid/view/KeyEvent;

    move-wide v7, v2

    move-wide v9, v2

    const/4 v11, 0x0

    const/16 v12, 0x30c

    const/4 v13, 0x0

    invoke-direct/range {v6 .. v13}, Landroid/view/KeyEvent;-><init>(JJIII)V

    invoke-static {}, Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;->getInstance()Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;

    move-result-object v7

    if-eqz v7, :cond_log_down

    move-object v8, v6

    move/16 v9, p3

    const/16 v10, 0x30c

    const/4 v11, 0x1

    move/16 v12, p4

    invoke-virtual/range {v7 .. v12}, Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;->actionInterceptKeyBeforeQueueing(Landroid/view/KeyEvent;IIZZ)I

    :cond_log_down
    const-string v0, "A52sxqPlusKey"

    const-string v1, "VolUp+VolDown -> PlusKey DOWN"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_down
    .catchall {:try_start_down .. :try_end_down} :catch_down

    goto :cond_ret_true

    :catch_down
    move-exception v0

    const-string v1, "A52sxqPlusKey"

    const-string v4, "pluskey down failed"

    invoke-static {v1, v4, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    goto :cond_ret_true

    :cond_not_down
    const/4 v4, 0x1

    if-ne v0, v4, :cond_false

    const/16 v0, 0x18

    if-eq v13, v0, :cond_clear_vup

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownDown:Z

    goto :cond_up_chord

    :cond_clear_vup
    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpDown:Z

    :cond_up_chord
    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    if-eqz v0, :cond_swallow

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sSwallowNextUp:Z

    :try_start_up
    new-instance v6, Landroid/view/KeyEvent;

    sget-wide v7, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordDownTime:J

    move-wide v9, v2

    const/4 v11, 0x1

    const/16 v12, 0x30c

    const/4 v13, 0x0

    invoke-direct/range {v6 .. v13}, Landroid/view/KeyEvent;-><init>(JJIII)V

    invoke-static {}, Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;->getInstance()Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;

    move-result-object v7

    if-eqz v7, :cond_log_up

    move-object v8, v6

    move/16 v9, p3

    const/16 v10, 0x30c

    const/4 v11, 0x0

    move/16 v12, p4

    invoke-virtual/range {v7 .. v12}, Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;->actionInterceptKeyBeforeQueueing(Landroid/view/KeyEvent;IIZZ)I

    :cond_log_up
    const-string v0, "A52sxqPlusKey"

    const-string v1, "VolUp+VolDown -> PlusKey UP"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_up
    .catchall {:try_start_up .. :try_end_up} :catch_up

    goto :cond_ret_true

    :catch_up
    move-exception v0

    const-string v1, "A52sxqPlusKey"

    const-string v4, "pluskey up failed"

    invoke-static {v1, v4, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    :cond_ret_true
    const/4 v0, 0x1

    return v0

    :cond_swallow
    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sSwallowNextUp:Z

    if-eqz v0, :cond_false

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sSwallowNextUp:Z

    const/4 v0, 0x1

    return v0

    :cond_false
    const/4 v0, 0x0

    return v0
.end method
"""

_PK_HELPER_CLS = "Lcom/android/server/policy/A52sxqPlusKeyHelper;"


def _patch_a52sxq_plus_key_chord(out_dir: str) -> bool:
    target = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "policy",
            "PhoneWindowManagerExtImpl.smali",
        ),
    )
    if not target:
        return False

    changed = False
    policy_dir = os.path.dirname(target)
    helper_path = os.path.join(policy_dir, "A52sxqPlusKeyHelper.smali")
    existing = None
    if os.path.isfile(helper_path):
        with open(helper_path, "r") as f:
            existing = f.read()
    if existing != _A52SXQ_PLUS_KEY_SMALI:
        with open(helper_path, "w") as f:
            f.write(_A52SXQ_PLUS_KEY_SMALI)
        changed = True

    with open(target, "r") as f:
        text = f.read()
    if "A52sxqPlusKeyHelper" in text:
        return changed

    hook_re = re.compile(
        r"(    invoke-virtual \{v2, v3, v6\}, "
        r"Lcom/android/server/policy/StrategyVolumeKeyEndTalkback;"
        r"->notifyKeyBeforeQueueing\(Landroid/view/KeyEvent;I\)V\n)"
    )
    match = hook_re.search(text)
    if not match:
        return changed
    injection = (
        "\n    invoke-static {v3, v4, v5, v6, v7}, "
        + _PK_HELPER_CLS
        + "->onKeyBeforeQueueing(Landroid/view/KeyEvent;ZIIZ)Z\n"
        "\n    move-result v2\n"
        "\n    if-eqz v2, :cond_a52_plus_orig\n"
        "\n    return v8\n"
        "\n    :cond_a52_plus_orig\n"
    )
    insert_at = match.end(1)
    text = text[:insert_at] + injection + text[insert_at:]
    with open(target, "w") as f:
        f.write(text)
    return True


def _read_prop(path: str, key: str) -> str:
    if not os.path.isfile(path):
        return ""
    with open(path, errors="surrogateescape") as f:
        for line in f:
            name, sep, value = line.strip().partition("=")
            if sep and name == key:
                return value
    return ""


def _install_a52sxq_ringtones(ctx: PatchContext) -> None:
    my_product = ctx.partition_dirs.get("my_product")
    if not my_product:
        return
    # One folder per vibration motor frequency. The OnePlus 13T ships 170 Hz,
    # the OnePlus 15 only 122-138 Hz.
    haptic_root = os.path.join(my_product, "res", "audio", "haptic_ringtone")
    source_root = next(
        (
            path
            for path in (
                os.path.join(haptic_root, name)
                for name in ("output170HZ", "output130HZ")
            )
            if os.path.isdir(path)
        ),
        None,
    )
    if source_root is None:
        if os.path.isdir(haptic_root):
            raise RuntimeError(
                "no known ringtone set in haptic_ringtone/, found: "
                + ", ".join(sorted(os.listdir(haptic_root)))
            )
        return

    # MediaProvider scans both partitions, so a tone in each is listed twice.
    my_stock = ctx.partition_dirs.get("my_stock")
    target_root = my_stock or ctx.partition_dirs.get("product")
    if not target_root:
        return

    installed = 0
    for category in ("ringtones", "notifications"):
        source_dir = os.path.join(source_root, category)
        if not os.path.isdir(source_dir):
            continue
        for filename in sorted(os.listdir(source_dir)):
            if not filename.endswith(".ogg"):
                continue
            source = os.path.join(source_dir, filename)
            if not os.path.isfile(source):
                continue
            target = os.path.join(
                target_root, "media", "audio", category, filename
            )
            fsops.copy_file(source, target)
            os.chmod(target, 0o644)
            installed += 1
    # The default alarm tone may exist only among the ringtones.
    alarm = ""
    if my_stock:
        alarm = _read_prop(
            os.path.join(my_stock, "build.prop"), "ro.config.alarm_alert"
        )
    source = os.path.join(source_root, "ringtones", alarm)
    if alarm and os.path.isfile(source):
        target = os.path.join(target_root, "media", "audio", "alarms", alarm)
        if not os.path.isfile(target):
            fsops.copy_file(source, target)
            os.chmod(target, 0o644)
            installed += 1
    if installed:
        ctx.log(
            f"Installed {installed} stock ColorOS ringtone/notification tones"
        )


_A52SXQ_LOG_ENROLL_SMALI = """
.method private static a52LogEnrollProgress(III)V
    .locals 3

    :try_start_0
    const-string v0, "A52sxqFod"

    new-instance v1, Ljava/lang/StringBuilder;

    invoke-direct {v1}, Ljava/lang/StringBuilder;-><init>()V

    const-string v2, "onEnrollmentProgress fid="

    invoke-virtual {v1, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1, p0}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v1

    const-string v2, " raw="

    invoke-virtual {v1, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1, p1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v1

    const-string v2, " mapped="

    invoke-virtual {v1, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1, p2}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v1

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    :catchall_0
    return-void
.end method
"""


def _patch_a52sxq_fod_services(out_dir: str) -> bool:
    changed = False

    window_state = _find_smali(
        out_dir,
        os.path.join("com", "android", "server", "wm", "WindowState.smali"),
    )
    if window_state:
        with open(window_state, "r") as f:
            text = f.read()
        if "OnScreenFingerprintPressedIcon" not in text:
            method_re = re.compile(
                r"(\.method getTouchableRegion\(Landroid/graphics/Region;\)V\n"
                r"    \.locals \d+\n)"
            )
            match = method_re.search(text)
            if match:
                injection = (
                    "\n"
                    "    invoke-virtual {p0}, Lcom/android/server/wm/WindowState;->getWindowTag()Ljava/lang/CharSequence;\n"
                    "\n"
                    "    move-result-object v0\n"
                    "\n"
                    "    if-eqz v0, :cond_a52_touch_orig\n"
                    "\n"
                    "    invoke-interface {v0}, Ljava/lang/CharSequence;->toString()Ljava/lang/String;\n"
                    "\n"
                    "    move-result-object v0\n"
                    "\n"
                    '    const-string v1, "OnScreenFingerprintPressedIcon"\n'
                    "\n"
                    "    invoke-virtual {v1, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n"
                    "\n"
                    "    move-result v0\n"
                    "\n"
                    "    if-eqz v0, :cond_a52_touch_orig\n"
                    "\n"
                    "    invoke-virtual {p1}, Landroid/graphics/Region;->setEmpty()V\n"
                    "\n"
                    "    return-void\n"
                    "\n"
                    "    :cond_a52_touch_orig\n"
                )
                new_text = (
                    text[: match.end(1)] + injection + text[match.end(1) :]
                )
                with open(window_state, "w") as f:
                    f.write(new_text)
                changed = True

    aidl_handler = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "fingerprint",
            "aidl",
            "AidlResponseHandler.smali",
        ),
    )
    if aidl_handler:
        with open(aidl_handler, "r") as f:
            text = f.read()
        if "sA52LastRawRemain" not in text:
            # Track both mapped and raw remaining counts so Samsung's 0..100
            # reports reset cleanly on new sessions, advance 20..1 without
            # faking progress on duplicate/failed taps, and log raw callbacks.
            field_line = (
                "\n.field private static sA52LastRemain:I\n"
                ".field private static sA52LastRawRemain:I\n"
            )
            fields_marker = "\n.field private final mLockoutResetDispatcher"
            if fields_marker in text:
                text = text.replace(
                    fields_marker, field_line + fields_marker, 1
                )
            elif "\n# static fields" in text:
                text = text.replace(
                    "\n# static fields", field_line + "\n# static fields", 1
                )
            else:
                super_marker = re.search(r"^\.super [^\n]+\n", text, re.M)
                if not super_marker:
                    return changed
                text = (
                    text[: super_marker.end()]
                    + field_line
                    + text[super_marker.end() :]
                )
            injection = (
                "\n"
                "    move v3, p2\n"
                "\n"
                "    if-gtz p2, :cond_a52_prog_active\n"
                "\n"
                "    const/4 v0, 0x0\n"
                "\n"
                "    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I\n"
                "\n"
                "    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRawRemain:I\n"
                "\n"
                "    invoke-static {p1, v3, p2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->a52LogEnrollProgress(III)V\n"
                "\n"
                "    goto :cond_a52_prog_orig\n"
                "\n"
                "    :cond_a52_prog_active\n"
                '    const-string v0, "ro.vendor.fingerprint.type"\n'
                "\n"
                "    invoke-static {v0}, Landroid/os/SystemProperties;->get(Ljava/lang/String;)Ljava/lang/String;\n"
                "\n"
                "    move-result-object v0\n"
                "\n"
                '    const-string v1, "udfps_optical"\n'
                "\n"
                "    invoke-virtual {v1, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n"
                "\n"
                "    move-result v0\n"
                "\n"
                "    if-eqz v0, :cond_a52_prog_orig\n"
                "\n"
                "    sget v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRawRemain:I\n"
                "\n"
                "    if-le p2, v0, :cond_a52_prog_same_session\n"
                "\n"
                "    const/4 v1, 0x0\n"
                "\n"
                "    sput v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I\n"
                "\n"
                "    :cond_a52_prog_same_session\n"
                "    sput p2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRawRemain:I\n"
                "\n"
                "    add-int/lit8 v2, p2, 0x4\n"
                "\n"
                "    div-int/lit8 v2, v2, 0x5\n"
                "\n"
                "    const/4 v1, 0x1\n"
                "\n"
                "    if-ge v2, v1, :cond_a52_prog_hi\n"
                "\n"
                "    const/4 v2, 0x1\n"
                "\n"
                "    :cond_a52_prog_hi\n"
                "    const/16 v1, 0x13\n"
                "\n"
                "    if-le v2, v1, :cond_a52_prog_mono\n"
                "\n"
                "    const/16 v2, 0x13\n"
                "\n"
                "    :cond_a52_prog_mono\n"
                "    sget v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I\n"
                "\n"
                "    if-ge p2, v0, :cond_a52_prog_store\n"
                "\n"
                "    const/4 v0, 0x1\n"
                "\n"
                "    if-le v1, v0, :cond_a52_prog_store\n"
                "\n"
                "    if-lt v2, v1, :cond_a52_prog_store\n"
                "\n"
                "    add-int/lit8 v2, v1, -0x1\n"
                "\n"
                "    :cond_a52_prog_store\n"
                "    sput v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I\n"
                "\n"
                "    move p2, v2\n"
                "\n"
                "    invoke-static {p1, v3, p2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->a52LogEnrollProgress(III)V\n"
                "\n"
                "    :cond_a52_prog_orig\n"
            )
            text, did = _inject_after_method_locals(
                text, "onEnrollmentProgress(II)V", injection, min_locals=4
            )
            if did:
                if ".method private static a52LogEnrollProgress(III)V" not in text:
                    end = text.rfind(".end class")
                    if end != -1:
                        text = (
                            text[:end]
                            + _A52SXQ_LOG_ENROLL_SMALI
                            + "\n.end class"
                            + text[end + len(".end class") :]
                        )
                    else:
                        text = text.rstrip() + "\n" + _A52SXQ_LOG_ENROLL_SMALI
                with open(aidl_handler, "w") as f:
                    f.write(text)
                changed = True

    # ColorOS FingprintSwitchHelper.deleteAllFingerprints() passes fingerId == 0
    # (legacy HIDL wildcard) to FingerprintManager.remove(). On AIDL HALs,
    # delegate fingerId == 0 to scheduleRemoveAll() so real template IDs are removed.
    fp_provider = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "fingerprint",
            "aidl",
            "FingerprintProvider.smali",
        ),
    )
    if fp_provider:
        with open(fp_provider, "r") as f:
            text = f.read()
        sig = (
            "scheduleRemove(ILandroid/os/IBinder;"
            "Landroid/hardware/fingerprint/IFingerprintServiceReceiver;"
            "IILjava/lang/String;)V"
        )
        match, _ = _method_block(text, sig)
        if match and ":cond_a52_single_rm" not in match.group(0):
            batch_inj = (
                "\n"
                "    if-nez p4, :cond_a52_single_rm\n"
                "\n"
                "    move-object v0, p0\n"
                "\n"
                "    move v1, p1\n"
                "\n"
                "    move-object v2, p2\n"
                "\n"
                "    move-object v3, p3\n"
                "\n"
                "    move v4, p5\n"
                "\n"
                "    move-object v5, p6\n"
                "\n"
                "    invoke-virtual/range {v0 .. v5}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;->scheduleRemoveAll(ILandroid/os/IBinder;Landroid/hardware/fingerprint/IFingerprintServiceReceiver;ILjava/lang/String;)V\n"
                "\n"
                "    return-void\n"
                "\n"
                "    :cond_a52_single_rm\n"
            )
            text, did = _inject_after_method_locals(
                text, sig, batch_inj, min_locals=6
            )
            if did:
                with open(fp_provider, "w") as f:
                    f.write(text)
                changed = True

    return changed


_A52SXQ_AOD_DT2W_SMALI = r""".class public Lcom/android/server/policy/A52sxqAodDt2wHelper;
.super Ljava/lang/Object;
.source ""


# static fields
.field static sFirstDownMs:J

.field static sFirstUpMs:J

.field static sAwaitingSecond:Z

.field static sLastSleepMs:J

.field static sLastWakeMs:J


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method

.method public static onSleep()V
    .locals 3

    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide v0

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastSleepMs:J

    const-wide/16 v0, 0x0

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v2, 0x0

    sput-boolean v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    return-void
.end method

.method public static onWake()V
    .locals 3

    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide v0

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastWakeMs:J

    const-wide/16 v0, 0x0

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v2, 0x0

    sput-boolean v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    return-void
.end method

.method public static onNonInteractiveMotion(Landroid/content/Context;Landroid/os/PowerManager;III)V
    .locals 12

    :try_start_0
    if-eqz p2, :cond_ret

    and-int/lit16 v0, p3, 0x1002

    const/16 v1, 0x1002

    if-ne v0, v1, :cond_ret

    if-eqz p0, :cond_ret

    if-eqz p1, :cond_ret

    move/from16 v11, p4

    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide v2

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastSleepMs:J

    sub-long v6, v2, v4

    const-wide/16 v8, 0x190

    cmp-long v10, v6, v8

    if-ltz v10, :cond_ret

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastWakeMs:J

    sub-long v6, v2, v4

    const-wide/16 v8, 0x1f4

    cmp-long v10, v6, v8

    if-ltz v10, :cond_ret

    if-eqz v11, :cond_down

    const/4 v0, 0x1

    if-ne v11, v0, :cond_not_up

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    const-wide/16 v8, 0x0

    cmp-long v10, v4, v8

    if-eqz v10, :cond_reset

    sub-long v6, v2, v4

    const-wide/16 v8, 0xfa

    cmp-long v10, v6, v8

    if-gtz v10, :cond_reset

    sput-wide v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    goto :cond_ret

    :cond_not_up
    const/4 v0, 0x3

    if-eq v11, v0, :cond_reset

    and-int/lit16 v0, v11, 0xff

    const/4 v1, 0x5

    if-eq v0, v1, :cond_reset

    goto :cond_ret

    :cond_down
    sget-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    if-eqz v0, :cond_down_fresh

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    const-wide/16 v8, 0x0

    cmp-long v10, v4, v8

    if-eqz v10, :cond_down_fresh

    sub-long v6, v2, v4

    const-wide/16 v8, 0x3c

    cmp-long v10, v6, v8

    if-ltz v10, :cond_down_bounce

    const-wide/16 v8, 0x190

    cmp-long v10, v6, v8

    if-gtz v10, :cond_down_fresh

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    sub-long v6, v2, v4

    const-wide/16 v8, 0x14

    cmp-long v10, v6, v8

    if-ltz v10, :cond_down_bounce

    const-wide/16 v4, 0x0

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "oplus_customize_gesture_open_type"

    const/4 v4, 0x1

    const/4 v5, -0x2

    invoke-static {v0, v1, v4, v5}, Landroid/provider/Settings$Secure;->getIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)I

    move-result v6

    if-eqz v6, :cond_ret

    const-string v1, "oplus_customize_double_touch"

    invoke-static {v0, v1, v4, v5}, Landroid/provider/Settings$Secure;->getIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)I

    move-result v6

    if-eqz v6, :cond_ret

    sput-wide v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastWakeMs:J

    const/16 v0, 0xf

    const-string v1, "a52sxq:aod_dt2w"

    invoke-virtual {p1, v2, v3, v0, v1}, Landroid/os/PowerManager;->wakeUp(JILjava/lang/String;)V

    const-string v0, "A52sxqAodDt2w"

    const-string v1, "double-tap on AOD -> waking screen"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I

    goto :cond_ret

    :cond_down_bounce
    goto :cond_ret

    :cond_down_fresh
    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    const-wide/16 v8, 0x0

    cmp-long v10, v4, v8

    if-eqz v10, :cond_down_new

    sub-long v6, v2, v4

    const-wide/16 v8, 0x3c

    cmp-long v10, v6, v8

    if-ltz v10, :cond_down_new

    goto :cond_ret

    :cond_down_new
    sput-wide v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    const-wide/16 v4, 0x0

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    goto :cond_ret

    :cond_reset
    const-wide/16 v4, 0x0

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    :cond_ret
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_0

    goto :cond_done

    :catch_0
    move-exception v0

    const-string v1, "A52sxqAodDt2w"

    const-string v2, "motion hook failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    :cond_done
    return-void
.end method
"""


# Screen-off tap gestures without the OnePlus touch HAL.
#
# ColorOS reads and writes the touch panel's gesture nodes only through
# vendor.oplus.hardware.touch.IOplusTouch, which the PixelOS vendor doesn't
# have. The a52sxq kernel exposes the same nodes as /proc/touchpanel/*
# (double_tap_enable = node 1, coordinate = node 2, OnePlus formats) and
# reports a single tap as KEY_F4. When KEY_F4 arrives, ColorOS reads node 2 to
# get the gesture type (16 = single tap -> show AOD); with the HAL missing it
# gets nothing and drops the tap. A52sxqTouchNodeHelper serves nodes 1 and 2
# from /proc for the main panel (dId 0) before the HAL is asked.
_A52SXQ_TOUCH_NODE_HELPER_CLS = "Lcom/android/server/wm/A52sxqTouchNodeHelper;"
_A52SXQ_TOUCH_NODE_HELPER_SMALI = """.class public Lcom/android/server/wm/A52sxqTouchNodeHelper;
.super Ljava/lang/Object;


.method private static path(II)Ljava/lang/String;
    .locals 1

    if-nez p0, :cond_none

    const/4 v0, 0x1

    if-ne p1, v0, :cond_not_1

    const-string v0, "/proc/touchpanel/double_tap_enable"

    return-object v0

    :cond_not_1
    const/4 v0, 0x2

    if-ne p1, v0, :cond_none

    const-string v0, "/proc/touchpanel/coordinate"

    return-object v0

    :cond_none
    const/4 v0, 0x0

    return-object v0
.end method

.method public static read(II)Ljava/lang/String;
    .locals 3

    invoke-static {p0, p1}, Lcom/android/server/wm/A52sxqTouchNodeHelper;->path(II)Ljava/lang/String;

    move-result-object v0

    if-eqz v0, :cond_null

    :try_start_0
    new-instance v1, Ljava/io/File;

    invoke-direct {v1, v0}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {v1}, Ljava/io/File;->exists()Z

    move-result v2

    if-eqz v2, :cond_null

    invoke-virtual {v1}, Ljava/io/File;->toPath()Ljava/nio/file/Path;

    move-result-object v1

    invoke-static {v1}, Ljava/nio/file/Files;->readAllBytes(Ljava/nio/file/Path;)[B

    move-result-object v1

    new-instance v2, Ljava/lang/String;

    invoke-direct {v2, v1}, Ljava/lang/String;-><init>([B)V

    invoke-virtual {v2}, Ljava/lang/String;->trim()Ljava/lang/String;

    move-result-object v2
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0} :catch_0

    return-object v2

    :catch_0
    move-exception v1

    const-string v2, "A52sxqTouchNode"

    invoke-static {v2, v0, v1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    :cond_null
    const/4 v0, 0x0

    return-object v0
.end method

.method public static supports(II)Z
    .locals 1

    invoke-static {p0, p1}, Lcom/android/server/wm/A52sxqTouchNodeHelper;->path(II)Ljava/lang/String;

    move-result-object v0

    if-eqz v0, :cond_no

    new-instance p0, Ljava/io/File;

    invoke-direct {p0, v0}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {p0}, Ljava/io/File;->exists()Z

    move-result v0

    return v0

    :cond_no
    const/4 v0, 0x0

    return v0
.end method
"""


def _patch_a52sxq_face_camera_state(out_dir: str) -> bool:
    """Don't announce face unlock's front-camera use to SystemUI.

    Every face unlock opens the front camera from co.aospa.sense, and the
    "oplus.intent.action.camerastate" broadcast makes SystemUI add an
    OplusFrontCameraPinholeView window and play the punch-hole glow animation
    on its own render thread. That lands exactly on the AOD -> lock screen ->
    home transition. Skip the broadcast for face unlock only; real camera
    apps still get the animation.
    """
    svc = _find_smali(
        out_dir,
        os.path.join("com", "android", "server", "camera", "OplusCameraStateBroadcast.smali"),
    )
    if not svc:
        return False
    with open(svc) as f:
        text = f.read()
    if "cond_a52sxq_cam_state" in text:
        return False
    injection = (
        "\n    const-string v0, \"co.aospa.sense\"\n\n"
        "    invoke-virtual {v0, p3}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n\n"
        "    move-result v0\n\n"
        "    if-eqz v0, :cond_a52sxq_cam_state\n\n"
        "    return-void\n\n"
        "    :cond_a52sxq_cam_state\n"
    )
    text, did = _inject_after_method_locals(
        text,
        "notifyCameraState(Landroid/content/Context;ILjava/lang/String;ILjava/lang/String;I)V",
        injection,
        min_locals=1,
    )
    if did:
        with open(svc, "w") as f:
            f.write(text)
    return did


def _patch_a52sxq_touch_node_fallback(out_dir: str) -> bool:
    svc = _find_smali(
        out_dir,
        os.path.join("com", "android", "server", "wm", "ColorTouchNodeManagerService.smali"),
    )
    if not svc:
        return False
    changed = False
    helper_path = os.path.join(os.path.dirname(svc), "A52sxqTouchNodeHelper.smali")
    existing = open(helper_path).read() if os.path.isfile(helper_path) else None
    if existing != _A52SXQ_TOUCH_NODE_HELPER_SMALI:
        with open(helper_path, "w") as f:
            f.write(_A52SXQ_TOUCH_NODE_HELPER_SMALI)
        changed = True

    with open(svc, "r") as f:
        text = f.read()
    if "A52sxqTouchNodeHelper;->read" in text:
        return changed
    h = _A52SXQ_TOUCH_NODE_HELPER_CLS
    read_inj = (
        "\n    invoke-static {{{args}}}, " + h + "->read(II)Ljava/lang/String;\n\n"
        "    move-result-object v0\n\n"
        "    if-eqz v0, :cond_a52sxq_node_hal\n\n"
        "    return-object v0\n\n"
        "    :cond_a52sxq_node_hal\n"
    )
    support_inj = (
        "\n    invoke-static {p1, p2}, " + h + "->supports(II)Z\n\n"
        "    move-result v0\n\n"
        "    if-eqz v0, :cond_a52sxq_node_hal\n\n"
        "    return v0\n\n"
        "    :cond_a52sxq_node_hal\n"
    )
    did_any = False
    for sig, inj in (
        # readNodeFile(nodeFlag) always targets the main panel (dId 0)
        ("readNodeFile(I)Ljava/lang/String;",
         read_inj.replace("{{{args}}}", "{v0, p1}").replace(
             "\n    invoke-static", "\n    const/4 v0, 0x0\n\n    invoke-static", 1)),
        ("readNodeFileByDevice(II)Ljava/lang/String;", read_inj.replace("{{{args}}}", "{p1, p2}")),
        ("isTouchNodeSupport(II)Z", support_inj),
    ):
        text, did = _inject_after_method_locals(text, sig, inj, min_locals=1)
        did_any = did_any or did
    if did_any:
        with open(svc, "w") as f:
            f.write(text)
        changed = True
    return changed


def _patch_a52sxq_aod_dt2w(out_dir: str) -> bool:
    changed = False

    pwm = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "server", "policy", "PhoneWindowManager.smali"
        ),
    )
    if not pwm:
        return False

    target_dir = os.path.dirname(pwm)
    helper_path = os.path.join(target_dir, "A52sxqAodDt2wHelper.smali")
    if not os.path.isfile(helper_path) or (
        open(helper_path).read() != _A52SXQ_AOD_DT2W_SMALI
    ):
        with open(helper_path, "w") as f:
            f.write(_A52SXQ_AOD_DT2W_SMALI)
        changed = True

    with open(pwm, "r") as f:
        text = f.read()
    if "A52sxqAodDt2wHelper" not in text:
        method_re = re.compile(
            r"(\.method public interceptMotionBeforeQueueingNonInteractive\("
            r"IIIJI\)I\n    \.locals \d+\n)"
        )
        match = method_re.search(text)
        if match:
            injection = (
                "\n"
                "    move-object/from16 v6, p0\n"
                "\n"
                "    iget-object v0, v6, Lcom/android/server/policy/"
                "PhoneWindowManager;->mContext:Landroid/content/Context;\n"
                "\n"
                "    iget-object v1, v6, Lcom/android/server/policy/"
                "PhoneWindowManager;->mPowerManager:Landroid/os/PowerManager;\n"
                "\n"
                "    move/from16 v2, p1\n"
                "\n"
                "    move/from16 v3, p2\n"
                "\n"
                "    move/from16 v4, p3\n"
                "\n"
                "    invoke-static/range {v0 .. v4}, Lcom/android/server/policy/"
                "A52sxqAodDt2wHelper;->onNonInteractiveMotion("
                "Landroid/content/Context;Landroid/os/PowerManager;III)V\n"
            )
            text = text[: match.end(1)] + injection + text[match.end(1) :]
            changed = True

    # Reset the tap state machine on sleep/wake transitions so stale taps and
    # the post-sleep/post-wake grace windows track the real power state.
    for method_sig, hook in (
        (
            r"(\.method public startedGoingToSleep\(IIZ\)V\n    \.locals \d+\n)",
            "onSleep",
        ),
        (
            r"(\.method public finishedWakingUp\(II\)V\n    \.locals \d+\n)",
            "onWake",
        ),
    ):
        method_re = re.compile(method_sig)
        match = method_re.search(text)
        if match and f"A52sxqAodDt2wHelper;->{hook}()V" not in text:
            injection = (
                f"\n    invoke-static {{}}, Lcom/android/server/policy/"
                f"A52sxqAodDt2wHelper;->{hook}()V\n"
            )
            text = text[: match.end(1)] + injection + text[match.end(1) :]
            changed = True

    if changed:
        with open(pwm, "w") as f:
            f.write(text)

    return changed


_A52SXQ_USB_STATE_RECEIVER_SMALI = """.class final Lcom/android/server/A52sxqUsbStateReceiver;
.super Landroid/content/BroadcastReceiver;
.source ""


# instance fields
.field private final mService:Lcom/android/server/BatteryService;


# direct methods
.method constructor <init>(Lcom/android/server/BatteryService;)V
    .locals 0

    invoke-direct {p0}, Landroid/content/BroadcastReceiver;-><init>()V

    iput-object p1, p0, Lcom/android/server/A52sxqUsbStateReceiver;->mService:Lcom/android/server/BatteryService;

    return-void
.end method


# virtual methods
.method public onReceive(Landroid/content/Context;Landroid/content/Intent;)V
    .locals 2

    if-eqz p2, :cond_ret

    const-string v0, "configured"

    const/4 v1, 0x0

    invoke-virtual {p2, v0, v1}, Landroid/content/Intent;->getBooleanExtra(Ljava/lang/String;Z)Z

    move-result v0

    if-eqz v0, :cond_ret

    iget-object v0, p0, Lcom/android/server/A52sxqUsbStateReceiver;->mService:Lcom/android/server/BatteryService;

    invoke-virtual {v0}, Lcom/android/server/BatteryService;->a52sxqOnUsbConfigured()V

    :cond_ret
    return-void
.end method
"""

# a52sxqUsbDataActive() latches once android0/state reads CONFIGURED, and keeps
# reporting USB through the DISCONNECTED/CONNECTED blip of a gadget function
# switch. plugType() clears the latch when the charger goes offline (real
# unplug). Without the latch every USB picker choice flips plugType USB->AC->USB
# and SystemUI treats it as a fresh plug-in, re-opening the picker.
_A52SXQ_BATTERY_USB_HELPERS_SMALI = """
.field private static sA52sxqUsbLatched:Z

.method private static a52sxqUsbDataActive()Z
    .locals 5

    const/4 v4, 0x0

    :try_start_0
    new-instance v0, Ljava/io/File;

    const-string/jumbo v1, "/sys/class/android_usb/android0/state"

    invoke-direct {v0, v1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0}, Ljava/io/File;->exists()Z

    move-result v1

    if-eqz v1, :cond_latched

    new-instance v1, Ljava/io/FileInputStream;

    invoke-direct {v1, v0}, Ljava/io/FileInputStream;-><init>(Ljava/io/File;)V

    const/16 v2, 0x20

    new-array v2, v2, [B

    invoke-virtual {v1, v2}, Ljava/io/FileInputStream;->read([B)I

    move-result v3

    invoke-virtual {v1}, Ljava/io/FileInputStream;->close()V

    if-lez v3, :cond_latched

    new-instance v1, Ljava/lang/String;

    invoke-direct {v1, v2, v4, v3}, Ljava/lang/String;-><init>([BII)V

    invoke-virtual {v1}, Ljava/lang/String;->trim()Ljava/lang/String;

    move-result-object v1

    const-string v2, "CONFIGURED"

    invoke-virtual {v1, v2}, Ljava/lang/String;->equalsIgnoreCase(Ljava/lang/String;)Z

    move-result v1
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_0

    if-eqz v1, :cond_latched

    sput-boolean v1, Lcom/android/server/BatteryService;->sA52sxqUsbLatched:Z

    return v1

    :catch_0
    move-exception v0

    :cond_latched
    sget-boolean v0, Lcom/android/server/BatteryService;->sA52sxqUsbLatched:Z

    return v0
.end method

.method a52sxqOnUsbConfigured()V
    .locals 3

    iget-object v0, p0, Lcom/android/server/BatteryService;->mLock:Ljava/lang/Object;

    monitor-enter v0

    :try_start_0
    iget-boolean v1, p0, Lcom/android/server/BatteryService;->mUpdatesStopped:Z

    if-nez v1, :cond_0

    iget-object v1, p0, Lcom/android/server/BatteryService;->mHealthInfo:Landroid/hardware/health/HealthInfo;

    if-eqz v1, :cond_0

    iget-boolean v2, v1, Landroid/hardware/health/HealthInfo;->chargerAcOnline:Z

    if-eqz v2, :cond_0

    iget-boolean v1, v1, Landroid/hardware/health/HealthInfo;->chargerUsbOnline:Z

    if-nez v1, :cond_0

    const/4 v1, 0x0

    invoke-direct {p0, v1}, Lcom/android/server/BatteryService;->processValuesLocked(Z)V

    :cond_0
    monitor-exit v0
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    return-void

    :catchall_0
    move-exception v1

    :try_start_1
    monitor-exit v0
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    throw v1
.end method

.method private a52sxqRegisterUsbReceiver()V
    .locals 6

    :try_start_0
    iget-object v0, p0, Lcom/android/server/BatteryService;->mContext:Landroid/content/Context;

    if-eqz v0, :cond_ret

    new-instance v1, Lcom/android/server/A52sxqUsbStateReceiver;

    invoke-direct {v1, p0}, Lcom/android/server/A52sxqUsbStateReceiver;-><init>(Lcom/android/server/BatteryService;)V

    new-instance v2, Landroid/content/IntentFilter;

    const-string v3, "android.hardware.usb.action.USB_STATE"

    invoke-direct {v2, v3}, Landroid/content/IntentFilter;-><init>(Ljava/lang/String;)V

    const/4 v3, 0x0

    iget-object v4, p0, Lcom/android/server/BatteryService;->mHandler:Landroid/os/Handler;

    const/4 v5, 0x4

    invoke-virtual/range {v0 .. v5}, Landroid/content/Context;->registerReceiver(Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;Ljava/lang/String;Landroid/os/Handler;I)Landroid/content/Intent;

    :cond_ret
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    return-void
.end method
"""


def _patch_a52sxq_usb_plugged_type(out_dir: str) -> bool:
    """Report BATTERY_PLUGGED_USB when Samsung PDIC marks AC online with USB data CONFIGURED."""
    bs = _find_smali(
        out_dir, os.path.join("com", "android", "server", "BatteryService.smali")
    )
    if not bs:
        return False

    changed = False
    receiver_path = os.path.join(
        os.path.dirname(bs), "A52sxqUsbStateReceiver.smali"
    )
    if (
        not os.path.isfile(receiver_path)
        or open(receiver_path).read() != _A52SXQ_USB_STATE_RECEIVER_SMALI
    ):
        with open(receiver_path, "w") as f:
            f.write(_A52SXQ_USB_STATE_RECEIVER_SMALI)
        changed = True

    with open(bs, "r") as f:
        text = f.read()
    original = text

    plug_match, _ = _method_block(
        text, "plugType(Landroid/hardware/health/HealthInfo;)I"
    )
    if plug_match and "a52sxqUsbDataActive" not in plug_match.group(0):
        ac_re = re.compile(
            r"(iget-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerAcOnline:Z\s+"
            r"if-eqz v0, (:cond_\w+)\s+)"
            r"const/4 v0, 0x1\s+"
            r"return v0"
        )
        ac_m = ac_re.search(plug_match.group(0))
        new_block, count = ac_re.subn(
            r"\1"
            "invoke-static {}, Lcom/android/server/BatteryService;->a52sxqUsbDataActive()Z\n\n"
            "    move-result v0\n\n"
            "    if-eqz v0, :cond_a52sxq_ac\n\n"
            "    const/4 v0, 0x0\n\n"
            "    iput-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerAcOnline:Z\n\n"
            "    const/4 v0, 0x1\n\n"
            "    iput-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerUsbOnline:Z\n\n"
            "    const/4 v0, 0x2\n\n"
            "    return v0\n\n"
            "    :cond_a52sxq_ac\n"
            "    const/4 v0, 0x1\n\n"
            "    return v0",
            plug_match.group(0),
            count=1,
        )
        if count:
            # Real unplug (AC offline): drop the USB latch.
            off_label = f"    {ac_m.group(2)}\n"
            if new_block.count(off_label) == 1:
                new_block = new_block.replace(
                    off_label,
                    off_label
                    + "    const/4 v0, 0x0\n\n"
                    "    sput-boolean v0, Lcom/android/server/BatteryService;"
                    "->sA52sxqUsbLatched:Z\n\n",
                    1,
                )
            text = (
                text[: plug_match.start()]
                + new_block
                + text[plug_match.end() :]
            )

    boot_match, _ = _method_block(text, "onBootPhase(I)V")
    if boot_match and "a52sxqRegisterUsbReceiver" not in boot_match.group(0):
        boot_re = re.compile(
            r"(invoke-direct \{p0\}, Lcom/android/server/BatteryService;"
            r"->updateBatteryWarningLevelLocked\(\)V\s+"
            r"monitor-exit v0\n)"
        )
        new_boot, count = boot_re.subn(
            r"\1\n"
            "    invoke-direct {p0}, Lcom/android/server/BatteryService;"
            "->a52sxqRegisterUsbReceiver()V\n",
            boot_match.group(0),
            count=1,
        )
        if count:
            text = (
                text[: boot_match.start()]
                + new_boot
                + text[boot_match.end() :]
            )

    if ".method private static a52sxqUsbDataActive()Z" not in text:
        end = text.rfind(".end class")
        if end != -1:
            text = (
                text[:end]
                + _A52SXQ_BATTERY_USB_HELPERS_SMALI
                + "\n.end class"
                + text[end + len(".end class") :]
            )
        else:
            text = text.rstrip() + "\n" + _A52SXQ_BATTERY_USB_HELPERS_SMALI

    if text != original:
        with open(bs, "w") as f:
            f.write(text)
        changed = True

    return changed


_A52SXQ_RAISE_TO_WAKE_SMALI = r""".class public Lcom/android/server/policy/A52sxqRaiseToWakeHelper;
.super Landroid/hardware/TriggerEventListener;
.source "A52sxqRaiseToWakeHelper.java"


# static fields
.field static sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

.field static sPowerManager:Landroid/os/PowerManager;

.field static sSensor:Landroid/hardware/Sensor;

.field static sSensorManager:Landroid/hardware/SensorManager;


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Landroid/hardware/TriggerEventListener;-><init>()V

    return-void
.end method

.method public static onScreenOff(Landroid/content/Context;)V
    .locals 4

    if-nez p0, :cond_begin

    return-void

    :cond_begin
    :try_start_0
    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "oplus_customize_gesture_wake_up_arouse"

    const/4 v2, 0x0

    invoke-static {v0, v1, v2}, Landroid/provider/Settings$Secure;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v0

    if-nez v0, :cond_enabled

    invoke-static {p0}, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->onScreenOn(Landroid/content/Context;)V

    goto :cond_done

    :cond_enabled
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    if-nez v0, :cond_have_sm

    const-string v1, "sensor"

    invoke-virtual {p0, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/String;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/hardware/SensorManager;

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    const-string v1, "power"

    invoke-virtual {p0, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/String;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/os/PowerManager;

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sPowerManager:Landroid/os/PowerManager;

    :cond_have_sm
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    if-nez v0, :cond_have_sensor

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    const/16 v1, 0x19

    const/4 v2, 0x1

    invoke-virtual {v0, v1, v2}, Landroid/hardware/SensorManager;->getDefaultSensor(IZ)Landroid/hardware/Sensor;

    move-result-object v0

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    if-nez v0, :cond_have_sensor

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    const/16 v1, 0x19

    invoke-virtual {v0, v1}, Landroid/hardware/SensorManager;->getDefaultSensor(I)Landroid/hardware/Sensor;

    move-result-object v0

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    :cond_have_sensor
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    if-nez v0, :cond_have_instance

    new-instance v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    invoke-direct {v0}, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;-><init>()V

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    :cond_have_instance
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    sget-object v1, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    sget-object v2, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    invoke-virtual {v0, v1, v2}, Landroid/hardware/SensorManager;->requestTriggerSensor(Landroid/hardware/TriggerEventListener;Landroid/hardware/Sensor;)Z

    move-result v0

    const-string v0, "A52sxqRaiseToWake"

    const-string v1, "armed pickup sensor"

    invoke-static {v0, v1}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    :cond_done
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_all

    return-void

    :catch_all
    move-exception v0

    const-string v1, "A52sxqRaiseToWake"

    const-string v2, "onScreenOff failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method

.method public static onScreenOn(Landroid/content/Context;)V
    .locals 3

    :try_start_0
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    sget-object v1, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    sget-object v2, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    invoke-virtual {v0, v1, v2}, Landroid/hardware/SensorManager;->cancelTriggerSensor(Landroid/hardware/TriggerEventListener;Landroid/hardware/Sensor;)Z

    :cond_done
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_all

    return-void

    :catch_all
    move-exception v0

    const-string v1, "A52sxqRaiseToWake"

    const-string v2, "onScreenOn failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method


# virtual methods
.method public onTrigger(Landroid/hardware/TriggerEvent;)V
    .locals 5

    :try_start_0
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sPowerManager:Landroid/os/PowerManager;

    if-eqz v0, :cond_done

    invoke-virtual {v0}, Landroid/os/PowerManager;->isInteractive()Z

    move-result v1

    if-nez v1, :cond_done

    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide v1

    const/4 v3, 0x4

    const-string v4, "a52sxq:raise_to_wake"

    invoke-virtual {v0, v1, v2, v3, v4}, Landroid/os/PowerManager;->wakeUp(JILjava/lang/String;)V

    const-string v0, "A52sxqRaiseToWake"

    const-string v1, "pickup triggered -> waking screen"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I

    :cond_done
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_all

    return-void

    :catch_all
    move-exception v0

    const-string v1, "A52sxqRaiseToWake"

    const-string v2, "onTrigger failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method
"""


def _patch_a52sxq_raise_to_wake(out_dir: str) -> bool:
    target = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "policy",
            "PhoneWindowManagerExtImpl.smali",
        ),
    )
    if not target:
        return False
    with open(target, "r") as f:
        text = f.read()
    changed = False

    helper_path = os.path.join(
        os.path.dirname(target), "A52sxqRaiseToWakeHelper.smali"
    )
    if not os.path.isfile(helper_path):
        with open(helper_path, "w") as f:
            f.write(_A52SXQ_RAISE_TO_WAKE_SMALI)
        changed = True

    if "A52sxqRaiseToWakeHelper" not in text:
        hooks = (
            (
                ".method public startedGoingToSleep()V",
                "onScreenOff",
            ),
            (
                ".method public finishedWakingUp()V",
                "onScreenOn",
            ),
        )
        for signature, call in hooks:
            method_re = re.compile(
                r"(" + re.escape(signature) + r"\n    \.locals \d+\n)"
            )
            match = method_re.search(text)
            if not match:
                continue
            injection = (
                "\n"
                "    iget-object v0, p0, Lcom/android/server/policy/"
                "PhoneWindowManagerExtImpl;->mContext:"
                "Landroid/content/Context;\n"
                "\n"
                "    invoke-static {v0}, Lcom/android/server/policy/"
                "A52sxqRaiseToWakeHelper;->"
                + call
                + "(Landroid/content/Context;)V\n"
            )
            text = text[: match.end(1)] + injection + text[match.end(1) :]
            changed = True

    if changed:
        with open(target, "w") as f:
            f.write(text)
    return changed


_A52SXQ_PANEL_STUB_SMALI = r""".class public Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;
.super Landroid/os/Binder;
.source "A52sxqDisplayPanelFeatureStub.java"


# static fields
.field static sRegistered:Z


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Landroid/os/Binder;-><init>()V

    return-void
.end method

.method public static registerOnce()V
    .locals 3

    :try_start_0
    sget-boolean v0, Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;->sRegistered:Z

    if-nez v0, :cond_done

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;->sRegistered:Z

    const-string v0, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature/default"

    new-instance v1, Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;

    invoke-direct {v1}, Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;-><init>()V

    invoke-static {v0, v1}, Landroid/os/ServiceManager;->addService(Ljava/lang/String;Landroid/os/IBinder;)V

    const-string v0, "A52sxqPanelStub"

    const-string v1, "registered IDisplayPanelFeature stub"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I

    :cond_done
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_all

    return-void

    :catch_all
    move-exception v0

    const-string v1, "A52sxqPanelStub"

    const-string v2, "register failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method


# virtual methods
.method public onTransact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z
    .locals 6

    const/4 v0, 0x1

    if-eq p1, v0, :cond_get_value

    const/4 v0, 0x2

    if-eq p1, v0, :cond_set_value

    const/4 v0, 0x3

    if-eq p1, v0, :cond_get_info

    const v0, 0xffffff

    if-eq p1, v0, :cond_version

    const v0, 0xfffffe

    if-eq p1, v0, :cond_hash

    invoke-super {p0, p1, p2, p3, p4}, Landroid/os/Binder;->onTransact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z

    move-result v0

    return v0

    :cond_get_value
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result v2

    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result v3

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeInt(I)V

    if-gtz v3, :cond_have_len

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeIntArray([I)V

    goto :cond_true

    :cond_have_len
    new-array v4, v3, [I

    const/16 v5, 0xd3

    if-ne v2, v5, :cond_check_d9

    const/4 v2, 0x0

    const/16 v5, 0x10

    aput v5, v4, v2

    goto :cond_write_arr

    :cond_check_d9
    const/16 v5, 0xd9

    if-ne v2, v5, :cond_write_arr

    const/4 v2, 0x0

    const/4 v5, 0x7

    aput v5, v4, v2

    :cond_write_arr
    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeIntArray([I)V

    goto :cond_true

    :cond_set_value
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeInt(I)V

    goto :cond_true

    :cond_get_info
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result v2

    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result v3

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeInt(I)V

    if-gez v3, :cond_info_empty

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeStringArray([Ljava/lang/String;)V

    goto :cond_true

    :cond_info_empty
    const/4 v4, 0x0

    new-array v4, v4, [Ljava/lang/String;

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeStringArray([Ljava/lang/String;)V

    goto :cond_true

    :cond_version
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const/4 v4, 0x1

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeInt(I)V

    goto :cond_true

    :cond_hash
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const-string v4, "86d5512f98a34fe15c70d7bb459d3f7e853bcde3"

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V

    goto :cond_true

    :cond_true
    const/4 v0, 0x1

    return v0
.end method
"""


def _patch_a52sxq_display_panel_feature_stub(out_dir: str) -> bool:
    changed = False

    dms_ext = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "display",
            "DisplayManagerServiceExtImpl.smali",
        ),
    )

    target_dir = None
    if dms_ext:
        target_dir = os.path.dirname(dms_ext)
    else:
        for candidate in ("smali", "smali_classes2"):
            probe = os.path.join(
                out_dir, candidate, "com", "android", "server", "display"
            )
            if os.path.isdir(probe):
                target_dir = probe
                break
    if target_dir is None:
        return False

    stub_path = os.path.join(target_dir, "A52sxqDisplayPanelFeatureStub.smali")
    if not os.path.isfile(stub_path) or (
        open(stub_path).read() != _A52SXQ_PANEL_STUB_SMALI
    ):
        with open(stub_path, "w") as f:
            f.write(_A52SXQ_PANEL_STUB_SMALI)
        changed = True

    if dms_ext:
        with open(dms_ext, "r") as f:
            text = f.read()
        if "A52sxqDisplayPanelFeatureStub" not in text:
            ctor_start = text.find(
                ".method public constructor <init>(Ljava/lang/Object;)V"
            )
            if ctor_start != -1:
                anchor = (
                    "    invoke-direct {p0}, Ljava/lang/Object;-><init>()V\n"
                )
                pos = text.find(anchor, ctor_start)
                end = text.find("\n.end method", ctor_start)
                if pos != -1 and (end == -1 or pos < end):
                    insert_at = pos + len(anchor)
                    injection = (
                        "\n"
                        "    invoke-static {}, Lcom/android/server/display/"
                        "A52sxqDisplayPanelFeatureStub;->registerOnce()V\n"
                    )
                    text = text[:insert_at] + injection + text[insert_at:]
                    with open(dms_ext, "w") as f:
                        f.write(text)
                    changed = True

    pwm = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "policy",
            "PhoneWindowManagerExtImpl.smali",
        ),
    )
    if pwm:
        with open(pwm, "r") as f:
            text = f.read()
        if "A52sxqDisplayPanelFeatureStub" not in text:
            method_re = re.compile(
                r"(\.method public finishedWakingUp\(\)V\n    \.locals \d+\n)"
            )
            match = method_re.search(text)
            if match:
                injection = (
                    "\n"
                    "    invoke-static {}, Lcom/android/server/display/"
                    "A52sxqDisplayPanelFeatureStub;->registerOnce()V\n"
                )
                text = text[: match.end(1)] + injection + text[match.end(1) :]
                with open(pwm, "w") as f:
                    f.write(text)
                changed = True

    return changed


_A52SXQ_CRYPTOENG_SMALI_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "modules", "cryptoeng", "smali",
)
_A52SXQ_CRYPTOENG_REGISTER = (
    "    invoke-static {}, Lcom/android/server/a52sxq/"
    "A52sxqCryptoengService;->register()V\n"
)


def _patch_a52sxq_cryptoeng(out_dir: str) -> bool:
    """Install the software cryptoeng service into oplus-services.jar.

    ColorOS keeps the privacy password (app lock, hidden apps, Private Safe)
    in RPMB through vendor.oplus.hardware.cryptoeng.ICryptoeng, which the
    a52sxq vendor does not have. A52sxqCryptoengService (Java source and
    build.sh in a52sxq_cryptoeng/) answers the PMS commands from
    /data/system; system_server registers it once, from the same
    DisplayManagerServiceExtImpl constructor as the display panel stub.
    """
    dms_ext = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "display",
            "DisplayManagerServiceExtImpl.smali",
        ),
    )
    if not dms_ext or not os.path.isdir(_A52SXQ_CRYPTOENG_SMALI_DIR):
        return False

    # Same dex as the hook site, as for the panel stub.
    rel = os.path.relpath(dms_ext, out_dir)
    smali_root = os.path.join(out_dir, rel.split(os.sep, 1)[0])

    changed = False
    for dirpath, _, files in os.walk(_A52SXQ_CRYPTOENG_SMALI_DIR):
        for name in files:
            if not name.endswith(".smali"):
                continue
            src = os.path.join(dirpath, name)
            dst = os.path.join(
                smali_root, os.path.relpath(src, _A52SXQ_CRYPTOENG_SMALI_DIR)
            )
            with open(src, "r") as f:
                content = f.read()
            if os.path.isfile(dst):
                with open(dst, "r") as f:
                    if f.read() == content:
                        continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "w") as f:
                f.write(content)
            changed = True

    with open(dms_ext, "r") as f:
        text = f.read()
    if "A52sxqCryptoengService;->register()V" not in text:
        ctor_start = text.find(
            ".method public constructor <init>(Ljava/lang/Object;)V"
        )
        anchor = "    invoke-direct {p0}, Ljava/lang/Object;-><init>()V\n"
        pos = text.find(anchor, ctor_start) if ctor_start != -1 else -1
        end = text.find("\n.end method", ctor_start)
        if pos != -1 and (end == -1 or pos < end):
            insert_at = pos + len(anchor)
            text = (
                text[:insert_at]
                + "\n"
                + _A52SXQ_CRYPTOENG_REGISTER
                + text[insert_at:]
            )
            with open(dms_ext, "w") as f:
                f.write(text)
            changed = True

    return changed


def _install_a52sxq_vintf_manifest(ctx: PatchContext) -> None:
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    target = os.path.join(
        system_ext,
        "etc",
        "vintf",
        "manifest",
        "a52sxq_displaypanelfeature.xml",
    )
    os.makedirs(os.path.dirname(target), exist_ok=True)
    content = (
        '<manifest version="9.0" type="framework">\n'
        '    <hal format="aidl">\n'
        "        <name>vendor.oplus.hardware.displaypanelfeature</name>\n"
        "        <fqname>IDisplayPanelFeature/default</fqname>\n"
        "    </hal>\n"
        "</manifest>\n"
    )
    if os.path.isfile(target) and open(target).read() == content:
        return
    with open(target, "w") as f:
        f.write(content)
    os.chmod(target, 0o644)
    ctx.log("Installed a52sxq IDisplayPanelFeature VINTF manifest")


_A52SXQ_OPLUS_CHARGER_RC = """service a52sxq_oplus_charger /system_ext/bin/hw/vendor.oplus.hardware.charger-V12-service
    class hal
    user system
    group system
    seclabel u:r:a52sxq_charger:s0
"""

_A52SXQ_OPLUS_CHARGER_VINTF = """<manifest version="9.0" type="framework">
    <hal format="aidl">
        <name>vendor.oplus.hardware.charger</name>
        <version>12</version>
        <fqname>ICharger/default</fqname>
    </hal>
</manifest>
"""

_A52SXQ_OPLUS_CHARGER_FILE_CONTEXT = (
    r"/(system_ext|system/system_ext)/bin/hw/vendor\.oplus\.hardware\.charger-V12-service "
    r"u:object_r:a52sxq_charger_exec:s0"
)

_A52SXQ_OPLUS_CHARGER_SERVICE_CONTEXT = (
    "vendor.oplus.hardware.charger.ICharger/default            "
    "u:object_r:a52sxq_charger_service:s0"
)


def _install_a52sxq_oplus_charger(ctx: PatchContext) -> None:
    """Install the qzcs3/oplus-charger-hal ICharger AIDL service
    (vendor.oplus.hardware.charger@12, refined to drive Samsung's
    batt_full_capacity for the Settings charge limit instead of toggling
    batt_slate_mode), its init service, VINTF manifest, service context and
    SELinux file label."""
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    service_bin = os.path.join(
        repo_root, "device", "a52sxq", "coloros", "bin",
        "vendor.oplus.hardware.charger-V12-service",
    )
    if not os.path.isfile(service_bin):
        ctx.log("Skipping a52sxq oplus charger HAL install; binary missing")
        return

    bin_dir = os.path.join(system_ext, "bin", "hw")
    os.makedirs(bin_dir, exist_ok=True)
    bin_target = os.path.join(
        bin_dir, "vendor.oplus.hardware.charger-V12-service"
    )
    fsops.copy_file(service_bin, bin_target)
    os.chmod(bin_target, 0o755)

    rc_target = os.path.join(
        system_ext, "etc", "init", "a52sxq_oplus_charger.rc"
    )
    os.makedirs(os.path.dirname(rc_target), exist_ok=True)
    with open(rc_target, "w") as f:
        f.write(_A52SXQ_OPLUS_CHARGER_RC)
    os.chmod(rc_target, 0o644)

    vintf_target = os.path.join(
        system_ext, "etc", "vintf", "manifest", "a52sxq_oplus_charger.xml"
    )
    os.makedirs(os.path.dirname(vintf_target), exist_ok=True)
    with open(vintf_target, "w") as f:
        f.write(_A52SXQ_OPLUS_CHARGER_VINTF)
    os.chmod(vintf_target, 0o644)

    fc_path = os.path.join(
        system_ext, "etc", "selinux", "system_ext_file_contexts"
    )
    os.makedirs(os.path.dirname(fc_path), exist_ok=True)
    existing = ""
    if os.path.isfile(fc_path):
        existing = open(fc_path).read()
    if _A52SXQ_OPLUS_CHARGER_FILE_CONTEXT not in existing:
        with open(fc_path, "a") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write(_A52SXQ_OPLUS_CHARGER_FILE_CONTEXT + "\n")

    sc_path = os.path.join(
        system_ext, "etc", "selinux", "system_ext_service_contexts"
    )
    os.makedirs(os.path.dirname(sc_path), exist_ok=True)
    existing = ""
    if os.path.isfile(sc_path):
        existing = open(sc_path).read()
    if "vendor.oplus.hardware.charger.ICharger/default" not in existing:
        with open(sc_path, "a") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write(_A52SXQ_OPLUS_CHARGER_SERVICE_CONTEXT + "\n")

    ctx.log("Installed a52sxq oplus charger HAL (ICharger/default)")


def _patch_a52sxq_selinux_enforcing(
    ctx: PatchContext, stock_root: str | None = None
) -> None:
    """SELinux Enforcing boot support.

    - plat_mac_permissions.xml: signer blocks for the injected PixelOS-signed
      APKs (NfcNci -> seinfo=nfc; ParanoidSense/Iwlan/ImsMediaService ->
      seinfo=platform) so they leave u:r:zygote:s0.
    - plat_file_contexts: labels for device nodes the ColorOS policy never
      declares (/dev/ion, /dev/kmsg_debug). Unlabelled nodes fall back to the
      generic `device` type, which halts every enforcing boot: the Samsung
      keymaster HAL loops on /dev/ion, keystore2 therefore never publishes
      IKeystoreService and vold can never mount /data.
    - system_ext_service_contexts + system_ext_sepolicy(.debug).cil: service
      context + rules for the stub IDisplayPanelFeature binder service, the
      a52sxq_init domain for init.a52sxq.rc oneshots, and allow rules for
      AVCs observed live in permissive.
    """
    if stock_root is None:
        stock_root = os.path.abspath(
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "a52sxq_stock"
            )
        )
    system = ctx.system_root()
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return

    # 1. mac_permissions signer blocks for injected APKs.
    mac_path = os.path.join(
        system, "etc", "selinux", "plat_mac_permissions.xml"
    )
    signer_certs = (
        (
            "nfc",
            os.path.join(
                stock_root, "nfc", "priv-app", "NfcNci", "NfcNci.apk"
            ),
        ),
        ("platform", os.path.join(stock_root, "face", "ParanoidSense.apk")),
    )
    if os.path.isfile(mac_path):
        with open(mac_path, "r", errors="surrogateescape") as f:
            mac = f.read()
        for seinfo, apk in signer_certs:
            if not os.path.isfile(apk):
                ctx.log(f"mac_permissions: {apk} missing, skipped")
                continue
            cert_hex = _extract_apk_v2_cert_hex(apk)
            if not cert_hex:
                ctx.log(f"mac_permissions: no signing cert in {apk}")
                continue
            if cert_hex in mac:
                continue
            block = (
                f'<signer signature="{cert_hex}">'
                f'<seinfo value="{seinfo}"/></signer>'
            )
            if "</policy>" not in mac:
                ctx.log("plat_mac_permissions.xml has no </policy>, skipped")
                break
            mac = mac.replace("</policy>", block + "</policy>")
            ctx.log(
                f"mac_permissions: added {seinfo} signer for {os.path.basename(apk)}"
            )
        with open(mac_path, "w", errors="surrogateescape") as f:
            f.write(mac)

    # 2. Device node labels the ColorOS policy does not carry. /dev/ion is
    #    ion_device in stock Samsung firmware; here ueventd fell back to the
    #    generic `device` type, so vendor.keymaster-4-0 was denied read on it
    #    ~200 times per boot and never registered its HAL. /dev/kmsg_debug is
    #    created by init on userdebug builds and was tmpfs-labelled, which
    #    denied crash_dump the tombstone it was trying to write.
    fc_path = os.path.join(system, "etc", "selinux", "plat_file_contexts")
    fc_line = (
        "/dev/ion u:object_r:ion_device:s0\n"
        "/dev/kmsg_debug u:object_r:kmsg_debug_device:s0\n"
    )
    if os.path.isfile(fc_path):
        with open(fc_path, "r", errors="surrogateescape") as f:
            text = f.read()
        if "u:object_r:ion_device:s0" not in text:
            if not text.endswith("\n"):
                text += "\n"
            text += (
                "# a52sxq: device nodes this policy does not label\n" + fc_line
            )
            with open(fc_path, "w", errors="surrogateescape") as f:
                f.write(text)
            ctx.log(
                "plat_file_contexts: labelled /dev/ion and /dev/kmsg_debug"
            )

    # 3. Service context for the stub IDisplayPanelFeature binder service.
    svc_ctx_path = os.path.join(
        system_ext, "etc", "selinux", "system_ext_service_contexts"
    )
    svc_lines = (
        (
            "a52sxq_displaypanelfeature_service",
            "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature/default "
            "u:object_r:a52sxq_displaypanelfeature_service:s0\n",
        ),
        # Software stand-in for the OnePlus cryptoeng TA (privacy password),
        # registered by system_server; see a52sxq_cryptoeng/.
        (
            "a52sxq_cryptoeng_service",
            "vendor.oplus.hardware.cryptoeng.ICryptoeng/default "
            "u:object_r:a52sxq_cryptoeng_service:s0\n",
        ),
    )
    if os.path.isfile(svc_ctx_path):
        with open(svc_ctx_path, "r", errors="surrogateescape") as f:
            text = f.read()
        added = []
        for label, svc_line in svc_lines:
            if label in text:
                continue
            if not text.endswith("\n"):
                text += "\n"
            text += svc_line
            added.append(label)
        if added:
            with open(svc_ctx_path, "w", errors="surrogateescape") as f:
                f.write(text)
            ctx.log(f"system_ext_service_contexts: added {', '.join(added)}")

    # 3b. com.android.imsstack has no sharedUserId, so with seinfo=platform it
    #     would run as platform_app while com.android.telephony.imsmedia is
    #     android.uid.phone (u:r:radio:s0). Passing the RTP/RTCP socket FDs
    #     from IImsMedia.openSession across platform_app -> radio is rejected
    #     by binder under enforcing (FAILED_TRANSACTION -2147483646 /
    #     CODE_MEDIA_INIT_FAILED), so pin the ImsStack process into the radio
    #     domain as well.
    seapp_path = os.path.join(
        system_ext, "etc", "selinux", "system_ext_seapp_contexts"
    )
    seapp_line = (
        "user=_app seinfo=platform name=com.android.imsstack "
        "isPrivApp=true domain=radio type=radio_data_file\n"
    )
    if os.path.isfile(seapp_path):
        with open(seapp_path, "r", errors="surrogateescape") as f:
            text = f.read()
        if "name=com.android.imsstack" not in text:
            if not text.endswith("\n"):
                text += "\n"
            text += seapp_line
            with open(seapp_path, "w", errors="surrogateescape") as f:
                f.write(text)
            ctx.log("system_ext_seapp_contexts: com.android.imsstack -> radio domain")

    # 3c. Allow appdomain to read read-only device metadata props such as
    #     ro.vendor.oplus.regionmark / market.name / operator and ro.odm.prev.product.*
    #     via the existing vendor_system_prop appdomain read allow rule instead of
    #     falling back to vendor_default_prop.
    prop_ctx_path = os.path.join(
        system_ext, "etc", "selinux", "system_ext_property_contexts"
    )
    prop_ctx_entries = (
        ("ro.vendor.oplus. ", "ro.vendor.oplus.        u:object_r:vendor_system_prop:s0\n"),
        ("ro.odm.prev.product. ", "ro.odm.prev.product.   u:object_r:vendor_system_prop:s0\n"),
    )
    if os.path.isfile(prop_ctx_path):
        with open(prop_ctx_path, "r", errors="surrogateescape") as f:
            text = f.read()
        added_props = []
        for prefix, prop_line in prop_ctx_entries:
            if prefix in text:
                continue
            if not text.endswith("\n"):
                text += "\n"
            text += prop_line
            added_props.append(prefix.strip())
        if added_props:
            with open(prop_ctx_path, "w", errors="surrogateescape") as f:
                f.write(text)
            ctx.log(
                f"system_ext_property_contexts: added {', '.join(added_props)}"
            )

    # 4. CIL rules in system_ext sepolicy (both release and debug variants).
    boot_avcs = ""
    avcs_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "device", "a52sxq", "sepolicy", "a52sxq_boot_avcs.cil",
    )
    if os.path.isfile(avcs_path):
        with open(avcs_path, "r", errors="surrogateescape") as f:
            boot_avcs = f.read().strip("\n")
        for line_number, line in enumerate(boot_avcs.splitlines(), 1):
            if line.lstrip().startswith("#"):
                raise ValueError(f"{avcs_path}:{line_number}: CIL comments must start with ';'")
    for cil in ("system_ext_sepolicy.cil", "system_ext_sepolicy_debug.cil"):
        path = os.path.join(system_ext, "etc", "selinux", cil)
        if not os.path.isfile(path):
            continue
        with open(path, "r", errors="surrogateescape") as f:
            text = f.read()
        # Replace a previously appended block instead of skipping it: with
        # --reuse-cache the tree already carries the rules from an older build,
        # and skipping would silently keep the stale policy (rule updates would
        # never reach the image).
        marker = _A52SXQ_ENFORCING_CIL.strip("\n").splitlines()[0]
        if marker in text:
            text = text[: text.index(marker)].rstrip("\n") + "\n"
        if not text.endswith("\n"):
            text += "\n"
        text += "\n" + _A52SXQ_ENFORCING_CIL
        if boot_avcs:
            text += boot_avcs + "\n"
        with open(path, "w", errors="surrogateescape") as f:
            f.write(text)
        ctx.log(f"{cil}: wrote a52sxq enforcing rules")


def _patch_a52sxq_global_gms(ctx: PatchContext) -> None:
    my_product = ctx.partition_dirs.get("my_product")
    if not my_product:
        return
    target = os.path.join(
        my_product, "etc", "permissions", "oplus_google_cn_gms_features.xml"
    )
    if not os.path.isfile(target):
        return
    content = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<permissions>\n"
        '    <feature name="com.google.android.feature.GOOGLE_BUILD" />\n'
        '    <feature name="com.google.android.feature.GOOGLE_EXPERIENCE" />\n'
        '    <feature name="com.google.android.feature.EXCHANGE_6_2" />\n'
        "</permissions>\n"
    )
    with open(target, "r") as f:
        if f.read() == content:
            return
    with open(target, "w") as f:
        f.write(content)
    ctx.log("Replaced CN GMS feature lock with global Google feature set")

    # Remove the CN GMS kill switch: ColorOS checks oplus.software.disable_cn_gms
    # (oplus-services.jar / OplusExSystemService / Settings) to force-disable
    # com.google.android.gms via disable_gms_apps_settings on every boot.
    control = os.path.join(
        my_product, "etc", "permissions", "oplus.feature.control_cn_gms.xml"
    )
    if os.path.isfile(control):
        os.remove(control)
        ctx.log(
            "Removed oplus.feature.control_cn_gms.xml (CN GMS kill switch)"
        )

    scan_dirs = [
        os.path.join(my_product, "etc", "permissions"),
    ]
    my_region = ctx.partition_dirs.get("my_region")
    if my_region:
        scan_dirs.append(os.path.join(my_region, "etc", "extension"))
    for scan_dir in scan_dirs:
        if not os.path.isdir(scan_dir):
            continue
        for xml in glob.glob(os.path.join(scan_dir, "*.xml")):
            if xml == target or xml == control:
                continue
            with open(xml, "r", errors="replace") as f:
                text = f.read()
            if "oplus.software.disable_cn_gms" not in text:
                continue
            fsops.drop_lines(xml, "oplus.software.disable_cn_gms")
            ctx.log(f"Stripped disable_cn_gms feature from {xml}")


def _patch_performance_manager_stub(out_dir: str) -> bool:
    target = _find_smali(
        out_dir,
        os.path.join("android", "os", "PerformanceManager.smali"),
    )
    if not target:
        return False
    with open(target, "r") as f:
        text = f.read()

    method_re = re.compile(
        r"\.method private static blacklist getPerformanceService\(\)"
        r"Lvendor/oplus/hardware/performance/IPerformance;\n"
        r"    \.locals \d+\n"
        r".*?"
        r"\.end method\n",
        re.S,
    )
    match = method_re.search(text)
    if not match:
        return False

    if "const/4 v0, 0x0\n\n    return-object v0" in match.group(0):
        return False

    replacement = (
        ".method private static blacklist getPerformanceService()"
        "Lvendor/oplus/hardware/performance/IPerformance;\n"
        "    .locals 1\n"
        "\n"
        "    const/4 v0, 0x0\n"
        "\n"
        "    return-object v0\n"
        ".end method\n"
    )
    text = text[: match.start()] + replacement + text[match.end() :]
    with open(target, "w") as f:
        f.write(text)
    return True


def _patch_oplus_refresh_rate_stub(out_dir: str) -> bool:
    changed = False
    stub_body = "    .locals 1\n\n    const/4 v0, 0x0\n\n    return-object v0"

    vrr_mgr = _find_smali(
        out_dir, os.path.join("com", "oplus", "vrr", "OPlusRefreshRateManager.smali")
    )
    if vrr_mgr:
        with open(vrr_mgr, "r") as f:
            text = f.read()
        sig = "getOPlusRefreshRateService()Lcom/oplus/vrr/IOPlusRefreshRate;"
        match, _ = _method_block(text, sig)
        if match and "const/4 v0, 0x0\n\n    return-object v0" not in match.group(0):
            new_text, did = _replace_method_body(text, sig, stub_body)
            if did:
                with open(vrr_mgr, "w") as f:
                    f.write(new_text)
                changed = True

    vrr_inner = _find_smali(
        out_dir,
        os.path.join("com", "oplus", "vrr", "OPlusRefreshRateManager$1.smali"),
    )
    if vrr_inner:
        with open(vrr_inner, "r") as f:
            text = f.read()
        sig = "create()Lcom/oplus/vrr/IOPlusRefreshRate;"
        match, _ = _method_block(text, sig)
        if match and "const/4 v0, 0x0\n\n    return-object v0" not in match.group(0):
            new_text, did = _replace_method_body(text, sig, stub_body)
            if did:
                with open(vrr_inner, "w") as f:
                    f.write(new_text)
                changed = True

    return changed


_OPLUSROM_DISPLAY_PROP = "ro.build.version.oplusrom.display"
_VERSION_LABEL_CLASS = "Landroid/os/PortVersionLabel;"


def _version_label_smali(suffix: str) -> str:
    if '"' in suffix or "\\" in suffix or "\n" in suffix:
        raise ValueError(f"unsupported version label suffix: {suffix!r}")
    return f"""\
.class public final {_VERSION_LABEL_CLASS}
.super Ljava/lang/Object;
.source "PortVersionLabel.java"


# Appends the port tag to the ColorOS version, for Settings only. Other apps
# parse {_OPLUSROM_DISPLAY_PROP} as a version, so they keep the real value.
.method public static apply(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    .registers 4

    if-eqz p1, :keep

    const-string v0, "{_OPLUSROM_DISPLAY_PROP}"

    invoke-virtual {{v0, p0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-eqz v0, :keep

    invoke-virtual {{p1}}, Ljava/lang/String;->isEmpty()Z

    move-result v0

    if-nez v0, :keep

    invoke-static {{}}, Landroid/app/ActivityThread;->currentPackageName()Ljava/lang/String;

    move-result-object v0

    const-string v1, "com.android.settings"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-eqz v0, :keep

    const-string v0, "{suffix}"

    invoke-virtual {{p1, v0}}, Ljava/lang/String;->endsWith(Ljava/lang/String;)Z

    move-result v1

    if-nez v1, :keep

    invoke-virtual {{p1, v0}}, Ljava/lang/String;->concat(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    return-object v0

    :keep
    return-object p1
.end method
"""


def _patch_version_label(out_dir: str, suffix: str) -> bool:
    """Show "<ColorOS version><suffix>" in Settings (About device card).

    Hooks SystemProperties.get() in framework.jar instead of rebuilding
    Settings.apk, which is v3-signed only and would lose its platform
    signature. The helper only rewrites ro.build.version.oplusrom.display, and
    only inside the com.android.settings process.
    """
    props = _find_smali(
        out_dir, os.path.join("android", "os", "SystemProperties.smali")
    )
    if not props:
        return False
    with open(props, "r") as f:
        text = f.read()
    helper_path = os.path.join(os.path.dirname(props), "PortVersionLabel.smali")
    hook = (
        f"    invoke-static {{p0, v0}}, {_VERSION_LABEL_CLASS}->apply("
        "Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;\n\n"
        "    move-result-object v0\n\n"
    )
    changed = False
    for params, native in (
        ("Ljava/lang/String;", "invoke-static {p0}"),
        ("Ljava/lang/String;Ljava/lang/String;", "invoke-static {p0, p1}"),
    ):
        pat = re.compile(
            r"(\.method public static [^\n]*get\(" + re.escape(params) + r"\)"
            r"Ljava/lang/String;\n(?:(?!\.end method).)*?"
            + re.escape(native)
            + r", Landroid/os/SystemProperties;->native_get\([^\n]*\n\n"
            r"    move-result-object v0\n\n)"
            r"(    return-object v0\n)",
            re.S,
        )
        match = pat.search(text)
        if not match:
            return False
        if _VERSION_LABEL_CLASS in match.group(1):
            continue
        text = text[: match.end(1)] + hook + text[match.start(2) :]
        changed = True
    helper = _version_label_smali(suffix)
    old_helper = None
    if os.path.isfile(helper_path):
        with open(helper_path, "r") as f:
            old_helper = f.read()
    if old_helper != helper:
        with open(helper_path, "w") as f:
            f.write(helper)
        changed = True
    if changed:
        with open(props, "w") as f:
            f.write(text)
    return changed


_OPLUS_BRAND_CLASS = "Landroid/app/PortOplusBrand;"
_OPLUS_BRAND_PREFIXES = (
    "com.oplus.",
    "com.coloros.",
    "com.heytap.",
    "com.oneplus.",
    "net.oneplus.",
    "com.nearme.",
    "com.oppo.",
    "com.aiunit",
)
# Oplus builds of AOSP apps that read the brand. Not a com.android. prefix:
# Play Store (com.android.vending) and Chrome must see the real device.
_OPLUS_BRAND_PACKAGES = (
    "com.android.settings",
    "com.android.settings.intelligence",
    "com.android.systemui",
    "com.android.launcher",
    "com.android.contacts",
    "com.android.contactspicker",
    "com.android.incallui",
    "com.android.phone",
    "com.android.server.telecom",
    "com.android.stk",
    "com.android.bluetooth",
    "com.android.providers.contacts",
    "com.android.providers.settings",
    "com.android.wallpaper.livepicker",
)


def _oplus_brand_smali() -> str:
    prefixes = "".join(
        f"""
    const-string v0, "{prefix}"

    invoke-virtual {{p0, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z

    move-result v0

    if-nez v0, :enable
"""
        for prefix in _OPLUS_BRAND_PREFIXES
    )
    packages = "".join(
        f"""
    const-string v0, "{package}"

    invoke-virtual {{v0, p0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-nez v0, :enable
"""
        for package in _OPLUS_BRAND_PACKAGES
    )
    return f"""\
.class public final {_OPLUS_BRAND_CLASS}
.super Ljava/lang/Object;
.source "PortOplusBrand.java"


# The phone identifies as samsung. HeyTap/OnePlus services reject any brand but
# their own, so Oplus processes alone get OnePlus.
.field private static sEnabled:Z


.method public static enable()V
    .registers 1

    const-string v0, "OnePlus"

    sput-object v0, Landroid/os/Build;->BRAND:Ljava/lang/String;

    sput-object v0, Landroid/os/Build;->MANUFACTURER:Ljava/lang/String;

    const/4 v0, 0x1

    sput-boolean v0, {_OPLUS_BRAND_CLASS}->sEnabled:Z

    return-void
.end method

.method static bind(Landroid/app/ActivityThread$AppBindData;)V
    .registers 2

    iget-object v0, p0, Landroid/app/ActivityThread$AppBindData;->appInfo:Landroid/content/pm/ApplicationInfo;

    if-eqz v0, :done

    iget-object v0, v0, Landroid/content/pm/ApplicationInfo;->packageName:Ljava/lang/String;

    invoke-static {{v0}}, {_OPLUS_BRAND_CLASS}->bindPackage(Ljava/lang/String;)V

    :done
    return-void
.end method

.method private static bindPackage(Ljava/lang/String;)V
    .registers 2

    if-eqz p0, :done
{prefixes}{packages}
    :done
    return-void

    :enable
    invoke-static {{}}, {_OPLUS_BRAND_CLASS}->enable()V

    return-void
.end method

.method public static apply(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    .registers 3

    sget-boolean v0, {_OPLUS_BRAND_CLASS}->sEnabled:Z

    if-eqz v0, :keep

    const-string v0, "ro.product.brand"

    invoke-virtual {{v0, p0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-nez v0, :oneplus

    const-string v0, "ro.product.manufacturer"

    invoke-virtual {{v0, p0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-nez v0, :oneplus

    :keep
    return-object p1

    :oneplus
    const-string v0, "OnePlus"

    return-object v0
.end method
"""


def _patch_a52sxq_oplus_brand(out_dir: str) -> bool:
    """Oplus apps and system_server see brand OnePlus, everything else samsung.

    Applied before any app code runs. A missing hook aborts the build: without
    it OPPO/OnePlus account and store services stop working.
    """
    paths = {
        name: _find_smali(out_dir, os.path.join(*name.split("/")) + ".smali")
        for name in (
            "android/os/Build",
            "android/os/SystemProperties",
            "android/app/ActivityThread",
        )
    }
    missing = [name for name, path in paths.items() if not path]
    if missing:
        raise RuntimeError("framework.jar lacks " + ", ".join(missing))
    texts = {}
    for name, path in paths.items():
        with open(path, "r") as f:
            texts[name] = f.read()
    if _OPLUS_BRAND_CLASS in texts["android/app/ActivityThread"]:
        return False

    def sub(name: str, pattern: str, repl: str) -> None:
        texts[name], count = re.subn(
            pattern, repl, texts[name], flags=re.M | re.S
        )
        if count != 1:
            raise RuntimeError(
                f"Oplus brand hook: {count} matches in {name} for {pattern!r}"
            )

    for field in ("BRAND", "MANUFACTURER"):
        sub(
            "android/os/Build",
            rf"^(\.field public static )final ([^\n]*\b{field}:Ljava/lang/String;)",
            r"\1\2",
        )
    first_insn = r"\n    \.(?:locals|registers) \d+\n)(?=\n    [a-z])"
    sub(
        "android/app/ActivityThread",
        r"^(\.method [^\n]* handleBindApplication"
        r"\(Landroid/app/ActivityThread\$AppBindData;\)V" + first_insn,
        r"\1\n    invoke-static/range {p1 .. p1}, "
        + _OPLUS_BRAND_CLASS
        + r"->bind(Landroid/app/ActivityThread$AppBindData;)V\n",
    )
    sub(
        "android/app/ActivityThread",
        r"^(\.method [^\n]* systemMain\(\)Landroid/app/ActivityThread;"
        + first_insn,
        r"\1\n    invoke-static {}, " + _OPLUS_BRAND_CLASS + r"->enable()V\n",
    )
    for params in (
        "Ljava/lang/String;",
        "Ljava/lang/String;Ljava/lang/String;",
    ):
        sub(
            "android/os/SystemProperties",
            r"^(\.method public static [^\n]* get\(" + params + r"\)"
            r"Ljava/lang/String;\n(?:(?!^\.end method).)*?)"
            r"(    return-object v0\n\.end method)",
            r"\1    invoke-static {p0, v0}, "
            + _OPLUS_BRAND_CLASS
            + r"->apply(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;"
            r"\n\n    move-result-object v0\n\n\2",
        )
    for name, path in paths.items():
        with open(path, "w") as f:
            f.write(texts[name])
    helper = os.path.join(
        os.path.dirname(paths["android/app/ActivityThread"]),
        "PortOplusBrand.smali",
    )
    with open(helper, "w") as f:
        f.write(_oplus_brand_smali())
    return True


_A52SXQ_OSENSE_MEM_SCALE = 0.6


def _scale_osense_mem(value: str) -> str:
    """Scale MB thresholds of one <mem> value, keeping appcare percentages.

    Handles both "a|b|c" (memory_config) and "trig-purpose-appcare|..."
    (clear_level) forms; 0 stays 0 (disabled level).
    """

    def scaled(mb: str) -> str:
        n = int(mb)
        return str(int(round(n * _A52SXQ_OSENSE_MEM_SCALE / 50.0)) * 50) if n else "0"

    levels = []
    for level in value.split("|"):
        parts = level.split("-")
        if len(parts) == 3:
            parts = [scaled(parts[0]), scaled(parts[1]), parts[2]]
        elif len(parts) == 1:
            parts = [scaled(parts[0])]
        else:
            return value
        levels.append("-".join(parts))
    return "|".join(levels)


def _patch_a52sxq_osense_memory_thresholds(ctx: PatchContext) -> None:
    """Stop Osense killing apps on every app switch on the 6 GB A52s.

    The A52s reports ~5.5 GB and lands in the total="6" tier, whose
    app_switch/launcher thresholds (smart-force kill below 1600 MB available)
    are stricter than the 8 GB tier and sit right where the phone normally
    idles while switching apps. That produced o-kill(4010) on almost every
    switch. Scale the 6 GB app_switch*/launcher* trigger and purpose values to
    60%; real memory pressure is still handled by lmkd (PSI).
    """
    my_stock = ctx.partition_dirs.get("my_stock")
    if not my_stock:
        return
    path = os.path.join(
        my_stock, "etc", "extension", "sys_osense_appmng_decisionmaker_config.xml"
    )
    if not os.path.isfile(path):
        return
    # newline="" keeps the file's CRLF line endings untouched.
    with open(path, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    new_marker = "<!-- a52sxq: 6/8 GB thresholds scaled -->"
    legacy_marker = "<!-- a52sxq: 6 GB thresholds scaled -->"
    if new_marker in text:
        return
    # Cached trees may already carry the legacy pass where only total="6" was
    # scaled: scale just total="8" and upgrade the marker, never re-scaling 6.
    legacy = legacy_marker in text
    mem_total_re = r'(<mem total="8" value=")([^"]+)(")' if legacy else r'(<mem total="(?:6|8)" value=")([^"]+)(")'

    scene_re = re.compile(
        r'(<scene name="(?:app_switch|launcher)[^"]*">)(.*?)(</scene>)', re.S
    )
    mem_re = re.compile(mem_total_re)
    count = 0

    def fix_scene(match: "re.Match[str]") -> str:
        nonlocal count

        def fix_mem(mem: "re.Match[str]") -> str:
            nonlocal count
            new_value = _scale_osense_mem(mem.group(2))
            if new_value != mem.group(2):
                count += 1
            return mem.group(1) + new_value + mem.group(3)

        return match.group(1) + mem_re.sub(fix_mem, match.group(2)) + match.group(3)

    text = scene_re.sub(fix_scene, text)
    if not count:
        return
    newline = "\r\n" if "\r\n" in text else "\n"
    if legacy:
        text = text.replace(legacy_marker, new_marker, 1)
    else:
        text = text.replace("<resources>", "<resources>" + newline + "    " + new_marker, 1)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    ctx.log(f"Osense: scaled {count} 6/8 GB memory thresholds for a52sxq")


def _arm64_b_target(insn_off: int, word: int) -> int:
    imm26 = word & 0x3FFFFFF
    if imm26 & 0x2000000:
        imm26 -= 0x4000000
    return insn_off + (imm26 << 2)


def _patch_arm64_sret_stub(ctx: PatchContext, filepath: str, symbol_name: str) -> bool:
    """Neutralize a function exported through a `bti c; b <target>` thunk by
    overwriting the target prologue with `stp xzr, xzr, [x8]; ret` (returns a
    zeroed std::shared_ptr via the sret pointer in x8), so callers of
    getQspmhalViaSnapdragonServices() instantly get an empty shared_ptr
    instead of entering the 1-second ISnapdragonServices retry loop."""
    if not os.path.isfile(filepath):
        ctx.log(f"sret-stub: {filepath} not found")
        return False
    with open(filepath, "rb+") as f:
        data = f.read()
        off = _elf64_symbol_file_offset(data, symbol_name)
        if off is None or off + 8 > len(data):
            ctx.log(f"sret-stub: {symbol_name} not found in {filepath}")
            return False
        w0, w1 = struct.unpack_from("<II", data, off)
        if w0 != 0xD503245F or (w1 & 0xFC000000) != 0x14000000:
            ctx.log(f"sret-stub: {symbol_name} is not a bti+b thunk in {filepath}")
            return False
        target = _arm64_b_target(off + 4, w1)
        # x8 carries the sret pointer. Encoding any other base register here
        # writes through garbage and segfaults the caller (system_server).
        patch = bytes.fromhex("1f7d00a9c0035fd6")
        if target + len(patch) > len(data):
            ctx.log(f"sret-stub: target out of range in {filepath}")
            return False
        if data[target : target + len(patch)] == patch:
            return True  # already patched
        if data[target : target + 4] != bytes.fromhex("3f2303d5"):
            ctx.log(f"sret-stub: target lacks paciasp in {filepath}")
            return False
        f.seek(target)
        f.write(patch)
    ctx.log(f"sret-stub: patched {symbol_name} in {os.path.basename(filepath)}")
    return True


def _patch_uah_client64(ctx: PatchContext, filepath: str) -> bool:
    """Kill IUrcc binder probing in liboplus-uah-client.so (arm64):
    uahInit's 2nd bl enters uah_get_urcc_hal_and_link_to_death (probe +
    link-to-death loop) -> `mov w0, #-1; ret`, and urcc_get_hal (sitting
    right after the urccResCtlRequest thunk) -> bare `ret` so every
    urccResCtlRequest no-ops instead of spamming binder transactions."""
    if not os.path.isfile(filepath):
        ctx.log(f"uah-client: {filepath} not found")
        return False
    ok = True
    with open(filepath, "rb+") as f:
        data = f.read()
        # 1. uah_get_urcc_hal_and_link_to_death via uahInit's 2nd bl
        init_off = _elf64_symbol_file_offset(data, "uahInit")
        if init_off is None or init_off + 0x40 > len(data):
            ctx.log(f"uah-client: uahInit not found in {filepath}")
            ok = False
        else:
            bls = []
            for i in range(0, 0x40, 4):
                (w,) = struct.unpack_from("<I", data, init_off + i)
                if (w >> 26) == 0x25:
                    bls.append((init_off + i, _arm64_b_target(init_off + i, w)))
            patch = bytes.fromhex("00008012c0035fd6")
            if len(bls) < 2:
                ctx.log(f"uah-client: uahInit has <2 bl in {filepath}")
                ok = False
            else:
                target = bls[1][1]
                if target + len(patch) > len(data):
                    ok = False
                elif data[target : target + len(patch)] == patch:
                    pass  # already patched
                elif data[target : target + 4] == bytes.fromhex("3f2303d5"):
                    f.seek(target)
                    f.write(patch)
                    ctx.log("uah-client: uah_get_urcc_hal_and_link_to_death stubbed")
                else:
                    ctx.log("uah-client: link_to_death target lacks paciasp")
                    ok = False
        # 2. urcc_get_hal right after the urccResCtlRequest thunk (+0x14)
        sym = "_ZN13urccHalclient17urccResCtlRequestEiiRNSt3__14listIN9UahClient8ResourceENS0_9allocatorIS3_EEEEii"
        thunk = _elf64_symbol_file_offset(data, sym)
        if thunk is None or thunk + 0x1C > len(data):
            ctx.log(f"uah-client: urccResCtlRequest not found in {filepath}")
            ok = False
        else:
            gh = thunk + 0x14
            if data[gh : gh + 4] == bytes.fromhex("c0035fd6"):
                pass  # already patched
            elif data[gh : gh + 8] == bytes.fromhex("3f2303d5ffc301d1"):
                f.seek(gh)
                f.write(bytes.fromhex("c0035fd6"))
                ctx.log("uah-client: urcc_get_hal stubbed to ret")
            else:
                ctx.log("uah-client: urcc_get_hal prologue mismatch")
                ok = False
    return ok


def _patch_uah_log_tags(ctx: PatchContext, filepath: str) -> bool:
    """Strip the brackets from the [UAH_CLIENT] / [UAH_CLIENT_WRAPPER] log
    tags: Android property names cannot contain '[' or ']', so the bracketed
    tags can never be silenced via persist.log.tag.*. Length-preserving."""
    if not os.path.isfile(filepath):
        return False
    with open(filepath, "rb+") as f:
        data = f.read()
        changed = False
        for orig, repl in (
            (b"[UAH_CLIENT]\x00", b"UAH_CLIENT\x00\x00\x00"),
            (b"[UAH_CLIENT_WRAPPER]\x00", b"UAH_CLIENT_WRAPPER\x00\x00\x00"),
        ):
            if orig in data:
                idx = data.find(orig)
                f.seek(idx)
                f.write(repl)
                changed = True
    if changed:
        ctx.log(f"uah-client: de-bracketed log tags in {os.path.basename(filepath)}")
    return changed


def _patch_a52sxq_noisy_services_and_logs(ctx: PatchContext) -> None:
    system = ctx.system_root()
    system_ext = ctx.partition_dirs.get("system_ext")

    if system_ext:
        # #7: oplus_kmsg_wb_helper aborts init second_stage (missing seclabel + /proc/phoenix).
        fsops.rmrf(
            os.path.join(system_ext, "etc", "init", "oplus_kmsg_wb_helper.rc")
        )
        # #8: loc_sys_service retries vendor.qti.gnss.ILocAidlGnss thousands of times;
        # vendor HIDL GNSS already works.
        fsops.rmrf(os.path.join(system_ext, "etc", "init", "loc_sys_service.rc"))

        # #12: minidumpreader SIGSEGVs in readRestartInfo() on every boot.
        debug_rc = os.path.join(
            system_ext, "etc", "init", "init.oplus.debug.rc"
        )
        if os.path.isfile(debug_rc):
            with open(debug_rc, "r") as f:
                rc_text = f.read()
            svc_pat = re.compile(
                r"(^service\s+readdump\s+system/system_ext/bin/minidumpreader\n"
                r"(?:[ \t]+[^\n]*\n)*)",
                re.M,
            )
            match = svc_pat.search(rc_text)
            if match and "\n    disabled\n" not in match.group(1):
                new_rc = (
                    rc_text[: match.end(1)]
                    + "    disabled\n"
                    + rc_text[match.end(1) :]
                )
                with open(debug_rc, "w") as f:
                    f.write(new_rc)
                ctx.log("Disabled minidumpreader (readdump) in init.oplus.debug.rc")

        # #11: silence SchedAssist binderSetThreadUxFlagByIoctl() when binder UX node is absent.
        sched_assist = os.path.join(
            system_ext, "lib64", "libSchedAssistExtImpl.so"
        )
        patch_elf_symbol(
            ctx,
            sched_assist,
            "_ZN7android18SchedAssistExtImpl28binderSetThreadUxFlagByIoctlEii",
            "00008012C0035FD6",
        )

        # #13: ISnapdragonServices 1s infinite retry loop (service never exists).
        for lib in ("libupdateprof.qti.so", "libtrigger-handler.so"):
            _patch_arm64_sret_stub(
                ctx,
                os.path.join(system_ext, "lib64", lib),
                "_Z31getQspmhalViaSnapdragonServicesv",
            )

        # #14: IUrcc binder probing + un-silenceable bracketed log tags.
        _patch_uah_client64(
            ctx, os.path.join(system_ext, "lib64", "liboplus-uah-client.so")
        )
        for libdir in ("lib64", "lib"):
            _patch_uah_log_tags(
                ctx,
                os.path.join(system_ext, libdir, "liboplus-uah-client.so"),
            )

    # #10: silence servicemanager BinderStats spam when /dev/binder_stats is absent.
    servicemanager = os.path.join(system, "bin", "servicemanager")
    hexpatch(
        ctx,
        servicemanager,
        "082040391f050071a10f00543f2303d5",
        "c0035fd61f050071a10f00543f2303d5",
    )


def _patch_a52sxq_subsys_wait(out_dir: str) -> bool:
    """Stop the ISubsysRadio infinite wait: subsystem-framework's
    ClientMessengerHelper blocks 4 threads in ServiceManager.waitForService
    for a OnePlus-only vendor service that never exists on the Samsung
    stack. Probe once with checkService and give up silently instead."""
    target = _find_smali(
        out_dir,
        os.path.join(
            "com", "oplus", "internal", "ClientMessengerHelper$1.smali"
        ),
    )
    if not target:
        return False
    with open(target, "r") as f:
        text = f.read()
    m = re.search(r"\.method public whitelist test-api run\(\)V.*?^\.end method", text, re.S | re.M)
    if not m:
        m = re.search(r"\.method\S* run\(\)V.*?^\.end method", text, re.S | re.M)
    if not m:
        return False
    body = m.group(0)
    if "checkService" in body:
        return False
    invoke = (
        "    invoke-static {v0}, Landroid/os/ServiceManager;"
        "->waitForService(Ljava/lang/String;)Landroid/os/IBinder;\n"
    )
    if body.count(invoke) != 1:
        return False
    after = body.split(invoke, 1)[1]
    # v0 must be clobbered by the next real instruction before the binder
    # result is ever consumed, so dropping the wait result is safe.
    nxt = after.lstrip("\n").lstrip()
    if not nxt.startswith("iget-object v0,"):
        return False
    replacement = (
        "    invoke-static {v0}, Landroid/os/ServiceManager;"
        "->checkService(Ljava/lang/String;)Landroid/os/IBinder;\n"
        "\n"
        "    move-result-object v0\n"
        "\n"
        "    if-nez v0, :cond_a52_subsys_up\n"
        "\n"
        "    return-void\n"
        "\n"
        "    :cond_a52_subsys_up\n"
    )
    new_body = body.replace(invoke, replacement, 1)
    text = text[: m.start()] + new_body + text[m.end():]
    with open(target, "w") as f:
        f.write(text)
    return True


def _patch_a52sxq_network_stack_retry(out_dir: str) -> bool:
    """Stop the OplusNetworkStackManager 10s retry loop: oplusnetworkstack
    is a OnePlus vendor service absent on the Samsung stack, so the null
    branch reschedules itself every 10s forever. Turn the missing-service
    branch into a silent return; the happy path is untouched."""
    target = _find_smali(
        out_dir,
        os.path.join(
            "com", "oplus", "network", "OplusNetworkStackManager.smali"
        ),
    )
    if not target:
        return False
    with open(target, "r") as f:
        text = f.read()
    m = re.search(
        r"\.method(?: public| private)+ static initService\(\)V\n.*?^\.end method",
        text,
        re.S | re.M,
    )
    if not m:
        return False
    body = m.group(0)
    if "initService mNetworkStackService is null, try again in 10s" not in body:
        return False
    retry = re.compile(
        r"\n(    :cond_0\n).*?(    return-void\n)(\.end method)",
        re.S,
    )
    rm = retry.search(body)
    if not rm or "postDelayed" not in rm.group(0):
        return False
    new_body = body[: rm.start()] + "\n" + rm.group(1) + "    return-void\n" + rm.group(3) + body[rm.end():]
    text = text[: m.start()] + new_body + text[m.end():]
    with open(target, "w") as f:
        f.write(text)
    return True


def _patch_a52sxq_ims_sms_fallback(out_dir: str) -> bool:
    """Fall back to CS SMS when Samsung's RIL returns an empty SMSC.

    On carriers where GET_SMSC_ADDRESS comes back empty (e.g. Globe PH),
    ImsStack reports onSendSmsResultError with status=2 (SEND_STATUS_ERROR,
    permanent) and reason=19 (RESULT_INVALID_SMSC_ADDRESS). Android only
    retries over the CS network for status=4 (SEND_STATUS_ERROR_FALLBACK),
    so SMS over VoLTE never falls back. Rewrite exactly that (status=2,
    reason=19) pair to status=4 at the top of onSendSmsResult so the
    fallback logic takes over.
    """
    target = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "internal", "telephony", "ImsSmsDispatcher$4.smali"
        ),
    )
    if not target:
        return False
    with open(target, "r") as f:
        text = f.read()
    # Labels do not survive a baksmali round trip, so detect the injected
    # instructions themselves: 0x13 in v7 only exists inside this patch.
    mm = re.search(
        r"\.method public blacklist onSendSmsResult\(IIIII\)V\n.*?^\.end method",
        text,
        re.S | re.M,
    )
    if mm and "const/16 v7, 0x13" in mm.group(0):
        return False
    # p3 (status) and p4 (reason) live in high registers (v29/v30) which the
    # 4-bit if-ne encoding cannot address, but the method copies them into
    # the low registers v2/v5 at entry and never reads p3/p4 again, so
    # rewriting v2 right after the copies is equivalent to rewriting p3.
    anchor = (
        ".method public blacklist onSendSmsResult(IIIII)V\n"
        "    .locals 26\n"
        "\n"
        "    move-object/from16 v0, p0\n"
        "\n"
        "    move/from16 v1, p2\n"
        "\n"
        "    move/from16 v2, p3\n"
        "\n"
        "    move/from16 v5, p4\n"
        "\n"
        "    move/from16 v6, p5\n"
    )
    if text.count(anchor) != 1:
        return False
    # v7 is a dead scratch register here: nothing has been written to any
    # local yet, so clobbering it before its first real write is safe.
    injection = (
        "\n"
        "    const/4 v7, 0x2\n"
        "\n"
        "    if-ne v2, v7, :cond_a52_sms_fb\n"
        "\n"
        "    const/16 v7, 0x13\n"
        "\n"
        "    if-ne v5, v7, :cond_a52_sms_fb\n"
        "\n"
        "    const/4 v2, 0x4\n"
        "\n"
        "    :cond_a52_sms_fb\n"
    )
    text = text.replace(anchor, anchor + injection, 1)
    with open(target, "w") as f:
        f.write(text)
    return True


_A52SXQ_SMSC_HELPER = """
.method private blacklist a52sxqSmscHex([B)Ljava/lang/String;
    .locals 5

    if-eqz p1, :cond_a52_sim

    array-length v0, p1

    const/4 v1, 0x2

    if-le v0, v1, :cond_a52_sim

    invoke-static {p1}, Lcom/android/internal/telephony/uicc/IccUtils;->bytesToHexString([B)Ljava/lang/String;

    move-result-object v0

    return-object v0

    :cond_a52_sim
    const/4 v4, 0x0

    :try_start_a52
    iget-object v0, p0, Lcom/android/internal/telephony/SMSDispatcher;->mPhone:Lcom/android/internal/telephony/Phone;

    invoke-virtual {v0}, Lcom/android/internal/telephony/Phone;->getIccRecords()Lcom/android/internal/telephony/uicc/IccRecords;

    move-result-object v0

    if-eqz v0, :cond_a52_none

    invoke-virtual {v0}, Lcom/android/internal/telephony/uicc/IccRecords;->getSmscIdentity()Ljava/lang/String;

    move-result-object v0

    if-eqz v0, :cond_a52_none

    const-string v1, "^(?i:tel|sips?):|[@;].*$|[-. ()]"

    const-string v2, ""

    invoke-virtual {v0, v1, v2}, Ljava/lang/String;->replaceAll(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    const-string v1, "\\\\+?[0-9]{5,20}"

    invoke-virtual {v0, v1}, Ljava/lang/String;->matches(Ljava/lang/String;)Z

    move-result v1

    if-eqz v1, :cond_a52_none

    invoke-static {v0}, Landroid/telephony/PhoneNumberUtils;->networkPortionToCalledPartyBCDWithLength(Ljava/lang/String;)[B

    move-result-object v0

    if-eqz v0, :cond_a52_none

    invoke-static {v0}, Lcom/android/internal/telephony/uicc/IccUtils;->bytesToHexString([B)Ljava/lang/String;

    move-result-object v0

    const-string v1, "SMSC missing, using EF_PSISMSC from the SIM"

    invoke-direct {p0, v1}, Lcom/android/internal/telephony/ImsSmsDispatcher;->logd(Ljava/lang/String;)V
    :try_end_a52
    .catch Ljava/lang/RuntimeException; {:try_start_a52 .. :try_end_a52} :catch_a52

    return-object v0

    :catch_a52
    move-exception v0

    :cond_a52_none
    return-object v4
.end method
"""


def _patch_a52sxq_ims_smsc_from_sim(out_dir: str) -> bool:
    """Give ImsStack the SIM's EF_PSISMSC when the RIL has no SMSC.

    Samsung's RIL can return an empty GET_SMSC_ADDRESS, and ImsStack rejects
    an SMS without one before it sends anything. The CS fallback then hides
    that on 2G/3G carriers but cannot work on LTE-only ones (Jio), where every
    outgoing SMS failed at once with RIL SYSTEM_ERR.
    """
    target = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "internal", "telephony", "ImsSmsDispatcher.smali"
        ),
    )
    if not target:
        return False
    with open(target, "r") as f:
        text = f.read()
    if "a52sxqSmscHex" in text:
        return False
    method = re.search(
        r"^\.method public blacklist sendSms\(.*?^\.end method", text, re.S | re.M
    )
    if not method:
        return False
    # v0 holds the "smsc" bytes and v1 is `this`; both are low registers.
    body, count = re.subn(
        r"    if-eqz v0, :cond_\w+\n\s*"
        r"invoke-static \{v0\}, Lcom/android/internal/telephony/uicc/IccUtils;"
        r"->bytesToHexString\(\[B\)Ljava/lang/String;\n",
        "    invoke-direct {v1, v0}, Lcom/android/internal/telephony/"
        "ImsSmsDispatcher;->a52sxqSmscHex([B)Ljava/lang/String;\n",
        method.group(0),
    )
    if count != 1:
        return False
    text = text[: method.start()] + body + text[method.end():]
    with open(target, "w") as f:
        f.write(text.rstrip("\n") + "\n" + _A52SXQ_SMSC_HELPER)
    return True


_A52SXQ_SIM_REFRESH_HELPER = """
.method private blacklist a52sxqRefreshEnabledSimSlot(Lcom/android/internal/telephony/subscription/SubscriptionInfoInternal;)V
    .locals 8

    invoke-virtual {p1}, Lcom/android/internal/telephony/subscription/SubscriptionInfoInternal;->getIccId()Ljava/lang/String;

    move-result-object v0

    if-eqz v0, :cond_a52_ret

    invoke-virtual {v0}, Ljava/lang/String;->isEmpty()Z

    move-result v1

    if-nez v1, :cond_a52_ret

    invoke-static {v0}, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->getStrippedIccid(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    iget-object v1, p0, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->mSimState:[I

    if-eqz v1, :cond_a52_ret

    array-length v2, v1

    const/4 v3, 0x0

    :cond_a52_loop
    if-ge v3, v2, :cond_a52_ret

    aget v4, v1, v3

    const/16 v5, 0xa

    if-eq v4, v5, :cond_a52_check

    const/4 v5, 0x5

    if-ne v4, v5, :cond_a52_next

    :cond_a52_check
    invoke-direct {p0, v3}, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->getIccId(I)Ljava/lang/String;

    move-result-object v4

    if-eqz v4, :cond_a52_next

    invoke-static {v4}, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->getStrippedIccid(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v4

    invoke-virtual {v0, v4}, Ljava/lang/String;->equalsIgnoreCase(Ljava/lang/String;)Z

    move-result v4

    if-eqz v4, :cond_a52_next

    invoke-static {}, Landroid/os/Binder;->clearCallingIdentity()J

    move-result-wide v6

    :try_start_a52
    invoke-direct {p0, v3}, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->updateSubscription(I)V
    :try_end_a52
    .catchall {:try_start_a52 .. :try_end_a52} :catchall_a52

    invoke-static {v6, v7}, Landroid/os/Binder;->restoreCallingIdentity(J)V

    goto :cond_a52_ret

    :catchall_a52
    move-exception v0

    invoke-static {v6, v7}, Landroid/os/Binder;->restoreCallingIdentity(J)V

    throw v0

    :cond_a52_next
    add-int/lit8 v3, v3, 0x1

    goto :cond_a52_loop

    :cond_a52_ret
    return-void
.end method
"""


def _patch_a52sxq_ims_ussd_fallback(out_dir: str) -> bool:
    """Let any IMS USSD start failure fall back to a silent CS redial, and
    swallow the spurious MMI error popup on normal IMS USSD session close.

    AOSP only initiates the CS redial when ImsReasonInfo.getCode() is 146
    (CODE_LOCAL_CALL_CS_RETRY_REQUIRED), but Samsung/MTK IMS stacks report
    generic failure codes for carriers whose USSD only works over CS, so
    VoLTE USSD never falls back. Drop only the code==146 gate inside
    ImsPhoneCallTracker$9.onCallStartFailed; the mUssdMethod != 3
    (USSD_OVER_IMS_ONLY) check right after it is preserved, so carriers
    provisioned for IMS-only USSD keep using IMS and never redial over CS.
    Combined with carrier_ussd_method_int=1 (USSD_OVER_IMS_PREFERRED),
    IMS-capable carriers still use IMS first and everyone gets CS fallback.

    Third, carriers that answer the USSD INVITE with 200 OK and then hang
    up with an empty BYE before any response (Globe PH) trigger
    onCallUssdMessageReceived(mode=-1) with the initial MMI still pending;
    the injected tail redials that over CS instead of erroring the MMI.

    Second, when the network releases an interactive USSD session normally
    (ussdMode == -1 after a mode=1 menu, with no MMI in flight), AOSP
    onIncomingUSSD builds a dummy ImsPhoneMmiCode and calls
    onUssdFinishedError(), flashing the bogus "Connection problem or invalid
    MMI code." popup. Rewriting that one call to cancel() drops the phantom
    session silently; the in-flight error path (a real MMI that failed) is
    untouched.
    """
    changed = False

    target = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "internal",
            "telephony",
            "imsphone",
            "ImsPhoneCallTracker$9.smali",
        ),
    )
    if target:
        with open(target, "r") as f:
            text = f.read()
        file_changed = False
        mm = re.search(
            r"\.method [^\n]*onCallStartFailed\(Lcom/android/ims/ImsCall;Landroid/telephony/ims/ImsReasonInfo;\)V\n.*?^\.end method",
            text,
            re.S | re.M,
        )
        if mm:
            body = mm.group(0)
            gate = re.compile(
                r"    invoke-virtual \{p2\}, Landroid/telephony/ims/ImsReasonInfo;->getCode\(\)I\n"
                r"\n"
                r"    move-result v0\n"
                r"\n"
                r"    const/16 v1, 0x92\n"
                r"\n"
                r"    if-ne v0, v1, :cond_\w+\n"
            )
            # Only strip the gate when the USSD-over-IMS-only guard it feeds
            # is actually present, so :cond_0 cannot become unreachable.
            if gate.search(body) and "-$$Nest$fgetmUssdMethod" in body:
                new_body = gate.sub("", body, count=1)
                text = text[: mm.start()] + new_body + text[mm.end() :]
                file_changed = True

        # Some carriers (Globe PH 51502 on *143#) answer the IMS USSD INVITE
        # with 200 OK and then hang up with an empty BYE before any response:
        # onCallUssdMessageReceived(mode=-1, "") fires with the initial MO MMI
        # still pending, and the stock code just forwards it to
        # ImsPhone.onIncomingUSSD, which errors the MMI out instead of falling
        # back to CS. Intercept the normalized mode==-1 tail: when a pending
        # unanswered dialer USSD exists, drop the phantom MMIs and redial over
        # CS silently (mUssdMethod != 3 keeps honoring USSD_OVER_IMS_ONLY).
        mm = re.search(
            r"\.method [^\n]*onCallUssdMessageReceived\(Lcom/android/ims/ImsCall;ILjava/lang/String;\)V\n.*?^\.end method",
            text,
            re.S | re.M,
        )
        if mm:
            body = mm.group(0)
            if ":cond_a52_ussd_orig" not in body:
                tail = (
                    "    iget-object p0, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;\n"
                    "\n"
                    "    iget-object p0, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->mPhone:Lcom/android/internal/telephony/imsphone/ImsPhone;\n"
                    "\n"
                    "    invoke-virtual {p0, p2, p3}, Lcom/android/internal/telephony/imsphone/ImsPhone;->onIncomingUSSD(ILjava/lang/String;)V\n"
                )
                if body.count(tail) == 1 and "-$$Nest$fgetmUssdMethod" in text:
                    # The injection scratches v0-v2 and clobbers p1; p0 must
                    # stay a valid local frame, so .locals needs 3 registers.
                    locals_m = re.search(r"^    \.locals (\d+)$", body, re.M)
                    new_body = body
                    if locals_m and int(locals_m.group(1)) < 3:
                        new_body = new_body.replace(
                            locals_m.group(0), "    .locals 3", 1
                        )
                    injection = (
                        "    const/4 v0, -0x1\n"
                        "\n"
                        "    if-ne p2, v0, :cond_a52_ussd_orig\n"
                        "\n"
                        "    iget-object v0, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;\n"
                        "\n"
                        "    invoke-static {v0}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->-$$Nest$fgetmUssdMethod(Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;)I\n"
                        "\n"
                        "    move-result v1\n"
                        "\n"
                        "    const/4 v2, 0x3\n"
                        "\n"
                        "    if-eq v1, v2, :cond_a52_ussd_orig\n"
                        "\n"
                        "    iget-object v0, v0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->mPhone:Lcom/android/internal/telephony/imsphone/ImsPhone;\n"
                        "\n"
                        "    invoke-virtual {v0}, Lcom/android/internal/telephony/imsphone/ImsPhone;->getPendingMmiCodes()Ljava/util/List;\n"
                        "\n"
                        "    move-result-object v1\n"
                        "\n"
                        "    invoke-interface {v1}, Ljava/util/List;->iterator()Ljava/util/Iterator;\n"
                        "\n"
                        "    move-result-object v2\n"
                        "\n"
                        "    :cond_a52_ussd_loop\n"
                        "    invoke-interface {v2}, Ljava/util/Iterator;->hasNext()Z\n"
                        "\n"
                        "    move-result p1\n"
                        "\n"
                        "    if-eqz p1, :cond_a52_ussd_orig\n"
                        "\n"
                        "    invoke-interface {v2}, Ljava/util/Iterator;->next()Ljava/lang/Object;\n"
                        "\n"
                        "    move-result-object p1\n"
                        "\n"
                        "    check-cast p1, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;\n"
                        "\n"
                        "    invoke-virtual {p1}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->isPendingUSSD()Z\n"
                        "\n"
                        "    move-result v0\n"
                        "\n"
                        "    if-eqz v0, :cond_a52_ussd_loop\n"
                        "\n"
                        "    invoke-virtual {p1}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->getMessage()Ljava/lang/CharSequence;\n"
                        "\n"
                        "    move-result-object v0\n"
                        "\n"
                        "    if-nez v0, :cond_a52_ussd_loop\n"
                        "\n"
                        "    invoke-virtual {p1}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->getUssdCallbackReceiver()Landroid/os/ResultReceiver;\n"
                        "\n"
                        "    move-result-object v0\n"
                        "\n"
                        "    if-nez v0, :cond_a52_ussd_loop\n"
                        "\n"
                        "    invoke-interface {v1}, Ljava/util/List;->clear()V\n"
                        "\n"
                        "    iget-object v0, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;\n"
                        "\n"
                        "    iget-object v1, v0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->mPhone:Lcom/android/internal/telephony/imsphone/ImsPhone;\n"
                        "\n"
                        "    invoke-virtual {v1}, Lcom/android/internal/telephony/imsphone/ImsPhone;->initiateSilentRedial()V\n"
                        "\n"
                        "    const-string v1, \"USSD IMS closed with mode=-1 before response; falling back to CS via silent redial.\"\n"
                        "\n"
                        "    invoke-virtual {v0, v1}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->log(Ljava/lang/String;)V\n"
                        "\n"
                        "    return-void\n"
                        "\n"
                        "    :cond_a52_ussd_orig\n"
                        "\n"
                    )
                    new_body = new_body.replace(tail, injection + tail, 1)
                    if new_body != body:
                        text = text[: mm.start()] + new_body + text[mm.end() :]
                        file_changed = True

        if file_changed:
            with open(target, "w") as f:
                f.write(text)
            changed = True

    ims_phone = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "internal",
            "telephony",
            "imsphone",
            "ImsPhone.smali",
        ),
    )
    if ims_phone:
        with open(ims_phone, "r") as f:
            text = f.read()
        mm = re.search(
            r"\.method [^\n]*onIncomingUSSD\(ILjava/lang/String;\)V\n.*?^\.end method",
            text,
            re.S | re.M,
        )
        if mm:
            body = mm.group(0)
            # Only the orphan dummy MMI (created by newNetworkInitiatedUssd
            # right before the call) is silenced; the in-flight error path
            # operates on a pre-existing mPendingMMIs entry instead.
            orphan = re.compile(
                r"(Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->newNetworkInitiatedUssd\(Ljava/lang/String;ZLcom/android/internal/telephony/imsphone/ImsPhone;Lcom/android/internal/hidden_from_bootclasspath/com/android/internal/telephony/flags/FeatureFlags;\)Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;\n"
                r"\n"
                r"    move-result-object (?P<reg>[vp]\d+)\n"
                r"\n"
                r"    invoke-virtual \{(?P=reg)\}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->)onUssdFinishedError\(\)V"
            )
            if orphan.search(body):
                new_body = orphan.sub(r"\g<1>cancel()V", body, count=1)
                text = text[: mm.start()] + new_body + text[mm.end() :]
                with open(ims_phone, "w") as f:
                    f.write(text)
                changed = True

    return changed


def _patch_a52sxq_sim_reenable(out_dir: str) -> bool:
    """Un-stick physical SIM re-enable when Samsung RILD stays silent.

    setUiccApplicationsEnabled(true) flips the DB bit and RILD acks
    ENABLE_UICC_APPLICATIONS without ever sending
    UNSOL_RESPONSE_SIM_STATUS_CHANGED (UiccProfile was already LOADED), so
    updateSubscription() never runs and simSlotIndex stays -1 forever; the
    next enable tap is a no-op because the DB bit is already true. When the
    enable path completes and the sub is still slot-less, match its iccId
    against the loaded slots and poke updateSubscription() for the match.
    """
    target = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "internal", "telephony",
            "subscription", "SubscriptionManagerService.smali",
        ),
    )
    if not target:
        return False
    with open(target, "r") as f:
        text = f.read()
    if "a52sxqRefreshEnabledSimSlot" in text:
        return False
    m = re.search(
        r"\.method public blacklist setUiccApplicationsEnabled\(ZI\)V\n.*?^\.end method",
        text,
        re.S | re.M,
    )
    if not m:
        return False
    body = m.group(0)
    if ".locals 6" not in body.split("\n", 1)[1]:
        return False
    # D8 reuses p0/p1 as scratch for the callbacks.forEach() lambda right
    # before :cond_3, so on the fall-through path p0 holds the callback Set
    # and p1 the lambda while the branch path keeps this/boolean - a type
    # conflict the ART verifier rejects the moment our injected code reads
    # either register. Rewrite the lambda onto v0/v5 instead: v0 is dead
    # after the setUiccApplicationsEnabled(IZ)V invoke (its only later read
    # in :cond_4 is unreachable past the callback) and v5 is never read
    # again in the whole method. Fail closed when the clobbering block is
    # not there exactly once so a VerifyError can never ship silently.
    clobber_re = re.compile(
        r"    iget-object p0, p0, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->mSubscriptionManagerServiceCallbacks:Ljava/util/Set;\n"
        r"\n"
        r"    new-instance p1, (Lcom/android/internal/telephony/subscription/SubscriptionManagerService\$\$ExternalSyntheticLambda\d+;)\n"
        r"\n"
        r"    invoke-direct \{p1, p2\}, \1-><init>\(I\)V\n"
        r"\n"
        r"    invoke-interface \{p0, p1\}, Ljava/util/Set;->forEach\(Ljava/util/function/Consumer;\)V\n"
    )

    def _unclobber(m: re.Match) -> str:
        lam = m.group(1)
        return (
            "    iget-object v0, p0, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->mSubscriptionManagerServiceCallbacks:Ljava/util/Set;\n"
            "\n"
            f"    new-instance v5, {lam}\n"
            "\n"
            f"    invoke-direct {{v5, p2}}, {lam}-><init>(I)V\n"
            "\n"
            "    invoke-interface {v0, v5}, Ljava/util/Set;->forEach(Ljava/util/function/Consumer;)V\n"
        )

    body, nclobber = clobber_re.subn(_unclobber, body)
    if nclobber != 1 or "iget-object p0, p0" in body:
        return False
    # Exit of the enable path: restoreCallingIdentity + return-void right
    # after :cond_3. v1 still holds the SubscriptionInfoInternal snapshot and
    # v4 the setUiccApplicationsEnabledExt() result (0 when the Qualcomm ext
    # path did not handle it). Injected after the restore so a throwing
    # updateSubscription() can never leak the cleared calling identity.
    exit_block = (
        "    :cond_3\n"
        "    invoke-static {v2, v3}, Landroid/os/Binder;->restoreCallingIdentity(J)V\n"
        "\n"
        "    return-void\n"
    )
    if body.count(exit_block) != 1:
        return False
    injected = (
        "    :cond_3\n"
        "    invoke-static {v2, v3}, Landroid/os/Binder;->restoreCallingIdentity(J)V\n"
        "\n"
        "    if-eqz p1, :cond_a52_sim_refresh_done\n"
        "\n"
        "    if-nez v4, :cond_a52_sim_refresh_done\n"
        "\n"
        "    invoke-virtual {v1}, Lcom/android/internal/telephony/subscription/SubscriptionInfoInternal;->getSimSlotIndex()I\n"
        "\n"
        "    move-result v6\n"
        "\n"
        "    if-gez v6, :cond_a52_sim_refresh_done\n"
        "\n"
        "    invoke-direct {p0, v1}, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->a52sxqRefreshEnabledSimSlot(Lcom/android/internal/telephony/subscription/SubscriptionInfoInternal;)V\n"
        "\n"
        "    :cond_a52_sim_refresh_done\n"
        "\n"
        "    return-void\n"
    )
    # Bump .locals 6 -> 7 so v6 is a fresh local that never aliases a
    # reference-typed register elsewhere in the method (the dex verifier
    # merges types at branch joins; p0/p1/p2 shift up automatically).
    new_body = body.replace("    .locals 6\n", "    .locals 7\n", 1)
    new_body = new_body.replace(exit_block, injected, 1)
    text = text[: m.start()] + new_body + text[m.end():]
    # Append the helper as a new method at the end of the class.
    if not text.rstrip().endswith(".end method"):
        return False
    text = text.rstrip() + "\n" + _A52SXQ_SIM_REFRESH_HELPER
    with open(target, "w") as f:
        f.write(text)
    return True


def _patch_oos17_frameworks(
    ctx: PatchContext, *, version_label: str | None = None
) -> None:
    system = ctx.system_root()
    fw_dir = os.path.join(system, "framework")
    services_jar = os.path.join(fw_dir, "services.jar")
    oplus_jar = os.path.join(fw_dir, "oplus-services.jar")

    if os.path.isfile(services_jar):

        def edit_services(out_dir: str) -> bool:
            changed = _patch_signature_permission_allowlist(out_dir)
            changed = _patch_shared_uid_allowlist(out_dir) or changed
            changed = _patch_a52sxq_fod_services(out_dir) or changed
            changed = _patch_a52sxq_face_sense(out_dir) or changed
            changed = _patch_a52sxq_aod_dt2w(out_dir) or changed
            changed = _patch_a52sxq_usb_plugged_type(out_dir) or changed
            cds = _find_smali(
                out_dir,
                os.path.join(
                    "com",
                    "android",
                    "server",
                    "display",
                    "color",
                    "ColorDisplayService.smali",
                ),
            )
            if cds:
                with open(cds, "r") as f:
                    text = f.read()
                new_text, count = _COLOR_MODE_THROW_RE.subn(
                    r"\1    return-void\n\2", text, count=1
                )
                if count:
                    with open(cds, "w") as f:
                        f.write(new_text)
                    changed = True
            return changed

        if edit_framework(services_jar, edit_services, no_debug_info=True):
            _remove_stale_profiles(services_jar)
        fsops.rmrf(os.path.join(fw_dir, "oat", "arm64", "services.*"))
        fsops.rmrf(os.path.join(fw_dir, "services.jar.fsv_meta"))

    framework_jar = os.path.join(fw_dir, "framework.jar")
    if os.path.isfile(framework_jar):

        def edit_framework_jar(out_dir: str) -> bool:
            changed = _patch_performance_manager_stub(out_dir)
            changed = _patch_oplus_refresh_rate_stub(out_dir) or changed
            if version_label:
                changed = (
                    _patch_version_label(out_dir, version_label) or changed
                )
            changed = _patch_a52sxq_oplus_brand(out_dir) or changed
            return changed

        if edit_framework(
            framework_jar, edit_framework_jar, no_debug_info=True
        ):
            _remove_stale_profiles(framework_jar)
        fsops.rmrf(os.path.join(fw_dir, "oat", "arm64", "framework.*"))
        fsops.rmrf(os.path.join(fw_dir, "framework.jar.fsv_meta"))

    if os.path.isfile(oplus_jar):

        def edit_oplus(out_dir: str) -> bool:
            changed = _replace_wait_for_service(out_dir)
            changed = _patch_a52sxq_udfps_bridge(out_dir) or changed
            changed = _patch_a52sxq_plus_key_chord(out_dir) or changed
            changed = _patch_a52sxq_raise_to_wake(out_dir) or changed
            changed = _patch_a52sxq_touch_node_fallback(out_dir) or changed
            changed = _patch_a52sxq_face_camera_state(out_dir) or changed
            changed = (
                _patch_a52sxq_display_panel_feature_stub(out_dir) or changed
            )
            changed = _patch_a52sxq_cryptoeng(out_dir) or changed

            theia = _find_smali(
                out_dir,
                os.path.join(
                    "com", "android", "server", "theia", "TheiaUtil.smali"
                ),
            )
            if theia:
                with open(theia, "r") as f:
                    text = f.read()
                for sig in (
                    "notePowerkeyProcessEvent(Ljava/lang/String;ZZ)V",
                    "notePowerkeyProcessStagePoint(Ljava/lang/String;)V",
                ):
                    text, did = _stub_void_method(text, sig)
                    changed = changed or did
                with open(theia, "w") as f:
                    f.write(text)

            game_gpu = _find_smali(
                out_dir,
                os.path.join(
                    "com",
                    "android",
                    "server",
                    "app",
                    "features",
                    "GameGpuControlPanel.smali",
                ),
            )
            if game_gpu:
                with open(game_gpu, "r") as f:
                    text = f.read()
                new_text, did = _stub_void_method_overloads(
                    text, "onBootCompleted"
                )
                if did:
                    with open(game_gpu, "w") as f:
                        f.write(new_text)
                    changed = True

            app_errors = _find_smali(
                out_dir,
                os.path.join(
                    "com", "android", "server", "am", "AppErrorsExtImpl.smali"
                ),
            )
            if app_errors:
                with open(app_errors, "r") as f:
                    text = f.read()
                new_text, did = _stub_void_method(
                    text,
                    "notifyZygoteProcessAppCrashed("
                    "Landroid/content/Context;"
                    "Lcom/android/server/am/ProcessRecord;)V",
                )
                if did:
                    with open(app_errors, "w") as f:
                        f.write(new_text)
                    changed = True

            zen = _find_smali(
                out_dir,
                os.path.join(
                    "com",
                    "android",
                    "server",
                    "zenmode",
                    "ZenModeManagerExtImpl.smali",
                ),
            )
            if zen:
                with open(zen, "r") as f:
                    text = f.read()
                zen_re = re.compile(
                    r"^(    iget-object (v\d+), p0, "
                    r"Lcom/android/server/zenmode/ZenModeManagerExtImpl;"
                    r"->mNotificationLight:"
                    r"Lcom/android/server/lights/LogicalLight;\n)"
                    r"(\n)"
                    r"(    invoke-virtual \{\2\}, "
                    r"Lcom/android/server/lights/LogicalLight;"
                    r"->turnOff\(\)V\n)",
                    re.M,
                )
                new_text, count = zen_re.subn(
                    r"\1\n    if-eqz \2, :cond_no_notif_light\n\n"
                    r"\4\n    :cond_no_notif_light\n",
                    text,
                    count=1,
                )
                if count:
                    with open(zen, "w") as f:
                        f.write(new_text)
                    changed = True

            return changed

        if edit_framework(oplus_jar, edit_oplus, no_debug_info=True):
            _remove_stale_profiles(oplus_jar)
        fsops.rmrf(os.path.join(fw_dir, "oat", "arm64", "oplus-services.*"))
        fsops.rmrf(os.path.join(fw_dir, "oplus-services.jar.fsv_meta"))

    subsys_jar = os.path.join(fw_dir, "subsystem-framework.jar")
    if os.path.isfile(subsys_jar) and edit_framework(
        subsys_jar, _patch_a52sxq_subsys_wait, no_debug_info=True
    ):
        _remove_stale_profiles(subsys_jar)
        fsops.rmrf(subsys_jar + ".fsv_meta")
        fsops.rmrf(os.path.join(fw_dir, "boot-subsystem-framework.*"))
        fsops.rmrf(os.path.join(fw_dir, "arm64", "boot-subsystem-framework.*"))
        fsops.rmrf(
            os.path.join(fw_dir, "oat", "arm64", "subsystem-framework.*")
        )
        ctx.log("Patched ISubsysRadio wait out of subsystem-framework")

    telephony_jar = os.path.join(fw_dir, "telephony-common.jar")
    if os.path.isfile(telephony_jar):

        def edit_telephony(out_dir: str) -> bool:
            changed = _patch_a52sxq_ims_sms_fallback(out_dir)
            changed = _patch_a52sxq_ims_smsc_from_sim(out_dir) or changed
            changed = _patch_a52sxq_ims_ussd_fallback(out_dir) or changed
            changed = _patch_a52sxq_sim_reenable(out_dir) or changed
            return changed

        if edit_framework(telephony_jar, edit_telephony, no_debug_info=True):
            _remove_stale_profiles(telephony_jar)
            fsops.rmrf(telephony_jar + ".fsv_meta")
            fsops.rmrf(os.path.join(fw_dir, "boot-telephony-common.*"))
            fsops.rmrf(
                os.path.join(fw_dir, "arm64", "boot-telephony-common.*")
            )
            fsops.rmrf(
                os.path.join(fw_dir, "oat", "arm64", "telephony-common.*")
            )
            ctx.log("Patched SMS/USSD fallback + SIM re-enable in telephony-common")

    ext = ctx.partition_dirs.get("system_ext")
    if ext:
        fw_ext = os.path.join(ext, "framework")
        for jar_name, oat_globs in (
            (
                "oplus-wifi-service.jar",
                ("oplus-wifi-service.*",),
            ),
            (
                "oplus-telephony-common.jar",
                (
                    "oplus-telephony-common.odex*",
                    "oplus-telephony-common.vdex*",
                ),
            ),
        ):
            jar = os.path.join(fw_ext, jar_name)
            if os.path.isfile(jar) and edit_framework(
                jar, _patch_a52sxq_network_stack_retry, no_debug_info=True
            ):
                _remove_stale_profiles(jar)
                fsops.rmrf(jar + ".fsv_meta")
                for glob_pat in oat_globs:
                    fsops.rmrf(
                        os.path.join(fw_ext, "oat", "arm64", glob_pat)
                    )
                ctx.log("Patched OplusNetworkStack retry out of " + jar_name)


def patch(ctx: PatchContext) -> None:
    system_dir = ctx.partition_dirs["system"]
    my_product = ctx.partition_dirs.get("my_product")
    odm = ctx.partition_dirs.get("odm")
    system = ctx.system_root()

    patch_binder_monitor(ctx)

    if my_product and odm:
        my_product_audio_config = os.path.join(
            my_product, "etc", "audio_policy_configuration.xml"
        )
        odm_audio_config = os.path.join(
            odm, "etc", "virtual_audio_policy_configuration.xml"
        )
        mystic_path = "/system/mystic/virtual_audio_policy_configuration.xml"

        if os.path.exists(odm_audio_config):
            fsops.copy_file(odm_audio_config, os.path.join(system, "mystic"))

            if os.path.exists(my_product_audio_config):
                with open(my_product_audio_config, "r+") as f:
                    data = f.read()
                    data = data.replace(
                        "/odm/etc/virtual_audio_policy_configuration.xml",
                        mystic_path,
                    )

                    f.seek(0)
                    f.write(data)
                    f.truncate()

    phh_files = [
        "etc/fake_audio_policy_volume.xml",
        "etc/usb_audio_policy_configuration.xml",
    ]

    for i in phh_files:
        fsops.rmrf(os.path.join(system, i))

    # Merge my_* build.props so the build info reflects the device.
    for partition in ctx.image_files:
        if not partition.startswith("my_"):
            continue

        partition_dir = ctx.partition_dirs[partition]
        partition_prop_path = f"{partition_dir}/build.prop"
        if not os.path.exists(partition_prop_path):
            partition_prop_path = f"{partition_dir}/etc/build.prop"
            if not os.path.exists(partition_prop_path):
                continue

        remove_props = [
            "ro.product.odm.model",
            "ro.product.first_api_level",
            "ro.product.model",
            "ro.product.name",
            "ro.product.vendor.name",
            "ro.product.device",
            "ro.product.vendor.model",
            "ro.product.odm.name",
            "ro.product.bootimage.model",
            "ro.product.bootimage.name",
            "ro.zygote",
        ]

        for i in remove_props:
            fsops.drop_lines(partition_prop_path, i)

        if ctx.is_android_at_least(17):
            _strip_conflicting_props(partition_prop_path)

        fsops.append_file(
            partition_prop_path, f"{system_dir}/system/build.prop"
        )

        system_prop = ctx.reload_props(
            "system", f"{system_dir}/system/build.prop"
        )

        ctx.info.device_brand = system_prop.get_device_brand()
        ctx.info.device_manufacturer = system_prop.get_device_manufacturer()
        ctx.info.device_model = (
            system_prop.get_market_name() or system_prop.get_device_model()
        )
        ctx.info.device_codename = system_prop.get_device()
        ctx.info.build_fingerprint = system_prop.get_build_fingerprint()


def patch_frameworks(ctx: PatchContext) -> None:
    if not ctx.is_android_at_least(17):
        return
    _patch_oos17_frameworks(ctx)


def after_rom_patches(ctx: PatchContext) -> None:
    if not ctx.is_android_at_least(17):
        return

    _patch_surfaceflinger_hwc(ctx)
    _patch_a52sxq_libui_fod_usage(ctx)
    _patch_a52sxq_noisy_services_and_logs(ctx)
    _patch_inputflinger_powerkey(ctx)
    _patch_bluetooth_ldac(ctx)
    _patch_oplus_performance_hal(ctx)
    _prepare_laurel_bpf_compat(ctx)
    _prepare_a52sxq_bpf_compat(ctx)
    _ensure_zygote_and_mediaserver(ctx)
    _ensure_llndk_camera_metadata(ctx)
    _clean_multimedia_daemon_list(ctx)
    _clean_op15_overlays_and_features(ctx)
    _clean_stock_system_props(ctx)
    _patch_nfc_crash(ctx)
    _install_a52sxq_ims_and_nfc(ctx)
    _patch_a52sxq_imsmedia_aaudio_timeout(ctx)
    _install_a52sxq_face_unlock(ctx)
    _install_a52sxq_vintf_manifest(ctx)
    _patch_a52sxq_global_gms(ctx)
    _patch_a52sxq_usb_init(ctx)
    _patch_a52sxq_carrier_config(ctx)
    _install_a52sxq_ringtones(ctx)
    _fix_oplus_opex_avbkey(ctx)
    _patch_a52sxq_weather_wallpaper(ctx)
    _apply_a52sxq_device_info(ctx)
    _apply_a52sxq_identity(ctx)


_WEATHER_ONSTART_ANCHOR = (
    b"    for i = 1, #pending do\n"
    b"        local item = pending[i]\n"
    b"        self:_handleEvent(item.sys, item.event)\n"
    b"    end\n"
    b"end"
)

_WEATHER_ONSTART_FALLBACK = (
    b"    for i = 1, #pending do\n"
    b"        local item = pending[i]\n"
    b"        self:_handleEvent(item.sys, item.event)\n"
    b"    end\n"
    b"    if self.screenInfo == nil then\n"
    b"        local baseWidth = 1080.0\n"
    b"        local baseHeight = 2400.0\n"
    b"        local size = COE.Vector2f(baseWidth, baseHeight)\n"
    b"        local sysInfo = {\n"
    b"            screenRatio = 1.0,\n"
    b"            sys = sys,\n"
    b"            size = size,\n"
    b"            baseWidth = baseWidth,\n"
    b"            baseHeight = baseHeight,\n"
    b"            orthoScale = 1.0,\n"
    b"        }\n"
    b"        self.screenInfo = sysInfo\n"
    b"        weatherModule:layout(sysInfo)\n"
    b"        COE.LOGI(TAG, 'onStart fallback layout 1080x2400')\n"
    b"        CameraFsmManager.preparePostDrawNextUpdate()\n"
    b"        DrawingSession.postDraw()\n"
    b"    end\n"
    b"end"
)


def _patch_a52sxq_weather_wallpaper(ctx: PatchContext) -> None:
    """Ensure WeatherEntry:onStart lays out FBOs when surface matches 1080x2400."""
    my_product = ctx.partition_dirs.get("my_product")
    if not my_product:
        return
    coz_path = os.path.join(
        my_product,
        "decouping_wallpaper",
        "common",
        "wallpaper_group",
        "coe2_coz_weather",
        "weather.coz2",
    )
    if not os.path.isfile(coz_path):
        return

    import lz4.frame

    with open(coz_path, "rb") as f:
        raw = f.read()
    if len(raw) <= 12 or raw[:4] != b"COZ2":
        ctx.log(f"[oplus] Skipping unexpected weather.coz2 header: {coz_path}")
        return

    dec = lz4.frame.decompress(raw[12:])
    if len(dec) < 8 or dec[:4] != b"L4D1":
        ctx.log(f"[oplus] Skipping unexpected weather.coz2 archive: {coz_path}")
        return

    count = struct.unpack("<I", dec[4:8])[0]
    off = 8
    entries: list[list[bytes]] = []
    for _ in range(count):
        plen, dlen = struct.unpack("<II", dec[off : off + 8])
        off += 8
        p = dec[off : off + plen]
        off += plen
        d = dec[off : off + dlen]
        off += dlen
        entries.append([p, d])

    patched = False
    for entry in entries:
        if entry[0] == b"script/WeatherEntry.lua":
            if b"onStart fallback layout 1080x2400" in entry[1]:
                return
            if _WEATHER_ONSTART_ANCHOR not in entry[1]:
                ctx.log("[oplus] WeatherEntry.lua anchor not found; skipping weather.coz2")
                return
            entry[1] = entry[1].replace(_WEATHER_ONSTART_ANCHOR, _WEATHER_ONSTART_FALLBACK, 1)
            patched = True
            break

    if not patched:
        ctx.log("[oplus] WeatherEntry.lua not found in weather.coz2; skipping")
        return

    buf = bytearray(b"L4D1") + struct.pack("<I", len(entries))
    for p, d in entries:
        buf += struct.pack("<II", len(p), len(d)) + p + d

    comp = lz4.frame.compress(bytes(buf), compression_level=lz4.frame.COMPRESSIONLEVEL_MAX)
    with open(coz_path, "wb") as f:
        f.write(raw[:8] + struct.pack("<I", len(buf)) + comp)
    ctx.log("[oplus] Patched weather.coz2 (WeatherEntry.lua 1080x2400 layout fallback)")
