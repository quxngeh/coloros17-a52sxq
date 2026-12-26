"""Xiaomi HyperOS/MIUI vendor support for the direct a52sxq port."""

import glob
import os
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile

from port.core import fsops
from port.core.context import PatchContext
from port.core.framework import edit_framework
from port import hardware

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
        if os.path.isdir(mi_product) and not os.path.islink(mi_product):
            fsops.cp_r(os.path.join(mi_product, "*"), product)
            fsops.rmrf(mi_product)
            os.symlink("/product", mi_product)
        mi_system = os.path.join(mi_ext, "system")
        if os.path.isdir(mi_system) and not os.path.islink(mi_system):
            fsops.cp_r(os.path.join(mi_system, "*"), system)
            fsops.rmrf(mi_system)
            os.symlink("/system", mi_system)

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

    split_permissions = os.path.join(
        product, "etc", "permissions", "split-permissions-google.xml"
    )
    if os.path.isfile(split_permissions):
        os.remove(split_permissions)
        ctx.log("Removed split-permissions-google.xml")

    _patch_lyra_sdk_multiarch(ctx)
    _ensure_device_features_xml(ctx)
    _rewrite_merged_system_ext_file_contexts(ctx)

    if os.path.exists(os.path.join(product, "priv-app", "MiLauncherGlobal")):
        fsops.append_text(
            os.path.join(system, "build.prop"),
            "\nro.miui.product.home=com.mi.android.globallauncher",
        )


def _rewrite_merged_system_ext_file_contexts(ctx: PatchContext) -> None:
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    path = os.path.join(
        system_ext, "etc", "selinux", "system_ext_file_contexts"
    )
    if not os.path.isfile(path) or os.path.islink(path):
        return
    with open(path, encoding="utf-8", errors="surrogateescape") as stream:
        lines = stream.readlines()
    rewritten = []
    count = 0
    for line in lines:
        if line.startswith("/system_ext/"):
            line = "/(system_ext|system/system_ext)/" + line[len("/system_ext/") :]
            count += 1
        rewritten.append(line)
    if count:
        with open(path, "w", encoding="utf-8", errors="surrogateescape") as stream:
            stream.writelines(rewritten)
        ctx.log(f"Rewrote {count} merged system_ext file contexts")


def _ensure_device_features_xml(ctx: PatchContext) -> None:
    product = ctx.partition_dirs.get("product")
    if not product:
        return
    features_dir = os.path.join(product, "etc", "device_features")
    target = os.path.join(features_dir, "a52sxq.xml")
    if not os.path.isdir(features_dir) or os.path.exists(target):
        return
    donors = sorted(
        path
        for path in glob.glob(os.path.join(features_dir, "*.xml"))
        if os.path.isfile(path) and os.path.basename(path) != "a52sxq.xml"
    )
    if not donors:
        return
    source = donors[0]
    with open(source, "rb") as stream:
        data = stream.read()
    data = data.replace(
        b'<integer name="defaultFps">60</integer>',
        b'<integer name="defaultFps">120</integer>',
        1,
    )
    # Makes Settings request a hardware auth token after the PIN check and pass
    # it to FaceManager. Without it ParanoidSense rejects enrolment.
    data = data.replace(
        b'<bool name="support_tee_face_unlock">false</bool>',
        b'<bool name="support_tee_face_unlock">true</bool>',
        1,
    )
    with open(target, "wb") as stream:
        stream.write(data)
    os.chmod(target, 0o644)
    ctx.log(
        f"Created device_features/a52sxq.xml from {os.path.basename(source)}"
    )


def _find_sdk_tool(name: str) -> str:
    path = shutil.which(name)
    if path:
        return path
    roots = []
    for env in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(env)
        if value:
            roots.append(os.path.join(value, "build-tools"))
    roots.extend(
        [
            os.path.expanduser("~/Library/Android/sdk/build-tools"),
            os.path.expanduser("~/Android/Sdk/build-tools"),
        ]
    )
    candidates = []
    for root in roots:
        candidates.extend(
            path
            for path in glob.glob(os.path.join(root, "*", name))
            if os.path.isfile(path) and os.access(path, os.X_OK)
        )
    if candidates:
        return sorted(candidates, reverse=True)[0]
    raise RuntimeError(f"{name} not found in PATH or Android SDK build-tools")


def _valid_arm32_elf(path: str) -> bool:
    try:
        with open(path, "rb") as stream:
            header = stream.read(20)
    except OSError:
        return False
    return (
        len(header) == 20
        and header[:4] == b"\x7fELF"
        and header[4] == 1
        and header[5] == 1
        and struct.unpack_from("<H", header, 18)[0] == 40
    )


def _select_arm32_stub(system_lib: str) -> str | None:
    candidates = []
    try:
        entries = list(os.scandir(system_lib))
    except OSError:
        return None
    for entry in entries:
        if (
            entry.name.endswith(".so")
            and entry.is_file(follow_symlinks=False)
            and not entry.is_symlink()
            and _valid_arm32_elf(entry.path)
        ):
            candidates.append((entry.stat(follow_symlinks=False).st_size, entry.path))
    return min(candidates)[1] if candidates else None


def _write_lyra_multiarch_apk(
    source_apk: str, output_apk: str, stub_lib: str
) -> None:
    arm64_lib = "lib/arm64-v8a/libmicontinuity_sdk.so"
    armv7_lib = "lib/armeabi-v7a/libmicontinuity_sdk.so"
    with zipfile.ZipFile(source_apk) as zin, zipfile.ZipFile(output_apk, "w") as zout:
        arm64_info = zin.getinfo(arm64_lib)
        for info in zin.infolist():
            if info.filename.startswith("META-INF/"):
                continue
            replacement = zipfile.ZipInfo(info.filename, info.date_time)
            replacement.compress_type = (
                zipfile.ZIP_STORED
                if info.filename.endswith((".so", ".arsc"))
                else info.compress_type
            )
            replacement.comment = info.comment
            replacement.extra = info.extra
            replacement.internal_attr = info.internal_attr
            replacement.external_attr = info.external_attr
            replacement.create_system = info.create_system
            zout.writestr(replacement, zin.read(info))
        replacement = zipfile.ZipInfo(armv7_lib, arm64_info.date_time)
        replacement.compress_type = zipfile.ZIP_STORED
        replacement.external_attr = arm64_info.external_attr
        replacement.create_system = arm64_info.create_system
        with open(stub_lib, "rb") as stream:
            zout.writestr(replacement, stream.read())


def _run_build_tool(command: list[str]) -> None:
    subprocess.run(
        command,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def _sign_apk_with_ephemeral_key(apk: str, work_dir: str) -> None:
    keytool = shutil.which("keytool")
    if not keytool:
        raise RuntimeError("keytool not found in PATH")
    apksigner = _find_sdk_tool("apksigner")
    keystore = os.path.join(work_dir, "lyra-sdk.p12")
    password = "android"
    _run_build_tool(
        [
            keytool,
            "-genkeypair",
            "-alias",
            "lyra-sdk",
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-validity",
            "3650",
            "-storetype",
            "PKCS12",
            "-keystore",
            keystore,
            "-storepass",
            password,
            "-keypass",
            password,
            "-dname",
            "CN=Android",
        ]
    )
    _run_build_tool(
        [
            apksigner,
            "sign",
            "--ks",
            keystore,
            "--ks-pass",
            f"pass:{password}",
            "--key-pass",
            f"pass:{password}",
            apk,
        ]
    )


def _patch_lyra_sdk_multiarch(ctx: PatchContext) -> None:
    product = ctx.partition_dirs.get("product")
    if not product:
        return
    apk = os.path.join(product, "app", "LyraSdkSpp", "LyraSdkSpp.apk")
    if not os.path.isfile(apk) or os.path.islink(apk):
        return
    arm64_lib = "lib/arm64-v8a/libmicontinuity_sdk.so"
    armv7_lib = "lib/armeabi-v7a/libmicontinuity_sdk.so"
    try:
        with zipfile.ZipFile(apk) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        ctx.log("WARNING: LyraSdkSpp.apk is not a valid zip; left unchanged")
        return
    if arm64_lib not in names or armv7_lib in names:
        return

    system_lib = os.path.join(ctx.system_root(), "lib")
    stub = _select_arm32_stub(system_lib)
    if stub is None:
        ctx.log("WARNING: no 32-bit ARM shared library stub found for LyraSdkSpp")
        return

    zipalign = _find_sdk_tool("zipalign")
    with tempfile.TemporaryDirectory(prefix="lyra-sdk-") as work_dir:
        unsigned = os.path.join(work_dir, "unsigned.apk")
        aligned = os.path.join(work_dir, "aligned.apk")
        _write_lyra_multiarch_apk(apk, unsigned, stub)
        _run_build_tool([zipalign, "-f", "-p", "4", unsigned, aligned])
        _sign_apk_with_ephemeral_key(aligned, work_dir)
        os.replace(aligned, apk)
    os.chmod(apk, 0o644)

    oat = os.path.join(product, "app", "LyraSdkSpp", "oat")
    if os.path.exists(oat):
        fsops.rmrf(oat)
    ctx.log(
        "Patched LyraSdkSpp multiarch support using "
        f"{os.path.basename(stub)} as armv7 stub"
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


def _edit_hyperos_miui_services(out_dir: str) -> bool:
    """Stubs Xiaomi thermal_message sysfs reads that throw FileNotFoundException
    thousands of times on Samsung 5.4 kernels (no /sys/class/thermal/thermal_message)."""
    changed = False
    thermal = hardware._find_smali(
        out_dir,
        os.path.join(
            "com",
            "miui",
            "server",
            "mirim",
            "scenario",
            "customscenario",
            "resourceredline",
            "ThermalResourceMonitor.smali",
        ),
    )
    if thermal:
        with open(thermal, "r") as f:
            text = f.read()
        pattern = re.compile(
            r"(\.method private readTemperature\(\)I\n)(.*?)(^\.end method)",
            re.M | re.S,
        )
        new_text, count = pattern.subn(
            r"\1    .locals 1\n    const/16 v0, 0x7530\n    return v0\n\3",
            text,
            count=1,
        )
        if count:
            with open(thermal, "w") as f:
                f.write(new_text)
            changed = True

    art = hardware._find_smali(
        out_dir,
        os.path.join(
            "com", "android", "server", "art", "policy", "dexopt", "ArtDexoptUtils.smali"
        ),
    )
    if art:
        with open(art, "r") as f:
            text = f.read()
        pattern = re.compile(
            r"(\.method public static getCurrentTemperature\(\)D\n)(.*?)(^\.end method)",
            re.M | re.S,
        )
        new_text, count = pattern.subn(
            r"\1    .locals 2\n    const-wide/16 v0, 0x0\n    return-wide v0\n\3",
            text,
            count=1,
        )
        if count:
            with open(art, "w") as f:
                f.write(new_text)
            changed = True
    return changed


def _edit_hyperos_qti_ims_ext(out_dir: str) -> bool:
    """Stops QtiImsExtConnector from retrying bindService every 500ms after
    org.codeaurora.ims is debloated in favor of com.android.imsstack."""
    conn = hardware._find_smali(
        out_dir,
        os.path.join("org", "codeaurora", "ims", "QtiImsExtConnector.smali"),
    )
    if not conn:
        return False
    with open(conn, "r") as f:
        text = f.read()
    # .line directives are absent when decoded with --no-debug-info.
    new_text, count = re.subn(
        r"(    if-nez v1, :cond_\w+\n)(?:\s*\.line \d+)?\s*"
        r"iget-object v1, p0, Lorg/codeaurora/ims/QtiImsExtConnector;->mConnectionRetryHandler:Landroid/os/Handler;\s*"
        r"const-wide/16 v4, 0x1f4\s*"
        r"invoke-virtual \{v1, v3, v4, v5\}, Landroid/os/Handler;->sendEmptyMessageDelayed\(IJ\)Z\n",
        r"\1    return-void\n",
        text,
        count=1,
    )
    if not count:
        return False
    with open(conn, "w") as f:
        f.write(new_text)
    return True


def _edit_hyperos_fiveg_nsa(out_dir: str) -> bool:
    """Lets Qualcomm devices (a52sxq) fall through to ServiceState.getNrState()
    in MiuiMobileIconInteractorImpl$fiveGConnected$3 so NSA 5G displays 5G
    instead of 4G+ when QTI ExtTelephonyManager returns mNrIconType=-1."""
    target_path = hardware._find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "systemui",
            "statusbar",
            "pipeline",
            "mobile",
            "domain",
            "interactor",
            "MiuiMobileIconInteractorImpl$fiveGConnected$3.smali",
        ),
    )
    if not target_path:
        return False
    with open(target_path, "r") as f:
        text = f.read()
    gate_re = re.compile(
        r"    sget-boolean v9, Lcom/miui/utils/configs/MiuiConfigs;->IS_MEDIATEK:Z\n+"
        r"    if-nez v9, :cond_c\n+"
        r"    sget-boolean v9, Lcom/miui/utils/configs/MiuiConfigs;->IS_XRING:Z\n+"
        r"    if-nez v9, :cond_c\n+"
        r"    goto :goto_7\n+",
        re.M,
    )
    new_text, count = gate_re.subn("", text, count=1)
    if not count:
        return False
    with open(target_path, "w") as f:
        f.write(new_text)
    return True


_HYPEROS_FP_EXT_SMALI = """.class public Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;
.super Ljava/lang/Object;
.source "FingerprintServiceProviderExtImpl.java"

.field private final mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

.method public constructor <init>(Lcom/android/server/biometrics/sensors/BiometricScheduler;)V
    .locals 0

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    return-void
.end method

.method public static ensureHyperOsRegistered(Landroid/content/Context;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V
    .locals 1

    if-eqz p0, :cond_done

    if-eqz p1, :cond_done

    if-eqz p2, :cond_done

    new-instance v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    invoke-direct {v0, p2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;-><init>(Lcom/android/server/biometrics/sensors/BiometricScheduler;)V

    invoke-static {v0, p0, p1, p2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->ensureRegistered(Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;Landroid/content/Context;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V

    :cond_done
    return-void
.end method

.method public dispatchTouchDown()V
    .locals 1

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->getCurrentClient()Lcom/android/server/biometrics/sensors/BaseClientMonitor;

    move-result-object v0

    if-eqz v0, :cond_done

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->onHalPointerDown(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V

    :cond_done
    return-void
.end method

.method public dispatchTouchUp()V
    .locals 1

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->getCurrentClient()Lcom/android/server/biometrics/sensors/BaseClientMonitor;

    move-result-object v0

    if-eqz v0, :cond_done

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->onHalPointerUp(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V

    :cond_done
    return-void
.end method
"""


def _inject_hyperos_fod_cleanup(aidl_dir: str) -> bool:
    """Drops the FOD illumination when a fingerprint client ends. Without this
    the white spot stays on screen until the next touch."""
    call = (
        "    invoke-static {}, Lcom/android/server/biometrics/sensors/"
        "fingerprint/aidl/A52sxqUdfpsHelper;->forceCleanup()V\n"
    )
    hooks = {
        "FingerprintEnrollClient.smali": [
            ("stopHalOperation()V", call),
            ("onError(II)V", call),
            # p2 is the number of captures still needed.
            (
                "onEnrollResult(Landroid/hardware/biometrics/BiometricAuthenticator$Identifier;I)V",
                "    if-nez p2, :cond_a52_fod\n\n" + call + "\n    :cond_a52_fod\n",
            ),
        ],
        "FingerprintAuthenticationClient.smali": [
            ("stopHalOperation()V", call),
            ("onError(II)V", call),
            # p2 is true on a match.
            (
                "onAuthenticated(Landroid/hardware/biometrics/BiometricAuthenticator$Identifier;ZLjava/util/ArrayList;)V",
                "    if-eqz p2, :cond_a52_fod\n\n" + call + "\n    :cond_a52_fod\n",
            ),
        ],
    }
    changed = False
    for filename, methods in hooks.items():
        path = os.path.join(aidl_dir, filename)
        if not os.path.isfile(path):
            continue
        with open(path, "r") as f:
            text = f.read()
        if "A52sxqUdfpsHelper;->forceCleanup()V" in text:
            continue
        for signature, code in methods:
            text, count = re.subn(
                r"(^\.method [^\n]*" + re.escape(signature) + r"\n\s*\.(?:locals|registers) \d+\n)",
                lambda m: m.group(1) + "\n" + code,
                text,
                count=1,
                flags=re.M,
            )
            changed = changed or bool(count)
        with open(path, "w") as f:
            f.write(text)
    return changed


def _shade_spot_corners(helper: str) -> str:
    """The kernel's FOD dim layer skips the whole 238px spot plane, so the
    transparent corners around the circle glow at HBM brightness. Paint them
    with the same dimming instead."""
    cls = "Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;"
    clear = (
        "    invoke-virtual {v0, v4, v3}, Landroid/graphics/Canvas;"
        "->drawColor(ILandroid/graphics/PorterDuff$Mode;)V\n"
    )
    if clear not in helper:
        raise RuntimeError("UDFPS spot clear call not found")
    helper = helper.replace(
        clear,
        clear + f"\n    invoke-static {{v0}}, {cls}->shadeSpotCorners(Landroid/graphics/Canvas;)V\n",
        1,
    )
    return helper + f"""
.method private static shadeSpotCorners(Landroid/graphics/Canvas;)V
    .locals 2

    invoke-static {{}}, {cls}->computeDimAlpha()F

    move-result v0

    const/high16 v1, 0x437f0000    # 255.0f

    mul-float/2addr v0, v1

    float-to-int v0, v0

    shl-int/lit8 v0, v0, 0x18

    invoke-virtual {{p0, v0}}, Landroid/graphics/Canvas;->drawColor(I)V

    return-void
.end method
"""


def _patch_hyperos_udfps_bridge(out_dir: str) -> bool:
    """Install A52sxqUdfpsHelper + A52sxqFodWake into HyperOS FingerprintProvider."""
    provider = hardware._find_smali(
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
    if not provider:
        return False

    aidl_dir = os.path.dirname(provider)
    entries = [
        ("FingerprintServiceProviderExtImpl.smali", _HYPEROS_FP_EXT_SMALI),
        (
            "A52sxqUdfpsHelper.smali",
            _shade_spot_corners(hardware._A52SXQ_UDFPS_HELPER_SMALI),
        ),
        ("A52sxqUdfpsHelper$1.smali", hardware._A52SXQ_UDFPS_HELPER_RUNNABLE_SMALI),
    ]
    fod_dir = os.path.join(REPO_ROOT, "modules", "fod_wake", "smali")
    wake_main = os.path.join(fod_dir, "A52sxqFodWake.smali")
    if not os.path.isfile(wake_main):
        raise FileNotFoundError(wake_main)
    for wake_path in sorted(glob.glob(os.path.join(fod_dir, "A52sxqFodWake*.smali"))):
        with open(wake_path, "r") as f:
            entries.append((os.path.basename(wake_path), f.read()))

    changed = False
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
    changed = _inject_hyperos_fod_cleanup(aidl_dir) or changed

    with open(provider, "r") as f:
        text = f.read()
    hook_call = (
        "    invoke-virtual {v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/Sensor;->getScheduler()Lcom/android/server/biometrics/sensors/BiometricScheduler;\n\n"
        "    move-result-object p1\n\n"
        "    invoke-static {v3, v4, p1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->ensureHyperOsRegistered(Landroid/content/Context;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V\n"
    )
    if "FingerprintServiceProviderExtImpl;->ensureHyperOsRegistered" not in text:
        anchor = "    invoke-virtual {v1, p2, p1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/Sensor;->init(Lcom/android/server/biometrics/sensors/fingerprint/GestureAvailabilityDispatcher;Lcom/android/server/biometrics/sensors/LockoutResetDispatcher;)V\n"
        if anchor not in text:
            return changed
        text = text.replace(anchor, anchor + "\n" + hook_call, 1)
        with open(provider, "w") as f:
            f.write(text)
        changed = True
    return changed


def _carrier_default(put: str, key: str, value: str) -> str:
    return (
        "    sget-object v0, Landroid/telephony/CarrierConfigManager;->sDefaults:Landroid/os/PersistableBundle;\n\n"
        f'    const-string v1, "{key}"\n\n'
        f"    {value}\n\n"
        f"    invoke-virtual {{v0, v1, v2}}, Landroid/os/PersistableBundle;->{put}\n\n"
    )


def _hyperos_carrier_defaults() -> str:
    """USSD over IMS, plus ImsStack's "don't wait for a dedicated bearer"
    keys: Samsung's radio never reports voice QoS to it, so calls otherwise end
    with CODE_LOCAL_CALL_RESOURCE_RESERVATION_FAILED. Same values as ColorOS."""
    boolean = "putBoolean(Ljava/lang/String;Z)V"
    integer = "putInt(Ljava/lang/String;I)V"
    out = _carrier_default(integer, "carrier_ussd_method_int", "const/4 v2, 0x1")
    for key, value in (
        ("voice_on_default_bearer_supported_bool", 1),
        ("release_call_on_qos_lost_during_setup_bool", 0),
        ("wait_qos_for_incoming_invite_without_precondition_bool", 0),
        ("wait_qos_when_local_precondition_not_supported_bool", 0),
    ):
        out += _carrier_default(boolean, f"imsvoice.{key}", f"const/4 v2, 0x{value}")
    for key in ("dedicated_bearer_wait_timer_millis_int", "policy_on_audio_qos_deactivation_int"):
        out += _carrier_default(integer, f"imsvoice.{key}", "const/4 v2, 0x0")
    # LTE, LTE-CA(14), IWLAN and NR: the RAT list the ColorOS config uses.
    out += _carrier_default(
        "putIntArray(Ljava/lang/String;[I)V",
        "imsvoice.rat_condition_for_not_waiting_dedicated_bearer_before_established_int_array",
        "const/4 v2, 0x4\n\n    new-array v2, v2, [I\n\n    fill-array-data v2, :a52_rats",
    )
    return out


def _edit_hyperos_carrier_config(out_dir: str) -> bool:
    """Set a52sxq ImsStack defaults at the end of
    CarrierConfigManager.<clinit> in framework.jar, after it merges ImsVoice's."""
    ccm = hardware._find_smali(
        out_dir,
        os.path.join("android", "telephony", "CarrierConfigManager.smali"),
    )
    if not ccm:
        return False

    with open(ccm, "r") as f:
        text = f.read()
    if ":a52_rats" in text:
        return False
    # apktool may emit hidden-API flags, e.g. "constructor blacklist <clinit>".
    clinit = re.search(
        r"^\.method static constructor [\w\- ]*<clinit>\(\)V$", text, re.M
    )
    if not clinit:
        return False
    end = text.find("    return-void\n", clinit.start())
    method_end = text.find(".end method", clinit.start())
    if end == -1 or end > method_end:
        return False
    table = (
        "\n    :a52_rats\n    .array-data 4\n"
        "        0xd\n        0xe\n        0x12\n        0x14\n"
        "    .end array-data\n"
    )
    text = (
        text[:end]
        + _hyperos_carrier_defaults()
        + text[end:method_end]
        + table
        + text[method_end:]
    )
    with open(ccm, "w") as f:
        f.write(text)
    return True


def patch_frameworks(ctx: PatchContext) -> None:
    if ctx.rom_type not in ("miui", "hyperos", "magicos", "harmonyos", "emui"):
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
    _patch_zygote_system_ext_allowlist(ctx)

    framework_dir = os.path.join(ctx.system_root(), "framework")
    framework_jar = os.path.join(framework_dir, "framework.jar")
    if os.path.isfile(framework_jar) and edit_framework(
        framework_jar, _edit_hyperos_carrier_config, no_debug_info=True
    ):
        ctx.log("Patched CarrierConfigManager defaults for USSD-over-IMS and VoLTE QoS")
        fsops.rmrf(os.path.join(framework_dir, "oat", "arm64", "framework.*"))
        fsops.rmrf(os.path.join(framework_dir, "framework.jar.fsv_meta"))

    services_jar = os.path.join(framework_dir, "services.jar")
    if os.path.isfile(services_jar):

        def edit_services(out_dir: str) -> bool:
            changed = hardware._patch_signature_permission_allowlist(out_dir)
            changed = hardware._patch_shared_uid_allowlist(out_dir) or changed
            changed = (
                hardware._patch_a52sxq_face_sense(out_dir, stock_smali=True) or changed
            )
            return _patch_hyperos_udfps_bridge(out_dir) or changed

        if edit_framework(services_jar, edit_services, no_debug_info=True):
            hardware._remove_stale_profiles(services_jar)
            fsops.rmrf(os.path.join(framework_dir, "oat", "arm64", "services.*"))
            fsops.rmrf(os.path.join(framework_dir, "services.jar.fsv_meta"))

    if system_ext:
        miui_services = os.path.join(
            system_ext, "framework", "miui-services.jar"
        )
        if os.path.isfile(miui_services) and edit_framework(
            miui_services, _edit_hyperos_miui_services, no_debug_info=True
        ):
            ctx.log("Stubbed ThermalResourceMonitor + ArtDexoptUtils thermal_message reads")
            fsops.rmrf(os.path.join(system_ext, "framework", "oat", "arm64", "miui-services.*"))
            fsops.rmrf(os.path.join(system_ext, "framework", "miui-services.jar.fsv_meta"))

        # Do not repack MiuiSystemUI.apk with edit_framework(): apktool strips
        # the platform APK signature (INSTALL_PARSE_FAILED_NO_CERTIFICATES),
        # preventing PackageManager from installing com.android.systemui.

    product = ctx.partition_dirs.get("product")
    if product:
        ims_ext = os.path.join(product, "framework", "ims-ext-common.jar")
        if os.path.isfile(ims_ext) and edit_framework(
            ims_ext, _edit_hyperos_qti_ims_ext, no_debug_info=True
        ):
            ctx.log("Disabled QtiImsExtConnector 500ms retry loop in ims-ext-common.jar")
            fsops.rmrf(os.path.join(product, "framework", "oat", "arm64", "ims-ext-common.*"))
            fsops.rmrf(os.path.join(product, "framework", "ims-ext-common.jar.fsv_meta"))


_ZYGOTE_OLD_SYSTEM_EXT_JAR = b"/system_ext/framework/\x00"
_ZYGOTE_MERGED_SYSTEM_EXT_JAR = b"/system/system_ext/\x00\x00\x00\x00"
_ZYGOTE_ARM64_LEN22 = 0x528002C3  # mov w3, #0x16
_ZYGOTE_ARM64_LEN19 = 0x52800263  # mov w3, #0x13
_ZYGOTE_ARM32_LEN22 = b"\x7a\x44\x16\x23"
_ZYGOTE_ARM32_LEN19 = b"\x7a\x44\x13\x23"


def _zygote_arm64_length_site(data: bytes, string_offset: int) -> int | None:
    matches = []
    for offset in range(0, len(data) - 11, 4):
        adrp, add, mov = struct.unpack_from("<III", data, offset)
        if (
            (adrp & 0x9F00001F) != 0x90000002
            or (add & 0xFFC003FF) != 0x91000042
            or mov != _ZYGOTE_ARM64_LEN22
        ):
            continue
        imm = ((adrp >> 5) & 0x7FFFF) << 2 | ((adrp >> 29) & 0x3)
        if imm & (1 << 20):
            imm -= 1 << 21
        page = (offset & ~0xFFF) + (imm << 12)
        if page + ((add >> 10) & 0xFFF) == string_offset:
            matches.append(offset)
    return matches[0] if len(matches) == 1 else None


def _decode_tbnz_w0_target(data: bytes, offset: int) -> int | None:
    if offset < 0 or offset + 4 > len(data):
        return None
    word = struct.unpack_from("<I", data, offset)[0]
    if (word & 0xFFF8001F) != 0x37000000:
        return None
    imm = (word >> 5) & 0x3FFF
    if imm & 0x2000:
        imm -= 0x4000
    return offset + imm * 4


def _encode_tbnz_w0(offset: int, target: int) -> int | None:
    delta = target - offset
    if delta % 4 or not -0x8000 <= delta < 0x8000:
        return None
    return 0x37000000 | (((delta // 4) & 0x3FFF) << 5)


def _zygote_arm64_apk_branch_site(
    data: bytes, immediate_offset: int
) -> tuple[int, int] | None:
    branch_offset = None
    branch_target = None
    for offset in range(immediate_offset + 12, immediate_offset + 41, 4):
        target = _decode_tbnz_w0_target(data, offset)
        if target is not None:
            branch_offset = offset
            branch_target = target
            break
    if branch_offset is None or branch_target is None:
        return None

    for offset in range(branch_target, branch_target + 64, 4):
        return_true = _decode_tbnz_w0_target(data, offset)
        if return_true is not None:
            return branch_offset, return_true
    return None


def _patch_libandroid_runtime_system_ext(path: str, *, arm64: bool, log) -> bool:
    with open(path, "rb") as stream:
        original = stream.read()
    rel = os.path.basename(os.path.dirname(path)) + "/" + os.path.basename(path)
    if original.count(_ZYGOTE_OLD_SYSTEM_EXT_JAR) != 1:
        log(f"WARNING: {rel} zygote allowlist string not unique; left unchanged")
        return False

    string_offset = original.find(_ZYGOTE_OLD_SYSTEM_EXT_JAR)
    if arm64:
        immediate_offset = _zygote_arm64_length_site(original, string_offset)
        if immediate_offset is None:
            log(
                f"WARNING: {rel} zygote allowlist arm64 immediate not unique; "
                "left unchanged"
            )
            return False
        branch_site = _zygote_arm64_apk_branch_site(original, immediate_offset)
        if branch_site is None:
            log(
                f"WARNING: {rel} zygote allowlist arm64 branch not found; "
                "left unchanged"
            )
            return False
    else:
        if original.count(_ZYGOTE_ARM32_LEN22) != 1:
            log(
                f"WARNING: {rel} zygote allowlist arm32 immediate not unique; "
                "left unchanged"
            )
            return False
        immediate_offset = original.find(_ZYGOTE_ARM32_LEN22)
        branch_offset = immediate_offset + 0x24
        if (
            original[branch_offset : branch_offset + 2] != b"\x00\x28"
            or original[branch_offset + 3] != 0xD1
        ):
            log(
                f"WARNING: {rel} zygote allowlist arm32 branch not found; "
                "left unchanged"
            )
            return False

    patched = bytearray(original)
    patched[string_offset : string_offset + len(_ZYGOTE_OLD_SYSTEM_EXT_JAR)] = (
        _ZYGOTE_MERGED_SYSTEM_EXT_JAR
    )
    if arm64:
        struct.pack_into("<I", patched, immediate_offset + 8, _ZYGOTE_ARM64_LEN19)
        branch_offset, return_true = branch_site
        encoded_branch = _encode_tbnz_w0(branch_offset, return_true)
        if encoded_branch is None:
            log(
                f"WARNING: {rel} zygote allowlist arm64 branch out of range; "
                "left unchanged"
            )
            return False
        struct.pack_into("<I", patched, branch_offset, encoded_branch)
    else:
        patched[immediate_offset : immediate_offset + 4] = _ZYGOTE_ARM32_LEN19
        patched[branch_offset + 3] = 0xE7
    with open(path, "wb") as stream:
        stream.write(patched)
    log(f"Patched {rel} zygote allowlist for merged system_ext")
    return True


def _patch_zygote_system_ext_allowlist(ctx: PatchContext) -> None:
    system = ctx.system_root()
    for relative, arm64 in (
        (os.path.join("lib64", "libandroid_runtime.so"), True),
        (os.path.join("lib", "libandroid_runtime.so"), False),
    ):
        path = os.path.join(system, relative)
        if os.path.isfile(path) and not os.path.islink(path):
            _patch_libandroid_runtime_system_ext(path, arm64=arm64, log=ctx.log)


def _copy_hyperos_assets(
    assets_dir: str,
    system_ext: str | None,
    log,
    product: str | None = None,
    permissive: bool = False,
) -> None:
    for partition, target_root in (
        ("system_ext", system_ext),
        ("product", product),
    ):
        if not target_root:
            continue
        source_root = os.path.join(assets_dir, partition)
        if not os.path.isdir(source_root):
            continue
        copied = 0
        for dirpath, dirnames, filenames in os.walk(source_root):
            rel_dir = os.path.relpath(dirpath, source_root)
            target_dir = os.path.normpath(os.path.join(target_root, rel_dir))
            os.makedirs(target_dir, exist_ok=True)
            os.chmod(target_dir, 0o755)
            for dirname in dirnames:
                os.makedirs(os.path.join(target_dir, dirname), exist_ok=True)
                os.chmod(os.path.join(target_dir, dirname), 0o755)
            for filename in filenames:
                source = os.path.join(dirpath, filename)
                target = os.path.join(target_dir, filename)
                fsops.copy_file(source, target)
                if permissive and rel_dir.endswith(os.path.join("etc", "init")) and filename.endswith(".rc"):
                    fsops.sub_lines(target, r"u:r:a52sxq_init:s0", r"u:r:su:s0")
                os.chmod(target, 0o644)
                copied += 1
        if copied:
            log(f"Installed HyperOS {partition} assets ({copied} files)")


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
        loc_rc = os.path.join(system_ext, "etc", "init", "loc_sys_service.rc")
        if os.path.lexists(loc_rc):
            fsops.rmrf(loc_rc)
            ctx.log("Removed system_ext loc_sys_service.rc")
        millet_rc = os.path.join(system_ext, "etc", "init", "init.milletmonitor.rc")
        if os.path.lexists(millet_rc):
            fsops.rmrf(millet_rc)
            ctx.log("Removed system_ext init.milletmonitor.rc")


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
        "ro.hardware.fp.fod=true",
        "persist.vendor.sys.fp.fod.location.X_Y=421,2018",
        "persist.vendor.sys.fp.fod.size.width_height=238,238",
        # Makes MiuiSystemUI skip its full-screen "hbm_overlay" dim layer, which
        # also darkened the FOD spot. A52sxqUdfpsHelper owns panel HBM.
        "ro.vendor.localhbm.enable=true",
        # Only listed apps see the ultrawide, macro and depth cameras. Values
        # over 91 characters are rejected.
        "vendor.camera.aux.packagelist=org.codeaurora.snapcam,org.lineageos.aperture",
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


_A52SXQ_VENDOR_TYPES = {
    "hal_keymaster_default",
    "hal_gatekeeper_default",
    "tee",
    "hal_fingerprint_default",
    "vendor_cdsprpcd",
    "vendor_sensors",
    "hal_audio_default",
    "hal_camera_default",
    "hal_graphics_allocator_default",
    "hal_graphics_composer_default",
    "vendor_hal_drm_widevine",
    "vendor_adsprpcd",
    "vendor_sysfs_scsi_host",
}


def _ensure_bundle_selinux_cils(stock_root: str, part: str) -> str | None:
    """Extracts etc/selinux/*.cil from bundle/<part>.img into <part>_selinux/."""
    out_dir = os.path.join(stock_root, f"{part}_selinux")
    if os.path.isdir(out_dir) and any(
        n.endswith(".cil") for n in os.listdir(out_dir)
    ):
        return out_dir
    img = os.path.join(stock_root, "bundle", f"{part}.img")
    if not os.path.isfile(img):
        return None
    import port

    fs_type = port.detect_filesystem(img)
    with tempfile.TemporaryDirectory(prefix=f"{part}_cil_") as tmp:
        if port.unpack_filesystem(img, tmp, fs_type=fs_type) != 0:
            return None
        se_dir = os.path.join(tmp, "etc", "selinux")
        if not os.path.isdir(se_dir):
            return None
        cils = [n for n in os.listdir(se_dir) if n.endswith(".cil")]
        if not cils:
            return None
        os.makedirs(out_dir, exist_ok=True)
        for name in cils:
            shutil.copy2(os.path.join(se_dir, name), os.path.join(out_dir, name))
    return out_dir


def _combined_cil_types(ctx: PatchContext, stock_root: str | None) -> set[str]:
    declared = {"a52sxq_init"} | _A52SXQ_VENDOR_TYPES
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
        for part, subdir in (("vendor", "vendor_selinux"), ("odm", "odm_selinux")):
            root = os.path.join(stock_root, subdir)
            if not (os.path.isdir(root) and any(n.endswith(".cil") for n in os.listdir(root))):
                extracted = _ensure_bundle_selinux_cils(stock_root, part)
                if extracted:
                    root = extracted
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
    for line in hardware._A52SXQ_ENFORCING_CIL.splitlines():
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

    hyperos_path = os.path.join(
        REPO_ROOT, "device", "a52sxq", "sepolicy", "a52sxq_hyperos_avcs.cil"
    )
    if os.path.isfile(hyperos_path):
        with open(hyperos_path, errors="surrogateescape") as f:
            allow_lines.extend(
                line for line in f.read().splitlines() if line.startswith("(allow ")
            )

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
            cert_hex = hardware._extract_apk_v2_cert_hex(apk)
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


def _strip_unresolved_product_cil_types(
    ctx: PatchContext, stock_root: str | None = None
) -> None:
    """Strips types referenced in product_sepolicy.cil typeattributeset lines
    that are missing from plat + system_ext + product + vendor CIL (e.g.
    Xiaomi EEA HyperOS 4's midfs/samba/mi_dma_dio_device/mnt_dfs_file, which
    only live in Xiaomi's vendor_sepolicy.cil). Runs in both enforcing and
    permissive builds because secilc compiles CIL at boot either way."""
    product = ctx.partition_dirs.get("product")
    if not product:
        return
    prod_cil = os.path.join(product, "etc", "selinux", "product_sepolicy.cil")
    if not os.path.isfile(prod_cil):
        return

    if stock_root is None:
        stock_root = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "a52sxq_stock",
        )
    cil_files = [
        os.path.join(ctx.system_root(), "etc", "selinux", "plat_sepolicy.cil"),
        os.path.join(
            ctx.partition_dirs.get("system_ext") or "",
            "etc",
            "selinux",
            "system_ext_sepolicy.cil",
        ),
        prod_cil,
        os.path.join(
            stock_root, "vendor", "etc", "selinux", "vendor_sepolicy.cil"
        ),
        os.path.join(
            stock_root, "odm", "etc", "selinux", "odm_sepolicy.cil"
        ),
    ]
    defined: set[str] = set()
    decl_re = re.compile(
        r"\((?:type|typeattribute|typealias|expandtypeattribute)\s+([^\s\)]+)"
    )
    for cf in cil_files:
        if not cf or not os.path.isfile(cf):
            continue
        with open(cf, "r", errors="surrogateescape") as f:
            for m in decl_re.finditer(f.read()):
                defined.add(m.group(1))

    with open(prod_cil, "r", errors="surrogateescape") as f:
        lines = f.readlines()

    attr_re = re.compile(r"^(\(typeattributeset\s+\S+\s+\()([^)]*)(\)\s*\))$")
    missing: set[str] = set()
    for line in lines:
        m = attr_re.match(line.strip())
        if m:
            for tok in m.group(2).split():
                if tok not in defined:
                    missing.add(tok)

    if not missing:
        return

    out: list[str] = []
    dropped = 0
    word_re = re.compile(r"[A-Za-z0-9_.-]+")
    for line in lines:
        s = line.strip()
        m = attr_re.match(s)
        if m:
            toks = [t for t in m.group(2).split() if t not in missing]
            out.append(m.group(1) + " ".join(toks) + m.group(3) + "\n")
            continue
        if set(word_re.findall(s)) & missing:
            dropped += 1
            continue
        out.append(line)

    with open(prod_cil, "w", errors="surrogateescape") as f:
        f.writelines(out)
    ctx.log(
        f"product_sepolicy.cil: stripped {len(missing)} unresolved vendor types "
        f"({', '.join(sorted(missing))}); dropped {dropped} rule lines"
    )


def _unlock_cn_gms_and_install_saved_apps(ctx: PatchContext) -> None:
    """Strips CN GMS restriction features (fei-ke/unlock-cn-gms method) and
    bundles saved EEA Google apps (Play Store, Gboard, Chrome, Trichrome)
    from saved_google_apps/ into product/ when present."""
    # 1. Strip cn.google.services / services_updater feature restrictions
    restricted_tokens = (
        'name="cn.google.services"',
        'name="com.google.android.feature.services_updater"',
    )
    scan_dirs = []
    system_root = ctx.system_root()
    if system_root:
        scan_dirs.append(os.path.join(system_root, "etc", "permissions"))
        scan_dirs.append(os.path.join(system_root, "etc", "sysconfig"))
    for part in ("system_ext", "product"):
        pdir = ctx.partition_dirs.get(part)
        if pdir:
            scan_dirs.append(os.path.join(pdir, "etc", "permissions"))
            scan_dirs.append(os.path.join(pdir, "etc", "sysconfig"))

    stripped_files = 0
    for sdir in scan_dirs:
        if not os.path.isdir(sdir):
            continue
        for fname in sorted(os.listdir(sdir)):
            if not fname.endswith(".xml"):
                continue
            fpath = os.path.join(sdir, fname)
            if not os.path.isfile(fpath):
                continue
            try:
                with open(fpath, "r", errors="surrogateescape") as f:
                    lines = f.readlines()
            except OSError:
                continue
            kept = [
                line
                for line in lines
                if not any(tok in line for tok in restricted_tokens)
            ]
            if len(kept) != len(lines):
                with open(fpath, "w", errors="surrogateescape") as f:
                    f.writelines(kept)
                stripped_files += 1
                ctx.log(
                    f"CN GMS unlock: stripped restriction from {fname}"
                )
    if not stripped_files:
        ctx.log("CN GMS unlock: no cn.google.services XML lines found")

    # 2. Bundle saved Google apps from saved_google_apps/ (local, untracked)
    product = ctx.partition_dirs.get("product")
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    saved_root = os.path.join(repo_root, "saved_google_apps")
    if not product or not os.path.isdir(saved_root):
        return

    # Remove Xiaomi CN's com.android.vending stub so Phonesky isn't shadowed.
    stub_vending = os.path.join(product, "priv-app", "GooglePlayServicesUpdater")
    if os.path.exists(stub_vending):
        shutil.rmtree(stub_vending)
        ctx.log("Removed CN GooglePlayServicesUpdater stub in favor of Phonesky")

    mapping = (
        ("Phonesky", os.path.join("priv-app", "Phonesky")),
        ("LatinImeGoogle", os.path.join("app", "LatinImeGoogle")),
        ("Chrome64", os.path.join("app", "Chrome64")),
        ("TrichromeLibrary64", os.path.join("app", "TrichromeLibrary64")),
    )
    installed = []
    for src_name, rel_dst in mapping:
        src_dir = os.path.join(saved_root, src_name)
        if not os.path.isdir(src_dir):
            continue
        dst_dir = os.path.join(product, rel_dst)
        if os.path.exists(dst_dir):
            shutil.rmtree(dst_dir)
        shutil.copytree(src_dir, dst_dir, symlinks=True)
        for root, dirs, files in os.walk(dst_dir):
            os.chmod(root, 0o755)
            for d in dirs:
                os.chmod(os.path.join(root, d), 0o755)
            for fn in files:
                p = os.path.join(root, fn)
                if not os.path.islink(p):
                    os.chmod(p, 0o644)
        installed.append(src_name)
    if installed:
        ctx.log(f"Bundled saved Google apps into product/: {', '.join(installed)}")


def _ensure_face_feature_xml(
    ctx: PatchContext, stock_root: str | None = None
) -> None:
    """Advertise android.hardware.biometrics.face when ParanoidSense is staged."""
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    stock_root = stock_root or os.path.join(REPO_ROOT, "a52sxq_stock")
    sense_staged = os.path.join(
        system_ext, "priv-app", "ParanoidSense", "ParanoidSense.apk"
    )
    sense_stock = os.path.join(stock_root, "face", "ParanoidSense.apk")
    if not (os.path.isfile(sense_staged) or os.path.isfile(sense_stock)):
        return
    dst = os.path.join(
        system_ext, "etc", "permissions", "android.hardware.biometrics.face.xml"
    )
    if os.path.isfile(dst):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w") as f:
        f.write(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<permissions>\n"
            '    <feature name="android.hardware.biometrics.face" />\n'
            "</permissions>\n"
        )
    os.chmod(dst, 0o644)
    ctx.log("Installed android.hardware.biometrics.face.xml for ParanoidSense")


def apply_hyperos_a52sxq_patches(
    ctx: PatchContext,
    *,
    assets_dir: str | None = None,
    stock_root: str | None = None,
    permissive: bool = False,
) -> None:
    assets_dir = assets_dir or HYPEROS_ASSETS_DIR
    system_ext = ctx.partition_dirs.get("system_ext")
    _copy_hyperos_assets(
        assets_dir,
        system_ext,
        ctx.log,
        product=ctx.partition_dirs.get("product"),
        permissive=permissive,
    )
    if system_ext:
        hardware.install_a52sxq_bt_apex_fix(system_ext, permissive, script_mode=0o644)
    _clean_hyperos_conflicts(ctx)
    _apply_hyperos_device_props(ctx)
    _unlock_cn_gms_and_install_saved_apps(ctx)
    _ensure_face_feature_xml(ctx, stock_root=stock_root)
    _strip_unresolved_product_cil_types(ctx, stock_root=stock_root)
    if not permissive:
        patch_selinux_enforcing(ctx, stock_root=stock_root)
