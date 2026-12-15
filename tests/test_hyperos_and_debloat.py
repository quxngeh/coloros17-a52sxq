import io
import os
import stat
import struct
import subprocess
import zipfile
from pathlib import Path

import pytest

from port.core.context import PatchContext
from port.core.vendors import VENDORS, detect_rom_type
from port import debloat, xiaomi


def make_ctx(parts, tmp_path, rom_type="auto"):
    return PatchContext(
        partition_dirs={k: str(v) for k, v in parts.items()},
        image_files={k: "" for k in parts},
        log=lambda message: None,
        patches_dir=str(tmp_path / "patches"),
        rom_type=rom_type,
    )


def write_system_props(system, extra=""):
    system.mkdir(parents=True, exist_ok=True)
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
        "ro.build.version.incremental=stock.incremental\n"
        + extra
    )


def test_hyperos_detection_prefers_mi_ext_over_product_miui(tmp_path):
    system = tmp_path / "system"
    product = tmp_path / "product"
    mi_ext = tmp_path / "mi_ext"
    write_system_props(system)
    (product / "etc").mkdir(parents=True)
    (product / "etc" / "build.prop").write_text("ro.miui.ui.version.name=V816\n")
    (mi_ext / "etc").mkdir(parents=True)
    (mi_ext / "etc" / "build.prop").write_text(
        "ro.mi.os.version.incremental=OS4.0.1.0.TEST\n"
    )
    ctx = make_ctx(
        {"system": system, "product": product, "mi_ext": mi_ext}, tmp_path
    )

    detect_rom_type(ctx)

    assert ctx.rom_type == "hyperos"


def test_miui_detection_without_hyperos_props(tmp_path):
    system = tmp_path / "system"
    product = tmp_path / "product"
    write_system_props(system)
    (product / "etc").mkdir(parents=True)
    (product / "etc" / "build.prop").write_text("ro.miui.ui.version.name=V816\n")
    ctx = make_ctx({"system": system, "product": product}, tmp_path)

    detect_rom_type(ctx)

    assert ctx.rom_type == "miui"


def test_xiaomi_vendor_registration_and_display_name(tmp_path):
    assert VENDORS["hyperos"] is xiaomi
    assert VENDORS["miui"] is xiaomi

    system = tmp_path / "system"
    write_system_props(
        system, "ro.mi.os.version.incremental=OS4.0.1.0.TEST\n"
    )
    ctx = make_ctx({"system": system, "product": tmp_path / "product"}, tmp_path, "hyperos")
    assert xiaomi.get_display_name(ctx) == "HyperOS [4.0.1.0.TEST]"

    ctx.rom_type = "miui"
    assert xiaomi.get_display_name(ctx) == "MIUI [stock.incremental]"


def test_xiaomi_patch_merges_mi_ext_and_device_features(tmp_path):
    system_image = tmp_path / "system_image"
    system = system_image / "system"
    product = tmp_path / "product"
    mi_ext = tmp_path / "mi_ext"
    features = tmp_path / "features"
    write_system_props(system)
    product.mkdir()
    (product / "etc" / "device_features").mkdir(parents=True)
    (product / "etc" / "device_features" / "existing.xml").write_text("product")
    features.mkdir()
    (features / "existing.xml").write_text("source")
    (features / "new.xml").write_text("new")
    (mi_ext / "product" / "app" / "MiApp").mkdir(parents=True)
    (mi_ext / "product" / "app" / "MiApp" / "MiApp.apk").write_text("apk")
    (mi_ext / "system" / "lib64").mkdir(parents=True)
    (mi_ext / "system" / "lib64" / "libmi.so").write_text("lib")
    (mi_ext / "etc").mkdir(parents=True)
    (mi_ext / "etc" / "build.prop").write_text(
        "ro.mi.os.version.incremental=OS4.1.2.3.ABC\n"
    )
    (product / "priv-app" / "MiLauncherGlobal").mkdir(parents=True)
    ctx = make_ctx(
        {"system": system_image, "product": product, "mi_ext": mi_ext}, tmp_path
    )
    ctx.info.build_incremental = "before"

    xiaomi.patch(ctx, device_features_dir=str(features))

    assert (product / "app" / "MiApp" / "MiApp.apk").read_text() == "apk"
    assert (system / "lib64" / "libmi.so").read_text() == "lib"
    assert not (mi_ext / "product" / "app").exists()
    assert not (mi_ext / "system" / "lib64").exists()
    assert "ro.mi.os.version.incremental=OS4.1.2.3.ABC" in (
        system / "build.prop"
    ).read_text()
    assert ctx.info.build_incremental == "OS4.1.2.3.ABC"
    assert ctx.partition_prop("system").get_value(
        "ro.mi.os.version.incremental"
    ) == "OS4.1.2.3.ABC"
    assert "ro.miui.product.home=com.mi.android.globallauncher" in (
        system / "build.prop"
    ).read_text()
    assert (product / "etc" / "device_features" / "existing.xml").read_text() == "product"
    assert (product / "etc" / "device_features" / "new.xml").read_text() == "new"


def test_load_debloat_file_comments_dedupe_and_leading_slash(tmp_path):
    path = tmp_path / "debloat.txt"
    path.write_text(
        "# comment\n"
        "\n"
        "/system/app/Foo  # inline comment\n"
        "product/app/Bar\n"
        "system/app/Foo\n"
        "   # another comment\n"
    )

    assert debloat.load_debloat_file(str(path)) == [
        "system/app/Foo",
        "product/app/Bar",
    ]


def test_default_debloat_files_and_seeded_configs():
    assert debloat.default_debloat_file("hyperos").endswith(
        "debloat_hyperos.txt"
    )
    assert debloat.default_debloat_file("miui").endswith("debloat_hyperos.txt")
    assert debloat.default_debloat_file("coloros").endswith(
        "debloat_coloros.txt"
    )
    coloros = debloat.load_debloat_file(
        os.path.join(debloat.CONFIGS_DIR, "debloat_coloros.txt")
    )
    hyperos = debloat.load_debloat_file(
        os.path.join(debloat.CONFIGS_DIR, "debloat_hyperos.txt")
    )
    assert len(coloros) == 41
    assert coloros[0] == "my_product/app/OplusCamera"
    assert "mi_ext/product/data-app/*" in hyperos
    assert hyperos.count("product/app/Notes") == 1
    assert not any(
        line.startswith(("my_stock/app/AssistantScreen", "my_stock/app/CardService"))
        for line in coloros
    )


def test_resolve_debloat_path_partition_mapping(tmp_path):
    system = str(tmp_path / "stage_system")
    product = str(tmp_path / "stage_product")
    cases = {
        "product/app/X": os.path.join(product, "app", "X"),
        "system/system_ext/app/X": os.path.join(
            system, "system", "system_ext", "app", "X"
        ),
        "system_ext/app/X": os.path.join(
            system, "system", "system_ext", "app", "X"
        ),
        "system/system/app/X": os.path.join(system, "system", "system", "app", "X"),
        "system/app/X": os.path.join(system, "system", "app", "X"),
        "mi_ext/product/app/X": os.path.join(system, "mi_ext", "product", "app", "X"),
        "my_product/app/X": os.path.join(system, "my_product", "app", "X"),
    }
    for entry, expected in cases.items():
        assert debloat.resolve_debloat_path(entry, system, product) == expected


def test_apply_debloat_globs_keep_extra_and_no_debloat(tmp_path):
    stage_system = tmp_path / "stage_system"
    stage_product = tmp_path / "stage_product"
    data_app = stage_system / "mi_ext" / "product" / "data-app"
    keep_me = data_app / "KeepMe"
    remove_me = data_app / "RemoveMe"
    keep_me.mkdir(parents=True)
    remove_me.mkdir(parents=True)
    product_app = stage_product / "app" / "ProductApp"
    product_app.mkdir(parents=True)
    extra = stage_system / "my_product" / "app" / "Extra"
    extra.mkdir(parents=True)
    cfg = tmp_path / "custom.txt"
    cfg.write_text(
        "mi_ext/product/data-app/*\n"
        "product/app/ProductApp\n"
    )
    logs = []

    removed = debloat.apply_debloat(
        str(stage_system),
        str(stage_product),
        "hyperos",
        debloat_file=str(cfg),
        keep=["KeepMe"],
        extra_debloat=["my_product/app/Extra"],
        log=logs.append,
    )

    assert keep_me.is_dir()
    assert not remove_me.exists()
    assert not product_app.exists()
    assert not extra.exists()
    assert len(removed) == 3
    assert any("Kept mi_ext/product/data-app/KeepMe (--keep)" in m for m in logs)

    product_app.mkdir(parents=True)
    removed = debloat.apply_debloat(
        str(stage_system),
        str(stage_product),
        "hyperos",
        debloat_file=str(cfg),
        no_debloat=True,
        log=logs.append,
    )
    assert removed == []
    assert product_app.is_dir()
    assert "Debloating disabled (--no-debloat)" in logs


def test_apply_debloat_keep_by_exact_entry_and_missing_file(tmp_path):
    stage_system = tmp_path / "system"
    stage_product = tmp_path / "product"
    victim = stage_product / "app" / "Victim"
    victim.mkdir(parents=True)
    cfg = tmp_path / "custom.txt"
    cfg.write_text("product/app/Victim\n")

    removed = debloat.apply_debloat(
        str(stage_system),
        str(stage_product),
        "hyperos",
        debloat_file=str(cfg),
        keep=["product/app/Victim"],
        log=lambda message: None,
    )
    assert removed == []
    assert victim.is_dir()

    with pytest.raises(FileNotFoundError):
        debloat.apply_debloat(
            str(stage_system),
            str(stage_product),
            "hyperos",
            debloat_file=str(tmp_path / "missing.txt"),
        )


def make_hyperos_selinux_tree(tmp_path):
    system_image = tmp_path / "system_image"
    system = system_image / "system"
    system_ext = tmp_path / "system_ext"
    product = tmp_path / "product"
    write_system_props(system, "ro.product.brand=Xiaomi\nro.product.manufacturer=Xiaomi\n")
    for path in (system / "etc" / "selinux", system_ext / "etc" / "selinux", product / "etc" / "selinux"):
        path.mkdir(parents=True)
    (system / "etc" / "selinux" / "plat_property_contexts").write_text(
        "miui.reverse.charge u:object_r:x:s0\n"
        "ro.cust.test u:object_r:x:s0\n"
        "persist.sar.mode u:object_r:x:s0\n"
        "vendor.vibrator. u:object_r:x:s0\n"
        "vendor.camera. u:object_r:x:s0\n"
        "ro.build.fingerprint u:object_r:build_prop:s0\n"
    )
    (system_ext / "etc" / "selinux" / "system_ext_property_contexts").write_text(
        "vendor.camera. u:object_r:x:s0\nro.safe u:object_r:y:s0\n"
    )
    (product / "etc" / "selinux" / "product_property_contexts").write_text(
        "vendor.vibrator. u:object_r:x:s0\nro.safe u:object_r:y:s0\n"
    )
    (product / "etc" / "selinux" / "product_sepolicy.cil").write_text(
        "(type producttype)\n(genfscon sysfs /x (u object_r sysfs s0))\n"
    )
    (system_ext / "etc" / "selinux" / "system_ext_sepolicy.cil").write_text(
        "(type systemserver)\n(genfscon sysfs /x (u object_r sysfs s0))\n"
    )
    (system / "build.prop").write_text(
        (system / "build.prop").read_text()
        + "persist.sys.force_sw_gles=1\n"
        + "dalvik.vm.heapsize=36m\n"
        + "ro.sf.lcd_density=560\n"
    )
    (product / "etc").mkdir(exist_ok=True)
    (product / "etc" / "build.prop").write_text(
        "traced.relay_producer_port=1234\nro.product.product.model=RedmiDonor\n"
    )
    (system_ext / "etc" / "build.prop").write_text(
        "ro.audio.ihaladaptervendorextension_enabled=false\nro.safe=1\n"
    )
    return system_image, system, system_ext, product


def test_apply_hyperos_assets_conflict_cleanup_and_device_props(tmp_path):
    system_image, system, system_ext, product = make_hyperos_selinux_tree(tmp_path)
    ctx = make_ctx(
        {"system": system_image, "system_ext": system_ext, "product": product},
        tmp_path,
        "hyperos",
    )

    xiaomi.apply_hyperos_a52sxq_patches(ctx, permissive=True)

    provision = system_ext / "priv-app" / "Provision" / "Provision.apk"
    provision_xml = system_ext / "etc" / "permissions" / "com.android.provision.xml"
    skip_mount = system_ext / "etc" / "init" / "config" / "skip_mount.cfg"
    assert provision.is_file()
    assert provision_xml.is_file()
    assert skip_mount.is_file()
    assert stat.S_IMODE(provision.stat().st_mode) == 0o644
    assert stat.S_IMODE((system_ext / "priv-app" / "Provision").stat().st_mode) == 0o755

    plat = (system / "etc" / "selinux" / "plat_property_contexts").read_text()
    assert "miui.reverse.charge" not in plat
    assert "ro.cust.test" not in plat
    assert "persist.sar.mode" not in plat
    assert "vendor.vibrator" not in plat
    assert "vendor.camera" not in plat
    assert "ro.build.fingerprint" in plat
    assert "genfscon" not in (product / "etc" / "selinux" / "product_sepolicy.cil").read_text()
    assert "genfscon" not in (system_ext / "etc" / "selinux" / "system_ext_sepolicy.cil").read_text()

    system_props = (system / "build.prop").read_text()
    assert "persist.sys.force_sw_gles" not in system_props
    assert "dalvik.vm.heapsize" not in system_props
    assert "ro.sf.lcd_density" not in system_props
    assert "ro.product.marketname=Galaxy A52s 5G" in system_props
    assert "ro.product.model=SM-A528B" in system_props
    assert "ro.product.brand=Xiaomi" in system_props
    assert "ro.product.manufacturer=Xiaomi" in system_props
    assert "ro.vendor.fingerprint.sensor_location=540|2137|119" in system_props
    assert "traced.relay_producer_port" not in (product / "etc" / "build.prop").read_text()
    assert "ro.audio.ihaladaptervendorextension_enabled" not in (
        system_ext / "etc" / "build.prop"
    ).read_text()


def test_hyperos_selinux_filtering_omits_undeclared_oplus_types(tmp_path):
    system_image, system, system_ext, product = make_hyperos_selinux_tree(tmp_path)
    (system / "etc" / "selinux" / "plat_sepolicy.cil").write_text(
        "(type init)\n"
        "(type bootanim)\n"
        "(type device)\n"
        "(typeattribute shell_exec)\n"
        "(typeattribute domain)\n"
    )
    (product / "etc" / "selinux" / "product_sepolicy.cil").write_text(
        "(type producttype)\n"
    )
    (system / "etc" / "selinux" / "plat_file_contexts").write_text("/dev/null u:object_r:device:s0\n")
    (system / "etc" / "selinux" / "plat_mac_permissions.xml").write_text(
        '<policy><signer signature="x"><seinfo value="platform"/></signer></policy>'
    )
    stock = tmp_path / "stock"
    stock.mkdir()
    ctx = make_ctx(
        {"system": system_image, "system_ext": system_ext, "product": product},
        tmp_path,
        "hyperos",
    )

    xiaomi.apply_hyperos_a52sxq_patches(
        ctx, assets_dir=str(tmp_path / "no-assets"), stock_root=str(stock)
    )

    cil = (system_ext / "etc" / "selinux" / "system_ext_sepolicy.cil").read_text()
    assert "(type a52sxq_init)" in cil
    assert "(allow a52sxq_init shell_exec" in cil
    assert "(allow bootanim device" in cil
    assert "oplusoiface_service" not in cil
    assert "/dev/ion u:object_r:ion_device:s0" in (
        system / "etc" / "selinux" / "plat_file_contexts"
    ).read_text()


def test_cli_debloat_args_and_output_naming(monkeypatch, tmp_path):
    import port.cli as cli

    captured = {}

    def fake_extract(*args, **kwargs):
        return {"system": str(tmp_path / "system")}, str(tmp_path / "labels")

    def fake_apply(*args, **kwargs):
        captured.update(kwargs)
        stage_system = tmp_path / "stage_system"
        (stage_system / "system").mkdir(parents=True)
        (stage_system / "system" / "build.prop").write_text("ro.build.display.id=X\n")
        stage_product = tmp_path / "stage_product"
        stage_product.mkdir()
        return str(stage_system), str(stage_product)

    def fake_images(*args, **kwargs):
        system_img = tmp_path / "system.img"
        product_img = tmp_path / "product.img"
        system_img.write_bytes(b"s")
        product_img.write_bytes(b"p")
        return str(system_img), str(product_img)

    monkeypatch.setattr(cli, "extract_and_unpack", fake_extract)
    monkeypatch.setattr(cli, "apply_a52sxq_patches", fake_apply)
    monkeypatch.setattr(cli, "build_partition_images", fake_images)
    monkeypatch.setattr(cli, "build_twrp_zip", lambda *args, **kwargs: "zip")
    monkeypatch.setattr(cli, "_check_release_props", lambda *args, **kwargs: None)

    out = tmp_path / "out.zip"
    rc = cli.main([
        "firmware.zip",
        str(out),
        "--no-bundle",
        "--debloat-file",
        "custom.txt",
        "--keep",
        "KeepMe",
        "--keep",
        "product/app/Other",
        "--debloat",
        "product/app/Extra",
        "--no-debloat",
    ])

    assert rc == 0
    assert captured["debloat_file"] == "custom.txt"
    assert captured["keep_entries"] == ["KeepMe", "product/app/Other"]
    assert captured["extra_debloat"] == ["product/app/Extra"]
    assert captured["no_debloat"] is True


def test_hyperos_output_zip_and_installer_header():
    import port.cli as cli

    assert cli._default_output_zip(
        "", "20261214", rom_type="hyperos", hyperos_version="OS4.0.1"
    ) == os.path.join("out", "HyperOS-4.0.1-a52sxq-20261214.zip")
    assert cli._default_output_zip(
        "PKX110_17.0.1.201(CN01)", "20261214"
    ) == os.path.join("out", "ColorOS-17.0.1-a52sxq-20261214.zip")

    hdr = cli._installer_header(
        "", rom_type="hyperos", hyperos_version="OS4.0.1", donor_model="Redmi Note 14"
    )
    assert hdr == (
        "HyperOS 4.0.1 for Galaxy A52s 5G (a52sxq) by quxng",
        "Ported from Xiaomi HyperOS (Redmi Note 14)",
    )
    assert cli._installer_header("PKX110_17.0.1.201(CN01)") == cli._coloros_header(
        "PKX110_17.0.1.201(CN01)"
    )
    script = cli.render_update_binary(
        4096,
        4096,
        display_id="donor",
        rom_type="hyperos",
        hyperos_version="OS4.0.1",
        donor_model="Redmi",
    )
    assert 'ui_print "HyperOS 4.0.1 for Galaxy A52s 5G' in script


def test_apply_a52sxq_patches_hyperos_flow_debloats_before_mi_ext_merge(
    tmp_path, monkeypatch
):
    import port.cli as cli
    from port import oplus
    from port.core import pipeline

    partition_dirs = {}
    for part in ("system", "system_ext", "product", "mi_ext"):
        root = tmp_path / "unpacked" / part
        root.mkdir(parents=True)
        partition_dirs[part] = str(root)

    system_root = tmp_path / "unpacked" / "system" / "system"
    system_root.mkdir()
    (system_root / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
        "ro.build.display.id=hyperos-donor\n"
    )
    product_etc = tmp_path / "unpacked" / "product" / "etc"
    product_etc.mkdir()
    (product_etc / "build.prop").write_text("ro.miui.ui.version.name=V816\n")
    mi_etc = tmp_path / "unpacked" / "mi_ext" / "etc"
    mi_etc.mkdir(parents=True)
    (mi_etc / "build.prop").write_text(
        "ro.mi.os.version.incremental=OS4.0.1.0.TEST\n"
    )
    data_app = tmp_path / "unpacked" / "mi_ext" / "product" / "data-app"
    (data_app / "RemoveMe").mkdir(parents=True)
    (data_app / "KeepMe").mkdir(parents=True)
    mi_app = tmp_path / "unpacked" / "mi_ext" / "product" / "app" / "MiExtApp"
    mi_app.mkdir(parents=True)
    (tmp_path / "unpacked" / "mi_ext" / "product" / "priv-app" / "MiLauncherGlobal").mkdir(parents=True)
    product_app = tmp_path / "unpacked" / "product" / "app" / "MiuiBugReport"
    product_app.mkdir(parents=True)
    mi_system = tmp_path / "unpacked" / "mi_ext" / "system" / "lib64"
    mi_system.mkdir(parents=True)
    (mi_system / "libmi.so").write_text("lib")
    (tmp_path / "unpacked" / "system_ext" / "etc" / "selinux").mkdir(parents=True)
    (tmp_path / "unpacked" / "system_ext" / "etc" / "build.prop").write_text("x=1\n")

    for name in (
        "determine_treble_compatibility",
        "clean_build_props",
        "strip_reboot_on_failure",
        "configure_updatable_apexes",
        "nuke_ab_files",
        "remove_unneeded_files",
        "patch_ramdisk",
        "drop_selinux_mappings",
    ):
        monkeypatch.setattr(pipeline, name, lambda ctx: None)
    calls = []
    monkeypatch.setattr(oplus, "patch", lambda ctx: calls.append("oplus.patch"))
    for name in (
        "_patch_a52sxq_libui_fod_usage",
        "_patch_bluetooth_ldac",
        "_prepare_a52sxq_bpf_compat",
        "_ensure_zygote_and_mediaserver",
        "_ensure_llndk_camera_metadata",
        "_install_a52sxq_ims_and_nfc",
        "_patch_a52sxq_usb_init",
        "_patch_a52sxq_carrier_config",
    ):
        monkeypatch.setattr(oplus, name, lambda ctx, **kwargs: None)

    work = tmp_path / "work"
    work.mkdir()
    stage_system, stage_product = cli.apply_a52sxq_patches(
        partition_dirs,
        str(work),
        with_aperture=False,
        keep_entries=["KeepMe"],
        log=lambda message: None,
    )

    stage_system = Path(stage_system)
    stage_product = Path(stage_product)
    assert "oplus.patch" not in calls
    assert not (stage_product / "data-app" / "RemoveMe").exists()
    assert (stage_product / "data-app" / "KeepMe").is_dir()
    assert not (stage_product / "app" / "MiuiBugReport").exists()
    assert (stage_product / "app" / "MiExtApp").is_dir()
    assert (stage_product / "etc" / "build.prop").is_file()
    assert (stage_system / "system" / "lib64" / "libmi.so").read_text() == "lib"
    assert not (stage_system / "mi_ext" / "product" / "data-app").exists()
    assert "ro.mi.os.version.incremental=OS4.0.1.0.TEST" in (
        stage_system / "system" / "build.prop"
    ).read_text()
    final_system_props = (stage_system / "system" / "build.prop").read_text()
    assert "ro.product.brand=OnePlus" not in final_system_props
    assert "ro.miui.product.home=com.mi.android.globallauncher" in final_system_props
    assert "ro.miui.product.home=com.miui.home" not in final_system_props
    assert (stage_system / "system" / "system_ext" / "priv-app" / "Provision" / "Provision.apk").is_file()
    assert (stage_product / "priv-app" / "Phonesky" / "Phonesky.apk").exists() or not (
        Path(cli.STOCK_DIR) / "gms" / "Phonesky.apk"
    ).exists()


def test_payload_extraction_accepts_hyphenated_non_target_partition(tmp_path):
    from port.extractor.formats.payload import (
        PAYLOAD_MAGIC,
        extract_payload,
        pb,
    )

    blob = b"hyperos-payload-test"
    manifest = pb.DeltaArchiveManifest()
    manifest.block_size = 4096

    ignored = manifest.partitions.add()
    ignored.partition_name = "vm-bootsys"

    product = manifest.partitions.add()
    product.partition_name = "product"
    product.new_partition_info.size = 4096
    op = product.operations.add()
    op.type = pb.InstallOperation.REPLACE
    op.data_offset = 0
    op.data_length = len(blob)
    extent = op.dst_extents.add()
    extent.start_block = 0
    extent.num_blocks = 1

    raw_manifest = manifest.SerializeToString()
    payload = tmp_path / "payload.bin"
    payload.write_bytes(
        PAYLOAD_MAGIC
        + struct.pack(">QQI", 2, len(raw_manifest), 0)
        + raw_manifest
        + blob
    )

    out_dir = tmp_path / "out"
    extracted = extract_payload(
        str(payload), str(out_dir), target_partitions={"product"}
    )

    assert extracted == [str(out_dir / "product.img")]
    result = (out_dir / "product.img").read_bytes()
    assert result.startswith(blob)
    assert len(result) == 4096


def _write_test_capex(path, payload=b"test-apex-payload"):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as zf:
        zf.writestr("apex_payload.img", payload)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("original_apex", inner.getvalue())


def _bpf_blob(*hex_patterns):
    return b"\xff" + b"\xff".join(
        bytes.fromhex(pattern) for pattern in hex_patterns
    ) + b"\xff"


def _first_bpf_old_hex(patch_item):
    if isinstance(patch_item[0], str):
        return patch_item[0]
    return patch_item[0][0]


@pytest.mark.parametrize(
    ("site0_old", "site0_new"),
    (
        (
            "083d10530861090be90b40b960c2843c608201ad0801090b",
            "e81d805248a1a072e90b40b960c2843c608201ad1f2003d5",
        ),
        (
            "083d10530861090be90340b960c2843ce00303ad0801090b",
            "e81d805248a1a072e90340b960c2843ce00303ad1f2003d5",
        ),
    ),
    ids=("coloros17", "hyperos4"),
)
def test_prepare_a52sxq_bpf_compat_capex_libnetd_variants(
    tmp_path, monkeypatch, site0_old, site0_new
):
    from port import oplus

    system_image = tmp_path / "system_image"
    apex_dir = system_image / "system" / "apex"
    apex_dir.mkdir(parents=True)
    capex = apex_dir / "com.android.tethering.capex"
    _write_test_capex(capex)

    patches = oplus._A52SXQ_BPF_HEXPATCHES
    binaries = {}
    for apex_rel, (_, _, patch_items, _) in patches.items():
        if apex_rel == "lib64/libnetd_updatable.so":
            patterns = [site0_old, patch_items[1][0]]
        else:
            patterns = [
                _first_bpf_old_hex(patch_item) for patch_item in patch_items
            ]
        binaries[apex_rel] = _bpf_blob(*patterns)

    def fake_extract_files(payload_img, rel_paths, out_dir):
        assert Path(payload_img).read_bytes() == b"test-apex-payload"
        extracted = {}
        for rel_path in rel_paths:
            target = Path(out_dir) / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(binaries[rel_path])
            extracted[rel_path] = str(target)
        return extracted

    monkeypatch.setattr(
        oplus, "_extract_files_from_apex_payload", fake_extract_files
    )
    messages = []
    ctx = PatchContext(
        partition_dirs={"system": str(system_image)},
        image_files={},
        log=messages.append,
    )

    oplus._prepare_a52sxq_bpf_compat(ctx)

    system_root = system_image / "system"
    staged = (
        system_root / "bin" / "netbpfload_a52sxq",
        system_root / "lib64" / "libnetd_updatable_a52sxq.so",
        system_root / "lib64" / "libservice-connectivity_a52sxq.so",
    )
    assert all(path.is_file() for path in staged)
    netd_hex = staged[1].read_bytes().hex()
    assert site0_new in netd_hex
    assert site0_old not in netd_hex
    assert "e81d805248a1a072e90740b91f2003d5" in netd_hex
    assert "a52sxq BPF: staged lib64/libnetd_updatable_a52sxq.so" in messages


def test_port_sh_help_mentions_permissive():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["bash", "port.sh", "--help"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "--permissive" in result.stdout
