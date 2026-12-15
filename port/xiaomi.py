"""Xiaomi HyperOS/MIUI vendor support for the direct a52sxq port."""

import os
import re

from port.core import fsops
from port.core.context import PatchContext
from port.core.framework import edit_framework
from port import oplus

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HYPEROS_ASSETS_DIR = os.path.join(REPO_ROOT, "device", "a52sxq", "hyperos")


def get_display_name(ctx: PatchContext) -> str | None:
    system_prop = ctx.partition_prop("system")
    if ctx.rom_type == "miui":
        if system_prop is None:
            return None
        return f"MIUI [{system_prop.get_build_incremental()}]"
    if ctx.rom_type == "hyperos":
        version = (
            system_prop.get_hyperos_version() if system_prop else ""
        ) or ctx.info.build_incremental
        return f"HyperOS [{version}]"
    return None


def patch(ctx: PatchContext, *, device_features_dir: str | None = None) -> None:
    system_dir = ctx.partition_dirs["system"]
    product = ctx.partition_dirs["product"]
    system = os.path.join(system_dir, "system")
    if not os.path.isdir(system):
        system = ctx.system_root()

    candidates = (
        device_features_dir,
        os.path.join(ctx.patches_dir, "miui_device_features"),
        os.path.join(HYPEROS_ASSETS_DIR, "miui_device_features"),
    )
    features_src = next(
        (path for path in candidates if path and os.path.isdir(path)), None
    )
    if features_src:
        try:
            modern_layout = ctx.is_android_at_least(10)
        except (ValueError, AttributeError):
            try:
                major = int(str(ctx.info.android_version).split(".", 1)[0])
            except (TypeError, ValueError):
                major = 17
            modern_layout = major >= 10
        if modern_layout:
            features_dst = os.path.join(product, "etc", "device_features")
        else:
            features_dst = os.path.join(system, "etc", "device_features")
        fsops.mkdirp(features_dst)
        fsops.cp_r(
            os.path.join(features_src, "*"), features_dst, clobber=False
        )
        ctx.log("Copied MIUI device features")

    mi_ext = ctx.partition_dirs.get("mi_ext")
    if mi_ext:
        mi_product = os.path.join(mi_ext, "product")
        if os.path.isdir(mi_product):
            fsops.cp_r(os.path.join(mi_product, "*"), product)
        mi_system = os.path.join(mi_ext, "system")
        if os.path.isdir(mi_system):
            fsops.cp_r(os.path.join(mi_system, "*"), system)
        fsops.rmrf(os.path.join(mi_ext, "system", "*"))
        fsops.rmrf(os.path.join(mi_ext, "product", "*"))

        mi_build_prop = os.path.join(mi_ext, "etc", "build.prop")
        system_build_prop = os.path.join(system, "build.prop")
        if os.path.isfile(mi_build_prop):
            if os.path.isfile(system_build_prop):
                with open(system_build_prop, "rb") as f:
                    if f.read().endswith(b"\n") is False:
                        fsops.append_text(system_build_prop, "")
            fsops.append_file(mi_build_prop, system_build_prop)
            system_prop = ctx.reload_props("system", system_build_prop)
            if system_prop:
                ctx.info.build_incremental = (
                    system_prop.get_value("ro.mi.os.version.incremental")
                    or ctx.info.build_incremental
                )
        ctx.log("Merged mi_ext into system/product")

    if os.path.exists(os.path.join(product, "priv-app", "MiLauncherGlobal")):
        fsops.append_text(
            os.path.join(system, "build.prop"),
            "\nro.miui.product.home=com.mi.android.globallauncher",
        )


def _edit_hysteresis(out_dir: str) -> bool:
    hysteresis = os.path.join(
        out_dir,
        "smali",
        "com",
        "android",
        "server",
        "display",
        "HysteresisLevelsImpl.smali",
    )
    if not os.path.exists(hysteresis):
        return False
    with open(hysteresis) as f:
        content = f.read()
    updated = content.replace(
        "iget v1, v1, Lcom/android/server/display/"
        "DisplayDeviceConfig$HighBrightnessModeData;->minimumLux:F",
        "const/high16 v1, 0x3f800000    # 1.0f",
    )
    if updated == content:
        return False
    with open(hysteresis, "w") as f:
        f.write(updated)
    return True


def patch_frameworks(ctx: PatchContext) -> None:
    if ctx.rom_type not in ("miui", "hyperos"):
        return

    system_ext = ctx.partition_dirs.get("system_ext")
    if ctx.is_android_version(14) and system_ext:
        miui_services = os.path.join(
            system_ext, "framework", "miui-services.jar"
        )
        if os.path.isfile(miui_services):
            edit_framework(miui_services, _edit_hysteresis)

    if not ctx.is_android_version(17):
        return
    framework_dir = os.path.join(ctx.system_root(), "framework")
    services_jar = os.path.join(framework_dir, "services.jar")
    if not os.path.isfile(services_jar):
        return

    def edit_services(out_dir: str) -> bool:
        changed = oplus._patch_signature_permission_allowlist(out_dir)
        return oplus._patch_shared_uid_allowlist(out_dir) or changed

    if edit_framework(services_jar, edit_services, no_debug_info=True):
        oplus._remove_stale_profiles(services_jar)
        fsops.rmrf(os.path.join(framework_dir, "oat", "arm64", "services.*"))
        fsops.rmrf(os.path.join(framework_dir, "services.jar.fsv_meta"))


def _copy_hyperos_assets(assets_dir: str, system_ext: str, log) -> None:
    source_root = os.path.join(assets_dir, "system_ext")
    if not os.path.isdir(source_root):
        return
    copied = 0
    for dirpath, dirnames, filenames in os.walk(source_root):
        rel_dir = os.path.relpath(dirpath, source_root)
        target_dir = os.path.normpath(os.path.join(system_ext, rel_dir))
        os.makedirs(target_dir, exist_ok=True)
        os.chmod(target_dir, 0o755)
        for dirname in dirnames:
            os.makedirs(os.path.join(target_dir, dirname), exist_ok=True)
            os.chmod(os.path.join(target_dir, dirname), 0o755)
        for filename in filenames:
            source = os.path.join(dirpath, filename)
            target = os.path.join(target_dir, filename)
            fsops.copy_file(source, target)
            os.chmod(target, 0o644)
            copied += 1
    if copied:
        log(f"Installed HyperOS system_ext assets ({copied} files)")


def _drop_prop_key(path: str, key: str) -> None:
    fsops.drop_lines(path, r"^" + re.escape(key) + r"=")


def _set_props_dedup(prop_path: str, lines: list[str]) -> int:
    existing: list[str] = []
    if os.path.isfile(prop_path):
        with open(prop_path, errors="surrogateescape") as f:
            existing = f.read().splitlines()
    positions = {}
    for index, line in enumerate(existing):
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            positions[stripped.split("=", 1)[0].strip()] = index

    added = 0
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in positions:
            existing[positions[key]] = stripped
        else:
            positions[key] = len(existing)
            existing.append(stripped)
        added += 1
    os.makedirs(os.path.dirname(prop_path), exist_ok=True)
    with open(prop_path, "w", errors="surrogateescape") as f:
        f.write("\n".join(existing).rstrip("\n") + "\n")
    return added


def _clean_hyperos_conflicts(ctx: PatchContext) -> None:
    system = ctx.system_root()
    keys = (
        "miui.reverse.charge",
        "ro.cust.test",
        "persist.sar.mode",
        "vendor.vibrator",
        "vendor.camera",
    )
    context_files = [
        os.path.join(system, "etc", "selinux", "plat_property_contexts")
    ]
    for partition in ("system_ext", "product"):
        part_dir = ctx.partition_dirs.get(partition)
        if part_dir:
            context_files.append(
                os.path.join(
                    part_dir, "etc", "selinux", f"{partition}_property_contexts"
                )
            )
    for path in context_files:
        for key in keys:
            fsops.drop_lines(path, re.escape(key))

    for partition in ("system_ext", "product"):
        part_dir = ctx.partition_dirs.get(partition)
        if not part_dir:
            continue
        for cil in (
            f"{partition}_sepolicy.cil",
            f"{partition}_sepolicy_debug.cil",
        ):
            path = os.path.join(part_dir, "etc", "selinux", cil)
            if os.path.isfile(path):
                fsops.drop_lines(path, "genfscon")

    for key in (
        "persist.sys.force_sw_gles",
        "dalvik.vm.heapsize",
        "ro.sf.lcd_density",
    ):
        _drop_prop_key(os.path.join(system, "build.prop"), key)
    product = ctx.partition_dirs.get("product")
    if product:
        _drop_prop_key(
            os.path.join(product, "etc", "build.prop"),
            "traced.relay_producer_port",
        )
    system_ext = ctx.partition_dirs.get("system_ext")
    if system_ext:
        _drop_prop_key(
            os.path.join(system_ext, "etc", "build.prop"),
            "ro.audio.ihaladaptervendorextension_enabled",
        )


def _apply_hyperos_device_props(ctx: PatchContext) -> None:
    lines = [
        "ro.product.marketname=Galaxy A52s 5G",
        "ro.product.model=SM-A528B",
        "ro.surface_flinger.enable_frame_rate_override=false",
        "ro.surface_flinger.use_content_detection_for_refresh_rate=false",
        "ro.surface_flinger.use_adpf_cpu_hint=true",
        "vendor.fingerprint.aidl.support=1",
        "persist.sys.block.fingerprint=false",
        "persist.vendor.fingerprint.sensor_type=optical",
        "persist.vendor.fingerprint.optical.iconlocation=263",
        "persist.vendor.fingerprint.optical.iconsize=238",
        "ro.vendor.fingerprint.sensor_location=540|2137|119",
    ]
    count = _set_props_dedup(os.path.join(ctx.system_root(), "build.prop"), lines)
    ctx.log(f"Applied {count} HyperOS a52sxq device properties")


def _cil_declarations(path: str) -> set[str]:
    declared: set[str] = set()
    try:
        with open(path, errors="surrogateescape") as f:
            text = f.read()
    except OSError:
        return declared
    for match in re.finditer(
        r"^\((type|typeattribute|typeattributeset)\s+([^\s()]+)",
        text,
        re.M,
    ):
        declared.add(match.group(2))
    return declared


def _combined_cil_types(ctx: PatchContext, stock_root: str | None) -> set[str]:
    declared = {"a52sxq_init"}
    candidates = []
    system = ctx.system_root()
    candidates.append(os.path.join(system, "etc", "selinux", "plat_sepolicy.cil"))
    for partition in ("system_ext", "product"):
        part_dir = ctx.partition_dirs.get(partition)
        if part_dir:
            candidates.append(
                os.path.join(part_dir, "etc", "selinux", f"{partition}_sepolicy.cil")
            )
    if stock_root:
        for subdir in ("vendor_selinux", "odm_selinux"):
            root = os.path.join(stock_root, subdir)
            if os.path.isdir(root):
                for name in sorted(os.listdir(root)):
                    if name.endswith(".cil"):
                        candidates.append(os.path.join(root, name))
    for path in candidates:
        declared.update(_cil_declarations(path))
    return declared


def _filtered_a52sxq_cil(ctx: PatchContext, stock_root: str | None) -> str:
    declared = _combined_cil_types(ctx, stock_root)
    prefix_lines = []
    allow_lines = []
    for line in oplus._A52SXQ_ENFORCING_CIL.splitlines():
        if line.startswith(("(type a52sxq_init)", "(roletype object_r a52sxq_init)")):
            prefix_lines.append(line)
        elif line.startswith("(typeattributeset domain (a52sxq_init))"):
            prefix_lines.append(line)
        elif line.startswith("(typepermissive a52sxq_init)"):
            prefix_lines.append(line)
        elif line.startswith("(allow "):
            allow_lines.append(line)

    avcs_path = os.path.join(
        REPO_ROOT, "device", "a52sxq", "sepolicy", "a52sxq_boot_avcs.cil"
    )
    if os.path.isfile(avcs_path):
        with open(avcs_path, errors="surrogateescape") as f:
            for line in f.read().splitlines():
                if line.startswith("(allow "):
                    allow_lines.append(line)

    seen = set()
    emitted = []
    for line in allow_lines:
        match = re.match(r"\(allow\s+([^\s()]+)\s+([^\s()]+)\s+\(", line)
        if not match or line in seen:
            continue
        if match.group(1) in declared and match.group(2) in declared:
            seen.add(line)
            emitted.append(line)
    return "\n".join(
        [
            "; a52sxq enforcing sepolicy: init helper domain + filtered hardware rules",
            *prefix_lines,
            *emitted,
            "",
        ]
    )


def patch_selinux_enforcing(
    ctx: PatchContext, stock_root: str | None = None
) -> None:
    if stock_root is None:
        stock_root = os.path.join(REPO_ROOT, "a52sxq_stock")
    system = ctx.system_root()
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return

    mac_path = os.path.join(system, "etc", "selinux", "plat_mac_permissions.xml")
    signer_certs = []
    for seinfo, staged, stock in (
        (
            "nfc",
            os.path.join(system, "priv-app", "NfcNci", "NfcNci.apk"),
            os.path.join(stock_root, "nfc", "priv-app", "NfcNci", "NfcNci.apk"),
        ),
        (
            "platform",
            os.path.join(system_ext, "priv-app", "ImsStack", "ImsStack.apk"),
            os.path.join(
                stock_root, "ims", "system_ext", "priv-app", "ImsStack", "ImsStack.apk"
            ),
        ),
        (
            "platform",
            os.path.join(system_ext, "priv-app", "ParanoidSense", "ParanoidSense.apk"),
            os.path.join(stock_root, "face", "ParanoidSense.apk"),
        ),
    ):
        signer_certs.append((seinfo, staged if os.path.isfile(staged) else stock))
    if os.path.isfile(mac_path):
        with open(mac_path, errors="surrogateescape") as f:
            mac = f.read()
        changed = False
        for seinfo, apk in signer_certs:
            if not os.path.isfile(apk):
                continue
            cert_hex = oplus._extract_apk_v2_cert_hex(apk)
            if not cert_hex or cert_hex in mac:
                continue
            block = (
                f'<signer signature="{cert_hex}">'
                f'<seinfo value="{seinfo}"/></signer>'
            )
            if "</policy>" in mac:
                mac = mac.replace("</policy>", block + "</policy>")
                changed = True
                ctx.log(
                    f"mac_permissions: added {seinfo} signer for {os.path.basename(apk)}"
                )
        if changed:
            with open(mac_path, "w", errors="surrogateescape") as f:
                f.write(mac)

    file_contexts = os.path.join(system, "etc", "selinux", "plat_file_contexts")
    if os.path.isfile(file_contexts):
        with open(file_contexts, errors="surrogateescape") as f:
            text = f.read()
        if "u:object_r:ion_device:s0" not in text:
            if not text.endswith("\n"):
                text += "\n"
            text += (
                "# a52sxq: device nodes this policy does not label\n"
                "/dev/ion u:object_r:ion_device:s0\n"
                "/dev/kmsg_debug u:object_r:kmsg_debug_device:s0\n"
            )
            with open(file_contexts, "w", errors="surrogateescape") as f:
                f.write(text)
            ctx.log("plat_file_contexts: labelled /dev/ion and /dev/kmsg_debug")

    cil_block = _filtered_a52sxq_cil(ctx, stock_root)
    marker = cil_block.splitlines()[0]
    for name in ("system_ext_sepolicy.cil", "system_ext_sepolicy_debug.cil"):
        path = os.path.join(system_ext, "etc", "selinux", name)
        if not os.path.isfile(path):
            continue
        with open(path, errors="surrogateescape") as f:
            text = f.read()
        if marker in text:
            text = text[: text.index(marker)].rstrip("\n") + "\n"
        if not text.endswith("\n"):
            text += "\n"
        text += "\n" + cil_block
        with open(path, "w", errors="surrogateescape") as f:
            f.write(text)
        ctx.log(f"{name}: wrote filtered a52sxq enforcing rules")


def apply_hyperos_a52sxq_patches(
    ctx: PatchContext,
    *,
    assets_dir: str | None = None,
    stock_root: str | None = None,
    permissive: bool = False,
) -> None:
    assets_dir = assets_dir or HYPEROS_ASSETS_DIR
    system_ext = ctx.partition_dirs.get("system_ext")
    if system_ext:
        _copy_hyperos_assets(assets_dir, system_ext, ctx.log)
    _clean_hyperos_conflicts(ctx)
    _apply_hyperos_device_props(ctx)
    if not permissive:
        patch_selinux_enforcing(ctx, stock_root=stock_root)
