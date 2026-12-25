#!/usr/bin/env python3
"""Populate a52sxq_stock/ from a PixelOS 17 a52sxq OTA zip."""

import argparse
import hashlib
import os
import shutil
import sys

REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

EXPECTED_LIBDRM_SHA256 = (
    "9015fa473f0dacb629897c1ef5280c081c59d970240676a8b8cf1dcdf60ecf41"
)

BUNDLE_IMAGES = (
    "vendor",
    "odm",
    "boot",
    "dtbo",
    "vendor_boot",
    "vbmeta",
    "vbmeta_system",
)

UNPACK_PARTITIONS = ("system", "system_ext", "product", "vendor")

IMS_PRIV_APPS = ("ImsStack", "ImsMediaService", "Iwlan")
IMS_LIBS = (
    "libimsmedia.so",
    "libimsmedia_jni.so",
    "libimsstack.so",
    "libimscamera_jni.so",
    "libimsma.so",
    "libimsvideocodec.so",
)

FACE_LIBS = (
    "libmegface.so",
    "libFaceDetectCA.so",
    "libMegviiUnlock.so",
    "libMegviiUnlock-jni-1.2.so",
)


# 32-bit files 64-bit-only donors lack but the a52sxq vendor's audio, DRM, CAS
# and Codec2 services load: _ARM32_SYSTEM_LIBS in port/oplus.py plus everything
# those need in turn. Bionic itself is in the runtime APEX.
ARM32_LIBS = (
    "android.hardware.common-V2-ndk.so",
    "android.hardware.graphics.allocator-V2-ndk.so",
    "android.hardware.graphics.allocator@2.0.so",
    "android.hardware.graphics.allocator@3.0.so",
    "android.hardware.graphics.allocator@4.0.so",
    "android.hardware.graphics.common-V7-ndk.so",
    "android.hardware.graphics.common@1.0.so",
    "android.hardware.graphics.common@1.1.so",
    "android.hardware.graphics.common@1.2.so",
    "android.hardware.graphics.mapper@2.0.so",
    "android.hardware.graphics.mapper@2.1.so",
    "android.hardware.graphics.mapper@3.0.so",
    "android.hardware.graphics.mapper@4.0.so",
    "libaconfig_storage_read_api_cc.so",
    "libapexsupport.so",
    "libbase.so",
    "libbinder.so",
    "libbinder_ndk.so",
    "libc++.so",
    "libcutils.so",
    "libgralloctypes.so",
    "libhidlbase.so",
    "liblog.so",
    "libnativewindow.so",
    "libsync.so",
    "libui.so",
    "libutils.so",
    "libvndksupport.so",
)


def _copy_file(src: str, dst: str) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    os.chmod(dst, 0o644)


def _copy_tree(src: str, dst: str) -> None:
    if os.path.exists(dst):
        shutil.rmtree(dst)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copytree(src, dst, symlinks=True)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _find_first(roots: list[str], rel_paths: tuple[str, ...]) -> str | None:
    for root in roots:
        if not root:
            continue
        for rel in rel_paths:
            candidate = os.path.join(root, rel)
            if os.path.isfile(candidate) or os.path.isdir(candidate):
                return candidate
    return None


def _resolve_system_roots(unpacked: dict[str, str]) -> dict[str, str | None]:
    sys_dir = unpacked.get("system")
    sys_root = None
    if sys_dir:
        nested = os.path.join(sys_dir, "system")
        sys_root = nested if os.path.isdir(nested) else sys_dir

    sys_ext = unpacked.get("system_ext")
    if not sys_ext and sys_root:
        candidate = os.path.join(sys_root, "system_ext")
        if os.path.isdir(candidate):
            sys_ext = candidate

    return {
        "system": sys_root,
        "system_ext": sys_ext,
        "product": unpacked.get("product"),
        "vendor": unpacked.get("vendor"),
    }


def _copy_ims(system_ext: str | None, out_dir: str) -> list[str]:
    copied: list[str] = []
    if not system_ext or not os.path.isdir(system_ext):
        print("WARNING: system_ext not found; skipping ims/")
        return copied

    dst_root = os.path.join(out_dir, "ims", "system_ext")
    for app in IMS_PRIV_APPS:
        src = os.path.join(system_ext, "priv-app", app)
        if os.path.isdir(src):
            _copy_tree(src, os.path.join(dst_root, "priv-app", app))
            copied.append(f"ims/system_ext/priv-app/{app}")

    for lib_dir in ("lib64", "lib"):
        src_dir = os.path.join(system_ext, lib_dir)
        if not os.path.isdir(src_dir):
            continue
        for lib in IMS_LIBS:
            src = os.path.join(src_dir, lib)
            if os.path.isfile(src):
                _copy_file(src, os.path.join(dst_root, lib_dir, lib))
                copied.append(f"ims/system_ext/{lib_dir}/{lib}")

    etc_dir = os.path.join(system_ext, "etc")
    for sub in ("permissions", "sysconfig"):
        sub_dir = os.path.join(etc_dir, sub)
        if not os.path.isdir(sub_dir):
            continue
        for name in sorted(os.listdir(sub_dir)):
            low = name.lower()
            if any(k in low for k in ("imsstack", "imsmedia", "iwlan")):
                src = os.path.join(sub_dir, name)
                if os.path.isfile(src):
                    _copy_file(src, os.path.join(dst_root, "etc", sub, name))
                    copied.append(f"ims/system_ext/etc/{sub}/{name}")

    return copied


def _extract_nfc_from_apex(
    roots: dict[str, str | None], work_dir: str
) -> str | None:
    """Unpack com.android.nfcservices.(c)apex if present and return its dir."""
    import zipfile
    import port

    search = [roots["system"], roots["system_ext"], roots["product"]]
    apex = _find_first(
        search,
        (
            os.path.join("apex", "com.android.nfcservices.capex"),
            os.path.join("apex", "com.android.nfcservices.apex"),
        ),
    )
    if not apex:
        return None

    apex_work = os.path.join(work_dir, "nfc_apex")
    apex_out = os.path.join(apex_work, "payload")
    shutil.rmtree(apex_work, ignore_errors=True)
    os.makedirs(apex_work, exist_ok=True)

    inner_zip = apex
    with zipfile.ZipFile(apex) as zf:
        if "original_apex" in zf.namelist():
            inner_zip = zf.extract("original_apex", apex_work)
    with zipfile.ZipFile(inner_zip) as zf:
        if "apex_payload.img" not in zf.namelist():
            return None
        payload_img = zf.extract("apex_payload.img", apex_work)

    fs_type = port.detect_filesystem(payload_img)
    if port.unpack_filesystem(payload_img, apex_out, fs_type=fs_type) != 0:
        return None
    return apex_out


def _copy_nfc(
    roots: dict[str, str | None], out_dir: str, work_dir: str
) -> list[str]:
    copied: list[str] = []
    search = [roots["system"], roots["system_ext"], roots["product"]]
    nfc_out = os.path.join(out_dir, "nfc")
    apex_dir: str | None = None

    apk = _find_first(
        search,
        (os.path.join("priv-app", "NfcNci", "NfcNci.apk"),),
    )
    if not apk:
        apex_dir = _extract_nfc_from_apex(roots, work_dir)
        if apex_dir:
            search.append(apex_dir)
            priv_app = os.path.join(apex_dir, "priv-app")
            if os.path.isdir(priv_app):
                for entry in sorted(os.listdir(priv_app)):
                    if entry.startswith("NfcNci"):
                        candidate = os.path.join(priv_app, entry)
                        for f in sorted(os.listdir(candidate)):
                            if f.endswith(".apk"):
                                apk = os.path.join(candidate, f)
                                break
                    if apk:
                        break
    if apk:
        _copy_file(apk, os.path.join(nfc_out, "priv-app", "NfcNci", "NfcNci.apk"))
        copied.append("nfc/priv-app/NfcNci/NfcNci.apk")

    for lib in ("libnfc_nci_jni.so", "libnfc-nci.so"):
        src = _find_first(
            search,
            (
                os.path.join("lib64", lib),
                os.path.join("priv-app", "NfcNci", "lib", "arm64", lib),
            ),
        )
        if src:
            _copy_file(src, os.path.join(nfc_out, "lib64", lib))
            copied.append(f"nfc/lib64/{lib}")

    for rel in (
        os.path.join("etc", "permissions", "com.android.nfc.xml"),
        os.path.join(
            "etc", "sysconfig", "preinstalled-packages-com.android.nfc.xml"
        ),
    ):
        src = _find_first(search, (rel,))
        if src:
            _copy_file(src, os.path.join(nfc_out, rel))
            copied.append(f"nfc/{rel}")

    return copied


def _copy_camera(roots: dict[str, str | None], out_dir: str) -> list[str]:
    copied: list[str] = []
    search = [roots["product"], roots["system_ext"], roots["system"]]
    for apk in ("Aperture.apk", "ApertureLensLauncher.apk"):
        name = apk[:-4]
        src = _find_first(
            search,
            (
                os.path.join("app", name, apk),
                os.path.join("priv-app", name, apk),
            ),
        )
        if src:
            _copy_file(src, os.path.join(out_dir, "camera", apk))
            copied.append(f"camera/{apk}")
    return copied


def _copy_face(roots: dict[str, str | None], out_dir: str) -> list[str]:
    copied: list[str] = []
    search = [roots["system_ext"], roots["system"], roots["product"]]
    face_out = os.path.join(out_dir, "face")

    apk = _find_first(
        search,
        (
            os.path.join("priv-app", "ParanoidSense", "ParanoidSense.apk"),
            os.path.join("app", "ParanoidSense", "ParanoidSense.apk"),
        ),
    )
    if apk:
        _copy_file(apk, os.path.join(face_out, "ParanoidSense.apk"))
        copied.append("face/ParanoidSense.apk")

    for lib in FACE_LIBS:
        src = _find_first(
            search,
            (
                os.path.join("lib64", lib),
                os.path.join("priv-app", "ParanoidSense", "lib", "arm64", lib),
            ),
        )
        if src:
            _copy_file(src, os.path.join(face_out, lib))
            copied.append(f"face/{lib}")

    return copied


def _copy_arm32_vendor_hal(system: str | None, out_dir: str) -> list[str]:
    """Collects the 32-bit runtime installed on 64-bit-only donors."""
    if not system:
        return []
    files = [os.path.join("apex", "com.android.runtime.apex")]
    files += [os.path.join("lib", name) for name in ARM32_LIBS]
    linker = os.path.join(system, "bin", "linker")
    missing = [f for f in files if not os.path.isfile(os.path.join(system, f))]
    if not os.path.lexists(linker):
        missing.append(os.path.join("bin", "linker"))
    if missing:
        print(
            "WARNING: no arm32_vendor_hal/, 64-bit-only donors won't build; "
            "missing from system: " + ", ".join(missing)
        )
        return []

    dst = os.path.join(out_dir, "arm32_vendor_hal", "system")
    for name in files:
        _copy_file(os.path.join(system, name), os.path.join(dst, name))
    dst_linker = os.path.join(dst, "bin", "linker")
    os.makedirs(os.path.dirname(dst_linker), exist_ok=True)
    if os.path.lexists(dst_linker):
        os.remove(dst_linker)
    os.symlink("/apex/com.android.runtime/bin/linker", dst_linker)
    return ["arm32_vendor_hal/system"]


def _copy_bundle(raw_imgs: str, out_dir: str) -> list[str]:
    copied: list[str] = []
    bundle_dir = os.path.join(out_dir, "bundle")
    for name in BUNDLE_IMAGES:
        src = os.path.join(raw_imgs, f"{name}.img")
        if os.path.isfile(src):
            _copy_file(src, os.path.join(bundle_dir, f"{name}.img"))
            copied.append(f"bundle/{name}.img")
    return copied


def _check_libdrm(vendor_dir: str | None) -> None:
    if not vendor_dir:
        return
    libdrm = os.path.join(vendor_dir, "lib64", "libdrm.so")
    if not os.path.isfile(libdrm):
        print("NOTE: vendor/lib64/libdrm.so not found in unpacked vendor")
        return
    digest = _sha256(libdrm)
    if digest == EXPECTED_LIBDRM_SHA256:
        print(f"OK: vendor/lib64/libdrm.so matches FOD hook ({digest[:12]}...)")
    else:
        print(
            "WARNING: vendor/lib64/libdrm.so hash mismatch!\n"
            f"  got:      {digest}\n"
            f"  expected: {EXPECTED_LIBDRM_SHA256}"
        )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Populate a52sxq_stock/ from a PixelOS 17 a52sxq OTA zip"
    )
    parser.add_argument("ota_zip", help="PixelOS 17 OTA zip path")
    parser.add_argument(
        "--out",
        default=os.path.join(REPO_ROOT, "a52sxq_stock"),
        help="output directory (default: ./a52sxq_stock)",
    )
    parser.add_argument(
        "--work-dir",
        default=os.path.join(REPO_ROOT, "tmp", "extract_stock"),
        help="temporary extraction directory (default: ./tmp/extract_stock)",
    )
    parser.add_argument(
        "--no-bundle",
        action="store_true",
        help="skip copying vendor/odm/boot/dtbo/vendor_boot/vbmeta* to bundle/",
    )
    parser.add_argument(
        "--keep-work",
        action="store_true",
        help="keep temporary extraction directory after finishing",
    )
    args = parser.parse_args(argv)

    if not os.path.isfile(args.ota_zip):
        parser.error(f"OTA zip not found: {args.ota_zip}")

    import port

    raw_imgs = os.path.join(args.work_dir, "raw_imgs")
    unpacked_root = os.path.join(args.work_dir, "unpacked")
    shutil.rmtree(raw_imgs, ignore_errors=True)
    shutil.rmtree(unpacked_root, ignore_errors=True)
    os.makedirs(raw_imgs, exist_ok=True)
    os.makedirs(unpacked_root, exist_ok=True)

    targets = list(dict.fromkeys(UNPACK_PARTITIONS + BUNDLE_IMAGES))
    print(f"Extracting partitions from {os.path.basename(args.ota_zip)}...")
    rc = port.extract_firmware(
        archive_path=args.ota_zip,
        output_dir=raw_imgs,
        target_partitions=targets,
        logger=lambda m: print(m, flush=True),
    )
    if rc != 0:
        print("Error: firmware extraction failed", file=sys.stderr)
        return 1

    unpacked: dict[str, str] = {}
    for name in UNPACK_PARTITIONS:
        img = os.path.join(raw_imgs, f"{name}.img")
        if not os.path.isfile(img):
            continue
        fs_type = port.detect_filesystem(img)
        dst = os.path.join(unpacked_root, name)
        print(f"Unpacking {name}.img ({fs_type})...")
        if port.unpack_filesystem(
            img, dst, fs_type=fs_type, logger=lambda m: print(m, flush=True)
        ) != 0:
            print(f"WARNING: failed to unpack {name}.img", file=sys.stderr)
            continue
        unpacked[name] = dst

    roots = _resolve_system_roots(unpacked)
    os.makedirs(args.out, exist_ok=True)

    copied: list[str] = []
    copied.extend(_copy_ims(roots["system_ext"], args.out))
    copied.extend(_copy_nfc(roots, args.out, args.work_dir))
    copied.extend(_copy_camera(roots, args.out))
    copied.extend(_copy_face(roots, args.out))
    copied.extend(_copy_arm32_vendor_hal(roots["system"], args.out))
    if not args.no_bundle:
        copied.extend(_copy_bundle(raw_imgs, args.out))

    print("\n=== Summary ===")
    print(f"Output: {args.out}")
    print(f"Copied {len(copied)} item(s):")
    for item in copied:
        print(f"  - {item}")

    _check_libdrm(roots["vendor"])

    if not args.keep_work:
        shutil.rmtree(args.work_dir, ignore_errors=True)

    print("Done!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
