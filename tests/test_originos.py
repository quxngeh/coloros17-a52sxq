import os
import re
import zipfile

from port import debloat, vivo, xiaomi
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


def write_system_props(system, extra=""):
    system.mkdir(parents=True, exist_ok=True)
    (system / "build.prop").write_text(
        "ro.system.build.version.sdk=37\n"
        "ro.system.build.version.release=17\n"
        "ro.build.display.id=PD2425_A_17.2.13.2.W10.V000L1\n"
        + extra
    )


def test_originos_detection_uses_display_id_not_funtouch_name(tmp_path):
    system_image = tmp_path / "system_image"
    system = system_image / "system"
    product = tmp_path / "product"
    write_system_props(
        system,
        "ro.vivo.os.name=Funtouch\n"
        "ro.vivo.os.version=17.0\n"
        "ro.vivo.os.build.display.id=OriginOS 7\n",
    )
    (product / "etc").mkdir(parents=True)
    (product / "etc" / "build.prop").write_text("ro.product.product.brand=vivo\n")
    ctx = make_ctx({"system": system_image, "product": product}, tmp_path)

    detect_rom_type(ctx)

    assert ctx.rom_type == "originos"
    assert VENDORS["originos"] is vivo
    assert vivo.get_display_name(ctx) == "OriginOS 7 [17.0]"


def test_originos_target_partitions_and_output_naming(tmp_path):
    import port.cli as cli

    donor_zip = tmp_path / "donor.zip"
    with zipfile.ZipFile(donor_zip, "w") as archive:
        archive.writestr("oem_zip/dyn_PD2425_DYNN.zip", b"nested")
    assert cli.target_partitions_for_firmware(str(donor_zip)) == cli.ORIGINOS_PARTITIONS

    plain_zip = tmp_path / "plain.zip"
    with zipfile.ZipFile(plain_zip, "w") as archive:
        archive.writestr("payload.bin", b"payload")
    assert cli.target_partitions_for_firmware(str(plain_zip)) == cli.A52SXQ_PARTITIONS

    display_id = "PD2425_A_17.2.13.2.W10.V000L1"
    assert cli._default_output_zip(
        display_id,
        "20261215",
        rom_type="originos",
        originos_version="OriginOS 7",
    ) == os.path.join(
        "out", "OriginOS-7-17.2.13.2.W10-PD2425-a52sxq-20261215.zip"
    )
    assert cli._installer_header(
        display_id,
        rom_type="originos",
        originos_version="OriginOS 7",
        donor_model="PD2425",
    ) == (
        "OriginOS 7 for Galaxy A52s 5G (a52sxq) by quxng",
        "Ported from Vivo PD2425 (PD2425_A_17.2.13.2.W10.V000L1)",
    )


def test_neutral_oem_zip_merge_skips_dyn_and_carrier_variants(tmp_path, monkeypatch):
    rootfs = tmp_path / "rootfs"
    rootfs.mkdir()
    ctx = make_ctx({"system": rootfs, "product": tmp_path / "product"}, tmp_path)
    firmware = tmp_path / "firmware.zip"
    with zipfile.ZipFile(firmware, "w") as archive:
        archive.writestr("oem_zip/dyn_PD2425_DYNN.zip", b"dyn")
        archive.writestr("oem_zip/vgc_V1901_PD2425MA.zip", b"carrier")

    incoming = tmp_path / "incoming"
    vgc = incoming / "vgc"
    oem = incoming / "oem"
    vgc.mkdir(parents=True)
    (vgc / "vgc.prop").write_text("ro.vgc.cust.name=V000\n")
    (vgc / ".vgc.prop").write_text("hidden-vgc\n")
    (vgc / "vgc.rc").write_text("")
    os.symlink("/data/vgc", vgc / "data-app")
    variant = oem / "PD2425_N_NULL_NULL"
    variant.mkdir(parents=True)
    (variant / "oem.prop").write_text("ro.vivo.oem.name=PD2425_N_NULL_NULL\n")
    (oem / ".oem.prop").write_text("hidden-oem\n")

    seen = []

    def fake_extract(_ctx, _firmware, zip_name, partition, _work_dir):
        seen.append((zip_name, partition))
        return str(incoming / partition)

    monkeypatch.setattr(vivo, "_extract_nested_payload", fake_extract)

    merged = vivo.merge_neutral_oem_zip(ctx, str(firmware))

    assert merged == {"vgc": True, "oem": True}
    assert seen == [
        ("vgc_V000_PD2425MA.zip", "vgc"),
        ("oem_PD2425_ALL_IN_ONE_01.zip", "oem"),
    ]
    assert (rootfs / "vgc" / "vgc.prop").read_text() == "ro.vgc.cust.name=V000\n"
    assert (rootfs / "vgc" / "data-app").is_symlink()
    assert (rootfs / "vgc" / ".vgc.prop").read_text() == "hidden-vgc\n"
    assert (rootfs / "oem" / ".oem.prop").read_text() == "hidden-oem\n"
    assert (rootfs / "oem" / "PD2425_N_NULL_NULL" / "oem.prop").exists()
    assert not (rootfs / "dyn").exists()


def test_vivo_init_audit_imports_missing_services_and_configstore(tmp_path):
    rootfs = tmp_path / "rootfs"
    system = rootfs / "system"
    (system / "bin").mkdir(parents=True)
    (system / "bin" / "vivo_daemon").write_text("daemon")
    (rootfs / "vgc").mkdir(parents=True)
    (rootfs / "vgc" / "vgc.rc").write_text("")
    (rootfs / "init.vivo.rc").write_text(
        "import /init.vivo.project.rc\n"
        "import /init.vivo.platform.rc\n"
        "import /init.vivo.soc.rc\n"
        "import /vgc/vgc.rc\n"
        "import /vendor/vgc/vgc.rc\n"
        "import /mnt/vendor/vgc/vgc.rc\n"
        "import /vendor/etc/init/hw/init.factory.rc\n"
        "import /system/etc/init/hw/init.vivo.zygote64.rc\n"
        "import /init.${ro.vivo.project}.rc\n"
        "\n"
        "service vivo_daemon /system/bin/vivo_daemon\n"
        "    class main\n"
        "\n"
        "service missing_system /system/bin/missing_daemon\n"
        "    class main\n"
        "\n"
        "service missing_vendor /vendor/bin/EncodeService\n"
        "    class main\n"
        "\n"
        "service already_disabled /system/bin/also_missing\n"
        "    disabled\n"
        "    class main\n"
        "\n"
        "on boot\n"
    )
    init_rc = system / "etc" / "init" / "hw" / "init.rc"
    init_rc.parent.mkdir(parents=True)
    init_rc.write_text(
        "on init\n"
        "    start logd\n"
        "    start vivo-configstore-hal-1-0\n"
        "    start servicemanager\n"
    )
    ctx = make_ctx({"system": rootfs, "product": tmp_path / "product"}, tmp_path)

    result = vivo._audit_vivo_init(ctx)
    text = (rootfs / "init.vivo.rc").read_text()

    assert "import /init.vivo.soc.rc" in text
    assert "import /vgc/vgc.rc" in text
    for dropped in (
        "/init.vivo.project.rc",
        "/init.vivo.platform.rc",
        "/vendor/vgc/vgc.rc",
        "/mnt/vendor/vgc/vgc.rc",
        "/vendor/etc/init/hw/init.factory.rc",
        "/system/etc/init/hw/init.vivo.zygote64.rc",
        "/init.${ro.vivo.project}.rc",
    ):
        assert f"import {dropped}" not in text
    assert not re.search(r"service vivo_daemon[^\n]*\n    disabled", text)
    assert re.search(r"service missing_system[^\n]*\n    disabled", text)
    assert re.search(r"service missing_vendor[^\n]*\n    disabled", text)
    already = re.search(
        r"service already_disabled[^\n]*\n(?P<body>(?:    .*\n|\n)*)", text
    ).group("body")
    assert already.count("disabled") == 1
    assert result["services"] == ["missing_system", "missing_vendor"]
    assert result["configstore"] is True
    assert "start vivo-configstore-hal-1-0" not in init_rc.read_text()


def test_vivo_patch_rewrites_merged_system_ext_file_contexts(tmp_path):
    rootfs = tmp_path / "rootfs"
    system = rootfs / "system"
    write_system_props(system)
    system_ext = system / "system_ext"
    contexts = system_ext / "etc" / "selinux" / "system_ext_file_contexts"
    contexts.parent.mkdir(parents=True)
    contexts.write_text(
        "/system_ext/bin/foo u:object_r:system_file:s0\n"
        "/system_ext/etc(/.*)? u:object_r:system_file:s0\n"
    )
    ctx = make_ctx(
        {
            "system": rootfs,
            "product": tmp_path / "product",
            "system_ext": system_ext,
        },
        tmp_path,
    )

    vivo.patch(ctx)

    rewritten = contexts.read_text()
    assert "/(system_ext|system/system_ext)/bin/foo" in rewritten
    assert "/(system_ext|system/system_ext)/etc(/.*)?" in rewritten
    # The zygote allowlist patch is shared with HyperOS and is invoked for Vivo.
    assert xiaomi._ZYGOTE_OLD_SYSTEM_EXT_JAR


def make_abi_ctx(tmp_path, *, dual):
    rootfs = tmp_path / "rootfs"
    system = rootfs / "system"
    write_system_props(system)
    (system / "lib64").mkdir(parents=True)
    (system / "lib64" / "libandroid.so").write_bytes(b"elf64")
    if dual:
        (system / "lib").mkdir(parents=True)
        (system / "lib" / "libandroid.so").write_bytes(b"elf32")
    product = tmp_path / "product"
    (product / "etc").mkdir(parents=True)
    (product / "etc" / "build.prop").write_text("")
    return make_ctx({"system": rootfs, "product": product}, tmp_path)


def test_originos_abi_configuration_preserves_dual_abi(tmp_path):
    ctx = make_abi_ctx(tmp_path, dual=True)

    assert vivo._configure_abi(ctx) == "32/64"
    assert not ctx.is_64bit_only
    assert "ro.zygote" not in open(ctx.system_root() + "/build.prop").read()


def test_originos_abi_configuration_future_64bit_donor(tmp_path):
    ctx = make_abi_ctx(tmp_path, dual=False)

    assert vivo._configure_abi(ctx) == "64"
    assert ctx.is_64bit_only
    for prop_file in (
        tmp_path / "rootfs" / "system" / "build.prop",
        tmp_path / "product" / "etc" / "build.prop",
    ):
        text = prop_file.read_text()
        assert "ro.zygote=zygote64" in text
        assert "ro.product.cpu.abilist32=" in text
        assert "ro.product.cpu.abilist64=arm64-v8a" in text


def test_strip_colliding_property_contexts_preserves_platform_usb(tmp_path):
    rootfs = tmp_path / "rootfs"
    system = rootfs / "system"
    write_system_props(system)
    plat = system / "etc" / "selinux" / "plat_property_contexts"
    plat.parent.mkdir(parents=True)
    plat.write_text(
        "persist.vendor.usb. u:object_r:vendor_usb_prop:s0\n"
        "sys.usb.config u:object_r:usb_prop:s0 exact string\n"
        "ro.duplicate u:object_r:exported_default_prop:s0 exact string\n"
    )
    system_ext = system / "system_ext"
    se = system_ext / "etc" / "selinux" / "system_ext_property_contexts"
    se.parent.mkdir(parents=True)
    se.write_text(
        "persist.vendor.usb. u:object_r:vendor_usb_prop:s0\n"
        "ro.duplicate u:object_r:exported_default_prop:s0 exact string\n"
    )
    product = tmp_path / "product"
    prod = product / "etc" / "selinux" / "product_property_contexts"
    prod.parent.mkdir(parents=True)
    prod.write_text("ro.duplicate u:object_r:exported_default_prop:s0 exact string\n")
    ctx = make_ctx(
        {
            "system": rootfs,
            "product": product,
            "system_ext": system_ext,
        },
        tmp_path,
    )

    stripped = vivo._strip_colliding_property_contexts(ctx)

    assert stripped == 4
    plat_text = plat.read_text()
    assert "persist.vendor.usb." not in plat_text
    assert "sys.usb.config" in plat_text
    assert "ro.duplicate" in plat_text
    assert "persist.vendor.usb." not in se.read_text()
    assert "ro.duplicate" not in se.read_text()
    assert "ro.duplicate" not in prod.read_text()


def test_sensor_epilogue_fallback_accepts_pac_autiasp_layout():
    instructions = [
        (0x1000, "paciasp", "", None, None),
        (0x1100, "b", "", 0x1200, None),
        (0x1200, "ldp", "x20, x19, [sp, #0x20]", None, None),
        (0x1204, "ldp", "x29, x30, [sp, #0x10]", None, None),
        (0x1208, "add", "sp, sp, #0x30", None, None),
        (0x120C, "autiasp", "", None, None),
        (0x1210, "ret", "", None, None),
    ]

    assert vivo._select_convert_epilogue(instructions, 0x1000, 0x1300) == 0x1200


def test_reconcile_package_utils_r8_fallback_rewrite():
    original = (
        "    const/16 v0, 0x1d\n"
        "    if-le v0, v1, :cond_7\n"
        "    const-string v2, \"Signature mismatch on system package \"\n"
        "    invoke-static {v2}, Landroid/util/Slog;->w(Ljava/lang/String;)I\n"
        "    :cond_7\n"
        "    return-void\n"
    )

    rewritten, count = vivo._patch_reconcile_package_utils_smali(original)

    assert count == 1
    assert "    goto :cond_7\n" in rewritten
    assert "if-le v0, v1, :cond_7" not in rewritten


def test_reconcile_package_utils_vivo_direct_rewrite():
    original = (
        "    move-result v1\n"
        "    if-nez v1, :cond_1c\n"
        "    const-string/jumbo v1, \"ro.product.first_api_level\"\n"
        "    const/4 v2, 0x0\n"
        "    invoke-static {v1, v2}, Landroid/os/SystemProperties;->getInt(Ljava/lang/String;I)I\n"
        "    move-result v1\n"
        "    const/16 v2, 0x1d\n"
        "    if-gt v1, v2, :cond_1a\n"
        "    new-instance v1, Lcom/android/server/pm/ReconcileFailure;\n"
        "    :cond_1a\n"
        "    const-string v3, \"Signature mismatch on system package \"\n"
        "    new-instance v1, Ljava/lang/IllegalStateException;\n"
        "    :cond_1c\n"
        "    return-void\n"
    )

    rewritten, count = vivo._patch_reconcile_package_utils_smali(original)

    assert count == 1
    assert "    goto :cond_1c\n" in rewritten
    assert "if-nez v1, :cond_1c" not in rewritten
    assert "if-gt v1, v2, :cond_1a" in rewritten


def test_originos_a52sxq_init_and_bluetooth_assets(tmp_path):
    rootfs = tmp_path / "rootfs"
    system = rootfs / "system"
    write_system_props(system)
    (system / "bin").mkdir(parents=True)
    (system / "bin" / "netbpfload_a52sxq").write_bytes(b"bin")
    (system / "lib64").mkdir(parents=True)
    (system / "lib64" / "libnetd_updatable_a52sxq.so").write_bytes(b"lib")
    (
        system / "lib64" / "libservice-connectivity_a52sxq.so"
    ).write_bytes(b"lib")
    system_ext = system / "system_ext"
    system_ext.mkdir(parents=True)
    ctx = make_ctx(
        {
            "system": rootfs,
            "product": tmp_path / "product",
            "system_ext": system_ext,
        },
        tmp_path,
    )

    vivo.apply_originos_a52sxq_patches(ctx, permissive=True)

    init_rc = system_ext / "etc" / "init" / "init.a52sxq_originos.rc"
    text = init_rc.read_text()
    assert "on property:sys.cppreopt=requested" in text
    assert "setprop sys.cppreopt finished" in text
    assert text.count("mount none /system/") == 3
    bt_rc = (system_ext / "etc" / "init" / "init.a52sxq_bt.rc").read_text()
    assert "u:r:su:s0" in bt_rc
    script = system_ext / "bin" / "a52sxq-bt-apex-fix.sh"
    assert script.exists()
    assert script.stat().st_mode & 0o111


def test_originos_permissive_init_pattern(tmp_path):
    from port.core import binary

    rootfs = tmp_path / "rootfs"
    init = rootfs / "system" / "bin" / "init"
    init.parent.mkdir(parents=True)
    original = bytes.fromhex("BF0600712001005436008052E003162A")
    init.write_bytes(b"pad" + original)
    ctx = make_ctx({"system": rootfs, "product": tmp_path / "product"}, tmp_path)

    binary.patch_init(ctx)

    patched = bytes.fromhex("BF0600711F2003D536008052E0031F2A")
    assert init.read_bytes() == b"pad" + patched


def test_originos_debloat_preserves_core_packages(tmp_path):
    entries = debloat.load_debloat_file(debloat.default_debloat_file("originos"))
    assert "system/custom/app/*" in entries
    assert "system/custom/priv-app/*" in entries
    assert "system/app/VivoCamera" in entries
    for protected in (
        "system/app/BBKLauncher2",
        "system/priv-app/SystemUI",
        "system/priv-app/Settings",
        "system/priv-app/JoviIme",
        "system/priv-app/PermissionController",
    ):
        assert protected not in entries

    stage_system = tmp_path / "stage_system"
    stage_product = tmp_path / "stage_product"
    custom = stage_system / "system" / "custom" / "app" / "VivoGallery"
    custom.mkdir(parents=True)
    (custom / "VivoGallery.apk").write_text("apk")
    launcher = stage_system / "system" / "app" / "BBKLauncher2"
    launcher.mkdir(parents=True)
    (launcher / "BBKLauncher2.apk").write_text("apk")
    camera = stage_system / "system" / "app" / "VivoCamera"
    camera.mkdir(parents=True)
    (camera / "VivoCamera.apk").write_text("apk")

    debloat.apply_debloat(
        str(stage_system),
        str(stage_product),
        "originos",
        keep=("VivoCamera",),
        log=lambda message: None,
    )

    assert not custom.exists()
    assert launcher.exists()
    assert camera.exists()


def test_originos_twrp_zip_contains_only_system_and_product(tmp_path):
    import port.cli as cli

    system_img = tmp_path / "system.img"
    product_img = tmp_path / "product.img"
    system_img.write_bytes(b"s" * 4096)
    product_img.write_bytes(b"p" * 4096)
    output = tmp_path / "originos.zip"

    cli.build_twrp_zip(
        str(system_img),
        str(product_img),
        str(output),
        extra_info={
            "rom_type": "originos",
            "originos_version": "OriginOS 7",
            "display_id": "PD2425_A_17.2.13.2.W10.V000L1",
            "donor_model": "PD2425",
        },
        log=lambda message: None,
    )

    with zipfile.ZipFile(output) as archive:
        names = set(archive.namelist())
        assert "images/system.img.gz" in names
        assert "images/product.img" in names
        assert not any(
            name in names
            for name in (
                "images/vendor.img",
                "images/odm.img",
                "images/boot.img",
                "images/vendor_boot.img",
                "images/dtbo.img",
                "images/vbmeta.img",
            )
        )
        build_info = archive.read("build-info.txt").decode()
        binary = archive.read("META-INF/com/google/android/update-binary").decode()
    assert "rom_type: originos" in build_info
    assert "OriginOS 7 for Galaxy A52s 5G" in binary
    assert cli.MAX_SYSTEM_PRODUCT_BYTES == 9_343_046_400


def test_patch_init_vmount_verify_replaces_exact_call(tmp_path):
    rootfs = tmp_path / "rootfs"
    init_path = rootfs / "system" / "bin" / "init"
    init_path.parent.mkdir(parents=True)
    original = bytes.fromhex("689D0694A70E009440008052E1031FAA")
    patched = bytes.fromhex("689D06941F2003D540008052E1031FAA")
    init_path.write_bytes(b"before" + original + b"after")
    ctx = make_ctx({"system": rootfs}, tmp_path)

    assert vivo._patch_init_vmount_verify(ctx)

    assert init_path.read_bytes() == b"before" + patched + b"after"


def test_patch_init_vfcheck_replaces_exact_branch(tmp_path):
    rootfs = tmp_path / "rootfs"
    init_path = rootfs / "system" / "bin" / "init"
    init_path.parent.mkdir(parents=True)
    original = bytes.fromhex("E027013700E4006FA86301D1C0F1FFB0")
    patched = bytes.fromhex("E0270137BA010014A86301D1C0F1FFB0")
    init_path.write_bytes(b"before" + original + b"after")
    ctx = make_ctx({"system": rootfs}, tmp_path)

    assert vivo._patch_init_vfcheck(ctx)

    assert init_path.read_bytes() == b"before" + patched + b"after"


def test_patch_vivo_f2fs_compress_fstab_converts_bne_to_b(tmp_path):
    rootfs = tmp_path / "rootfs"
    system = rootfs / "system"
    init_path = system / "bin" / "init"
    vold_path = system / "bin" / "vold"
    init_path.parent.mkdir(parents=True)
    vold_path.parent.mkdir(parents=True, exist_ok=True)
    prefix = bytes.fromhex("091d01531f01007229018a9a1f0009eb")
    suffix = bytes.fromhex("e20300aa1f0400b1")
    original = b",compress_cache\0" + prefix + bytes.fromhex("01420054") + suffix
    init_path.write_bytes(b"before" + original + b"after")
    untouched = b"before" + prefix + bytes.fromhex("01420054") + suffix + b"after"
    vold_path.write_bytes(untouched)
    ctx = make_ctx({"system": rootfs}, tmp_path)

    assert vivo._patch_vivo_f2fs_compress_fstab(ctx)

    patched = b",compress_cache\0" + prefix + bytes.fromhex("10020014") + suffix
    assert init_path.read_bytes() == b"before" + patched + b"after"
    assert vold_path.read_bytes() == untouched


def test_patch_vivo_battery_lowbat_tree_zeroes_bitpacked_flags(tmp_path):
    out_dir = tmp_path / "decoded"
    smali_dir = out_dir / "smali" / "com" / "android" / "server"
    smali_dir.mkdir(parents=True)
    path = smali_dir / "BatteryService.smali"
    body = ""
    for index, field in enumerate(("mLowBat", "mLastmodeflag", "mLastLowBat")):
        register = f"v{index}"
        body += (
            f"    and-int/lit8 {register}, {register}, 0x1\n"
            "\n"
            f"    iput {register}, p0, Lcom/android/server/BatteryService;->{field}:I\n"
            "\n"
        )
    path.write_text(body)

    assert vivo._patch_vivo_battery_lowbat_tree(str(out_dir)) == 3

    rewritten = path.read_text()
    for index, field in enumerate(("mLowBat", "mLastmodeflag", "mLastLowBat")):
        register = f"v{index}"
        assert (
            f"    const/4 {register}, 0x0\n"
            "\n"
            f"    iput {register}, p0, Lcom/android/server/BatteryService;->{field}:I"
            in rewritten
        )
    assert "and-int/lit8" not in rewritten


def test_audit_vivo_init_disables_bspconfigd(tmp_path):
    rootfs = tmp_path / "rootfs"
    rootfs.mkdir()
    (rootfs / "init.vivo.rc").write_text(
        "service bspconfigd /system/bin/bspconfig_tool\n"
        "    user root\n"
        "    oneshot\n"
        "\n"
        "on boot\n"
        "    start bspconfigd\n"
    )
    ctx = make_ctx({"system": rootfs}, tmp_path)

    result = vivo._audit_vivo_init(ctx)

    text = (rootfs / "init.vivo.rc").read_text()
    service = text.split("on boot", 1)[0]
    assert "service bspconfigd /system/bin/bspconfig_tool\n    disabled\n" in service
    assert "    # start bspconfigd\n" in text
    assert "\n    start bspconfigd\n" not in text
    assert result["bspconfigd"] is True
