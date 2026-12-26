#!/usr/bin/env python3
"""
Direct ColorOS / HyperOS / MagicOS / OriginOS firmware-to-TWRP port pipeline for Samsung Galaxy A52s 5G
(SM-A528B / a52sxq). Bypasses the generic GSI build flow: no Phh/Treble
bloat, no laurel_sprout patches, no avbtool signing — only the MysticGSI +
a52sxq patches verified on-device.
"""

import argparse
import collections
import concurrent.futures
import glob
import gzip
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import zipfile
import zlib
from collections.abc import Sequence

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from port.core import fsops  # noqa: E402
from port import debloat  # noqa: E402

SUPER_SIZE = 10_643_046_400
SUPER_GROUP = "samsung_dynamic_partitions"
RESERVED_VENDOR_ODM_BYTES = 1_300_000_000
MAX_SYSTEM_PRODUCT_BYTES = SUPER_SIZE - RESERVED_VENDOR_ODM_BYTES
# Optional --bundle images for a standalone zip, flashed byte-for-byte (never
# patched). Logical ones live in super next to system/product.
ZIP_DEFLATE_LEVEL = 6

BUNDLE_LOGICAL = ("vendor", "odm")
BUNDLE_PHYSICAL = ("boot", "dtbo", "vendor_boot", "vbmeta", "vbmeta_system")
# vbmeta sits on a write-protected UFS LUN (sde) on a52sxq: recovery gets
# EROFS even though blockdev --getro is 0. Only Odin/Download mode writes it.
# vbmeta_system is skipped in recovery too: the bundled donor image carries
# flags=0x0 AVB hashes for the donor's own system/system_ext/product, which do
# not match this port's rebuilt partitions and must never be flashed.
BUNDLE_RECOVERY_READONLY = ("vbmeta", "vbmeta_system")
# Bundled by default when present (gitignored, dumped from the device).
DEFAULT_BUNDLE_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "a52sxq_stock", "bundle")
)
# Selectable complete image sets for --kernel. The default bundle is 5.4
# (matches the PixelOS 5.4 vendor modules and stock's 3-rev DTBO covering
# board revisions 00/01/02). 6.12 is experimental and ships only a board-id 02
# DTBO, so r00/r01 units fail to find a matching overlay.
KERNEL_BUNDLE_DIRS = {
    "5.4": os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "a52sxq_stock", "bundle-5.4")
    ),
    "6.12": os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "a52sxq_stock", "bundle-6.12")
    ),
}
DEFAULT_KERNEL = "5.4"
# Appended to the ColorOS version in Settings > About device.
A52SXQ_VERSION_LABEL = " | quxng"

A52SXQ_PARTITIONS = (
    "system",
    "system_ext",
    "product",
    "mi_ext",
    "product_h",
    "hw_product",
    "preas",
    "preavs",
    "cust",
    "vendor",
    "my_product",
    "my_stock",
    "my_region",
    "my_bigball",
    "my_heytap",
    "my_carrier",
    "my_engineering",
    "my_company",
    "my_manifest",
    "my_preload",
    "my_reserve",
)

ORIGINOS_PARTITIONS = ("system", "system_ext", "product")

# ColorOS CN widget picker: Quick Glance hosts the launcher's Card Store
# (Widgets button), and the Intelligent Service Framework renders its cards.
# Kept by default; --no-cn-cards removes both.
CN_CARD_PATHS = (
    "my_stock/app/AssistantScreen",
    "my_stock/app/CardService",
)

HONOR_FOLDED_PARTITIONS = ("product_h", "hw_product", "preas", "preavs", "cust")
HONOR_ROM_TYPES = ("magicos", "harmonyos", "emui")

DEBLOAT_PATHS = tuple(
    debloat.load_debloat_file(
        os.path.join(REPO_ROOT, "configs", "debloat_coloros.txt")
    )
)


DEVICE_DIR = os.path.join(REPO_ROOT, "device", "a52sxq")
STOCK_DIR = os.path.join(REPO_ROOT, "a52sxq_stock")

# Never touch stock live wallpapers (user preference: no transcoding).
PROTECTED_GLOBS = ("pagani_*.mp4",)


def default_log(message: str) -> None:
    print(message, flush=True)


class _PhaseTimer:
    """Logs elapsed seconds per build phase."""

    def __init__(self, log):
        self.log = log
        self.t0 = time.monotonic()

    def mark(self, name: str) -> None:
        now = time.monotonic()
        self.log(f"[timing] {name}: {now - self.t0:.1f}s")
        self.t0 = now


def target_partitions_for_firmware(firmware: str) -> tuple[str, ...]:
    """Selects the minimal payload set for Vivo donor zips."""
    if os.path.isdir(firmware):
        return A52SXQ_PARTITIONS
    try:
        with zipfile.ZipFile(firmware) as archive:
            if any(
                name.startswith("oem_zip/") and name.endswith(".zip")
                for name in archive.namelist()
            ):
                return ORIGINOS_PARTITIONS
    except (OSError, zipfile.BadZipFile):
        pass
    return A52SXQ_PARTITIONS


def extract_and_unpack(
    firmware: str,
    work_dir: str,
    reuse_cache: bool = False,
    log=default_log,
    partitions: Sequence[str] | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Extracts partitions from the firmware and unpacks them into
    <work_dir>/unpacked/<part>/. With reuse_cache, skips extraction when
    the unpacked tree already exists. Returns (partition_dirs, labels_dir)."""
    import port
    from port.extractor import extract_firmware

    partitions = tuple(partitions or target_partitions_for_firmware(firmware))
    raw_imgs = os.path.join(work_dir, "raw_imgs")
    unpacked_root = os.path.join(work_dir, "unpacked")
    labels_root = os.path.join(work_dir, "stock_labels")

    if reuse_cache and os.path.isdir(os.path.join(unpacked_root, "system")):
        log("Reusing cached unpacked partition tree (--reuse-cache)")
    else:
        if os.path.isdir(firmware):
            source = firmware
        else:
            source = firmware
        shutil.rmtree(raw_imgs, ignore_errors=True)
        shutil.rmtree(unpacked_root, ignore_errors=True)
        os.makedirs(raw_imgs, exist_ok=True)
        if os.path.isdir(source):
            log(f"Using pre-extracted firmware images from {source}")
            for name in partitions:
                for ext in (".img", ".img.ext4", ".img.erofs"):
                    candidate = os.path.join(source, name + ext)
                    if os.path.isfile(candidate):
                        shutil.copyfile(
                            candidate, os.path.join(raw_imgs, name + ".img")
                        )
                        break
        else:
            log(f"Extracting {os.path.basename(source)} (this takes a while)...")
            rc = extract_firmware(
                archive_path=source,
                output_dir=raw_imgs,
                target_partitions=list(partitions),
                logger=log,
            )
            if rc != 0:
                raise RuntimeError("firmware extraction failed")

        shutil.rmtree(labels_root, ignore_errors=True)
        os.makedirs(labels_root, exist_ok=True)
        for name in partitions:
            image = os.path.join(raw_imgs, name + ".img")
            if not os.path.isfile(image):
                continue
            out = os.path.join(unpacked_root, name)
            fs_type = port.detect_filesystem(image)
            log(f"Unpacking {name} ({fs_type})")
            rc = port.unpack_filesystem(image, out, fs_type=fs_type, logger=log)
            if rc != 0:
                raise RuntimeError(f"failed to unpack {name}")
            labels = port.read_labels(image, fs_type, logger=log)
            if labels is not None:
                with open(os.path.join(labels_root, name + ".json"), "w") as f:
                    json.dump(labels, f)
            # Unpacked, so drop it now: all of them together are ~10 GB.
            os.remove(image)

    if not (reuse_cache and os.path.isdir(os.path.join(unpacked_root, "system"))):
        # raw_imgs holds multi-GB compressed partition images that are no
        # longer needed once unpacked/ exists — reclaim ~9 GB of peak disk.
        shutil.rmtree(raw_imgs, ignore_errors=True)

    partition_dirs = {}
    for name in partitions:
        path = os.path.join(unpacked_root, name)
        if os.path.isdir(path):
            partition_dirs[name] = path
    if "system" not in partition_dirs:
        raise RuntimeError("no unpacked system partition found")
    return partition_dirs, labels_root


def _copy_tree(src: str, dst: str, log=default_log) -> None:
    if not os.path.isdir(src):
        return
    if sys.platform == "darwin":
        # cp -c = APFS clonefile: instant copy-on-write copies for the ~10 GB
        # of unpacked partition trees assembled into stage/ each build.
        # CoW is safe where hardlinks are not: patches editing staged files
        # never touch the cached unpacked tree.
        try:
            os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
            if not os.path.exists(dst):
                res = subprocess.run(
                    ["cp", "-Rc", src, dst], capture_output=True, text=True
                )
            else:
                os.makedirs(dst, exist_ok=True)
                res = subprocess.run(
                    ["cp", "-Rc", src + "/.", dst],
                    capture_output=True,
                    text=True,
                )
            if res.returncode == 0:
                return
            log(f"cp -c fallback ({res.stderr.strip()}); using copytree")
        except OSError:
            pass
    shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)


A52SXQ_HDR_PROPS = [
    "ro.surface_flinger.has_HDR_display=false",
    "persist.sys.feature.uhdr.support=false",
]


def _append_props_dedup(prop_path: str, lines: list[str]) -> int:
    """Appends key=value lines to prop_path, replacing existing keys in place."""
    existing = {}
    if os.path.isfile(prop_path):
        with open(prop_path, "r", errors="surrogateescape") as f:
            body_lines = f.read().splitlines()
    else:
        body_lines = []
    for line in body_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            existing[key] = line

    added = 0
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        if key in existing:
            body_lines = [
                (f"{key}={value}"
                 if line.strip().split("=", 1)[0].strip() == key
                 and not line.strip().startswith("#") else line)
                for line in body_lines
            ]
            existing[key] = f"{key}={value}"
        else:
            body_lines.append(f"{key}={value}")
            existing[key] = f"{key}={value}"
        added += 1
    os.makedirs(os.path.dirname(prop_path), exist_ok=True)
    with open(prop_path, "w", errors="surrogateescape") as f:
        f.write("\n".join(body_lines).rstrip("\n") + "\n")
    return added


A52SXQ_CAMERA = ("org.lineageos.aperture", "org.lineageos.aperture.CameraLauncher")
# Default OplusLauncher hotseat (dock), left to right. The first installed app
# of a slot wins: Global donors ship Google Messages, CN ones Oplus Messages.
A52SXQ_DOCK_FAVORITES = (
    (("com.android.contacts", "com.android.contacts.DialtactsActivityAlias"),),
    (
        (
            "com.google.android.apps.messaging",
            "com.google.android.apps.messaging.ui.ConversationListActivity",
        ),
        ("com.android.mms", "com.android.mms.ui.ConversationList"),
    ),
    (("com.android.chrome", "com.google.android.apps.chrome.Main"),),
    (A52SXQ_CAMERA,),
)


def _stock_camera_to_aperture(text: str) -> str:
    """Points the workspace entries of the removed Oplus camera at Aperture."""

    def swap(match: re.Match) -> str:
        entry = match.group(0)
        if 'launcher:packageName="com.oplus.camera"' not in entry:
            return entry
        for attr, value in zip(("packageName", "className"), A52SXQ_CAMERA):
            entry = re.sub(
                rf'launcher:{attr}="[^"]*"', f'launcher:{attr}="{value}"', entry
            )
        return entry

    return re.sub(r"<favorite\b[^>]*>", swap, text)


def _patch_a52sxq_launcher_dock(stage_system: str, log=default_log) -> bool:
    """Puts Aperture in the default OplusLauncher dock.

    The CN workspaces in my_product/etc/launcher point at removed browser and
    camera packages, so their whole hotseat is rewritten. Global donors use the
    regional ones in my_product/cust/<region>, whose other slots work as they
    are. Returns True when at least one workspace was changed."""
    my_product = os.path.join(stage_system, "my_product")
    default_dir = os.path.join(my_product, "etc", "launcher")
    patched = []
    for path in sorted(
        glob.glob(os.path.join(default_dir, "default_workspace*.xml"))
        + glob.glob(
            os.path.join(
                my_product, "cust", "*", "etc", "launcher", "default_workspace*.xml"
            )
        )
    ):
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
        new_text = _stock_camera_to_aperture(text)
        marker = "<!-- Hotseat"
        if os.path.dirname(path) == default_dir and marker in new_text:
            slots = []
            for pos, apps in enumerate(A52SXQ_DOCK_FAVORITES):
                favorites = "\n".join(
                    "        <favorite\n"
                    f'            launcher:className="{cls}"\n'
                    f'            launcher:packageName="{pkg}" />'
                    for pkg, cls in apps
                )
                slots.append(
                    "    <resolve\n"
                    '        launcher:container="-101"\n'
                    f'        launcher:screen="{pos}"\n'
                    f'        launcher:x="{pos}"\n'
                    '        launcher:y="0">\n'
                    f"{favorites}\n"
                    "    </resolve>\n"
                )
            new_text = (
                new_text.partition(marker)[0]
                + "<!-- Hotseat (We use the screen as the position of the item "
                "in the hotseat) -->\n" + "\n".join(slots) + "</favorites>\n"
            )
        if new_text == text:
            continue
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(new_text)
        patched.append(os.path.relpath(path, my_product))
    if patched:
        log("Aperture in the default dock: " + ", ".join(patched))
    else:
        log("No launcher workspace found; dock left untouched")
    return bool(patched)


def _install_phonesky(
    stage_system: str, stage_product: str, rom_type: str, log=default_log
) -> bool:
    if rom_type in HONOR_ROM_TYPES:
        return False
    phonesky = os.path.join(STOCK_DIR, "gms", "Phonesky.apk")
    if not os.path.isfile(phonesky):
        return False
    if os.path.isdir(os.path.join(stage_system, "my_product")):
        target = os.path.join(
            stage_system, "my_product", "priv-app", "Phonesky", "Phonesky.apk"
        )
    else:
        target = os.path.join(
            stage_product, "priv-app", "Phonesky", "Phonesky.apk"
        )
    fsops.copy_file(phonesky, target)
    os.chmod(target, 0o644)
    log("Bundled Google Play Store (Phonesky.apk)")
    return True


def apply_a52sxq_patches(
    partition_dirs: dict[str, str],
    work_dir: str,
    with_aperture: bool = True,
    adb_pubkey: str | None = None,
    permissive: bool = False,
    release: bool = False,
    cn_cards: bool = True,
    debloat_file: str | None = None,
    keep_entries: Sequence[str] | None = None,
    extra_debloat: Sequence[str] | None = None,
    no_debloat: bool = False,
    log=default_log,
    firmware_path: str | None = None,
) -> tuple[str, str]:
    """Assembles the direct a52sxq stage tree and applies only the verified
    MysticGSI + a52sxq patches. Returns (stage_system, stage_product).

    release=True builds for public distribution: USB defaults to MTP with ADB
    off (users enable it in Developer options), and it can't be combined with
    a personal ADB key or a permissive build."""
    if release and (adb_pubkey or permissive):
        raise ValueError("--release cannot be combined with --adb-pubkey or --permissive")
    from port.core.context import PatchContext
    from port import hardware, oplus

    stage = os.path.join(work_dir, "stage")
    shutil.rmtree(stage, ignore_errors=True)
    stage_system = os.path.join(stage, "system")
    stage_product = os.path.join(stage, "product")

    t_asm = time.monotonic()
    log("Assembling direct a52sxq system-as-root tree")
    # SAR rootfs: copy the system partition root (contains system/, init...).
    _copy_tree(partition_dirs["system"], stage_system, log)

    system_dir = os.path.join(stage_system, "system")
    if not os.path.isdir(system_dir):
        raise RuntimeError("system partition is not system-as-root layout")

    # Merge the system_ext partition into /system/system_ext.
    if "system_ext" in partition_dirs:
        target = os.path.join(system_dir, "system_ext")
        fsops.rmrf(target)
        _copy_tree(partition_dirs["system_ext"], target, log)

    # /system_ext -> /system/system_ext symlink at the root.
    se_link = os.path.join(stage_system, "system_ext")
    fsops.rmrf(se_link)
    os.symlink("/system/system_ext", se_link)

    # HyperOS carries Xiaomi-specific system/product overlays in mi_ext. Keep
    # it as a rootfs partition until xiaomi.patch merges its payload below.
    if "mi_ext" in partition_dirs:
        target = os.path.join(stage_system, "mi_ext")
        fsops.rmrf(target)
        _copy_tree(partition_dirs["mi_ext"], target, log)

    # Honor/Huawei firmware carries these as separate logical partitions, but
    # this direct port folds them into system.img beneath their original names.
    for name in HONOR_FOLDED_PARTITIONS:
        if name not in partition_dirs:
            continue
        target = os.path.join(stage_system, name)
        fsops.rmrf(target)
        _copy_tree(partition_dirs[name], target, log)

    # my_* partitions fold into the rootfs root (no separate dynamic
    # partitions for them in this direct port).
    for name in A52SXQ_PARTITIONS:
        if not name.startswith("my_") or name not in partition_dirs:
            continue
        target = os.path.join(stage_system, name)
        fsops.rmrf(target)
        _copy_tree(partition_dirs[name], target, log)

    # /product is a real mountpoint (fstab.qcom mounts the product logical
    # partition there) — an empty directory, never a symlink.
    product_mount = os.path.join(stage_system, "product")
    if os.path.islink(product_mount) or os.path.isdir(product_mount):
        fsops.rmrf(product_mount)
    os.makedirs(product_mount)

    # /efs is an empty mountpoint (labelled u:object_r:efs_file:s0 by
    # plat_file_contexts) where init.a52sxq.rc mounts Samsung's sec_efs
    # read-only so libbauthserver.so finds biometrics/egis_calibration_data.bin.
    efs_mount = os.path.join(stage_system, "efs")
    if os.path.islink(efs_mount):
        fsops.rmrf(efs_mount)
    os.makedirs(efs_mount, mode=0o755, exist_ok=True)

    # /system/product -> /product so legacy /system/product paths resolve to
    # the mounted product partition without duplicating files.
    sys_product = os.path.join(system_dir, "product")
    fsops.rmrf(sys_product)
    os.symlink("/product", sys_product)

    # The product partition tree, mounted at /product.
    if "product" in partition_dirs:
        _copy_tree(partition_dirs["product"], stage_product, log)
    else:
        os.makedirs(stage_product)

    log(f"[timing] tree assembly (_copy_tree): {time.monotonic() - t_asm:.1f}s")

    # Keep the shim available for explicit init start, and preserve the
    # independent swapon_all trigger in the same file. Do not stop the QTI HAL.
    perf_rc = os.path.join(system_dir, "system_ext", "etc", "init", "perfservice.rc")
    if os.path.isfile(perf_rc):
        with open(perf_rc, encoding="utf-8") as f:
            text = f.read()
        header = "service vendor.perfservice /system_ext/bin/perfservice\n"
        if header + "    class main\n" in text:
            with open(perf_rc, "w", encoding="utf-8") as f:
                f.write(text.replace(header, header + "    disabled\n", 1))
            log("Disabled vendor.perfservice autostart; kept QTI perf HAL")

    # 2. SELinux split-policy cleanup: genfscon lines break 5.4 kernels.
    for cil in ("system_ext_sepolicy.cil", "system_ext_sepolicy_debug.cil"):
        path = os.path.join(
            system_dir, "system_ext", "etc", "selinux", cil
        )
        if os.path.isfile(path):
            fsops.drop_lines(path, "genfscon")
            log(f"Stripped genfscon from {cil}")

    patch_partitions = {"system": stage_system, "product": stage_product}
    mi_ext_stage = os.path.join(stage_system, "mi_ext")
    if os.path.isdir(mi_ext_stage):
        patch_partitions["mi_ext"] = mi_ext_stage
    if os.path.isdir(os.path.join(system_dir, "system_ext")):
        patch_partitions["system_ext"] = os.path.join(system_dir, "system_ext")
    if "vendor" in partition_dirs:
        patch_partitions["vendor"] = partition_dirs["vendor"]
    for name in A52SXQ_PARTITIONS:
        if not name.startswith("my_") and name not in HONOR_FOLDED_PARTITIONS:
            continue
        path = os.path.join(stage_system, name)
        if os.path.isdir(path):
            patch_partitions[name] = path

    ctx = PatchContext(
        partition_dirs=patch_partitions,
        image_files={name: "" for name in patch_partitions},
        log=log,
        patches_dir=DEVICE_DIR,
        rom_type="auto",
    )
    try:
        ctx.capture_info()
    except Exception:
        ctx.info.android_version = "17"
    if not ctx.info.android_version:
        ctx.info.android_version = "17"
    from port.core import vendors

    vendors.detect_rom_type(ctx)
    if ctx.rom_type == "auto":
        if "mi_ext" in patch_partitions:
            ctx.rom_type = "hyperos"
        elif any(
            name in patch_partitions for name in ("product_h", "hw_product")
        ):
            ctx.rom_type = "magicos"
        else:
            ctx.rom_type = "oxygenos"
    log(f"Detected ROM type: {ctx.rom_type}")

    # 3. Boot-critical generic pipeline fixes (same as tools/porting/pipeline.py,
    # without Phh/Treble/GSI bloat, laurel_sprout patches or avbtool signing).
    from port.core import binary, pipeline

    # Default builds boot SELinux Enforcing; --permissive keeps the historic
    # hexpatched init as a debugging escape hatch.
    if permissive:
        binary.patch_init(ctx)
    pipeline.detect_64bit_only(ctx)
    if ctx.rom_type not in (*HONOR_ROM_TYPES, "originos"):
        # Honor and vivo install their own 32-bit runtime.
        hardware._install_arm32_vendor_hal(ctx)
    pipeline.determine_treble_compatibility(ctx)
    pipeline.clean_build_props(ctx)
    pipeline.strip_reboot_on_failure(ctx)
    pipeline.configure_updatable_apexes(ctx)
    pipeline.nuke_ab_files(ctx)
    pipeline.remove_unneeded_files(ctx)
    pipeline.patch_ramdisk(ctx)
    # SELinux: collision-only context cleanup. Only the platform
    # vendor.camera.* keys collide with vendor/odm property_contexts on this
    # device; the 16 other historically-stripped keys (sys.usb.configfs,
    # sys.usb.controller, sys.usb.config, ro.build.fingerprint,
    # ro.opengles.version, ...) must keep their platform typing or USB
    # configfs breaks and enforcing boot fails.
    for selinux_dir in (
        os.path.join(stage_system, "etc", "selinux"),
        os.path.join(ctx.system_root(), "etc", "selinux"),
    ):
        for name in ("plat_property_contexts", "plat_file_contexts"):
            fsops.drop_lines(os.path.join(selinux_dir, name), "vendor.camera")
    for part_dir, name in (
        (ctx.partition_dirs.get("system_ext"), "system_ext_property_contexts"),
        (ctx.partition_dirs.get("product"), "product_property_contexts"),
    ):
        if part_dir:
            fsops.drop_lines(
                os.path.join(part_dir, "etc", "selinux", name), "vendor.camera"
            )
    pipeline.drop_selinux_mappings(ctx)
    extra_defaults = ()
    if ctx.rom_type not in ("hyperos", "miui", *HONOR_ROM_TYPES) and not cn_cards:
        extra_defaults = CN_CARD_PATHS
    debloat.apply_debloat(
        stage_system,
        stage_product,
        ctx.rom_type,
        debloat_file=debloat_file,
        keep=keep_entries,
        extra_debloat=extra_debloat,
        no_debloat=no_debloat,
        extra_defaults=extra_defaults,
        log=log,
    )

    pipeline.detect_64bit_only(ctx)

    if ctx.rom_type in ("hyperos", "miui"):
        from port import xiaomi

        xiaomi.patch(ctx)
        xiaomi.patch_frameworks(ctx)
        hardware._patch_a52sxq_libui_fod_usage(ctx)
        hardware._patch_bluetooth_ldac(ctx)
        hardware._prepare_a52sxq_bpf_compat(ctx)
        hardware._ensure_zygote_and_mediaserver(ctx)
        hardware._ensure_llndk_camera_metadata(ctx)
        hardware._install_a52sxq_ims_and_nfc(ctx)
        hardware._patch_a52sxq_imsmedia_aaudio_timeout(ctx)
        hardware._install_a52sxq_face_unlock(ctx)
        hardware._install_a52sxq_dolby_c2(ctx)
        hardware._install_a52sxq_dolby(ctx)
        hardware._patch_a52sxq_usb_init(ctx)
        hardware._patch_a52sxq_carrier_config(ctx)
        xiaomi.apply_hyperos_a52sxq_patches(ctx, permissive=permissive)
    elif ctx.rom_type in HONOR_ROM_TYPES:
        from port import huawei, xiaomi

        huawei.patch(ctx)
        xiaomi.patch_frameworks(ctx)
        hardware._patch_a52sxq_libui_fod_usage(ctx)
        hardware._patch_bluetooth_ldac(ctx)
        hardware._prepare_a52sxq_bpf_compat(ctx)
        hardware._ensure_zygote_and_mediaserver(ctx)
        hardware._ensure_llndk_camera_metadata(ctx)
        hardware._install_a52sxq_ims_and_nfc(ctx)
        hardware._patch_a52sxq_usb_init(ctx)
        hardware._patch_a52sxq_carrier_config(ctx)
        huawei.apply_magicos_a52sxq_patches(ctx, permissive=permissive)
    elif ctx.rom_type == "originos":
        from port import vivo

        pipeline.detect_64bit_only(ctx)
        vivo.patch(ctx, firmware_path=firmware_path)
        hardware._prepare_a52sxq_bpf_compat(ctx)
        hardware._ensure_zygote_and_mediaserver(ctx)
        hardware._patch_a52sxq_usb_init(ctx)
        vivo.apply_originos_a52sxq_patches(ctx, permissive=permissive)
    else:
        # oplus.patch merges every my_*/build.prop into system/system/build.prop
        # (stripping conflicting ro.product.*/ro.zygote keys) and patches the
        # binder monitor. Runs before _apply_a52sxq_device_info and before the
        # final system.prop append below so the a52sxq props win.
        oplus.patch(ctx)

        # 4. Verified framework + hardware patches (oplus.py, no reimplementation).
        log("Patching services.jar / oplus-services.jar (apktool, takes minutes)...")
        # Settings' About device card shows "17.0.1 | quxng" (framework hook).
        oplus._patch_oos17_frameworks(ctx, version_label=A52SXQ_VERSION_LABEL)
        oplus._patch_surfaceflinger_hwc(ctx)
        oplus._patch_a52sxq_libui_fod_usage(ctx)
        oplus._patch_a52sxq_noisy_services_and_logs(ctx)
        oplus._patch_a52sxq_osense_memory_thresholds(ctx)
        oplus._patch_inputflinger_powerkey(ctx)
        oplus._patch_bluetooth_ldac(ctx)
        oplus._patch_oplus_performance_hal(ctx)
        if oplus._prepare_a52sxq_bpf_compat(ctx) is False:
            raise RuntimeError(
                "a52sxq BPF shims were not staged (see log): stock netbpfload "
                "rejects kernel 5.4 and the ROM would reboot with bpfloader-failed"
            )
        oplus._ensure_zygote_and_mediaserver(ctx)
        oplus._ensure_llndk_camera_metadata(ctx)
        oplus._clean_multimedia_daemon_list(ctx)
        oplus._clean_op15_overlays_and_features(ctx)
        oplus._clean_stock_system_props(ctx)
        oplus._patch_nfc_crash(ctx)
        oplus._install_a52sxq_ims_and_nfc(ctx)
        oplus._patch_a52sxq_imsmedia_aaudio_timeout(ctx)
        oplus._patch_a52sxq_ims_ext(ctx)
        oplus._install_a52sxq_face_unlock(ctx)
        oplus._install_a52sxq_vintf_manifest(ctx)
        oplus._install_a52sxq_dolby_c2(ctx)
        oplus._install_a52sxq_oplus_charger(ctx)
        oplus._install_a52sxq_dolby(ctx)
        if not permissive:
            oplus._patch_a52sxq_selinux_enforcing(ctx)
        oplus._patch_a52sxq_global_gms(ctx)
        oplus._patch_a52sxq_usb_init(ctx)
        oplus._patch_a52sxq_carrier_config(ctx)
        oplus._remove_a52sxq_wallet_quicklaunch(ctx)
        oplus._install_a52sxq_ringtones(ctx)
        oplus._fix_oplus_opex_avbkey(ctx)
        oplus._apply_a52sxq_device_info(ctx)

    # 4. a52sxq-specific overlay/init files. OriginOS uses its own minimal
    # first-boot init fragment installed by port.vivo instead of the ColorOS
    # hardware bring-up script set.
    is_originos = ctx.rom_type == "originos"
    init_src = os.path.join(DEVICE_DIR, "init", "init.a52sxq.rc")
    if os.path.isfile(init_src) and not is_originos:
        target = os.path.join(system_dir, "etc", "init", "init.a52sxq.rc")
        fsops.copy_file(init_src, target)
        if permissive:
            # The enforcing sepolicy declares the a52sxq_init domain; fall
            # back to the permissive-friendly su domain when --permissive.
            fsops.sub_lines(
                target, r"u:r:a52sxq_init:s0", r"u:r:su:s0"
            )
        os.chmod(target, 0o644)
    boot_src = os.path.join(DEVICE_DIR, "bin", "a52sxq-boot-setup.sh")
    if os.path.isfile(boot_src) and not is_originos:
        target = os.path.join(system_dir, "bin", "a52sxq-boot-setup.sh")
        fsops.copy_file(boot_src, target)
        if release:
            # don't turn ADB on when no USB function is bound yet
            fsops.sub_lines(
                target, r"(?m)setprop sys\.usb\.config adb$", "setprop sys.usb.config mtp"
            )
        os.chmod(target, 0o755)
    fod_src = os.path.join(DEVICE_DIR, "bin", "a52sxq-fod-setup.sh")
    if os.path.isfile(fod_src) and not is_originos:
        target = os.path.join(system_dir, "bin", "a52sxq-fod-setup.sh")
        fsops.copy_file(fod_src, target)
        os.chmod(target, 0o755)
    wifi_src = os.path.join(DEVICE_DIR, "bin", "a52sxq-wifi-fix.sh")
    if os.path.isfile(wifi_src) and not is_originos:
        target = os.path.join(system_dir, "bin", "a52sxq-wifi-fix.sh")
        fsops.copy_file(wifi_src, target)
        os.chmod(target, 0o755)
    # Files bind-mounted over /vendor in post-fs-data (see init.a52sxq.rc):
    # the HDR-dimming-free display config and the fixed libperfmgr config
    # (no TouchscreenEnable node, extra hints, working AdpfConfig).
    for cfg_name in (
        (
            "display_id_4630947232161729154.xml",
            "powerhint_a52sxq.json",
            "powerhint_a52sxq_612.json",
            "libdrm_fod.so",
            "sec_touchscreen.kl",
        )
        if not is_originos
        else ()
    ):
        cfg_src = os.path.join(DEVICE_DIR, "etc", cfg_name)
        if os.path.isfile(cfg_src):
            target = os.path.join(system_dir, "etc", "a52sxq", cfg_name)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            fsops.copy_file(cfg_src, target)
            os.chmod(target, 0o644)
    overlay_src = os.path.join(DEVICE_DIR, "overlay", "A52sxqDisplayOverlay.apk")
    if os.path.isfile(overlay_src) and not is_originos:
        target = os.path.join(stage_product, "overlay", "A52sxqDisplayOverlay.apk")
        fsops.copy_file(overlay_src, target)
        os.chmod(target, 0o644)
        log("Installed A52sxqDisplayOverlay.apk")

    # 4b. Real Google Play Store (replaces the GooglePlayServicesUpdater stub;
    # com.android.vending is already in privapp-permissions-google-product.xml).
    # Honor already supplies Phonesky in preas/priv-app.
    if not is_originos:
        _install_phonesky(stage_system, stage_product, ctx.rom_type, log)

    # 4c. Preinstalled Google apps (regular, non-privileged): Gboard is the
    # default IME (boot-setup.sh runs ime enable/set), Chrome the default
    # browser. Gboard.apk is the merged universal build of the APKM bundle.
    for name in ("Gboard", "Chrome"):
        apk = os.path.join(STOCK_DIR, "gms", f"{name}.apk")
        if os.path.isfile(apk) and not is_originos:
            if os.path.isdir(os.path.join(stage_system, "my_product")):
                target = os.path.join(
                    stage_system, "my_product", "app", name, f"{name}.apk"
                )
            else:
                target = os.path.join(
                    stage_product, "app", name, f"{name}.apk"
                )
            fsops.copy_file(apk, target)
            os.chmod(target, 0o644)
            log(f"Bundled preinstalled Google app ({name}.apk)")

    # 5. Optional LineageOS Aperture camera.
    if with_aperture and not is_originos:
        camera_dir = os.path.join(STOCK_DIR, "camera")
        for apk in ("Aperture.apk", "ApertureLensLauncher.apk"):
            src = os.path.join(camera_dir, apk)
            if os.path.isfile(src):
                name = apk[:-4]
                target = os.path.join(stage_product, "app", name, apk)
                fsops.copy_file(src, target)
                os.chmod(target, 0o644)
                log(f"Bundled {apk}")

    # 5b. Default launcher dock: phone, SMS, Chrome, Aperture (Oplus only).
    if ctx.rom_type not in ("hyperos", "miui", "originos", *HONOR_ROM_TYPES):
        _patch_a52sxq_launcher_dock(stage_system, log)

    # 6. Verified ROM-specific + a52sxq properties.
    prop_lines: list[str] = []
    if ctx.rom_type in ("hyperos", "miui"):
        hyperos_prop = os.path.join(DEVICE_DIR, "hyperos", "system.prop")
        if os.path.isfile(hyperos_prop):
            with open(hyperos_prop) as f:
                prop_lines = f.read().splitlines()
        system_prop = os.path.join(DEVICE_DIR, "system.prop")
        if os.path.isfile(system_prop):
            oplus_only = (
                "oplus",
                "horae",
                "midasd",
                "osense",
                "oguard",
                "unirender",
                "altair",
            )
            with open(system_prop) as f:
                for line in f.read().splitlines():
                    if any(token in line.lower() for token in oplus_only):
                        continue
                    prop_lines.append(line)
        system_build_prop = os.path.join(system_dir, "build.prop")
        if os.path.isfile(system_build_prop):
            with open(system_build_prop, errors="surrogateescape") as f:
                if "ro.miui.product.home=com.mi.android.globallauncher" in f.read():
                    prop_lines.append(
                        "ro.miui.product.home=com.mi.android.globallauncher"
                    )
        prop_lines.append("persist.sys.usb.config=adb")
    elif ctx.rom_type in HONOR_ROM_TYPES:
        system_prop = os.path.join(DEVICE_DIR, "system.prop")
        if os.path.isfile(system_prop):
            oplus_only = (
                "oplus",
                "horae",
                "midasd",
                "osense",
                "oguard",
                "unirender",
                "altair",
            )
            with open(system_prop) as f:
                for line in f.read().splitlines():
                    if any(token in line.lower() for token in oplus_only):
                        continue
                    prop_lines.append(line)
        prop_lines.append("persist.sys.usb.config=adb")
    elif ctx.rom_type == "originos":
        originos_prop = os.path.join(DEVICE_DIR, "originos", "system.prop")
        if os.path.isfile(originos_prop):
            with open(originos_prop) as f:
                prop_lines = f.read().splitlines()
        prop_lines.append("persist.sys.usb.config=adb")
    else:
        system_prop = os.path.join(DEVICE_DIR, "system.prop")
        if os.path.isfile(system_prop):
            with open(system_prop) as f:
                prop_lines = f.read().splitlines()
        prop_lines += [
            "persist.sys.usb.config=adb",
            "ro.separate.soft=24924",
            "persist.sys.oplus.roundcorner.disable=1",
        ]
    if ctx.is_64bit_only:
        pipeline.add_64bit_props(ctx)
        protected_64bit_keys = (
            "dalvik.vm.dex2oat64.enabled",
            "ro.zygote",
            "ro.product.cpu.abilist",
            "ro.product.cpu.abilist32",
            "ro.product.cpu.abilist64",
        )
        prop_lines = [
            line
            for line in prop_lines
            if line.strip().split("=", 1)[0] not in protected_64bit_keys
        ]
    if release:
        # later lines win in _append_props_dedup: default to file transfer
        # with ADB off instead of the development default (adb).
        prop_lines.append("persist.sys.usb.config=mtp")
    added = _append_props_dedup(
        os.path.join(system_dir, "build.prop"), prop_lines
    )
    log(f"Applied {added} system properties")

    # 6b. HDR: the A52s panel has no HDR mode (HWC reports HDR Panel:false),
    # but the PixelOS vendor sets has_HDR_display=true and ColorOS enables
    # Ultra HDR. HDR content (Facebook) then freezes part of the screen.
    # product/etc/build.prop loads after vendor/build.prop, so it wins there.
    product_prop = os.path.join(stage_product, "etc", "build.prop")
    if os.path.isdir(os.path.dirname(product_prop)):
        added = _append_props_dedup(product_prop, A52SXQ_HDR_PROPS)
        log(f"Applied {added} product HDR properties")

    # 7. Optional personal ADB pubkey and permissive bring-up USB debugging.
    permissive_bringup = permissive and not release
    if adb_pubkey or permissive_bringup:
        from port.image.adb import install_public_key, read_public_key, set_auth_mode
        from port.core import pipeline as _pipeline

        _pipeline.force_enable_usb_debugging(ctx)
        if adb_pubkey:
            public_key = read_public_key(adb_pubkey)
            install_public_key(stage_system, public_key)
            product_etc = os.path.join(stage_product, "etc")
            if os.path.isdir(product_etc):
                security_dir = os.path.join(product_etc, "security")
                os.makedirs(security_dir, exist_ok=True)
                product_key = os.path.join(security_dir, "adb_keys")
                with open(product_key, "wb") as stream:
                    stream.write(public_key)
                os.chmod(product_key, 0o644)
            log(f"Embedded ADB public key from {adb_pubkey}")
        set_auth_mode(
            stage_system,
            require_auth=not permissive_bringup,
            separate_product=stage_product,
        )

    if release:
        _check_release_props(stage_system, stage_product, log)

    return stage_system, stage_product


def _check_release_props(stage_system: str, stage_product: str, log=default_log) -> None:
    """Refuses to finish a release build that still carries debug settings."""
    bad = {
        "ro.debuggable": "1",
        "ro.secure": "0",
        "ro.adb.secure": "0",
        "ro.force.debuggable": "1",
    }
    prop_files = [
        os.path.join(stage_system, "system", "build.prop"),
        os.path.join(stage_system, "system", "etc", "prop.default"),
        os.path.join(stage_product, "etc", "build.prop"),
    ]
    found = []
    for path in prop_files:
        if not os.path.isfile(path):
            continue
        with open(path, errors="surrogateescape") as f:
            for line in f:
                key, sep, value = line.strip().partition("=")
                if not sep or key.startswith("#"):
                    continue
                if bad.get(key) == value.strip():
                    found.append(f"{os.path.basename(path)}: {key}={value.strip()}")
                if key == "persist.sys.usb.config" and "adb" in value:
                    found.append(f"{os.path.basename(path)}: {key}={value.strip()}")
    # stock /adb_keys is a symlink to /product/etc/security/adb_keys; only a
    # real key file (as --adb-pubkey installs) counts
    for keys in (
        os.path.join(stage_system, "adb_keys"),
        os.path.join(stage_product, "etc", "security", "adb_keys"),
    ):
        if os.path.isfile(keys) and not os.path.islink(keys):
            found.append(f"ADB key file {keys}")
    if found:
        raise RuntimeError("release build still has debug settings: " + "; ".join(found))
    log("Release check passed: not debuggable, ADB off by default, no ADB key")


def _mkfs_erofs_android_capable(binary: str) -> bool:
    """Only Android-capable mkfs.erofs builds understand --product-out and
    --file-contexts; Homebrew's default build does not."""
    try:
        res = subprocess.run(
            [binary, "--help"], capture_output=True, text=True, timeout=15
        )
    except (OSError, subprocess.SubprocessError):
        return False
    help_text = res.stdout + res.stderr
    return "--file-contexts" in help_text and "--product-out" in help_text


def _mkfs_erofs_help(binary: str) -> str:
    """Returns the mkfs.erofs help text (option probe), "" on failure."""
    try:
        res = subprocess.run(
            [binary, "--help"], capture_output=True, text=True, timeout=15
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return res.stdout + res.stderr


def _mkfs_erofs_workers_flag(help_text: str) -> str | None:
    """--workers=<cpu count> when the mkfs.erofs build supports threading."""
    if "--workers" in help_text:
        return f"--workers={os.cpu_count() or 1}"
    return None


def _find_mkfs_erofs() -> str:
    """Prefers a local Darwin override if present, then the bundled native
    arm64 Android-capable mkfs.erofs (upstream erofs-utils 1.8.10 + AOSP
    libcutils fs_config/canned_fs_config + libselinux, multithreaded with the
    macOS pthread mutex fix). Homebrew's mkfs.erofs lacks Android support."""
    import platform

    bundled = []
    if platform.system() == "Darwin":
        bundled.append(
            os.path.join(
                REPO_ROOT, "prebuilts", "bin", "Darwin", "local", "mkfs.erofs"
            )
        )
        is_arm64 = platform.machine() == "arm64"
        if not is_arm64:
            try:
                is_arm64 = (
                    subprocess.check_output(
                        ["sysctl", "-n", "hw.optional.arm64"], text=True
                    ).strip()
                    == "1"
                )
            except Exception:
                pass
        if is_arm64:
            bundled.append(
                os.path.join(
                    REPO_ROOT, "prebuilts", "bin", "Darwin", "arm64", "mkfs.erofs"
                )
            )
        bundled.append(
            os.path.join(REPO_ROOT, "prebuilts", "bin", "Darwin", "x86_64", "mkfs.erofs")
        )
    elif platform.system() == "Linux":
        machine = platform.machine() or "x86_64"
        bundled.append(
            os.path.join(REPO_ROOT, "prebuilts", "bin", "Linux", machine, "mkfs.erofs")
        )
        bundled.append(
            os.path.join(REPO_ROOT, "prebuilts", "bin", "Linux", "x86_64", "mkfs.erofs")
        )
    candidates = bundled + [
        "/opt/homebrew/bin/mkfs.erofs",
        "/usr/local/bin/mkfs.erofs",
    ]
    which = shutil.which("mkfs.erofs")
    if which:
        candidates.append(which)
    for candidate in candidates:
        if (
            os.path.isfile(candidate)
            and os.access(candidate, os.X_OK)
            and _mkfs_erofs_android_capable(candidate)
        ):
            return candidate
    raise RuntimeError(
        "no Android-capable mkfs.erofs found (needs --product-out support)"
    )


def _check_recovery_erofs(path: str) -> None:
    # TWRP 5.4.289 only supports single-block LZ4 clusters, not COMPR_CFGS.
    with open(path, "rb") as image:
        image.seek(1024)
        sb = image.read(128)
    if len(sb) != 128 or sb[:4] != bytes.fromhex("e2e1f5e0") or sb[12] != 12:
        raise RuntimeError("Expected a 4 KiB EROFS system image")
    incompat = int.from_bytes(sb[80:84], "little")
    if incompat & ~1:
        raise RuntimeError(f"Unsupported a52sxq recovery EROFS features: {incompat:#x}")


def build_partition_images(
    stage_system: str,
    stage_product: str,
    labels_root: str,
    out_dir: str,
    system_fs: str = "erofs",
    allow_oversize: bool = False,
    log=default_log,
) -> tuple[str, str]:
    """Builds system.img + product.img into out_dir, enforcing the
    samsung_dynamic_partitions budget. Returns (system_img, product_img)."""
    from port.image.builder import (
        _fs_config_root,
        _prepare_source,
        _strip_host_xattrs,
        build_system_image,
    )
    from port.image.contexts import prepare_file_contexts
    from port.host.env import configure_environment

    configure_environment()
    os.makedirs(out_dir, exist_ok=True)
    staging = os.path.join(out_dir, ".staging")
    os.makedirs(staging, exist_ok=True)

    system_img = os.path.join(out_dir, "system.img")
    product_img = os.path.join(out_dir, "product.img")

    system_labels = os.path.join(labels_root, "system.json")
    if not os.path.isfile(system_labels):
        system_labels = None
    product_labels = os.path.join(labels_root, "product.json")
    if not os.path.isfile(product_labels):
        product_labels = None

    # Partition layout shared by fs_config tables, file_contexts search and
    # stock-label merging.
    part_dirs = {"system": stage_system, "product": stage_product}
    merged_se = os.path.join(stage_system, "system", "system_ext")
    if os.path.isdir(merged_se):
        part_dirs["system_ext"] = merged_se
    mi_ext_dir = os.path.join(stage_system, "mi_ext")
    if os.path.isdir(mi_ext_dir):
        part_dirs["mi_ext"] = mi_ext_dir
    for name in os.listdir(stage_system):
        if (name.startswith("my_") or name in HONOR_FOLDED_PARTITIONS) and os.path.isdir(
            os.path.join(stage_system, name)
        ):
            part_dirs[name] = os.path.join(stage_system, name)

    context_dirs = [
        os.path.join(path, relative)
        for path in part_dirs.values()
        for relative in ("etc/selinux", "system/etc/selinux")
    ]

    # Merge stock labels: system_ext content lives at /system/system_ext and
    # each folded my_* partition at /<part> inside system.img.
    merged_labels: dict = {}
    if system_labels:
        merged_labels.update(_load_labels(system_labels) or {})
    folded = [
        (name, "/" + name)
        for name in sorted(part_dirs)
        if name.startswith("my_") or name in HONOR_FOLDED_PARTITIONS
    ]
    if "mi_ext" in part_dirs:
        folded.append(("mi_ext", "/mi_ext"))
    for part, prefix in [("system_ext", "/system/system_ext")] + folded:
        labels_file = os.path.join(labels_root, part + ".json")
        if not os.path.isfile(labels_file):
            continue
        for key, value in (_load_labels(labels_file) or {}).items():
            if not key.startswith(prefix):
                key = prefix + key
            merged_labels[key] = value
    merged_labels_path = None
    if merged_labels:
        merged_labels_path = os.path.join(staging, "merged_system_labels.json")
        with open(merged_labels_path, "w") as f:
            json.dump(merged_labels, f)

    # product.img — ext4, mounted at /product.
    t_prod = time.monotonic()
    log("Building product.img (ext4)")
    product_size = _dir_size(stage_product) + 192 * 1024 * 1024
    product_size = _round_up(product_size, 4096)
    rc = build_system_image(
        stage_product,
        product_img,
        product_size,
        staging_dir=staging,
        stock_labels_path=product_labels,
        logger=log,
        mount_point="/product",
        partition_dirs=part_dirs,
    )
    if rc != 0:
        raise RuntimeError("product.img build failed")
    log(f"[timing] product.img: {time.monotonic() - t_prod:.1f}s")

    # system.img — erofs (proven on the 5.4.302 kernel) or ext4.
    log(f"Building system.img ({system_fs})")
    if system_fs == "erofs":
        _prepare_source(stage_system, "/")
        _strip_host_xattrs(stage_system)
        t_ctx = time.monotonic()
        contexts = prepare_file_contexts(
            stage_system,
            os.path.join(staging, "system_file_contexts"),
            stock_labels=merged_labels or None,
            context_dirs=context_dirs,
            mount_point="/",
        )
        fs_config_root = _fs_config_root(
            stage_system, staging, partition_dirs=part_dirs
        )
        mkfs = _find_mkfs_erofs()
        cmd = [
            mkfs,
            "-zlz4hc,9",
            "-b",
            "4096",
            # mkfs defaults clusters to the host page size (16 KiB on Apple Silicon).
            "-C",
            "4096",
            "-E",
            "legacy-compress",
            "-T",
            "1230768000",
            "--mount-point=/",
            "--product-out=" + os.path.abspath(fs_config_root),
        ]
        workers_flag = _mkfs_erofs_workers_flag(_mkfs_erofs_help(mkfs))
        if workers_flag:
            cmd.append(workers_flag)
        if contexts and os.path.isfile(contexts):
            cmd.append("--file-contexts=" + os.path.abspath(contexts))
        cmd += [system_img, os.path.abspath(stage_system)]
        log(f"[timing] contexts/fs_config: {time.monotonic() - t_ctx:.1f}s")
        log(f"Running {mkfs} -zlz4hc,9 (legacy-compress)")
        t_mkfs = time.monotonic()
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not os.path.isfile(system_img):
            raise RuntimeError(
                f"mkfs.erofs failed ({res.returncode}):\n{res.stdout}\n{res.stderr}"
            )
        log(f"[timing] mkfs.erofs: {time.monotonic() - t_mkfs:.1f}s")
        _check_recovery_erofs(system_img)
    else:
        system_size = _dir_size(stage_system) + 256 * 1024 * 1024
        system_size = _round_up(system_size, 4096)
        rc = build_system_image(
            stage_system,
            system_img,
            system_size,
            staging_dir=staging,
            stock_labels_path=merged_labels_path or system_labels,
            logger=log,
            mount_point="/",
            partition_dirs=part_dirs,
        )
        if rc != 0:
            raise RuntimeError("system.img build failed")

    shutil.rmtree(staging, ignore_errors=True)

    system_size = os.path.getsize(system_img)
    product_size = os.path.getsize(product_img)
    total = system_size + product_size
    mb = 1024 * 1024
    log(
        f"system.img={system_size // mb} MB product.img={product_size // mb} MB "
        f"total={total // mb} MB budget={MAX_SYSTEM_PRODUCT_BYTES // mb} MB"
    )
    if total > MAX_SYSTEM_PRODUCT_BYTES and not allow_oversize:
        raise RuntimeError(
            f"system+product ({total // mb} MB) exceed the super budget "
            f"({MAX_SYSTEM_PRODUCT_BYTES // mb} MB = super {SUPER_SIZE // mb} MB "
            f"minus {RESERVED_VENDOR_ODM_BYTES // mb} MB vendor/odm reserve). "
            "Re-run with --allow-oversize to force."
        )
    return system_img, product_img


def _dir_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            full = os.path.join(root, name)
            if not os.path.islink(full):
                try:
                    total += os.path.getsize(full)
                except OSError:
                    pass
    return total


def _round_up(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


def _load_labels(path: str | None):
    if not path:
        return None
    with open(path) as f:
        return json.load(f)




def _kernel_label(bundle_dir: str | None, kernel: str | None = None) -> str:
    """Short label recorded in build-info.txt for the bundled kernel set."""
    if kernel:
        return kernel
    if not bundle_dir:
        return "none"
    norm = os.path.abspath(bundle_dir)
    for name, path in KERNEL_BUNDLE_DIRS.items():
        if norm == path:
            return name
    base = os.path.basename(norm)
    if base == "bundle" or base.endswith("-5.4"):
        return "5.4"
    if base.endswith("-6.12"):
        return "6.12"
    return base


def _donor_region(display_id: str) -> str:
    """CPH models are Global firmware, every other model is CN."""
    return "Global" if (display_id or "").upper().startswith("CPH") else "CN"


def _magicos_version(display_id: str, magicos_version: str = "") -> str:
    source = (magicos_version or display_id or "").strip()
    match = re.search(r"\d+(?:\.\d+)+", source)
    return match.group(0) if match else "11"


def _sanitize_donor_tag(value: str) -> str:
    tag = re.sub(r"[^A-Za-z0-9-]+", "-", (value or "").strip())
    return re.sub(r"-+", "-", tag).strip("-")


def _honor_donor_tag(
    display_id: str, magicos_version: str, donor_model: str
) -> str:
    for value in (magicos_version, display_id):
        match = re.match(r"^([A-Z0-9]+)-", (value or "").strip())
        if match:
            return match.group(1)
    return _sanitize_donor_tag(donor_model)


def _originos_details(
    display_id: str, originos_version: str = ""
) -> tuple[str, str, str]:
    major_match = re.search(r"\d+", originos_version or "")
    major = major_match.group(0) if major_match else "7"
    mo = re.match(
        r"([A-Z0-9]+)_A_(\d+\.\d+\.\d+\.\d+(?:\.[A-Z0-9]+)?)",
        display_id or "",
    )
    model = mo.group(1) if mo else "PD2425"
    donor_version = mo.group(2) if mo else "17"
    return major, donor_version, model


def _default_output_zip(
    display_id: str,
    date_str: str | None = None,
    *,
    rom_type: str = "coloros",
    hyperos_version: str = "",
    magicos_version: str = "",
    donor_model: str = "",
    dsu: bool = False,
    originos_version: str = "",
) -> str:
    if date_str is None:
        date_str = time.strftime("%Y%m%d-%H%M")
    if rom_type == "originos":
        major, donor_version, model = _originos_details(
            display_id, originos_version
        )
        return os.path.join(
            "out",
            f"OriginOS-{major}-{donor_version}-{model}-a52sxq-{date_str}.zip",
        )
    date_part = f"DSU-{date_str}" if dsu else date_str
    donor_part = ""
    if rom_type in HONOR_ROM_TYPES:
        names = {"magicos": "MagicOS", "harmonyos": "HarmonyOS"}
        name = names.get(rom_type, "EMUI")
        ver = _magicos_version(display_id, magicos_version)
        donor = _honor_donor_tag(display_id, magicos_version, donor_model)
        donor_part = f"-{donor}" if donor else ""
        return os.path.join(
            "out", f"{name}-{ver}{donor_part}-a52sxq-{date_part}.zip"
        )
    if rom_type in ("hyperos", "miui"):
        ver = (hyperos_version or "4").removeprefix("OS")
        donor = _sanitize_donor_tag(donor_model)
        donor_part = f"-{donor}" if donor else ""
        return os.path.join(
            "out", f"HyperOS-{ver}{donor_part}-a52sxq-{date_part}.zip"
        )
    mo = re.match(r"([A-Z0-9]+)_(\d+\.\d+\.\d+)", display_id or "")
    ver = mo.group(2) if mo else "17"
    region = _donor_region(display_id)
    return os.path.join("out", f"ColorOS-{region}-{ver}-a52sxq-{date_part}.zip")


def _free_space_for_zip(work_dir: str, output_zip: str, images, log) -> bool:
    """Drops the unpacked trees when the output zip wouldn't fit beside them.

    stage/ shares its blocks with unpacked/ on APFS, so both have to go.
    """
    need = sum(os.path.getsize(path) for path in images) + (1 << 30)
    free = shutil.disk_usage(os.path.dirname(os.path.abspath(output_zip))).free
    if free >= need:
        return False
    log(
        f"Low disk space ({free >> 20} MB free, up to {need >> 20} MB needed): "
        "removing the unpacked firmware before zipping"
    )
    for name in ("stage", "unpacked"):
        shutil.rmtree(os.path.join(work_dir, name), ignore_errors=True)
    return True


# Donor model -> marketing name shown by the installer.
DONOR_NAMES = {"PKX110": "OnePlus 13T", "CPH2747": "OnePlus 15"}


def _coloros_header(display_id: str) -> tuple[str, str]:
    """Derives the installer header from a donor display_id like
    'PKX110_17.0.1.201(CN01)' -> ("ColorOS 17.0.1 ...", "OnePlus 13T (PKX110)").
    Falls back to ("ColorOS 17", "PKX110") when parsing fails."""
    ver, model = "17", "PKX110"
    mo = re.match(r"([A-Z0-9]+)_(\d+\.\d+\.\d+)", display_id or "")
    if mo:
        model = mo.group(1)
        ver = mo.group(2)
    return (
        f"ColorOS {ver} for Galaxy A52s 5G (a52sxq) by quxng",
        f"Ported from {DONOR_NAMES.get(model, 'OnePlus')} ({model})",
    )


def _write_gzip(src: str, out_f, level: int) -> int:
    """Writes src as a single gzip member, compressing blocks in parallel.

    One member, because recovery's toybox gzip isn't guaranteed to read
    concatenated ones. Returns the compressed size."""

    def deflate(block: bytes, last: bool) -> bytes:
        c = zlib.compressobj(level, zlib.DEFLATED, -15)
        return c.compress(block) + c.flush(
            zlib.Z_FINISH if last else zlib.Z_FULL_FLUSH
        )

    size = os.path.getsize(src)
    block_size = 16 << 20
    count = max(1, -(-size // block_size))
    workers = os.cpu_count() or 1
    written = out_f.write(b"\x1f\x8b\x08\x00" + b"\0" * 4 + b"\x00\x03")
    crc = 0
    with open(src, "rb") as f, concurrent.futures.ThreadPoolExecutor(
        max_workers=workers
    ) as pool:
        pending = collections.deque()
        for i in range(count):
            block = f.read(block_size)
            crc = zlib.crc32(block, crc)
            pending.append(pool.submit(deflate, block, i == count - 1))
            if len(pending) > workers * 2:
                written += out_f.write(pending.popleft().result())
        while pending:
            written += out_f.write(pending.popleft().result())
    written += out_f.write(struct.pack("<II", crc, size & 0xFFFFFFFF))
    return written


def _installer_header(
    display_id: str,
    *,
    rom_type: str = "coloros",
    hyperos_version: str = "",
    magicos_version: str = "",
    originos_version: str = "",
    donor_model: str = "",
) -> tuple[str, str]:
    if rom_type in HONOR_ROM_TYPES:
        names = {"magicos": "MagicOS", "harmonyos": "HarmonyOS"}
        name = names.get(rom_type, "EMUI")
        ver = _magicos_version(display_id, magicos_version)
        donor = donor_model or display_id or f"Honor {name} donor firmware"
        return (
            f"{name} {ver} for Galaxy A52s 5G (a52sxq) by quxng",
            f"Ported from Honor {name} ({donor})",
        )
    if rom_type == "originos":
        major, _donor_version, model = _originos_details(
            display_id, originos_version
        )
        donor = donor_model or model
        return (
            f"OriginOS {major} for Galaxy A52s 5G (a52sxq) by quxng",
            f"Ported from Vivo {donor} ({display_id or model})",
        )
    if rom_type in ("hyperos", "miui"):
        ver = (hyperos_version or "4").removeprefix("OS")
        donor = donor_model or display_id or "Xiaomi donor firmware"
        return (
            f"HyperOS {ver} for Galaxy A52s 5G (a52sxq) by quxng",
            f"Ported from Xiaomi HyperOS ({donor})",
        )
    return _coloros_header(display_id)


def render_update_binary(
    system_size: int,
    product_size: int,
    system_fs: str = "erofs",
    product_fs: str = "ext4",
    sys_offset_4k: int = 0,
    sys_gz_size: int = 0,
    bundle: dict | None = None,
    display_id: str = "",
    system_sha256: str = "",
    rom_type: str = "coloros",
    hyperos_version: str = "",
    magicos_version: str = "",
    originos_version: str = "",
    donor_model: str = "",
    dd_part: str = "system",
) -> str:
    """Renders the POSIX sh TWRP update-binary. Independently testable.

    bundle maps partition name -> image size for --bundle images
    (BUNDLE_LOGICAL in super, BUNDLE_PHYSICAL by-name). They are flashed
    exactly as provided.

    dd_part names the larger image ("system" for ColorOS, "product" for
    HyperOS). It is stored as <dd_part>.img.gz, and sys_offset_4k, sys_gz_size
    and system_sha256 describe it.

    system.img.gz is dd'd straight out of the zip payload at a 4096-aligned
    offset because TWRP's unzip cannot read >4 GiB ZIP64 entries, then
    unpacked by recovery's gzip while it is written.
    The offset/size constants are zero-padded to a fixed width so the length
    of this script never depends on the values (zip layout pre-computation
    depends on that)."""
    bundle = bundle or {}
    logical = [p for p in BUNDLE_LOGICAL if p in bundle]
    physical = [
        p for p in BUNDLE_PHYSICAL if p in bundle and p not in BUNDLE_RECOVERY_READONLY
    ]
    bundle_resize = "".join(
        f"""umount /{p} 2>/dev/null
$LPTOOLS unmap {p} 2>/dev/null
$LPTOOLS resize {p} {bundle[p]} || $LPTOOLS create {p} {bundle[p]} || abort "lptools resize/create {p} failed"
"""
        for p in logical
    )
    bundle_write = "".join(
        f"""$LPTOOLS map {p} || abort "lptools map {p} failed"
[ -b /dev/block/mapper/{p} ] || abort "/dev/block/mapper/{p} missing after map"
ui_print "Flashing {p}..."
unzip -p "$ZIPFILE" images/{p}.img | dd of=/dev/block/mapper/{p} bs=4M conv=fsync 2>/dev/null || abort "{p}.img write failed"
"""
        for p in logical
    ) + "".join(
        f"""DEV=/dev/block/by-name/{p}
[ -b "$DEV" ] || abort "$DEV not found"
PART_SIZE=$(blockdev --getsize64 "$DEV" 2>/dev/null)
[ -z "$PART_SIZE" ] || [ "$PART_SIZE" -ge {bundle[p]} ] || abort "{p}.img ({bundle[p]} bytes) is larger than the {p} partition ($PART_SIZE)"
NEW_SUM=$(unzip -p "$ZIPFILE" images/{p}.img | sha256sum | cut -d' ' -f1)
CUR_SUM=$(head -c {bundle[p]} "$DEV" 2>/dev/null | sha256sum | cut -d' ' -f1)
if [ "$NEW_SUM" != "$CUR_SUM" ]; then
  ui_print "Flashing {p}..."
  if ! unzip -p "$ZIPFILE" images/{p}.img | dd of="$DEV" bs=4M conv=fsync 2>/dev/null; then
    abort "{p}.img write failed"
  fi
fi
"""
        for p in physical
    )
    hdr1, hdr2 = _installer_header(
        display_id,
        rom_type=rom_type,
        hyperos_version=hyperos_version,
        magicos_version=magicos_version,
        originos_version=originos_version,
        donor_model=donor_model,
    )
    other = "product" if dd_part == "system" else "system"
    big_dev, other_dev = (
        ("$SYS_DEV", "$PROD_DEV") if dd_part == "system" else ("$PROD_DEV", "$SYS_DEV")
    )
    big_size = "$SYSTEM_SIZE" if dd_part == "system" else "$PRODUCT_SIZE"
    sha_var = "SYSTEM_SHA256" if dd_part == "system" else "PRODUCT_SHA256"
    magic = {
        "system": """if [ "$SYSTEM_FS" = "erofs" ]; then
  SYSMAGIC=$(dd if="$SYS_DEV" bs=1 skip=1024 count=4 2>/dev/null | od -An -tx1 | tr -d ' ')
  [ "$SYSMAGIC" = "e2e1f5e0" ] || abort "system.img verification failed (erofs magic=$SYSMAGIC)"
else
  SYSMAGIC=$(dd if="$SYS_DEV" bs=1 skip=1080 count=2 2>/dev/null | od -An -tx1 | tr -d ' ')
  [ "$SYSMAGIC" = "53ef" ] || abort "system.img verification failed (ext4 magic=$SYSMAGIC)"
fi""",
        "product": """PRODMAGIC=$(dd if="$PROD_DEV" bs=1 skip=1080 count=2 2>/dev/null | od -An -tx1 | tr -d ' ')
[ "$PRODMAGIC" = "53ef" ] || abort "product.img verification failed (ext4 magic=$PRODMAGIC)"
""".strip(),
    }
    flash_big = f"""# {dd_part}.img.gz can be > 4 GiB: TWRP's unzip cannot stream ZIP64 entries, so
# the payload is dd'd straight out of the zip at its 4096-aligned offset.
ui_print "Flashing {dd_part}..."
set_progress {{progress}}
dd if="$ZIPFILE" bs=4096 skip="$SYS_OFFSET_4K" count="$SYS_GZ_4K" 2>/dev/null | head -c "$SYS_GZ_SIZE" | gzip -dc | dd of="{big_dev}" bs=4M conv=fsync 2>/dev/null || abort "{dd_part}.img write failed"

{magic[dd_part]}

# The pipe above hides read and gzip errors, so check what was written.
SYS_SUM=$(head -c "{big_size}" "{big_dev}" | sha256sum | cut -d' ' -f1)
[ "$SYS_SUM" = "${sha_var}" ] || abort "{dd_part}.img checksum mismatch; download the zip again"
""".strip()
    flash_other = f"""ui_print "Flashing {other}..."
set_progress {{progress}}
unzip -p "$ZIPFILE" images/{other}.img | dd of="{other_dev}" bs=4M conv=fsync 2>/dev/null || abort "{other}.img write failed"

{magic[other]}"""
    if dd_part == "system":
        flash = flash_big.replace("{progress}", "0.2") + "\n\n" + flash_other.replace("{progress}", "0.7")
    else:
        flash = flash_other.replace("{progress}", "0.2") + "\n\n" + flash_big.replace("{progress}", "0.5")
    return f"""#!/sbin/sh
# a52sxq direct port installer (TWRP/OrangeFox)
OUTFD=$2
ZIPFILE=$3

ui_print() {{
  # TWRP passes OUTFD=31; mksh cannot redirect to fds above 9 with >&N.
  echo "ui_print $1" > /proc/self/fd/$OUTFD
  echo "ui_print" > /proc/self/fd/$OUTFD
}}

abort() {{
  ui_print "ERROR: $1"
  exit 1
}}

set_progress() {{
  echo "set_progress $1" > /proc/self/fd/$OUTFD
}}

SYSTEM_SIZE={system_size}
PRODUCT_SIZE={product_size}
SYSTEM_FS={system_fs}
PRODUCT_FS={product_fs}
SUPER_SIZE={SUPER_SIZE}
SUPER_GROUP={SUPER_GROUP}
# Fixed-width zero-padded zip layout constants (leading zeros stripped for dd)
SYS_OFFSET_4K={sys_offset_4k:012d}
# (the block count is precomputed: recovery's mksh only has 32-bit math)
SYS_GZ_SIZE={sys_gz_size:016d}
SYS_GZ_4K={-(-sys_gz_size // 4096):012d}
SYS_OFFSET_4K=$(echo "$SYS_OFFSET_4K" | sed 's/^0*//')
SYS_GZ_SIZE=$(echo "$SYS_GZ_SIZE" | sed 's/^0*//')
SYS_GZ_4K=$(echo "$SYS_GZ_4K" | sed 's/^0*//')
{sha_var}={system_sha256}

ui_print "{hdr1}"
ui_print "{hdr2}"

# Device assertion (skip with: touch /tmp/a52sxq_skip_assert)
if [ ! -f /tmp/a52sxq_skip_assert ]; then
  DEVICE="$(getprop ro.product.device)$(getprop ro.product.vendor.device)$(getprop ro.product.model)"
  case "$DEVICE" in
    *a52sxq*|*a52xq*|*SM-A528B*|*SM-A528*) ;;
    *) abort "This package is only for Samsung Galaxy A52s 5G (a52sxq / SM-A528B); found: $DEVICE" ;;
  esac
fi

LPTOOLS="$(command -v lptools 2>/dev/null)"
if [ -z "$LPTOOLS" ] && [ -x /sbin/lptools ]; then
  LPTOOLS=/sbin/lptools
fi
if [ -z "$LPTOOLS" ] && [ -x /system/bin/lptools ]; then
  LPTOOLS=/system/bin/lptools
fi
[ -n "$LPTOOLS" ] || abort "lptools not found in this recovery"
for TOOL in gzip head sha256sum; do
  command -v $TOOL >/dev/null 2>&1 || abort "$TOOL not found in this recovery"
done
# Checked before anything is written: a partial download fails here.
unzip -l "$ZIPFILE" images/{dd_part}.img.gz >/dev/null 2>&1 || abort "images/{dd_part}.img.gz missing from zip"
unzip -l "$ZIPFILE" images/{other}.img >/dev/null 2>&1 || abort "images/{other}.img missing from zip"

set_progress 0.05

umount /system 2>/dev/null
umount /system_root 2>/dev/null
umount /product 2>/dev/null

$LPTOOLS unmap system 2>/dev/null
$LPTOOLS unmap product 2>/dev/null

# Shrink product first: this frees the previous ROM's product space inside
# super BEFORE system grows into it. vendor and odm stay 100% untouched.
$LPTOOLS resize product $PRODUCT_SIZE || abort "lptools resize product failed"
{bundle_resize}$LPTOOLS resize system $SYSTEM_SIZE || abort "lptools resize system failed"

$LPTOOLS map system || abort "lptools map system failed"
$LPTOOLS map product || abort "lptools map product failed"

SYS_DEV=/dev/block/mapper/system
PROD_DEV=/dev/block/mapper/product
[ -b "$SYS_DEV" ] || abort "$SYS_DEV missing after map"
[ -b "$PROD_DEV" ] || abort "$PROD_DEV missing after map"

{flash}

{bundle_write}set_progress 0.95
sync

# Stale dex caches reference the previous ROM's framework.
if [ -d /data/system/package_cache ]; then
  rm -rf /data/system/package_cache/* 2>/dev/null
fi

set_progress 1.0
exit 0
"""


def repack_twrp_zip(
    source_zip: str,
    output_zip: str,
    work_dir: str,
    allow_oversize: bool = False,
    bundle_dir: str | None = None,
    log=default_log,
    kernel: str | None = None,
) -> str:
    """Rebuilds a port zip around the system/product images of an existing
    one: fresh update-binary and bundle, no firmware extraction or patching."""
    os.makedirs(work_dir, exist_ok=True)
    meta = {}
    with zipfile.ZipFile(source_zip) as z:
        for line in z.read("build-info.txt").decode().splitlines():
            key, sep, value = line.partition(": ")
            if sep:
                meta[key] = value
        imgs = {}
        for name in ("system", "product"):
            dst = os.path.join(work_dir, f"{name}.img")
            log(f"Extracting {name}.img from {source_zip}")
            member = f"images/{name}.img"
            packed = member + ".gz" in z.namelist()
            with z.open(member + ".gz" if packed else member) as raw, open(
                dst, "wb"
            ) as out:
                src = gzip.GzipFile(fileobj=raw) if packed else raw
                shutil.copyfileobj(src, out, 16 << 20)
            imgs[name] = dst
    system_fs = meta.get("system.img", "(erofs)").split("(")[-1].split(")")[0]
    product_fs = meta.get("product.img", "(ext4)").split("(")[-1].split(")")[0]
    extra = {
        k: meta[k]
        for k in (
            "display_id",
            "fingerprint",
            "rom_type",
            "hyperos_version",
            "donor_model",
        )
        if k in meta
    }
    if kernel:
        extra["kernel"] = kernel
    extra["repacked_from"] = os.path.basename(source_zip)
    tmp_out = output_zip
    if os.path.abspath(output_zip) == os.path.abspath(source_zip):
        tmp_out = output_zip + ".repack.tmp"
    try:
        build_twrp_zip(
            imgs["system"],
            imgs["product"],
            tmp_out,
            system_fs=system_fs,
            product_fs=product_fs,
            source_name=meta.get("source", ""),
            extra_info=extra,
            allow_oversize=allow_oversize,
            bundle_dir=bundle_dir,
            log=log,
        )
        if tmp_out != output_zip:
            os.replace(tmp_out, output_zip)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    return output_zip


def build_dsu_zip(
    system_img: str,
    product_img: str,
    output_zip: str,
    log=default_log,
) -> str:
    """Packages the root-level system/product pair consumed by DSU Sideloader."""
    os.makedirs(os.path.dirname(os.path.abspath(output_zip)), exist_ok=True)
    log(f"Packaging DSU zip {output_zip}")
    with zipfile.ZipFile(
        output_zip,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        allowZip64=True,
        compresslevel=ZIP_DEFLATE_LEVEL,
    ) as z:
        for path, arcname in (
            (system_img, "system.img"),
            (product_img, "product.img"),
        ):
            z.write(path, arcname, compress_type=zipfile.ZIP_DEFLATED)
    size_mb = os.path.getsize(output_zip) // (1024 * 1024)
    log(f"Created DSU zip {output_zip} ({size_mb} MB)")
    return output_zip


def build_twrp_zip(
    system_img: str,
    product_img: str,
    output_zip: str,
    system_fs: str = "erofs",
    product_fs: str = "ext4",
    source_name: str = "",
    extra_info: dict | None = None,
    allow_oversize: bool = False,
    bundle_dir: str | None = None,
    log=default_log,
) -> str:
    """Packages the TWRP-flashable zip. The larger of system.img/product.img
    goes in as a ZIP_STORED .img.gz, which the installer reads by offset."""
    system_size = os.path.getsize(system_img)
    product_size = os.path.getsize(product_img)
    if system_size + product_size > MAX_SYSTEM_PRODUCT_BYTES and not allow_oversize:
        raise RuntimeError(
            "system+product exceed the super budget; refusing to package"
        )

    bundle_imgs = {}
    if bundle_dir:
        for part in BUNDLE_LOGICAL + BUNDLE_PHYSICAL:
            path = os.path.join(bundle_dir, f"{part}.img")
            if os.path.isfile(path):
                bundle_imgs[part] = path
        if not bundle_imgs:
            raise RuntimeError(f"--bundle: no partition images found in {bundle_dir}")
        logical_bytes = sum(
            os.path.getsize(bundle_imgs[p]) for p in BUNDLE_LOGICAL if p in bundle_imgs
        )
        if logical_bytes > RESERVED_VENDOR_ODM_BYTES and not allow_oversize:
            raise RuntimeError(
                f"bundled vendor+odm ({logical_bytes} bytes) exceed the "
                f"{RESERVED_VENDOR_ODM_BYTES}-byte super reserve"
            )
    bundle_sizes = {p: os.path.getsize(path) for p, path in bundle_imgs.items()}

    if system_size % 4096:
        raise RuntimeError(
            f"system.img size {system_size} is not 4096-aligned; "
            "dd block extraction requires exact block alignment"
        )

    def sha256(path: str) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    # Hash all image payloads once, in parallel (build-info + verification).
    all_imgs = [system_img, product_img] + [
        bundle_imgs[p] for p in bundle_imgs
    ]
    with concurrent.futures.ThreadPoolExecutor(
        max_workers=min(8, len(all_imgs))
    ) as pool:
        digests = list(pool.map(sha256, all_imgs))
    img_sha = dict(zip(all_imgs, digests))

    info_lines = [
        f"source: {source_name}",
        f"built: {time.strftime('%Y-%m-%d %H:%M:%S %z')}",
        f"system.img: {system_size} bytes ({system_fs}) sha256={img_sha[system_img]}",
        f"product.img: {product_size} bytes ({product_fs}) sha256={img_sha[product_img]}",
        f"super: {SUPER_SIZE} bytes group={SUPER_GROUP}",
    ]
    for part, path in bundle_imgs.items():
        info_lines.append(
            f"bundled {part}.img: {bundle_sizes[part]} bytes sha256={img_sha[path]}"
        )
    for key, value in (extra_info or {}).items():
        info_lines.append(f"{key}: {value}")

    info = extra_info or {}
    rom_type = info.get("rom_type", "coloros")
    header_kwargs = {
        "rom_type": rom_type,
        "hyperos_version": info.get("hyperos_version", ""),
        "magicos_version": info.get("magicos_version", ""),
        "originos_version": info.get("originos_version", ""),
        "donor_model": info.get("donor_model", ""),
    }
    hdr1, hdr2 = _installer_header(info.get("display_id", ""), **header_kwargs)
    updater_script = (
        f"# Dummy file; flasher logic is in update-binary\n# {hdr1}\n# {hdr2}\n"
    )
    build_info = "\n".join(info_lines) + "\n"

    # Zip layout: TWRP's toybox unzip cannot stream >4 GiB ZIP64 entries, so
    # images/system.img.gz is ZIP_STORED at a 4096-aligned payload offset that
    # update-binary dd's straight out of the zip. Every other image is
    # ZIP_DEFLATED. Because deflated sizes aren't known until written, the
    # offset is measured from the output file position after the last
    # deflated entry instead of pre-computed from stored sizes.
    name_updater = "META-INF/com/google/android/updater-script"
    name_info = "build-info.txt"
    name_binary = "META-INF/com/google/android/update-binary"
    name_pad = "META-INF/a52sxq_pad"
    dd_part = "product" if product_size > system_size else "system"
    other = "system" if dd_part == "product" else "product"
    images = {"system": system_img, "product": product_img}
    dd_img, other_img = images[dd_part], images[other]
    dd_size = os.path.getsize(dd_img)
    name_dd, name_other = f"images/{dd_part}.img.gz", f"images/{other}.img"

    os.makedirs(os.path.dirname(os.path.abspath(output_zip)), exist_ok=True)
    log(f"Packaging {output_zip}")
    zlevel = ZIP_DEFLATE_LEVEL
    with zipfile.ZipFile(
        output_zip, "w", allowZip64=True, compresslevel=zlevel
    ) as z:
        z.writestr(
            name_updater, updater_script, compress_type=zipfile.ZIP_STORED
        )
        z.writestr(name_info, build_info, compress_type=zipfile.ZIP_STORED)
        z.write(other_img, name_other, compress_type=zipfile.ZIP_DEFLATED)
        for part, path in bundle_imgs.items():
            z.write(
                path, f"images/{part}.img",
                compress_type=zipfile.ZIP_DEFLATED,
            )

        # Measured position: the next local header starts here. update-binary
        # (which embeds the real offset) and the alignment pad still precede
        # system.img, so reserve their worst-case headers + known lengths.
        pos = z.fp.tell()
        def installer(offset_4k: int, gz_size: int) -> str:
            return render_update_binary(
                system_size, product_size, system_fs, product_fs,
                offset_4k, gz_size, bundle_sizes,
                display_id=info.get("display_id", ""),
                system_sha256=img_sha[dd_img],
                dd_part=dd_part,
                **header_kwargs,
            )

        binary_len = len(installer(0, 0))
        sys_header = 30 + len(name_dd) + 20  # zip64 extra for stored
        base = (
            pos
            + 30 + len(name_binary) + binary_len
            + 30 + len(name_pad)
            + sys_header
        )
        pad_len = (4096 - (base % 4096)) % 4096
        sys_payload_offset = base + pad_len
        assert sys_payload_offset % 4096 == 0
        assert sys_payload_offset < (1 << 32), (
            "everything before {dd_part}.img must stay non-ZIP64 (<4 GiB)"
        )
        sys_offset_4k = sys_payload_offset // 4096
        # The compressed size is only known once system.img.gz is written, so
        # the installer goes in first and is filled in afterwards.
        bin_zinfo = zipfile.ZipInfo(name_binary)
        z.writestr(
            bin_zinfo, installer(sys_offset_4k, 0),
            compress_type=zipfile.ZIP_STORED,
        )
        z.writestr(name_pad, b"\0" * pad_len, compress_type=zipfile.ZIP_STORED)
        # force_zip64 pins the 20-byte zip64 extra even for small test images
        # so the measured layout math holds for every image size.
        sys_zinfo = zipfile.ZipInfo(name_dd)
        sys_zinfo.compress_type = zipfile.ZIP_STORED
        log(f"Compressing {dd_part}.img ({dd_size >> 20} MB, gzip -{zlevel})")
        with z.open(sys_zinfo, mode="w", force_zip64=True) as out_f:
            sys_gz_size = _write_gzip(dd_img, out_f, zlevel)

        update_binary = installer(sys_offset_4k, sys_gz_size).encode()
        assert len(update_binary) == binary_len == bin_zinfo.file_size, (
            "update-binary length changed between probe and real render"
        )
        bin_zinfo.CRC = zlib.crc32(update_binary)
        end = z.fp.tell()
        z.fp.seek(bin_zinfo.header_offset)
        z.fp.write(bin_zinfo.FileHeader(zip64=False) + update_binary)
        z.fp.seek(end)

    # Verify the layout actually produced by zipfile before trusting it.
    with zipfile.ZipFile(output_zip) as z:
        assert z.read(name_binary) == update_binary
        sys_info = z.getinfo(name_dd)
        assert sys_info.header_offset + 30 + len(name_dd) + 20 == (
            sys_payload_offset
        ), f"{name_dd} local header misplaced at {sys_info.header_offset}"
        # Every pre-system entry must be non-ZIP64 (32-bit offsets).
        for info in z.infolist():
            if info.filename == name_dd:
                break
            assert info.header_offset < (1 << 32), info.filename
        # Round-trip every deflated entry against the build-info digests.
        for info in z.infolist():
            if info.compress_type != zipfile.ZIP_DEFLATED:
                continue
            source_path = (
                other_img
                if info.filename == name_other
                else bundle_imgs[os.path.basename(info.filename)[:-4]]
            )
            digest = hashlib.sha256()
            with z.open(info) as src:
                for chunk in iter(lambda: src.read(8 * 1024 * 1024), b""):
                    digest.update(chunk)
            assert digest.hexdigest() == img_sha[source_path], (
                f"deflated {info.filename} failed sha256 verification"
            )
    with open(output_zip, "rb") as f:
        f.seek(sys_info.header_offset + 26)
        nlen, xlen = struct.unpack("<HH", f.read(4))
        real_payload = sys_info.header_offset + 30 + nlen + xlen
        if real_payload != sys_payload_offset:
            raise RuntimeError(
                f"system.img payload offset mismatch: predicted "
                f"{sys_payload_offset}, actual {real_payload}"
            )
        # Unpack it the way the installer does and compare the whole image.
        f.seek(real_payload)
        digest = hashlib.sha256()
        inflate = zlib.decompressobj(31)
        remaining = sys_gz_size
        while remaining:
            chunk = f.read(min(8 * 1024 * 1024, remaining))
            if not chunk:
                break
            digest.update(inflate.decompress(chunk))
            remaining -= len(chunk)
        if (
            not inflate.eof
            or inflate.unused_data
            or digest.hexdigest() != img_sha[dd_img]
        ):
            raise RuntimeError(f"{name_dd} failed sha256 verification")
    log(
        f"{name_dd} payload at 4K block {sys_offset_4k} "
        f"(byte {sys_payload_offset}, {sys_gz_size} bytes, "
        f"{sys_gz_size * 100 // dd_size}% of {dd_part}.img)"
    )
    size_mb = os.path.getsize(output_zip) // (1024 * 1024)
    log(f"Created {output_zip} ({size_mb} MB)")
    return output_zip


def render_delta_update_binary(patches: list[dict]) -> str:
    """Renders a POSIX sh TWRP update-binary that applies xdelta3 patches
    to mapped dynamic partitions (system / product)."""
    blocks = []
    for p in patches:
        part = p["name"]
        old_size = p["old_size"]
        new_size = p["new_size"]
        old_sha = p["old_sha256"]
        new_sha = p["new_sha256"]
        mount_extra = "umount /system_root 2>/dev/null\n" if part == "system" else ""
        blocks.append(
            f"""ui_print "Patching {part}..."
{mount_extra}umount /{part} 2>/dev/null
$LPTOOLS map {part} 2>/dev/null || true
DEV=/dev/block/mapper/{part}
[ -b "$DEV" ] || abort "$DEV not found"
CUR_SUM=$(head -c {old_size} "$DEV" 2>/dev/null | sha256sum | cut -d' ' -f1)
if [ "$CUR_SUM" = "{new_sha}" ]; then
  ui_print "{part} is already at target version, skipping."
else
  [ "$CUR_SUM" = "{old_sha}" ] || abort "{part} base mismatch (expected {old_sha}, got $CUR_SUM)"
  OUT_IMG="$STAGE_DIR/delta_{part}.img"
  rm -f "$OUT_IMG"
  unzip -p "$ZIPFILE" deltas/{part}.xdelta | "$XDELTA3" -d -c -s "$DEV" > "$OUT_IMG" || abort "xdelta3 failed for {part}"
  NEW_SUM=$(sha256sum "$OUT_IMG" | cut -d' ' -f1)
  [ "$NEW_SUM" = "{new_sha}" ] || abort "{part} patched SHA-256 mismatch"
  $LPTOOLS unmap {part} 2>/dev/null
  $LPTOOLS resize {part} {new_size} || abort "lptools resize {part} failed"
  $LPTOOLS map {part} || abort "lptools map {part} failed"
  [ -b "$DEV" ] || abort "$DEV missing after map"
  ui_print "Writing {part}..."
  dd if="$OUT_IMG" of="$DEV" bs=4M conv=fsync 2>/dev/null || abort "{part} write failed"
  rm -f "$OUT_IMG"
fi
"""
        )

    patch_script = "".join(blocks)
    clear_dalvik = (
        'if [ -d /data/dalvik-cache ]; then\n  rm -rf /data/dalvik-cache/*\nfi\n'
        if any(p["name"] == "system" for p in patches)
        else ""
    )
    return f"""#!/sbin/sh
# ColorOS 17 -> a52sxq TWRP xdelta3 delta updater
OUTFD=$2
ZIPFILE=$3

ui_print() {{
  echo "ui_print $1" > /proc/self/fd/$OUTFD
  echo "ui_print" > /proc/self/fd/$OUTFD
}}

abort() {{
  ui_print "ERROR: $1"
  exit 1
}}

ui_print "========================================"
ui_print "  ColorOS 17 a52sxq Delta Patcher"
ui_print "========================================"

if [ ! -f /tmp/a52sxq_skip_assert ]; then
  DEVICE="$(getprop ro.product.device)$(getprop ro.product.vendor.device)$(getprop ro.product.model)"
  case "$DEVICE" in
    *a52sxq*|*a52xq*|*SM-A528B*|*SM-A528*) ;;
    *) abort "This package is only for Samsung Galaxy A52s 5G (a52sxq / SM-A528B); found: $DEVICE" ;;
  esac
fi

LPTOOLS=$(command -v lptools || true)
[ -n "$LPTOOLS" ] || abort "lptools not found in recovery"

XDELTA3=/tmp/xdelta3
unzip -p "$ZIPFILE" bin/xdelta3 > "$XDELTA3" || abort "failed to extract xdelta3"
chmod 0755 "$XDELTA3"

if [ -d /data/local/tmp ] || mount /data 2>/dev/null; then
  mkdir -p /data/local/tmp
  STAGE_DIR=/data/local/tmp
else
  STAGE_DIR=/tmp
fi

{patch_script}{clear_dalvik}rm -f "$XDELTA3"
ui_print "Done! Reboot when ready."
exit 0
"""


def _resolve_delta_images(source: str, extract_dir: str, log=default_log) -> dict[str, str]:
    """Returns {part: img_path} for system/product from a port zip or dir."""
    imgs: dict[str, str] = {}
    if os.path.isdir(source):
        for part in ("system", "product"):
            p = os.path.join(source, f"{part}.img")
            if os.path.isfile(p):
                imgs[part] = p
        return imgs
    if os.path.isfile(source) and zipfile.is_zipfile(source):
        os.makedirs(extract_dir, exist_ok=True)
        with zipfile.ZipFile(source, "r") as z:
            names = set(z.namelist())
            for part in ("system", "product"):
                entry = f"images/{part}.img"
                if entry in names:
                    out_p = os.path.join(extract_dir, f"{part}.img")
                    log(f"Extracting {entry} from {os.path.basename(source)}...")
                    with z.open(entry) as src, open(out_p, "wb") as dst:
                        shutil.copyfileobj(src, dst, 4 * 1024 * 1024)
                    imgs[part] = out_p
        return imgs
    raise FileNotFoundError(f"Delta source not found or invalid: {source}")


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def build_delta_twrp_zip(
    old_source: str,
    new_source: str,
    output_zip: str,
    work_dir: str,
    log=default_log,
) -> str:
    """Creates a TWRP-flashable xdelta3 delta zip between old_source and new_source."""
    xdelta_host = shutil.which("xdelta3") or "/opt/homebrew/bin/xdelta3"
    if not (os.path.isfile(xdelta_host) and os.access(xdelta_host, os.X_OK)):
        raise RuntimeError("xdelta3 not found on host (brew install xdelta)")
    xdelta_target = os.path.join(
        REPO_ROOT, "prebuilts", "bin", "Linux", "aarch64", "xdelta3"
    )
    if not os.path.isfile(xdelta_target):
        raise FileNotFoundError(f"Missing target xdelta3 binary: {xdelta_target}")

    shutil.rmtree(work_dir, ignore_errors=True)
    os.makedirs(work_dir, exist_ok=True)
    try:
        old_imgs = _resolve_delta_images(
            old_source, os.path.join(work_dir, "old"), log=log
        )
        new_imgs = _resolve_delta_images(
            new_source, os.path.join(work_dir, "new"), log=log
        )
        patches: list[dict] = []
        for part in ("system", "product"):
            if part not in old_imgs or part not in new_imgs:
                continue
            old_p, new_p = old_imgs[part], new_imgs[part]
            old_sha = _sha256_file(old_p)
            new_sha = _sha256_file(new_p)
            if old_sha == new_sha:
                log(f"{part}.img unchanged, skipping")
                continue
            delta_p = os.path.join(work_dir, f"{part}.xdelta")
            log(f"Generating xdelta3 patch for {part}.img...")
            res = subprocess.run(
                [xdelta_host, "-e", "-S", "djw", "-f", "-s", old_p, new_p, delta_p],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(
                    f"xdelta3 failed for {part}: {res.stderr.strip()}"
                )
            patches.append(
                {
                    "name": part,
                    "old_size": os.path.getsize(old_p),
                    "new_size": os.path.getsize(new_p),
                    "old_sha256": old_sha,
                    "new_sha256": new_sha,
                    "delta_path": delta_p,
                }
            )
        if not patches:
            raise RuntimeError("No changed partitions found between old and new")

        update_binary = render_delta_update_binary(patches).encode("utf-8")
        updater_script = "# Dummy file; flasher logic is in update-binary\n"
        os.makedirs(os.path.dirname(os.path.abspath(output_zip)), exist_ok=True)
        with zipfile.ZipFile(
            output_zip, "w", allowZip64=True, compresslevel=ZIP_DEFLATE_LEVEL
        ) as z:
            z.writestr(
                "META-INF/com/google/android/updater-script",
                updater_script,
                compress_type=zipfile.ZIP_STORED,
            )
            bi = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
            bi.external_attr = 0o755 << 16
            z.writestr(bi, update_binary, compress_type=zipfile.ZIP_DEFLATED)
            xi = zipfile.ZipInfo("bin/xdelta3")
            xi.external_attr = 0o755 << 16
            with open(xdelta_target, "rb") as xf:
                z.writestr(xi, xf.read(), compress_type=zipfile.ZIP_DEFLATED)
            for p in patches:
                z.write(
                    p["delta_path"],
                    f"deltas/{p['name']}.xdelta",
                    compress_type=zipfile.ZIP_STORED,
                )
        size_mb = round(os.path.getsize(output_zip) / (1024 * 1024), 1)
        log(f"Created delta zip {output_zip} ({size_mb} MB)")
        return output_zip
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Direct ColorOS / HyperOS / MagicOS / OriginOS firmware-to-TWRP port for a52sxq"
    )
    parser.add_argument(
        "firmware", nargs="?", help="firmware zip or extracted directory"
    )
    parser.add_argument(
        "--repack-from",
        default=None,
        metavar="ZIP",
        help="reuse system.img/product.img from an existing port zip and "
        "only regenerate the installer + bundled images (no extract/patch); "
        "positional argument is then just the output zip",
    )
    parser.add_argument(
        "--delta-from",
        default=None,
        metavar="OLD",
        help="create a TWRP xdelta3 delta zip from OLD (port zip or images dir) "
        "to firmware (new port zip or images dir); output is the second positional",
    )
    parser.add_argument(
        "output",
        nargs="?",
        default=None,
        help="output TWRP zip (default: out/ColorOS-<Global|CN>-<ver>-a52sxq-<YYYYMMDD-HHMM>.zip)",
    )
    parser.add_argument("--fs", choices=("erofs", "ext4"), default="erofs")
    parser.add_argument("--work-dir", default="./tmp/a52sxq_port")
    parser.add_argument("--reuse-cache", action="store_true")
    parser.add_argument("--keep-work", action="store_true")
    parser.add_argument("--adb-pubkey", default=None)
    parser.add_argument("--no-aperture", action="store_true")
    parser.add_argument("--allow-oversize", action="store_true")
    parser.add_argument(
        "--bundle",
        default=None,
        metavar="DIR",
        help="vendor/odm/boot/dtbo/vendor_boot/vbmeta/vbmeta_system images "
        "flashed byte-for-byte for a standalone zip (default: "
        "a52sxq_stock/bundle when it exists)",
    )
    parser.add_argument(
        "--kernel",
        choices=tuple(KERNEL_BUNDLE_DIRS),
        default=None,
        help="kernel image set to bundle: 5.4 (default, verified on board "
        "revisions 00-02) or 6.12 (experimental, board-id 02 only); "
        "shorthand for --bundle a52sxq_stock/bundle-<kernel>",
    )
    parser.add_argument(
        "--no-bundle",
        action="store_true",
        help="system/product only; keep the installed vendor/odm/boot etc.",
    )
    parser.add_argument(
        "--permissive",
        action="store_true",
        help="hexpatch init to SELinux permissive (debug builds; default is enforcing)",
    )
    parser.add_argument(
        "--cn-cards",
        dest="cn_cards",
        action="store_true",
        default=True,
        help="keep Quick Glance and the Intelligent Service Framework "
        "(default; backwards-compatible no-op)",
    )
    parser.add_argument(
        "--no-cn-cards",
        dest="cn_cards",
        action="store_false",
        help="remove Quick Glance and Intelligent Service Framework "
        "(ColorOS CN widget picker and cards)",
    )
    parser.add_argument(
        "--debloat-file",
        default=None,
        metavar="PATH",
        help="commentable debloat list (default depends on the detected ROM)",
    )
    parser.add_argument(
        "--keep",
        action="append",
        default=[],
        metavar="ENTRY",
        help="keep a debloat entry by path, basename or glob (repeatable)",
    )
    parser.add_argument(
        "--debloat",
        action="append",
        default=[],
        metavar="ENTRY",
        help="add an extra debloat path or glob (repeatable)",
    )
    parser.add_argument(
        "--no-debloat",
        action="store_true",
        help="disable all debloating",
    )
    parser.add_argument(
        "--dsu",
        action="store_true",
        help="output a DSU Sideloader zip containing only system.img and product.img",
    )
    parser.add_argument(
        "--release",
        action="store_true",
        help="public build: ADB off by default (MTP), no debug props; "
        "refuses --adb-pubkey/--permissive",
    )
    args = parser.parse_args(argv)
    if args.release and (args.adb_pubkey or args.permissive):
        parser.error("--release cannot be combined with --adb-pubkey or --permissive")
    if args.no_bundle and (args.bundle or args.kernel):
        parser.error("--no-bundle cannot be combined with --bundle or --kernel")
    if args.bundle and args.kernel:
        parser.error("--bundle and --kernel are mutually exclusive")
    if args.kernel:
        if not os.path.isdir(KERNEL_BUNDLE_DIRS[args.kernel]):
            parser.error(
                f"--kernel {args.kernel}: {KERNEL_BUNDLE_DIRS[args.kernel]} "
                "is not a directory"
            )
        args.bundle = KERNEL_BUNDLE_DIRS[args.kernel]
    if args.bundle and not os.path.isdir(args.bundle):
        parser.error(f"--bundle: {args.bundle} is not a directory")
    if args.dsu:
        args.bundle = None
    if not args.dsu and not args.bundle and not args.no_bundle:
        if os.path.isdir(DEFAULT_BUNDLE_DIR):
            args.bundle = DEFAULT_BUNDLE_DIR
        else:
            default_log(
                f"No {DEFAULT_BUNDLE_DIR}: building without bundled "
                "vendor/odm/boot images (installed ones are kept)"
            )
    kernel_label = _kernel_label(args.bundle, args.kernel)
    if not args.dsu and args.bundle:
        default_log(
            f"Bundling partition images from {args.bundle} (kernel {kernel_label})"
        )

    if args.delta_from:
        if not args.firmware or not args.output:
            parser.error("--delta-from needs <new_zip_or_dir> and <output_delta.zip>")
        build_delta_twrp_zip(
            args.delta_from,
            args.firmware,
            args.output,
            os.path.join(args.work_dir, "delta"),
        )
        return 0
    if args.repack_from:
        # Positionals are "firmware output"; in repack mode only an output
        # path is given, which argparse puts in `firmware`.
        output = args.output or args.firmware
        if not output:
            parser.error("--repack-from needs an output zip path")
        repack_twrp_zip(
            args.repack_from,
            output,
            os.path.join(args.work_dir, "repack"),
            allow_oversize=args.allow_oversize,
            bundle_dir=args.bundle,
            kernel=kernel_label,
        )
        return 0
    if not args.firmware:
        parser.error("firmware is required (or use --repack-from)")
    log = default_log
    timer = _PhaseTimer(log)
    partition_dirs, labels_root = extract_and_unpack(
        args.firmware, args.work_dir, reuse_cache=args.reuse_cache, log=log
    )
    timer.mark("extract_and_unpack")
    stage_system, stage_product = apply_a52sxq_patches(
        partition_dirs,
        args.work_dir,
        with_aperture=not args.no_aperture,
        adb_pubkey=args.adb_pubkey,
        permissive=args.permissive,
        release=args.release,
        cn_cards=args.cn_cards,
        debloat_file=args.debloat_file,
        keep_entries=args.keep,
        extra_debloat=args.debloat,
        no_debloat=args.no_debloat,
        log=log,
        firmware_path=args.firmware,
    )
    timer.mark("apply_a52sxq_patches")
    images_dir = os.path.join(args.work_dir, "images")
    system_img, product_img = build_partition_images(
        stage_system,
        stage_product,
        labels_root,
        images_dir,
        system_fs=args.fs,
        allow_oversize=args.allow_oversize,
        log=log,
    )
    timer.mark("build_partition_images")
    extra = {}
    if args.bundle:
        extra["kernel"] = kernel_label
    build_prop = os.path.join(stage_system, "system", "build.prop")
    if os.path.isfile(build_prop):
        with open(build_prop, errors="surrogateescape") as f:
            for line in f:
                if line.startswith("ro.build.display.id="):
                    extra["display_id"] = line.strip().split("=", 1)[1]
                elif line.startswith("ro.build.fingerprint="):
                    extra["fingerprint"] = line.strip().split("=", 1)[1]
                elif line.startswith("ro.system.build.fingerprint="):
                    extra.setdefault("fingerprint", line.strip().split("=", 1)[1])
                elif line.startswith("ro.mi.os.version.incremental="):
                    extra["hyperos_version"] = line.strip().split("=", 1)[1]
                elif line.startswith("ro.comp.hl.product_base_version="):
                    extra["magicos_version"] = line.strip().split("=", 1)[1]
                elif line.startswith("ro.vivo.os.build.display.id="):
                    extra["originos_version"] = line.strip().split("=", 1)[1]
                elif line.startswith("ro.vivo.system.product.model="):
                    extra["donor_model"] = line.strip().split("=", 1)[1]
    if extra.get("originos_version", "").casefold().startswith("originos"):
        extra["rom_type"] = "originos"
    if extra.get("hyperos_version") or os.path.isdir(
        os.path.join(stage_system, "mi_ext")
    ):
        extra["rom_type"] = "hyperos"
        extra.setdefault("hyperos_version", "")
    if extra.get("magicos_version") or any(
        os.path.isdir(os.path.join(stage_system, name))
        for name in ("product_h", "hw_product")
    ):
        extra["rom_type"] = "magicos"
        extra.setdefault("magicos_version", "")
        extra.setdefault("donor_model", extra.get("magicos_version", ""))
    miui_version = ""
    product_prop = os.path.join(stage_product, "etc", "build.prop")
    if os.path.isfile(product_prop):
        with open(product_prop, errors="surrogateescape") as f:
            for line in f:
                if line.startswith("ro.product.product.model="):
                    extra.setdefault("donor_model", line.strip().split("=", 1)[1])
                elif line.startswith("ro.miui.ui.version.name="):
                    miui_version = line.strip().split("=", 1)[1]
                elif line.startswith("ro.product.build.fingerprint="):
                    extra.setdefault("fingerprint", line.strip().split("=", 1)[1])
    if extra.get("rom_type") in HONOR_ROM_TYPES and re.match(
        r"^[A-Z0-9]+-", extra.get("magicos_version", "")
    ):
        extra["donor_model"] = extra["magicos_version"]
    if "rom_type" not in extra and miui_version:
        extra["rom_type"] = "miui"
    output_zip = args.output or _default_output_zip(
        extra.get("display_id", ""),
        rom_type=extra.get("rom_type", "coloros"),
        hyperos_version=extra.get("hyperos_version", ""),
        magicos_version=extra.get("magicos_version", ""),
        donor_model=extra.get("donor_model", ""),
        dsu=args.dsu,
        originos_version=extra.get("originos_version", ""),
    )
    os.makedirs(os.path.dirname(output_zip) or ".", exist_ok=True)
    if args.dsu:
        build_dsu_zip(system_img, product_img, output_zip, log=log)
        timer.mark("build_dsu_zip")
    else:
        if not args.keep_work:
            images = [system_img, product_img]
            if args.bundle:
                images += glob.glob(os.path.join(args.bundle, "*.img"))
            _free_space_for_zip(args.work_dir, output_zip, images, log)
        build_twrp_zip(
            system_img,
            product_img,
            output_zip,
            system_fs=args.fs,
            source_name=os.path.basename(str(args.firmware)),
            extra_info=extra,
            allow_oversize=args.allow_oversize,
            bundle_dir=args.bundle,
            log=log,
        )
        timer.mark("build_twrp_zip")
    if not args.keep_work:
        shutil.rmtree(os.path.join(args.work_dir, "stage"), ignore_errors=True)
        shutil.rmtree(images_dir, ignore_errors=True)
    log("Done!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
