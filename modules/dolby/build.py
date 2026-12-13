"""Build the A52s ColorOS 17 Dolby Atmos music-preview module ZIP."""

import hashlib
import io
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from tools.fs.ext4 import Ext4Filesystem  # noqa: E402

UUID = "6ab06da4-c516-4611-8166-452799218539"
AUDIO_EFFECTS_SHA256 = "7dc84485903fb675a8713eef62908dda0d6804de2a220902456a5ad1374176fc"
MEDIA_CODECS_SHA256 = "565459158d89e61d73ece5578da696ccf15d38b7db4dbf661539a65e9bc3fcd8"
OUT_ZIP = ROOT / "out" / "A52s-ColorOS17-DolbyAtmos-v0.7.3.zip"


def overlay(source: bytes) -> bytes:
    if hashlib.sha256(source).hexdigest() != AUDIO_EFFECTS_SHA256:
        raise ValueError("Unexpected vendor audio configuration")
    edits = [
        (b"    </libraries>", b'        <library name="a52_dap" path="libswdap.so"/>\n'),
        (
            b"    </effects>",
            b'        <effect name="a52_dap" library="a52_dap" uuid="6ab06da4-c516-4611-8166-452799218539"/>\n',
        ),
    ]
    for mark, extra in edits:
        if source.count(mark) != 1:
            raise ValueError("Ambiguous audio configuration")
        source = source.replace(mark, extra + mark)
    data = source
    tree = ET.fromstring(data)
    if tree.find("{*}effects/{*}effect[@uuid='6ab06da4-c516-4611-8166-452799218539']") is None:
        raise ValueError("DAX not registered")
    return data


FEATURES_XML = (
    b"<oplus-config>\n"
    b'    <oplus-feature name="oplus.software.audio.dolby_support"/>\n'
    b'    <oplus-feature name="oplus.software.audio.audioeffect_support"/>\n'
    b"</oplus-config>\n"
)


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "A52Dax-base.apk"
        update = Path(tmp) / "A52Dax-update.apk"
        build = str(HERE / "bridge" / "build.sh")
        # The KSU-mounted base makes the package FLAG_SYSTEM; the /data/app
        # update (higher versionCode) survives umount and keeps
        # FLAG_UPDATED_SYSTEM_APP, so hidden APIs and resources keep working.
        subprocess.run([build, str(base), "16", "0.7.3-base"], check=True)
        subprocess.run([build, str(update)], check=True)
        base_bytes = base.read_bytes()
        update_bytes = update.read_bytes()
    with Ext4Filesystem(ROOT / "a52sxq_stock" / "bundle" / "vendor.img") as fs:
        buf = io.BytesIO()
        fs.write_file(fs.lookup("etc/audio_effects.xml"), buf)
        cbuf = io.BytesIO()
        fs.write_file(fs.lookup("etc/media_codecs_yupik_v1.xml"), cbuf)
    patched = overlay(buf.getvalue())
    codecs = cbuf.getvalue()
    if hashlib.sha256(codecs).hexdigest() != MEDIA_CODECS_SHA256:
        raise ValueError("Unexpected vendor media_codecs_yupik_v1.xml")
    if codecs.count(b"</MediaCodecs>") != 1:
        raise ValueError("Ambiguous media_codecs_yupik_v1.xml")
    codecs = codecs.replace(
        b"</MediaCodecs>",
        b'    <Include href="dax3_media_codecs_dolby_audio.xml" />\n</MediaCodecs>',
    )
    ET.fromstring(codecs)
    entries = [
        ("module.prop", (HERE / "module.prop").read_bytes()),
        ("customize.sh", (HERE / "customize.sh").read_bytes()),
        ("action.sh", (HERE / "action.sh").read_bytes()),
        ("system/vendor/etc/audio_effects.xml", patched),
        ("system/priv-app/A52Dax/A52Dax.apk", base_bytes),
        ("A52Dax-update.apk", update_bytes),
        ("uninstall.sh", (HERE / "uninstall.sh").read_bytes()),
        (
            "system/etc/permissions/privapp-permissions-a52dax.xml",
            b"<permissions>\n"
            b'    <privapp-permissions package="io.github.quxng.a52dax">\n'
            b'        <permission name="android.permission.MODIFY_AUDIO_ROUTING"/>\n'
            b"    </privapp-permissions>\n"
            b"</permissions>\n",
        ),
        ("system/system_ext/etc/permissions/oplus.system.features_a52dax.xml", FEATURES_XML),
        ("post-fs-data.sh", (HERE / "post-fs-data.sh").read_bytes()),
        ("service.sh", (HERE / "service.sh").read_bytes()),
        ("sepolicy.rule", (HERE / "sepolicy.rule").read_bytes()),
        (
            "system/system_ext/bin/a52sxq-dolby-c2-service",
            (HERE / "c2service" / "a52sxq-dolby-c2-service").read_bytes(),
        ),
        (
            "system/system_ext/etc/vintf/manifest/a52sxq_dolby_c2.xml",
            b'<manifest version="9.0" type="framework">\n'
            b'    <hal format="aidl">\n'
            b'        <name>android.hardware.media.c2</name>\n'
            b'        <version>2</version>\n'
            b'        <fqname>IComponentStore/default1</fqname>\n'
            b'    </hal>\n'
            b'</manifest>\n',
        ),
        (
            "system/vendor/etc/dax3_media_codecs_dolby_audio.xml",
            (ROOT / "a52sxq_stock" / "dolby_c2" / "etc" / "dax3_media_codecs_dolby_audio.xml").read_bytes(),
        ),
        ("system/vendor/etc/media_codecs_yupik_v1.xml", codecs),
        (
            "system/etc/sysconfig/a52dax.xml",
            b"<config>\n"
            b'    <allow-in-power-save package="io.github.quxng.a52dax"/>\n'
            b'    <hidden-api-whitelisted-app package="io.github.quxng.a52dax"/>\n'
            b"</config>\n",
        ),
    ]
    for lib in (
        "libcodec2_aidl_V2.so",
        "libcodec2_soft_eac3dec.so",
        "libcodec2_soft_ac4dec.so",
        "libcodec2_soft_common.so",
        "libdeccfg.so",
        "libprofileparamstorage.so",
        "libstagefright_foundation_vendor.so",
    ):
        entries.append(
            (
                "system/system_ext/lib64/dolby_c2/" + lib,
                (ROOT / "a52sxq_stock" / "dolby_c2" / "lib64" / lib).read_bytes(),
            )
        )
    # Our stub, not the stock A14 libSecC2ComponentStore.so.
    entries.append(
        (
            "system/system_ext/lib64/dolby_c2/libSecC2ComponentStore.so",
            (HERE / "c2service" / "libSecC2ComponentStore.so").read_bytes(),
        )
    )
    with zipfile.ZipFile(OUT_ZIP, "x", zipfile.ZIP_DEFLATED) as zf:
        for name, payload in entries:
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            mode = (
                0o100755
                if name.endswith(".sh") or name == "system/system_ext/bin/a52sxq-dolby-c2-service"
                else 0o100644
            )
            info.external_attr = mode << 16
            info.create_system = 3
            zf.writestr(info, payload)
    print(OUT_ZIP)


if __name__ == "__main__":
    main()
