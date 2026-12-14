"""Build a systemless A52s camera test module from the unpacked PKX110 donor."""

import argparse
import hashlib
import io
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DONOR = ROOT.parent / "mysticgsi/tmp/a52sxq_port/unpacked"
OUTPUT = ROOT / "out/A52s-ColorOS17-OplusCamera-PoC-v0.1.0.zip"
APP = "system/product/app/OplusCamera"
SDK = "com.oplus.camera.unit.sdk"
APK_SHA = "0bf5f4f1707b5d281d37cdaade434a65448a06b16842989a3c7868816fd53430"
SDK_SHA = "4834066c0cb3454e7949a0ceff3de529291396be9bd6bcf61e6f939dbc0637c2"
# The SDK can call System.loadLibrary even while initializing configuration.
# Scope JNI clients to this APK. Never add a process-wide HAL or linker override.
CLIENTS = {
    "libAPSClient-alog-jni.so": "b3c60f0d731c8ff4475a3053bc282c31a5ce97b59e72356974c6804abff00131",
    "libAPSClient-cmd-jni.so": "559cd5e9fc533cbce3cc3390cecad74127167daaf3e964e0cec424fcbc3eff9c",
    "libAPSClient-jni.so": "f108594528f2c191d2ce59165d20335415d87233fd1d681625897058e7414047",
}


def checked(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Unexpected donor version or corrupt input: {path}")
    return data


def add(zf, name, data):
    info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
    zf.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=3)


def build(donor, output):
    product = donor / "my_product"
    apk = checked(product / "app/OplusCamera/OplusCamera.apk", APK_SHA)
    jar = checked(product / f"product_overlay/framework/{SDK}.jar", SDK_SHA)
    # Register only the full SDK requested by the APK. The donor XML also
    # declares unrelated AndroidX, Oppo and adapter libraries with other clients.
    xml = (
        '<permissions>\n'
        f'    <library name="{SDK}" file="/product/framework/{SDK}.jar" />\n'
        '</permissions>\n'
    )
    files = {
        f"{APP}/OplusCamera.apk": apk,
        f"system/product/framework/{SDK}.jar": jar,
        "system/product/etc/permissions/a52sxq-oplus-camera.xml": xml.encode(),
    }
    # Preloaded system apps need their extracted JNI files next to the APK.
    with zipfile.ZipFile(io.BytesIO(apk)) as source:
        libs = {
            Path(n).name: source.read(n)
            for n in source.namelist()
            if n.startswith("lib/arm64-v8a/") and n.endswith(".so")
        }
    if len(libs) != 36 or libs.keys() & CLIENTS.keys():
        raise ValueError("Unexpected APK library layout")
    for name, digest in CLIENTS.items():
        libs[name] = checked(product / "lib64" / name, digest)
    for name, data in libs.items():
        if data[:6] != b"\x7fELF\x02\x01" or data[18:20] != b"\xb7\x00":
            raise ValueError(f"Expected AArch64 ELF: {name}")
        files[f"{APP}/lib/arm64/{name}"] = data

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / output.name
        with zipfile.ZipFile(stage, "w") as zf:
            for name in ("module.prop", "customize.sh", "action.sh"):
                add(zf, name, (HERE / name).read_bytes())
            checksums = []
            for name, data in sorted(files.items()):
                add(zf, name, data)
                checksums.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
            add(zf, "payload.sha256", "".join(checksums).encode())
        with zipfile.ZipFile(stage) as zf:
            bad = zf.testzip()
            if bad:
                raise ValueError(f"Failed ZIP integrity check: {bad}")
        stage.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--donor", type=Path, default=DONOR)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    build(args.donor, args.output)
    print(args.output)
