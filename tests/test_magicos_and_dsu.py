import os
import zipfile

from port import cli, debloat, huawei, xiaomi
from port.core import pipeline
from port.core.context import PatchContext
from port.core.vendors import VENDORS, detect_rom_type


def make_ctx(parts, tmp_path, rom_type="auto"):
    return PatchContext(
        partition_dirs={key: str(value) for key, value in parts.items()},
        image_files={key: "" for key in parts},
        log=lambda message: None,
        patches_dir=str(tmp_path / "patches"),
        rom_type=rom_type,
    )


def test_magicos_detection_and_vendor_registration(tmp_path):
    system = tmp_path / "system"
    system.mkdir()
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
    )
    product_h_prop = tmp_path / "product_h" / "etc" / "prop"
    product_h_prop.mkdir(parents=True)
    (product_h_prop / "local.prop").write_text(
        "ro.comp.hl.product_base_version=MagicOS 11.0.0.109\n"
        "ro.product.brand=HONOR\n"
    )
    ctx = make_ctx(
        {"system": system, "product": tmp_path / "product", "product_h": tmp_path / "product_h"},
        tmp_path,
    )

    detect_rom_type(ctx)

    assert ctx.rom_type == "magicos"
    assert VENDORS["magicos"] is huawei
    assert VENDORS["harmonyos"] is huawei
    assert VENDORS["emui"] is huawei


def test_xiaomi_framework_patch_runs_for_magicos(tmp_path, monkeypatch):
    system = tmp_path / "system"
    system.mkdir()
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
    )
    ctx = make_ctx({"system": system, "product": tmp_path / "product"}, tmp_path, "magicos")
    ctx.info.android_version = "17"
    calls = []
    monkeypatch.setattr(
        xiaomi,
        "_patch_zygote_system_ext_allowlist",
        lambda patch_ctx: calls.append(patch_ctx.rom_type),
    )

    xiaomi.patch_frameworks(ctx)

    assert calls == ["magicos"]


def test_huawei_patch_copies_themes_merges_and_formats_display_name(tmp_path):
    system_part = tmp_path / "system_part"
    system = system_part / "system"
    (system / "app").mkdir(parents=True)
    (system / "priv-app").mkdir(parents=True)
    (system / "magic" / "china").mkdir(parents=True)
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
        "ro.build.display.id=Honor donor build\n"
    )

    preas = tmp_path / "preas"
    (preas / "app" / "PreinstalledApp").mkdir(parents=True)
    (preas / "app" / "PreinstalledApp" / "PreinstalledApp.apk").write_text("apk")
    (preas / "priv-app" / "PreinstalledPriv").mkdir(parents=True)
    (preas / "priv-app" / "PreinstalledPriv" / "PreinstalledPriv.apk").write_text("apk")
    (preas / "apex").mkdir()
    (preas / "apex" / "com.google.android.gmssystem.prodvic.apex").write_text("gms apex")
    (preas / "oversea" / "overlay").mkdir(parents=True)
    (preas / "oversea" / "overlay" / "GmsConfigOverlayCommon.apk").write_text("new overlay")
    (preas / "oversea" / "overlay" / "GmsConfigOverlayGeotz.apk").write_text("geotz overlay")

    product_h = tmp_path / "product_h"
    base_prop = product_h / "etc" / "prop"
    base_prop.mkdir(parents=True)
    (base_prop / "local.prop").write_text(
        "ro.comp.hl.product_base_version=MagicOS 11.0.0.109\n"
        "ro.product.manufacturer=Honor\n"
        "ro.product.brand=HONOR\n"
        "ro.config.marketing_name=Honor Base\n"
        "media.settings.xml=/product/media/settings.xml\n"
        "magicos.base.prop=yes\n"
    )

    china = product_h / "region_comm" / "china"
    (china / "prop").mkdir(parents=True)
    (china / "prop" / "local.prop").write_text(
        "ro.config.marketing_name=Honor China\n"
        "media.settings.xml=/region/media/settings.xml\n"
        "magicos.region.prop=yes\n"
    )
    for subdir, filename in (
        ("themes", "china.hwt"),
        ("media", "ringtone.ogg"),
        ("screenlock", "lockscreen.bin"),
    ):
        (china / subdir).mkdir()
        (china / subdir / filename).write_text(filename)

    oversea = product_h / "region_comm" / "oversea"
    gallery = oversea / "app" / "Gallery2"
    gallery.mkdir(parents=True)
    (gallery / "Gallery2.apk").write_text("gallery apk")
    browser = oversea / "app" / "HonorBrowser"
    browser.mkdir(parents=True)
    (browser / "HonorBrowser.apk").write_text("browser apk")
    permissions = oversea / "permissions"
    permissions.mkdir()
    (permissions / "privapp-permissions-product.xml").write_text("<permissions/>")
    (permissions / "android.hardware.telephony.euicc.xml").write_text("<feature/>")

    oem_prop = product_h / "hn_oem" / "ana" / "prop"
    oem_prop.mkdir(parents=True)
    (oem_prop / "local.prop").write_text(
        "ro.config.marketing_name=Honor Device\n"
        "ro.product.name=ANA-AN00\n"
        "media.settings.xml=/oem/media/settings.xml\n"
        "magicos.oem.prop=yes\n"
    )

    product = tmp_path / "product"
    overlay_dir = product / "overlay"
    overlay_dir.mkdir(parents=True)
    (overlay_dir / "GmsConfigOverlayGSA.apk").write_text("existing overlay")
    (overlay_dir / "GmsConfigOverlayCommon.apk").write_text("existing common")
    ctx = make_ctx(
        {
            "system": system_part,
            "product": product,
            "preas": preas,
            "product_h": product_h,
        },
        tmp_path,
        rom_type="magicos",
    )

    huawei.patch(ctx)

    assert (system / "app" / "PreinstalledApp" / "PreinstalledApp.apk").is_file()
    assert (system / "priv-app" / "PreinstalledPriv" / "PreinstalledPriv.apk").is_file()
    assert (system / "magic" / "china" / "themes" / "china.hwt").is_file()
    assert (system / "magic" / "china" / "media" / "ringtone.ogg").is_file()
    assert (system / "magic" / "china" / "screenlock" / "lockscreen.bin").is_file()
    assert (china / "themes" / "china.hwt").is_file()
    assert (china / "media" / "ringtone.ogg").is_file()
    assert (china / "screenlock" / "lockscreen.bin").is_file()
    assert (system / "apex" / "com.google.android.gmssystem.prodvic.apex").read_text() == "gms apex"
    assert (product / "overlay" / "GmsConfigOverlayCommon.apk").read_text() == "existing common"
    assert (product / "overlay" / "GmsConfigOverlayGSA.apk").read_text() == "existing overlay"
    assert (product / "overlay" / "GmsConfigOverlayGeotz.apk").read_text() == "geotz overlay"
    assert (system / "priv-app" / "Gallery2" / "Gallery2.apk").read_text() == "gallery apk"
    assert not (oversea / "app" / "Gallery2").exists()
    assert not (system / "priv-app" / "HonorBrowser").exists()
    assert (oversea / "app" / "HonorBrowser" / "HonorBrowser.apk").is_file()
    assert (system / "etc" / "permissions" / "privapp-permissions-product.xml").read_text() == "<permissions/>"
    assert not (system / "etc" / "permissions" / "android.hardware.telephony.euicc.xml").exists()
    assert (oversea / "permissions" / "privapp-permissions-product.xml").is_file()

    build_prop_lines = (system / "build.prop").read_text().splitlines()
    assert "magicos.base.prop=yes" in build_prop_lines
    assert "magicos.region.prop=yes" in build_prop_lines
    assert "magicos.oem.prop=yes" in build_prop_lines
    assert not any(line.startswith("media.settings.xml=") for line in build_prop_lines)
    assert ctx.props["system"].get_value("ro.comp.hl.product_base_version") == (
        "MagicOS 11.0.0.109"
    )
    assert ctx.info.device_manufacturer == "Honor"
    assert ctx.info.device_brand == "HONOR"
    assert ctx.info.device_model == "Honor Device"
    assert ctx.info.device_codename == "ANA-AN00"
    assert huawei.get_display_name(ctx) == "MagicOS [11.0.0.109]"


def test_magicos_debloat_paths_and_keep(tmp_path):
    stage_system = tmp_path / "stage_system"
    stage_product = tmp_path / "stage_product"
    voice_engine = (
        stage_system / "product_h" / "region_comm" / "china" / "app" / "VoiceEngine"
    )
    magic_voice = stage_system / "system" / "priv-app" / "MagicVoice"
    voice_engine.mkdir(parents=True)
    magic_voice.mkdir(parents=True)
    (voice_engine / "app.apk").write_text("apk")
    (magic_voice / "app.apk").write_text("apk")

    default_file = debloat.default_debloat_file("magicos")
    assert default_file.endswith(os.path.join("configs", "debloat_magicos.txt"))
    entries = debloat.load_debloat_file(default_file)
    assert "product_h/region_comm/china/app/VoiceEngine" in entries
    assert "system/priv-app/MagicVoice" in entries

    debloat.apply_debloat(
        str(stage_system),
        str(stage_product),
        "magicos",
        log=lambda message: None,
    )
    assert not voice_engine.exists()
    assert not magic_voice.exists()

    voice_engine.mkdir(parents=True)
    magic_voice.mkdir(parents=True)
    debloat.apply_debloat(
        str(stage_system),
        str(stage_product),
        "magicos",
        keep=("MagicVoice",),
        log=lambda message: None,
    )

    assert not voice_engine.exists()
    assert magic_voice.exists()


def test_build_dsu_zip_and_magicos_dsu_name(tmp_path):
    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    system_img.write_bytes(b"system-image" * 100)
    product_img.write_bytes(b"product-image" * 100)
    output_zip = tmp_path / "out" / "magicos-dsu.zip"

    result = cli.build_dsu_zip(
        str(system_img), str(product_img), str(output_zip), log=lambda message: None
    )

    assert result == str(output_zip)
    with zipfile.ZipFile(output_zip) as archive:
        assert archive.namelist() == ["system.img", "product.img"]
        assert archive.read("system.img") == b"system-image" * 100
        assert archive.read("product.img") == b"product-image" * 100
        assert not any(name.startswith("META-INF/") for name in archive.namelist())
        assert "vendor.img" not in archive.namelist()

    assert cli._default_output_zip(
        "ignored",
        "20261215",
        rom_type="magicos",
        magicos_version="MagicOS 11.0.0.109",
        dsu=True,
    ) == os.path.join("out", "MagicOS-11.0.0.109-a52sxq-DSU-20261215.zip")
    assert cli._default_output_zip(
        "System 11.0.0(17V0)",
        "20261215",
        rom_type="magicos",
        magicos_version="VKJ-LGRP2-OVS 11.0.0.121",
    ) == os.path.join("out", "MagicOS-11.0.0.121-VKJ-a52sxq-20261215.zip")
    assert cli._default_output_zip(
        "System 11.0.0(13LT)",
        "20261215",
        rom_type="magicos",
        magicos_version="LDY-LGRP1-CHN 11.0.0.109(SP7)",
    ) == os.path.join("out", "MagicOS-11.0.0.109-LDY-a52sxq-20261215.zip")
    assert cli._default_output_zip(
        "System 11.0.0(17V0)",
        "20261215",
        rom_type="magicos",
        magicos_version="MagicOS 11.0.0.121",
        donor_model="magic 64",
    ) == os.path.join("out", "MagicOS-11.0.0.121-magic-64-a52sxq-20261215.zip")
    header, donor = cli._installer_header(
        "Honor donor build",
        rom_type="magicos",
        magicos_version="MagicOS 11.0.0.109",
    )
    assert "MagicOS 11.0.0.109" in header
    assert "Honor MagicOS" in donor


def test_apply_magicos_a52sxq_patches_installs_bt_fix(tmp_path):
    system_part = tmp_path / "system_part"
    system = system_part / "system"
    system_ext = system / "system_ext"
    selinux_dir = system_ext / "etc" / "selinux"
    selinux_dir.mkdir(parents=True)
    (selinux_dir / "system_ext_file_contexts").write_text(
        "/system_ext/bin/example u:object_r:system_file:s0\n"
    )
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
    )
    ctx = make_ctx(
        {
            "system": system_part,
            "system_ext": system_ext,
            "product": tmp_path / "product",
        },
        tmp_path,
        rom_type="magicos",
    )

    huawei.apply_magicos_a52sxq_patches(ctx, permissive=True)

    contexts = (selinux_dir / "system_ext_file_contexts").read_text()
    assert "/(system_ext|system/system_ext)/bin/example" in contexts
    rc = system_ext / "etc" / "init" / "init.a52sxq_bt.rc"
    script = system_ext / "bin" / "a52sxq-bt-apex-fix.sh"
    assert rc.is_file()
    assert script.is_file()
    assert "u:r:su:s0" in rc.read_text()
    assert "u:r:a52sxq_init:s0" not in rc.read_text()
    assert (rc.stat().st_mode & 0o777) == 0o644
    assert (script.stat().st_mode & 0o777) == 0o755


def test_strip_colliding_property_contexts(tmp_path):
    system_part = tmp_path / "system_part"
    plat_dir = system_part / "system" / "etc" / "selinux"
    system_ext_dir = system_part / "system" / "system_ext" / "etc" / "selinux"
    product_dir = tmp_path / "product" / "etc" / "selinux"
    for directory in (plat_dir, system_ext_dir, product_dir):
        directory.mkdir(parents=True)
    (system_part / "system" / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
    )
    (plat_dir / "plat_property_contexts").write_text(
        "# persist.vendor.bluetooth. comment stays\n"
        "persist.vendor.bluetooth. u:object_r:vendor_bt_prop:s0\n"
        "vendor.audio. u:object_r:vendor_audio_prop:s0\n"
        "sys.usb.config u:object_r:system_prop:s0\n"
        "custom.duplicate. u:object_r:system_prop:s0\n"
    )
    (system_ext_dir / "system_ext_property_contexts").write_text(
        "persist.vendor.bluetooth. u:object_r:vendor_bt_prop:s0\n"
        "custom.duplicate. u:object_r:system_ext_prop:s0\n"
        "persist.sys.test. u:object_r:system_ext_prop:s0\n"
    )
    (product_dir / "product_property_contexts").write_text(
        "vendor.audio. u:object_r:vendor_audio_prop:s0\n"
        "persist.vendor.bluetooth. u:object_r:vendor_bt_prop:s0\n"
        "ro.product.test. u:object_r:product_prop:s0\n"
    )
    ctx = make_ctx(
        {
            "system": system_part,
            "system_ext": system_part / "system" / "system_ext",
            "product": tmp_path / "product",
        },
        tmp_path,
        rom_type="magicos",
    )

    stripped = huawei._strip_colliding_property_contexts(ctx)

    assert stripped == 6
    plat = (plat_dir / "plat_property_contexts").read_text()
    system_ext = (system_ext_dir / "system_ext_property_contexts").read_text()
    product = (product_dir / "product_property_contexts").read_text()
    assert "# persist.vendor.bluetooth. comment stays" in plat
    assert "persist.vendor.bluetooth. u:" not in plat
    assert "vendor.audio. u:" not in plat
    assert "sys.usb.config u:object_r:system_prop:s0" in plat
    assert "custom.duplicate. u:object_r:system_prop:s0" in plat
    assert "persist.vendor.bluetooth." not in system_ext
    assert "custom.duplicate." not in system_ext
    assert "persist.sys.test." in system_ext
    assert "vendor.audio." not in product
    assert "persist.vendor.bluetooth." not in product
    assert "ro.product.test." in product


def test_disable_tango_removes_binfmt_rc_and_disables_props(tmp_path):
    system = tmp_path / "system"
    system_init = system / "etc" / "init"
    system_ext = tmp_path / "system_ext"
    system_ext_init = system_ext / "etc" / "init"
    system_init.mkdir(parents=True)
    system_ext_init.mkdir(parents=True)
    (system_init / "tango-binfmt.rc").write_text("exec tango\n")
    (system_ext_init / "tango-binfmt.rc").write_text("exec tango\n")
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "tango.enabled=1\n"
    )
    (system_ext / "etc" / "build.prop").write_text(
        "ro.system_ext.build.version.sdk=37\n"
        "tango.enabled=1\n"
    )
    ctx = make_ctx(
        {"system": system, "system_ext": system_ext, "product": tmp_path / "product"},
        tmp_path,
        rom_type="magicos",
    )

    huawei._disable_tango(ctx)

    assert not (system_init / "tango-binfmt.rc").exists()
    assert not (system_ext_init / "tango-binfmt.rc").exists()
    assert "tango.enabled=0" in (system / "build.prop").read_text()
    assert "tango.enabled=1" not in (system / "build.prop").read_text()
    assert "tango.enabled=0" in (system_ext / "etc" / "build.prop").read_text()
    assert "tango.enabled=1" not in (system_ext / "etc" / "build.prop").read_text()


def test_install_cppreopt_noop_writes_completion_trigger(tmp_path):
    system = tmp_path / "system"
    system.mkdir()
    system_ext = tmp_path / "system_ext"
    ctx = make_ctx(
        {"system": system, "system_ext": system_ext, "product": tmp_path / "product"},
        tmp_path,
        rom_type="magicos",
    )

    huawei._install_cppreopt_noop(ctx)

    rc = system_ext / "etc" / "init" / "init.a52sxq_magicos.rc"
    assert rc.read_text() == (
        "on property:sys.cppreopt=requested\n"
        "    setprop sys.cppreopt finished\n"
        "\n"
        "on property:gsm.sim.operator.numeric=*\n"
        "    exec - root root -- /system/system_ext/bin/a52sxq-magicos-opkey.sh\n"
        "\n"
        "on property:sys.boot_completed=1\n"
        "    exec - root root -- /system/system_ext/bin/a52sxq-magicos-opkey.sh\n"
        "    exec - root root -- /system/bin/settings put global assisted_gps_enabled 1\n"
        "    exec - root root -- /system/bin/service call SurfaceFlinger 1035 i32 0\n"
        "    exec - root root -- /system/bin/settings put system peak_refresh_rate 120.0\n"
        "    exec - root root -- /system/bin/settings put system min_refresh_rate 120.0\n"
        "    exec - root root -- /system/bin/settings put system animationBlurrySwitch 1\n"
    )
    assert (rc.stat().st_mode & 0o777) == 0o644


def test_replace_hwfactory_getservice_smali_uses_null_constants():
    text = (
        "    invoke-static {v0}, "
        "Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;"
        "->getService(Z)Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;\n"
        "    move-result-object v3\n"
        "    invoke-static {}, "
        "Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;"
        "->getService()Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;\n"
        "    move-result-object p1\n"
        "    invoke-static {v0}, "
        "Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;"
        "->getService(Z)Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;\n"
        "    move-result-object v17\n"
    )

    rewritten, count = huawei._replace_hwfactory_getservice_smali(text)

    assert count == 3
    assert "    const/4 v3, 0x0\n" in rewritten
    assert "    const/16 p1, 0x0\n" in rewritten
    assert "    const/16 v17, 0x0\n" in rewritten
    assert "IHwFactoryInterface;->getService" not in rewritten


def test_replace_hwfactory_getservice_smali_allows_blank_lines():
    text = (
        "    invoke-static {v0}, "
        "Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;"
        "->getService(Z)Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;\n"
        "\n"
        "    move-result-object v3\n"
    )

    rewritten, count = huawei._replace_hwfactory_getservice_smali(text)

    assert count == 1
    assert rewritten == "    const/4 v3, 0x0\n"


def test_replace_devicelock_financed_smali_returns_false():
    text = (
        ".method public declared-synchronized isFiancedDevicedEnable()Z\n"
        "    .locals 2\n"
        "\n"
        "    invoke-static {}, Lvendor/qti/IMink;->getService()Lvendor/qti/IMink;\n"
        "\n"
        "    move-result-object v0\n"
        "    return v0\n"
        ".end method\n"
    )

    rewritten, count = huawei._replace_devicelock_financed_smali(text)

    assert count == 1
    assert ".method public isFiancedDevicedEnable()Z" in rewritten
    assert "const/4 v0, 0x0" in rewritten
    assert "return v0" in rewritten
    assert "IMink" not in rewritten


def test_patch_services_magic_rewrites_preload_managers_and_removes_oat(
    tmp_path, monkeypatch
):
    system = tmp_path / "system"
    framework = system / "framework"
    oat = framework / "oat" / "arm64"
    oat.mkdir(parents=True)
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
    )
    jar = framework / "services-magic.jar"
    jar.write_text("original jar")
    for name in ("services-magic.art", "services-magic.odex", "services-magic.vdex"):
        (oat / name).write_text("stale")
    (framework / "services-magic.jar.fsv_meta").write_text("stale")

    decoded = tmp_path / "decoded"
    preload_dir = decoded / "smali" / "com" / "android" / "server"
    preload_dir.mkdir(parents=True)
    descriptor = (
        "Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;"
    )
    actual = preload_dir / "ActualPreloadAppManager.smali"
    actual.write_text(
        ".class public Lcom/android/server/ActualPreloadAppManager;\n"
        "    invoke-static {v0}, " + descriptor +
        "->getService(Z)" + descriptor + "\n"
        "    move-result-object v2\n"
    )
    filtered = preload_dir / "FilteredPreloadAppManager.smali"
    filtered.write_text(
        ".class public Lcom/android/server/FilteredPreloadAppManager;\n"
        "    invoke-static {}, " + descriptor +
        "->getService()" + descriptor + "\n"
        "    move-result-object p1\n"
    )
    devicelock = preload_dir / "HnAccessDeviceLockUtils.smali"
    devicelock.write_text(
        ".class public Lcom/android/server/HnAccessDeviceLockUtils;\n"
        ".method public isFiancedDevicedEnable()Z\n"
        "    .locals 2\n"
        "    invoke-static {}, Lvendor/qti/IMink;->getService()Lvendor/qti/IMink;\n"
        "    return v0\n"
        ".end method\n"
    )

    def fake_edit_framework(path, edit, *, no_debug_info=False):
        assert path == str(jar)
        assert no_debug_info
        changed = edit(str(decoded))
        if changed:
            jar.write_text("patched jar")
        return changed

    monkeypatch.setattr(huawei, "edit_framework", fake_edit_framework)
    ctx = make_ctx(
        {"system": system, "product": tmp_path / "product"},
        tmp_path,
        rom_type="magicos",
    )

    assert huawei._patch_services_magic(ctx)
    assert "const/4 v2, 0x0" in actual.read_text()
    assert "const/16 p1, 0x0" in filtered.read_text()
    assert "const/4 v0, 0x0" in devicelock.read_text()
    assert "IMink" not in devicelock.read_text()
    assert jar.read_text() == "patched jar"
    assert not (oat / "services-magic.art").exists()
    assert not (oat / "services-magic.odex").exists()
    assert not (oat / "services-magic.vdex").exists()
    assert not (framework / "services-magic.jar.fsv_meta").exists()


def test_patch_libsensorservice_rewrites_assert_calls_to_epilogue(
    tmp_path, monkeypatch
):
    library = tmp_path / "libsensorservice.so"
    data = bytearray(512)
    library.write_bytes(data)
    instructions = [
        (0x1000, "stp", "x29, x30, [sp, #-0x40]!", None, None),
        (0x1004, "bl", "0x2000 <__assert2@plt>", 0x2000, "__assert2@plt"),
        (0x1008, "b", "0x1020 <convert+0x20>", 0x1020, "convert+0x20"),
        (0x1020, "ldr", "x8, [x20, #0x28]", None, None),
        (0x1024, "cmp", "x8, x9", None, None),
        (0x1028, "b.ne", "0x1038 <fail>", 0x1038, "fail"),
        (0x102C, "ret", "", None, None),
    ]
    monkeypatch.setattr(
        huawei,
        "_elf64_symbol_info",
        lambda data, symbol: (0x1000, 0x40, 0x100),
    )
    monkeypatch.setattr(
        huawei,
        "_objdump_instructions",
        lambda path, start, end: instructions,
    )
    monkeypatch.setattr(
        huawei,
        "_elf64_assert2_plt_addresses",
        lambda data: {0x2000},
    )

    assert huawei._patch_convert_to_sensor_event(str(library)) == 1
    patched = library.read_bytes()
    assert patched[0x104:0x108] == (0x14000007).to_bytes(4, "little")


def test_patch_libsensorservice_missing_file_warns_and_returns_false(tmp_path):
    system = tmp_path / "system"
    system.mkdir()
    messages = []
    ctx = make_ctx(
        {"system": system, "product": tmp_path / "product"},
        tmp_path,
        rom_type="magicos",
    )
    ctx.log = messages.append

    assert not huawei._patch_libsensorservice(ctx)
    assert any("libsensorservice.so" in message for message in messages)


def test_patch_reconcile_package_utils_smali_replaces_guard_with_goto():
    text = (
        "    const/16 v3, 0x1d\n"
        "\n"
        "    if-le v2, v3, :cond_9\n"
        "\n"
        "    new-instance v0, Ljava/lang/IllegalStateException;\n"
        "    const-string v1, \"Signature mismatch on system package \"\n"
        ":cond_9\n"
        "    return-void\n"
    )

    rewritten, count = huawei._patch_reconcile_package_utils_smali(text)

    assert count == 1
    assert "    goto :cond_9\n" in rewritten
    assert "if-le v2, v3, :cond_9" not in rewritten
    assert '"Signature mismatch on system package "' in rewritten


def test_patch_services_reconcile_fallback_removes_stale_oat(
    tmp_path, monkeypatch
):
    system = tmp_path / "system"
    framework = system / "framework"
    oat = framework / "oat" / "arm64"
    oat.mkdir(parents=True)
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
    )
    jar = framework / "services.jar"
    jar.write_text("original services")
    for name in ("services.art", "services.odex", "services.vdex"):
        (oat / name).write_text("stale")
    (framework / "services.jar.fsv_meta").write_text("stale")

    decoded = tmp_path / "decoded_services"
    reconcile = (
        decoded / "smali" / "com" / "android" / "server" / "pm"
    )
    reconcile.mkdir(parents=True)
    smali = reconcile / "ReconcilePackageUtils.smali"
    smali.write_text(
        "    const/16 v3, 0x1d\n"
        "    if-le v2, v3, :cond_9\n"
        "    const-string v1, \"Signature mismatch on system package \"\n"
        ":cond_9\n"
    )
    input_dir = decoded / "smali_classes2" / "com" / "android" / "server" / "input"
    input_dir.mkdir(parents=True)
    input_smali = input_dir / "InputManagerService.smali"
    input_smali.write_text(
        ".method private isCallingFromSystemOrSignMatched()Z\n"
        "    .locals 4\n"
        "    const/4 p0, 0x0\n"
        "    return p0\n"
        ".end method\n"
    )

    def fake_edit_framework(path, edit, *, no_debug_info=False):
        assert path == str(jar)
        assert no_debug_info
        changed = edit(str(decoded))
        if changed:
            jar.write_text("patched services")
        return changed

    monkeypatch.setattr(huawei, "edit_framework", fake_edit_framework)
    ctx = make_ctx(
        {"system": system, "product": tmp_path / "product"},
        tmp_path,
        rom_type="magicos",
    )

    assert huawei._patch_services_reconcile_fallback(ctx)
    assert "    goto :cond_9\n" in smali.read_text()
    input_text = input_smali.read_text()
    assert "const/4 v0, 0x1" in input_text
    assert "const/4 p0, 0x0" not in input_text
    assert jar.read_text() == "patched services"
    assert not (oat / "services.art").exists()
    assert not (oat / "services.odex").exists()
    assert not (oat / "services.vdex").exists()
    assert not (framework / "services.jar.fsv_meta").exists()


def test_add_64bit_props_replaces_only_exact_cpu_and_zygote_keys(tmp_path):
    system = tmp_path / "system"
    system.mkdir()
    build_prop = system / "build.prop"
    build_prop.write_text(
        "ro.zygote=zygote64_32\n"
        "ro.product.cpu.abilist=arm64-v8a,armeabi-v7a,armeabi\n"
        "ro.product.cpu.abilist32=armeabi-v7a,armeabi\n"
        "ro.product.cpu.abilist64=arm64-v8a\n"
        "ro.system.product.cpu.abilist=arm64-v8a,armeabi-v7a\n"
        "ro.system.product.cpu.abilist32=armeabi-v7a\n"
        "dalvik.vm.dex2oat64.enabled=false\n"
        "persist.sys.usb.config=adb\n"
    )
    ctx = make_ctx(
        {"system": system, "product": tmp_path / "product"},
        tmp_path,
        rom_type="magicos",
    )

    pipeline.add_64bit_props(ctx)

    text = build_prop.read_text()
    assert "ro.zygote=zygote64\n" in text
    assert "ro.product.cpu.abilist32=\n" in text
    assert "ro.zygote=zygote64_32" not in text
    assert "ro.product.cpu.abilist32=armeabi-v7a" not in text
    assert "dalvik.vm.dex2oat64.enabled=false" not in text
    assert "dalvik.vm.dex2oat64.enabled=true" in text
    assert "ro.system.product.cpu.abilist=arm64-v8a,armeabi-v7a" in text
    assert "ro.system.product.cpu.abilist32=armeabi-v7a" in text
    assert text.count("ro.zygote=") == 1
    assert text.count("ro.product.cpu.abilist32=") == 1

    product_prop = tmp_path / "product" / "etc" / "build.prop"
    product_text = product_prop.read_text()
    assert "dalvik.vm.dex2oat64.enabled=true" in product_text
    assert "ro.zygote=zygote64" in product_text
    assert "ro.product.cpu.abilist=arm64-v8a" in product_text
    assert "ro.product.cpu.abilist32=\n" in product_text
    assert "ro.product.cpu.abilist64=arm64-v8a" in product_text

    rc = tmp_path / "product" / "etc" / "init" / "init.a52sxq_64bit.rc"
    assert rc.read_text() == (
        "service boringssl_self_test32_vendor /system/bin/true\n"
        "    override\n"
        "    oneshot\n"
        "    user root\n"
    )
    assert (rc.stat().st_mode & 0o777) == 0o644


def test_install_arm32_vendor_hal_copies_runtime_linker_and_llndk(tmp_path, monkeypatch):
    helper_system = tmp_path / "helper" / "system"
    (helper_system / "apex").mkdir(parents=True)
    (helper_system / "bin").mkdir()
    (helper_system / "lib").mkdir()
    (helper_system / "lib64").mkdir()
    (helper_system / "lib64/libion.so").write_bytes(b"vndk34")
    (helper_system / "apex" / "com.android.runtime.apex").write_bytes(b"apex")
    (helper_system / "apex" / "com.android.vndk.v34.apex").write_bytes(b"vndk")
    (helper_system / "bin" / "linker").write_bytes(b"linker")
    for name in ("liblog.so", *huawei._CODEC2_ARM32_LIBS):
        (helper_system / "lib" / name).write_bytes(b"log")
    monkeypatch.setattr(
        huawei, "ARM32_VENDOR_HAL_DIR", str(tmp_path / "helper")
    )

    system = tmp_path / "system"
    (system / "apex").mkdir(parents=True)
    (system / "build.prop").write_text("ro.system.build.version.sdk=37\n")
    (system / "apex" / "com.android.runtime.apex").write_bytes(b"old")
    ctx = make_ctx(
        {"system": system, "product": tmp_path / "product"},
        tmp_path,
        rom_type="magicos",
    )
    ctx.is_64bit_only = True

    assert huawei._install_arm32_vendor_hal(ctx)
    assert (system / "lib64/libion.so").read_bytes() == b"vndk34"
    assert (system / "lib/libui.so").is_file()
    assert (system / "apex" / "com.android.runtime.apex").read_bytes() == b"apex"
    assert (system / "apex" / "com.android.vndk.v34.apex").read_bytes() == b"vndk"
    assert (system / "bin" / "linker").read_bytes() == b"linker"
    for name in ("liblog.so", *huawei._CODEC2_ARM32_LIBS):
        assert (system / "lib" / name).read_bytes() == b"log"


def test_detect_64bit_only_systems(tmp_path):
    system64 = tmp_path / "system64"
    system64.mkdir()
    (system64 / "build.prop").write_text("ro.system.build.version.sdk=37\n")
    ctx64 = make_ctx(
        {"system": system64, "product": tmp_path / "product64"},
        tmp_path,
        rom_type="magicos",
    )

    pipeline.detect_64bit_only(ctx64)

    assert ctx64.is_64bit_only is True

    system3264 = tmp_path / "system3264"
    (system3264 / "lib").mkdir(parents=True)
    (system3264 / "build.prop").write_text("ro.system.build.version.sdk=37\n")
    (system3264 / "lib" / "libandroid.so").write_bytes(b"elf")
    ctx3264 = make_ctx(
        {"system": system3264, "product": tmp_path / "product3264"},
        tmp_path,
        rom_type="magicos",
    )

    pipeline.detect_64bit_only(ctx3264)

    assert ctx3264.is_64bit_only is False


def test_patch_hn_wifi_enhance_patches_null_rssi_and_removes_oat(
    tmp_path, monkeypatch
):
    system = tmp_path / "system"
    framework = system / "framework"
    oat = framework / "oat" / "arm64"
    oat.mkdir(parents=True)
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
    )
    jar = framework / "hnWifiEnhance.jar"
    jar.write_text("original jar")
    for name in ("hnWifiEnhance.art", "hnWifiEnhance.odex", "hnWifiEnhance.vdex"):
        (oat / name).write_text("stale")

    decoded = tmp_path / "decoded_hnwifi"
    smali_dir = decoded / "smali" / "com" / "hihonor" / "server" / "wifienhance"
    smali_dir.mkdir(parents=True)
    smali = smali_dir / "WifiSignalSmooth.smali"
    smali.write_text(
        ".method public getEnhanceRssi()I\n"
        "    const/16 v0, -0x7f\n"
        "    invoke-virtual {v0}, Landroid/net/wifi/WifiInfo;->getRssi()I\n"
        "    move-result v1\n"
        "    return v1\n"
        "    :cond_0\n"
        "    iget v1, p0, Lcom/hihonor/server/wifienhance/WifiSignalSmooth;->mLastAvgSig:I\n"
        "\n"
        "    return v1\n"
        ".end method\n"
    )
    service_smali = smali_dir / "WifiEnhanceServiceImpl.smali"
    service_smali.write_text(
        ".method public getEnhanceRssi()I\n"
        "    .locals 3\n"
        "    invoke-direct {p0}, Lcom/hihonor/server/wifienhance/WifiEnhanceServiceImpl;->checkSignMatchOrIsSystemApp()Z\n"
        "    move-result v0\n"
        "    const/16 v1, -0x7f\n"
        "    if-nez v0, :cond_0\n"
        "    return v1\n"
        "    :cond_0\n"
        "    return v1\n"
        ".end method\n"
    )

    def fake_edit_framework(path, edit, *, no_debug_info=False):
        assert path == str(jar)
        assert no_debug_info
        changed = edit(str(decoded))
        if changed:
            jar.write_text("patched jar")
        return changed

    monkeypatch.setattr(huawei, "edit_framework", fake_edit_framework)
    ctx = make_ctx(
        {"system": system, "product": tmp_path / "product"},
        tmp_path,
        rom_type="magicos",
    )

    assert huawei._patch_hn_wifi_enhance(ctx)
    text = smali.read_text()
    assert "    const/16 v1, -0x7e\n\n    return v1\n" in text
    assert "invoke-virtual {v0}, Landroid/net/wifi/WifiInfo;->getRssi()I" in text
    service_text = service_smali.read_text()
    assert "const/16 v1, -0x7e" in service_text
    assert "if-nez v0, :cond_0" in service_text
    assert jar.read_text() == "patched jar"
    assert not (oat / "hnWifiEnhance.art").exists()
    assert not (oat / "hnWifiEnhance.odex").exists()
    assert not (oat / "hnWifiEnhance.vdex").exists()


def test_install_magicos_apns_and_opkey_merges_carrier_xmls(tmp_path):
    stage_system = tmp_path / "stage_system"
    system = stage_system / "system"
    system.mkdir(parents=True)
    (system / "build.prop").write_text("ro.system.build.version.sdk=37\n")
    system_ext = stage_system / "system" / "system_ext"
    product = tmp_path / "product"
    product.mkdir()

    def write_carrier(name, apns):
        directory = stage_system / "cust" / "global" / "carrier" / name / "xml"
        directory.mkdir(parents=True)
        (directory / "apns-conf.xml").write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n<apns version="8">\n'
            + apns
            + "\n</apns>\n"
        )

    write_carrier(
        "45204",
        '  <apn carrier="Viettel GPRS" mcc="452" mnc="04" apn="v-internet" type="default,supl"/>',
    )
    write_carrier(
        "45209F01",
        '  <apn carrier="reddi" mcc="452" mnc="09" apn="m9-reddi" type="default,supl,ia"/>',
    )
    write_carrier(
        "45209F02",
        '  <apn carrier="reddi" mcc="452" mnc="09" apn="m9-reddi" type="default,supl,ia"/>\n'
        '  <apn carrier="variant" mcc="452" mnc="09" apn="variant" type="default" opKey="45209F02"/>',
    )

    ctx = make_ctx(
        {
            "system": stage_system,
            "system_ext": system_ext,
            "product": product,
        },
        tmp_path,
        rom_type="magicos",
    )

    assert huawei._install_magicos_apns_and_opkey(ctx)

    import xml.etree.ElementTree as ET

    assert (system / "etc" / "apns-conf.xml").read_bytes() == (
        product / "etc" / "apns-conf.xml"
    ).read_bytes()
    merged = ET.parse(product / "etc" / "apns-conf.xml")
    assert merged.getroot().attrib["version"] == "8"
    rows = merged.getroot().findall("apn")
    keys = {
        (
            row.attrib.get("mcc"),
            row.attrib.get("mnc"),
            row.attrib.get("apn"),
            row.attrib.get("type"),
            row.attrib.get("opKey"),
        )
        for row in rows
    }
    assert ("452", "04", "v-internet", "default,supl", "45204") in keys
    assert ("452", "09", "m9-reddi", "default,supl,ia", "45209") in keys
    assert ("452", "09", "variant", "default", "45209") in keys
    assert ("452", "09", "variant", "default", "45209F02") in keys
    assert len(rows) == len(keys)

    script = system_ext / "bin" / "a52sxq-magicos-opkey.sh"
    assert script.read_text() == huawei._MAGICOS_OPKEY_SCRIPT
    assert (script.stat().st_mode & 0o777) == 0o755


def test_install_phonesky_skips_magicos_but_installs_other_roms(tmp_path, monkeypatch):
    stock = tmp_path / "stock"
    gms = stock / "gms"
    gms.mkdir(parents=True)
    (gms / "Phonesky.apk").write_bytes(b"phonesky")
    monkeypatch.setattr(cli, "STOCK_DIR", str(stock))
    stage_system = tmp_path / "stage_system"
    stage_product = tmp_path / "stage_product"
    stage_system.mkdir()
    stage_product.mkdir()

    assert not cli._install_phonesky(
        str(stage_system), str(stage_product), "magicos", log=lambda message: None
    )
    assert not (stage_product / "priv-app" / "Phonesky" / "Phonesky.apk").exists()

    assert cli._install_phonesky(
        str(stage_system), str(stage_product), "hyperos", log=lambda message: None
    )
    assert (stage_product / "priv-app" / "Phonesky" / "Phonesky.apk").read_bytes() == b"phonesky"


def test_zipalign_apk_aligns_stored_resources_to_four_bytes(tmp_path):
    import struct

    source = tmp_path / "unaligned.apk"
    aligned = tmp_path / "aligned.apk"
    with zipfile.ZipFile(source, "w") as archive:
        for name, data in (
            ("resources.arsc", b"resources"),
            ("x", b"x"),
            ("classes.dex", b"dex"),
        ):
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED if name == "resources.arsc" else zipfile.ZIP_STORED
            archive.writestr(info, data)

    huawei._zipalign_apk(str(source), str(aligned))

    data = aligned.read_bytes()
    with zipfile.ZipFile(aligned) as archive:
        assert archive.getinfo("resources.arsc").compress_type == zipfile.ZIP_STORED
        assert archive.read("resources.arsc") == b"resources"
        assert archive.read("classes.dex") == b"dex"
        for info in archive.infolist():
            if info.compress_type != zipfile.ZIP_STORED:
                continue
            name_len, extra_len = struct.unpack_from(
                "<HH", data, info.header_offset + 26
            )
            data_offset = info.header_offset + 30 + name_len + extra_len
            assert data_offset % 4 == 0


def test_remove_incompatible_magicos_nfc_removes_system_and_system_ext(tmp_path):
    system = tmp_path / "system"
    system_ext = tmp_path / "system_ext"
    system_nfc = system / "priv-app" / "NfcNci"
    system_ext_nfc = system_ext / "priv-app" / "NfcNci"
    system_nfc.mkdir(parents=True)
    system_ext_nfc.mkdir(parents=True)
    (system / "build.prop").write_text("ro.system.build.version.sdk=37\n")
    (system_nfc / "NfcNci.apk").write_text("nfc")
    (system_ext_nfc / "NfcNci.apk").write_text("nfc")
    ctx = make_ctx(
        {"system": system, "system_ext": system_ext, "product": tmp_path / "product"},
        tmp_path,
        rom_type="magicos",
    )

    assert huawei._remove_incompatible_magicos_nfc(ctx)
    assert not system_nfc.exists()
    assert not system_ext_nfc.exists()


def test_magicos_keeps_honor_nfc_and_stages_ims(tmp_path):
    from port import oplus

    system = tmp_path / "system"
    ext = tmp_path / "system_ext"
    stock = tmp_path / "stock"
    for path in (
        stock / "nfc/priv-app/NfcNci/NfcNci.apk",
        stock / "nfc/lib64/libnfc-nci.so",
        stock / "ims/system_ext/etc/ims.xml",
    ):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"stock")
    library = system / "lib64/libnfc-nci.so"
    library.parent.mkdir(parents=True)
    library.write_bytes(b"honor")
    ctx = make_ctx({"system": system, "system_ext": ext}, tmp_path, "magicos")
    oplus._install_a52sxq_ims_and_nfc(ctx, str(stock))
    assert (ext / "etc/ims.xml").read_bytes() == b"stock"
    assert library.read_bytes() == b"honor"
    assert not (system / "priv-app/NfcNci").exists()


def test_gesture_input_patch_only_replaces_the_requested_method():
    method = ".method private isCallingFromSystemOrSignMatched()Z\n    .locals 1\n.end method"
    other = ".method private other()Z\n.end method"
    result, count = huawei._patch_input_manager_permission_smali(method + "\n" + other)
    assert count == 1
    assert "const/4 v0, 0x1" in result
    assert result.endswith(other)


def test_magicos_launcher_overrides_and_samsung_nfc_node(tmp_path):
    system = tmp_path / "system"
    system.mkdir()
    (system / "build.prop").write_text("ro.product.model=VKJ\n")
    product_h = tmp_path / "product_h"
    local = product_h / "etc/prop/local.prop"
    local.parent.mkdir(parents=True)
    local.write_text("msc.launcher.app_wallpaper_anim=0\n")
    ctx = make_ctx({"system": system, "product_h": product_h}, tmp_path, "magicos")
    huawei._set_magicos_a52sxq_branding(ctx)
    assert "msc.launcher.app_wallpaper_anim=1" in local.read_text()
    assert "nfc.node=/dev/sec-nfc" in (system / "build.prop").read_text()


def test_nfc_skip_only_honor_hal_wait(tmp_path, monkeypatch):
    (tmp_path / "build.prop").touch()
    lib = tmp_path / "lib64/libnfc_nci_jni.so"
    lib.parent.mkdir()
    lib.touch()
    ctx = make_ctx({"system": tmp_path}, tmp_path, "magicos")
    calls = []
    monkeypatch.setattr(
        huawei.binary, "patch_elf_symbol",
        lambda *args: calls.append(args) or True,
    )
    assert huawei._patch_magicos_nfc_extension(ctx)
    assert calls == [(ctx, str(lib), "_ZN5honor3ext9initHnHalEv", "00008052c0035fd6")]


def test_magicos_seed_icons_before_launcher_without_overwriting_user_theme(tmp_path):
    rc = tmp_path / "etc/init/init.a52sxq_magicos.rc"
    rc.parent.mkdir(parents=True)
    rc.write_text("on boot\n")
    huawei._install_liquid_gold_icons(str(tmp_path))
    assert "on post-fs-data" in rc.read_text()
    script = tmp_path / "bin/a52sxq-magicos-icons.sh"
    assert script.stat().st_mode & 0o111
    assert 'unzip -p "$theme" icons' in script.read_text()
    assert '[ ! -e "$dir/icons" ]' in script.read_text()


def test_magicos_audio_freezer_fix_is_scoped_to_verified_binder_version(tmp_path):
    import shlex

    huawei._install_magicos_audio_freeze_fix(str(tmp_path))
    rc = tmp_path / "etc/init/init.a52sxq_magicos_audio.rc"
    trigger, action = rc.read_text().splitlines()
    assert shlex.split(trigger) == [
        "on", "property:sys.boot_completed=1", "&&", "property:ro.build.version.sdk=37",
        "&&", "property:ro.comp.hl.product_base_version=VKJ-LGRP2-OVS 11.0.0.121",
    ]
    assert action.split("-- ")[1] == "/system/bin/service call hwsysresmanager 6 i32 15"
    assert rc.stat().st_mode & 0o777 == 0o644


def test_set_magicos_a52sxq_branding_writes_modem_fas_and_bluetooth_props(tmp_path):
    system = tmp_path / "system"
    system.mkdir()
    build_prop = system / "build.prop"
    build_prop.write_text(
        "persist.radio.modem.cap=0\n"
        "msc.perf.fas_enable=2\n"
        "bluetooth.profile.hfp.ag.enabled=false\n"
    )
    product_h = tmp_path / "product_h"
    prop_dir = product_h / "etc" / "prop"
    prop_dir.mkdir(parents=True)
    local_prop = prop_dir / "local.prop"
    local_prop.write_text("msc.perf.fas_enable=2\n")
    ctx = make_ctx(
        {"system": system, "product": tmp_path / "product", "product_h": product_h},
        tmp_path,
        rom_type="magicos",
    )

    huawei._set_magicos_a52sxq_branding(ctx)

    text = build_prop.read_text()
    assert "persist.radio.modem.cap=0040040500\n" in text
    assert "msc.perf.fas_enable=0\n" in text
    assert "bluetooth.profile.hfp.ag.enabled=true\n" in text
    assert "bluetooth.profile.a2dp.source.enabled=true\n" in text
    assert "msc.perf.fas_enable=0\n" in local_prop.read_text()
    assert "msc.perf.fas_enable=2" not in local_prop.read_text()
