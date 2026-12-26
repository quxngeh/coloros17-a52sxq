import gzip
import hashlib
import os
import re
from pathlib import Path
import shutil
import subprocess
import zipfile
import zlib

import pytest

from port.core import fsops

from port.image.contexts import _expand_alternation_rules
from port.core.context import PatchContext
from port.core.vendors import detect_rom_type


def patch_both(monkeypatch, name, value):
    """Patches a function that oplus.py imports from port/hardware.py."""
    from port import hardware, oplus

    for module in (oplus, hardware):
        if hasattr(module, name):
            monkeypatch.setattr(module, name, value)


def test_expand_alternation_rules():
    line = (
        "/(system|system_ext|system/system_ext)/bin/atlasservice "
        "u:object_r:atlasservice_exec:s0"
    )

    expanded = _expand_alternation_rules([line])

    assert expanded == [
        "/system/bin/atlasservice u:object_r:atlasservice_exec:s0",
        "/system_ext/bin/atlasservice u:object_r:atlasservice_exec:s0",
        "/system/system_ext/bin/atlasservice u:object_r:atlasservice_exec:s0",
    ]


def test_oplus_brand_detects_coloros(tmp_path):
    system = tmp_path / "system"
    product = tmp_path / "product"
    system.mkdir()
    (product / "etc").mkdir(parents=True)
    (system / "build.prop").write_text(
        "ro.product.brand=oplus\n"
        "ro.build.version.oplusrom=V17.0.0\n"
        "ro.system.build.version.sdk=37\n"
    )
    (product / "etc" / "build.prop").write_text(
        "ro.product.brand=oplus\nro.build.version.oplusrom=V17.0.0\n"
    )
    ctx = PatchContext(
        partition_dirs={"system": str(system), "product": str(product)},
        image_files={},
        log=lambda message: None,
    )

    detect_rom_type(ctx)

    assert ctx.rom_type == "coloros"



def test_oplus_battery_service_defensive_smali_patch(tmp_path):
    from port.oplus import _patch_oplus_battery_service

    smali_root = tmp_path / "smali"
    package_dir = (
        smali_root / "com" / "android" / "server" / "oplus" / "battery"
    )
    package_dir.mkdir(parents=True)
    int_fields = (
        "mBatteryNotifyCode",
        "mChargerVoltage",
        "mChargerTechnology",
        "mFastChgType",
        "mChargeWattage",
        "mCPAChargeWattage",
        "mPPSChgPowerWattage",
        "mBatteryStatus",
        "mPlugType",
    )
    fields = "".join(f".field private {name}:I\n" for name in int_fields)
    fields += (
        ".field private mChargeFastCharger:Z\n.field private mPPSChgIng:Z\n"
    )
    service = package_dir / "OplusBatteryService.smali"
    service.write_text(
        ".class public Lcom/android/server/oplus/battery/OplusBatteryService;\n"
        ".super Ljava/lang/Object;\n"
        + fields
        + "\n.method private processAdditionalValuesLocked(IIII)V\n"
        + "    .locals 0\n\n"
        + "    iput p4, p0, Lcom/android/server/oplus/battery/OplusBatteryService;->mBatteryStatus:I\n\n"
        + "    invoke-direct {p0}, Lcom/android/server/oplus/battery/OplusBatteryService;->sendAdditionalIntentLocked()V\n\n"
        + "    return-void\n.end method\n"
    )

    feature_methods = "\n".join(
        f".method public get{name}()I\n"
        "    .locals 1\n\n"
        "    const/4 v0, -0x1\n\n"
        "    return v0\n"
        ".end method\n"
        for name in (
            "PsyBatteryNotify",
            "PsyUsbStatus",
            "BattShortIcOtpStatus",
            "PsyOtgOnline",
            "BmsHeatingStatus",
            "PsyBatteryShortStatus",
        )
    )
    feature = package_dir / "OplusBatteryServiceFeature.smali"
    feature.write_text(
        ".class public Lcom/android/server/oplus/battery/OplusBatteryServiceFeature;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method private ensureConnect()Z\n"
        "    .locals 1\n\n"
        "    const/4 v0, 0x1\n\n"
        "    return v0\n"
        ".end method\n\n" + feature_methods
    )

    messages = []
    assert _patch_oplus_battery_service(str(smali_root), messages.append)

    service_text = service.read_text()
    class_type = "Lcom/android/server/oplus/battery/OplusBatteryService;"
    assert "mysticPatchBatteryStateLocked(I)V" in service_text
    assert "invoke-direct {p0, p2}" in service_text
    assert "invoke-direct {p0, p1}" not in service_text
    assert "/sys/class/power_supply/battery/charge_type" not in service_text
    assert (
        "/sys/class/power_supply/sec-direct-charger/online" not in service_text
    )
    assert "/sys/class/power_supply/battery/hv_charger_status" in service_text
    assert "/sys/class/power_supply/battery/online" in service_text
    assert "getSamsungChargeTier()I" in service_text
    assert 'const-string v0, ""' in service_text

    boolean_fast_write = (
        f"iput-boolean v0, p0, {class_type}->mChargeFastCharger:Z"
    )
    boolean_pps_write = f"iput-boolean v1, p0, {class_type}->mPPSChgIng:Z"
    assert boolean_fast_write in service_text
    assert boolean_pps_write in service_text
    assert (
        f"iput v0, p0, {class_type}->mChargeFastCharger:Z" not in service_text
    )
    assert f"iput v1, p0, {class_type}->mPPSChgIng:Z" not in service_text

    assert "if-nez p1, :cond_plugged" in service_text
    # tier dispatch: eq-compare jumps to the matching tier block
    assert "if-eq v0, v1, :cond_tier2" in service_text
    assert "if-eq v0, v1, :cond_tier1" in service_text
    # tier2 = 25W supervooc, tier1 = 15W vooc
    assert "const/16 v0, 0x19" in service_text
    assert "const/16 v0, 0xf" in service_text
    # tier classifier keys off hv/online values, never charge_type
    assert 'const-string v1, "27"' in service_text
    assert 'const-string v1, "35"' in service_text

    process_method = service_text.split(
        ".method private processAdditionalValuesLocked(IIII)V", 1
    )[1].split(".end method", 1)[0]
    patch_call = process_method.index("invoke-direct {p0, p2}")
    send_call = process_method.index("sendAdditionalIntentLocked()V")
    assert patch_call < send_call

    if shutil.which("java"):
        (tmp_path / "AndroidManifest.xml").write_text(
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
            'package="test.smali">'
            '<uses-sdk android:minSdkVersion="26" android:targetSdkVersion="35"/>'
            "</manifest>"
        )
        (tmp_path / "apktool.yml").write_text(
            "version: 3.0.3\n"
            "apkFileName: battery-test.apk\n"
            "usesFramework:\n"
            "  ids:\n"
            "  - 1\n"
            "sdkInfo:\n"
            "  minSdkVersion: 26\n"
            "  targetSdkVersion: 35\n"
            "packageInfo:\n"
            "  forcedPackageId: 127\n"
            "  renameManifestPackage: null\n"
            "versionInfo:\n"
            "  versionCode: 1\n"
            "  versionName: 1.0\n"
            "compressionType: false\n"
            "unknownFiles: {}\n"
        )
        repo = Path(__file__).resolve().parents[1]
        build = subprocess.run(
            [
                "java",
                "-jar",
                str(repo / "prebuilts" / "apktool" / "apktool.jar"),
                "b",
                "-o",
                str(tmp_path / "battery-test.apk"),
                str(tmp_path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert build.returncode == 0, build.stdout + build.stderr
    else:
        pytest.skip("java is required for the apktool smali compile check")

    feature_text = feature.read_text()
    assert "const/4 v0, -0x1" not in feature_text
    short_method = feature_text.split("getPsyBatteryShortStatus", 1)[1]
    assert "const/4 v0, 0x1" in short_method


def test_battery_patch_call_insertion_fallbacks_and_int_boolean_type():
    from port.oplus import (
        _battery_helpers_smali,
        _insert_battery_patch_call,
    )

    class_type = "Lexample/OplusBatteryService;"
    call = f"invoke-direct {{p0, p2}}, {class_type}->mysticPatchBatteryStateLocked(I)V"

    status_block = (
        ".method private processAdditionalValuesLocked(IIII)V\n"
        "    .locals 0\n"
        f"    iput p4, p0, {class_type}->mBatteryStatus:I\n"
        f"    invoke-direct {{p0}}, {class_type}->sendAdditionalIntentLocked()V\n"
        "    return-void\n"
        ".end method\n"
    )
    patched, inserted = _insert_battery_patch_call(status_block, class_type)
    assert inserted
    assert patched.index(call) < patched.index("sendAdditionalIntentLocked()V")

    plug_block = status_block.replace(
        f"    iput p4, p0, {class_type}->mBatteryStatus:I\n",
        f"    iput p2, p0, {class_type}->mPlugType:I\n",
    )
    patched, inserted = _insert_battery_patch_call(plug_block, class_type)
    assert inserted
    assert patched.index(call) < patched.index("sendAdditionalIntentLocked()V")

    send_only_block = (
        ".method private processAdditionalValuesLocked(IIII)V\n"
        "    .locals 0\n"
        f"    invoke-direct {{p0}}, {class_type}->sendAdditionalIntentLocked()V\n"
        "    return-void\n"
        ".end method\n"
    )
    patched, inserted = _insert_battery_patch_call(send_only_block, class_type)
    assert inserted
    assert patched.index(call) < patched.index("sendAdditionalIntentLocked()V")

    locals_only_block = (
        ".method private processAdditionalValuesLocked(IIII)V\n"
        "    .locals 0\n"
        "    return-void\n"
        ".end method\n"
    )
    patched, inserted = _insert_battery_patch_call(
        locals_only_block, class_type
    )
    assert inserted
    assert patched.index(call) > patched.index(".locals 0")
    assert patched.index(call) < patched.index("return-void")

    fields = {
        "mBatteryNotifyCode": "I",
        "mChargerVoltage": "I",
        "mChargeFastCharger": "Z",
        "mChargerTechnology": "I",
        "mFastChgType": "I",
        "mChargeWattage": "I",
        "mCPAChargeWattage": "I",
        "mPPSChgIng": "I",
        "mPPSChgPowerWattage": "I",
    }
    helpers = _battery_helpers_smali(class_type, fields)
    assert (
        f"iput-boolean v0, p0, {class_type}->mChargeFastCharger:Z" in helpers
    )
    assert f"iput v1, p0, {class_type}->mPPSChgIng:I" in helpers
    assert "iput-boolean v1, p0" not in helpers


def test_a52sxq_bpf_file_contexts_and_init_mounts():
    from port.image.contexts import EXTRA_FILE_CONTEXTS

    assert (
        "/system/bin/netbpfload_a52sxq     u:object_r:bpfloader_exec:s0"
        in EXTRA_FILE_CONTEXTS
    )
    assert (
        "/system/bin/netbpfload_laurel     u:object_r:bpfloader_exec:s0"
        in EXTRA_FILE_CONTEXTS
    )

    repo = Path(__file__).resolve().parents[1]
    init_rc = (
        repo
        / "device" / "a52sxq" / "init" / "init.a52sxq.rc"
    ).read_text()
    assert (
        "on post-fs-data && property:ro.product.vendor.device=a52sxq"
        in init_rc
    )
    assert (
        "mount none /system/bin/netbpfload_a52sxq "
        "/apex/com.android.tethering/bin/netbpfload bind"
    ) in init_rc
    assert (
        "mount none /system/lib64/libnetd_updatable_a52sxq.so "
        "/apex/com.android.tethering/lib64/libnetd_updatable.so bind"
    ) in init_rc
    assert (
        "mount none /system/lib64/libservice-connectivity_a52sxq.so "
        "/apex/com.android.tethering/lib64/libservice-connectivity.so bind"
    ) in init_rc


def test_64bit_only_donor_gets_arm32_vendor_runtime(tmp_path, monkeypatch):
    from port import oplus

    src = tmp_path / "helper" / "system"
    for name in ("apex", "bin", "lib"):
        (src / name).mkdir(parents=True)
    system = tmp_path / "root" / "system"
    (system / "apex").mkdir(parents=True)
    (system / "lib64").mkdir()
    (system / "lib64" / "liblog.so").write_bytes(b"donor64")
    (system / "apex" / "com.android.runtime_compressed.apex").write_bytes(b"old")
    ctx = PatchContext(
        partition_dirs={"system": str(tmp_path / "root")},
        image_files={},
        log=lambda _: None,
    )
    patch_both(monkeypatch, "ARM32_VENDOR_HAL_DIR", str(tmp_path / "helper"))

    # 32/64-bit donors are left alone
    assert oplus._install_arm32_vendor_hal(ctx) is False

    ctx.is_64bit_only = True
    with pytest.raises(RuntimeError, match="needs a 32-bit runtime"):
        oplus._install_arm32_vendor_hal(ctx)

    (src / "bin" / "linker").write_bytes(b"linker")
    for name in oplus._ARM32_SYSTEM_LIBS:
        (src / "lib" / name).write_bytes(b"arm32")
    with zipfile.ZipFile(src / "apex" / "com.android.runtime.apex", "w") as zf:
        zf.writestr("apex_payload.img", b"payload")
    contents = {"bin/linker64": "x"}
    patch_both(
        monkeypatch, "_extract_files_from_apex_payload", lambda *_: contents
    )
    with pytest.raises(RuntimeError, match="not a 32\\+64-bit runtime"):
        oplus._install_arm32_vendor_hal(ctx)
    assert (system / "apex" / "com.android.runtime_compressed.apex").exists()

    contents.update(dict.fromkeys(oplus._ARM32_RUNTIME_FILES, "x"))
    assert oplus._install_arm32_vendor_hal(ctx) is True
    assert os.listdir(system / "apex") == ["com.android.runtime.apex"]
    assert (
        os.readlink(system / "bin" / "linker")
        == "/apex/com.android.runtime/bin/linker"
    )
    for name in ("libc.so", "libdl.so", "libdl_android.so", "libm.so"):
        assert (
            os.readlink(system / "lib" / name)
            == f"/apex/com.android.runtime/lib/bionic/{name}"
        )
    assert (system / "lib" / "liblog.so").read_bytes() == b"arm32"
    assert (system / "lib64" / "liblog.so").read_bytes() == b"donor64"


def test_extract_stock_collects_arm32_vendor_hal(tmp_path, capsys):
    import extract_stock
    from port import oplus

    assert set(oplus._ARM32_SYSTEM_LIBS) <= set(extract_stock.ARM32_LIBS)
    system, out = tmp_path / "system", tmp_path / "stock"
    for name in ("apex", "bin", "lib"):
        (system / name).mkdir(parents=True)
    (system / "apex" / "com.android.runtime.apex").write_bytes(b"apex")
    (system / "bin" / "linker").symlink_to("/apex/nowhere")
    assert extract_stock._copy_arm32_vendor_hal(str(system), str(out)) == []
    assert "libbinder_ndk.so" in capsys.readouterr().out
    assert not out.exists()

    for name in extract_stock.ARM32_LIBS:
        (system / "lib" / name).write_bytes(b"arm32")
    for _ in range(2):
        assert extract_stock._copy_arm32_vendor_hal(str(system), str(out))
    dst = out / "arm32_vendor_hal" / "system"
    assert sorted(os.listdir(dst / "lib")) == sorted(extract_stock.ARM32_LIBS)
    assert (
        os.readlink(dst / "bin" / "linker")
        == "/apex/com.android.runtime/bin/linker"
    )


def test_low_disk_drops_unpacked_trees_before_zipping(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from port import cli

    image = tmp_path / "system.img"
    image.write_bytes(b"x" * 100)
    for name in ("stage", "unpacked", "images"):
        (tmp_path / name).mkdir()
    out = str(tmp_path / "rom.zip")
    for free, dropped in ((1 << 40, False), (1 << 20, True)):
        monkeypatch.setattr(
            cli.shutil, "disk_usage", lambda _, free=free: SimpleNamespace(free=free)
        )
        assert (
            cli._free_space_for_zip(str(tmp_path), out, [str(image)], lambda _: None)
            is dropped
        )
        assert (tmp_path / "unpacked").exists() is not dropped
        assert (tmp_path / "stage").exists() is not dropped
    assert (tmp_path / "images").exists()


def test_default_output_name_has_region_date_and_time():
    from port.cli import _default_output_zip

    for display_id, prefix in (
        ("CPH2747_17.0.2.301(EX01)", "ColorOS-Global-17.0.2"),
        ("PKX110_17.0.1.201(CN01)", "ColorOS-CN-17.0.1"),
        ("", "ColorOS-CN-17"),
    ):
        assert re.fullmatch(
            re.escape(f"out/{prefix}-a52sxq-") + r"\d{8}-\d{4}\.zip",
            _default_output_zip(display_id),
        )


def test_installer_header_names_the_donor():
    from port.cli import _coloros_header

    for display_id, line in (
        ("PKX110_17.0.1.201(CN01)", "Ported from OnePlus 13T (PKX110)"),
        ("CPH2747_17.0.2.301(EX01)", "Ported from OnePlus 15 (CPH2747)"),
        ("CPH9999_17.0.2.301(EX01)", "Ported from OnePlus (CPH9999)"),
    ):
        assert _coloros_header(display_id)[1] == line


def test_a52sxq_bpf_kver_patch_survives_branch_drift():
    from port.oplus import _A52SXQ_BPF_HEXPATCHES, _resolve_bcond_drift

    old, new = _A52SXQ_BPF_HEXPATCHES["bin/netbpfload"][2][1][0]
    # CPH2747_17.0.2.301 netbpfload: same code, b.hs targets moved.
    drifted = "081d08530841092b62280054e90b40b90801092b22280054"
    nop = "1f2003d5"
    raw = bytes.fromhex(nop + drifted + nop)

    assert _resolve_bcond_drift(bytes.fromhex(old), old, new) == (old, new)
    assert _resolve_bcond_drift(raw, old, new) == (
        drifted,
        "081d08530841092b62280054e81d805248a1a0721f2003d5",
    )
    # ambiguous, different condition, or changed instruction: refuse
    assert _resolve_bcond_drift(raw + raw, old, new) is None
    for a, b in (("62280054", "63280054"), ("0801092b", "0802092b")):
        changed = bytes.fromhex(nop + drifted.replace(a, b) + nop)
        assert _resolve_bcond_drift(changed, old, new) is None


def test_prepare_a52sxq_bpf_compat_real_tethering_apex(tmp_path):
    from port.oplus import _prepare_a52sxq_bpf_compat

    apex_src = Path("/tmp/cos17_bpf/com.android.tethering.apex")
    if not apex_src.is_file():
        pytest.skip("real ColorOS 17 tethering APEX is not available")

    system_image = tmp_path / "system_image"
    apex_dir = system_image / "system" / "apex"
    apex_dir.mkdir(parents=True)
    shutil.copy2(apex_src, apex_dir / apex_src.name)
    messages = []
    ctx = PatchContext(
        partition_dirs={"system": str(system_image)},
        image_files={},
        log=messages.append,
    )

    _prepare_a52sxq_bpf_compat(ctx)

    netbpfload = system_image / "system" / "bin" / "netbpfload_a52sxq"
    netd_updatable = (
        system_image / "system" / "lib64" / "libnetd_updatable_a52sxq.so"
    )
    connectivity = (
        system_image / "system" / "lib64" / "libservice-connectivity_a52sxq.so"
    )
    staged = (netbpfload, netd_updatable, connectivity)
    assert all(path.is_file() for path in staged)
    assert netbpfload.stat().st_mode & 0o777 == 0o755
    assert netd_updatable.stat().st_mode & 0o777 == 0o644
    assert connectivity.stat().st_mode & 0o777 == 0o644

    kver_patch = "e81d805248a1a072"
    netbpf_hex = netbpfload.read_bytes().hex()
    netd_hex = netd_updatable.read_bytes().hex()
    connectivity_hex = connectivity.read_bytes().hex()
    assert kver_patch in netbpf_hex
    assert kver_patch in netd_hex
    assert kver_patch in connectivity_hex
    assert "e81d805248a1a072e90b40b960c2843c608201ad1f2003d5" in netd_hex
    assert "e81d805248a1a072e90740b91f2003d5" in netd_hex
    assert (
        "e81d805248a1a072e90b40b9a0c2843ca08201ad1f2003d5" in connectivity_hex
    )
    assert (
        "e81d805248a1a072e90b40b960c2843c608201ad1f2003d5" in connectivity_hex
    )
    assert "e81d805248a1a072e90740b91f2003d5" in connectivity_hex
    assert "258340f99f0005eb1f2003d5e11b40f93ffc00f1" in netbpf_hex
    assert "a52sxq BPF: staged bin/netbpfload_a52sxq" in messages
    assert "a52sxq BPF: staged lib64/libnetd_updatable_a52sxq.so" in messages
    assert (
        "a52sxq BPF: staged lib64/libservice-connectivity_a52sxq.so"
        in messages
    )


def test_replace_wait_for_service_dynamic_and_declared(tmp_path):
    from port.oplus import _replace_wait_for_service

    dynamic = tmp_path / "OplusEngineerFwService.smali"
    dynamic.write_text(
        ".class public Ltest/OplusEngineerFwService;\n"
        ".super Ljava/lang/Object;\n"
        ".method public test()V\n"
        "    .locals 1\n"
        "    invoke-static {v0}, Landroid/os/ServiceManager;->waitForService(Ljava/lang/String;)Landroid/os/IBinder;\n"
        "    invoke-static {v0}, Landroid/os/ServiceManager;->waitForDeclaredService(Ljava/lang/String;)Landroid/os/IBinder;\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _replace_wait_for_service(str(tmp_path))
    text = dynamic.read_text()
    assert "waitForService(Ljava/lang/String;)Landroid/os/IBinder;" not in text
    assert (
        "waitForDeclaredService(Ljava/lang/String;)Landroid/os/IBinder;"
        not in text
    )
    assert (
        text.count("checkService(Ljava/lang/String;)Landroid/os/IBinder;") == 2
    )


def test_replace_wait_for_service_keeps_installd(tmp_path):
    from port.oplus import _replace_wait_for_service

    keep = tmp_path / "Installer.smali"
    keep.write_text(
        ".class public Ltest/Installer;\n"
        ".super Ljava/lang/Object;\n"
        ".method public test()V\n"
        "    .locals 1\n"
        '    const-string v0, "installd"\n'
        "    invoke-static {v0}, Landroid/os/ServiceManager;->waitForService(Ljava/lang/String;)Landroid/os/IBinder;\n"
        "    return-void\n"
        ".end method\n"
    )

    _replace_wait_for_service(str(tmp_path))
    assert (
        "waitForService(Ljava/lang/String;)Landroid/os/IBinder;"
        in keep.read_text()
    )


def test_game_gpu_on_boot_completed_overloads_stubbed():
    from port.oplus import _stub_void_method_overloads

    text = (
        ".method public onBootCompleted()V\n"
        "    .locals 1\n"
        "    const/4 v0, 0x1\n"
        "    return-void\n"
        ".end method\n"
        ".method public onBootCompleted(Landroid/content/Context;Landroid/os/Handler;)V\n"
        "    .locals 1\n"
        "    const/4 v0, 0x1\n"
        "    return-void\n"
        ".end method\n"
    )

    patched, changed = _stub_void_method_overloads(text, "onBootCompleted")

    assert changed
    assert patched.count("const/4 v0, 0x1") == 0
    assert patched.count("return-void") == 2
    assert (
        "onBootCompleted(Landroid/content/Context;Landroid/os/Handler;)V"
        in patched
    )


def test_nfc_oplus_apk_removed_instead_of_resigned(tmp_path):
    import zipfile

    from port.oplus import _patch_nfc_crash

    system_image = tmp_path / "system_image"
    nfc_dir = system_image / "system" / "priv-app" / "NfcNci"
    nfc_dir.mkdir(parents=True)
    with zipfile.ZipFile(nfc_dir / "NfcNci.apk", "w") as zf:
        zf.writestr("classes.dex", b"dex\n035\0NfcChipManager IOplusNfc")
    messages = []
    ctx = PatchContext(
        partition_dirs={"system": str(system_image)},
        image_files={},
        log=messages.append,
    )

    _patch_nfc_crash(ctx)

    assert not nfc_dir.exists()
    assert (
        "Removing incompatible Oplus NfcNci to prevent crash loop" in messages
    )


def test_a52sxq_init_provisions_without_disabling_smooth_corners():
    repo = Path(__file__).resolve().parents[1]
    init_rc = (
        repo
        / "device" / "a52sxq" / "init" / "init.a52sxq.rc"
    ).read_text()
    script = (
        repo
        / "device" / "a52sxq" / "bin"
        / "a52sxq-boot-setup.sh"
    )
    script_text = script.read_text()

    assert script.stat().st_mode & 0o111, (
        "a52sxq-boot-setup.sh must be executable"
    )
    assert script_text.startswith("#!/system/bin/sh")
    assert 'settings put global device_name "Galaxy A52s 5G"' in script_text
    # Provisioning must be guarded: the restored OplusBootReg wizard owns
    # first-boot provisioning; pre-provisioning only when it is absent.
    # Perf: material blur kept, animation backdrop blur disabled.
    assert "animationBlurrySwitch 0" in script_text
    assert "system_material_blur_enable 1" in script_text
    # Minor Mode is disabled component-wise; Digital Wellbeing stays installed.
    assert (
        "com.coloros.digitalwellbeing/com.coloros.minorsmode.ui.LauncherActivity"
        in script_text
    )
    assert 'pm disable "$comp"' in script_text
    assert "pm path com.coloros.bootreg" in script_text
    guard = script_text[
        script_text.index("if ! pm path com.coloros.bootreg") :
    ]
    guard = guard[: guard.index("fi")]
    assert "settings put global device_provisioned 1" in guard
    assert "settings put secure user_setup_complete 1" in guard
    assert "settings put system key_is_open_prevent_mode 0" in script_text
    # ZRAM: lz4 (zstd costs too much CPU on the A52s) + dynamic sizing
    # (fixed 4 GB on 6 GB units, half of RAM on 8 GB units).
    assert "echo lz4 > /sys/block/zram0/comp_algorithm" in script_text
    assert "zstd" not in script_text
    assert "target_zram=4294967296" in script_text
    assert "target_zram=$(( (mem_kb / 2) * 1024 ))" in script_text
    assert 'echo "$target_zram" > /sys/block/zram0/disksize' in script_text
    assert "cat /sys/block/zram0/disksize" in script_text
    assert "swapoff /dev/block/zram0" in script_text
    assert "echo 100 > /proc/sys/vm/swappiness" in script_text
    assert "echo 0 > /proc/sys/vm/page-cluster" in script_text

    # One-time sentinel: user-customizable defaults are applied once per
    # install so the boot script never clobbers user changes afterwards.
    sentinel_start = script_text.index(
        'if [ "$(/system/bin/settings get global a52sxq_defaults_applied'
    )
    sentinel_end = script_text.index(
        "put global a52sxq_defaults_applied 1", sentinel_start
    )
    sentinel = script_text[sentinel_start:sentinel_end]
    before_sentinel = script_text[:sentinel_start]
    for one_time in (
        'settings put global device_name "Galaxy A52s 5G"',
        "settings put system key_is_open_prevent_mode 0",
        "oplus_customize_prevent_misoperation_enabled 0",
        "animationBlurrySwitch 0",
        "system_material_blur_enable 1",
        "haptic_feedback_intensity 1",
        "com.coloros.digitalwellbeing/com.coloros.minorsmode.ui.LauncherActivity",
        "ime set com.google.android.inputmethod.latin",
        "oplus_sysui_qs_tiles",
        "com.baidu.input_oppo",
    ):
        assert one_time in sentinel, one_time
    # Hardware/GMS/reliability invariants must run on EVERY boot instead.
    for invariant in (
        "setprop sys.usb.config adb",
        "pm path com.coloros.bootreg",
        "action_button_position_direction 1",
        "aot_enable,1",
        "kmsg_debug",
        "pm enable com.google.android.gms ",
        "pm enable com.oplus.pantanal.ums",
        "pm enable com.coloros.assistantscreen",
        "a52sxq_ota_components_off",
    ):
        assert invariant not in sentinel, invariant
    assert "action_button_position_direction 1" in before_sentinel
    assert "setprop sys.usb.config adb" in before_sentinel

    assert (
        "service a52sxq_boot_setup /system/bin/sh /system/bin/a52sxq-boot-setup.sh"
        in init_rc
    )
    assert "seclabel u:r:a52sxq_init:s0" in init_rc
    assert "seclabel u:r:su:s0" not in init_rc
    assert "oneshot" in init_rc
    assert "start a52sxq_boot_setup" in init_rc
    assert "exec - root -- /system/bin/settings" not in init_rc
    assert "smooth_corner_enabled 0" not in init_rc


def test_bluetooth_ldac_patch_and_a52sxq_offload_cap_mirror(tmp_path):
    from port.oplus import _patch_bluetooth_ldac

    system_image = tmp_path / "system_image"
    lib_dir = system_image / "system" / "lib64"
    lib_dir.mkdir(parents=True)
    original = bytes.fromhex("e8334039680000340804403968021837")
    patched = bytes.fromhex("e8334039150000140804403968021837")
    bluetooth_jni = lib_dir / "libbluetooth_jni.so"
    bluetooth_jni.write_bytes(b"before" + original + b"after")
    messages = []
    ctx = PatchContext(
        partition_dirs={"system": str(system_image)},
        image_files={},
        log=messages.append,
    )

    _patch_bluetooth_ldac(ctx)

    data = bluetooth_jni.read_bytes()
    assert patched in data
    assert original not in data
    assert "Patched libbluetooth_jni.so to enable LDAC support" in messages

    repo = Path(__file__).resolve().parents[1]
    rw_system = (
        repo / "device" / "a52sxq" / "rw-system-add.sh"
    ).read_text()
    assert (
        'bt_cap="$(getprop persist.vendor.bt.a2dp_offload_cap)"' in rw_system
    )
    assert (
        'setprop persist.vendor.qcom.bluetooth.a2dp_offload_cap "$bt_cap"'
        in rw_system
    )


def test_apply_a52sxq_device_info_replaces_stale_oneplus_props(tmp_path):
    import xml.etree.ElementTree as ET

    from port.oplus import (
        _apply_a52sxq_device_info,
        _apply_a52sxq_identity,
        _clean_op15_overlays_and_features,
    )

    system_image = tmp_path / "system_image"
    system_root = system_image / "system"
    my_product = tmp_path / "my_product"
    my_manifest = tmp_path / "my_manifest"
    system_root.mkdir(parents=True)
    my_product.mkdir()
    my_manifest.mkdir()

    (system_root / "build.prop").write_text(
        "ro.oplus.display.screenhole.positon=569,40:647,118\n"
        "ro.vendor.oplus.market.name=一加 13T\n"
        "ro.product.model=PKX110\n"
    )
    (my_product / "build.prop").write_text(
        "ro.oplus.display.screenhole.positon=569,40:647,118\n"
    )
    (my_manifest / "build.prop").write_text(
        "ro.vendor.oplus.market.name=一加 13T\n"
    )
    permissions = my_product / "etc" / "permissions"
    permissions.mkdir(parents=True)
    (permissions / "oplus.product.features_audiox.xml").write_text(
        "<oplus-config>\n"
        '    <oplus-feature name="oplus.software.audio.audioeffect_support"/>\n'
        '    <oplus-feature name="oplus.software.audio.audiox_support"/>\n'
        "</oplus-config>\n"
    )
    (permissions / "oplus.product.feature_multimedia_unique.xml").write_text(
        "<oplus-config>\n"
        '    <oplus-feature name="oplus.software.audio.effect.combined"/>\n'
        '    <oplus-feature name="oplus.software.display.dynamic_fps_switch"/>\n'
        '    <oplus-feature name="oplus.software.display.refreshrate_default_smart" />\n'
        '    <oplus-feature name="oplus.software.display.resolution_switch_support" />\n'
        '    <oplus-feature name="oplus.software.app_resolution_switch" />\n'
        '    <oplus-feature name="oplus.software.display.resolution_switch_disableauto_support" />\n'
        "</oplus-config>\n"
    )
    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "my_product": str(my_product),
            "my_manifest": str(my_manifest),
        },
        image_files={},
        log=lambda message: None,
    )

    _clean_op15_overlays_and_features(ctx)
    _apply_a52sxq_device_info(ctx)
    _apply_a52sxq_identity(ctx)

    system_props = (system_root / "build.prop").read_text()
    my_product_props = (my_product / "build.prop").read_text()
    my_manifest_props = (my_manifest / "build.prop").read_text()
    all_props = system_props + my_product_props + my_manifest_props

    assert "ro.oplus.display.screenhole.positon=512,32:568,88" in system_props
    assert (
        "ro.oplus.display.screenhole.positon=512,32:568,88" in my_product_props
    )
    assert "ro.vendor.oplus.market.name=Galaxy A52s 5G" in system_props
    assert "ro.vendor.oplus.market.name=Galaxy A52s 5G" in my_manifest_props
    assert "ro.product.model=SM-A528B" in system_props
    assert "ro.product.oplus.cpuinfo=Snapdragon 778G 5G" in system_props
    assert "ro.product.cpuinfo=Snapdragon 778G 5G" in system_props
    assert "Qualcomm® Snapdragon" not in all_props
    assert "™" not in all_props
    assert "®" not in all_props
    assert "ro.product.backcamera=64MP + 12MP + 5MP + 5MP" in system_props
    assert "persist.oplus.display.vrr.adfr=0" in system_props
    assert "persist.oplus.display.vrr.adfr=0" in my_product_props
    assert "persist.oplus.display.vrr.adfr.ept=false" in system_props
    assert "persist.oplus.display.vrr.pdfr=0" in my_product_props
    assert "ro.surface_flinger.use_adpf_cpu_hint=true" in system_props
    assert (
        "ro.surface_flinger.enable_frame_rate_override=false"
        in my_product_props
    )
    assert "vendor.fingerprint.aidl.support=1" in system_props
    assert "vendor.fingerprint.aidl.support=1" in my_product_props
    assert "persist.sys.block.fingerprint=false" in system_props
    assert "persist.sys.block.fingerprint=false" in my_product_props
    assert "一加 13T" not in all_props
    assert "569,40:647,118" not in all_props

    def active_features(xml_path):
        tree = ET.parse(str(xml_path))
        return [
            el.attrib["name"]
            for el in tree.getroot().iter("oplus-feature")
        ]

    assert active_features(permissions / "oplus.product.features_audiox.xml") == []
    assert active_features(
        permissions / "oplus.product.feature_multimedia_unique.xml"
    ) == ["oplus.software.display.dynamic_fps_switch"]


def test_a52sxq_setprop_and_device_name():
    repo = Path(__file__).resolve().parents[1]
    rw_system = (
        repo / "device" / "a52sxq" / "rw-system-add.sh"
    ).read_text()
    a52sxq_block = rw_system.split(
        'if [ "$vendor_device" = "a52sxq" ]; then', 1
    )[1]
    a52sxq_block = a52sxq_block.split("\nfi", 1)[0]
    assert (
        "setprop persist.vendor.qcom.bluetooth.a2dp_offload_cap"
        in a52sxq_block
    )
    assert (
        "resetprop_phh persist.vendor.qcom.bluetooth.a2dp_offload_cap"
        not in a52sxq_block
    )
    assert "persist.sys.oplus.roundcorner.disable" not in a52sxq_block

    assert "setprop debug.stagefright.ccodec 4" in a52sxq_block
    assert "setprop debug.sf.enable_adpf_cpu_hint true" in a52sxq_block
    assert "setprop debug.sf.oplus_display_trace.enable 0" in a52sxq_block
    assert "setprop persist.oplus.display.vrr.adfr 0" in a52sxq_block
    assert "setprop persist.oplus.display.vrr.adfr.ept false" in a52sxq_block
    assert "setprop persist.oplus.display.vrr.pdfr 0" in a52sxq_block
    assert "setprop debug.sf.hwc.min.duration 1700000" in a52sxq_block
    assert "setprop debug.renderengine.backend skiaglthreaded" in a52sxq_block

    # SurfaceFlinger validateSysprops() aborts when duration-based offsets are
    # combined with the vendor's legacy phase offsets / backpressure override.
    assert "use_phase_offsets_as_durations" not in a52sxq_block
    assert "debug.sf.late.sf.duration" not in a52sxq_block
    assert "debug.sf.early.sf.duration" not in a52sxq_block
    assert "disable_backpressure" not in a52sxq_block

    system_prop = (
        repo / "device" / "a52sxq" / "system.prop"
    ).read_text()
    assert "debug.stagefright.ccodec=4" in system_prop
    assert "debug.sf.enable_adpf_cpu_hint=true" in system_prop
    assert "ro.surface_flinger.use_adpf_cpu_hint=true" in system_prop
    assert "dalvik.vm.systemservercompilerfilter=speed" in system_prop
    assert "debug.renderengine.backend=skiaglthreaded" in system_prop
    assert "debug.sf.hwc.min.duration=1700000" in system_prop
    # ro.bpf.kver_override is a 5.4-only BPF shim: it must never be a global
    # system.prop (6.12 would lie about its kernel version); it lives in the
    # 5.4-gated post-fs block of init.a52sxq.rc instead.
    assert "ro.bpf.kver_override" not in system_prop
    rc_text = (
        repo / "device" / "a52sxq" / "init" / "init.a52sxq.rc"
    ).read_text()
    bpf54 = rc_text.index(
        "on post-fs && property:ro.product.vendor.device=a52sxq && property:ro.kernel.version=5.4"
    )
    bpf612 = rc_text.index(
        "on post-fs && property:ro.product.vendor.device=a52sxq && property:ro.kernel.version=6.12"
    )
    block54 = rc_text[bpf54:bpf612]
    assert "setprop ro.bpf.kver_override 5.10.239" in block54
    assert "ro.bpf.kver_override" not in rc_text[bpf612:]
    assert "use_phase_offsets_as_durations" not in system_prop
    assert "debug.sf.late.sf.duration" not in system_prop
    assert "debug.sf.late.app.duration" not in system_prop
    assert "debug.sf.early.sf.duration" not in system_prop
    assert "debug.sf.earlyGl.sf.duration" not in system_prop
    assert "disable_backpressure" not in system_prop


def test_a52sxq_display_overlay_apk(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    apk = (
        repo
        / "device" / "a52sxq" / "overlay"
        / "A52sxqDisplayOverlay.apk"
    )
    assert apk.is_file(), (
        "A52sxqDisplayOverlay.apk missing from patches product/overlay"
    )

    build_tools = (
        Path.home() / "Library" / "Android" / "sdk" / "build-tools" / "37.0.0"
    )
    aapt2 = build_tools / "aapt2"
    apksigner = build_tools / "apksigner"
    if not aapt2.is_file() or not apksigner.is_file():
        pytest.skip("Android SDK build-tools 37.0.0 not available")

    xmltree = subprocess.run(
        [
            str(aapt2),
            "dump",
            "xmltree",
            str(apk),
            "--file",
            "AndroidManifest.xml",
        ],
        capture_output=True,
        text=True,
    )
    assert xmltree.returncode == 0
    manifest = xmltree.stdout
    assert 'package="android.frameworkres.overlay.display.a52sxq"' in manifest
    assert 'targetPackage(0x01010021)="android"' in manifest
    assert "isStatic(0x0101055a)=true" in manifest
    assert 'requiredSystemPropertyValue(0x01010566)="a52sxq"' in manifest

    resources = subprocess.run(
        [str(aapt2), "dump", "resources", str(apk)],
        capture_output=True,
        text=True,
    )
    assert resources.returncode == 0
    assert "dimen/status_bar_height_portrait" in resources.stdout
    assert "120.000000px" in resources.stdout
    assert "string/config_mainBuiltInDisplayCutout" in resources.stdout

    verify = subprocess.run(
        [str(apksigner), "verify", str(apk)], capture_output=True, text=True
    )
    assert verify.returncode == 0

    # assets.py copies patches/<sdk>/<rom>/product/* into partition_dirs["product"];
    # simulate that exact copy shape to prove it lands in product/overlay.
    product = tmp_path / "product"
    product.mkdir()
    src = apk.parent.parent
    fsops.cp_r(f"{src}/*", f"{product}/")
    installed = product / "overlay" / "A52sxqDisplayOverlay.apk"
    assert installed.is_file()
    assert installed.read_bytes() == apk.read_bytes()
    shutil.rmtree(product)


def test_config_json_minimal_stock_preserving_debloat():
    import json

    repo = Path(__file__).resolve().parents[1]
    config = json.loads(
        (repo / "device" / "a52sxq" / "config.json").read_text()
    )
    assert config["debloat"] == {
        "my_product": {"app": ["OplusCamera"]},
    }
    assert config.get("no_device_overlays") is True
    assert config.get("add_vendor_stuff") is True
    assert config.get("use_stock_init") is True


def test_edit_framework_removes_stale_prof(tmp_path):
    from port.oplus import _remove_stale_profiles

    jar = tmp_path / "services.jar"
    jar.write_bytes(b"jar")
    prof = tmp_path / "services.jar.prof"
    prof.write_bytes(b"prof")

    _remove_stale_profiles(str(jar))

    assert jar.exists()
    assert not prof.exists()

    repo = Path(__file__).resolve().parents[1]
    source = (repo / "port" / "oplus.py").read_text()
    assert (
        "if edit_framework(services_jar, edit_services, no_debug_info=True):"
        in source
    )
    assert "_remove_stale_profiles(services_jar)" in source
    assert (
        "if edit_framework(oplus_jar, edit_oplus, no_debug_info=True):"
        in source
    )
    assert "_remove_stale_profiles(oplus_jar)" in source

    framework_source = (
        repo / "port" / "core" / "framework.py"
    ).read_text()
    assert "-> bool:" in framework_source


def test_remove_stale_profiles_noop_without_prof(tmp_path):
    from port.oplus import _remove_stale_profiles

    jar = tmp_path / "oplus-services.jar"
    jar.write_bytes(b"jar")
    _remove_stale_profiles(str(jar))
    assert jar.exists()


def test_fix_oplus_opex_avbkey(tmp_path):
    from port.oplus import _fix_oplus_opex_avbkey

    system_image = tmp_path / "system_image"
    system_root = system_image / "system"
    (system_root / "bin").mkdir(parents=True)
    (system_root / "etc").mkdir(parents=True)
    vendor = tmp_path / "vendor"
    (vendor / "etc").mkdir(parents=True)
    (vendor / "etc" / "oplus_avb.pubkey").write_bytes(b"PUBKEY-DATA")

    original_init = (
        b"\x7fELFinit-header/vendor/etc/oplus_avb.pubkey\x00trailing-bytes"
    )
    init_path = system_root / "bin" / "init"
    init_path.write_bytes(original_init)

    messages = []
    ctx = PatchContext(
        partition_dirs={"system": str(system_image), "vendor": str(vendor)},
        image_files={},
        log=messages.append,
    )
    _fix_oplus_opex_avbkey(ctx)

    system_key = system_root / "etc" / "oplus_avb.pubkey"
    assert system_key.read_bytes() == b"PUBKEY-DATA"
    assert (system_key.stat().st_mode & 0o777) == 0o644

    patched = init_path.read_bytes()
    assert len(patched) == len(original_init)
    assert b"/system/etc/oplus_avb.pubkey" in patched
    assert b"/vendor/etc/oplus_avb.pubkey" not in patched
    assert patched.endswith(b"\x00trailing-bytes")
    assert any("Redirected OPEX avbkey" in message for message in messages)


def test_fix_oplus_opex_avbkey_noop_without_vendor_key(tmp_path):
    from port.oplus import _fix_oplus_opex_avbkey

    system_image = tmp_path / "system_image"
    system_root = system_image / "system"
    (system_root / "bin").mkdir(parents=True)
    init_path = system_root / "bin" / "init"
    init_path.write_bytes(b"header/vendor/etc/oplus_avb.pubkey\x00trailer")

    ctx = PatchContext(
        partition_dirs={"system": str(system_image)},
        image_files={},
        log=lambda message: None,
    )
    _fix_oplus_opex_avbkey(ctx)

    assert not (system_root / "etc" / "oplus_avb.pubkey").exists()
    assert (
        init_path.read_bytes()
        == b"header/vendor/etc/oplus_avb.pubkey\x00trailer"
    )


def test_block_fingerprint_stale_value_replaced(tmp_path):
    from port.oplus import _apply_a52sxq_device_info

    system_image = tmp_path / "system_image"
    system_root = system_image / "system"
    my_product = tmp_path / "my_product"
    system_root.mkdir(parents=True)
    my_product.mkdir()
    (system_root / "build.prop").write_text(
        "persist.sys.block.fingerprint=true\n"
    )
    (my_product / "build.prop").write_text(
        "persist.sys.block.fingerprint=true\n"
    )
    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "my_product": str(my_product),
        },
        image_files={},
        log=lambda message: None,
    )

    _apply_a52sxq_device_info(ctx)

    for prop_file in (system_root / "build.prop", my_product / "build.prop"):
        text = prop_file.read_text()
        assert "persist.sys.block.fingerprint=false" in text
        assert "persist.sys.block.fingerprint=true" not in text
        assert "vendor.fingerprint.aidl.support=1" in text


def test_patch_signature_permission_allowlist(tmp_path):
    from port.oplus import (
        _patch_signature_permission_allowlist,
    )

    smali_dir = (
        tmp_path
        / "com"
        / "android"
        / "server"
        / "permission"
        / "access"
        / "permission"
    )
    smali_dir.mkdir(parents=True)
    policy = smali_dir / "AppIdPermissionPolicy.smali"
    policy.write_text(
        ".class final Lcom/android/server/permission/access/permission/AppIdPermissionPolicy;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method private final shouldGrantPermissionBySignature("
        "Lcom/android/server/permission/access/MutateStateScope;"
        "Lcom/android/server/pm/pkg/PackageState;"
        "Lcom/android/server/permission/access/permission/Permission;)Z\n"
        "    .locals 3\n"
        "\n"
        "    const/4 v0, 0x0\n"
        "\n"
        "    return v0\n"
        ".end method\n"
    )

    assert _patch_signature_permission_allowlist(str(tmp_path)) is True
    text = policy.read_text()
    assert ":cond_a52_sig_allow" in text
    assert "->isSystem()Z" in text
    for package in (
        "com.android.nfc",
        "com.android.imsstack",
        "com.android.telephony.imsmedia",
        "com.google.android.iwlan",
    ):
        assert f'const-string v2, "{package}"' in text
    allowlist_start = text.index("->isSystem()Z")
    assert text.index(".locals 3") < allowlist_start
    assert "    const/4 v0, 0x0" in text

    # idempotent
    assert _patch_signature_permission_allowlist(str(tmp_path)) is False


def test_patch_signature_permission_allowlist_missing_file(tmp_path):
    from port.oplus import (
        _patch_signature_permission_allowlist,
    )

    assert _patch_signature_permission_allowlist(str(tmp_path)) is False


def test_install_a52sxq_ims_and_nfc(tmp_path):
    from port.oplus import _install_a52sxq_ims_and_nfc

    stock = tmp_path / "stock"
    ims_file = (
        stock / "ims" / "system_ext" / "priv-app" / "ImsStack" / "ImsStack.apk"
    )
    ims_file.parent.mkdir(parents=True)
    ims_file.write_bytes(b"ims-apk")
    nfc_root = stock / "nfc"
    (nfc_root / "priv-app" / "NfcNci").mkdir(parents=True)
    (nfc_root / "priv-app" / "NfcNci" / "NfcNci.apk").write_bytes(b"nfc-apk")
    (nfc_root / "lib64").mkdir()
    (nfc_root / "lib64" / "libnfc_nci_jni.so").write_bytes(b"jni")
    (nfc_root / "lib64" / "libnfc-nci.so").write_bytes(b"hal")
    (nfc_root / "etc" / "permissions").mkdir(parents=True)
    (nfc_root / "etc" / "permissions" / "com.android.nfc.xml").write_text(
        "<x/>"
    )
    (nfc_root / "etc" / "sysconfig").mkdir()
    (
        nfc_root
        / "etc"
        / "sysconfig"
        / "preinstalled-packages-com.android.nfc.xml"
    ).write_text("<y/>")

    system_image = tmp_path / "system_image"
    system_root = system_image / "system"
    system_ext = tmp_path / "system_ext"
    stale_nfc = system_root / "priv-app" / "NfcNci" / "oat"
    stale_nfc.mkdir(parents=True)
    (stale_nfc / "NfcNci.odex").write_bytes(b"stale")
    system_ext.mkdir()

    messages = []
    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "system_ext": str(system_ext),
        },
        image_files={},
        log=messages.append,
    )

    _install_a52sxq_ims_and_nfc(ctx, stock_root=str(stock))

    assert (
        system_ext / "priv-app" / "ImsStack" / "ImsStack.apk"
    ).read_bytes() == b"ims-apk"
    assert any("Installed a52sxq IMS stack" in m for m in messages)

    nfc_target = system_root / "priv-app" / "NfcNci"
    assert (nfc_target / "NfcNci.apk").read_bytes() == b"nfc-apk"
    assert not (nfc_target / "oat").exists(), "stale Oplus oat must be removed"
    assert (
        nfc_target / "lib" / "arm64" / "libnfc_nci_jni.so"
    ).read_bytes() == b"jni"
    assert (
        nfc_target / "lib" / "arm64" / "libnfc-nci.so"
    ).read_bytes() == b"hal"
    assert (system_root / "lib64" / "libnfc_nci_jni.so").read_bytes() == b"jni"
    assert (system_root / "lib64" / "libnfc-nci.so").read_bytes() == b"hal"
    assert (
        system_root / "etc" / "permissions" / "com.android.nfc.xml"
    ).read_text() == "<x/>"
    assert (
        system_root
        / "etc"
        / "sysconfig"
        / "preinstalled-packages-com.android.nfc.xml"
    ).read_text() == "<y/>"
    assert (nfc_target / "NfcNci.apk").stat().st_mode & 0o777 == 0o644
    assert any("Installed AOSP Android 17 NfcNci" in m for m in messages)


def test_install_a52sxq_ims_and_nfc_noop_without_stock(tmp_path):
    from port.oplus import _install_a52sxq_ims_and_nfc

    system_image = tmp_path / "system_image"
    (system_image / "system").mkdir(parents=True)
    ctx = PatchContext(
        partition_dirs={"system": str(system_image)},
        image_files={},
        log=lambda message: None,
    )
    _install_a52sxq_ims_and_nfc(ctx, stock_root=str(tmp_path / "missing"))


def test_a52sxq_stock_ims_nfc_files_exist():
    repo = Path(__file__).resolve().parents[1]
    stock = repo / "a52sxq_stock"
    if not stock.is_dir():
        pytest.skip("a52sxq_stock not present")
    assert (
        stock / "ims" / "system_ext" / "priv-app" / "ImsStack" / "ImsStack.apk"
    ).is_file()
    assert (
        stock
        / "ims"
        / "system_ext"
        / "priv-app"
        / "ImsMediaService"
        / "ImsMediaService.apk"
    ).is_file()
    assert (
        stock / "ims" / "system_ext" / "priv-app" / "Iwlan" / "Iwlan.apk"
    ).is_file()
    assert (stock / "nfc" / "priv-app" / "NfcNci" / "NfcNci.apk").is_file()
    assert (stock / "nfc" / "lib64" / "libnfc_nci_jni.so").is_file()
    assert (
        stock / "nfc" / "etc" / "permissions" / "com.android.nfc.xml"
    ).is_file()


def test_rw_system_preserves_ims_overlays_and_fingerprint_props():
    repo = Path(__file__).resolve().parents[1]
    rw_system = (
        repo / "device" / "a52sxq" / "rw-system-add.sh"
    ).read_text()

    overlay_loop = rw_system.split("for overlay in $vendor_overlays", 1)[1]
    overlay_loop = overlay_loop.split("done", 1)[0]
    assert '*"Ims"*' in overlay_loop

    a52sxq_block = rw_system.split(
        'if [ "$vendor_device" = "a52sxq" ]; then', 1
    )[1]
    a52sxq_block = a52sxq_block.split("\nfi", 1)[0]
    assert "setprop vendor.fingerprint.aidl.support 1" in a52sxq_block
    assert "setprop persist.sys.block.fingerprint false" in a52sxq_block

    system_prop = (
        repo / "device" / "a52sxq" / "system.prop"
    ).read_text()
    assert "vendor.fingerprint.aidl.support=1" in system_prop
    assert "persist.sys.block.fingerprint=false" in system_prop


def test_fix_oplus_opex_avbkey_patches_all_three_targets(tmp_path):
    from port.oplus import _fix_oplus_opex_avbkey

    system_image = tmp_path / "system_image"
    system_root = system_image / "system"
    (system_root / "bin").mkdir(parents=True)
    (system_root / "etc").mkdir(parents=True)
    system_ext = tmp_path / "system_ext"
    (system_ext / "lib64").mkdir(parents=True)
    (system_ext / "bin").mkdir()
    vendor = tmp_path / "vendor"
    (vendor / "etc").mkdir(parents=True)
    (vendor / "etc" / "oplus_avb.pubkey").write_bytes(b"KEY")

    key = b"/vendor/etc/oplus_avb.pubkey"
    for target in (
        system_root / "bin" / "init",
        system_ext / "lib64" / "libopex.so",
        system_ext / "bin" / "cotad",
    ):
        target.write_bytes(b"AA" + key + b"ZZ")

    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "vendor": str(vendor),
            "system_ext": str(system_ext),
        },
        image_files={},
        log=lambda message: None,
    )
    _fix_oplus_opex_avbkey(ctx)

    for target in (
        system_root / "bin" / "init",
        system_ext / "lib64" / "libopex.so",
        system_ext / "bin" / "cotad",
    ):
        data = target.read_bytes()
        assert data == b"AA/system/etc/oplus_avb.pubkeyZZ"

    # symlinked targets are skipped (never written through)
    backing = tmp_path / "backing-cotad"
    backing.write_bytes(b"AA" + key + b"ZZ")
    link = system_ext / "bin" / "cotad"
    link.unlink()
    link.symlink_to(backing)
    _fix_oplus_opex_avbkey(ctx)
    assert link.is_symlink()
    assert backing.read_bytes() == b"AA" + key + b"ZZ", (
        "write-through to symlinked file must not happen"
    )


def test_patch_shared_uid_allowlist(tmp_path):
    from port.oplus import _patch_shared_uid_allowlist

    smali_dir = tmp_path / "com" / "android" / "server" / "pm"
    smali_dir.mkdir(parents=True)
    utils = smali_dir / "PackageManagerServiceUtils.smali"
    utils.write_text(
        ".class public final Lcom/android/server/pm/PackageManagerServiceUtils;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public static canJoinSharedUserId("
        "Ljava/lang/String;Landroid/content/pm/SigningDetails;"
        "Lcom/android/server/pm/SharedUserSetting;I)Z\n"
        "    .locals 10\n"
        "\n"
        "    const/4 v0, 0x0\n"
        "\n"
        "    return v0\n"
        ".end method\n"
    )

    assert _patch_shared_uid_allowlist(str(tmp_path)) is True
    text = utils.read_text()
    assert ":cond_a52_uid_allow" in text
    assert "if-eqz p2, :cond_a52_uid_orig" in text
    assert "if-eqz p0, :cond_a52_uid_orig" in text
    assert (
        "iget-object v0, p2, Lcom/android/server/pm/SharedUserSetting;->name:Ljava/lang/String;"
        in text
    )
    assert 'const-string v1, "com.android.telephony.imsmedia"' in text
    assert 'const-string v1, "android.uid.phone"' in text
    assert 'const-string v1, "com.google.android.iwlan"' in text
    assert 'const-string v1, "android.uid.system"' in text
    assert 'const-string v1, "co.aospa.sense"' in text
    # original body preserved after the injection
    assert "    const/4 v0, 0x0" in text
    # p3 is not used for gating
    assert (
        "if-eq p3"
        not in text.split(":cond_a52_uid_orig")[0].split(".locals")[1]
    )

    reconcile_dir = tmp_path / "com" / "android" / "server" / "pm"
    reconcile = reconcile_dir / "ReconcilePackageUtils.smali"
    reconcile.write_text(
        ".class public final Lcom/android/server/pm/ReconcilePackageUtils;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public static reconcilePackages()V\n"
        "    .locals 30\n\n"
        "    :cond_23\n"
        "    const/4 v1, 0x1\n\n"
        "    iget-object v2, v10, Lcom/android/server/pm/SharedUserSetting;->signatures:Lcom/android/server/pm/PackageSignatures;\n\n"
        "    invoke-interface {v6}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->getSigningDetails()Landroid/content/pm/SigningDetails;\n\n"
        "    move-result-object v7\n\n"
        "    iput-object v7, v2, Lcom/android/server/pm/PackageSignatures;->mSigningDetails:Landroid/content/pm/SigningDetails;\n\n"
        "    move/from16 v28, v1\n\n"
        "    goto :goto_15\n\n"
        "    :cond_24\n"
        "    move-object/from16 v19, v1\n\n"
        "    :goto_15\n"
        "    return-void\n"
        ".end method\n"
    )
    utils.write_text(
        ".class public final Lcom/android/server/pm/PackageManagerServiceUtils;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public static canJoinSharedUserId("
        "Ljava/lang/String;Landroid/content/pm/SigningDetails;"
        "Lcom/android/server/pm/SharedUserSetting;I)Z\n"
        "    .locals 10\n\n"
        "    const/4 v0, 0x0\n\n"
        "    return v0\n"
        ".end method\n"
    )

    assert _patch_shared_uid_allowlist(str(tmp_path)) is True
    rtext = reconcile.read_text()
    assert ":cond_a52_keep_sig" in rtext
    assert "->getPackageName()Ljava/lang/String;" in rtext
    assert 'const-string v2, "com.android.telephony.imsmedia"' in rtext
    assert 'const-string v2, "com.google.android.iwlan"' in rtext
    assert 'const-string v2, "co.aospa.sense"' in rtext
    assert rtext.count("if-nez v2, :goto_15") == 3
    # original overwrite body preserved after the guard
    keep_pos = rtext.index(":cond_a52_keep_sig")
    assert (
        "iput-object v7, v2, Lcom/android/server/pm/PackageSignatures;->mSigningDetails"
        in rtext[keep_pos:]
    )
    # guard injected before the original const/4 v1 body
    assert rtext.index("if-nez v2, :goto_15") < keep_pos

    assert _patch_shared_uid_allowlist(str(tmp_path)) is False


def test_a52sxq_vops_error_before_queue(tmp_path):
    from port.oplus import _patch_a52sxq_vops_query
    path = tmp_path / 'smali/com/oplus/ims/impl/OplusImsHal.smali'
    path.parent.mkdir(parents=True)
    other = '.method public unrelated()V\n    .locals 0\n    return-void\n.end method\n'
    path.write_text('.method public queryVopsStatus(Landroid/os/Message;)V\n    .locals 1\n    invoke-direct {p0, v0}, Lcom/oplus/ims/impl/OplusImsHal;->queueRequest(Lcom/oplus/ims/impl/IFRequest;)V\n    return-void\n.end method\n' + other)
    assert _patch_a52sxq_vops_query(str(tmp_path))
    text = path.read_text()
    assert text.endswith(other) and 'queueRequest' not in text
    assert 'if-eqz p1, :done' in text and 'RADIO_NOT_AVAILABLE' in text
    assert text.count('->sendToTarget()V') == 1
    assert text.index('->forMessage(') < text.index('->sendToTarget')
    assert not _patch_a52sxq_vops_query(str(tmp_path))


def test_patch_a52sxq_carrier_config(tmp_path):
    from port.oplus import _patch_a52sxq_carrier_config

    my_region = tmp_path / "my_region"
    config_dir = my_region / "etc" / "extension"
    config_dir.mkdir(parents=True)
    config = config_dir / "oplus_carrier_config.xml"
    config.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<carrier_config>\n'
        '    <boolean name="world_phone_bool" value="true"/>\n'
        '\t<string name="gps.supl_host">supl.bd-caict.com</string>\n'
        "</carrier_config>\n"
    )
    messages = []
    ctx = PatchContext(
        partition_dirs={
            "system": str(tmp_path / "system_image"),
            "my_region": str(my_region),
        },
        image_files={},
        log=messages.append,
    )

    _patch_a52sxq_carrier_config(ctx)
    text = config.read_text()
    # carrier_ussd_method_int=1 (USSD_OVER_IMS_PREFERRED): IMS-capable
    # carriers use IMS first; CS-only carriers fall back via the patched
    # ImsPhoneCallTracker silent redial (_patch_a52sxq_ims_ussd_fallback).
    assert '<int name="carrier_ussd_method_int" value="1"/>' in text
    assert (
        '<boolean name="carrier_volte_available_bool" value="true"/>' in text
    )
    assert (
        '<boolean name="carrier_wfc_ims_available_bool" value="true"/>' in text
    )
    assert "world_phone_bool" in text
    assert text.index("carrier_volte_available_bool") < text.index(
        "</carrier_config>"
    )
    assert any("VoLTE/WFC carrier config defaults" in m for m in messages)

    # CN donor SUPL host stripped so AOSP supl.google.com + per-carrier
    # overrides apply; unrelated entries preserved.
    assert "supl.bd-caict.com" not in text
    assert "gps.supl_host" not in text

    # idempotent
    before = config.read_text()
    _patch_a52sxq_carrier_config(ctx)
    assert config.read_text() == before
    assert config.read_text().count("carrier_volte_available_bool") == 1

    # already fully patched except a leftover SUPL line (reuse-cache trees):
    # the file must still be rewritten for the strip alone.
    config.write_text(before.replace(
        "</carrier_config>",
        '\t<string name="gps.supl_host">supl.bd-caict.com</string>\n</carrier_config>',
        1,
    ))
    _patch_a52sxq_carrier_config(ctx)
    restripped = config.read_text()
    assert "supl.bd-caict.com" not in restripped
    assert restripped == before
    # second run is a true no-op
    _patch_a52sxq_carrier_config(ctx)
    assert config.read_text() == before

    # a non-CAICT SUPL host (someone else's override) is never touched
    config.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<carrier_config>\n'
        '    <boolean name="world_phone_bool" value="true"/>\n'
        '\t<string name="gps.supl_host">supl.example.com</string>\n'
        "</carrier_config>\n"
    )
    _patch_a52sxq_carrier_config(ctx)
    assert "supl.example.com" in config.read_text()


def test_patch_a52sxq_carrier_config_noop_without_partition(tmp_path):
    from port.oplus import _patch_a52sxq_carrier_config

    ctx = PatchContext(
        partition_dirs={"system": str(tmp_path)},
        image_files={},
        log=lambda message: None,
    )
    _patch_a52sxq_carrier_config(ctx)


def test_patch_a52sxq_udfps_bridge(tmp_path):
    from port.oplus import _patch_a52sxq_udfps_bridge

    aidl_dir = (
        tmp_path
        / "com"
        / "android"
        / "server"
        / "biometrics"
        / "sensors"
        / "fingerprint"
        / "aidl"
    )
    aidl_dir.mkdir(parents=True)
    cls = "Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;"
    provider = aidl_dir / "FingerprintServiceProviderExtImpl.smali"
    provider.write_text(
        f".class public {cls[:-1]};\n.super Ljava/lang/Object;\n\n"
        f".method public onSystemReady()V\n    .locals 2\n\n    return-void\n.end method\n\n"
        f".method public enrollPreOperation(Landroid/os/IBinder;Ljava/lang/String;I)V\n"
        f"    .locals 2\n\n    return-void\n.end method\n\n"
        f".method public authPreOperation(Landroid/os/IBinder;Ljava/lang/String;)V\n"
        f"    .locals 2\n\n    return-void\n.end method\n\n"
        f".method public closeFingerKeymodeIfOpen()V\n    .locals 4\n\n"
        f"    const/4 v0, 0x0\n\n    return-void\n.end method\n\n"
        f".method public handleOnPointerDown()Z\n    .locals 5\n\n"
        f"    iput-boolean v0, p0, {cls}->mIsTouchDownState:Z\n\n"
        f"    const/4 v0, 0x0\n\n    return v0\n.end method\n\n"
        f".method public handleOnPointerUp()Z\n    .locals 5\n\n"
        f"    move-result-object v1\n\n"
        f"    const/4 v0, 0x0\n\n    return v0\n.end method\n\n"
        f".method public getEnrollmentTotalTimes(I)I\n    .locals 2\n\n"
        f"    const/4 v0, 0x0\n\n    return v0\n.end method\n\n"
        f".method public handleCancelAuthentication(ILandroid/os/IBinder;)V\n    .locals 5\n\n    return-void\n.end method\n\n"
        f".method public handleCancelEnrollment(ILandroid/os/IBinder;)V\n    .locals 5\n\n    return-void\n.end method\n\n"
        f".method public handleOnEnrollment(Landroid/hardware/fingerprint/Fingerprint;I)V\n"
        f"    .locals 8\n\n    return-void\n.end method\n\n"
        f".method public onAuthenticated(IIILjava/util/ArrayList;)Z\n    .locals 16\n\n    const/4 v0, 0x0\n    return v0\n.end method\n\n"
    )
    helper_dir = (
        tmp_path
        / "com"
        / "android"
        / "server"
        / "biometrics"
        / "sensors"
        / "fingerprint"
    )
    udfps = helper_dir / "UdfpsHelperExtImpl.smali"
    udfps.write_text(
        ".class public Lcom/android/server/biometrics/sensors/fingerprint/UdfpsHelperExtImpl;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method private synthetic lambda$writeLcdHighLightPath$0(I)V\n"
        "    .locals 4\n\n"
        "    invoke-static {v0, p1}, Lcom/android/server/display/util/OplusDisplayPanelFeatureHelper;->setDisplayPanelFeatureValue(II)V\n\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_udfps_bridge(str(tmp_path)) is True

    helper_smali = aidl_dir / "A52sxqUdfpsHelper.smali"
    runnable_smali = aidl_dir / "A52sxqUdfpsHelper$1.smali"
    assert helper_smali.is_file()
    assert runnable_smali.is_file()
    helper_text = helper_smali.read_text()
    assert "/sys/class/lcd/panel/mask_brightness" in helper_text
    assert "writeMaskEnrollValue()V" in helper_text
    assert "writeMaskBrightnessZero()V" in helper_text
    assert "onPointerEvent(Landroid/view/MotionEvent;)V" in helper_text
    assert "ensureRegistered" in helper_text
    # Kernel/PixelOS FOD level, no SurfaceFlinger dim layer (the kernel adds
    # its own once libdrm_fod tags the plane), both ColorOS icons faded.
    assert '"331"' in helper_text
    assert '"486"' not in helper_text
    assert "A52sOpticalDim" not in helper_text
    assert 'const-string v6, " OnScreenFingerprint"' in helper_text
    assert "0x400000933L" in helper_text
    assert ".method public static onEnrollStart()V" in helper_text
    assert "onUdfpsUiEvent" in helper_text
    assert "registerPointerEventListener" in helper_text
    assert (
        "Lcom/android/server/LocalServices;->getService(Ljava/lang/Class;)Ljava/lang/Object;"
        in helper_text
    )
    assert "Lcom/android/server/wm/WindowManagerInternal;" in helper_text
    assert '"this$0"' in helper_text
    assert "Ljava/lang/reflect/Field;->setAccessible(Z)V" in helper_text
    assert (
        "Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;"
        in helper_text
    )
    assert "ensureRegistered: no WindowManagerFuncs" in helper_text

    runnable_text = runnable_smali.read_text()
    assert "->dispatchTouchDown()V" in runnable_text
    assert "->dispatchTouchUp()V" in runnable_text
    assert (
        "Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I"
        in runnable_text
    )

    text = provider.read_text()
    assert text.count("A52sxqUdfpsHelper;->ensureRegistered") == 4
    # keyguard auth returns before the provider's authPreOperation(), so the
    # helper must also register from closeFingerKeymodeIfOpen()
    close = text[text.index(".method public closeFingerKeymodeIfOpen()V"):]
    close = close[: close.index(".end method")]
    assert "->ensureRegistered(" in close
    assert "    .locals 4\n" in close
    pre = text[text.index(".method public enrollPreOperation"):]
    pre = pre[: pre.index(".end method")]
    assert pre.index("->ensureRegistered(") < pre.index("A52sxqUdfpsHelper;->onEnrollStart()V")
    assert text.count("A52sxqUdfpsHelper;->onEnrollStart()V") == 1
    assert (
        "invoke-static {v2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->onHalPointerDown"
        in text
    )
    assert (
        "invoke-static {v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->onHalPointerUp"
        in text
    )

    # enrollment total times: return 20 for udfps_optical before the Oplus cmd
    assert "cond_a52sxq_total_orig" in text
    assert "const/16 v0, 0x14" in text
    total_start = text.index(".method public getEnrollmentTotalTimes(I)I")
    total_end = text.index(".end method", total_start)
    total_body = text[total_start:total_end]
    assert total_body.index("ro.vendor.fingerprint.type") < total_body.index(
        "return v0"
    )

    # forceCleanup injected into both cancel handlers + enroll completion
    assert "A52sxqUdfpsHelper;->forceCleanup()V" in text
    assert "cond_a52sxq_no_done" in text
    assert text.count("A52sxqUdfpsHelper;->forceCleanup()V") == 3
    enroll_start = text.index(
        ".method public handleOnEnrollment(Landroid/hardware/fingerprint/Fingerprint;I)V"
    )
    enroll_end = text.index(".end method", enroll_start)
    assert "if-nez p2, :cond_a52sxq_no_done" in text[enroll_start:enroll_end]

    # the writeLcdHighLightPath lambda hook must NOT be installed: the helper
    # state machine is the sole mask_brightness owner
    udfps_text = udfps.read_text()
    assert "A52sxqUdfpsHelper;->writeMaskBrightness" not in udfps_text

    # helper contains forceCleanup
    assert "forceCleanup()V" in helper_text

    # A52sxqFodWake smali installed next to the helper (generated sources)
    wake_smali = aidl_dir / "A52sxqFodWake.smali"
    assert wake_smali.is_file()
    wake_text = wake_smali.read_text()
    assert "Landroid/system/Os;->poll" in wake_text
    assert "generation:I" in wake_text
    assert "->wakeUp(JILjava/lang/String;)V" in wake_text
    assert "fod_pressed" in wake_text
    assert "EINTR" in wake_text
    assert "->claimFodTouch(Z)Z" in wake_text
    assert "monitor-enter" in wake_text

    # the wake thread is started exactly once from ensureRegistered
    assert helper_text.count("A52sxqFodWake;-><init>") == 1
    assert helper_text.count("Ljava/lang/Thread;->start()V") == 1

    # keyguardClient only matches the SystemUI authentication client:
    # enrollment clients are a different class and can never qualify
    kc_start = helper_text.index(".method final keyguardClient()Ljava/lang/Object;")
    kc_end = helper_text.index(".end method", kc_start)
    kc_body = helper_text[kc_start:kc_end]
    assert "instance-of v1, v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintAuthenticationClient;" in kc_body
    assert '"com.android.systemui"' in kc_body
    assert "->getOwnerString()Ljava/lang/String;" in kc_body
    assert "EnrollClient" not in kc_body
    # no dispatch path for enrolment: dispatchFodTouch is only reachable
    # through keyguardClient, which enrolment can never satisfy
    assert ".method final dispatchFodTouch(Z)V" in helper_text
    assert ".method final claimFodTouch(Z)Z" in helper_text
    assert "monitor-enter p0" in helper_text
    assert "->clearFodTouch" not in helper_text
    assert "->fodTouch" not in helper_text
    assert "mFodTouch:Z" in helper_text

    # successful authentication triggers client-independent illumination
    # cleanup exactly once, in addition to the 3 cancel/enroll forceCleanup
    # hooks, and survives a second patch pass unchanged
    assert text.count("->cleanupAuthentication(Lcom/android/server/biometrics/sensors/BiometricScheduler;)V") == 1
    assert ":cond_a52sxq_auth_not_done" in text
    assert "if-eqz p2, :cond_a52sxq_auth_not_done" in text
    assert "move-object/from16 v0, p0" in text
    # exactly the 3 cancel/enroll forceCleanup hooks in the provider; the
    # auth path goes through cleanupAuthentication instead
    assert text.count("->forceCleanup()V") == 3

    # helper exposes the auth cleanup and lost-client cleanup paths
    assert "cleanupAuthentication(Lcom/android/server/biometrics/sensors/BiometricScheduler;)V" in helper_text
    assert ".method final cleanupLostFodClient()V" in helper_text
    lost = helper_text.split(".method final cleanupLostFodClient()V", 1)[1]
    assert "if-nez v0, :done" in lost.split(".end method", 1)[0]

    # wake finish dispatches release to the same client and falls back to
    # illumination-only cleanup for a replacement or retired client
    assert "->dispatchFodTouch(Z)V" in wake_text
    assert "->cleanupLostFodClient()V" in wake_text
    assert "->forceCleanup()V" in wake_text

    # fod_pressed resolves through the tsp symlink to the i2c touchscreen
    # input node labeled sysfs_power_writable; read-only for system_server
    repo = Path(__file__).resolve().parents[1]
    cil = (repo / "device/a52sxq/sepolicy/a52sxq_boot_avcs.cil").read_text()
    assert not any(line.lstrip().startswith("#") for line in cil.splitlines())
    assert "(allow system_server sysfs_power_writable (file (getattr open read)))" in cil
    assert "sysfs_power_writable (file" in cil
    assert "(allow system_server sysfs_power_writable (file (write" not in cil
    assert "(allow system_server sysfs_sec_touchscreen" not in cil

    # idempotent
    assert _patch_a52sxq_udfps_bridge(str(tmp_path)) is False


def test_optical_udfps_props_and_feature_xml(tmp_path):
    from port.oplus import _apply_a52sxq_device_info

    repo = Path(__file__).resolve().parents[1]
    system_prop = (
        repo / "device" / "a52sxq" / "system.prop"
    ).read_text()
    assert "persist.vendor.fingerprint.sensor_type=optical" in system_prop
    assert "persist.vendor.fingerprint.optical.iconlocation=263" in system_prop
    assert "persist.vendor.fingerprint.optical.iconsize=238" in system_prop

    rw_system = (
        repo / "device" / "a52sxq" / "rw-system-add.sh"
    ).read_text()
    a52sxq_block = rw_system.split(
        'if [ "$vendor_device" = "a52sxq" ]; then', 1
    )[1]
    a52sxq_block = a52sxq_block.split("\nfi", 1)[0]
    assert (
        "setprop persist.vendor.fingerprint.sensor_type optical"
        in a52sxq_block
    )
    assert (
        "setprop persist.vendor.fingerprint.optical.iconlocation 263"
        in a52sxq_block
    )
    assert (
        "setprop persist.vendor.fingerprint.optical.iconsize 238"
        in a52sxq_block
    )

    system_image = tmp_path / "system_image"
    system_root = system_image / "system"
    my_product = tmp_path / "my_product"
    system_root.mkdir(parents=True)
    my_product.mkdir()
    (system_root / "build.prop").write_text("")
    (my_product / "build.prop").write_text("")
    features_dir = my_product / "etc" / "permissions"
    features_dir.mkdir(parents=True)
    features_xml = features_dir / "com.oppo.features_allnet_android.xml"
    features_xml.write_text(
        "<permissions>\n"
        '    <feature name="oppo.back.touch.fingerprint.sensor" />\n'
        '    <feature name="oppo.some.other.feature" />\n'
        "</permissions>\n"
    )
    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "my_product": str(my_product),
        },
        image_files={},
        log=lambda message: None,
    )
    _apply_a52sxq_device_info(ctx)

    props = (system_root / "build.prop").read_text()
    assert "persist.vendor.fingerprint.sensor_type=optical" in props
    assert "persist.vendor.fingerprint.optical.iconlocation=263" in props
    assert "persist.vendor.fingerprint.optical.iconsize=238" in props
    my_props = (my_product / "build.prop").read_text()
    assert "persist.vendor.fingerprint.sensor_type=optical" in my_props

    xml = features_xml.read_text()
    assert "oppo.back.touch.fingerprint.sensor" not in xml
    assert "oppo.some.other.feature" in xml


def test_udfps_mask_writer_is_argument_free():
    repo = Path(__file__).resolve().parents[1]
    source = (repo / "port" / "hardware.py").read_text()
    start = source.index(".method private static writeMaskEnrollValue()V")
    end = source.index(".end method", start)
    method = source[start:end]

    # The enrol value is baked into the callee. The call sites sit inside
    # showIllumination()/hideIlluminationLocked() where spanning registers are
    # still live; loading a constant into one of them produced a VerifyError
    # that took system_server down.
    assert 'const-string v1, "331"' in method
    assert "p0" not in method
    assert ".locals 3" in method

    zero_start = source.index(".method private static writeMaskBrightnessZero()V")
    zero_method = source[zero_start : source.index(".end method", zero_start)]
    assert 'const-string v0, "0"' in zero_method

    # no call site passes a register into the writer
    assert "writeMaskBrightness(I)V" not in source
    assert "invoke-static {v0}, " + (
        "Lcom/android/server/biometrics/sensors/fingerprint/aidl/"
        "A52sxqUdfpsHelper;->writeMaskEnrollValue()V"
    ) not in source


def test_a52sxq_identity_is_samsung(tmp_path):
    from port.oplus import _apply_a52sxq_identity

    system_root = tmp_path / "system_image" / "system"
    product = tmp_path / "product" / "etc"
    vendor = tmp_path / "vendor"
    for d in (system_root, product, vendor):
        d.mkdir(parents=True)
    donor = "OnePlus/CPH2747/OP611FL1:17/CP2A.260605.016/B.R4T3:user/release-keys"
    (system_root / "build.prop").write_text(
        "ro.product.brand=OnePlus\n"
        "ro.product.system.brand=OnePlus\n"
        "ro.product.system.model=CPH2747\n"
        f"ro.system.build.fingerprint={donor}\n"
        "ro.build.display.id=CPH2747_17.0.2.300(EX01)\n"
    )
    (product / "build.prop").write_text(
        "ro.product.product.manufacturer=OnePlus\n"
        f"ro.product.build.fingerprint={donor}\n"
    )
    (vendor / "build.prop").write_text("ro.product.vendor.brand=samsung\n")
    ctx = PatchContext(
        partition_dirs={
            "system": str(tmp_path / "system_image"),
            "product": str(tmp_path / "product"),
            "vendor": str(vendor),
        },
        image_files={},
        log=lambda message: None,
    )
    _apply_a52sxq_identity(ctx)
    lines = (system_root / "build.prop").read_text().splitlines()
    for line in (
        "ro.product.brand=samsung",
        "ro.product.model=SM-A528B",
        "ro.product.system.brand=samsung",
        "ro.product.system.model=SM-A528B",
        # donor build number stays, so an update changes the fingerprint
        "ro.system.build.fingerprint=samsung/a52sxqxx/a52sxq:17/"
        "CP2A.260605.016/B.R4T3:user/release-keys",
        # ColorOS version stays the donor's
        "ro.build.display.id=CPH2747_17.0.2.300(EX01)",
    ):
        assert lines.count(line) == 1, line
    assert "OnePlus" not in (product / "build.prop").read_text()
    assert (vendor / "build.prop").read_text() == "ro.product.vendor.brand=samsung\n"


def test_a52sxq_oplus_brand_hook(tmp_path):
    from port.oplus import _oplus_brand_smali, _patch_a52sxq_oplus_brand

    app = tmp_path / "android" / "app"
    osd = tmp_path / "android" / "os"
    app.mkdir(parents=True)
    osd.mkdir(parents=True)
    with pytest.raises(RuntimeError, match="framework.jar lacks"):
        _patch_a52sxq_oplus_brand(str(tmp_path))

    (osd / "Build.smali").write_text(
        ".class public Landroid/os/Build;\n"
        ".field public static final whitelist BRAND:Ljava/lang/String;\n"
        ".field public static final whitelist MANUFACTURER:Ljava/lang/String;\n"
        ".field public static final whitelist MODEL:Ljava/lang/String;\n"
    )
    getter = (
        ".method public static greylist get({})Ljava/lang/String;\n"
        "    .locals 1\n\n    const-string v0, \"\"\n\n"
        "    return-object v0\n.end method\n\n"
    )
    string = "Ljava/lang/String;"
    (osd / "SystemProperties.smali").write_text(
        ".class public Landroid/os/SystemProperties;\n"
        + getter.format(string)
        + getter.format(string * 2)
    )
    thread = app / "ActivityThread.smali"
    thread.write_text(
        ".class public Landroid/app/ActivityThread;\n"
        ".method private blacklist handleBindApplication("
        "Landroid/app/ActivityThread$AppBindData;)V\n"
        "    .locals 30\n\n    return-void\n.end method\n\n"
        ".method public static greylist systemMain()Landroid/app/ActivityThread;\n"
        "    .locals 1\n\n    const/4 v0, 0x0\n\n"
        "    return-object v0\n.end method\n"
    )
    assert _patch_a52sxq_oplus_brand(str(tmp_path)) is True
    build = (osd / "Build.smali").read_text()
    assert "static whitelist BRAND" in build
    assert "static whitelist MANUFACTURER" in build
    assert "static final whitelist MODEL" in build
    text = thread.read_text()
    assert "PortOplusBrand;->bind(" in text
    assert "PortOplusBrand;->enable()V" in text
    assert (osd / "SystemProperties.smali").read_text().count(
        "PortOplusBrand;->apply("
    ) == 2
    helper = (app / "PortOplusBrand.smali").read_text()
    assert helper == _oplus_brand_smali()
    assert '"com.oplus."' in helper and '"com.google.' not in helper
    assert _patch_a52sxq_oplus_brand(str(tmp_path)) is False


def test_install_a52sxq_ringtones(tmp_path):
    from port.oplus import _install_a52sxq_ringtones

    my_product = tmp_path / "my_product"
    source_root = (
        my_product / "res" / "audio" / "haptic_ringtone" / "output170HZ"
    )
    for category in ("ringtones", "notifications"):
        (source_root / category).mkdir(parents=True)
        (source_root / category / f"Test{category}.ogg").write_bytes(b"ogg")
    (source_root / "ringtones" / "not-a-tone.txt").write_text("skip")

    product = tmp_path / "product"
    my_stock = tmp_path / "my_stock"
    product.mkdir()
    my_stock.mkdir()
    messages = []
    ctx = PatchContext(
        partition_dirs={
            "system": str(tmp_path / "system_image"),
            "my_product": str(my_product),
            "product": str(product),
            "my_stock": str(my_stock),
        },
        image_files={},
        log=messages.append,
    )

    _install_a52sxq_ringtones(ctx)

    # MediaProvider scans both partitions: one copy only, or tones list twice.
    assert not (product / "media").exists()
    for partition in (my_stock,):
        ringtone = (
            partition / "media" / "audio" / "ringtones" / "Testringtones.ogg"
        )
        notif = (
            partition
            / "media"
            / "audio"
            / "notifications"
            / "Testnotifications.ogg"
        )
        assert ringtone.read_bytes() == b"ogg"
        assert notif.read_bytes() == b"ogg"
        assert (ringtone.stat().st_mode & 0o777) == 0o644
        assert not (
            partition / "media" / "audio" / "ringtones" / "not-a-tone.txt"
        ).exists()
    assert any("ringtone" in m for m in messages)


def test_install_a52sxq_ringtones_oneplus15(tmp_path):
    """The OnePlus 15 has no output170HZ and no default alarm in alarms/."""
    from port.oplus import _install_a52sxq_ringtones

    parts = {n: tmp_path / n for n in ("my_product", "product", "my_stock")}
    haptic = parts["my_product"] / "res/audio/haptic_ringtone"
    (haptic / "output122HZ").mkdir(parents=True)
    parts["product"].mkdir()
    parts["my_stock"].mkdir()
    (parts["my_stock"] / "build.prop").write_text(
        "ro.config.alarm_alert=Cloudscape.ogg\n"
    )
    ctx = PatchContext(
        partition_dirs={k: str(v) for k, v in parts.items()},
        image_files={},
        log=lambda _: None,
    )
    with pytest.raises(RuntimeError, match="no known ringtone set"):
        _install_a52sxq_ringtones(ctx)

    (haptic / "output130HZ" / "ringtones").mkdir(parents=True)
    (haptic / "output130HZ/ringtones/Cloudscape.ogg").write_bytes(b"130")
    _install_a52sxq_ringtones(ctx)
    assert not (parts["product"] / "media").exists()
    for part in ("my_stock",):
        audio = parts[part] / "media" / "audio"
        assert (audio / "ringtones/Cloudscape.ogg").read_bytes() == b"130"
        assert (audio / "alarms/Cloudscape.ogg").read_bytes() == b"130"


def test_install_a52sxq_ringtones_noop_without_source(tmp_path):
    from port.oplus import _install_a52sxq_ringtones

    ctx = PatchContext(
        partition_dirs={"system": str(tmp_path)},
        image_files={},
        log=lambda message: None,
    )
    _install_a52sxq_ringtones(ctx)


def test_blur_props():
    repo = Path(__file__).resolve().parents[1]
    system_prop = (
        repo / "device" / "a52sxq" / "system.prop"
    ).read_text()
    assert "debug.renderengine.blur_algorithm=kawase" in system_prop
    assert "debug.backdrop.blur.cache.frames=3" in system_prop
    assert "debug.sf.unidraw.blur_throttle_ms=16" in system_prop

    rw_system = (
        repo / "device" / "a52sxq" / "rw-system-add.sh"
    ).read_text()
    a52sxq_block = rw_system.split(
        'if [ "$vendor_device" = "a52sxq" ]; then', 1
    )[1]
    a52sxq_block = a52sxq_block.split("\nfi", 1)[0]
    assert "setprop debug.renderengine.blur_algorithm kawase" in a52sxq_block
    assert "setprop debug.backdrop.blur.cache.frames 3" in a52sxq_block


def test_patch_a52sxq_carrier_config_qos_keys(tmp_path):
    from port.oplus import _patch_a52sxq_carrier_config

    my_region = tmp_path / "my_region"
    config_dir = my_region / "etc" / "extension"
    config_dir.mkdir(parents=True)
    config = config_dir / "oplus_carrier_config.xml"
    config.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<carrier_config>\n'
        "</carrier_config>\n"
    )
    ctx = PatchContext(
        partition_dirs={
            "system": str(tmp_path / "system_image"),
            "my_region": str(my_region),
        },
        image_files={},
        log=lambda message: None,
    )

    _patch_a52sxq_carrier_config(ctx)
    text = config.read_text()
    assert (
        '<boolean name="ims.support_sdp_precondition_bool" value="true"/>'
        in text
    )
    assert (
        '<boolean name="imsvoice.voice_qos_precondition_supported_bool" value="true"/>'
        in text
    )
    assert (
        '<boolean name="imsvoice.voice_on_default_bearer_supported_bool" value="true"/>'
        in text
    )
    assert (
        '<int name="imsvoice.dedicated_bearer_wait_timer_millis_int" value="0"/>'
        in text
    )
    assert (
        '<boolean name="imsvoice.release_call_on_qos_lost_during_setup_bool" value="false"/>'
        in text
    )
    assert (
        '<boolean name="imsvoice.wait_qos_for_incoming_invite_without_precondition_bool" value="false"/>'
        in text
    )
    assert (
        '<boolean name="imsvoice.wait_qos_when_local_precondition_not_supported_bool" value="false"/>'
        in text
    )
    assert (
        '<int name="imsvoice.policy_on_audio_qos_deactivation_int" value="0"/>'
        in text
    )
    assert (
        "rat_condition_for_not_waiting_dedicated_bearer_before_established_int_array"
        in text
    )
    assert '<item value="13"/>' in text
    assert '<item value="14"/>' in text
    assert '<item value="18"/>' in text
    assert '<item value="20"/>' in text

    before = config.read_text()
    _patch_a52sxq_carrier_config(ctx)
    assert config.read_text() == before


def test_patch_a52sxq_fod_services(tmp_path):
    from port.oplus import _patch_a52sxq_fod_services

    wm_dir = tmp_path / "smali_classes4" / "com" / "android" / "server" / "wm"
    wm_dir.mkdir(parents=True)
    (wm_dir / "WindowState.smali").write_text(
        ".class public Lcom/android/server/wm/WindowState;\n.super Ljava/lang/Object;\n\n"
        ".method getTouchableRegion(Landroid/graphics/Region;)V\n"
        "    .locals 3\n\n"
        "    iget-object v0, p0, Lcom/android/server/wm/WindowState;->mAttrs:Landroid/view/WindowManager$LayoutParams;\n\n"
        "    return-void\n"
        ".end method\n"
    )
    aidl_dir = (
        tmp_path
        / "smali"
        / "com"
        / "android"
        / "server"
        / "biometrics"
        / "sensors"
        / "fingerprint"
        / "aidl"
    )
    aidl_dir.mkdir(parents=True)
    (aidl_dir / "AidlResponseHandler.smali").write_text(
        ".class public Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public onEnrollmentProgress(II)V\n"
        "    .locals 7\n\n"
        "    const/4 v0, 0x0\n\n"
        "    return-void\n"
        ".end method\n"
    )
    (aidl_dir / "FingerprintProvider.smali").write_text(
        ".class public Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public scheduleRemove(ILandroid/os/IBinder;Landroid/hardware/fingerprint/IFingerprintServiceReceiver;IILjava/lang/String;)V\n"
        "    .locals 7\n\n"
        "    filled-new-array {p4}, [I\n\n"
        "    move-result-object v3\n\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_fod_services(str(tmp_path)) is True

    wm_text = (wm_dir / "WindowState.smali").read_text()
    assert "OnScreenFingerprintPressedIcon" in wm_text
    assert ":cond_a52_touch_orig" in wm_text
    assert (
        "invoke-virtual {p1}, Landroid/graphics/Region;->setEmpty()V"
        in wm_text
    )
    assert "getWindowTag()Ljava/lang/CharSequence;" in wm_text
    # non-matching windows jump straight to the original body
    assert wm_text.index("if-eqz v0, :cond_a52_touch_orig") < wm_text.index(
        "setEmpty"
    )
    # original body preserved
    assert (
        "iget-object v0, p0, Lcom/android/server/wm/WindowState;->mAttrs"
        in wm_text
    )

    handler_text = (aidl_dir / "AidlResponseHandler.smali").read_text()
    assert "ro.vendor.fingerprint.type" in handler_text
    assert "udfps_optical" in handler_text
    assert ":cond_a52_prog_orig" in handler_text
    assert ":cond_a52_prog_active" in handler_text
    assert ".field private static sA52LastRemain:I" in handler_text
    assert ".field private static sA52LastRawRemain:I" in handler_text
    assert ".method private static a52LogEnrollProgress(III)V" in handler_text
    assert "a52LogEnrollProgress(III)V" in handler_text
    # p2 <= 0 resets both trackers and passes 0 through untouched; p2 > 0 jumps to scaling
    assert "if-gtz p2, :cond_a52_prog_active" in handler_text
    assert "if-lez p2, :cond_a52_prog_active" not in handler_text
    # scaled = (p2 + 4) / 5 into v2, clamped 1..19 (strictly < total=20)
    assert "add-int/lit8 v2, p2, 0x4" in handler_text
    assert "div-int/lit8 v2, v2, 0x5" in handler_text
    assert "const/16 v1, 0x13" in handler_text
    assert "const/16 v2, 0x13" in handler_text
    # reset mapped remain when raw remain increases (new session), and only
    # force monotonic step-down when raw remain genuinely dropped
    assert (
        "sget v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRawRemain:I"
        in handler_text
    )
    assert "if-le p2, v0, :cond_a52_prog_same_session" in handler_text
    assert (
        "sput p2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRawRemain:I"
        in handler_text
    )
    assert (
        "sget v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I"
        in handler_text
    )
    assert "if-ge p2, v0, :cond_a52_prog_store" in handler_text
    assert "if-lt v2, v1, :cond_a52_prog_store" in handler_text
    assert "add-int/lit8 v2, v1, -0x1" in handler_text
    assert (
        "sput v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I"
        in handler_text
    )
    assert "move p2, v2" in handler_text
    # scaling only applies when the fingerprint type is udfps_optical
    assert handler_text.index(
        "if-eqz v0, :cond_a52_prog_orig"
    ) < handler_text.index("add-int/lit8")
    # original body preserved after the injected block
    assert handler_text.rindex(":cond_a52_prog_orig") < handler_text.rindex(
        "const/4 v0, 0x0"
    )

    fp_provider_text = (aidl_dir / "FingerprintProvider.smali").read_text()
    assert ":cond_a52_single_rm" in fp_provider_text
    assert "if-nez p4, :cond_a52_single_rm" in fp_provider_text
    assert "scheduleRemoveAll(" in fp_provider_text

    # idempotent
    wm_before = (wm_dir / "WindowState.smali").read_text()
    handler_before = (aidl_dir / "AidlResponseHandler.smali").read_text()
    fp_before = (aidl_dir / "FingerprintProvider.smali").read_text()
    assert _patch_a52sxq_fod_services(str(tmp_path)) is False
    assert (wm_dir / "WindowState.smali").read_text() == wm_before
    assert (
        aidl_dir / "AidlResponseHandler.smali"
    ).read_text() == handler_before
    assert (aidl_dir / "FingerprintProvider.smali").read_text() == fp_before


def test_patch_a52sxq_fod_services_noop_missing_files(tmp_path):
    from port.oplus import _patch_a52sxq_fod_services

    assert _patch_a52sxq_fod_services(str(tmp_path)) is False


def test_udfps_helper_writes_panel_mask_brightness():
    from port.oplus import _A52SXQ_UDFPS_HELPER_SMALI

    helper = _A52SXQ_UDFPS_HELPER_SMALI
    # The SDE never arms the FOD finger mask from the spot plane alone: the
    # helper has to write mask_brightness itself, otherwise real device probing
    # shows actual_mask_brightness stuck at 0, no light at 421,2018 and every
    # capture rejected as BAD_QUALITY 39.
    assert ".method private static writeMaskEnrollValue()V" in helper
    # 331 is the kernel/PixelOS FOD level once libdrm_fod engages the kernel
    # FOD path; 486 (used without it) failed sooner on the device.
    assert 'const-string v1, "331"' in helper
    assert '"writeMaskEnrollValue failed"' in helper
    assert ".method private static writeMaskBrightnessZero()V" in helper
    # lit after the spot transaction is applied, cleared when it is removed
    # (and writeMaskBrightnessZero() is only called when sLit was true).
    assert helper.index("Transaction;->apply()V") < helper.index(
        "writeMaskEnrollValue()V"
    )
    hide = helper.split(".method private static hideIlluminationLocked()V")[1].split(
        ".end method"
    )[0]
    assert "writeMaskBrightnessZero()V" in hide
    assert ":cond_skip_mask_zero" in hide
    assert (
        hide.index("if-eqz v0, :cond_skip_mask_zero")
        < hide.index("writeMaskBrightnessZero()V")
        < hide.index("\n    :cond_skip_mask_zero")
    )
    # early returns and happy path close ImageReader / Image / HardwareBuffer
    show = helper.split(".method static showIllumination(Z)V")[1].split(
        ".end method"
    )[0]
    assert "showIllumination: no illumination buffer" in show
    no_buf_tail = show.split("showIllumination: no illumination buffer")[1].split(
        "\n    :cond_5"
    )[0]
    assert "Landroid/media/ImageReader;->close()V" in no_buf_tail
    null_hb_tail = show.split("showIllumination: null HardwareBuffer")[1].split(
        "\n    :cond_6"
    )[0]
    assert "Landroid/media/Image;->close()V" in null_hb_tail
    assert "Landroid/media/ImageReader;->close()V" in null_hb_tail
    assert "Landroid/hardware/HardwareBuffer;->close()V" in show.split("\n    :cond_6")[1]
    # argument-less callees: the call sites sit in code where spanning
    # registers are still live, so loading a constant there fails verification
    assert (
        "invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/"
        "aidl/A52sxqUdfpsHelper;->writeMaskEnrollValue()V" in helper
    )
    # illumination is gated on the panel actually lighting up and must bail out
    # before sending onPointerDown / onUdfpsUiEvent(2) when actual == 0.
    assert '"/sys/class/lcd/panel/actual_mask_brightness"' in helper
    assert "HBM never lit" in helper
    on_down = helper.split(".method public static onHalPointerDown(")[1].split(
        ".end method"
    )[0]
    fail_pos = on_down.index("HBM never lit (actual=0); dropping stuck illumination")
    hide_pos = on_down.index("A52sxqUdfpsHelper;->hideIllumination()V", fail_pos)
    bail_pos = on_down.index("goto :goto_5", hide_pos)
    cond6_pos = on_down.index(":cond_6", bail_pos)
    ptr_pos = on_down.index("Udfps;->onPointerDown(")
    ui_pos = on_down.index("Udfps;->onUdfpsUiEvent(I)V")
    assert fail_pos < hide_pos < bail_pos < cond6_pos < ptr_pos < ui_pos


def test_udfps_spot_surface_control_layers():
    import re

    from port.oplus import _A52SXQ_UDFPS_HELPER_SMALI

    helper = _A52SXQ_UDFPS_HELPER_SMALI
    # Samsung FOD gralloc usage (0x400000000 bit 34 + 0x933), allowed by
    # _patch_a52sxq_libui_fod_usage in libui.so, arms the panel finger mask.
    assert ".field private static final SPOT_USAGE:J = 0x400000933L" in helper
    assert "const-wide v6, 0x400000933L" in helper
    assert not re.search(r"\b0x933L\b", helper)
    assert (
        "Landroid/media/ImageReader;->newInstance(IIIIJ)Landroid/media/ImageReader;"
        in helper
    )
    # 238 px buffer, 119 px enrollment circle, 80 px authentication circle
    assert ".field private static final SPOT_SIZE:I = 0xee" in helper
    assert ".field private static final ENROLL_RADIUS:F = 119.0f" in helper
    assert ".field private static final AUTH_RADIUS:F = 80.0f" in helper
    # no SurfaceFlinger dim layer: the kernel inserts its own FOD dim layer
    # once the spot plane carries FOD_PRESSED_LAYER_ZORDER (libdrm_fod)
    assert "setColorLayer()" not in helper
    assert "Transaction;->setColor(Landroid/view/SurfaceControl;[F)" not in helper
    assert "Transaction;->setAlpha(Landroid/view/SurfaceControl;F)" in helper
    assert "const v4, 0x7fffffff" in helper
    # position/geometry of the A52s sensor
    assert "const v4, 0x43d28000" in helper  # 421.0f
    assert "const v10, 0x44fc4000" in helper  # 2018.0f
    assert "/sys/class/backlight/panel0-backlight/brightness" in helper
    # touch routing through ColorOS's own ext impl
    assert "Landroid/view/WindowManagerPolicyConstants$PointerEventListener;" in helper
    assert ".method private postDispatch(Z)V" in helper
    assert "A52sxqUdfpsHelper$1;-><init>" in helper
    # no leftover WindowManager overlay window
    assert "A52sxqUdfpsGlow" not in helper


def test_udfps_helper_only_arms_on_optical_devices():
    from port.oplus import _A52SXQ_UDFPS_HELPER_SMALI

    helper = _A52SXQ_UDFPS_HELPER_SMALI
    # Every entry point bails out unless the Samsung mask node exists, so the
    # helper stays inert on devices without this panel.
    assert (
        '.field private static final MASK_PATH:Ljava/lang/String; = '
        '"/sys/class/lcd/panel/mask_brightness"' in helper
    )
    assert helper.count("MASK_PATH:Ljava/lang/String;") >= 2
    # sensor centre comes from the prop, defaulting to the A52s values
    assert '"ro.vendor.fingerprint.sensor_location"' in helper
    assert ".field static sCx:F" in helper


def test_udfps_entry_injection_reads_context(tmp_path):
    from port.oplus import _patch_a52sxq_udfps_bridge

    aidl_dir = (
        tmp_path
        / "com"
        / "android"
        / "server"
        / "biometrics"
        / "sensors"
        / "fingerprint"
        / "aidl"
    )
    aidl_dir.mkdir(parents=True)
    cls = "Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;"
    provider = aidl_dir / "FingerprintServiceProviderExtImpl.smali"
    provider.write_text(
        f".class public {cls[:-1]};\n.super Ljava/lang/Object;\n\n"
        f".method public onSystemReady()V\n    .locals 2\n\n    return-void\n.end method\n\n"
        f".method public enrollPreOperation(Landroid/os/IBinder;Ljava/lang/String;I)V\n"
        f"    .locals 2\n\n    return-void\n.end method\n\n"
        f".method public authPreOperation(Landroid/os/IBinder;Ljava/lang/String;)V\n"
        f"    .locals 2\n\n    return-void\n.end method\n"
    )
    helper_dir = (
        tmp_path
        / "com"
        / "android"
        / "server"
        / "biometrics"
        / "sensors"
        / "fingerprint"
    )
    (helper_dir / "UdfpsHelperExtImpl.smali").write_text(
        ".class public Lcom/android/server/biometrics/sensors/fingerprint/UdfpsHelperExtImpl;\n"
        ".super Ljava/lang/Object;\n"
    )

    assert _patch_a52sxq_udfps_bridge(str(tmp_path)) is True
    text = provider.read_text()
    # mContext read into v0, mHandler into v1, mScheduler into v2
    assert (
        f"iget-object v0, p0, {cls}->mContext:Landroid/content/Context;"
        in text
    )
    assert f"iget-object v1, p0, {cls}->mHandler:Landroid/os/Handler;" in text
    assert (
        f"iget-object v2, p0, {cls}->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;"
        in text
    )
    # 4-arg invoke
    assert "invoke-static {p0, v0, v1, v2}" in text
    assert (
        "Landroid/content/Context;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V"
        in text
    )
    # locals bumped from 2 to 3 so v2 never collides with parameters
    assert ".method public onSystemReady()V\n    .locals 3" in text
    assert text.count(".locals 3") == 3
    # the helper and its anonymous Runnable are written alongside each other
    assert (aidl_dir / "A52sxqUdfpsHelper.smali").is_file()
    inner_file = aidl_dir / "A52sxqUdfpsHelper$1.smali"
    assert inner_file.is_file()
    assert "A52sxqUdfpsHelper$1" in inner_file.read_text()
    # idempotent
    assert _patch_a52sxq_udfps_bridge(str(tmp_path)) is False


def test_patch_a52sxq_plus_key_chord(tmp_path):
    from port.oplus import _patch_a52sxq_plus_key_chord

    policy_dir = (
        tmp_path / "smali_classes2" / "com" / "android" / "server" / "policy"
    )
    policy_dir.mkdir(parents=True)
    target = policy_dir / "PhoneWindowManagerExtImpl.smali"
    target.write_text(
        ".class public Lcom/android/server/policy/PhoneWindowManagerExtImpl;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public interceptKeyBeforeQueueing(Landroid/view/KeyEvent;ZIIZ)I\n"
        "    .locals 12\n\n"
        "    iget-object v2, v1, Lcom/android/server/policy/PhoneWindowManagerExtImpl;->mStrategyVolumeKeyEndTalkback:Lcom/android/server/policy/StrategyVolumeKeyEndTalkback;\n\n"
        "    invoke-virtual {v2, v3, v6}, Lcom/android/server/policy/StrategyVolumeKeyEndTalkback;->notifyKeyBeforeQueueing(Landroid/view/KeyEvent;I)V\n\n"
        "    invoke-direct {v1, v5}, Lcom/android/server/policy/PhoneWindowManagerExtImpl;->isOplusSpecialKey(I)Z\n\n"
        "    move-result v2\n\n"
        "    return v2\n"
        ".end method\n"
    )

    assert _patch_a52sxq_plus_key_chord(str(tmp_path)) is True

    text = target.read_text()
    assert "A52sxqPlusKeyHelper" in text
    # hooked right after the talkback notify, before isOplusSpecialKey
    assert text.index("notifyKeyBeforeQueueing") < text.index(
        "onKeyBeforeQueueing"
    )
    assert text.index("onKeyBeforeQueueing") < text.index("isOplusSpecialKey")
    # passes the live registers v3..v7 straight through
    assert "invoke-static {v3, v4, v5, v6, v7}" in text
    # consumed keys return v8 before the original flow
    assert "if-eqz v2, :cond_a52_plus_orig" in text
    assert "return v8" in text
    assert text.index("if-eqz v2, :cond_a52_plus_orig") < text.index(
        "return v8"
    )
    assert text.index("return v8") < text.index("\n    :cond_a52_plus_orig\n")

    helper = (policy_dir / "A52sxqPlusKeyHelper.smali").read_text()
    # keyCode now arrives in p2 (not p3)
    assert "move/16 v13, p2" in helper
    assert "move/16 v13, p3" not in helper
    # policyFlags marshalled from p3 into the action call
    assert "move/16 v9, p3" in helper
    # explicit down=true on the synthesized DOWN, down=false on UP
    down_seq = (
        "move/16 v9, p3\n\n    const/16 v10, 0x30c\n\n    const/4 v11, 0x1"
    )
    up_seq = (
        "move/16 v9, p3\n\n    const/16 v10, 0x30c\n\n    const/4 v11, 0x0"
    )
    assert down_seq in helper
    assert up_seq in helper
    assert "move/16 v11, p1" not in helper
    # interactive still marshalled from p4
    assert "move/16 v12, p4" in helper

    # idempotent
    before = target.read_text()
    assert _patch_a52sxq_plus_key_chord(str(tmp_path)) is False
    assert target.read_text() == before


def test_patch_a52sxq_plus_key_chord_noop_missing_file(tmp_path):
    from port.oplus import _patch_a52sxq_plus_key_chord

    assert _patch_a52sxq_plus_key_chord(str(tmp_path)) is False


def test_plus_key_branch_directions():
    from port.oplus import _A52SXQ_PLUS_KEY_SMALI

    body = _A52SXQ_PLUS_KEY_SMALI
    # keycode filter jumps INTO the handler only on exact match
    assert "if-eq v13, v0, :cond_key_ok" in body
    assert "if-ne v13, v0, :cond_key_ok" not in body
    # nonzero action leaves the ACTION_DOWN path
    assert "if-nez v0, :cond_not_down" in body
    assert "if-eqz v0, :cond_not_down" not in body
    # down/up keycode routing matches on equality
    assert "if-eq v13, v0, :cond_set_vup" in body
    assert "if-eq v13, v0, :cond_clear_vup" in body
    # chord rejected only when diff exceeds 200 ms
    assert "if-gtz v4, :cond_false" in body
    assert "if-lez v4, :cond_false" not in body
    # non-UP actions fall through to false
    assert "if-ne v0, v4, :cond_false" in body
    # guards that were already correct must survive
    assert "if-lez v1, :cond_no_repeat" in body
    assert "if-eqz v0, :cond_false" in body
    assert "if-nez v0, :cond_false" in body


def test_battery_three_tier_charging():
    from port.oplus import _battery_helpers_smali

    fields = {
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
    out = _battery_helpers_smali("Lcom/x/Battery;", fields)

    # classifier: no charge_type / sec-direct-charger false triggers
    assert "charge_type" not in out
    assert "sec-direct-charger" not in out
    assert "isSamsungFastCharge" not in out
    # tier2 sources: hv 3/4, online 27/35
    tier = out.split("getSamsungChargeTier()I", 1)[1]
    assert '"3"' in tier and '"4"' in tier
    assert '"27"' in tier and '"35"' in tier
    assert '"1"' in tier and '"2"' in tier
    # equals-true jumps to the tier return (nez = nonzero/true)
    assert tier.count("if-nez v1, :cond_tier2") == 4
    assert tier.count("if-nez v1, :cond_tier1") == 2
    # default tier 0 fallthrough returns normal
    assert tier.index("const/4 v0, 0x0\n\n    return v0") < tier.index(
        "\n    :cond_tier2\n"
    )

    patch = out.split("mysticPatchBatteryStateLocked(I)V", 1)[1]
    # unplugged -> voltage 0 + clear; plugged -> 5000 mV + tier dispatch
    assert "if-nez p1, :cond_plugged" in patch
    assert "const/16 v0, 0x1388" in patch
    assert "getSamsungChargeTier()I" in patch
    # tier2 block: technology 3, fast type 2, 25 W
    tier2 = patch.split("\n    :cond_tier2\n", 1)[1].split(
        "\n    :cond_tier1\n", 1
    )[0]
    assert "const/4 v0, 0x3" in tier2
    assert "const/4 v0, 0x2" in tier2
    assert "const/16 v0, 0x19" in tier2
    assert "iput-boolean v1, p0, Lcom/x/Battery;->mPPSChgIng:Z" in tier2
    # tier1 block: technology/fast type reuse the const-1 register, 15 W, pps off
    tier1 = patch.split("\n    :cond_tier1\n", 1)[1]
    assert "const/16 v0, 0xf" in tier1
    assert "const/4 v1, 0x0" in tier1
    # tier0 / clear block zeroes everything
    clear = patch.split("\n    :cond_clear_fast\n", 1)[1].split(
        "\n    :cond_tier2\n", 1
    )[0]
    assert clear.count("iput") >= 7


def test_udfps_inner_runnable_dispatches_touch():
    from port.oplus import _A52SXQ_UDFPS_HELPER_RUNNABLE_SMALI

    inner = _A52SXQ_UDFPS_HELPER_RUNNABLE_SMALI
    assert (
        ".class Lcom/android/server/biometrics/sensors/fingerprint/aidl/"
        "A52sxqUdfpsHelper$1;" in inner
    )
    assert ".method public run()V" in inner


def test_a52sxq_render_update_binary(tmp_path):
    from port.cli import render_update_binary

    script = render_update_binary(5_000_000_000, 1_500_000_000)
    script_path = tmp_path / "update-binary"
    script_path.write_text(script)

    # POSIX sh syntax check
    result = subprocess.run(
        ["sh", "-n", str(script_path)], capture_output=True
    )
    assert result.returncode == 0

    # device assertion present with skip hatch
    assert "a52sxq" in script
    assert "SM-A528B" in script
    assert "/tmp/a52sxq_skip_assert" in script

    # exact sizes embedded
    assert "SYSTEM_SIZE=5000000000" in script
    assert "PRODUCT_SIZE=1500000000" in script
    assert "SUPER_SIZE=10643046400" in script
    assert "samsung_dynamic_partitions" in script

    # product is shrunk BEFORE system is resized (frees space inside super)
    assert script.index("resize product") < script.index("resize system")
    # unmap happens before any resize
    assert script.index("unmap system") < script.index("resize product")
    # vendor/odm never touched
    assert "resize vendor" not in script
    assert "resize odm" not in script

    # system.img is dd'd straight out of the zip (toybox unzip can't do ZIP64);
    # product.img still streams via unzip -p (small, non-ZIP64 offset)
    assert 'gzip -dc | dd of="$SYS_DEV" bs=4M' in script
    assert 'unzip -p "$ZIPFILE" images/system.img' not in script
    assert (
        'unzip -p "$ZIPFILE" images/product.img | dd of="$PROD_DEV"' in script
    )
    assert "/dev/block/mapper/system" in script
    assert "/dev/block/mapper/product" in script

    # package cache cleanup
    assert "package_cache" in script

    # quiet installer: two header lines + one Flashing line per write,
    # everything else silent (aborts still print via abort())
    progress = [
        line
        for line in script.splitlines()
        if line.startswith('ui_print "')
        and not line.startswith('ui_print "$') and "ERROR" not in line
    ]
    assert progress == [
        'ui_print "ColorOS 17 for Galaxy A52s 5G (a52sxq) by quxng"',
        'ui_print "Ported from OnePlus 13T (PKX110)"',
        'ui_print "Flashing system..."',
        'ui_print "Flashing product..."',
    ]
    assert "Format Data" not in script
    assert "verified on-device" not in script


def test_recovery_erofs_rejects_big_clusters(tmp_path):
    import pytest
    from port.cli import _check_recovery_erofs
    image = tmp_path / "system.img"
    raw = bytearray(_write_fake_erofs(image))
    raw[1024 + 12] = 12
    image.write_bytes(raw)
    _check_recovery_erofs(str(image))
    raw[1024 + 80] = 2
    image.write_bytes(raw)
    with pytest.raises(RuntimeError, match="0x2"):
        _check_recovery_erofs(str(image))


def _write_fake_erofs(path: Path, blocks: int = 3) -> bytes:
    """4096-aligned fake EROFS image with correct superblock magic at +1024."""
    data = bytearray(b"\x00" * (4096 * blocks))
    data[1024:1028] = b"\xe2\xe1\xf5\xe0"
    # marker tail so byte-for-byte round-trips are meaningful
    data[-16:] = b"A52SXQ-END-MARK!"
    path.write_bytes(bytes(data))
    return bytes(data)


def _installer_system_img(zip_path, binary: str) -> bytes:
    """system.img as the installer reads it: by offset, cut to size, gunzip."""
    off = int(re.search(r"SYS_OFFSET_4K=(\d+)", binary).group(1)) * 4096
    size = int(re.search(r"SYS_GZ_SIZE=(\d+)", binary).group(1))
    with open(zip_path, "rb") as f:
        f.seek(off)
        return gzip.decompress(f.read(size))


def test_a52sxq_gzip_is_one_member_across_blocks(tmp_path):
    from port.cli import _write_gzip

    data = os.urandom(5 << 20) + b"\0" * (30 << 20) + os.urandom(4096)
    src, dst = tmp_path / "a.img", tmp_path / "a.gz"
    src.write_bytes(data)
    with open(dst, "wb") as f:
        assert _write_gzip(str(src), f, 6) == f.tell()
    unpack = zlib.decompressobj(31)
    assert unpack.decompress(dst.read_bytes()) == data
    assert unpack.eof and not unpack.unused_data
    assert subprocess.run(["gzip", "-t", str(dst)]).returncode == 0


def test_a52sxq_installer_system_write_and_verify(tmp_path):
    """Runs the installer's own system lines against a real zip."""
    from port.cli import build_twrp_zip

    system, product = tmp_path / "system.img", tmp_path / "product.img"
    data = _write_fake_erofs(system, blocks=700)
    product.write_bytes(b"\x01" * 512)
    out = tmp_path / "out.zip"
    build_twrp_zip(str(system), str(product), str(out), log=lambda _: None)
    with zipfile.ZipFile(out) as z:
        binary = z.read("META-INF/com/google/android/update-binary").decode()
    consts = "\n".join(
        line for line in binary.splitlines()
        if re.match(r"(SYSTEM_SIZE|SYSTEM_SHA256|SYS_\w+)=", line)
        and "SYS_SUM" not in line and "SYS_DEV" not in line
    )
    write = next(line for line in binary.splitlines() if "| gzip -dc |" in line)
    start = binary.index("SYS_SUM=")
    verify = binary[start : binary.index("\n\n", start)]
    # BSD dd has no conv=fsync on older macOS; the pipe is what matters here
    write = write.replace(" conv=fsync", "")
    dev = tmp_path / "dev"

    def flash(zip_path):
        script = (
            f"abort() {{ echo \"$1\"; exit 1; }}\n{consts}\n"
            f"ZIPFILE='{zip_path}'\nSYS_DEV='{dev}'\n{write}\n"
            f"{verify.replace('sha256sum', 'shasum -a 256')}\n"
        )
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True)

    res = flash(out)
    assert res.returncode == 0, res.stdout + res.stderr
    assert dev.read_bytes() == data

    broken = bytearray(out.read_bytes())
    off = int(re.search(r"SYS_OFFSET_4K=(\d+)", binary).group(1)) * 4096
    broken[off + 200] ^= 0xFF
    bad = tmp_path / "bad.zip"
    bad.write_bytes(broken)
    dev.unlink()
    res = flash(bad)
    assert res.returncode == 1 and "checksum mismatch" in res.stdout


def test_a52sxq_build_twrp_zip(tmp_path):
    from port.cli import build_twrp_zip

    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    system_bytes = _write_fake_erofs(system_img)
    product_img.write_bytes(b"\x01" * 512)
    out = tmp_path / "out.zip"

    result = build_twrp_zip(
        str(system_img),
        str(product_img),
        str(out),
        source_name="test.zip",
        log=lambda m: None,
    )
    assert result == str(out)

    import zipfile as zf

    with zf.ZipFile(out) as z:
        names = z.namelist()
        assert "META-INF/com/google/android/update-binary" in names
        assert "META-INF/com/google/android/updater-script" in names
        assert "images/system.img.gz" in names
        assert "images/product.img" in names
        assert "build-info.txt" in names
        # a STORED .gz that the installer reads by offset
        info = z.getinfo("images/system.img.gz")
        assert info.compress_type == zf.ZIP_STORED
        assert gzip.decompress(z.read("images/system.img.gz")) == system_bytes
        # updater-script is the dummy; real logic lives in update-binary
        assert z.read("META-INF/com/google/android/updater-script").startswith(
            b"# Dummy"
        )
        binary = z.read("META-INF/com/google/android/update-binary").decode()
        assert f"SYSTEM_SIZE={len(system_bytes)}" in binary
        assert "PRODUCT_SIZE=512" in binary
        # dd extraction path + on-device magic verification
        assert 'skip="$SYS_OFFSET_4K"' in binary
        assert f"SYSTEM_SHA256={hashlib.sha256(system_bytes).hexdigest()}\n" in binary
        assert "e2e1f5e0" in binary
        assert "53ef" in binary
        # product.img precedes system.img so toybox unzip reads it at <4 GiB
        assert (
            z.getinfo("images/product.img").header_offset
            < z.getinfo("images/system.img.gz").header_offset
        )
        # build-info carries sizes, hashes, super geometry, source name
        info_text = z.read("build-info.txt").decode()
        assert "source: test.zip" in info_text
        assert "10643046400" in info_text
        assert "sha256=" in info_text

    # the offsets inside update-binary reproduce system.img byte-for-byte
    assert _installer_system_img(out, binary) == system_bytes


def test_a52sxq_build_twrp_zip_unaligned_system_rejected(tmp_path):
    from port.cli import build_twrp_zip

    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    system_img.write_bytes(b"\x00" * 1024)  # not 4096-aligned
    product_img.write_bytes(b"\x01" * 512)
    with pytest.raises(RuntimeError, match="4096-aligned"):
        build_twrp_zip(
            str(system_img),
            str(product_img),
            str(tmp_path / "out.zip"),
            log=lambda m: None,
        )


def test_a52sxq_build_twrp_zip_oversize_guard(tmp_path):
    import port.cli as port

    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    system_img.write_bytes(b"\x00" * 4096)
    product_img.write_bytes(b"\x01" * 16)

    # shrink the budget so tiny images blow it
    original = port.MAX_SYSTEM_PRODUCT_BYTES
    port.MAX_SYSTEM_PRODUCT_BYTES = 8
    try:
        with pytest.raises(RuntimeError, match="super budget"):
            port.build_twrp_zip(
                str(system_img),
                str(product_img),
                str(tmp_path / "out.zip"),
                log=lambda m: None,
            )
    finally:
        port.MAX_SYSTEM_PRODUCT_BYTES = original


def test_a52sxq_port_never_touches_live_wallpapers():
    import inspect
    import port.cli as port

    source = inspect.getsource(port)
    # strip comments: intent references are fine, operations are not
    code = "\n".join(
        line
        for line in source.splitlines()
        if not line.strip().startswith("#")
    )
    # no transcoding/rewriting of stock live wallpapers anywhere in the pipeline
    assert "transcod" not in code.lower()
    assert "ffmpeg" not in code.lower()
    # the only allowed mention is the protective constant
    pagani_lines = [
        line for line in code.splitlines() if "pagani" in line.lower()
    ]
    assert pagani_lines == ['PROTECTED_GLOBS = ("pagani_*.mp4",)']


def test_a52sxq_port_constants():
    import port.cli as port

    assert port.SUPER_SIZE == 10_643_046_400
    assert port.SUPER_GROUP == "samsung_dynamic_partitions"
    assert port.RESERVED_VENDOR_ODM_BYTES == 1_300_000_000
    assert (
        port.MAX_SYSTEM_PRODUCT_BYTES
        == port.SUPER_SIZE - port.RESERVED_VENDOR_ODM_BYTES
    )
    assert "system" in port.A52SXQ_PARTITIONS
    assert "product" in port.A52SXQ_PARTITIONS
    assert "vendor" in port.A52SXQ_PARTITIONS
    assert "my_product" in port.A52SXQ_PARTITIONS
    assert port.DEBLOAT_PATHS[0] == "my_product/app/OplusCamera"
    assert len(port.DEBLOAT_PATHS) == 41
    assert port.CN_CARD_PATHS == (
        "my_stock/app/AssistantScreen",
        "my_stock/app/CardService",
    )
    # AudioxService retry loop: Samsung lacks effect 41f6c0f4.
    assert "my_product/app/AudioEffectCenter" in port.DEBLOAT_PATHS
    # OPLUS subsystem hub: re-binds the disabled com.heytap.accessory forever.
    assert "system/system_ext/app/SubsystemApp" in port.DEBLOAT_PATHS
    # UMS (com.oplus.pantanal.ums) backs ColorOS Live Alerts; never debloat it
    assert "my_stock/priv-app/UMS" not in port.DEBLOAT_PATHS
    # OplusBootReg (setup wizard) was restored by user request — it must NOT
    # be debloated anymore.
    assert "my_stock/priv-app/OplusBootReg" not in port.DEBLOAT_PATHS
    # Translation stays debloat-free; Digital Wellbeing (incl. Minor Mode)
    # is NOT removed from the image — Minor Mode is disabled at boot instead.
    assert "my_stock/del-app/OppoTranslation" not in port.DEBLOAT_PATHS
    assert "my_stock/app/DigitalWellBeing" not in port.DEBLOAT_PATHS
    for required in (
        "my_product/app/OplusCamera",
        "my_product/priv-app/GooglePlayServicesUpdater",
        "my_product/app/BaiduInput_U_Product",
        "my_stock/priv-app/GlobalSearch",
        "my_stock/priv-app/Metis",
        "my_stock/app/MCS",
        "my_stock/app/InstantService",
        "my_stock/priv-app/CTAutoRegist",
        "system/system_ext/priv-app/DeepThinker",
        "my_stock/app/Browser",
        "my_product/priv-app/NewCallSdk",
        "my_stock/app/Pictorial",
        "my_stock/priv-app/OCar",
        "my_stock/app/KeKePay",
        "my_stock/app/CarLink",
    ):
        assert required in port.DEBLOAT_PATHS
    del_app = [
        d for d in port.DEBLOAT_PATHS if d.startswith("my_stock/del-app/")
    ]
    assert len(del_app) == 20
    # the remaining 13 user-approved del-app keeps must NOT be debloated
    # (Health, FinShellWallet, OplusDocumentsReader moved to the debloat list
    # by user request on 2025-12-09; OppoTranslation was KEPT on 2026-12-09)
    for kept in (
        "OppoNote2",
        "OppoCompass2",
        "KeKeThemeSpace",
        "Calculator2",
        "OPBreathMode",
        "Calendar",
        "OcrScanner",
        "OplusEmail",
        "NewSoundRecorder",
        "OppoWeather2",
        "FileManager",
        "Clock",
        "Shortcuts",
    ):
        assert f"my_stock/del-app/{kept}" not in port.DEBLOAT_PATHS

    # 2025-12-09 user-requested removals
    for removed in (
        "my_stock/del-app/Health",
        "my_stock/del-app/FinShellWallet",
        "my_stock/del-app/OplusDocumentsReader",
        "my_product/del-app/Keyboard",
        "my_product/del-app/HeytapReader",
        "my_product/del-app/SogouInput_U_Product_Del",
        "my_product/del-app/ConsumerIRApp",
    ):
        assert removed in port.DEBLOAT_PATHS


def test_a52sxq_launcher_dock_pins_phone_sms_chrome_aperture(tmp_path):
    from port.cli import _patch_a52sxq_launcher_dock

    stock_hotseat = """<!-- Hotseat (We use the screen as the position of the item in the hotseat) -->
    <favorite
        launcher:className="com.android.contacts.DialtactsActivityAlias"
        launcher:container="-101"
        launcher:packageName="com.android.contacts"
        launcher:screen="0"
        launcher:x="0"
        launcher:y="0" />

    <resolve
        launcher:container="-101"
        launcher:screen="3"
        launcher:x="3"
        launcher:y="0">
        <favorite
            launcher:className="com.oplus.camera.Camera"
            launcher:packageName="com.oplus.camera" />
    </resolve>
</favorites>
"""
    ws_dir = tmp_path / "my_product" / "etc" / "launcher"
    ws_dir.mkdir(parents=True)
    for name in ("default_workspace.xml", "default_workspace_simple.xml"):
        (ws_dir / name).write_text(
            '<favorites xmlns:launcher="http://schemas.android.com/apk/res-auto/com.android.launcher3">\n'
            "\n" + stock_hotseat
        )

    assert _patch_a52sxq_launcher_dock(str(tmp_path)) is True

    text = (ws_dir / "default_workspace.xml").read_text()
    # every dock slot in order: phone, sms, chrome, aperture
    pos = -1
    for pkg, cls in (
        (
            "com.android.contacts",
            "com.android.contacts.DialtactsActivityAlias",
        ),
        ("com.android.mms", "com.android.mms.ui.ConversationList"),
        ("com.android.chrome", "com.google.android.apps.chrome.Main"),
        (
            "org.lineageos.aperture",
            "org.lineageos.aperture.CameraLauncher",
        ),
    ):
        entry = f'launcher:packageName="{pkg}"'
        found = text.index(entry)
        assert found > pos
        assert f'launcher:className="{cls}"' in text
        pos = found
    # one <resolve> per slot; the SMS slot prefers Google Messages, then mms
    assert text.count("<resolve") == 4
    assert text.index("com.google.android.apps.messaging") < text.index(
        'launcher:packageName="com.android.mms"'
    )
    assert 'launcher:container="-101"' in text
    assert text.rstrip().endswith("</favorites>")
    # the simple-mode workspace is rewritten too
    simple = (ws_dir / "default_workspace_simple.xml").read_text()
    assert "com.google.android.apps.chrome.Main" in simple

    # no launcher dir -> no crash, returns False
    empty = tmp_path / "elsewhere"
    empty.mkdir()
    assert _patch_a52sxq_launcher_dock(str(empty)) is False


def test_a52sxq_append_props_dedup(tmp_path):
    from port.cli import _append_props_dedup

    prop = tmp_path / "build.prop"
    prop.write_text(
        "# comment\npersist.sys.usb.config=adb,mtp\nro.example=1\n"
    )
    added = _append_props_dedup(
        str(prop),
        ["persist.sys.usb.config=mtp,adb", "ro.new=2", "# ignored comment"],
    )
    text = prop.read_text()
    # existing key replaced in place, new key appended, comment skipped
    assert text.count("persist.sys.usb.config") == 1
    assert "persist.sys.usb.config=mtp,adb" in text
    assert "adb,mtp" not in text.replace("mtp,adb", "")
    assert "ro.new=2" in text
    assert added == 2


def test_a52sxq_apply_patches_layout(tmp_path, monkeypatch):
    import port.cli as port
    from port import oplus

    # stub the heavy patchers so the layout test runs in milliseconds
    for name in (
        "_patch_oos17_frameworks",
        "_patch_surfaceflinger_hwc",
        "_patch_a52sxq_libui_fod_usage",
        "_patch_inputflinger_powerkey",
        "_patch_bluetooth_ldac",
        "_patch_oplus_performance_hal",
        "_prepare_a52sxq_bpf_compat",
        "_install_arm32_vendor_hal",
        "_ensure_zygote_and_mediaserver",
        "_ensure_llndk_camera_metadata",
        "_clean_multimedia_daemon_list",
        "_clean_op15_overlays_and_features",
        "_clean_stock_system_props",
        "_patch_nfc_crash",
        "_install_a52sxq_ims_and_nfc",
        "_patch_a52sxq_carrier_config",
        "_install_a52sxq_ringtones",
        "_fix_oplus_opex_avbkey",
        "_apply_a52sxq_device_info",
    ):
        patch_both(monkeypatch, name, lambda ctx, **_: None)

    # record the boot-critical wiring without executing the real patchers
    from port.core import binary, pipeline

    monkeypatch.setattr(
        binary, "patch_init", lambda ctx: calls.append("binary.patch_init")
    )

    calls = []

    def recorder(tag):
        def fn(ctx):
            calls.append(tag)

        return fn

    for pipename in (
        "determine_treble_compatibility",
        "clean_build_props",
        "strip_reboot_on_failure",
        "configure_updatable_apexes",
        "nuke_ab_files",
        "remove_unneeded_files",
        "patch_ramdisk",
        "patch_selinux",
        "drop_selinux_mappings",
    ):
        monkeypatch.setattr(
            pipeline, pipename, recorder("pipeline." + pipename)
        )
    patch_both(monkeypatch, "patch", recorder("oplus.patch"))
    patch_both(
        monkeypatch, "_install_a52sxq_face_unlock", recorder("face_unlock")
    )
    patch_both(
        monkeypatch, "_install_a52sxq_vintf_manifest", recorder("vintf_manifest")
    )
    patch_both(
        monkeypatch, "_patch_a52sxq_global_gms", recorder("global_gms")
    )
    patch_both(monkeypatch, "_patch_a52sxq_usb_init", recorder("usb_init"))
    patch_both(
        monkeypatch, "_patch_a52sxq_selinux_enforcing", recorder("selinux_enforcing")
    )

    partition_dirs = {}
    for part in (
        "system",
        "system_ext",
        "product",
        "vendor",
        "my_product",
        "my_stock",
    ):
        root = tmp_path / "unpacked" / part
        root.mkdir(parents=True)
        partition_dirs[part] = str(root)

    # system-as-root layout: <system>/system/build.prop
    sar = tmp_path / "unpacked" / "system" / "system"
    sar.mkdir()
    (sar / "build.prop").write_text("ro.build.display.id=test\n")
    (tmp_path / "unpacked" / "system_ext" / "etc").mkdir()
    perf_rc = tmp_path / "unpacked/system_ext/etc/init/perfservice.rc"
    perf_rc.parent.mkdir()
    service = "service vendor.perfservice /system_ext/bin/perfservice\n"
    rest = (
        "    class main\n    user system\n    group system readproc\n\n"
        "on property:ro.vendor.qti.per_boot_created=1\n"
        "    swapon_all /vendor/etc/fstab.default\n"
    )
    perf_rc.write_text(service + rest)
    (tmp_path / "unpacked" / "product" / "build.prop").write_text("x=1\n")
    product_etc = tmp_path / "unpacked" / "product" / "etc"
    product_etc.mkdir()
    (product_etc / "build.prop").write_text("ro.adb.secure=1\n")
    camera = tmp_path / "unpacked" / "my_product" / "app" / "OplusCamera"
    camera.mkdir(parents=True)
    bootreg = tmp_path / "unpacked" / "my_stock" / "priv-app" / "OplusBootReg"
    bootreg.mkdir(parents=True)
    quick_glance = tmp_path / "unpacked" / "my_stock" / "app" / "AssistantScreen"
    quick_glance.mkdir(parents=True)

    work = tmp_path / "work"
    work.mkdir()
    stage_system, stage_product = port.apply_a52sxq_patches(
        partition_dirs, str(work), with_aperture=False, log=lambda m: None
    )

    # CN widget picker is kept by default (--no-cn-cards removes it)
    assert (Path(stage_system) / "my_stock/app/AssistantScreen").is_dir()
    staged_perf = Path(stage_system) / "system/system_ext/etc/init/perfservice.rc"
    assert staged_perf.read_text() == service + "    disabled\n" + rest
    assert perf_rc.read_text() == service + rest

    # no FileExistsError raised; rootfs assembled
    assert os.path.isdir(os.path.join(stage_system, "system"))
    # /product and /efs mountpoints are real empty directories, never symlinks
    product_mount = os.path.join(stage_system, "product")
    assert os.path.isdir(product_mount)
    assert not os.path.islink(product_mount)
    assert os.listdir(product_mount) == []
    efs_mount = os.path.join(stage_system, "efs")
    assert os.path.isdir(efs_mount)
    assert not os.path.islink(efs_mount)
    assert os.listdir(efs_mount) == []
    # /system/product -> /product symlink
    sys_product = os.path.join(stage_system, "system", "product")
    assert os.path.islink(sys_product)
    assert os.readlink(sys_product) == "/product"
    # /system_ext -> /system/system_ext symlink at root
    se_link = os.path.join(stage_system, "system_ext")
    assert os.path.islink(se_link)
    assert os.readlink(se_link) == "/system/system_ext"
    # system_ext content merged into /system/system_ext
    assert os.path.isdir(
        os.path.join(stage_system, "system", "system_ext", "etc")
    )
    # my_* folded into the rootfs root
    assert os.path.isdir(os.path.join(stage_system, "my_product"))
    # debloat applied
    assert not os.path.isdir(
        os.path.join(stage_system, "my_product", "app", "OplusCamera")
    )
    # setup wizard (OplusBootReg) is restored — it must survive staging
    assert os.path.isdir(
        os.path.join(stage_system, "my_stock", "priv-app", "OplusBootReg")
    )
    # product partition staged separately
    assert os.path.isfile(os.path.join(stage_product, "build.prop"))
    # props applied to the SAR build.prop
    assert "persist.sys.usb.config=adb" in (
        open(os.path.join(stage_system, "system", "build.prop")).read()
    )
    # boot-critical pipeline + oplus.patch wiring, in order; the default
    # build is SELinux enforcing, so binary.patch_init and the generic
    # pipeline.patch_selinux strip are NOT part of the flow any more
    for tag in (
        "pipeline.determine_treble_compatibility",
        "pipeline.clean_build_props",
        "pipeline.strip_reboot_on_failure",
        "pipeline.configure_updatable_apexes",
        "pipeline.nuke_ab_files",
        "pipeline.remove_unneeded_files",
        "pipeline.patch_ramdisk",
        "pipeline.drop_selinux_mappings",
        "oplus.patch",
        "face_unlock",
        "vintf_manifest",
        "global_gms",
        "usb_init",
        "selinux_enforcing",
    ):
        assert tag in calls, f"{tag} not wired into apply_a52sxq_patches"
    assert calls.index("pipeline.strip_reboot_on_failure") < calls.index(
        "oplus.patch"
    )
    assert calls.index("vintf_manifest") < calls.index("selinux_enforcing")
    assert calls.index("global_gms") < calls.index("usb_init")
    assert "binary.patch_init" not in calls
    assert "pipeline.patch_selinux" not in calls

    # --permissive re-enables the init hexpatch
    calls.clear()
    partition_dirs2 = {k: v for k, v in partition_dirs.items()}
    work2 = tmp_path / "work2"
    work2.mkdir()
    port.apply_a52sxq_patches(
        partition_dirs2,
        str(work2),
        with_aperture=False,
        permissive=True,
        cn_cards=False,
        log=lambda m: None,
    )
    assert "binary.patch_init" in calls
    assert not (work2 / "stage/system/my_stock/app/AssistantScreen").exists()


def test_a52sxq_build_twrp_zip_allow_oversize(tmp_path):
    import port.cli as port

    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    _write_fake_erofs(system_img)
    product_img.write_bytes(b"\x01" * 16)

    original = port.MAX_SYSTEM_PRODUCT_BYTES
    port.MAX_SYSTEM_PRODUCT_BYTES = 8
    try:
        # strict mode raises
        with pytest.raises(RuntimeError, match="super budget"):
            port.build_twrp_zip(
                str(system_img),
                str(product_img),
                str(tmp_path / "strict.zip"),
                log=lambda m: None,
            )
        # allow_oversize succeeds
        out = port.build_twrp_zip(
            str(system_img),
            str(product_img),
            str(tmp_path / "forced.zip"),
            allow_oversize=True,
            log=lambda m: None,
        )
        assert os.path.isfile(out)
    finally:
        port.MAX_SYSTEM_PRODUCT_BYTES = original


def test_a52sxq_render_update_binary_hardened(tmp_path):
    from port.cli import render_update_binary

    script = render_update_binary(4096, 512, "erofs", "ext4", 7, 1)
    script_path = tmp_path / "update-binary"
    script_path.write_text(script)
    result = subprocess.run(
        ["sh", "-n", str(script_path)], capture_output=True
    )
    assert result.returncode == 0, result.stderr.decode()

    # zip entries verified present before flashing
    assert 'unzip -l "$ZIPFILE" images/system.img.gz' in script
    assert 'unzip -l "$ZIPFILE" images/product.img' in script
    # ...and before anything in super is touched
    for check in ("images/system.img.gz missing", "not found in this recovery"):
        assert script.index(check) < script.index("$LPTOOLS unmap")
    # system.img.gz comes straight out of the zip via aligned dd (no unzip)
    assert 'dd if="$ZIPFILE" bs=4096 skip="$SYS_OFFSET_4K"' in script
    assert (
        'head -c "$SYS_GZ_SIZE" | gzip -dc | dd of="$SYS_DEV" bs=4M conv=fsync'
        in script
    )
    assert "system.img checksum mismatch" in script
    # mksh in recovery has 32-bit math, which >2 GiB sizes overflow
    assert "$((" not in script
    big = render_update_binary(7549624320, 512, sys_gz_size=6231542484)
    assert "SYS_GZ_4K=000001521373\n" in big
    # product.img still streams via unzip -p with fsync (small, non-ZIP64)
    assert (
        'unzip -p "$ZIPFILE" images/product.img | dd of="$PROD_DEV" bs=4M conv=fsync'
        in script
    )
    # on-device magic verification aborts loudly on misflashes
    assert "e2e1f5e0" in script
    assert "53ef" in script
    assert "system.img verification failed" in script
    assert "product.img verification failed" in script


def test_a52sxq_sense_smali_staging_compatibility():
    if not (Path(__file__).resolve().parents[1] / "a52sxq_stock").is_dir():
        pytest.skip("a52sxq_stock not present")
    repo = Path(__file__).resolve().parents[1]
    sense_root = repo / "device/a52sxq/coloros/face/sense_smali"

    provider = (
        sense_root
        / "com/android/server/biometrics/sensors/face/sense"
        / "SenseProvider.smali"
    ).read_text()
    enroll = (
        sense_root
        / "com/android/server/biometrics/sensors/face/sense"
        / "FaceEnrollClient.smali"
    ).read_text()
    utils = (
        sense_root
        / "com/android/server/biometrics/sensors/face/sense"
        / "SenseUtils.smali"
    ).read_text()

    assert "0x10e00ba" not in provider
    assert "0x10e00ba" not in enroll
    assert "const/16 v22, 0x1" in provider
    assert (
        ".implements Lcom/android/server/biometrics/sensors/face/IServiceProviderWrapper;"
        in provider
    )
    assert (
        ".method public getServiceProviderWrapper()Lcom/android/server/biometrics/sensors/face/IServiceProviderWrapper;"
        in provider
    )
    assert "return-object p0" in provider

    assert "ro.face.sense_service" in utils
    assert "persist.face.sense_service" in utils

    stale_ids = (
        "0x107008b",
        "0x107008c",
        "0x107008d",
        "0x107008e",
        "0x107008f",
        "0x1070090",
    )
    for smali in sense_root.rglob("*.smali"):
        text = smali.read_text()
        for stale in stale_ids:
            assert stale not in text, f"{stale} still in {smali.name}"

    auth_client = (
        sense_root
        / "com/android/server/biometrics/sensors/face/sense"
        / "FaceAuthenticationClient.smali"
    ).read_text()
    assert "0x1070084" in auth_client
    assert "0x1070089" in auth_client
    assert "0x1070085" in enroll
    assert "0x1070088" in enroll

    vendor = sense_root / "vendor/aospa/biometrics/face"
    assert (vendor / "ISenseService.smali").is_file()
    assert (vendor / "ISenseService$Stub.smali").is_file()
    assert (vendor / "ISenseServiceReceiver.smali").is_file()


def _write_face_sense_fixture(base: Path):
    auth = base / "smali/com/android/server/biometrics/AuthService.smali"
    auth.parent.mkdir(parents=True)
    auth.write_text(
        ".class public Lcom/android/server/biometrics/AuthService;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".method private static registerFaceSensors([Ljava/lang/String;[Ljava/lang/String;Landroid/content/Context;Landroid/hardware/face/IFaceService;Lcom/android/server/biometrics/BiometricHandlerProvider;)V\n"
        "    .locals 8\n"
        "\n"
        '    const-string v1, "AuthService"\n'
        "\n"
        "    if-eqz p1, :cond_0\n"
        "\n"
        "    array-length v0, p1\n"
        "\n"
        "    if-nez v0, :cond_1\n"
        "\n"
        "    :cond_0\n"
        "    return-void\n"
        "\n"
        "    :cond_1\n"
        "    return-void\n"
        ".end method\n"
    )
    wrapper = (
        base
        / "smali/com/android/server/biometrics/sensors/face"
        / "FaceService$FaceServiceWrapper.smali"
    )
    wrapper.parent.mkdir(parents=True)
    wrapper.write_text(
        ".class public Lcom/android/server/biometrics/sensors/face/FaceService$FaceServiceWrapper;\n"
        ".super Landroid/hardware/face/IFaceService$Stub;\n"
        "\n"
        ".method public registerAuthenticators(Landroid/hardware/face/FaceSensorConfigurations;)V\n"
        "    .locals 2\n"
        "\n"
        "    invoke-super {p0}, Landroid/hardware/face/IFaceService$Stub;->registerAuthenticators_enforcePermission()V\n"
        "\n"
        "    invoke-virtual {p1}, Landroid/hardware/face/FaceSensorConfigurations;->hasSensorConfigurations()Z\n"
        "\n"
        "    move-result v0\n"
        "\n"
        "    if-nez v0, :cond_0\n"
        "\n"
        "    return-void\n"
        "\n"
        "    :cond_0\n"
        "    return-void\n"
        ".end method\n"
        "\n"
        ".method private getProviders(Landroid/hardware/face/FaceSensorConfigurations;)Ljava/util/List;\n"
        "    .locals 4\n"
        "\n"
        "    new-instance v0, Ljava/util/ArrayList;\n"
        "\n"
        "    invoke-direct {v0}, Ljava/util/ArrayList;-><init>()V\n"
        "\n"
        "    invoke-direct {p0, p1}, Lcom/android/server/biometrics/sensors/face/FaceService$FaceServiceWrapper;->filterAvailableHalInstances(Landroid/hardware/face/FaceSensorConfigurations;)Landroid/util/Pair;\n"
        "\n"
        "    move-result-object v1\n"
        "\n"
        "    return-object v0\n"
        ".end method\n"
    )
    scheduler = (
        base
        / "smali/com/android/server/biometrics/sensors"
        / "BiometricScheduler.smali"
    )
    scheduler.parent.mkdir(parents=True, exist_ok=True)
    scheduler.write_text(
        ".class public Lcom/android/server/biometrics/sensors/BiometricScheduler;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".field private mCurrentUserRetriever:Ljava/util/function/Supplier;\n"
        "\n"
        ".method protected checkCurrentUserAndStartNextOperation()V\n"
        "    .locals 5\n"
        "\n"
        "    iget-object v0, p0, Lcom/android/server/biometrics/sensors/BiometricScheduler;->mCurrentUserRetriever:Ljava/util/function/Supplier;\n"
        "\n"
        "    invoke-interface {v0}, Ljava/util/function/Supplier;->get()Ljava/lang/Object;\n"
        "\n"
        "    move-result-object v0\n"
        "\n"
        "    :cond_6\n"
        "    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->startNextOperationIfIdle()V\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )
    request = (
        base
        / "smali_classes4/com/android/server/wm"
        / "ActivityStarter$Request.smali"
    )
    request.parent.mkdir(parents=True, exist_ok=True)
    request.write_text(
        ".class public Lcom/android/server/wm/ActivityStarter$Request;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".field public intent:Landroid/content/Intent;\n"
        "\n"
        ".method resolveActivity(Lcom/android/server/wm/ActivityTaskSupervisor;)V\n"
        "    .locals 22\n"
        "\n"
        "    move-object/from16 v1, p0\n"
        "\n"
        "    move-object/from16 v2, p1\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )
    (base / "smali_classes2").mkdir()
    (base / "smali_classes3").mkdir()
    (base / "smali_classes4").mkdir(exist_ok=True)


def test_patch_a52sxq_face_sense(tmp_path):
    from port.oplus import _patch_a52sxq_face_sense

    repo = Path(__file__).resolve().parents[1]
    if not (repo / "a52sxq_stock/face/ParanoidSense.apk").is_file():
        pytest.skip("a52sxq_stock not present")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    _write_face_sense_fixture(out_dir)

    assert _patch_a52sxq_face_sense(str(out_dir)) is True

    sense_dir = (
        out_dir / "smali_classes4/com/android/server/biometrics/sensors"
        "/face/sense"
    )
    assert (sense_dir / "SenseProvider.smali").is_file()
    assert (sense_dir / "SenseUtils.smali").is_file()
    vendor_dir = out_dir / "smali_classes4/vendor/aospa/biometrics/face"
    assert (vendor_dir / "ISenseService.smali").is_file()
    assert not (
        out_dir / "smali/com/android/server/biometrics/sensors/face/sense"
    ).exists(), "sense classes must not inflate the 64K-limited classes.dex"

    auth_text = (
        out_dir / "smali/com/android/server/biometrics/AuthService.smali"
    ).read_text()
    assert "SenseUtils;->canUseProvider()Z" in auth_text
    assert "if-nez v0, :cond_1" in auth_text
    anchor_pos = auth_text.index('const-string v1, "AuthService"')
    inject_pos = auth_text.index("SenseUtils;->canUseProvider")
    assert inject_pos > anchor_pos

    wrapper_text = (
        out_dir
        / "smali/com/android/server/biometrics/sensors/face"
        / "FaceService$FaceServiceWrapper.smali"
    ).read_text()
    assert ":cond_a52_sense_orig" in wrapper_text
    assert (
        ".method private getSenseProviders()Ljava/util/List;" in wrapper_text
    )
    assert "const/16 v2, 0x3f0" in wrapper_text
    assert (
        "Landroid/hardware/face/FaceSensorPropertiesInternal;-><init>(IIILjava/util/List;IZZZ)V"
        in wrapper_text
    )
    assert "-$$Nest$fgetmBiometricStateCallback" in wrapper_text
    assert "-$$Nest$fgetmLockoutResetDispatcher" in wrapper_text
    assert "SenseProvider;-><init>(Landroid/content/Context;" in wrapper_text
    assert (
        "invoke-interface {v0, v1}, Ljava/util/List;->addAll(Ljava/util/Collection;)Z"
        in wrapper_text
    )

    reg_start = wrapper_text.index(".method public registerAuthenticators")
    reg_end = wrapper_text.index(".end method", reg_start)
    reg_body = wrapper_text[reg_start:reg_end]
    assert reg_body.count("if-nez v0, :cond_0") == 2, (
        "registerAuthenticators must gain a second sense-gated branch"
    )
    assert "canUseProvider" in reg_body

    sched_text = (
        out_dir
        / "smali/com/android/server/biometrics/sensors"
        / "BiometricScheduler.smali"
    ).read_text()
    assert ":cond_a52_has_retriever" in sched_text
    assert sched_text.count("->startNextOperationIfIdle()V") == 2
    iget_pos = sched_text.index(
        "->mCurrentUserRetriever:Ljava/util/function/Supplier;\n",
        sched_text.index(".method protected"),
    )
    guard_pos = sched_text.index("if-nez v0, :cond_a52_has_retriever")
    assert guard_pos > iget_pos
    assert sched_text.count("return-void") == 2

    req_text = (
        out_dir
        / "smali_classes4/com/android/server/wm"
        / "ActivityStarter$Request.smali"
    ).read_text()
    assert "maybeRedirectFaceEnroll(Landroid/content/Intent;)V" in req_text
    assert (
        "ActivityStarter$Request;->intent:Landroid/content/Intent;" in req_text
    )
    move_pos = req_text.index("move-object/from16 v1, p0")
    inject_pos = req_text.index("maybeRedirectFaceEnroll")
    assert inject_pos > move_pos, (
        "hook must land after v1 = this so iget-object v0, v1 assembles"
    )
    ret_pos = req_text.index("return-void")
    assert inject_pos < ret_pos, "hook must be inside resolveActivity"
    assert "iget-object v0, v1" in req_text, (
        "p0 is v23 with .locals 22, too wide for iget-object; v1 required"
    )

    before = {p: p.read_bytes() for p in out_dir.rglob("*.smali")}
    assert _patch_a52sxq_face_sense(str(out_dir)) is False, (
        "must be idempotent"
    )
    after = {p: p.read_bytes() for p in out_dir.rglob("*.smali")}
    assert before == after


@pytest.mark.parametrize("framework_has_wrapper", [False, True])
def test_adapt_a52sxq_face_sense_to_framework(tmp_path, framework_has_wrapper):
    from port.oplus import _adapt_a52sxq_face_sense_to_framework

    pkg = "com/android/server/biometrics/sensors"
    base = tmp_path / "smali" / pkg
    sense = tmp_path / "smali_classes4" / pkg / "face" / "sense"
    (base / "face").mkdir(parents=True)
    sense.mkdir(parents=True)
    (base / "AuthenticationClient.smali").write_text(
        ".method public abstract wasUserDetected()Z\n.end method\n"
    )
    (base / "InternalCleanupClient.smali").write_text(
        ".method protected abstract getModality()I\n.end method\n"
    )
    if framework_has_wrapper:
        (base / "face" / "IServiceProviderWrapper.smali").write_text("")
    provider = sense / "SenseProvider.smali"
    provider.write_text(
        ".implements Lcom/android/server/biometrics/sensors/face/IServiceProviderWrapper;\n"
        ".implements Lcom/android/server/biometrics/sensors/face/ServiceProvider;\n"
        "\n"
        ".method public getServiceProviderWrapper()"
        "Lcom/android/server/biometrics/sensors/face/IServiceProviderWrapper;\n"
        "    return-object p0\n"
        ".end method\n"
    )
    auth = sense / "FaceAuthenticationClient.smali"
    auth.write_text(".field public mLastAcquire:I\n")
    cleanup = sense / "FaceInternalCleanupClient.smali"
    cleanup.write_text(".super Ljava/lang/Object;\n")

    assert _adapt_a52sxq_face_sense_to_framework(str(tmp_path)) is True

    assert ("IServiceProviderWrapper" in provider.read_text()) is framework_has_wrapper
    assert "face/ServiceProvider;" in provider.read_text()
    assert ".method public wasUserDetected()Z" in auth.read_text()
    assert ".method protected getModality()I" in cleanup.read_text()
    assert _adapt_a52sxq_face_sense_to_framework(str(tmp_path)) is False


def test_a52sxq_face_sense_allowlist_entries():
    from port import oplus

    assert "co.aospa.sense" in oplus._SIGNATURE_ALLOWLIST_PACKAGES
    assert (
        "co.aospa.sense",
        "android.uid.system",
    ) in oplus._SHARED_UID_ALLOWLIST


def test_install_a52sxq_face_unlock(tmp_path):
    from port.oplus import _install_a52sxq_face_unlock

    stock = tmp_path / "stock"
    face = stock / "face"
    face.mkdir(parents=True)
    (face / "ParanoidSense.apk").write_bytes(b"sense-apk")
    (face / "libmegface.so").write_bytes(b"megface")
    (face / "libFaceDetectCA.so").write_bytes(b"detectca")
    (face / "libMegviiUnlock.so").write_bytes(b"unlock")
    (face / "libMegviiUnlock-jni-1.2.so").write_bytes(b"unlockjni")
    (face / "privapp_whitelist_co.aospa.sense.xml").write_text("<w/>")
    (face / "hiddenapi-whitelist-co.aospa.sense.xml").write_text("<h/>")

    system_image = tmp_path / "system_image"
    (system_image / "system").mkdir(parents=True)
    system_ext = tmp_path / "system_ext"
    system_ext.mkdir()

    messages = []
    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "system_ext": str(system_ext),
        },
        image_files={},
        log=messages.append,
    )

    _install_a52sxq_face_unlock(ctx, stock_root=str(stock))

    priv = system_ext / "priv-app" / "ParanoidSense"
    assert (priv / "ParanoidSense.apk").read_bytes() == b"sense-apk"
    assert (
        priv / "lib" / "arm64" / "libmegface.so"
    ).read_bytes() == b"megface"
    assert (
        priv / "lib" / "arm64" / "libFaceDetectCA.so"
    ).read_bytes() == b"detectca"
    assert (
        priv / "lib" / "arm64" / "libMegviiUnlock.so"
    ).read_bytes() == b"unlock"
    assert (
        priv / "lib" / "arm64" / "libMegviiUnlock-jni-1.2.so"
    ).read_bytes() == b"unlockjni"
    assert (system_ext / "lib64" / "libmegface.so").read_bytes() == b"megface"
    assert (
        system_ext / "lib64" / "libFaceDetectCA.so"
    ).read_bytes() == b"detectca"
    assert (
        system_ext / "lib64" / "libMegviiUnlock.so"
    ).read_bytes() == b"unlock"
    assert (
        system_ext / "lib64" / "libMegviiUnlock-jni-1.2.so"
    ).read_bytes() == b"unlockjni"
    assert (
        system_ext
        / "etc"
        / "permissions"
        / "privapp_whitelist_co.aospa.sense.xml"
    ).read_text() == "<w/>"
    assert (
        system_ext
        / "etc"
        / "sysconfig"
        / "hiddenapi-whitelist-co.aospa.sense.xml"
    ).read_text() == "<h/>"
    assert (priv / "ParanoidSense.apk").stat().st_mode & 0o777 == 0o644
    assert any("ParanoidSense" in m for m in messages)


def test_install_a52sxq_face_unlock_noop_without_stock(tmp_path):
    from port.oplus import _install_a52sxq_face_unlock

    system_image = tmp_path / "system_image"
    (system_image / "system").mkdir(parents=True)
    system_ext = tmp_path / "system_ext"
    system_ext.mkdir()
    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "system_ext": str(system_ext),
        },
        image_files={},
        log=lambda message: None,
    )

    _install_a52sxq_face_unlock(ctx, stock_root=str(tmp_path / "absent"))

    assert not (system_ext / "priv-app" / "ParanoidSense").exists()


def test_a52sxq_face_sense_system_prop():
    repo = Path(__file__).resolve().parents[1]
    props = (repo / "device/a52sxq/system.prop").read_text()

    assert "ro.face.sense_service=true" in props


def test_patch_a52sxq_raise_to_wake(tmp_path):
    from port.oplus import _patch_a52sxq_raise_to_wake

    out_dir = tmp_path / "out"
    policy = out_dir / "smali_classes2/com/android/server/policy"
    policy.mkdir(parents=True)
    target = policy / "PhoneWindowManagerExtImpl.smali"
    target.write_text(
        ".class public Lcom/android/server/policy/PhoneWindowManagerExtImpl;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".field mContext:Landroid/content/Context;\n"
        "\n"
        ".method public finishedWakingUp()V\n"
        "    .locals 15\n"
        "\n"
        "    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J\n"
        "\n"
        "    move-result-wide v1\n"
        "\n"
        "    return-void\n"
        ".end method\n"
        "\n"
        ".method public startedGoingToSleep()V\n"
        "    .locals 2\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_raise_to_wake(str(out_dir)) is True

    helper = policy / "A52sxqRaiseToWakeHelper.smali"
    assert helper.is_file()
    htext = helper.read_text()
    assert ".super Landroid/hardware/TriggerEventListener;" in htext
    assert "oplus_customize_gesture_wake_up_arouse" in htext
    assert "const/16 v1, 0x19" in htext
    assert "getDefaultSensor(IZ)Landroid/hardware/Sensor;" in htext
    assert "getDefaultSensor(I)Landroid/hardware/Sensor;" in htext
    assert "requestTriggerSensor" in htext
    assert "cancelTriggerSensor" in htext
    assert "->wakeUp(JILjava/lang/String;)V" in htext
    assert "const/4 v3, 0x4" in htext, "WAKE_REASON_GESTURE"
    assert "a52sxq:raise_to_wake" in htext
    assert "->isInteractive()Z" in htext
    # branch polarity: interactive (nonzero) must SKIP the wakeup
    assert "if-nez v1, :cond_done" in htext
    # null context must fall through to return (not enter logic)
    assert "if-nez p0, :cond_begin" in htext
    # all null bails in onScreenOn must use if-eqz (jump when null)
    assert htext.count("if-eqz v0, :cond_done") >= 4
    assert ".field private static" not in htext, (
        "static fields must stay package-private"
    )
    assert htext.count(".catchall") == 3

    text = target.read_text()
    sleep_start = text.index(".method public startedGoingToSleep()V")
    sleep_end = text.index(".end method", sleep_start)
    sleep_body = text[sleep_start:sleep_end]
    assert (
        "A52sxqRaiseToWakeHelper;->onScreenOff(Landroid/content/Context;)V"
        in sleep_body
    )
    assert "->mContext:Landroid/content/Context;" in sleep_body

    wake_start = text.index(".method public finishedWakingUp()V")
    wake_end = text.index(".end method", wake_start)
    wake_body = text[wake_start:wake_end]
    assert (
        "A52sxqRaiseToWakeHelper;->onScreenOn(Landroid/content/Context;)V"
        in wake_body
    )

    before = target.read_bytes()
    helper_before = helper.read_bytes()
    assert _patch_a52sxq_raise_to_wake(str(out_dir)) is False, (
        "must be idempotent"
    )
    assert target.read_bytes() == before
    assert helper.read_bytes() == helper_before


def test_a52sxq_efficiency_props():
    repo = Path(__file__).resolve().parents[1]
    props = (repo / "device/a52sxq/system.prop").read_text()

    for entry in (
        "persist.log.tag.AudioBoost=S",
        "persist.log.tag.AudioTrackExtImpl=S",
        "persist.log.tag.bluetooth-a2dp-aidl=W",
        "persist.sys.midasd.enable=0",
        "persist.sys.horae.enable=0",
        "sys.oplus.minidump=off",
        "persist.bluetooth.snooplogfilter.profiles.a2dp.enabled=false",
    ):
        assert entry in props


def test_patch_performance_manager_stub(tmp_path):
    from port.oplus import _patch_performance_manager_stub

    target_dir = tmp_path / "smali/android/os"
    target_dir.mkdir(parents=True)
    target = target_dir / "PerformanceManager.smali"
    target.write_text(
        ".class public Landroid/os/PerformanceManager;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".method private static blacklist getPerformanceService()Lvendor/oplus/hardware/performance/IPerformance;\n"
        "    .locals 4\n"
        "\n"
        '    const-string/jumbo v0, "vendor.oplus.hardware.performance.IPerformance/default"\n'
        "\n"
        "    sget-object v1, Landroid/os/PerformanceManager;->sPerformanceService:Lvendor/oplus/hardware/performance/IPerformance;\n"
        "\n"
        "    return-object v1\n"
        ".end method\n"
    )

    assert _patch_performance_manager_stub(str(tmp_path)) is True

    text = target.read_text()
    assert (
        "    .locals 1\n\n    const/4 v0, 0x0\n\n    return-object v0" in text
    )
    assert "ServiceManager" not in text
    assert _patch_performance_manager_stub(str(tmp_path)) is False, (
        "must be idempotent"
    )


def test_patch_a52sxq_cryptoeng_installs_service_and_hook(tmp_path):
    from port.oplus import (
        _A52SXQ_CRYPTOENG_SMALI_DIR,
        _patch_a52sxq_cryptoeng,
    )

    out_dir = tmp_path / "out"
    display = out_dir / "smali_classes2/com/android/server/display"
    display.mkdir(parents=True)
    dms = display / "DisplayManagerServiceExtImpl.smali"
    dms.write_text(
        ".class public Lcom/android/server/display/DisplayManagerServiceExtImpl;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".method public constructor <init>(Ljava/lang/Object;)V\n"
        "    .locals 2\n"
        "\n"
        "    invoke-direct {p0}, Ljava/lang/Object;-><init>()V\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_cryptoeng(str(out_dir)) is True

    svc = (
        out_dir
        / "smali_classes2/com/android/server/a52sxq/A52sxqCryptoengService.smali"
    )
    assert svc.is_file(), "classes go into the same dex as the hook site"
    smali = svc.read_text()
    assert "vendor.oplus.hardware.cryptoeng.ICryptoeng" in smali
    assert "/data/system/a52sxq_privacy_pwd.bin" in smali
    assert "markVintfStability" not in smali, (
        "an undeclared VINTF binder would be refused by servicemanager"
    )
    assert (
        out_dir / "smali_classes2/com/android/server/a52sxq/"
        "A52sxqCryptoengService$Slot.smali"
    ).is_file()

    text = dms.read_text()
    super_pos = text.index("invoke-direct {p0}, Ljava/lang/Object;-><init>()V")
    hook_pos = text.index("A52sxqCryptoengService;->register()V")
    assert super_pos < hook_pos < text.index("return-void")

    assert _patch_a52sxq_cryptoeng(str(out_dir)) is False, "must be idempotent"

    src = os.path.join(
        _A52SXQ_CRYPTOENG_SMALI_DIR,
        "..",
        "src",
        "com",
        "android",
        "server",
        "a52sxq",
        "A52sxqCryptoengService.java",
    )
    assert os.path.isfile(src), "keep the Java source next to the smali"


def test_patch_a52sxq_display_panel_feature_stub(tmp_path):
    from port.oplus import (
        _patch_a52sxq_display_panel_feature_stub,
        _A52SXQ_PANEL_STUB_SMALI,
    )

    out_dir = tmp_path / "out"
    display = out_dir / "smali/com/android/server/display"
    display.mkdir(parents=True)
    dms = display / "DisplayManagerServiceExtImpl.smali"
    dms.write_text(
        ".class public Lcom/android/server/display/DisplayManagerServiceExtImpl;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".method public constructor <init>(Ljava/lang/Object;)V\n"
        "    .locals 2\n"
        "\n"
        "    invoke-direct {p0}, Ljava/lang/Object;-><init>()V\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_display_panel_feature_stub(str(out_dir)) is True

    stub = display / "A52sxqDisplayPanelFeatureStub.smali"
    assert stub.is_file()
    text = dms.read_text()
    assert "A52sxqDisplayPanelFeatureStub;->registerOnce()V" in text
    super_pos = text.index("invoke-direct {p0}, Ljava/lang/Object;-><init>()V")
    hook_pos = text.index("registerOnce")
    ret_pos = text.index("return-void")
    assert super_pos < hook_pos < ret_pos, (
        "registerOnce must run inside the constructor after Object.<init>"
    )

    assert _patch_a52sxq_display_panel_feature_stub(str(out_dir)) is False, (
        "must be idempotent"
    )

    smali = _A52SXQ_PANEL_STUB_SMALI
    assert "markVintfStability" not in smali, (
        "system-stability binder must not mark vintf stability"
    )
    assert "ServiceManager;->addService" in smali
    assert (
        "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature/default"
        in smali
    )
    assert "const/16 v5, 0xd3" in smali, "SystemUI queries 0xd3 for local HBM"
    assert "const/16 v5, 0x10" in smali, "0xd3 must report the HBM bit (0x10)"
    assert "const/16 v5, 0xd9" in smali
    assert "const/4 v5, 0x7" in smali, "0xd9 must report 0x7 caps"
    assert "aput v5, v4, v2" in smali
    assert "if-gtz v3, :cond_have_len" in smali, "positive len must allocate"
    assert "if-ne v2, v5, :cond_write_arr" in smali, "fill only for 0xd9"
    assert "0xffffff" in smali and "0xfffffe" in smali
    assert "86d5512f98a34fe15c70d7bb459d3f7e853bcde3" in smali
    assert "invoke-super {p0, p1, p2, p3, p4}" in smali
    assert ".catchall" in smali

    before = dms.read_bytes()
    assert _patch_a52sxq_display_panel_feature_stub(str(out_dir)) is False, (
        "must be idempotent"
    )
    assert dms.read_bytes() == before


def test_patch_a52sxq_display_panel_stub_pwm_hook(tmp_path):
    from port.oplus import (
        _patch_a52sxq_display_panel_feature_stub,
    )

    out_dir = tmp_path / "out"
    display = out_dir / "smali/com/android/server/display"
    display.mkdir(parents=True)
    (display / "DisplayManagerServiceExtImpl.smali").write_text(
        ".class public Lcom/android/server/display/DisplayManagerServiceExtImpl;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".method public constructor <init>(Ljava/lang/Object;)V\n"
        "    .locals 2\n"
        "\n"
        "    invoke-direct {p0}, Ljava/lang/Object;-><init>()V\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )
    policy = out_dir / "smali_classes2/com/android/server/policy"
    policy.mkdir(parents=True)
    pwm = policy / "PhoneWindowManagerExtImpl.smali"
    pwm.write_text(
        ".class public Lcom/android/server/policy/PhoneWindowManagerExtImpl;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".method public finishedWakingUp()V\n"
        "    .locals 15\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_display_panel_feature_stub(str(out_dir)) is True
    text = pwm.read_text()
    assert "A52sxqDisplayPanelFeatureStub;->registerOnce()V" in text
    mstart = text.index(".method public finishedWakingUp()V")
    mend = text.index(".end method", mstart)
    assert "registerOnce" in text[mstart:mend], (
        "registerOnce must land inside finishedWakingUp"
    )
    assert _patch_a52sxq_display_panel_feature_stub(str(out_dir)) is False, (
        "pwm hook must be idempotent"
    )


def test_install_a52sxq_vintf_manifest(tmp_path):
    from port.oplus import _install_a52sxq_vintf_manifest

    system_ext = tmp_path / "system_ext"
    system_ext.mkdir()
    messages = []
    ctx = PatchContext(
        partition_dirs={"system_ext": str(system_ext)},
        image_files={},
        log=messages.append,
    )
    _install_a52sxq_vintf_manifest(ctx)
    target = (
        system_ext
        / "etc"
        / "vintf"
        / "manifest"
        / "a52sxq_displaypanelfeature.xml"
    )
    assert target.is_file()
    text = target.read_text()
    assert 'type="framework"' in text
    assert "vendor.oplus.hardware.displaypanelfeature" in text
    assert "IDisplayPanelFeature/default" in text
    assert target.stat().st_mode & 0o777 == 0o644
    _install_a52sxq_vintf_manifest(ctx)
    assert target.is_file()


def test_a52sxq_smart_charge_limit_smali():
    from port.oplus import _battery_helpers_smali

    fields = {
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
    smali = _battery_helpers_smali(
        "Lcom/android/server/OplusBatteryService;", fields
    )

    assert "batt_full_capacity" in smali
    assert "batt_slate_mode" not in smali
    assert "regular_charge_protection_switch" in smali
    assert "charge_protection_switch" in smali
    assert "regular_charge_battery_level" in smali
    assert "const/16 v2, 0x50" in smali, "default cap 80"
    assert "const/16 v1, 0x3c" in smali, "clamp floor 60"
    assert "sLastChargeCap" in smali
    assert "= -0x1" in smali
    assert "Ljava/lang/String;->valueOf(I)Ljava/lang/String;" in smali
    assert "mysticSyncSamsungChargeLimitLocked()V" in smali
    # sync is invoked from the patch method tail
    assert (
        "invoke-direct {p0}, Lcom/android/server/OplusBatteryService;->mysticSyncSamsungChargeLimitLocked()V"
        in smali
    )
    # branch polarity: enabled (nonzero) jumps to enabled logic
    assert "if-nez v1, :cond_enabled" in smali
    # skip write when unchanged
    assert "if-eq v1, v0, :cond_ret" in smali
    # no manual hysteresis (kernel handles it)
    assert "add-int/lit8 v0, v0, -0x2" not in smali


def test_a52sxq_udfps_no_sf_dim_and_pointer_size():
    from port.oplus import _A52SXQ_UDFPS_HELPER_SMALI

    helper = _A52SXQ_UDFPS_HELPER_SMALI
    # Verified live: a SurfaceFlinger dim layer on top of the kernel's own FOD
    # dim made captures worse, so the helper no longer shows one.
    assert "setColorLayer()" not in helper
    assert "Transaction;->setCrop(Landroid/view/SurfaceControl;Landroid/graphics/Rect;)" not in helper
    # enrollment circle 238 px wide, authentication circle smaller
    assert ".field private static final ENROLL_RADIUS:F = 119.0f" in helper
    assert ".field private static final AUTH_RADIUS:F = 80.0f" in helper


def test_a52sxq_fod_scaling_udfps_optical(tmp_path):
    from port.oplus import _patch_a52sxq_fod_services

    aidl = (
        tmp_path
        / "smali/com/android/server/biometrics/sensors/fingerprint/aidl"
    )
    aidl.mkdir(parents=True)
    (aidl / "AidlResponseHandler.smali").write_text(
        ".class public Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".method public onEnrollmentProgress(II)V\n"
        "    .locals 4\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_fod_services(str(tmp_path)) is True
    text = (aidl / "AidlResponseHandler.smali").read_text()
    assert "ro.vendor.fingerprint.type" in text
    assert "udfps_optical" in text
    assert "uses_percentage_samples" not in text


def test_a52sxq_unadapted_sense_smali_aborts(tmp_path):
    from port.oplus import _check_a52sxq_sense_smali

    sense = tmp_path / "com/android/server/biometrics/sensors/face/sense"
    sense.mkdir(parents=True)
    (sense / "SenseProvider.smali").write_text(
        ".method public getServiceProviderWrapper()LX;"
    )
    (sense / "SenseUtils.smali").write_text(".method public canUseProvider()Z")
    with pytest.raises(RuntimeError, match="not adapted for ColorOS"):
        _check_a52sxq_sense_smali(str(tmp_path))
    (sense / "SenseUtils.smali").write_text(
        ".method maybeRedirectFaceEnroll(Landroid/content/Intent;)V"
    )
    _check_a52sxq_sense_smali(str(tmp_path))


def test_a52sxq_face_enroll_redirect():
    if not (Path(__file__).resolve().parents[1] / "a52sxq_stock").is_dir():
        pytest.skip("a52sxq_stock not present")
    repo = Path(__file__).resolve().parents[1]
    utils = (
        repo / "device/a52sxq/coloros/face/sense_smali/com/android/server/biometrics"
        "/sensors/face/sense/SenseUtils.smali"
    ).read_text()

    assert (
        ".method public static maybeRedirectFaceEnroll(Landroid/content/Intent;)V"
        in utils
    )
    assert "com.oplus.settings.feature.face.FaceEnrollNewActivity" in utils
    assert "com.oplus.settings.feature.face.FaceEnrollOldActivity" in utils
    assert "com.android.settings.biometrics.face.FaceEnroll" in utils
    assert "co.aospa.sense.activities.EnrollActivity" in utils
    assert "setClassName" in utils
    assert "if-nez v1, :cond_redirect" in utils, "match must jump to redirect"
    # ColorOS double-underscore token must be copied to the AOSP key
    assert '"face_hw_auth__token"' in utils
    assert '"hw_auth_token"' in utils
    assert "getByteArrayExtra" in utils
    assert "putExtra(Ljava/lang/String;[B)" in utils
    assert "hasExtra" in utils
    assert "if-nez v1, :cond_have_token" in utils, (
        "existing hw_auth_token must skip the copy"
    )
    assert "if-eqz v1, :cond_have_token" in utils, (
        "null oplus token must skip putExtra"
    )
    assert "redirecting FaceEnroll" in utils
    token_pos = utils.index("face_hw_auth__token")
    setcls_pos = utils.index("setClassName")
    assert token_pos < setcls_pos, "token copy must precede setClassName"


def test_a52sxq_oha_support_disabled():
    from port.oplus import _DISABLE_FEATURES_BY_FILE

    assert (
        "oplus.software.display.oha_support"
        in _DISABLE_FEATURES_BY_FILE[
            "etc/permissions/oplus.product.display_features.xml"
        ]
    )


def test_megvii_affinity_is_atomic_and_worker_only():
    from port.oplus import _patch_megvii_worker_affinity
    data = bytearray(0x29BB8)
    data[0x156CC:0x156D4] = bytes.fromhex('e003142ac70d0094')
    data[0x21114:0x2111C] = bytes.fromhex('0001403935dfff97')
    data[0x29BB0:] = bytes.fromhex('e003332a8ebcff97')
    assert _patch_megvii_worker_affinity(bytes(data)) == data
    data[0x29AA8:0x29AB0] = bytes.fromhex('00014039d0bcff97')
    patched = _patch_megvii_worker_affinity(bytes(data))
    for pos in (0x156CC, 0x21114, 0x29AA8):
        data[pos:pos + 4] = (0x528001E0).to_bytes(4, 'little')
    assert patched == data
    assert _patch_megvii_worker_affinity(patched) == patched


def test_a52sxq_boot_setup_sh_syntax():
    repo = Path(__file__).resolve().parents[1]
    script = repo / "device/a52sxq/bin/a52sxq-boot-setup.sh"
    result = subprocess.run(["sh", "-n", str(script)], capture_output=True)
    assert result.returncode == 0, result.stderr.decode()
    text = script.read_text()
    assert "aot_enable,1" in text
    assert "haptic_feedback_intensity" in text
    assert "ReceiveSurfaceService" in text
    assert "nearby.sharing.SharingTileService 2>/dev/null" in text
    assert "nearby.sharing.main.MainActivity" in text
    assert "nearby.sharing.main.SettingsMainActivity" in text
    assert "deviceidle whitelist" in text
    assert "com.oplus.deepthinker" in text
    # preinstalled Google apps + Gboard as the default IME
    assert "pm enable com.google.android.inputmethod.latin" in text
    assert "pm enable com.android.chrome" in text
    assert (
        "ime set com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME"
        in text
    )
    assert "com.google.android.inputmethod.latin com.android.chrome" in text
    # 2025-12-09 user-requested removals
    assert "com.heytap.health" in text
    assert "andes.oplus.documentsreader" in text
    assert "com.oplus.consumerIRApp" in text


def test_a52sxq_preinstalled_google_apps(tmp_path):
    # Optional: Global donors already ship Gboard and Chrome.
    if not (Path(__file__).resolve().parents[1] / "a52sxq_stock/gms").is_dir():
        pytest.skip("a52sxq_stock/gms not present")
    import inspect

    import port.cli as port

    repo = Path(__file__).resolve().parents[1]
    for name in ("Gboard", "Chrome"):
        apk = repo / "a52sxq_stock" / "gms" / f"{name}.apk"
        assert apk.is_file(), f"{name}.apk missing from a52sxq_stock/gms"
        assert apk.stat().st_size > 10_000_000

    # the staging block copies them into my_product/app/<Name>/
    src = inspect.getsource(port.apply_a52sxq_patches)
    assert 'for name in ("Gboard", "Chrome")' in src
    assert '"my_product", "app", name, f"{name}.apk"' in src


def test_a52sxq_wifi_fix_sh_syntax():
    repo = Path(__file__).resolve().parents[1]
    script = repo / "device/a52sxq/bin/a52sxq-wifi-fix.sh"
    assert script.is_file()
    result = subprocess.run(["sh", "-n", str(script)], capture_output=True)
    assert result.returncode == 0, result.stderr.decode()
    text = script.read_text()
    for key in (
        "gEnableDFSChnlScan",
        "hostscan_adaptive_dwell_mode",
        "gPassiveMaxChannelTime",
        "gPassiveMaxChannelTimeConc",
    ):
        assert key in text
    assert "vendor_configs_file" in text
    assert "mount --bind" in text


def test_a52sxq_init_rc_charge_cap_perms():
    repo = Path(__file__).resolve().parents[1]
    rc = (
        repo / "device/a52sxq/init/init.a52sxq.rc"
    ).read_text()
    assert (
        "chown system system /sys/class/power_supply/battery/batt_full_capacity"
        in rc
    )
    assert (
        "chmod 0664 /sys/class/power_supply/battery/batt_full_capacity" in rc
    )
    assert "a52sxq_wifi_fix" in rc


def test_a52sxq_tier12_props():
    repo = Path(__file__).resolve().parents[1]
    props = (repo / "device/a52sxq/system.prop").read_text()
    for entry in (
        "ro.hwui.texture_cache_size=96",
        "ro.hwui.layer_cache_size=64",
        "persist.oplus.display.vrr=0",
        "persist.log.tag.DmtpClient=S",
        "persist.log.tag.PerformanceManager=S",
    ):
        assert entry in props
    assert "ro.vendor.fingerprint.uses_percentage_samples" not in props


def test_patch_a52sxq_global_gms(tmp_path):
    from port.oplus import _patch_a52sxq_global_gms

    my_product = tmp_path / "my_product"
    perms = my_product / "etc" / "permissions"
    perms.mkdir(parents=True)
    target = perms / "oplus_google_cn_gms_features.xml"
    target.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<permissions>\n"
        '    <feature name="cn.google.services" />\n'
        '    <feature name="com.google.android.feature.services_updater" />\n'
        "</permissions>\n"
    )
    messages = []
    ctx = PatchContext(
        partition_dirs={"my_product": str(my_product)},
        image_files={},
        log=messages.append,
    )

    _patch_a52sxq_global_gms(ctx)
    text = target.read_text()
    assert "cn.google.services" not in text
    assert "services_updater" not in text
    assert "com.google.android.feature.GOOGLE_BUILD" in text
    assert "com.google.android.feature.GOOGLE_EXPERIENCE" in text
    assert "com.google.android.feature.EXCHANGE_6_2" in text
    assert text.count("<feature") == 3

    before = target.read_bytes()
    _patch_a52sxq_global_gms(ctx)
    assert target.read_bytes() == before, "must be idempotent"

    # no-op when the file is absent
    target.unlink()
    _patch_a52sxq_global_gms(ctx)
    assert not target.exists()


def test_patch_a52sxq_aod_dt2w(tmp_path):
    from port.oplus import (
        _patch_a52sxq_aod_dt2w,
        _A52SXQ_AOD_DT2W_SMALI,
    )

    out_dir = tmp_path / "out"
    policy = out_dir / "smali_classes3/com/android/server/policy"
    policy.mkdir(parents=True)
    pwm = policy / "PhoneWindowManager.smali"
    pwm.write_text(
        ".class public Lcom/android/server/policy/PhoneWindowManager;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        ".field mContext:Landroid/content/Context;\n"
        ".field mPowerManager:Landroid/os/PowerManager;\n"
        "\n"
        ".method public interceptMotionBeforeQueueingNonInteractive(IIIJI)I\n"
        "    .locals 10\n"
        "\n"
        "    and-int/lit8 v0, p6, 0x1\n"
        "\n"
        "    const/4 v1, 0x0\n"
        "\n"
        "    const/4 v2, 0x1\n"
        "\n"
        "    return v1\n"
        ".end method\n"
        "\n"
        ".method public startedGoingToSleep(IIZ)V\n"
        "    .locals 2\n"
        "\n"
        "    return-void\n"
        ".end method\n"
        "\n"
        ".method public finishedWakingUp(II)V\n"
        "    .locals 2\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_aod_dt2w(str(out_dir)) is True

    assert (policy / "A52sxqAodDt2wHelper.smali").is_file()
    text = pwm.read_text()
    assert "A52sxqAodDt2wHelper;->onNonInteractiveMotion" in text
    assert "invoke-static/range {v0 .. v4}" in text
    mstart = text.index(
        ".method public interceptMotionBeforeQueueingNonInteractive"
    )
    mend = text.index(".end method", mstart)
    assert "onNonInteractiveMotion" in text[mstart:mend]
    # marshalling: (ctx, pm, p1 displayId, p2 source, p3 action)
    assert "move-object/from16 v6, p0" in text
    assert "move/from16 v2, p1" in text
    assert "move/from16 v3, p2" in text
    assert "move/from16 v4, p3" in text
    assert "iget-object v0, v6" in text
    hook_pos = text.index("onNonInteractiveMotion")
    orig_pos = text.index("and-int/lit8 v0, p6, 0x1")
    assert hook_pos < orig_pos, "hook must precede original body"

    smali = _A52SXQ_AOD_DT2W_SMALI
    # uptimeMillis clock domain, not event nanos
    assert "Landroid/os/SystemClock;->uptimeMillis()J" in smali
    assert "0xf4240" not in smali, "must not divide event nanos"
    # gate on displayId == 0 and touchscreen source
    assert "if-eqz p2, :cond_ret" in smali
    assert "and-int/lit16 v0, p3, 0x1002" in smali
    assert "if-ne v0, v1, :cond_ret" in smali, "non-touchscreen must bail"
    assert "if-eqz p0, :cond_ret" in smali
    assert "if-eqz p1, :cond_ret" in smali
    # post-sleep grace + post-wake cooldown
    assert "const-wide/16 v8, 0x190" in smali, "400ms post-sleep grace"
    assert "const-wide/16 v8, 0x1f4" in smali, "500ms post-wake cooldown"
    # UP branch: 250ms max hold, arms the second tap
    assert "const-wide/16 v8, 0xfa" in smali, "250ms max hold"
    # second-tap windows: 60ms lower, 400ms upper, 20ms since UP
    assert "const-wide/16 v8, 0x3c" in smali, "60ms lower bound"
    assert "const-wide/16 v8, 0x14" in smali, "20ms since first UP"
    # CANCEL / POINTER_DOWN reset
    assert "const/4 v0, 0x3" in smali
    assert "and-int/lit16 v0, v11, 0xff" in smali
    # ColorOS gesture master toggle + per-user reads
    assert "oplus_customize_gesture_open_type" in smali
    assert "oplus_customize_double_touch" in smali
    assert (
        "getIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)I"
        in smali
    )
    assert "const/4 v5, -0x2" in smali, "USER_CURRENT"
    assert "const/16 v0, 0xf" in smali, "WAKE_REASON_TAP"
    assert "wakeUp(JILjava/lang/String;)V" in smali
    assert "a52sxq:aod_dt2w" in smali
    assert ".catchall" in smali
    # sleep/wake resets
    assert "onSleep()V" in smali
    assert "onWake()V" in smali

    # sleep/wake hooks landed in PhoneWindowManager
    assert "A52sxqAodDt2wHelper;->onSleep()V" in text
    assert "A52sxqAodDt2wHelper;->onWake()V" in text
    assert text.index("A52sxqAodDt2wHelper;->onSleep()V") != text.index(
        "A52sxqAodDt2wHelper;->onWake()V"
    )

    before = pwm.read_bytes()
    helper_before = (policy / "A52sxqAodDt2wHelper.smali").read_bytes()
    assert _patch_a52sxq_aod_dt2w(str(out_dir)) is False, "must be idempotent"
    assert pwm.read_bytes() == before
    assert (policy / "A52sxqAodDt2wHelper.smali").read_bytes() == helper_before


def test_a52sxq_usb_init_ffs_mtp(tmp_path):
    from port.oplus import _patch_a52sxq_usb_init

    # Exercise system-as-root layout (<part>/system/etc/init/hw) as used by a52sxq_port.
    hw = tmp_path / "system" / "system" / "etc" / "init" / "hw"
    hw.mkdir(parents=True)
    configfs = hw / "init.usb.configfs.rc"
    configfs.write_text(
        "on property:sys.usb.config=none && property:sys.usb.configfs=1 "
        "&& property:persist.adb.tls_server.enable=1\n"
        '    write /config/usb_gadget/g1/UDC "none"\n'
        "    setprop sys.usb.ffs.ready 0\n"
        "\n"
        "on property:sys.usb.config=mtp && property:sys.usb.configfs=1\n"
        "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
        "\n"
        "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=mtp,adb"
        " && property:sys.usb.configfs=1\n"
        "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
        "\n"
        "on property:sys.usb.config=ptp && property:sys.usb.configfs=1\n"
        "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
        "\n"
        "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=ptp,adb"
        " && property:sys.usb.configfs=1\n"
        "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
        "\n"
        "on property:sys.usb.config=none && property:sys.usb.configfs=1\n"
        "    rm /config/usb_gadget/g1/configs/b.1/f1\n"
        "    rm /config/usb_gadget/g1/configs/b.1/f2\n"
        "    rm /config/usb_gadget/g1/configs/b.1/f3\n"
    )
    usb_rc = hw / "init.usb.rc"
    usb_rc.write_text(
        "#ifdef OPLUS_FEATURE_STORAGE_USB\n"
        "#Xuefeng.Peng@ANDROID.STORAGE.2112625, 2019/07/03, Add for set"
        " default sys.usb.config on boot as sometimes time sequence"
        " changed cause sys.usb.config can not be set by"
        " persist.sys.usb.config\n"
        "on boot && property:persist.vendor.usb.config=*\n"
        "    setprop sys.usb.config ${persist.vendor.usb.config}\n"
        "    setprop persist.sys.usb.config ${persist.vendor.usb.config}\n"
        "#endif/*OPLUS_FEATURE_STORAGE_USB*/\n"
    )
    messages = []
    ctx = PatchContext(
        partition_dirs={"system": str(tmp_path / "system")},
        image_files={},
        log=messages.append,
    )

    _patch_a52sxq_usb_init(ctx)

    text = configfs.read_text()
    # Wi-Fi ADB "none" block must NOT clear ffs.ready
    tls_none = text.split("persist.adb.tls_server.enable=1\n", 1)[1]
    assert "setprop sys.usb.ffs.ready 0" not in tls_none.split("on ")[0]
    # teardown covers f1..f9 + os_desc/b.1
    for i in range(1, 10):
        assert f"rm /config/usb_gadget/g1/configs/b.1/f{i}" in text
    assert "rm /config/usb_gadget/g1/os_desc/b.1" in text
    # legacy triggers gated to use_ffs_mtp=0
    assert (
        "on property:sys.usb.config=mtp && property:sys.usb.configfs=1 "
        "&& property:vendor.usb.use_ffs_mtp=0" in text
    )
    assert (
        "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=mtp,adb"
        " && property:sys.usb.configfs=1 && property:vendor.usb.use_ffs_mtp=0"
        in text
    )
    # new ffs.mtp / ffs.ptp triggers with Google IDs + os_desc + UDC
    assert "# a52sxq ffs-mtp usb fix" in text
    assert "vendor.usb.use_ffs_mtp=1" in text
    assert "write /config/usb_gadget/g1/idVendor 0x18d1" in text
    for product in ("0x4ee1", "0x4ee2", "0x4ee5", "0x4ee6"):
        assert f"write /config/usb_gadget/g1/idProduct {product}" in text
    assert "symlink /config/usb_gadget/g1/functions/ffs.mtp" in text
    assert "symlink /config/usb_gadget/g1/functions/ffs.ptp" in text
    assert "write /config/usb_gadget/g1/UDC ${sys.usb.controller}" in text
    # each vendor.usb.use_ffs_mtp=1 block must clear stale f1..f9 + os_desc/b.1 before symlinking
    ffs_section = text.split("# a52sxq ffs-mtp usb fix", 1)[1]
    assert ffs_section.count("rm /config/usb_gadget/g1/configs/b.1/f9") == 4
    assert ffs_section.count("rm /config/usb_gadget/g1/os_desc/b.1") == 4

    # boot-time persist.vendor.usb.config clobber dropped
    usb_text = usb_rc.read_text()
    assert "on boot && property:persist.vendor.usb.config=*" not in usb_text
    assert "# a52sxq ffs-mtp usb fix" in usb_text

    # idempotent
    before = configfs.read_bytes()
    before_rc = usb_rc.read_bytes()
    _patch_a52sxq_usb_init(ctx)
    assert configfs.read_bytes() == before
    assert usb_rc.read_bytes() == before_rc


def test_a52sxq_selinux_enforcing_mac_permissions_and_cil(tmp_path):
    if not (Path(__file__).resolve().parents[1] / "a52sxq_stock").is_dir():
        pytest.skip("a52sxq_stock not present")
    from port.oplus import (
        _extract_apk_v2_cert_hex,
        _patch_a52sxq_selinux_enforcing,
    )

    repo = Path(__file__).resolve().parents[1]
    nfc_apk = repo / "a52sxq_stock/nfc/priv-app/NfcNci/NfcNci.apk"
    sense_apk = repo / "a52sxq_stock/face/ParanoidSense.apk"
    assert nfc_apk.is_file() and sense_apk.is_file()

    nfc_cert = _extract_apk_v2_cert_hex(str(nfc_apk))
    sense_cert = _extract_apk_v2_cert_hex(str(sense_apk))
    assert nfc_cert and len(nfc_cert) == 2082
    assert sense_cert and len(sense_cert) == 2082
    assert nfc_cert != sense_cert

    system = tmp_path / "system"
    selinux = system / "etc" / "selinux"
    selinux.mkdir(parents=True)
    (system / "build.prop").write_text("ro.build.version.release=17\n")
    (selinux / "plat_mac_permissions.xml").write_text(
        '<?xml version="1.0" encoding="iso-8859-1"?>'
        "<policy>"
        '<signer signature="aa"><seinfo value="media"/></signer>'
        "</policy>"
    )
    (selinux / "plat_file_contexts").write_text(
        "/dev/(null|zero|full|random|urandom) u:object_r:null_device:s0\n"
        "/(dev|sys|proc|data)\\.?.* u:object_r:device:s0\n"
    )
    system_ext = tmp_path / "system_ext"
    se_selinux = system_ext / "etc" / "selinux"
    se_selinux.mkdir(parents=True)
    (se_selinux / "system_ext_service_contexts").write_text(
        "vendor.oplus.hardware.athena.IAthenaService/default "
        "u:object_r:athena_service:s0\n"
    )
    (se_selinux / "system_ext_sepolicy.cil").write_text(
        "(typeattributeset hal_athena_service_202604 (athena_service))\n"
    )
    (se_selinux / "system_ext_sepolicy_debug.cil").write_text(
        "(typeattributeset hal_athena_service_202604 (athena_service))\n"
    )
    messages = []
    ctx = PatchContext(
        partition_dirs={
            "system": str(system),
            "system_ext": str(system_ext),
        },
        image_files={},
        log=messages.append,
    )

    _patch_a52sxq_selinux_enforcing(ctx)

    mac = (selinux / "plat_mac_permissions.xml").read_text()
    assert (
        f'<signer signature="{nfc_cert}"><seinfo value="nfc"/></signer>' in mac
    )
    assert (
        f'<signer signature="{sense_cert}"><seinfo value="platform"/></signer>'
        in mac
    )
    assert mac.index("</policy>") > mac.index(nfc_cert)

    fc = (selinux / "plat_file_contexts").read_text()
    assert "/dev/ion u:object_r:ion_device:s0" in fc
    assert "/dev/kmsg_debug u:object_r:kmsg_debug_device:s0" in fc

    svc = (se_selinux / "system_ext_service_contexts").read_text()
    assert (
        "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature/default "
        "u:object_r:a52sxq_displaypanelfeature_service:s0" in svc
    )
    assert (
        "vendor.oplus.hardware.cryptoeng.ICryptoeng/default "
        "u:object_r:a52sxq_cryptoeng_service:s0" in svc
    )

    for cil_name in (
        "system_ext_sepolicy.cil",
        "system_ext_sepolicy_debug.cil",
    ):
        cil = (se_selinux / cil_name).read_text()
        assert "; a52sxq enforcing sepolicy" in cil
        assert "(type a52sxq_displaypanelfeature_service)" in cil
        assert "(type a52sxq_cryptoeng_service)" in cil
        assert (
            "(allow system_server a52sxq_cryptoeng_service "
            "(service_manager (add find)))" in cil
        )
        assert (
            "(allow system_app a52sxq_cryptoeng_service "
            "(service_manager (find)))" in cil
        )
        assert "(type a52sxq_init)" in cil
        assert "(typepermissive a52sxq_init)" in cil
        assert (
            "(allow init a52sxq_init (process (transition rlimitinh siginh noatsecure)))"
            in cil
        )
        assert (
            "(allow system_server a52sxq_displaypanelfeature_service (service_manager (add find)))"
            in cil
        )
        assert (
            "(allow domain a52sxq_displaypanelfeature_service (service_manager (find)))"
            in cil
        )
        assert (
            "(allow system_server sysfs_lcd_writable (file (read write open getattr)))"
            in cil
        )
        assert (
            "(allow system_server sysfs_battery (file (read write open getattr)))"
            in cil
        )
        assert "(allow netd proc_net (dir (add_name write)))" in cil
        assert (
            "(allow netd proc_net (file (create read write open getattr)))"
            in cil
        )
        assert (
            "(allow vendor_hal_perf_default sysfs (dir (add_name write)))"
            in cil
        )
        assert (
            "(allow system_app vendor_system_prop (file (read open getattr map)))"
            in cil
        )
        assert (
            "(allow cameraserver init (unix_stream_socket (connectto)))" in cil
        )
        assert "(allow platform_app sysfs_net (dir (search)))" in cil
        assert (
            "(allow mediaprovider vendor_hal_perf2_service (service_manager (find)))"
            in cil
        )
        assert (
            "(allow device_as_webcam vendor_hal_perf2_service (service_manager (find)))"
            in cil
        )
        # boot-AVC-derived allow set (device/a52sxq/sepolicy/a52sxq_boot_avcs.cil)
        assert "; a52sxq enforcing sepolicy: allow rules" in cil
        assert (
            "(allow vendor_sensors device (chr_file (open read write ioctl getattr map)))"
            in cil
        )
        assert (
            "(allow surfaceflinger default_android_service (service_manager (find)))"
            in cil
        )
        # relabelled /dev/ion + /dev/kmsg_debug consumers (enforcing boot)
        assert (
            "(allow hal_keymaster_default ion_device "
            "(chr_file (read write open ioctl getattr map)))" in cil
        )
        assert (
            "(allow tee ion_device (chr_file (read write open ioctl getattr map)))"
            in cil
        )
        assert (
            "(allow crash_dump kmsg_debug_device "
            "(chr_file (read write open getattr append)))" in cil
        )
        assert "(allow init oppo_reserve_file (dir (mounton)))" in cil
        assert (
            "(allow system_server sysfs_android_usb (dir (search open read)))"
            in cil
        )
        assert (
            "(allow system_server sysfs_android_usb "
            "(file (getattr open read map)))" in cil
        )

    # idempotent
    before_mac = (selinux / "plat_mac_permissions.xml").read_bytes()
    before_fc = (selinux / "plat_file_contexts").read_bytes()
    before_cil = (se_selinux / "system_ext_sepolicy.cil").read_bytes()
    _patch_a52sxq_selinux_enforcing(ctx)
    assert (selinux / "plat_mac_permissions.xml").read_bytes() == before_mac
    assert (selinux / "plat_file_contexts").read_bytes() == before_fc
    assert (se_selinux / "system_ext_sepolicy.cil").read_bytes() == before_cil


def test_a52sxq_selinux_context_cleanup_is_collision_only():
    import inspect

    import port.cli as port

    src = inspect.getsource(port.apply_a52sxq_patches)
    # only the colliding vendor.camera keys are dropped from the platform
    # contexts; sys.usb.configfs / ro.build.fingerprint & co keep their
    # platform typing so USB configfs works and enforcing boot passes
    assert (
        'fsops.drop_lines(os.path.join(selinux_dir, name), "vendor.camera")'
        in src
    )
    assert "sar_clean" not in src
    assert "pipeline.patch_selinux" not in src
    assert "binary.patch_init" in src  # still present, gated behind permissive


def test_a52sxq_fixed_120hz_and_duration_props(tmp_path):
    from port.cli import _append_props_dedup

    repo = Path(__file__).resolve().parents[1]
    props = (repo / "device/a52sxq/system.prop").read_text()

    for entry in (
        "ro.surface_flinger.enable_frame_rate_override=false",
        "ro.surface_flinger.use_content_detection_for_refresh_rate=false",
        "ro.surface_flinger.set_idle_timer_ms=0",
        "ro.surface_flinger.set_touch_timer_ms=0",
        "ro.surface_flinger.game_default_frame_rate_override=120",
        "debug.sf.auto_latch_unsignaled=1",
        "debug.sf.oplus_display_trace.enable=0",
        "ro.oplus.display.iris_systemui_disable_switch=1",
        "persist.log.tag.OplusBatteryService=S",
        "persist.log.tag.HoraeHelper=S",
        "persist.log.tag.OplusGpuMinidump=S",
        "persist.log.tag.Osense-BaseDecisionMaker=W",
        "persist.log.tag.OGuardManager_ModuleUsageUpdateHelper=W",
        "persist.log.tag.SystemUi--Keyguard=W",
        "persist.log.tag.SystemUi--Aod=W",
        "persist.log.tag.SystemUi--Notification=W",
    ):
        assert entry in props, f"{entry} missing from system.prop"

    key = "ro.surface_flinger.game_default_frame_rate_override"
    target = tmp_path / "build.prop"
    target.write_text(f"{key}=60\n")
    _append_props_dedup(str(target), props.splitlines())
    assert [line for line in target.read_text().splitlines() if line.startswith(key + "=")] == [f"{key}=120"]

    # duration-based offsets come from Samsung's vendor build.prop — the ROM
    # must not duplicate them with conflicting values
    assert "use_phase_offsets_as_durations" not in props
    assert "debug.sf.late.sf.duration" not in props
    assert "debug.sf.early.sf.duration" not in props


def test_a52sxq_init_rc_uses_a52sxq_init_seclabel():
    repo = Path(__file__).resolve().parents[1]
    rc = (
        repo / "device/a52sxq/init/init.a52sxq.rc"
    ).read_text()
    assert "seclabel u:r:su:s0" not in rc
    assert rc.count("seclabel u:r:a52sxq_init:s0") == 2


def test_a52sxq_usb_plugged_type_patch(tmp_path):
    from port.oplus import _patch_a52sxq_usb_plugged_type

    bs_dir = tmp_path / "smali" / "com" / "android" / "server"
    bs_dir.mkdir(parents=True)
    bs_path = bs_dir / "BatteryService.smali"
    bs_path.write_text(
        """.class public final Lcom/android/server/BatteryService;
.super Lcom/android/server/SystemService;

.method private static plugType(Landroid/hardware/health/HealthInfo;)I
    .locals 1

    iget-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerAcOnline:Z

    if-eqz v0, :cond_0

    const/4 v0, 0x1

    return v0

    :cond_0
    iget-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerUsbOnline:Z

    if-eqz v0, :cond_1

    const/4 v0, 0x2

    return v0

    :cond_1
    const/4 v0, 0x0

    return v0
.end method

.method public onBootPhase(I)V
    .locals 6

    const/16 v0, 0x226

    if-ne p1, v0, :cond_0

    iget-object v0, p0, Lcom/android/server/BatteryService;->mLock:Ljava/lang/Object;

    monitor-enter v0

    :try_start_1
    invoke-direct {p0}, Lcom/android/server/BatteryService;->updateBatteryWarningLevelLocked()V

    monitor-exit v0

    goto :goto_0

    :catchall_0
    move-exception v1

    monitor-exit v0
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    throw v1

    :cond_0
    :goto_0
    return-void
.end method
"""
    )

    assert _patch_a52sxq_usb_plugged_type(str(tmp_path)) is True

    receiver = bs_dir / "A52sxqUsbStateReceiver.smali"
    assert receiver.is_file()
    receiver_text = receiver.read_text()
    assert "a52sxqOnUsbConfigured()V" in receiver_text
    assert '"configured"' in receiver_text

    text = bs_path.read_text()
    assert "a52sxqUsbDataActive()Z" in text
    assert "/sys/class/android_usb/android0/state" in text
    assert '"CONFIGURED"' in text
    assert ":cond_a52sxq_ac" in text
    assert "a52sxqOnUsbConfigured()V" in text
    assert "a52sxqRegisterUsbReceiver()V" in text

    plug_block = text.split(".method private static plugType")[1].split(
        ".end method"
    )[0]
    assert "iput-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerAcOnline:Z" in plug_block
    assert "iput-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerUsbOnline:Z" in plug_block
    assert "const/4 v0, 0x2" in plug_block
    # Latch survives a gadget function switch; cleared on the AC-offline branch.
    assert ".field private static sA52sxqUsbLatched:Z" in text
    assert "sput-boolean v1, Lcom/android/server/BatteryService;->sA52sxqUsbLatched:Z" in text
    assert "sget-boolean v0, Lcom/android/server/BatteryService;->sA52sxqUsbLatched:Z" in text
    off = plug_block.index(":cond_0\n", plug_block.index(":cond_a52sxq_ac"))
    assert plug_block.index(
        "sput-boolean v0, Lcom/android/server/BatteryService;->sA52sxqUsbLatched:Z"
    ) > off

    boot_block = text.split(".method public onBootPhase(I)V")[1].split(
        ".end method"
    )[0]
    assert "a52sxqRegisterUsbReceiver()V" in boot_block
    assert boot_block.index("monitor-exit v0") < boot_block.index(
        "a52sxqRegisterUsbReceiver()V"
    )
    assert boot_block.index("a52sxqRegisterUsbReceiver()V") < boot_block.index(
        "goto :goto_0"
    )

    # Idempotency check
    before_bs = bs_path.read_bytes()
    before_rx = receiver.read_bytes()
    assert _patch_a52sxq_usb_plugged_type(str(tmp_path)) is False
    assert bs_path.read_bytes() == before_bs
    assert receiver.read_bytes() == before_rx


def test_a52sxq_face_clear_and_remove_patch(tmp_path):
    if not (Path(__file__).resolve().parents[1] / "a52sxq_stock").is_dir():
        pytest.skip("a52sxq_stock not present")
    from port.oplus import _patch_a52sxq_face_sense

    smali4 = tmp_path / "smali_classes4"
    smali4.mkdir(parents=True)

    assert _patch_a52sxq_face_sense(str(tmp_path)) is True

    sense_dir = (
        smali4
        / "com"
        / "android"
        / "server"
        / "biometrics"
        / "sensors"
        / "face"
        / "sense"
    )
    helper = sense_dir / "A52sxqFaceSyncHelper.smali"
    assert helper.is_file()
    helper_text = helper.read_text()
    assert "syncEnrolledFaces(" in helper_text
    assert "onFacesRemoved(" in helper_text
    assert "postOrDelayAfterBind(" in helper_text
    assert '"enrolled_face_id_to_name"' in helper_text
    assert '"key_face_templates_enrolled"' in helper_text
    assert "Binder;->clearCallingIdentity()J" in helper_text
    assert "Binder;->restoreCallingIdentity(J)V" in helper_text

    sp_text = (sense_dir / "SenseProvider.smali").read_text()
    enrolled_blk = sp_text.split(
        ".method public getEnrolledFaces(II)Ljava/util/List;"
    )[1].split(".end method")[0]
    assert "A52sxqFaceSyncHelper;->syncEnrolledFaces" in enrolled_blk

    for sig in (
        ".method public scheduleRemove(",
        ".method public scheduleRemoveAll(",
    ):
        blk = sp_text.split(sig)[1].split(".end method")[0]
        assert "A52sxqFaceSyncHelper;->postOrDelayAfterBind" in blk

    hc_path = sense_dir / "SenseProvider$HalResultController.smali"
    hc_text = hc_path.read_text()
    rm_blk = hc_text.split(".method public final synthetic lambda$onRemoved$4([I)V")[1].split(
        ".end method"
    )[0]
    assert rm_blk.count("A52sxqFaceSyncHelper;->onFacesRemoved") == 1
    assert (
        "invoke-static {v4, v5}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->onFacesRemoved(Landroid/content/Context;I)V"
        in rm_blk
    )
    assert (
        "invoke-static {v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->onFacesRemoved"
        not in rm_blk
    )
    assert (
        rm_blk.index("if-ge v1, v4, :cond_2")
        < rm_blk.index("aget v4, p1, v1")
        < rm_blk.index("RemovalConsumer;->onRemoved")
        < rm_blk.index("\n    :cond_2\n")
        < rm_blk.index("A52sxqFaceSyncHelper;->onFacesRemoved")
        < rm_blk.index('"face_unlock_re_enroll"')
    )

    before_helper = helper.read_bytes()
    before_sp = (sense_dir / "SenseProvider.smali").read_bytes()
    before_hc = hc_path.read_bytes()
    assert _patch_a52sxq_face_sense(str(tmp_path)) is False
    assert helper.read_bytes() == before_helper
    assert (sense_dir / "SenseProvider.smali").read_bytes() == before_sp
    assert hc_path.read_bytes() == before_hc

    # Verify self-healing migration when --reuse-cache still has the legacy v0/v1 loop injection.
    orig_hc = (
        Path(__file__).resolve().parents[1]
        / "device/a52sxq/coloros/face/sense_smali"
        / "com"
        / "android"
        / "server"
        / "biometrics"
        / "sensors"
        / "face"
        / "sense"
        / "SenseProvider$HalResultController.smali"
    ).read_text()
    legacy_hc = orig_hc.replace(
        "if-ge v1, v4, :cond_2\n",
        "if-ge v1, v4, :cond_2\n\n"
        "    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;->mContext:Landroid/content/Context;\n\n"
        "    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;->mSensorId:I\n\n"
        "    invoke-static {v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->onFacesRemoved(Landroid/content/Context;I)V\n",
        1,
    )
    hc_path.write_text(legacy_hc)
    assert _patch_a52sxq_face_sense(str(tmp_path)) is True
    assert hc_path.read_bytes() == before_hc
    assert _patch_a52sxq_face_sense(str(tmp_path)) is False


def test_usb_adb_default_composition_on_boot():
    """Boot with adb only so early/enforcing bringup never stalls on MtpService,
    while falling back cleanly in boot setup only if USB state is empty/none.
    """
    repo = Path(__file__).resolve().parents[1]

    system_prop = (repo / "device" / "a52sxq" / "system.prop").read_text()
    assert "persist.sys.usb.config=adb" in system_prop
    assert "persist.vendor.usb.config=" not in system_prop

    boot_setup = (
        repo / "device" / "a52sxq" / "bin"
        / "a52sxq-boot-setup.sh"
    ).read_text()
    assert 'cur_usb="$(getprop sys.usb.state' in boot_setup
    assert "setprop sys.usb.config adb" in boot_setup
    assert "setprop persist.sys.usb.config mtp,adb" not in boot_setup

    init_rc = (
        repo / "device" / "a52sxq" / "init" / "init.a52sxq.rc"
    ).read_text()
    boot_action = init_rc.split("on property:sys.boot_completed=1", 1)[1]
    assert "setprop sys.usb.config mtp,adb" not in boot_action

    port = (repo / "port" / "cli.py").read_text()
    assert "persist.sys.usb.config=adb" in port


def _load_gen_allows():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "gen_allows",
        Path(__file__).resolve().parents[1]
        / "device" / "a52sxq" / "sepolicy" / "gen_allows.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def test_gen_allows_keeps_app_sandbox_out():
    gen_allows = _load_gen_allows()
    parse_capture, render = gen_allows.parse_capture, gen_allows.render

    capture = "\n".join(
        (
            'type=1400 audit(1.0:1): avc:  denied  { ioctl } for  path="/dev/ion"'
            " scontext=u:r:hal_graphics_allocator_default:s0"
            " tcontext=u:object_r:ion_device:s0 tclass=chr_file",
            'type=1400 audit(1.0:2): avc:  denied  { read } for  path="/dev/ion"'
            " scontext=u:r:hal_graphics_allocator_default:s0"
            " tcontext=u:object_r:ion_device:s0 tclass=chr_file",
            # app-domain denial: must never become an allow
            'type=1400 audit(1.0:3): avc:  denied  { open } for  path="/x"'
            " scontext=u:r:untrusted_app:s0:c1,c2"
            " tcontext=u:object_r:vendor_system_prop:s0 tclass=file",
            'type=1400 audit(1.0:4): avc:  denied  { open } for  path="/x"'
            " scontext=u:r:vendor_qcc_app:s0"
            " tcontext=u:object_r:vendor_system_prop:s0 tclass=file",
            'type=1400 audit(1.0:4b): avc:  denied  { getattr } for  path="/x"'
            " scontext=u:r:untrusted_app_30:s0:c1,c2"
            " tcontext=u:object_r:vendor_system_prop:s0 tclass=file",
            'type=1400 audit(1.0:4c): avc:  denied  { read } for  path="/x"'
            " scontext=u:r:platform_app_34:s0:c1,c2"
            " tcontext=u:object_r:vendor_system_prop:s0 tclass=file",
            'type=1400 audit(1.0:4d): avc:  denied  { open } for  path="/x"'
            " scontext=u:r:priv_app_30:s0:c1,c2"
            " tcontext=u:object_r:vendor_system_prop:s0 tclass=file",
            # process escapes are never granted
            'type=1400 audit(1.0:5): avc:  denied  { ptrace } for  '
            "scontext=u:r:zygote:s0 tcontext=u:r:untrusted_app:s0 tclass=process",
        )
    )
    rules: dict[tuple[str, str, str], set[str]] = {}
    parse_capture(capture, rules)

    assert set(rules) == {
        ("hal_graphics_allocator_default", "ion_device", "chr_file")
    }
    # repeated denials union into one rule
    assert rules[("hal_graphics_allocator_default", "ion_device", "chr_file")] == {
        "ioctl",
        "read",
    }

    out = render(rules)
    assert "untrusted_app" not in out
    assert "platform_app" not in out
    assert "priv_app" not in out
    assert "vendor_qcc_app" not in out
    assert "tclass" not in out.split("\n", 1)[1].split("(")[0]
    assert "(allow hal_graphics_allocator_default ion_device (chr_file (ioctl read)))" in out


def test_selinux_rules_are_refreshed_not_skipped_on_rebuild(tmp_path):
    """--reuse-cache reuses an already-patched tree.

    The appender used to bail out as soon as its marker was present, which meant
    a cached system_ext kept whatever CIL it was built with and rule changes
    never reached the image. A second run must replace the block, not skip it.
    """
    from port.oplus import _patch_a52sxq_selinux_enforcing

    system = tmp_path / "system"
    system_ext = tmp_path / "system_ext"
    se_selinux = system_ext / "etc" / "selinux"
    se_selinux.mkdir(parents=True)
    (system / "etc" / "selinux").mkdir(parents=True)
    for name in ("system_ext_sepolicy.cil", "system_ext_sepolicy_debug.cil"):
        (se_selinux / name).write_text("(type stock_type)\n")

    class _Ctx:
        partition_dirs = {"system": str(system), "system_ext": str(system_ext)}
        patches_dir = str(Path(__file__).resolve().parents[1] / "device" / "a52sxq")
        system_root = staticmethod(lambda: str(system))
        log = staticmethod(lambda *_a, **_k: None)

    ctx = _Ctx()
    _patch_a52sxq_selinux_enforcing(ctx)

    cil_path = se_selinux / "system_ext_sepolicy.cil"
    first = cil_path.read_text()
    assert "stock_type" in first
    assert first.count("; a52sxq enforcing sepolicy: stub display") == 1
    assert first.count("; a52sxq enforcing sepolicy: allow rules") == 1
    boot_section = first.index("; a52sxq enforcing sepolicy: allow rules")

    # Simulate a stale cached tree: an older build's rule that no longer exists.
    stale = first[:boot_section] + "; a52sxq enforcing sepolicy: allow rules\n(allow stale_domain stale_type (file (read)))\n"
    cil_path.write_text(stale)

    _patch_a52sxq_selinux_enforcing(ctx)
    refreshed = cil_path.read_text()

    assert "stale_domain" not in refreshed
    assert "stock_type" in refreshed
    assert refreshed.count("; a52sxq enforcing sepolicy: stub display") == 1
    # the current boot-AVC rules are present, exactly once
    assert refreshed.count("(allow hal_fingerprint_default ion_device") == 1
    assert refreshed.count("; a52sxq enforcing sepolicy: allow rules") == 1


def test_boot_setup_leaves_stock_cpu_gpu_governors_alone():
    """Governor tuning is measured, not guessed: stock is already latency-first.

    On 5.4.302-coloros every schedutil policy reports both ramp limits at
    zero with hispeed_load 90/85/85 and pl=1, and msm_performance has no
    touchboost parameter, so re-writing those values would be dead code. The
    port must not override clocks or throttling either: this device is
    passively cooled, and a forced frequency floor or disabled throttling
    would defeat thermal mitigation. Comments may discuss the knobs; script
    code must not touch them.
    """
    repo = Path(__file__).resolve().parents[1]
    boot_setup = (
        repo / "device" / "a52sxq" / "bin"
        / "a52sxq-boot-setup.sh"
    ).read_text()
    code = "\n".join(
        line for line in boot_setup.splitlines() if not line.lstrip().startswith("#")
    )

    for forbidden in (
        "up_rate_limit_us",
        "down_rate_limit_us",
        "hispeed_load",
        "hispeed_freq",
        "scaling_max_freq",
        "scaling_min_freq",
        "scaling_governor",
        "throttling",
        "pwrlevel",
        "touchboost",
        "kgsl",
    ):
        assert forbidden not in code


def test_patch_a52sxq_libui_fod_usage(tmp_path):
    from port.oplus import _patch_a52sxq_libui_fod_usage

    sys_dir = tmp_path / "system"
    lib_dir = sys_dir / "system" / "lib64"
    lib_dir.mkdir(parents=True)
    libui = lib_dir / "libui.so"

    class _Ctx:
        def __init__(self):
            self.logs = []

        def system_root(self):
            return str(sys_dir / "system")

        def log(self, msg):
            self.logs.append(msg)

    old = bytes.fromhex("e8ffdff289ffdff2")
    new = bytes.fromhex("68ffdff209ffdff2")
    libui.write_bytes(b"\x00\x01\x02\x03" + old + b"\x6a\x12\x40\xf9")

    ctx = _Ctx()
    assert _patch_a52sxq_libui_fod_usage(ctx) is True
    assert libui.read_bytes() == b"\x00\x01\x02\x03" + new + b"\x6a\x12\x40\xf9"
    # idempotent on re-run
    assert _patch_a52sxq_libui_fod_usage(ctx) is False
    # unknown binary leaves file untouched
    libui.write_bytes(b"\xde\xad\xbe\xef" * 4)
    assert _patch_a52sxq_libui_fod_usage(ctx) is False
    assert libui.read_bytes() == b"\xde\xad\xbe\xef" * 4


def test_patch_a52sxq_imsmedia_aaudio_timeout(tmp_path):
    from port.oplus import _patch_a52sxq_imsmedia_aaudio_timeout

    ext = tmp_path / "system_ext"
    (ext / "lib64").mkdir(parents=True)
    (ext / "lib").mkdir(parents=True)

    p64_a_old = bytes.fromhex("600640f903209c52e233009161008052a3bea072")
    p64_a_new = bytes.fromhex("600640f903409952e2330091610080524373a772")
    p64_b_old = bytes.fromhex("600640f903609452e203009161008052233ca272")
    p64_b_new = bytes.fromhex("600640f903409952e2030091610080524373a772")
    p32_a_old = bytes.fromhex("4ef200116068c0f2f55103aacde90016032128f0d2ea")
    p32_a_new = bytes.fromhex("4cf600216068c3f69a3103aacde90016032128f0d2ea")
    p32_b_old = bytes.fromhex("4af200316068c1f2e11103aacde90016032128f0d4e8")
    p32_b_new = bytes.fromhex("4cf600216068c3f69a3103aacde90016032128f0d4e8")

    lib64 = ext / "lib64" / "libimsmedia.so"
    lib32 = ext / "lib" / "libimsmedia.so"
    lib64.write_bytes(b"AA" + p64_a_old + b"BB" + p64_b_old + b"CC")
    lib32.write_bytes(b"AA" + p32_a_old + b"BB" + p32_b_old + b"CC")

    class _Ctx:
        def __init__(self):
            self.logs = []
            self.partition_dirs = {"system_ext": str(ext)}

        def log(self, msg):
            self.logs.append(msg)

    ctx = _Ctx()
    assert _patch_a52sxq_imsmedia_aaudio_timeout(ctx) is True
    assert lib64.read_bytes() == b"AA" + p64_a_new + b"BB" + p64_b_new + b"CC"
    assert lib32.read_bytes() == b"AA" + p32_a_new + b"BB" + p32_b_new + b"CC"
    # idempotent on re-run
    assert _patch_a52sxq_imsmedia_aaudio_timeout(ctx) is False
    # missing system_ext -> False
    assert (
        _patch_a52sxq_imsmedia_aaudio_timeout(
            type(
                "C",
                (),
                {"partition_dirs": {}, "log": lambda self, m: None},
            )()
        )
        is False
    )
    # unknown binary leaves file untouched and logs a warning
    lib64.write_bytes(b"\xde\xad\xbe\xef" * 8)
    assert _patch_a52sxq_imsmedia_aaudio_timeout(ctx) is False
    assert lib64.read_bytes() == b"\xde\xad\xbe\xef" * 8
    assert any("unexpected" in m for m in ctx.logs)


def test_imsmedia_timeout_patch_runs_after_ims_install():
    repo = Path(__file__).resolve().parents[1]
    cli_src = (repo / "port" / "cli.py").read_text()
    assert cli_src.index("oplus._install_a52sxq_ims_and_nfc(ctx)") < cli_src.index(
        "oplus._patch_a52sxq_imsmedia_aaudio_timeout(ctx)"
    )
    oplus_src = (repo / "port" / "oplus.py").read_text()
    assert oplus_src.index("_install_a52sxq_ims_and_nfc(ctx)") < oplus_src.index(
        "_patch_a52sxq_imsmedia_aaudio_timeout(ctx)"
    )


def test_a52sxq_enforcing_cil_efs_tsp_and_gen_allows():
    gen_allows = _load_gen_allows()
    parse_capture, render = gen_allows.parse_capture, gen_allows.render

    repo = Path(__file__).resolve().parents[1]
    cil = (repo / "device/a52sxq/sepolicy/a52sxq_boot_avcs.cil").read_text()
    for required in (
        "(allow mediaserver ion_device (chr_file (ioctl read write getattr lock map open watch watch_reads)))",
        "(allow surfaceflinger ion_device (chr_file (ioctl read write getattr lock map open watch watch_reads)))",
        "(allow bootanim ion_device (chr_file (ioctl read write getattr lock map open watch watch_reads)))",
        "(allow hal_audio_default ion_device (chr_file (ioctl read write getattr lock map open watch watch_reads)))",
        "(allow hal_camera_default ion_device (chr_file (ioctl read write getattr lock map open watch watch_reads)))",
        "(allow hal_graphics_composer_default ion_device (chr_file (ioctl read write getattr lock map open watch watch_reads)))",
        "(allow appdomain ion_device (chr_file (ioctl read getattr lock map open watch watch_reads)))",
        "(allow audioserver mediaserver (file (getattr open read)))",
        "(allow init sec_efs_block_device (blk_file (getattr open read)))",
        "(allow hal_fingerprint_default efs_file (dir (search getattr open read)))",
        "(allow init vendor_configs_file (file (mounton)))",
        "(allow audioserver statsd (unix_dgram_socket (sendto)))",
        "(allow mediaprovider vendor_hal_perf_default (binder (call)))",
        "(allow priv_app_36 default_android_service (service_manager (find)))",
        "(allow priv_app_36 vendor_dpmd (unix_stream_socket (connectto)))",
        "(allow oplus_phonemanager_app vendor_dpmtcm_socket (sock_file (write)))",
        "(allow platform_app_36 vendor_dpmtcm_socket (sock_file (write)))",
        "(allow hal_power_default appdomain (process (setsched)))",
    ):
        assert required in cil

    init_rc = (
        repo / "device/a52sxq/init/init.a52sxq.rc"
    ).read_text()
    assert "mount ext4 /dev/block/by-name/sec_efs /efs ro nosuid nodev noatime noload" in init_rc

    boot_setup = (
        repo / "device/a52sxq/bin/a52sxq-boot-setup.sh"
    ).read_text()
    assert 'echo "fod_enable,1,1,0" > /sys/class/sec/tsp/cmd' in boot_setup
    assert 'echo "set_fod_rect,421,2018,659,2256" > /sys/class/sec/tsp/cmd' in boot_setup

    rules: dict[tuple[str, str, str], set[str]] = {}
    parse_capture(
        'type=1400 audit(1.0:1): avc:  denied  { read } for  comm="AudioBoost" '
        "scontext=u:r:audioserver:s0 tcontext=u:r:mediaserver:s0 tclass=file permissive=1",
        rules,
    )
    assert "(allow audioserver mediaserver (file (read)))" in render(rules)


def test_a52sxq_display_hdr_config_fixed():
    import xml.etree.ElementTree as ET

    repo = Path(__file__).resolve().parents[1]
    xml_path = (
        repo
        / "device" / "a52sxq" / "etc"
        / "display_id_4630947232161729154.xml"
    )
    assert xml_path.is_file()
    root = ET.parse(xml_path).getroot()
    assert root.tag == "displayConfiguration"
    assert root.find(".//sdrHdrRatioMap") is None
    assert root.find(".//hdrBrightnessConfig") is None
    init_rc = (
        repo / "device/a52sxq/init/init.a52sxq.rc"
    ).read_text()
    assert (
        "mount none /system/etc/a52sxq/display_id_4630947232161729154.xml "
        "/vendor/etc/displayconfig/display_id_4630947232161729154.xml bind"
        in init_rc
    )


def test_patch_oplus_refresh_rate_stub(tmp_path):
    from port.oplus import _patch_oplus_refresh_rate_stub

    vrr_dir = tmp_path / "smali_classes6" / "com" / "oplus" / "vrr"
    vrr_dir.mkdir(parents=True)
    mgr = vrr_dir / "OPlusRefreshRateManager.smali"
    mgr.write_text(
        ".class public Lcom/oplus/vrr/OPlusRefreshRateManager;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public static blacklist getOPlusRefreshRateService()Lcom/oplus/vrr/IOPlusRefreshRate;\n"
        "    .locals 5\n\n"
        '    const-string v3, "oplus_vrr_service"\n'
        "    return-object v3\n"
        ".end method\n"
    )
    inner = vrr_dir / "OPlusRefreshRateManager$1.smali"
    inner.write_text(
        ".class Lcom/oplus/vrr/OPlusRefreshRateManager$1;\n"
        ".super Landroid/util/Singleton;\n\n"
        ".method protected blacklist create()Lcom/oplus/vrr/IOPlusRefreshRate;\n"
        "    .locals 5\n\n"
        '    const-string v3, "oplus_vrr_service"\n'
        "    return-object v3\n"
        ".end method\n"
    )

    assert _patch_oplus_refresh_rate_stub(str(tmp_path)) is True
    for p in (mgr, inner):
        txt = p.read_text()
        assert "oplus_vrr_service" not in txt
        assert "const/4 v0, 0x0\n\n    return-object v0" in txt
    assert _patch_oplus_refresh_rate_stub(str(tmp_path)) is False


def test_patch_a52sxq_noisy_services_and_logs(tmp_path):
    import struct
    from port.oplus import _patch_a52sxq_noisy_services_and_logs

    sys_dir = tmp_path / "system" / "system"
    ext_dir = tmp_path / "system_ext"
    (sys_dir / "bin").mkdir(parents=True)
    (ext_dir / "etc" / "init").mkdir(parents=True)
    (ext_dir / "lib64").mkdir(parents=True)

    kmsg_rc = ext_dir / "etc" / "init" / "oplus_kmsg_wb_helper.rc"
    loc_rc = ext_dir / "etc" / "init" / "loc_sys_service.rc"
    kmsg_rc.write_text("service oplus_kmsg_wb_helper /system_ext/bin/oplus_kmsg_wb_helper\n")
    loc_rc.write_text("service loc_sys_service /system_ext/bin/loc_sys_service\n")

    debug_rc = ext_dir / "etc" / "init" / "init.oplus.debug.rc"
    debug_rc.write_text(
        "service other /system/bin/true\n    oneshot\n\n"
        "service readdump system/system_ext/bin/minidumpreader\n"
        "    class main\n"
        "    user root\n"
        "    oneshot\n\n"
        "on property:sys.foo=1\n"
    )

    sm = sys_dir / "bin" / "servicemanager"
    sm_orig = bytes.fromhex("00000000082040391f050071a10f00543f2303d5ffffffff")
    sm.write_bytes(sm_orig)

    # Minimal ELF64 with one PT_LOAD + .dynsym + .dynstr containing the SchedAssist symbol
    sym_name = b"_ZN7android18SchedAssistExtImpl28binderSetThreadUxFlagByIoctlEii\x00"
    strtab = b"\x00" + sym_name
    code_off = 0x200
    sym_off = 0x100
    str_off = 0x140
    shoff = 0x240
    ehdr = bytearray(64)
    ehdr[:5] = b"\x7fELF\x02"
    struct.pack_into("<H", ehdr, 52, 64)
    struct.pack_into("<QQ", ehdr, 32, 64, shoff)
    struct.pack_into("<HHHH", ehdr, 54, 56, 1, 64, 3)
    phdr = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, 0x300, 0x300, 0x1000)
    dynsym = struct.pack("<IBBHQQ", 0, 0, 0, 0, 0, 0) + struct.pack(
        "<IBBHQQ", 1, 0x12, 0, 1, code_off, 16
    )
    shdrs = (
        struct.pack("<IIQQQQIIQQ", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        + struct.pack("<IIQQQQIIQQ", 0, 11, 2, 0, sym_off, len(dynsym), 2, 0, 8, 24)
        + struct.pack("<IIQQQQIIQQ", 0, 3, 2, 0, str_off, len(strtab), 0, 0, 1, 0)
    )
    elf = bytearray(shoff + len(shdrs))
    elf[0:64] = ehdr
    elf[64:120] = phdr
    elf[sym_off : sym_off + len(dynsym)] = dynsym
    elf[str_off : str_off + len(strtab)] = strtab
    elf[code_off : code_off + 8] = b"\x3f\x23\x03\xd5\x00\x00\x00\x00"
    elf[shoff:] = shdrs
    sched = ext_dir / "lib64" / "libSchedAssistExtImpl.so"
    sched.write_bytes(bytes(elf))

    class _Ctx:
        def __init__(self):
            self.partition_dirs = {"system_ext": str(ext_dir)}
            self.logs = []

        def system_root(self):
            return str(sys_dir)

        def log(self, msg):
            self.logs.append(msg)

    ctx = _Ctx()
    _patch_a52sxq_noisy_services_and_logs(ctx)

    assert not kmsg_rc.exists()
    assert not loc_rc.exists()
    assert "    disabled\n" in debug_rc.read_text()
    assert sm.read_bytes() == bytes.fromhex("00000000c0035fd61f050071a10f00543f2303d5ffffffff")
    assert sched.read_bytes()[code_off : code_off + 8] == bytes.fromhex("00008012C0035FD6")

    # Idempotent second run does not duplicate 'disabled'
    before_debug = debug_rc.read_text()
    _patch_a52sxq_noisy_services_and_logs(ctx)
    assert debug_rc.read_text() == before_debug




def test_arm64_sret_stub_zeroes_through_x8(tmp_path, monkeypatch):
    """The stub must store through x8 (the AAPCS64 sret register). It once
    used x15, which crashed system_server whenever a game was opened."""
    import struct

    import port.oplus as oplus

    lib = tmp_path / "lib.so"
    blob = bytearray(0x40)
    struct.pack_into("<II", blob, 0, 0xD503245F, 0x14000003)  # bti c; b +12
    struct.pack_into("<I", blob, 0x10, 0xD503233F)  # paciasp
    lib.write_bytes(blob)
    patch_both(monkeypatch, "_elf64_symbol_file_offset", lambda data, name: 0)

    class _Ctx:
        def log(self, msg):
            pass

    assert oplus._patch_arm64_sret_stub(_Ctx(), str(lib), "sym")
    stp, ret = struct.unpack_from("<II", lib.read_bytes(), 0x10)
    assert stp & 0xFFC00000 == 0xA9000000  # stp x, x, [xn, #imm]
    assert (stp >> 5) & 0x1F == 8  # base register: x8
    assert stp & 0x1F == 31 and (stp >> 10) & 0x1F == 31  # xzr, xzr
    assert (stp >> 15) & 0x7F == 0  # offset 0
    assert ret == 0xD65F03C0


def test_a52sxq_qspmhal_and_uah_patches_on_real_libs(tmp_path):
    """Binary patches run against temp copies of the real staged libs:
    correct bytes land at the functions' own offsets (they move between
    donors), and a second run is a no-op."""
    import shutil
    import struct

    import pytest

    from port.oplus import (
        _arm64_b_target,
        _elf64_symbol_file_offset,
        _patch_arm64_sret_stub,
        _patch_uah_client64,
        _patch_uah_log_tags,
    )

    repo = Path(__file__).resolve().parents[1]
    stage = repo / "tmp/a52sxq_port/stage/system/system/system_ext"
    if not (stage / "lib64/libupdateprof.qti.so").is_file():
        pytest.skip("staged system_ext libs not present")

    class _Ctx:
        def __init__(self):
            self.logs = []

        def log(self, msg):
            self.logs.append(msg)

    ctx = _Ctx()

    # getQspmhalViaSnapdragonServices sret-stub: target prologue becomes
    # stp xzr, xzr, [x8]; ret at the branch target.
    for lib in ("libupdateprof.qti.so", "libtrigger-handler.so"):
        dst = tmp_path / lib
        shutil.copy(stage / "lib64" / lib, dst)
        original = dst.read_bytes()
        thunk = _elf64_symbol_file_offset(
            original, "_Z31getQspmhalViaSnapdragonServicesv"
        )
        (branch,) = struct.unpack_from("<I", original, thunk + 4)
        target_off = _arm64_b_target(thunk + 4, branch)
        assert _patch_arm64_sret_stub(
            ctx, str(dst), "_Z31getQspmhalViaSnapdragonServicesv"
        )
        data = dst.read_bytes()
        assert data[target_off : target_off + 8] == bytes.fromhex("1f7d00a9c0035fd6"), lib
        size_after = dst.stat().st_size
        assert _patch_arm64_sret_stub(
            ctx, str(dst), "_Z31getQspmhalViaSnapdragonServicesv"
        )
        assert dst.stat().st_size == size_after
        assert dst.read_bytes()[target_off : target_off + 8] == bytes.fromhex("1f7d00a9c0035fd6")

    # liboplus-uah-client: link-to-death (uahInit's 2nd bl) -> mov w0, #-1;
    # ret, urcc_get_hal (after the urccResCtlRequest thunk) -> ret, and
    # bracketed tags de-bracketed.
    dst = tmp_path / "liboplus-uah-client.so"
    shutil.copy(stage / "lib64" / "liboplus-uah-client.so", dst)
    assert _patch_uah_client64(ctx, str(dst))
    data = dst.read_bytes()
    init = _elf64_symbol_file_offset(data, "uahInit")
    calls = [
        _arm64_b_target(off, word)
        for off in range(init, init + 0x40, 4)
        for (word,) in [struct.unpack_from("<I", data, off)]
        if word >> 26 == 0x25
    ]
    assert data[calls[1] : calls[1] + 8] == bytes.fromhex("00008012c0035fd6")
    get_hal = 0x14 + _elf64_symbol_file_offset(
        data,
        "_ZN13urccHalclient17urccResCtlRequestEiiRNSt3__14listIN9UahClient8"
        "ResourceENS0_9allocatorIS3_EEEEii",
    )
    assert data[get_hal : get_hal + 4] == bytes.fromhex("c0035fd6")
    assert _patch_uah_client64(ctx, str(dst))  # idempotent
    assert dst.read_bytes() == data

    for libdir in ("lib64", "lib"):
        src = stage / libdir / "liboplus-uah-client.so"
        if not src.is_file():
            continue
        dst2 = tmp_path / f"uah-{libdir}.so"
        shutil.copy(src, dst2)
        # stage may already be patched (post-build); what matters is the
        # end state, not whether this run had to change bytes
        _patch_uah_log_tags(ctx, str(dst2))
        d = dst2.read_bytes()
        assert b"[UAH_CLIENT]\x00" not in d
        assert b"[UAH_CLIENT_WRAPPER]\x00" not in d
        assert b"UAH_CLIENT\x00\x00\x00" in d
        assert b"UAH_CLIENT_WRAPPER\x00\x00\x00" in d
        # length-preserving
        assert len(d) == src.stat().st_size


def test_a52sxq_hdr_edr_and_log_tag_props():
    import re

    repo = Path(__file__).resolve().parents[1]
    props = (repo / "device/a52sxq/system.prop").read_text()
    for key, val in (
        ("persist.sys.feature.uhdr.support", "false"),
        ("persist.sys.feature.support.edrlistener", "false"),
        ("persist.sys.feature.localhdr_version", "0"),
        ("persist.sys.feature.hdr_vision_app", "0"),
        ("persist.sys.feature.dolby_vision", "0"),
        ("persist.sys.feature.dolby_vision_app", "0"),
        ("vendor.display.enable_uidimming_primary", "0"),
        ("vendor.display.force_tonemapping", "0"),
    ):
        assert f"{key}={val}" in props
    for tag in (
        "persist.log.tag.UAH_CLIENT=S",
        "persist.log.tag.UAH_CLIENT_WRAPPER=S",
        "persist.log.tag.URCCFramework-lib-vendor=S",
        "persist.log.tag.CHIUSECASE=E",
        "persist.log.tag.CamX=E",
        "persist.log.tag.mgulk=E",
        "persist.log.tag.SystemUi--Media=W",
    ):
        assert tag in props
    # all prop keys use strictly valid Android property characters
    keys = [
        line.split("=", 1)[0].strip()
        for line in props.splitlines()
        if "=" in line and not line.strip().startswith("#")
    ]
    for key in keys:
        assert re.fullmatch(r"[a-zA-Z0-9._-]+", key), key
    assert len(keys) == len(set(keys)), "duplicate prop keys"

    # same 8 HDR/EDR props are setprop'd in post-fs-data for dirty flashes
    rc = (repo / "device/a52sxq/init/init.a52sxq.rc").read_text()
    block = rc.split(
        "on post-fs-data && property:ro.product.vendor.device=a52sxq\n", 1
    )[1]
    for key in (
        "persist.sys.feature.uhdr.support",
        "persist.sys.feature.support.edrlistener",
        "persist.sys.feature.localhdr_version",
        "persist.sys.feature.hdr_vision_app",
        "persist.sys.feature.dolby_vision",
        "persist.sys.feature.dolby_vision_app",
        "vendor.display.enable_uidimming_primary",
        "vendor.display.force_tonemapping",
    ):
        assert f"setprop {key} " in block

    # Action Button right-edge animation persisted on every boot
    boot_setup = (repo / "device/a52sxq/bin/a52sxq-boot-setup.sh").read_text()
    assert "settings put global action_button_position_direction 1" in boot_setup





def test_a52sxq_powerhint_config_valid_and_mounted():
    import json

    from port.image.contexts import EXTRA_FILE_CONTEXTS

    repo = Path(__file__).resolve().parents[1]
    cfg = json.loads(
        (
            repo / "device/a52sxq/etc/powerhint_a52sxq.json"
        ).read_text()
    )
    nodes = {node["Name"]: node for node in cfg["Nodes"]}
    little = nodes["CPULittleClusterMinFreq"]
    assert little["Values"][little["DefaultIndex"]] == "300000"
    assert nodes["CPUBigClusterMinFreq"]["Values"][-1] == "691200"
    # libperfmgr rejects the whole file on an unknown node or a value outside
    # the node's Values list, which leaves the device without a power HAL.
    for action in cfg["Actions"]:
        assert action["Node"] in nodes, action
        node = nodes[action["Node"]]
        if "Values" in node and "Value" in action:
            assert action["Value"] in node["Values"], action
    for node in nodes.values():
        if "DefaultIndex" in node:
            assert 0 <= node["DefaultIndex"] < len(node["Values"]), node

    # TouchscreenEnable wrote "0" to the touch driver whenever INTERACTIVE
    # was off (AOD, HAL restart), leaving touch dead after waking.
    assert "TouchscreenEnable" not in nodes

    # same battery-drain fixes as the 6.12 variant
    hints54 = {(a["PowerHint"], a["Node"]): a["Value"] for a in cfg["Actions"]}
    assert not any(h == "DISPLAY_UPDATE_IMMINENT" for h, _ in hints54)
    assert ("INTERACTION", "GPUMinFreq") not in hints54
    assert hints54[("EXPENSIVE_RENDERING", "GPUMinFreq")] == "450000000"
    assert hints54[("EXPENSIVE_RENDERING", "GPUMaxFreq")] == "550000000"
    assert all(action["Node"] != "TouchscreenEnable" for action in cfg["Actions"])
    hints = {action["PowerHint"] for action in cfg["Actions"]}
    assert {"LAUNCH", "INTERACTION", "CAMERA_LAUNCH", "LOW_POWER"} <= hints

    # libperfmgr drops the whole AdpfConfig section if any key is missing.
    required = {
        "Name", "PID_On", "PID_Po", "PID_Pu", "PID_I", "PID_I_Init",
        "PID_I_High", "PID_I_Low", "PID_Do", "PID_Du", "SamplingWindow_P",
        "SamplingWindow_I", "SamplingWindow_D", "UclampMin_On",
        "UclampMin_Init", "UclampMin_LoadUp", "UclampMin_LoadReset",
        "UclampMin_High", "UclampMin_Low", "ReportingRateLimitNs",
        "TargetTimeFactor", "StaleTimeFactor", "GpuBoostOn",
        "GpuCapacityBoostMax", "GpuCapacityLoadUpHeadroom", "GPUSysfsPath",
        "HeuristicBoost_On", "HeuristicRampup", "DefaultRampupMult",
        "HighRampupMult", "MaxRecordsNum", "HBoostModerateJankThreshold",
        "HBoostSevereJankThreshold", "HBoostSevereJankPidPu",
        "HBoostOffMaxAvgDurRatio", "HBoostUclampMinFloorRange",
        "HBoostUclampMinCeilingRange", "JankCheckTimeFactor",
        "LowFrameRateThreshold",
    }
    assert cfg["AdpfConfig"]
    for adpf in cfg["AdpfConfig"]:
        assert required <= set(adpf), required - set(adpf)

    init_rc = (
        repo / "device/a52sxq/init/init.a52sxq.rc"
    ).read_text()
    assert (
        "mount none /system/etc/a52sxq/powerhint_a52sxq.json "
        "/vendor/etc/powerhint.json bind"
    ) in init_rc
    assert "UclampFgMax" not in nodes
    assert nodes["GPUMinFreq"]["Values"] == [
        "550000000",
        "450000000",
        "315000000",
    ]
    assert nodes["GPUMinFreq"]["DefaultIndex"] == 2
    assert cfg["AdpfConfig"][0]["ReportingRateLimitNs"] <= 20_000_000
    for expected in (
        "write /dev/cpuctl/foreground/cpu.uclamp.max max",
        "setprop dalvik.vm.heaptargetutilization 0.75",
        "setprop debug.sf.disable_backpressure 0",
        "setprop debug.sf.latch_unsignaled 0",
        "setprop debug.sf.auto_latch_unsignaled 1",
        "setprop persist.renderengine.window_blur_kawase2_preallocate_buffers 1",
        "setprop debug.sf.unidraw.bg_cache_update_ms 32",
    ):
        assert expected in init_rc

    boot_setup = (
        repo / "device/a52sxq/bin/a52sxq-boot-setup.sh"
    ).read_text()
    assert "vendor.qti.hardware.display.composer-service" in boot_setup
    assert "/dev/cpuset/sf/tasks" in boot_setup
    assert "/dev/cpuset/foreground/cpus" in boot_setup
    assert "echo lz4 > /sys/block/zram0/comp_algorithm" in boot_setup
    assert "zstd" not in boot_setup

    cil = (repo / "device/a52sxq/sepolicy/a52sxq_boot_avcs.cil").read_text()
    for rule in (
        "(allow hal_power_default hal_power_default (capability (sys_nice)))",
        "(allow hal_power_default hal_graphics_composer_default (unix_stream_socket (connectto)))",
        "(allow a52sxq_init cgroup (file (getattr open read write)))",
    ):
        assert rule in cil

    assert any(
        line.startswith(r"/system/etc/a52sxq/powerhint_a52sxq\.json")
        and line.endswith("u:object_r:vendor_configs_file:s0")
        for line in EXTRA_FILE_CONTEXTS
    )


def test_a52sxq_osense_memory_thresholds(tmp_path):
    from port.oplus import (
        _patch_a52sxq_osense_memory_thresholds,
        _scale_osense_mem,
    )

    assert _scale_osense_mem("600|1000|1300|1600|1800") == "350|600|800|950|1100"
    assert (
        _scale_osense_mem("800-1200-79|1600-1800-19|0-0-0")
        == "500-700-79|950-1100-19|0-0-0"
    )

    ext = tmp_path / "my_stock" / "etc" / "extension"
    ext.mkdir(parents=True)
    cfg = ext / "sys_osense_appmng_decisionmaker_config.xml"
    original = (
        '<?xml version="1.0" encoding="utf-8"?>\r\n<resources>\r\n'
        '        <scene name="app_switch">\r\n'
        '            <mem total="6" value="600|1000|1300|1600|1800"/>\r\n'
        '            <mem total="8" value="1000|1100|1200|1300|1500"/>\r\n'
        "        </scene>\r\n"
        '        <scene name="launcher_C6">\r\n'
        '            <mem total="6" value="600-800-79|1600-1800-19|1800-2000-0"/>\r\n'
        "        </scene>\r\n"
        '        <scene name="respreload">\r\n'
        '            <mem total="6" value="1000|1300|2048"/>\r\n'
        "        </scene>\r\n"
        '        <scene name="avail_buffers_C102">\r\n'
        '            <mem total="6" value="2100 1800 2100 1536"/>\r\n'
        "        </scene>\r\n</resources>\r\n"
    )
    cfg.write_bytes(original.encode())

    class Ctx:
        partition_dirs = {"my_stock": str(tmp_path / "my_stock")}

        def log(self, _msg):
            pass

    _patch_a52sxq_osense_memory_thresholds(Ctx())
    once = cfg.read_bytes()
    _patch_a52sxq_osense_memory_thresholds(Ctx())
    assert cfg.read_bytes() == once  # idempotent with --reuse-cache

    text = once.decode()
    assert "\n" not in text.replace("\r\n", "")  # CRLF preserved
    assert 'total="6" value="350|600|800|950|1100"' in text
    assert 'total="6" value="350-500-79|950-1100-19|1100-1200-0"' in text
    # BOTH tiers scale in app_switch/launcher scenes: 8 GB A52s units hit the
    # same over-eager kills in the total="8" tier.
    assert 'total="8" value="600|650|700|800|900"' in text
    assert 'total="8" value="1000|1100|1200|1300|1500"' not in text
    assert "<!-- a52sxq: 6/8 GB thresholds scaled -->" in text
    # Non-switch scenes untouched.
    assert 'total="6" value="1000|1300|2048"' in text
    assert 'total="6" value="2100 1800 2100 1536"' in text

    # Legacy migration: a cached tree where only total="6" was scaled must
    # scale total="8" without double-scaling total="6", and upgrade marker.
    legacy_text = original.replace(
        'total="6" value="600|1000|1300|1600|1800"',
        'total="6" value="350|600|800|950|1100"',
    ).replace(
        "<resources>",
        "<resources>\r\n    <!-- a52sxq: 6 GB thresholds scaled -->",
        1,
    )
    cfg.write_bytes(legacy_text.encode())
    _patch_a52sxq_osense_memory_thresholds(Ctx())
    migrated = cfg.read_text()
    assert 'total="6" value="350|600|800|950|1100"' in migrated
    assert 'total="8" value="600|650|700|800|900"' in migrated
    assert "<!-- a52sxq: 6/8 GB thresholds scaled -->" in migrated
    assert "<!-- a52sxq: 6 GB thresholds scaled -->" not in migrated
    # double-scaling guard: 350 would become 200 if 6 GB were re-scaled
    assert 'total="6" value="200|' not in migrated
    cfg.write_bytes(original.encode())


def test_a52sxq_udfps_helper_injected_handlers_are_typed():
    # An untyped .catchall nested inside showIllumination's existing
    # try/catchall made smali refuse to assemble oplus-services.jar
    # ("Multiple overlapping catch all handlers"), failing the whole build.
    import re

    from port.oplus import _A52SXQ_UDFPS_HELPER_SMALI

    assert not re.search(
        r"\.catchall \{:try_start_a52_", _A52SXQ_UDFPS_HELPER_SMALI
    )
    assert ".catch Ljava/lang/Throwable; {:try_start_a52_hb" in (
        _A52SXQ_UDFPS_HELPER_SMALI
    )
    assert not re.search(r"\b0x933L\b", _A52SXQ_UDFPS_HELPER_SMALI)
    assert _A52SXQ_UDFPS_HELPER_SMALI.count("0x400000933L") == 2
    assert "hideFpIcon()V" in _A52SXQ_UDFPS_HELPER_SMALI
    def method(signature):
        return _A52SXQ_UDFPS_HELPER_SMALI.split(signature, 1)[1].split(".end method", 1)[0]

    show = method(".method static showIllumination(Z)V")
    hide = method(".method private static hideIlluminationLocked()V")
    alpha = method(".method private static setFpIconAlpha(FLandroid/view/SurfaceControl$Transaction;)V")
    assert "->setAlpha(" in alpha and "->apply()" not in alpha
    assert show.index("invoke-static {v7, v9}") < show.index("->writeMaskEnrollValue()V") < show.index("->apply()V")
    assert show.index("->writeMaskBrightnessZero()V") < show.index('"showIllumination failed"')
    assert hide.index("->remove(") < hide.index("invoke-static {v4, v0}") < hide.index("->apply()V")
    assert ".catch Ljava/lang/Throwable; {:try_start_fi .. :try_end_fi}" in (
        _A52SXQ_UDFPS_HELPER_SMALI
    )


def test_a52sxq_libdrm_fod_hook_wiring():
    import hashlib

    repo = Path(__file__).resolve().parents[1]
    oos = repo / "device" / "a52sxq"
    hook = oos / "etc" / "libdrm_fod.so"
    script = (oos / "bin" / "a52sxq-fod-setup.sh").read_text()
    rc = (oos / "init" / "init.a52sxq.rc").read_text()
    contexts = (repo / "port" / "image" / "contexts.py").read_text()
    cil = (oos / "sepolicy" / "a52sxq_boot_avcs.cil").read_text()
    port = (repo / "port" / "cli.py").read_text()

    # prebuilt matches the documented build
    assert (
        hashlib.sha256(hook.read_bytes()).hexdigest()
        == "976c94d3c9ef56fbbf890a112162eefd5b2a8155c37d3fa868e3e344feb9a2d5"
    )
    # only mounted over the exact vendor libdrm it was patched from
    assert (
        "WANT=9015fa473f0dacb629897c1ef5280c081c59d970240676a8b8cf1dcdf60ecf41"
        in script
    )
    assert 'mount -o bind "$HOOK" "$LIB"' in script
    # runs in post-fs-data, i.e. before the composer starts in `on boot`
    post_fs = rc[rc.index("on post-fs-data") : rc.index("service ")]
    assert "/system/bin/a52sxq-fod-setup.sh" in post_fs
    assert r"libdrm_fod\.so  u:object_r:same_process_hal_file:s0" in contexts
    assert (
        "(allow hal_graphics_composer_default sysfs_lcd_writable (file (getattr open read)))"
        in cil
    )
    assert '"libdrm_fod.so",' in port
    # every app's in-process gralloc needs /dev/ion on this 5.4 kernel; without
    # it all newly started apps abort under enforcing (verified 2026-12-10)
    assert "(allow appdomain ion_device (chr_file (" in cil
    assert '"a52sxq-fod-setup.sh"' in port


def test_a52sxq_release_check_rejects_debug_settings(tmp_path):
    import pytest

    from port.cli import _check_release_props

    system = tmp_path / "system"
    product = tmp_path / "product"
    (system / "system").mkdir(parents=True)
    (product / "etc").mkdir(parents=True)
    (product / "etc" / "build.prop").write_text("ro.adb.secure=1\n")
    # stock layout: /adb_keys is only a symlink into /product
    (system / "adb_keys").symlink_to("/product/etc/security/adb_keys")
    good = "ro.secure=1\nro.debuggable=0\nro.adb.secure=1\npersist.sys.usb.config=mtp\n"
    (system / "system" / "build.prop").write_text(good)
    _check_release_props(str(system), str(product), log=lambda *_: None)

    for bad in ("ro.debuggable=1", "ro.secure=0", "persist.sys.usb.config=mtp,adb"):
        (system / "system" / "build.prop").write_text(good + bad + "\n")
        with pytest.raises(RuntimeError):
            _check_release_props(str(system), str(product), log=lambda *_: None)

    (system / "system" / "build.prop").write_text(good)
    (system / "adb_keys").unlink()
    (system / "adb_keys").write_text("QAAAA... user@host\n")
    with pytest.raises(RuntimeError):
        _check_release_props(str(system), str(product), log=lambda *_: None)


def test_a52sxq_release_flag_conflicts_and_boot_script_regex():
    import re

    import pytest

    from port.cli import main

    with pytest.raises(SystemExit):
        main(["fw.zip", "--release", "--adb-pubkey", "k.pub"])
    with pytest.raises(SystemExit):
        main(["fw.zip", "--release", "--permissive"])

    repo = Path(__file__).resolve().parents[1]
    script = (
        repo / "device" / "a52sxq" / "bin" / "a52sxq-boot-setup.sh"
    ).read_text()
    new, n = re.subn(
        r"(?m)setprop sys\.usb\.config adb$", "setprop sys.usb.config mtp", script
    )
    assert n == 1
    assert "setprop sys.usb.config adb" not in new


def test_a52sxq_touch_node_fallback_patch(tmp_path):
    from port.oplus import (
        _A52SXQ_TOUCH_NODE_HELPER_SMALI,
        _patch_a52sxq_touch_node_fallback,
    )

    wm = tmp_path / "smali_classes3" / "com" / "android" / "server" / "wm"
    wm.mkdir(parents=True)
    svc = wm / "ColorTouchNodeManagerService.smali"
    # method headers as in the stock ColorOS 17 oplus-services.jar
    svc.write_text(
        ".class public Lcom/android/server/wm/ColorTouchNodeManagerService;\n"
        ".method public readNodeFile(I)Ljava/lang/String;\n    .locals 5\n"
        "    .param p1\n    return-object v0\n.end method\n"
        ".method public readNodeFileByDevice(II)Ljava/lang/String;\n    .locals 6\n"
        "    return-object v0\n.end method\n"
        ".method public isTouchNodeSupport(II)Z\n    .locals 5\n"
        "    return v0\n.end method\n"
    )
    assert _patch_a52sxq_touch_node_fallback(str(tmp_path)) is True
    text = svc.read_text()
    helper = (wm / "A52sxqTouchNodeHelper.smali").read_text()
    assert helper == _A52SXQ_TOUCH_NODE_HELPER_SMALI
    # node 1 = gesture enable, node 2 = gesture coordinate, main panel only
    assert '"/proc/touchpanel/double_tap_enable"' in helper
    assert '"/proc/touchpanel/coordinate"' in helper
    # readNodeFile(nodeFlag) asks for dId 0 explicitly
    read = text[text.index("readNodeFile(I)") : text.index("readNodeFileByDevice")]
    assert "const/4 v0, 0x0" in read
    assert "->read(II)Ljava/lang/String;" in read
    by_dev = text[text.index("readNodeFileByDevice") : text.index("isTouchNodeSupport")]
    assert "invoke-static {p1, p2}" in by_dev
    support = text[text.index("isTouchNodeSupport") :]
    assert "->supports(II)Z" in support
    assert text.count(":cond_a52sxq_node_hal") == 6  # one branch + label each
    # idempotent
    assert _patch_a52sxq_touch_node_fallback(str(tmp_path)) is False
    assert svc.read_text() == text


def test_a52sxq_single_tap_aod_wiring():
    repo = Path(__file__).resolve().parents[1]
    oos = repo / "device" / "a52sxq"
    kl = (oos / "etc" / "sec_touchscreen.kl").read_text()
    rc = (oos / "init" / "init.a52sxq.rc").read_text()
    contexts = (repo / "port" / "image" / "contexts.py").read_text()
    cil = (oos / "sepolicy" / "a52sxq_boot_avcs.cil").read_text()
    port = (repo / "port" / "cli.py").read_text()
    oplus = (repo / "port" / "oplus.py").read_text()

    assert "key 143 WAKEUP" in kl and "key 62    F4" in kl
    post_fs = rc[rc.index("on post-fs &&") : rc.index("service ")]
    assert (
        "mount none /system/etc/a52sxq/sec_touchscreen.kl "
        "/vendor/usr/keylayout/sec_touchscreen.kl bind" in post_fs
    )
    boot_done = rc[rc.index("on property:sys.boot_completed=1") :]
    # single tap on, then double tap restored (the first write resets it)
    assert boot_done.index("double_tap_enable 3") < boot_done.index(
        "double_tap_enable_indep 2"
    )
    assert r"sec_touchscreen\.kl  u:object_r:vendor_keylayout_file:s0" in contexts
    assert '"sec_touchscreen.kl",' in port
    assert '(genfscon proc "/touchpanel"' in cil
    assert (
        "(allow system_server a52sxq_touchpanel_proc (file (getattr open read)))"
        in cil
    )
    assert "(allow init vendor_keylayout_file (file (getattr mounton)))" in cil
    # fingerprint breaks under enforcing without these (BAD_QUALITY 39 / no icon)
    assert "(allow system_server vendor_default_prop (file (getattr open read map)))" in cil
    assert "(allow platform_app oppo_fingerprint_prop (file (getattr open read map)))" in cil
    assert "_patch_a52sxq_touch_node_fallback(out_dir) or changed" in oplus


def test_a52sxq_hdr_props_go_to_product(tmp_path):
    from port.cli import A52SXQ_HDR_PROPS, _append_props_dedup

    assert "ro.surface_flinger.has_HDR_display=false" in A52SXQ_HDR_PROPS
    assert "persist.sys.feature.uhdr.support=false" in A52SXQ_HDR_PROPS
    prop = tmp_path / "build.prop"
    prop.write_text("persist.sys.feature.uhdr.support=true\n")
    _append_props_dedup(str(prop), A52SXQ_HDR_PROPS)
    text = prop.read_text()
    assert "persist.sys.feature.uhdr.support=false" in text
    assert "uhdr.support=true" not in text
    assert "ro.surface_flinger.has_HDR_display=false" in text
    port = (Path(__file__).resolve().parents[1] / "port" / "cli.py").read_text()
    # product loads after vendor (which sets has_HDR_display=true)
    assert 'product_prop = os.path.join(stage_product, "etc", "build.prop")' in port


def test_surfaceflinger_generic_metadata_writer_patched():
    oplus = (
        Path(__file__).resolve().parents[1] / "port" / "oplus.py"
    ).read_text()
    orig = "3F2303D5FD7BBCA9F70B00F9F65702A9F44F03A9FD030091F30300AAE00301AA"
    patched = "C0035FD6" + orig[8:]
    assert f'"{orig}",\n        "{patched}",' in oplus


def test_patch_version_label_hooks_system_properties_get(tmp_path):
    from port import oplus

    os_dir = tmp_path / "smali_classes3" / "android" / "os"
    os_dir.mkdir(parents=True)
    props = os_dir / "SystemProperties.smali"
    body = ""
    for params, regs in (
        ("Ljava/lang/String;", "{p0}"),
        ("Ljava/lang/String;Ljava/lang/String;", "{p0, p1}"),
    ):
        body += (
            f".method public static whitelist get({params})Ljava/lang/String;\n"
            "    .locals 1\n"
            "    .annotation runtime Landroid/annotation/SystemApi;\n"
            "    .end annotation\n\n"
            f"    invoke-static {regs}, Landroid/os/SystemProperties;->native_get"
            f"({params})Ljava/lang/String;\n\n"
            "    move-result-object v0\n\n"
            "    return-object v0\n"
            ".end method\n\n"
        )
    props.write_text(".class public Landroid/os/SystemProperties;\n\n" + body)

    assert oplus._patch_version_label(str(tmp_path), " | quxng")
    text = props.read_text()
    assert text.count("Landroid/os/PortVersionLabel;->apply(") == 2
    assert text.count("move-result-object v0\n\n    return-object v0") == 2
    helper = (os_dir / "PortVersionLabel.smali").read_text()
    assert '"ro.build.version.oplusrom.display"' in helper
    assert '"com.android.settings"' in helper
    assert '" | quxng"' in helper
    assert "ActivityThread;->currentPackageName()" in helper
    assert not oplus._patch_version_label(str(tmp_path), " | quxng")
    with pytest.raises(ValueError):
        oplus._version_label_smali('bad"label')

    port = Path(__file__).resolve().parents[1] / "port/cli.py"
    port_text = port.read_text()
    assert 'A52SXQ_VERSION_LABEL = " | quxng"' in port_text
    assert "version_label=A52SXQ_VERSION_LABEL" in port_text


def test_a52sxq_boot_setup_neuters_ota_but_keeps_version_card():
    root = Path(__file__).resolve().parents[1]
    script = (
        root / "device/a52sxq/bin/a52sxq-boot-setup.sh"
    ).read_text()
    # Settings hides the ColorOS version card unless com.oplus.ota is
    # installed and enabled, so the package must stay; only its components go.
    assert 'pm disable "com.oplus.ota/$comp"' in script
    assert "com.oplus.otaui.activity.EntryActivity" in script
    assert "com.oplus.ota.service.OTAService" in script
    assert "a52sxq_ota_components_off" in script
    assert 'ota_failed=1' in script
    for line in script.splitlines():
        if "com.oplus.ota" in line and ("disable-user" in line or "uninstall" in line):
            raise AssertionError(line)
    debloat = script[script.index("for pkg in com.baidu.input_oppo"):]
    assert "com.oplus.ota " not in debloat[: debloat.index("done")]
    assert "com.coloros.assistantscreen" not in debloat[: debloat.index("done")]
    assert "com.nearme.instant.card" not in debloat[: debloat.index("done")]
    port = (root / "port/cli.py").read_text()
    assert "system_ext/app/OTA" not in port


def test_a52sxq_boot_setup_keeps_live_alerts_engine():
    script = (
        Path(__file__).resolve().parents[1]
        / "device/a52sxq/bin/a52sxq-boot-setup.sh"
    ).read_text()
    # UMS serves Live Alerts and the lock screen widget list: never disable it,
    # and re-enable it for phones upgraded from builds that did.
    disable_lines = [
        line for line in script.splitlines() if "disable" in line
    ]
    assert not any("com.oplus.pantanal.ums" in line for line in disable_lines)
    debloat = script[script.index("for pkg in com.baidu.input_oppo"):]
    debloat = debloat[: debloat.index("done")]
    assert "com.oplus.pantanal.ums" not in debloat
    assert "pm enable com.oplus.pantanal.ums" in script
    # home-screen widget apps are never disabled and get re-enabled on boot
    assert "com.coloros.assistantscreen" not in debloat
    assert "com.nearme.instant.card" not in debloat
    assert "pm enable com.coloros.assistantscreen" in script
    assert "pm enable com.nearme.instant.card" in script


def test_patch_megvii_thread_priority_only_touches_setprio_calls():
    from port.oplus import (
        _MEGVII_SETPRIO_PROLOGUE,
        _patch_megvii_thread_priority,
    )

    mov_m10 = bytes.fromhex("20018012")
    nop = bytes.fromhex("1f2003d5")

    def bl(src, dst):
        return (0x94000000 | (((dst - src) // 4) & 0x3FFFFFF)).to_bytes(4, "little")

    func = 0x100
    data = bytearray(nop * 0x80)
    data[func : func + 16] = _MEGVII_SETPRIO_PROLOGUE
    data[0x10:0x14] = mov_m10  # mov w0,#-10; bl setprio -> patched
    data[0x14:0x18] = bl(0x14, func)
    data[0x40:0x44] = mov_m10  # mov w0,#-10; bl elsewhere -> kept
    data[0x44:0x48] = bl(0x44, 0x20)
    data[0x60:0x64] = mov_m10  # no call after it -> kept
    data[0x70:0x74] = mov_m10  # mov w0,#-10; b setprio (tail call) -> patched
    data[0x74:0x78] = ((0x14000000 | (((func - 0x74) // 4) & 0x3FFFFFF))).to_bytes(4, "little")
    original = bytes(data)

    patched = _patch_megvii_thread_priority(original)
    assert patched[0x10:0x14] == bytes.fromhex("00008052")
    assert patched[0x40:0x44] == mov_m10
    assert patched[0x60:0x64] == mov_m10
    assert patched[0x70:0x74] == bytes.fromhex("00008052")
    diff = [
        i for i in range(0, len(original), 4) if original[i : i + 4] != patched[i : i + 4]
    ]
    assert diff == [0x10, 0x70]
    assert _patch_megvii_thread_priority(patched) == patched


def test_patch_a52sxq_face_camera_state_skips_face_unlock(tmp_path):
    from port.oplus import _patch_a52sxq_face_camera_state

    cam = tmp_path / "com" / "android" / "server" / "camera"
    cam.mkdir(parents=True)
    smali = cam / "OplusCameraStateBroadcast.smali"
    smali.write_text(
        ".class public Lcom/android/server/camera/OplusCameraStateBroadcast;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public notifyCameraState(Landroid/content/Context;ILjava/lang/String;ILjava/lang/String;I)V\n"
        "    .locals 4\n\n"
        "    :try_start_0\n"
        "    new-instance v0, Landroid/content/Intent;\n\n"
        "    return-void\n"
        ".end method\n"
    )
    assert _patch_a52sxq_face_camera_state(str(tmp_path)) is True
    text = smali.read_text()
    body = text[text.index(".method public notifyCameraState"):]
    assert body.index('const-string v0, "co.aospa.sense"') < body.index(":try_start_0")
    assert "invoke-virtual {v0, p3}, Ljava/lang/String;->equals" in body
    assert "    .locals 4\n" in body
    assert _patch_a52sxq_face_camera_state(str(tmp_path)) is False


def test_a52sxq_build_twrp_zip_bundle(tmp_path):
    import zipfile as zf

    from port.cli import build_twrp_zip

    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    system_bytes = _write_fake_erofs(system_img)
    product_img.write_bytes(b"\x01" * 512)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    contents = {
        "vendor": b"\x02" * 8192,
        "odm": b"\x03" * 4096,
        "boot": b"\x04" * 1000,
        "vendor_boot": b"\x05" * 3000,
        "vbmeta": b"\x06" * 64,
    }
    for part, data in contents.items():
        (bundle / f"{part}.img").write_bytes(data)
    (bundle / "notes.txt").write_text("ignored")
    out = tmp_path / "out.zip"

    build_twrp_zip(
        str(system_img),
        str(product_img),
        str(out),
        bundle_dir=str(bundle),
        log=lambda m: None,
    )

    with zf.ZipFile(out) as z:
        names = z.namelist()
        sys_off = z.getinfo("images/system.img.gz").header_offset
        for part, data in contents.items():
            assert z.read(f"images/{part}.img") == data
            assert z.getinfo(f"images/{part}.img").header_offset < sys_off
        assert "images/notes.txt" not in names
        assert "images/dtbo.img" not in names
        binary = z.read("META-INF/com/google/android/update-binary").decode()
        info_text = z.read("build-info.txt").decode()

    # logical partitions are resized inside super before system grows
    assert "$LPTOOLS resize vendor 8192" in binary
    assert "$LPTOOLS resize odm 4096" in binary
    assert binary.index("resize vendor") < binary.index("resize system")
    assert "of=/dev/block/mapper/vendor" in binary
    # physical partitions written by-name, with a size guard
    assert "DEV=/dev/block/by-name/vendor_boot" in binary
    assert "-ge 3000" in binary
    assert "by-name/dtbo" not in binary
    assert "Keep the PixelOS 17" not in binary
    assert "bundled vendor.img: 8192 bytes" in info_text

    # system.img is still extractable byte-for-byte at the computed offset
    assert _installer_system_img(out, binary) == system_bytes


def test_a52sxq_build_twrp_zip_bundle_reserve_guard(tmp_path, monkeypatch):
    import port.cli as port

    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    _write_fake_erofs(system_img)
    product_img.write_bytes(b"\x01" * 512)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "vendor.img").write_bytes(b"\x02" * 8192)
    monkeypatch.setattr(port, "RESERVED_VENDOR_ODM_BYTES", 4096)
    with pytest.raises(RuntimeError, match="super reserve"):
        port.build_twrp_zip(
            str(system_img),
            str(product_img),
            str(tmp_path / "out.zip"),
            bundle_dir=str(bundle),
            log=lambda m: None,
        )


def test_a52sxq_bundle_recovery_readonly_covers_both_vbmetas():
    from port.cli import BUNDLE_RECOVERY_READONLY, render_update_binary

    # vbmeta sits on a write-protected LUN; vbmeta_system carries donor
    # flags=0x0 AVB hashes for the donor's own logical partitions, so TWRP
    # must never flash either.
    assert "vbmeta" in BUNDLE_RECOVERY_READONLY
    assert "vbmeta_system" in BUNDLE_RECOVERY_READONLY
    binary = render_update_binary(
        8192, 4096, bundle={"vbmeta": 65536, "vbmeta_system": 65536}
    )
    assert "by-name/vbmeta" not in binary
    assert "WARNING: vbmeta" not in binary


def test_a52sxq_update_binary_vbmeta_readonly_and_outfd():
    from port.cli import render_update_binary

    binary = render_update_binary(
        8192, 4096, bundle={"vbmeta": 65536, "vbmeta_system": 65536, "boot": 100663296}
    )
    # mksh cannot redirect to TWRP's OUTFD=31 with >&N
    assert ">&$OUTFD" not in binary
    assert "> /proc/self/fd/$OUTFD" in binary
    # identical partitions are skipped silently, differing ones flash
    assert 'if [ "$NEW_SUM" != "$CUR_SUM" ]' in binary
    assert 'ui_print "Flashing boot..."' in binary
    assert "already matches" not in binary
    # vbmeta sits on a write-protected LUN in recovery and users already have
    # disabled vbmeta flashed to boot TWRP, so skip flashing/warning on it.
    assert "by-name/vbmeta" not in binary
    assert "WARNING: vbmeta" not in binary
    # vbmeta_system carries donor flags=0x0 AVB hashes for the donor's own
    # logical partitions; flashing it in recovery would break AVB chaining.
    assert "vbmeta_system" not in binary
    assert 'abort "boot.img write failed"' in binary


def test_a52sxq_repack_twrp_zip_reuses_images(tmp_path):
    import zipfile as zf

    from port.cli import build_twrp_zip, repack_twrp_zip

    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    system_bytes = _write_fake_erofs(system_img)
    product_img.write_bytes(b"\x01" * 512)
    first = tmp_path / "first.zip"
    build_twrp_zip(
        str(system_img),
        str(product_img),
        str(first),
        source_name="fw.zip",
        extra_info={"display_id": "PKX110_TEST"},
        log=lambda m: None,
    )
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "dtbo.img").write_bytes(b"\x07" * 4096)
    out = tmp_path / "repacked.zip"
    repack_twrp_zip(
        str(first),
        str(out),
        str(tmp_path / "work"),
        bundle_dir=str(bundle),
        log=lambda m: None,
    )
    assert not (tmp_path / "work").exists()
    with zf.ZipFile(out) as z:
        assert gzip.decompress(z.read("images/system.img.gz")) == system_bytes
        assert z.read("images/product.img") == b"\x01" * 512
        assert z.read("images/dtbo.img") == b"\x07" * 4096
        info = z.read("build-info.txt").decode()
        assert "source: fw.zip" in info
        assert "display_id: PKX110_TEST" in info
        assert "repacked_from: first.zip" in info
        binary = z.read("META-INF/com/google/android/update-binary").decode()

    assert _installer_system_img(out, binary) == system_bytes


def test_a52sxq_main_repack_honours_output_path(tmp_path, monkeypatch):
    import port.cli as port

    seen = {}
    monkeypatch.setattr(
        port, "repack_twrp_zip", lambda src, out, *a, **k: seen.update(src=src, out=out)
    )
    assert port.main(["--repack-from", "old.zip", "new.zip", "--no-bundle"]) == 0
    assert seen == {"src": "old.zip", "out": "new.zip"}


def _dolby_c2_fake_repo(tmp_path):
    c2svc = tmp_path / "modules" / "dolby" / "c2service"
    c2svc.mkdir(parents=True)
    (c2svc / "a52sxq-dolby-c2-service").write_bytes(b"svc")
    (c2svc / "libSecC2ComponentStore.so").write_bytes(b"stub")
    stock = tmp_path / "a52sxq_stock" / "dolby_c2"
    (stock / "lib64").mkdir(parents=True)
    for name in (
        "libcodec2_soft_eac3dec.so",
        "libcodec2_soft_ac4dec.so",
        "libcodec2_soft_common.so",
    ):
        (stock / "lib64" / name).write_bytes(
            b"lib\x00libstagefright_foundation.so\x00tail"
        )
    for name in ("libdeccfg.so", "libprofileparamstorage.so"):
        (stock / "lib64" / name).write_bytes(b"lib")
    (stock / "lib64" / "libstagefright_foundation_vendor.so").write_bytes(
        b"lib\x00libstagefright_foundation_vendor.so\x00tail"
    )
    (stock / "apex17").mkdir()
    for name in (
        "libcodec2_hidl@1.0.so",
        "libcodec2_hidl@1.1.so",
        "libcodec2_hidl@1.2.so",
    ):
        (stock / "apex17" / name).write_bytes(b"hidl")
    (stock / "etc").mkdir()
    (stock / "etc" / "dax3_media_codecs_dolby_audio.xml").write_text(
        '<?xml version="1.0" ?>\n<!-- license -->\n<Included><Decoders>\n'
        '<MediaCodec name="c2.dolby.eac3.decoder"><Type name="audio/eac3-joc" />'
        '</MediaCodec>\n'
        '<MediaCodec name="c2.dolby.ac4.decoder" type="audio/ac4" />\n'
        '</Decoders></Included>\n'
    )
    return tmp_path


def test_install_a52sxq_dolby_c2(tmp_path, monkeypatch):
    import xml.etree.ElementTree as ET

    from port import oplus

    _dolby_c2_fake_repo(tmp_path)
    patch_both(
        monkeypatch, "__file__", str(tmp_path / "port" / "oplus.py")
    )

    system_image = tmp_path / "system_image"
    (system_image / "system").mkdir(parents=True)
    system_ext = tmp_path / "system_ext"
    system_ext.mkdir()
    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "system_ext": str(system_ext),
        },
        image_files={},
        log=lambda m: None,
    )

    oplus._install_a52sxq_dolby_c2(ctx)
    oplus._install_a52sxq_dolby_c2(ctx)  # idempotent file_contexts append

    assert (
        system_ext / "bin" / "a52sxq-dolby-c2-service"
    ).stat().st_mode & 0o777 == 0o755
    lib_dir = system_ext / "lib64" / "dolby_c2"
    assert len(list(lib_dir.iterdir())) == 11
    for lib in lib_dir.iterdir():
        assert lib.stat().st_mode & 0o777 == 0o644

    alias = (lib_dir / "libstagefright_foundatn14.so").read_bytes()
    assert b"libstagefright_foundatn14.so\x00" in alias
    assert b"libstagefright_foundation_vendor.so\x00" not in alias
    vendor = (lib_dir / "libstagefright_foundation_vendor.so").read_bytes()
    assert vendor == alias
    for name in (
        "libcodec2_soft_common.so",
        "libcodec2_soft_eac3dec.so",
        "libcodec2_soft_ac4dec.so",
    ):
        data = (lib_dir / name).read_bytes()
        assert b"libstagefright_foundatn14.so\x00" in data
        assert b"libstagefright_foundation.so\x00" not in data

    rc = (system_ext / "etc" / "init" / "a52sxq_dolby_c2.rc").read_text()
    assert rc == (
        "service a52sxq_dolby_c2 /system_ext/bin/a52sxq-dolby-c2-service\n"
        "    class main\n"
        "    user mediacodec\n"
        "    group camera drmrpc mediadrm\n"
        "    ioprio rt 4\n"
        "    task_profiles ProcessCapacityHigh\n"
    )
    vintf = (
        system_ext / "etc" / "vintf" / "manifest" / "a52sxq_dolby_c2.xml"
    ).read_text()
    assert "@1.2::IComponentStore/dolby" in vintf
    assert '<hal format="hidl" max-level="8">' in vintf

    fc = (
        system_ext / "etc" / "selinux" / "system_ext_file_contexts"
    ).read_text()
    assert fc.count("a52sxq-dolby-c2-service") == 1
    assert "u:object_r:mediaswcodec_exec:s0" in fc

    doc = ET.parse(
        system_image / "system" / "etc" / "media_codecs_c2.xml"
    ).getroot()
    assert doc.tag == "MediaCodecs"
    codecs = doc.findall("./Decoders/MediaCodec")
    assert {c.get("name") for c in codecs} == {
        "c2.dolby.eac3.decoder",
        "c2.dolby.ac4.decoder",
    }
    text = (system_image / "system" / "etc" / "media_codecs_c2.xml").read_text()
    assert "audio/eac3-joc" in text and "audio/ac4" in text



def _write_fake_vendor_img(tmp_path):
    """Build a minimal ext4 vendor.img holding the real stock
    etc/audio_effects.xml, using the repo prebuilt mke2fs/e2fsdroid."""
    import subprocess

    data = (Path(__file__).resolve().parent / "data" / "vendor_audio_effects.xml").read_bytes()
    tree = tmp_path / "vendor_tree"
    (tree / "etc").mkdir(parents=True)
    (tree / "etc" / "audio_effects.xml").write_bytes(data)
    repo = Path(__file__).resolve().parents[1]
    bindir = repo / "prebuilts" / "bin" / "Darwin" / "arm64"
    if not (bindir / "mke2fs").is_file():
        bindir = repo / "prebuilts" / "bin" / "Linux" / "x86_64"
    if not (bindir / "mke2fs").is_file():
        pytest.skip("mke2fs prebuilt not available")
    img = tmp_path / "a52sxq_stock" / "bundle" / "vendor.img"
    img.parent.mkdir(parents=True)
    with open(img, "wb") as f:
        f.truncate(8 * 1024 * 1024)
    env = dict(os.environ, E2FSPROGS_FAKE_TIME="1230768000")
    subprocess.run(
        [str(bindir / "mke2fs"), "-q", "-t", "ext4", "-b", "4096",
         "-O", "^has_journal", str(img), "8M"],
        check=True, env=env,
    )
    subprocess.run(
        [str(bindir / "e2fsdroid"), "-e", "-T", "1230768000",
         "-f", str(tree), "-a", "/", str(img)],
        check=True, env=env,
    )
    return img


def test_install_a52sxq_dolby(tmp_path, monkeypatch):
    import xml.etree.ElementTree as ET

    from port import oplus

    _write_fake_vendor_img(tmp_path)
    bridge = tmp_path / "modules" / "dolby" / "bridge"
    bridge.mkdir(parents=True)
    (bridge / "A52Dax.apk").write_bytes(b"apk-bytes")
    patch_both(
        monkeypatch, "__file__", str(tmp_path / "port" / "oplus.py")
    )

    system_image = tmp_path / "system_image"
    (system_image / "system" / "etc" / "selinux").mkdir(parents=True)
    (system_image / "system" / "etc" / "selinux" / "plat_file_contexts").write_text(
        "/system/etc/a52sxq/audio_effects_nomatch\\.xml u:object_r:system_file:s0\n"
    )
    system_ext = tmp_path / "system_ext"
    system_ext.mkdir()
    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "system_ext": str(system_ext),
        },
        image_files={},
        log=lambda m: None,
    )

    oplus._install_a52sxq_dolby(ctx)
    oplus._install_a52sxq_dolby(ctx)  # idempotent file_contexts append

    sysroot = system_image / "system"
    apk = sysroot / "priv-app" / "A52Dax" / "A52Dax.apk"
    assert apk.read_bytes() == b"apk-bytes"
    assert apk.stat().st_mode & 0o777 == 0o644

    perm = (sysroot / "etc" / "permissions" / "privapp-permissions-a52dax.xml").read_text()
    assert "io.github.quxng.a52dax" in perm
    assert "MODIFY_AUDIO_ROUTING" in perm
    ET.fromstring(perm)

    feat = (system_ext / "etc" / "permissions" / "oplus.system.features_a52dax.xml").read_text()
    assert "oplus.software.audio.dolby_support" in feat
    assert "oplus.software.audio.audioeffect_support" in feat
    ET.fromstring(feat)

    sysconf = (sysroot / "etc" / "sysconfig" / "a52dax.xml").read_text()
    assert "allow-in-power-save" in sysconf
    assert "hidden-api-whitelisted-app" in sysconf
    ET.fromstring(sysconf)

    effects = (sysroot / "etc" / "a52sxq" / "audio_effects.xml").read_bytes()
    tree = ET.fromstring(effects)
    assert tree.find(
        "{*}effects/{*}effect[@uuid='6ab06da4-c516-4611-8166-452799218539']"
    ) is not None
    assert b'<library name="a52_dap" path="libswdap.so"/>' in effects
    stock = (Path(__file__).resolve().parent / "data" / "vendor_audio_effects.xml").read_bytes()
    assert len(effects) > len(stock)

    fc = (sysroot / "etc" / "selinux" / "plat_file_contexts").read_text()
    line = "/(system/)?etc/a52sxq/audio_effects\\.xml u:object_r:vendor_configs_file:s0"
    assert fc.count(line) == 1  # idempotent single append
    assert fc.count("audio_effects") == 2  # ours + the nomatch fixture line


def test_install_a52sxq_dolby_missing_sources(tmp_path, monkeypatch):
    from port import oplus

    patch_both(
        monkeypatch, "__file__", str(tmp_path / "port" / "oplus.py")
    )
    system_image = tmp_path / "system_image"
    (system_image / "system").mkdir(parents=True)
    logs = []
    ctx = PatchContext(
        partition_dirs={"system": str(system_image)},
        image_files={},
        log=logs.append,
    )
    oplus._install_a52sxq_dolby(ctx)
    assert not (system_image / "system" / "priv-app").exists()
    assert any("Skipping a52sxq Dolby Atmos" in m for m in logs)

def test_install_a52sxq_dolby_c2_missing_source(tmp_path, monkeypatch):
    from port import oplus

    _dolby_c2_fake_repo(tmp_path)
    patch_both(
        monkeypatch, "__file__", str(tmp_path / "port" / "oplus.py")
    )
    (tmp_path / "a52sxq_stock" / "dolby_c2" / "apex17"
     / "libcodec2_hidl@1.2.so").unlink()

    system_image = tmp_path / "system_image"
    (system_image / "system").mkdir(parents=True)
    system_ext = tmp_path / "system_ext"
    system_ext.mkdir()
    messages = []
    ctx = PatchContext(
        partition_dirs={
            "system": str(system_image),
            "system_ext": str(system_ext),
        },
        image_files={},
        log=messages.append,
    )
    oplus._install_a52sxq_dolby_c2(ctx)

    assert not list(system_ext.iterdir())
    assert not list((system_image / "system").iterdir())
    assert any("Skipping a52sxq Dolby Codec2" in m for m in messages)


def test_a52sxq_build_twrp_zip_deflated_measured_offset(tmp_path):
    import re as _re
    import struct as _struct
    import zipfile as zf

    from port.cli import build_twrp_zip

    # a few-MiB fake build: system.img stored, product + bundle deflated
    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    system_bytes = _write_fake_erofs(system_img, blocks=1024)
    product_bytes = os.urandom(3 * 1024 * 1024)
    product_img.write_bytes(product_bytes)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    vendor_bytes = os.urandom(2 * 1024 * 1024)
    (bundle / "vendor.img").write_bytes(vendor_bytes)

    out = tmp_path / "out.zip"
    build_twrp_zip(
        str(system_img),
        str(product_img),
        str(out),
        source_name="fw.zip",
        extra_info={"display_id": "PKX110_17.0.1.201(CN01)"},
        bundle_dir=str(bundle),
        log=lambda m: None,
    )

    with zf.ZipFile(out) as z:
        assert z.getinfo("images/system.img.gz").compress_type == zf.ZIP_STORED
        for name in ("images/product.img", "images/vendor.img"):
            assert z.getinfo(name).compress_type == zf.ZIP_DEFLATED
        # deflated round-trips
        assert z.read("images/product.img") == product_bytes
        assert z.read("images/vendor.img") == vendor_bytes
        assert gzip.decompress(z.read("images/system.img.gz")) == system_bytes
        # header derived from display_id
        binary = z.read("META-INF/com/google/android/update-binary").decode()
        assert (
            'ui_print "ColorOS 17.0.1 for Galaxy A52s 5G (a52sxq) by quxng"'
            in binary
        )
        assert 'ui_print "Ported from OnePlus 13T (PKX110)"' in binary
        assert 'ui_print "Flashing vendor..."' in binary
        # bundle logical partition still resizes/maps silently
        assert "Resizing vendor" not in binary
        # every entry before system.img sits below 4 GiB (non-ZIP64)
        for info in z.infolist():
            if info.filename == "images/system.img.gz":
                break
            assert info.header_offset < (1 << 32)
        hdr = z.getinfo("images/system.img.gz").header_offset

    # the embedded SYS_OFFSET_4K lands exactly on the stored payload
    offset = int(_re.search(r"SYS_OFFSET_4K=(\d+)", binary).group(1)) * 4096
    with open(out, "rb") as f:
        f.seek(hdr + 26)
        nlen, xlen = _struct.unpack("<HH", f.read(4))
        payload = hdr + 30 + nlen + xlen
        assert payload == offset
        assert offset % 4096 == 0
    assert _installer_system_img(out, binary) == system_bytes


def test_a52sxq_mkfs_workers_flag():
    from port.cli import _mkfs_erofs_workers_flag

    flag = _mkfs_erofs_workers_flag(
        " --workers=#           set the number of worker threads to #\n"
    )
    assert flag == f"--workers={os.cpu_count() or 1}"
    assert _mkfs_erofs_workers_flag("usage: mkfs.erofs [options]") is None


_SUBSYS_SMALI = """.class Lcom/oplus/internal/ClientMessengerHelper$1;
.super Ljava/lang/Object;

.method public whitelist test-api run()V
    .locals 4

    iget-object v0, p0, Lcom/oplus/internal/ClientMessengerHelper$1;->val$serviceName:Ljava/lang/String;

    invoke-static {v0}, Landroid/os/ServiceManager;->waitForService(Ljava/lang/String;)Landroid/os/IBinder;

    iget-object v0, p0, Lcom/oplus/internal/ClientMessengerHelper$1;->this$0:Lcom/oplus/internal/ClientMessengerHelper;

    invoke-static {v0}, Lcom/oplus/internal/ClientMessengerHelper;->-$$Nest$fgetmServiceInfoMap(Lcom/oplus/internal/ClientMessengerHelper;)Ljava/util/HashMap;

    move-result-object v0

    return-void
.end method
"""


def _write_subsys_fixture(out_dir):
    target = (
        out_dir / "smali" / "com" / "oplus" / "internal"
        / "ClientMessengerHelper$1.smali"
    )
    target.parent.mkdir(parents=True)
    target.write_text(_SUBSYS_SMALI)
    return target


def test_patch_a52sxq_subsys_wait(tmp_path):
    from port.oplus import _patch_a52sxq_subsys_wait

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    target = _write_subsys_fixture(out_dir)

    assert _patch_a52sxq_subsys_wait(str(out_dir)) is True
    text = target.read_text()
    assert "checkService(Ljava/lang/String;)Landroid/os/IBinder;" in text
    assert "waitForService" not in text
    assert "if-nez v0, :cond_a52_subsys_up" in text
    assert ":cond_a52_subsys_up" in text
    # happy path continues into the original iget-object overwrite
    up = text.index(":cond_a52_subsys_up")
    assert "iget-object v0," in text[up:]

    # idempotent: second run changes nothing
    assert _patch_a52sxq_subsys_wait(str(out_dir)) is False


def test_patch_a52sxq_subsys_wait_missing(tmp_path):
    from port.oplus import _patch_a52sxq_subsys_wait

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    assert _patch_a52sxq_subsys_wait(str(out_dir)) is False


def _network_stack_smali(method_prefix, lambda_ctor):
    return (
        ".class Lcom/oplus/network/OplusNetworkStackManager;\n"
        ".super Ljava/lang/Object;\n"
        "\n"
        + method_prefix
        + " initService()V\n"
        "    .locals 4\n"
        "\n"
        '    const-string v0, "oplusnetworkstack"\n'
        "\n"
        "    invoke-static {v0}, Lcom/oplus/wrapper/os/ServiceManager;->getService(Ljava/lang/String;)Landroid/os/IBinder;\n"
        "\n"
        "    move-result-object v0\n"
        "\n"
        "    invoke-static {v0}, Lcom/oplus/network/IOplusNetworkStack$Stub;->asInterface(Landroid/os/IBinder;)Lcom/oplus/network/IOplusNetworkStack;\n"
        "\n"
        "    move-result-object v1\n"
        "\n"
        "    sput-object v1, Lcom/oplus/network/OplusNetworkStackManager;->sNetworkStackService:Lcom/oplus/network/IOplusNetworkStack;\n"
        "\n"
        '    const-string v2, "OplusNetworkStackManager"\n'
        "\n"
        "    if-eqz v1, :cond_0\n"
        "\n"
        "    :try_start_0\n"
        '    const-string v1, "registerTcpScoreChange start!"\n'
        "\n"
        "    invoke-static {v2, v1}, Landroid/util/Log;->e(Ljava/lang/String;Ljava/lang/String;)I\n"
        "\n"
        "    invoke-static {}, Lcom/oplus/network/OplusNetworkStackManager;->initCallBack()V\n"
        "\n"
        "    return-void\n"
        "\n"
        "    :catch_0\n"
        '    const-string v0, "registerTcpScoreChange fail!"\n'
        "\n"
        "    invoke-static {v2, v0}, Landroid/util/Log;->e(Ljava/lang/String;Ljava/lang/String;)I\n"
        "\n"
        "    return-void\n"
        "\n"
        "    :cond_0\n"
        '    const-string v0, "initService mNetworkStackService is null, try again in 10s"\n'
        "\n"
        "    invoke-static {v2, v0}, Landroid/util/Log;->e(Ljava/lang/String;Ljava/lang/String;)I\n"
        "\n"
        "    sget-object v0, Lcom/oplus/network/OplusNetworkStackManager;->sHandler:Landroid/os/Handler;\n"
        "\n"
        + lambda_ctor
        + "\n"
        "    const-wide/16 v2, 0x2710\n"
        "\n"
        "    invoke-virtual {v0, v1, v2, v3}, Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )


_WIFI_SHAPE = _network_stack_smali(
    ".method public static",
    "    new-instance v1, Lcom/oplus/network/OplusNetworkStackManager$$ExternalSyntheticLambda1;\n\n"
    "    const/4 v2, 0x0\n\n"
    "    invoke-direct {v1, v2}, Lcom/oplus/network/OplusNetworkStackManager$$ExternalSyntheticLambda1;-><init>(I)V",
)
_TELEPHONY_SHAPE = _network_stack_smali(
    ".method private static",
    "    new-instance v1, Lcom/oplus/network/OplusNetworkStackManager$$ExternalSyntheticLambda1;\n\n"
    "    invoke-direct {v1}, Lcom/oplus/network/OplusNetworkStackManager$$ExternalSyntheticLambda1;-><init>()V",
)


def _write_network_stack_fixture(out_dir, shape):
    target = (
        out_dir / "smali" / "com" / "oplus" / "network"
        / "OplusNetworkStackManager.smali"
    )
    target.parent.mkdir(parents=True)
    target.write_text(shape)
    return target


def test_patch_a52sxq_network_stack_retry(tmp_path):
    from port.oplus import _patch_a52sxq_network_stack_retry

    for shape in (_WIFI_SHAPE, _TELEPHONY_SHAPE):
        out_dir = tmp_path / ("out_wifi" if shape is _WIFI_SHAPE else "out_tel")
        out_dir.mkdir()
        target = _write_network_stack_fixture(out_dir, shape)

        assert _patch_a52sxq_network_stack_retry(str(out_dir)) is True
        text = target.read_text()
        assert "try again in 10s" not in text
        assert "postDelayed" not in text
        # happy path untouched: initCallBack still there, cond_0 -> bare return
        assert "invoke-static {}, Lcom/oplus/network/OplusNetworkStackManager;->initCallBack()V" in text
        assert re.search(r":cond_0\n    return-void\n\.end method", text)
        assert "if-eqz v1, :cond_0" in text

        # idempotent
        assert _patch_a52sxq_network_stack_retry(str(out_dir)) is False


def test_patch_a52sxq_network_stack_retry_missing(tmp_path):
    from port.oplus import _patch_a52sxq_network_stack_retry

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    assert _patch_a52sxq_network_stack_retry(str(out_dir)) is False


def test_default_output_zip():
    from port.cli import _default_output_zip

    assert _default_output_zip(
        "PKX110_17.0.1.201(CN01)", "20261214"
    ) == os.path.join("out", "ColorOS-CN-17.0.1-a52sxq-20261214.zip")
    assert _default_output_zip("", "20261214") == os.path.join(
        "out", "ColorOS-CN-17-a52sxq-20261214.zip"
    )


def test_a52sxq_kernel_bundle_labels():
    import port.cli as port

    assert port.DEFAULT_KERNEL == "5.4"
    assert os.path.basename(port.DEFAULT_BUNDLE_DIR) == "bundle"
    assert os.path.basename(port.KERNEL_BUNDLE_DIRS["5.4"]) == "bundle-5.4"
    assert os.path.basename(port.KERNEL_BUNDLE_DIRS["6.12"]) == "bundle-6.12"
    assert port._kernel_label(port.DEFAULT_BUNDLE_DIR) == "5.4"
    assert port._kernel_label(port.KERNEL_BUNDLE_DIRS["5.4"]) == "5.4"
    assert port._kernel_label(port.KERNEL_BUNDLE_DIRS["6.12"]) == "6.12"
    assert port._kernel_label(None, "6.12") == "6.12"
    assert port._kernel_label("/tmp/custom-5.4") == "5.4"
    assert port._kernel_label("/tmp/custom-6.12") == "6.12"
    assert port._kernel_label(None) == "none"
    assert port._kernel_label("/tmp/custom") == "custom"


def test_a52sxq_cli_kernel_and_bundle_mutually_exclusive():
    import port.cli as port

    with pytest.raises(SystemExit):
        port.main(["--kernel", "5.4", "--bundle", "/tmp", "--repack-from", "a", "b"])
    with pytest.raises(SystemExit):
        port.main(["--kernel", "6.12", "--no-bundle", "fw.zip", "out.zip"])


def test_a52sxq_build_twrp_zip_records_kernel_label(tmp_path):
    import zipfile as zf
    from port.cli import build_twrp_zip

    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    _write_fake_erofs(system_img)
    product_img.write_bytes(b"\x01" * 512)
    out = tmp_path / "out.zip"
    build_twrp_zip(
        str(system_img),
        str(product_img),
        str(out),
        extra_info={"kernel": "5.4"},
        log=lambda m: None,
    )
    with zf.ZipFile(out) as z:
        assert "kernel: 5.4" in z.read("build-info.txt").decode()


def test_strip_prop_prefixes_game_voip_audio(tmp_path):
    from port.oplus import _STRIP_PROP_PREFIXES, _strip_conflicting_props

    expected = (
        "ro.oplus.audio.game_low_latency=",
        "ro.oplus.audio.support.low_latency_game=",
        "ro.oplus.audio.support.low_latency_game_effect=",
        "ro.oplus.audio.support.low_latency_game_effect.show_ui=",
        "ro.oplus.audio.effect.speaker_geq=",
        "ro.oplus.audio.voip_record_white_app_support=",
    )
    for prefix in expected:
        assert prefix in _STRIP_PROP_PREFIXES

    prop = tmp_path / "build.prop"
    prop.write_text(
        "ro.oplus.audio.game_low_latency=1\n"
        "ro.oplus.audio.support.low_latency_game=1\n"
        "ro.oplus.audio.support.low_latency_game_effect=1\n"
        "ro.oplus.audio.support.low_latency_game_effect.show_ui=1\n"
        "ro.oplus.audio.effect.speaker_geq=1\n"
        "ro.oplus.audio.voip_record_white_app_support=1\n"
        "ro.oplus.audio.effect.type=oplus\n"
        "ro.product.brand=OnePlus\n"
        "persist.sys.timezone=Europe/Oslo\n"
    )
    _strip_conflicting_props(str(prop))
    out = prop.read_text()
    for prefix in expected:
        assert prefix not in out
    assert "ro.product.brand=OnePlus" in out
    assert "persist.sys.timezone=Europe/Oslo" in out


def test_a52sxq_imsstack_seapp_contexts(tmp_path):
    from port.oplus import _patch_a52sxq_selinux_enforcing

    system = tmp_path / "system"
    selinux = system / "etc" / "selinux"
    selinux.mkdir(parents=True)
    (selinux / "plat_file_contexts").write_text("/dev/null u:object_r:null_device:s0\n")
    system_ext = tmp_path / "system_ext"
    se_selinux = system_ext / "etc" / "selinux"
    se_selinux.mkdir(parents=True)
    (se_selinux / "system_ext_seapp_contexts").write_text(
        "user=_app seinfo=platform name=com.android.ims domain=radio type=radio_data_file\n"
    )
    messages = []
    ctx = PatchContext(
        partition_dirs={"system": str(system), "system_ext": str(system_ext)},
        image_files={},
        log=messages.append,
    )

    _patch_a52sxq_selinux_enforcing(ctx)

    seapp = (se_selinux / "system_ext_seapp_contexts").read_text()
    assert (
        "user=_app seinfo=platform name=com.android.imsstack "
        "isPrivApp=true domain=radio type=radio_data_file\n" in seapp
    )
    assert seapp.endswith("\n")
    assert any("imsstack" in m for m in messages)

    # idempotent: a second run must not duplicate the entry
    _patch_a52sxq_selinux_enforcing(ctx)
    seapp2 = (se_selinux / "system_ext_seapp_contexts").read_text()
    assert seapp2.count("name=com.android.imsstack") == 1


def test_a52sxq_imsmedia_scheduling_policy_cil():
    repo = Path(__file__).resolve().parents[1]
    cil = (repo / "device" / "a52sxq" / "sepolicy" / "a52sxq_boot_avcs.cil").read_text()
    assert "(allow radio scheduling_policy_service (service_manager (find)))" in cil


def test_a52sxq_ims_sms_fallback(tmp_path):
    from port.oplus import _patch_a52sxq_ims_sms_fallback

    smali_dir = tmp_path / "com" / "android" / "internal" / "telephony"
    smali_dir.mkdir(parents=True)
    target = smali_dir / "ImsSmsDispatcher$4.smali"
    target.write_text(
        ".class public Lcom/android/internal/telephony/ImsSmsDispatcher$4;\n"
        ".super Ljava/lang/Object;\n\n"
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
        "\n"
        "    const-string v3, \"onSendSmsResult token=\"\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_ims_sms_fallback(str(tmp_path)) is True
    text = target.read_text()
    # status==2 && reason==0x13 -> status=4 rewrite injected after the param
    # copies, using low registers v2/v5 (p3/p4 sit in v29/v30 which if-ne
    # cannot encode).
    assert "const/4 v7, 0x2" in text
    assert "if-ne v2, v7, :cond_a52_sms_fb" in text
    assert "const/16 v7, 0x13" in text
    assert "if-ne v5, v7, :cond_a52_sms_fb" in text
    assert "const/4 v2, 0x4" in text
    # injection sits between the p5 copy and the first real instruction
    assert text.index("move/from16 v6, p5") < text.index("const/4 v7, 0x2")
    assert text.index("const/4 v7, 0x2") < text.index('const-string v3, "onSendSmsResult')

    # idempotent (labels are renamed by baksmali on rebuild, so the guard
    # keys on the surviving instructions)
    assert _patch_a52sxq_ims_sms_fallback(str(tmp_path)) is False


def test_a52sxq_ims_smsc_from_sim(tmp_path):
    import re

    from port.oplus import _A52SXQ_SMSC_HELPER, _patch_a52sxq_ims_smsc_from_sim

    smali_dir = tmp_path / "com" / "android" / "internal" / "telephony"
    smali_dir.mkdir(parents=True)
    target = smali_dir / "ImsSmsDispatcher.smali"
    target.write_text(
        ".class public Lcom/android/internal/telephony/ImsSmsDispatcher;\n\n"
        ".method public blacklist sendSms(Lcom/android/internal/telephony/"
        "SMSDispatcher$SmsTracker;)V\n"
        "    .locals 24\n\n"
        "    if-eqz v0, :cond_2\n\n"
        "    invoke-static {v0}, Lcom/android/internal/telephony/uicc/IccUtils;"
        "->bytesToHexString([B)Ljava/lang/String;\n\n"
        "    move-result-object v0\n\n"
        "    :cond_2\n"
        "    return-void\n"
        ".end method\n"
    )
    assert _patch_a52sxq_ims_smsc_from_sim(str(tmp_path)) is True
    text = target.read_text()
    send = text[: text.index(".end method")]
    assert "invoke-direct {v1, v0}" in send and "a52sxqSmscHex([B)" in send
    assert "bytesToHexString" not in send
    assert text.count(".method private blacklist a52sxqSmscHex") == 1
    assert _patch_a52sxq_ims_smsc_from_sim(str(tmp_path)) is False

    # The regexes embedded in the smali, unescaped the way smali does it.
    strip, valid = (
        m.replace("\\\\", "\\")
        for m in re.findall(r'const-string v1, "([^"S][^"]*)"', _A52SXQ_SMSC_HELPER)
    )

    def number(uri):
        value = re.sub(strip, "", uri)
        return value if re.fullmatch(valid, value) else None

    assert number("tel:+917011075009") == "+917011075009"
    assert number("sip:+917011075009@ims.example;user=phone") == "+917011075009"
    assert number("tel:+91-70110-75009;phone-context=x") == "+917011075009"
    assert number("sip:smsc@ims.example") is None
    assert number("") is None


def test_wireless_charging_features_are_dropped(tmp_path):
    from port.oplus import _drop_wireless_charging_features

    ext = tmp_path / "etc" / "extension"
    perm = tmp_path / "etc" / "permissions"
    ext.mkdir(parents=True)
    perm.mkdir(parents=True)
    (ext / "a.xml").write_text(
        '<extend_features>\n'
        '\t<app_feature name="os.charge.settings.wirelesscharging.power" args="int:50"/>\n'
        '\t<app_feature name="oplus.power.onwirelesscharger.support" />\n'
        '\t<app_feature name="os.charge.settings.longchargeprotection.ai"/>\n'
        '</extend_features>\n'
    )
    (perm / "b.xml").write_text(
        '<permissions>\n<feature name="oplus.power.onwirelesscharger.support" />\n</permissions>\n'
    )
    assert _drop_wireless_charging_features(str(tmp_path)) == 3
    kept = (ext / "a.xml").read_text() + (perm / "b.xml").read_text()
    assert "longchargeprotection" in kept
    assert 'name="oplus.power' not in kept and 'name="os.charge.settings.wireless' not in kept
    assert _drop_wireless_charging_features(str(tmp_path)) == 0


def test_a52sxq_ims_ussd_fallback(tmp_path):
    from port.oplus import _patch_a52sxq_ims_ussd_fallback

    smali_dir = (
        tmp_path / "com" / "android" / "internal" / "telephony" / "imsphone"
    )
    smali_dir.mkdir(parents=True)
    target = smali_dir / "ImsPhoneCallTracker$9.smali"
    target.write_text(
        ".class public Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public onCallStartFailed(Lcom/android/ims/ImsCall;Landroid/telephony/ims/ImsReasonInfo;)V\n"
        "    .locals 5\n"
        "\n"
        "    new-instance v0, Ljava/lang/StringBuilder;\n"
        "\n"
        "    const-string v1, \"reasonCode=\"\n"
        "\n"
        "    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;\n"
        "\n"
        "    const-string v1, \"mUssdSession is not null\"\n"
        "\n"
        "    invoke-virtual {v0, v1}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->log(Ljava/lang/String;)V\n"
        "\n"
        "    invoke-virtual {p2}, Landroid/telephony/ims/ImsReasonInfo;->getCode()I\n"
        "\n"
        "    move-result v0\n"
        "\n"
        "    const/16 v1, 0x92\n"
        "\n"
        "    if-ne v0, v1, :cond_0\n"
        "\n"
        "    iget-object v0, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;\n"
        "\n"
        "    invoke-static {v0}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->-$$Nest$fgetmUssdMethod(Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;)I\n"
        "\n"
        "    move-result v0\n"
        "\n"
        "    const/4 v1, 0x3\n"
        "\n"
        "    if-eq v0, v1, :cond_0\n"
        "\n"
        "    iget-object v0, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;\n"
        "\n"
        "    invoke-static {v0}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->-$$Nest$fgetmPhone(Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;)Lcom/android/internal/telephony/GsmCdmaPhone;\n"
        "\n"
        "    move-result-object v0\n"
        "\n"
        "    invoke-virtual {v0}, Lcom/android/internal/telephony/GsmCdmaPhone;->initiateSilentRedial()V\n"
        "\n"
        "    :cond_0\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is True
    text = target.read_text()
    # the code==146 (0x92) gate is gone entirely
    assert "const/16 v1, 0x92" not in text
    assert "if-ne v0, v1, :cond_0" not in text
    assert "ImsReasonInfo;->getCode()I" not in text.split(
        "onCallStartFailed", 1
    )[1].split(".end method", 1)[0]
    # the mUssdMethod != 3 (USSD_OVER_IMS_ONLY) guard survives untouched
    assert "-$$Nest$fgetmUssdMethod" in text
    assert "const/4 v1, 0x3" in text
    assert "if-eq v0, v1, :cond_0" in text
    assert "initiateSilentRedial" in text
    # the reasonCode log at the top of the method is preserved
    assert 'const-string v1, "reasonCode="' in text
    assert 'const-string v1, "mUssdSession is not null"' in text
    # the mUssdSession log line still sits right before the ussdMethod read
    body = text.split("onCallStartFailed", 1)[1]
    assert body.index("mUssdSession is not null") < body.index(
        "-$$Nest$fgetmUssdMethod"
    )

    # idempotent: the gate is gone, so a second call changes nothing
    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is False

    # missing file -> False
    target.unlink()
    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is False


def test_a52sxq_ims_ussd_release_no_error(tmp_path):
    from port.oplus import _patch_a52sxq_ims_ussd_fallback

    smali_dir = (
        tmp_path / "com" / "android" / "internal" / "telephony" / "imsphone"
    )
    smali_dir.mkdir(parents=True)
    ims_phone = smali_dir / "ImsPhone.smali"
    ims_phone.write_text(
        ".class public Lcom/android/internal/telephony/imsphone/ImsPhone;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public onIncomingUSSD(ILjava/lang/String;)V\n"
        "    .locals 4\n"
        "\n"
        "    iget-object v0, p0, Lcom/android/internal/telephony/imsphone/ImsPhone;->mPendingMMIs:Ljava/util/ArrayList;\n"
        "\n"
        "    invoke-virtual {v0}, Ljava/util/ArrayList;->size()I\n"
        "\n"
        "    move-result v0\n"
        "\n"
        "    if-eqz v0, :cond_6\n"
        "\n"
        "    invoke-virtual {v0}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->onUssdFinishedError()V\n"
        "\n"
        "    :cond_6\n"
        "    const/4 v1, 0x1\n"
        "\n"
        "    invoke-static {p2, v1, p0, p1}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->newNetworkInitiatedUssd(Ljava/lang/String;ZLcom/android/internal/telephony/imsphone/ImsPhone;Lcom/android/internal/hidden_from_bootclasspath/com/android/internal/telephony/flags/FeatureFlags;)Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;\n"
        "\n"
        "    move-result-object p0\n"
        "\n"
        "    invoke-virtual {p0}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->onUssdFinishedError()V\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    # ImsPhoneCallTracker$9.smali missing entirely: ImsPhone.smali must
    # still be patched and the return value must reflect it.
    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is True
    text = ims_phone.read_text()
    # orphan dummy MMI is cancelled silently instead of erroring
    assert (
        "move-result-object p0\n\n    invoke-virtual {p0}, "
        "Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->cancel()V"
        in text
    )
    # the in-flight error path still calls onUssdFinishedError
    assert (
        "invoke-virtual {v0}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->onUssdFinishedError()V"
        in text
    )

    # idempotent
    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is False


def test_a52sxq_ims_ussd_fallback_partial_reuse_cache(tmp_path):
    """A reuse-cache tree where ImsPhoneCallTracker$9 is already patched must
    still get the ImsPhone.smali fix exactly once."""
    from port.oplus import _patch_a52sxq_ims_ussd_fallback

    smali_dir = (
        tmp_path / "com" / "android" / "internal" / "telephony" / "imsphone"
    )
    smali_dir.mkdir(parents=True)
    # $9 already patched: no 0x92 gate, but the mUssdMethod guard present.
    (smali_dir / "ImsPhoneCallTracker$9.smali").write_text(
        ".class public Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public onCallStartFailed(Lcom/android/ims/ImsCall;Landroid/telephony/ims/ImsReasonInfo;)V\n"
        "    .locals 5\n"
        "\n"
        "    invoke-static {v0}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->-$$Nest$fgetmUssdMethod(Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;)I\n"
        "\n"
        "    move-result v0\n"
        "\n"
        "    const/4 v1, 0x3\n"
        "\n"
        "    if-eq v0, v1, :cond_0\n"
        "\n"
        "    :cond_0\n"
        "    return-void\n"
        ".end method\n"
    )
    ims_phone = smali_dir / "ImsPhone.smali"
    ims_phone.write_text(
        ".class public Lcom/android/internal/telephony/imsphone/ImsPhone;\n"
        ".super Ljava/lang/Object;\n\n"
        ".method public onIncomingUSSD(ILjava/lang/String;)V\n"
        "    .locals 4\n"
        "\n"
        "    invoke-static {p2, v1, p0, p1}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->newNetworkInitiatedUssd(Ljava/lang/String;ZLcom/android/internal/telephony/imsphone/ImsPhone;Lcom/android/internal/hidden_from_bootclasspath/com/android/internal/telephony/flags/FeatureFlags;)Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;\n"
        "\n"
        "    move-result-object p0\n"
        "\n"
        "    invoke-virtual {p0}, Lcom/android/internal/telephony/imsphone/ImsPhoneMmiCode;->onUssdFinishedError()V\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is True
    assert "->cancel()V" in ims_phone.read_text()
    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is False



_USSD_STARTFAILED_PATCHED = """.method public blacklist onCallStartFailed(Lcom/android/ims/ImsCall;Landroid/telephony/ims/ImsReasonInfo;)V
    .locals 3

    iget-object v0, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;

    invoke-static {v0}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->-$$Nest$fgetmUssdMethod(Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;)I

    move-result v0

    const/4 v1, 0x3

    if-eq v0, v1, :cond_0

    :cond_0
    return-void
.end method
"""

_USSD_MODE_METHOD = """.method public blacklist onCallUssdMessageReceived(Lcom/android/ims/ImsCall;ILjava/lang/String;)V
    .locals 2

    iget-object p1, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;

    new-instance v0, Ljava/lang/StringBuilder;

    const-string v1, "mImsUssdListener onCallUssdMessageReceived mode="

    invoke-direct {v0, v1}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0, p2}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v0

    invoke-virtual {p1, v0}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->log(Ljava/lang/String;)V

    const/4 p1, 0x1

    if-eqz p2, :cond_1

    if-eq p2, p1, :cond_0

    const/4 p2, -0x1

    goto :goto_0

    :cond_0
    move p2, p1

    goto :goto_0

    :cond_1
    const/4 p2, 0x0

    :goto_0
    if-ne p2, p1, :cond_2

    invoke-static {p3}, Landroid/text/TextUtils;->isEmpty(Ljava/lang/CharSequence;)Z

    move-result p1

    if-eqz p1, :cond_3

    :cond_2
    iget-object p1, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;

    invoke-static {p1}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->-$$Nest$fgetmUssdSession(Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;)Lcom/android/ims/ImsCall;

    move-result-object p1

    invoke-virtual {p1}, Lcom/android/ims/ImsCall;->close()V

    iget-object p1, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;

    const/4 v0, 0x0

    invoke-static {p1, v0}, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->-$$Nest$fputmUssdSession(Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;Lcom/android/ims/ImsCall;)V

    :cond_3
    iget-object p0, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;->this$0:Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;

    iget-object p0, p0, Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker;->mPhone:Lcom/android/internal/telephony/imsphone/ImsPhone;

    invoke-virtual {p0, p2, p3}, Lcom/android/internal/telephony/imsphone/ImsPhone;->onIncomingUSSD(ILjava/lang/String;)V

    return-void
.end method
"""

_USSD_CLASS_HEADER = """.class public Lcom/android/internal/telephony/imsphone/ImsPhoneCallTracker$9;
.super Lcom/android/ims/ImsCall$Listener;

"""

def test_a52sxq_ims_ussd_mode_minus_one_fallback(tmp_path):
    """Globe PH-style carriers answer the IMS USSD INVITE with 200 OK and then
    send an empty BYE: onCallUssdMessageReceived(mode=-1) fires while the
    initial MO MMI is still pending, so the patched tail must redial over CS."""
    from port.oplus import _patch_a52sxq_ims_ussd_fallback

    smali_dir = (
        tmp_path / "com" / "android" / "internal" / "telephony" / "imsphone"
    )
    smali_dir.mkdir(parents=True)
    target = smali_dir / "ImsPhoneCallTracker$9.smali"
    target.write_text(
        _USSD_CLASS_HEADER + _USSD_STARTFAILED_PATCHED + "\n" + _USSD_MODE_METHOD
    )

    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is True
    text = target.read_text()
    body = text.split("onCallUssdMessageReceived", 1)[1]
    # .locals bumped so the v0-v2 scratch registers are valid locals
    assert "    .locals 3" in body
    assert "    .locals 2" not in body
    for needle in (
        ":cond_a52_ussd_orig",
        ":cond_a52_ussd_loop",
        "-$$Nest$fgetmUssdMethod",
        "isPendingUSSD()Z",
        "getMessage()Ljava/lang/CharSequence;",
        "getUssdCallbackReceiver()Landroid/os/ResultReceiver;",
        "Ljava/util/List;->clear()V",
        "initiateSilentRedial()V",
        "falling back to CS via silent redial",
    ):
        assert needle in body, needle
    # injection sits BEFORE the onIncomingUSSD forward; forward survives
    assert body.index(":cond_a52_ussd_orig") < body.index(
        "onIncomingUSSD(ILjava/lang/String;)V"
    )
    assert "const/4 p2, -0x1" in body
    assert "invoke-virtual {p0, p2, p3}" in body

    # idempotent
    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is False


def test_a52sxq_ims_ussd_mode_minus_one_partial_reuse_cache(tmp_path):
    """reuse-cache: onCallStartFailed already patched (no 0x92 gate) and
    onCallUssdMessageReceived not yet -> only the latter gets patched."""
    from port.oplus import _patch_a52sxq_ims_ussd_fallback

    smali_dir = (
        tmp_path / "com" / "android" / "internal" / "telephony" / "imsphone"
    )
    smali_dir.mkdir(parents=True)
    target = smali_dir / "ImsPhoneCallTracker$9.smali"
    target.write_text(
        _USSD_CLASS_HEADER + _USSD_STARTFAILED_PATCHED + "\n" + _USSD_MODE_METHOD
    )

    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is True
    text = target.read_text()
    startfailed = text.split("onCallStartFailed", 1)[1].split(".end method", 1)[0]
    # startfailed untouched: no injection artifacts inside it
    assert ":cond_a52_ussd" not in startfailed
    assert "const/16 v1, 0x92" not in startfailed
    ussd = text.split("onCallUssdMessageReceived", 1)[1]
    assert ":cond_a52_ussd_orig" in ussd
    assert _patch_a52sxq_ims_ussd_fallback(str(tmp_path)) is False


def test_plat_file_contexts_preserves_logcat_exec(tmp_path):
    """Rewriting logcat_exec -> logd_exec in plat_file_contexts broke non-root
    adb logcat: shell/appdomain/dumpstate holds are granted on logcat_exec,
    not logd_exec, so /system/bin/logcat must keep its stock label."""
    repo = Path(__file__).resolve().parents[1]
    cli_src = (repo / "port" / "cli.py").read_text()
    pipeline_src = (repo / "port" / "core" / "pipeline.py").read_text()
    for name, text in (("cli.py", cli_src), ("pipeline.py", pipeline_src)):
        assert "logcat_exec:s0" not in text, name
        assert "logd_exec:s0" not in text or "logcat" not in text, name


def test_a52sxq_sim_reenable(tmp_path):
    from port.oplus import _patch_a52sxq_sim_reenable

    smali_dir = (
        tmp_path / "com" / "android" / "internal" / "telephony" / "subscription"
    )
    smali_dir.mkdir(parents=True)
    target = smali_dir / "SubscriptionManagerService.smali"
    target.write_text(
        ".class public Lcom/android/internal/telephony/subscription/SubscriptionManagerService;\n"
        ".super Ljava/lang/Object;\n\n"
        ".field private final blacklist mSimState:[I\n\n"
        ".method public blacklist setUiccApplicationsEnabled(ZI)V\n"
        "    .locals 6\n"
        "\n"
        "    invoke-static {}, Landroid/os/Binder;->clearCallingIdentity()J\n"
        "\n"
        "    move-result-wide v2\n"
        "\n"
        "    const/4 v4, 0x0\n"
        "\n"
        "    iget-object v1, p0, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->mSubscriptionDatabaseManager:Lcom/android/internal/telephony/subscription/SubscriptionDatabaseManager;\n"
        "\n"
        "    iget-object p0, p0, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->mSubscriptionManagerServiceCallbacks:Ljava/util/Set;\n"
        "\n"
        "    new-instance p1, Lcom/android/internal/telephony/subscription/SubscriptionManagerService$$ExternalSyntheticLambda40;\n"
        "\n"
        "    invoke-direct {p1, p2}, Lcom/android/internal/telephony/subscription/SubscriptionManagerService$$ExternalSyntheticLambda40;-><init>(I)V\n"
        "\n"
        "    invoke-interface {p0, p1}, Ljava/util/Set;->forEach(Ljava/util/function/Consumer;)V\n"
        "\n"
        "    :cond_3\n"
        "    invoke-static {v2, v3}, Landroid/os/Binder;->restoreCallingIdentity(J)V\n"
        "\n"
        "    return-void\n"
        ".end method\n"
    )

    assert _patch_a52sxq_sim_reenable(str(tmp_path)) is True
    text = target.read_text()
    # guard: only when enabling (p1 != 0), ext path did not handle it
    # (v4 == 0) and the sub is still slot-less (simSlotIndex < 0)
    assert "if-eqz p1, :cond_a52_sim_refresh_done" in text
    assert "if-nez v4, :cond_a52_sim_refresh_done" in text
    assert "->getSimSlotIndex()I" in text
    assert "if-gez v6, :cond_a52_sim_refresh_done" in text
    assert "a52sxqRefreshEnabledSimSlot(Lcom/android/internal/telephony/subscription/SubscriptionInfoInternal;)V" in text
    # .locals bumped so v6 is a type-clean fresh local
    assert "    .locals 7\n" in text
    assert "iget-object p0, p0" not in text
    assert "iget-object v0, p0, Lcom/android/internal/telephony/subscription/SubscriptionManagerService;->mSubscriptionManagerServiceCallbacks:Ljava/util/Set;" in text
    assert "new-instance v5, Lcom/android/internal/telephony/subscription/SubscriptionManagerService$$ExternalSyntheticLambda40;" in text
    assert "invoke-direct {v5, p2}, Lcom/android/internal/telephony/subscription/SubscriptionManagerService$$ExternalSyntheticLambda40;-><init>(I)V" in text
    assert "invoke-interface {v0, v5}, Ljava/util/Set;->forEach(Ljava/util/function/Consumer;)V" in text
    # helper method appended at the end of the class
    assert ".method private blacklist a52sxqRefreshEnabledSimSlot" in text
    helper = text[text.index(".method private blacklist a52sxqRefreshEnabledSimSlot"):]
    assert "->getIccId()Ljava/lang/String;" in helper
    assert "->getStrippedIccid(Ljava/lang/String;)Ljava/lang/String;" in helper
    assert "const/16 v5, 0xa" in helper  # SIM_STATE_LOADED (ordinal+1)
    assert "->updateSubscription(I)V" in helper
    # stripped ICCIDs compared case-insensitively, and updateSubscription
    # runs under the phone identity rather than the caller's
    assert "->equalsIgnoreCase(Ljava/lang/String;)Z" in helper
    assert "->clearCallingIdentity()J" in helper
    assert "->restoreCallingIdentity(J)V" in helper
    assert ".catchall {:try_start_a52 .. :try_end_a52} :catchall_a52" in helper
    assert ":catchall_a52" in helper

    # idempotent
    assert _patch_a52sxq_sim_reenable(str(tmp_path)) is False


def test_install_a52sxq_oplus_charger(tmp_path):
    from port.oplus import _install_a52sxq_oplus_charger

    system_ext = tmp_path / "system_ext"
    system_ext.mkdir()
    messages = []
    ctx = PatchContext(
        partition_dirs={"system_ext": str(system_ext)},
        image_files={},
        log=messages.append,
    )
    _install_a52sxq_oplus_charger(ctx)

    bin_target = (
        system_ext / "bin" / "hw" / "vendor.oplus.hardware.charger-V12-service"
    )
    assert bin_target.is_file()
    assert bin_target.stat().st_mode & 0o777 == 0o755
    assert bin_target.stat().st_size > 100000  # real ELF, not a placeholder

    rc = system_ext / "etc" / "init" / "a52sxq_oplus_charger.rc"
    rc_text = rc.read_text()
    assert "service a52sxq_oplus_charger" in rc_text
    assert "/system_ext/bin/hw/vendor.oplus.hardware.charger-V12-service" in rc_text
    assert "class hal" in rc_text
    assert "user system" in rc_text
    assert "group system" in rc_text
    assert "seclabel u:r:a52sxq_charger:s0" in rc_text
    assert rc.stat().st_mode & 0o777 == 0o644

    vintf = (
        system_ext / "etc" / "vintf" / "manifest" / "a52sxq_oplus_charger.xml"
    )
    vintf_text = vintf.read_text()
    assert '<manifest version="9.0" type="framework">' in vintf_text
    assert "vendor.oplus.hardware.charger" in vintf_text
    assert "ICharger/default" in vintf_text
    assert "<version>12</version>" in vintf_text

    fc = (system_ext / "etc" / "selinux" / "system_ext_file_contexts").read_text()
    assert r"vendor\.oplus\.hardware\.charger-V12-service" in fc
    assert "u:object_r:a52sxq_charger_exec:s0" in fc

    sc = (
        system_ext / "etc" / "selinux" / "system_ext_service_contexts"
    ).read_text()
    assert "vendor.oplus.hardware.charger.ICharger/default" in sc
    assert "u:object_r:a52sxq_charger_service:s0" in sc

    # idempotent: second run must not duplicate contexts entries
    _install_a52sxq_oplus_charger(ctx)
    fc2 = (system_ext / "etc" / "selinux" / "system_ext_file_contexts").read_text()
    assert fc2.count("a52sxq_charger_exec") == 1
    sc2 = (
        system_ext / "etc" / "selinux" / "system_ext_service_contexts"
    ).read_text()
    assert sc2.count("vendor.oplus.hardware.charger.ICharger/default") == 1
    assert any("oplus charger HAL" in m for m in messages)


def test_a52sxq_charger_cil_rules():
    from port.oplus import _A52SXQ_ENFORCING_CIL

    cil = _A52SXQ_ENFORCING_CIL
    assert "(type a52sxq_charger)" in cil
    assert "(type a52sxq_charger_exec)" in cil
    assert "(type a52sxq_charger_service)" in cil
    assert "(typeattributeset domain (a52sxq_charger))" in cil
    assert "(typeattributeset coredomain (a52sxq_charger))" in cil
    assert "(typeattributeset system_file_type (a52sxq_charger_exec))" in cil
    assert "(allow domain a52sxq_charger_service (service_manager (find)))" in cil
    assert "(allow coredomain a52sxq_charger (binder (call transfer)))" in cil
    assert "(typeattributeset service_manager_type (a52sxq_charger_service))" in cil
    # init domain transition
    assert "(allow init a52sxq_charger (process (transition" in cil
    assert "(allow a52sxq_charger a52sxq_charger_exec (file (execute read open getattr map entrypoint)))" in cil
    # servicemanager add/find
    assert "(allow a52sxq_charger a52sxq_charger_service (service_manager (add find)))" in cil
    # clients
    for client in (
        "system_server",
        "system_app",
        "platform_app",
        "priv_app",
        "hal_health_default",
    ):
        assert f"(allow {client} a52sxq_charger_service (service_manager (find)))" in cil
        assert f"(allow {client} a52sxq_charger (binder (call transfer)))" in cil
    # sysfs battery + netlink + property
    assert "(allow a52sxq_charger sysfs_batteryinfo (file (read write open getattr)))" in cil
    assert "netlink_kobject_uevent_socket" in cil
    assert "property_socket" in cil
    # live-observed 6.12 functional rules
    assert "(allow hal_power_default appdomain (process (setsched)))" in cil
    assert "(allow audioserver appdomain (process (getsched)))" in cil
    assert "(allow oiface vendor_sysfs_kgsl (file (read open getattr)))" in cil
    assert "(allow oiface vendor_sysfs_kgsl_gpuclk (file (read open getattr)))" in cil
    assert "(allow oiface a52sxq_touchpanel_proc (file (read write open getattr)))" in cil
    assert "(allow oiface sysfs_battery (dir (search read open getattr)))" in cil
    assert "(allow gatekeeperd a52sxq_cryptoeng_service (service_manager (find)))" in cil
    assert "(allow cameraserver vendor_display_prop (file (read open getattr map)))" in cil
    assert "(allow cameraserver vendor_perf_service (service_manager (find)))" in cil
    assert "(allow hal_camera_default system_prop (file (read open getattr map)))" in cil
    # binderfs_logs_transactions trips a hard platform neverallow and must stay out
    assert "binderfs_logs_transactions" not in cil


def test_a52sxq_init_rc_battery_sysfs_chowns():
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rc = open(
        os.path.join(repo_root, "device", "a52sxq", "init", "init.a52sxq.rc")
    ).read()
    post_fs = rc.split("on post-fs &&", 1)[1].split("on post-fs-data", 1)[0]
    post_fs_data = rc.split("on post-fs-data", 1)[1]
    for node in (
        "batt_full_capacity",
        "batt_slate_mode",
        "siop_level",
        "charge_otg_control",
    ):
        chown = f"chown system system /sys/class/power_supply/battery/{node}"
        chmod = f"chmod 0664 /sys/class/power_supply/battery/{node}"
        # must be set in on post-fs, before class hal starts the charger service
        assert chown in post_fs
        assert chmod in post_fs
        assert chown not in post_fs_data
        assert chmod not in post_fs_data
    # DT2W gesture writes on boot_completed
    assert "write /proc/touchpanel/double_tap_enable 3" in rc
    assert "write /proc/touchpanel/double_tap_enable_indep 2" in rc
    # 5.4-only BPF apex bind-mounts are gated on ro.kernel.version=5.4
    gate = "on post-fs-data && property:ro.product.vendor.device=a52sxq && property:ro.kernel.version=5.4"
    assert gate in rc
    # 6.12 walt tunables fire on both boot_completed and vendor.post_boot.parsed
    boot612 = "on property:sys.boot_completed=1 && property:ro.product.vendor.device=a52sxq && property:ro.kernel.version=6.12"
    postboot = "on property:vendor.post_boot.parsed=1 && property:ro.product.vendor.device=a52sxq && property:ro.kernel.version=6.12"
    assert boot612 in rc
    assert postboot in rc
    post_block = rc.split(postboot, 1)[1]
    for write in (
        "write /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor walt",
        'write /proc/sys/walt/sched_downmigrate "70 75"',
        'write /proc/sys/walt/sched_upmigrate "80 85"',
        "write /sys/kernel/mm/lru_gen/enabled y",
        "write /dev/cpuctl/top-app/cpu.uclamp.latency_sensitive 1",
        "write /dev/cpuctl/foreground/cpu.uclamp.latency_sensitive 1",
    ):
        assert write in post_block
    gated = rc.split(gate, 1)[1].split("\non ", 1)[0]
    for target in (
        "netbpfload_a52sxq /apex/com.android.tethering/bin/netbpfload",
        "libnetd_updatable_a52sxq.so /apex/com.android.tethering/lib64/libnetd_updatable.so",
        "libservice-connectivity_a52sxq.so /apex/com.android.tethering/lib64/libservice-connectivity.so",
    ):
        assert target in gated
        # and NOT in the ungated post-fs-data block that runs on every kernel
        ungated = rc.split(
            "on post-fs-data && property:ro.product.vendor.device=a52sxq\n", 1
        )[1]
        assert target not in ungated


def test_a52sxq_battery_service_not_stubbed():
    """OplusBatteryServiceFeature.ensureConnect()Z must stay stock so the
    battery service reaches the live ICharger HAL (battery health, charge
    limit). The defensive stubs broke every ICharger call."""
    repo = Path(__file__).resolve().parents[1]
    src = (repo / "port" / "oplus.py").read_text()
    edit_oplus = src[src.index("def edit_oplus(out_dir: str) -> bool:"):]
    edit_oplus = edit_oplus[: edit_oplus.index("return changed")]
    assert "_patch_oplus_battery_service" not in edit_oplus


def test_a52sxq_powerhint_612():
    repo = Path(__file__).resolve().parents[1]
    import json as _json

    d = _json.loads(
        (repo / "device" / "a52sxq" / "etc" / "powerhint_a52sxq_612.json").read_text()
    )
    names = {n["Name"] for n in d["Nodes"]}
    # no broken 5.4 cpu-*-bw devfreq nodes remain
    for n in d["Nodes"]:
        assert "soc:qcom,cpu-cpu-llcc-bw" not in n["Path"]
        assert "soc:qcom,cpu-llcc-ddr-bw" not in n["Path"]
    for required in (
        "DDRBoostFreq",
        "LLCCBoostFreq",
        "DDRBWHystTriggerCount",
        "DDRBWHistMemory",
        "DDRBWHystLength",
        "LLCCBWHystTriggerCount",
        "LLCCBWHistMemory",
        "LLCCBWHystLength",
    ):
        assert required in names
    # every action references a declared node
    refs = {a["Node"] for a in d["Actions"]}
    assert refs <= names
    boosts = {
        (a["PowerHint"], a["Node"]): a["Value"]
        for a in d["Actions"]
        if "BoostFreq" in a["Node"]
    }
    assert boosts[("INTERACTION", "DDRBoostFreq")] == "1353000"
    assert boosts[("INTERACTION", "LLCCBoostFreq")] == "600000"
    assert boosts[("LAUNCH", "DDRBoostFreq")] == "1708000"
    assert boosts[("LAUNCH", "LLCCBoostFreq")] == "806000"
    assert boosts[("CAMERA_LAUNCH", "DDRBoostFreq")] == "1708000"
    # 5.4 powerhint untouched as fallback
    d54 = _json.loads(
        (repo / "device" / "a52sxq" / "etc" / "powerhint_a52sxq.json").read_text()
    )
    assert any("cpu-cpu-llcc-bw" in n["Path"] for n in d54["Nodes"])

    # hal_power_default must be able to read the bind-mounted source:
    # without vendor_configs_file the power HAL crash-loops and the watchdog
    # kills system_server (6.12 bootloop).
    from port.image.contexts import EXTRA_FILE_CONTEXTS

    assert (
        r"/system/etc/a52sxq/powerhint_a52sxq_612\.json  u:object_r:vendor_configs_file:s0"
        in EXTRA_FILE_CONTEXTS
    )

    # CPU/GPU frequency & battery-drain fixes (6.12 hotfix)
    hints = {(a["PowerHint"], a["Node"]): a["Value"] for a in d["Actions"]}
    assert not any(h == "DISPLAY_UPDATE_IMMINENT" for h, _ in hints)
    assert ("INTERACTION", "GPUMinFreq") not in hints
    assert hints[("EXPENSIVE_RENDERING", "GPUMinFreq")] == "450000000"
    assert hints[("EXPENSIVE_RENDERING", "GPUMaxFreq")] == "550000000"


def test_a52sxq_init_rc_612_perf():
    repo = Path(__file__).resolve().parents[1]
    rc = (repo / "device" / "a52sxq" / "init" / "init.a52sxq.rc").read_text()
    gate = "property:ro.kernel.version=6.12"
    assert gate in rc
    assert "powerhint_a52sxq_612.json /vendor/etc/powerhint.json bind" in rc
    assert "write /sys/block/zram0/comp_algorithm lz4" in rc

    # the 5.4 bind must be gated on 5.4 and the 6.12 bind on 6.12: stacking
    # both on /vendor/etc/powerhint.json propagates back onto the 5.4 source
    # file via shared mount propagation.
    def _block(header):
        start = rc.index(header)
        rest = rc[start + len(header):]
        end = rest.index("\non ")
        return rest[:end]

    ungated = _block("on post-fs && property:ro.product.vendor.device=a52sxq\n")
    b54 = _block(
        "on post-fs && property:ro.product.vendor.device=a52sxq && property:ro.kernel.version=5.4\n"
    )
    b612 = _block(
        "on post-fs && property:ro.product.vendor.device=a52sxq && property:ro.kernel.version=6.12\n"
    )
    mount54 = "powerhint_a52sxq.json /vendor/etc/powerhint.json bind"
    mount612 = "powerhint_a52sxq_612.json /vendor/etc/powerhint.json bind"
    assert mount54 in b54
    assert mount54 not in ungated
    assert mount612 in b612
    boot = rc[rc.index("on property:sys.boot_completed=1 && property:ro.product.vendor.device=a52sxq && property:ro.kernel.version=6.12"):]
    for line in (
        "write /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor walt",
        "write /sys/devices/system/cpu/cpu4/cpufreq/scaling_governor walt",
        "write /sys/devices/system/cpu/cpu7/cpufreq/scaling_governor walt",
        'write /proc/sys/walt/sched_downmigrate "70 75"',
        'write /proc/sys/walt/sched_upmigrate "80 85"',
        "write /proc/sys/walt/input_boost/input_boost_ms 80",
        "write /sys/kernel/mm/lru_gen/enabled y",
        "write /dev/cpuctl/top-app/cpu.uclamp.latency_sensitive 1",
        "write /dev/cpuctl/foreground/cpu.uclamp.latency_sensitive 1",
    ):
        assert line in boot

    postboot = rc[rc.index("on property:vendor.post_boot.parsed=1 && property:ro.product.vendor.device=a52sxq && property:ro.kernel.version=6.12"):]
    for block in (boot, postboot):
        for line in (
            "write /proc/sys/walt/sched_boost 0",
            "write /proc/sys/walt/sched_conservative_pl 1",
            "write /sys/devices/system/cpu/cpufreq/policy0/scaling_min_freq 300000",
            "write /sys/devices/system/cpu/cpufreq/policy0/walt/rtg_boost_freq 691200",
            "write /sys/devices/system/cpu/cpufreq/policy4/walt/rtg_boost_freq 0",
        ):
            assert line in block


def test_a52sxq_wallet_quicklaunch_removed(tmp_path):
    from port.oplus import _remove_a52sxq_wallet_quicklaunch

    my_region = tmp_path / "my_region"
    ext = my_region / "etc" / "extension"
    ext.mkdir(parents=True)
    xml = ext / "default_wallet_configuration.xml"
    xml.write_text("<wallet/>")
    other = ext / "oplus_carrier_config.xml"
    other.write_text("<carrier/>")
    messages = []
    ctx = PatchContext(
        partition_dirs={"my_region": str(my_region)},
        image_files={},
        log=messages.append,
    )
    _remove_a52sxq_wallet_quicklaunch(ctx)
    assert not xml.exists()
    assert other.exists()  # unrelated extension xmls untouched
    # system.prop disables wallet support as well
    repo = Path(__file__).resolve().parents[1]
    props = (repo / "device" / "a52sxq" / "system.prop").read_text()
    assert "persist.sys.pkwallet.support=false" in props


def test_a52sxq_weather_wallpaper_fallback(tmp_path):
    import struct
    import lz4.frame
    from port.oplus import _patch_a52sxq_weather_wallpaper

    my_product = tmp_path / "my_product"
    coz_dir = (
        my_product
        / "decouping_wallpaper"
        / "common"
        / "wallpaper_group"
        / "coe2_coz_weather"
    )
    coz_dir.mkdir(parents=True)
    coz_path = coz_dir / "weather.coz2"

    lua_src = (
        b"function WeatherEntry:onStart(sys)\n"
        b"    for i = 1, #pending do\n"
        b"        local item = pending[i]\n"
        b"        self:_handleEvent(item.sys, item.event)\n"
        b"    end\n"
        b"end\n"
    )
    archive = (
        b"L4D1"
        + struct.pack("<I", 1)
        + struct.pack("<II", len(b"script/WeatherEntry.lua"), len(lua_src))
        + b"script/WeatherEntry.lua"
        + lua_src
    )
    coz_bytes = (
        b"COZ2\x01\x00\x00\x00"
        + struct.pack("<I", len(archive))
        + lz4.frame.compress(archive)
    )
    coz_path.write_bytes(coz_bytes)

    messages = []
    ctx = PatchContext(
        partition_dirs={"my_product": str(my_product)},
        image_files={},
        log=messages.append,
    )
    _patch_a52sxq_weather_wallpaper(ctx)
    assert any("Patched weather.coz2" in m for m in messages)

    raw_after = coz_path.read_bytes()
    assert raw_after[:8] == b"COZ2\x01\x00\x00\x00"
    dec_after = lz4.frame.decompress(raw_after[12:])
    assert b"onStart fallback layout 1080x2400" in dec_after
    assert b"weatherModule:layout(sysInfo)" in dec_after

    # Idempotent on second run
    messages.clear()
    _patch_a52sxq_weather_wallpaper(ctx)
    assert messages == []


def test_hyperos_carrier_config_handles_hidden_api_flags(tmp_path):
    from port import xiaomi

    pkg = tmp_path / "smali" / "android" / "telephony"
    pkg.mkdir(parents=True)
    # apktool keeps the hidden-API flag, and clinit already has an int put of 1.
    ccm = pkg / "CarrierConfigManager.smali"
    ccm.write_text(
        ".method static constructor blacklist <clinit>()V\n"
        "    const/4 v2, 0x1\n\n"
        "    invoke-virtual {v0, v1, v2}, Landroid/os/PersistableBundle;->putInt(Ljava/lang/String;I)V\n\n"
        "    return-void\n.end method\n"
    )

    assert xiaomi._edit_hyperos_carrier_config(str(tmp_path))
    text = ccm.read_text()
    for key in (
        "carrier_ussd_method_int",
        "imsvoice.voice_on_default_bearer_supported_bool",
        "imsvoice.dedicated_bearer_wait_timer_millis_int",
    ):
        assert text.index(f'"{key}"') < text.index("return-void")
    assert text.index("return-void") < text.index(".array-data") < text.index(".end method")
    assert not xiaomi._edit_hyperos_carrier_config(str(tmp_path))


def test_hyperos_qti_ims_ext_retry_removed_without_line_numbers(tmp_path):
    from port import xiaomi

    smali = tmp_path / "smali" / "org" / "codeaurora" / "ims" / "QtiImsExtConnector.smali"
    smali.parent.mkdir(parents=True)
    smali.write_text(
        "    if-nez v1, :cond_0\n\n"
        "    iget-object v1, p0, Lorg/codeaurora/ims/QtiImsExtConnector;->mConnectionRetryHandler:Landroid/os/Handler;\n\n"
        "    const-wide/16 v4, 0x1f4\n\n"
        "    invoke-virtual {v1, v3, v4, v5}, Landroid/os/Handler;->sendEmptyMessageDelayed(IJ)Z\n\n"
        "    :cond_0\n    return-void\n"
    )

    assert xiaomi._edit_hyperos_qti_ims_ext(str(tmp_path))
    text = smali.read_text()
    assert "sendEmptyMessageDelayed" not in text
    assert ":cond_0" in text


def test_hyperos_fod_cleanup_hooks_fingerprint_clients(tmp_path):
    from port import xiaomi

    client = tmp_path / "FingerprintEnrollClient.smali"
    client.write_text(
        ".method protected stopHalOperation()V\n    .locals 1\n\n    return-void\n.end method\n"
    )

    assert xiaomi._inject_hyperos_fod_cleanup(str(tmp_path))
    assert "forceCleanup()V" in client.read_text()
    assert not xiaomi._inject_hyperos_fod_cleanup(str(tmp_path))


def test_hyperos_a52sxq_device_features_enable_tee_face_unlock(tmp_path):
    from port import xiaomi

    features = tmp_path / "etc" / "device_features"
    features.mkdir(parents=True)
    (features / "fuxi.xml").write_text(
        '<features>\n<bool name="support_tee_face_unlock">false</bool>\n</features>\n'
    )

    class Ctx:
        partition_dirs = {"product": str(tmp_path)}

        def log(self, message):
            pass

    xiaomi._ensure_device_features_xml(Ctx())
    text = (features / "a52sxq.xml").read_text()
    assert '<bool name="support_tee_face_unlock">true</bool>' in text


def test_hyperos_udfps_spot_corners_are_shaded():
    from port import oplus, xiaomi

    helper = xiaomi._shade_spot_corners(oplus._A52SXQ_UDFPS_HELPER_SMALI)
    assert "->shadeSpotCorners(Landroid/graphics/Canvas;)V" in helper
    assert ".method private static shadeSpotCorners" in helper
    assert "shadeSpotCorners" not in oplus._A52SXQ_UDFPS_HELPER_SMALI


def test_hyperos_aux_camera_list_fits_a_property():
    import re

    path = "device/a52sxq/hyperos/system_ext/etc/init/a52sxq_camera.rc"
    with open(path) as f:
        value = re.search(r"setprop vendor\.camera\.aux\.packagelist (\S+)", f.read())[1]
    assert "org.lineageos.aperture" in value.split(",")
    assert len(value) <= 91


def test_installer_streams_the_larger_image(tmp_path):
    """HyperOS has the larger product image, so that one is gzipped and dd'd."""
    from port.cli import build_twrp_zip

    system, product = tmp_path / "system.img", tmp_path / "product.img"
    _write_fake_erofs(system, blocks=4)
    product.write_bytes(b"\x01" * 4096 * 700)
    out = tmp_path / "out.zip"
    build_twrp_zip(str(system), str(product), str(out), log=lambda _: None)
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        script = z.read("META-INF/com/google/android/update-binary").decode()
    assert "images/product.img.gz" in names and "images/system.img" in names
    assert 'gzip -dc | dd of="$PROD_DEV"' in script
    assert '[ "$SYS_SUM" = "$PRODUCT_SHA256" ]' in script
    assert script.index('unzip -p "$ZIPFILE" images/system.img') < script.index("| gzip -dc |")
    assert subprocess.run(["sh", "-n"], input=script, text=True).returncode == 0
