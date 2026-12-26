"""Galaxy A52s 5G hardware fixes that more than one ROM uses.

ROM-specific modules (oplus, xiaomi, huawei, vivo) import from here; this
module imports none of them.
"""

import glob
import xml.etree.ElementTree as ET
import io
import os
import re
import shutil
import struct
import tempfile
import zipfile
from collections.abc import Iterable
from port.core import fsops
from port.fs import unpack_filesystem
from port.fs.ext4 import Ext4Error, Ext4Filesystem
from port.core.binary import hexpatch, patch_elf_symbol
from port.core.context import PatchContext


ARM32_VENDOR_HAL_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "a52sxq_stock",
    "arm32_vendor_hal",
)


# What the 32-bit vendor audio/DRM/CAS/Codec2 services load from the system
# side (DT_NEEDED closure over the bundled vendor.img); bionic comes from the
# runtime APEX, through the _BIONIC_LIBS links.
_ARM32_SYSTEM_LIBS = (
    "libapexsupport.so",
    "libbinder_ndk.so",
    "liblog.so",
    "libnativewindow.so",
    "libsync.so",
    "libvndksupport.so",
)


_ARM32_RUNTIME_FILES = (
    "bin/linker",
    "bin/linker64",
    "lib/bionic/libc.so",
    "lib/bionic/libdl.so",
    "lib/bionic/libdl_android.so",
    "lib/bionic/libm.so",
    "lib64/bionic/libc.so",
)


# The vendor linker namespace looks bionic up in /system/lib, never in the APEX.
_BIONIC_LIBS = ("libc.so", "libdl.so", "libdl_android.so", "libm.so")


def _install_arm32_vendor_hal(ctx: PatchContext) -> bool:
    """Gives 64-bit-only donors the 32-bit runtime the a52sxq vendor needs.

    The vendor's audio HAL is a 32-bit program. Without /system/bin/linker it
    exits with 127, audioserver never registers and system_server is killed by
    its watchdog on the boot animation, so missing files abort the build.
    """
    if not ctx.is_64bit_only:
        return False

    source = os.path.join(ARM32_VENDOR_HAL_DIR, "system")
    runtime_apex = os.path.join(source, "apex", "com.android.runtime.apex")
    linker = os.path.join(source, "bin", "linker")
    lib_dir = os.path.join(source, "lib")
    missing = [
        path
        for path in (
            runtime_apex,
            linker,
            *(os.path.join(lib_dir, name) for name in _ARM32_SYSTEM_LIBS),
        )
        if not os.path.lexists(path)
    ]
    if missing:
        raise RuntimeError(
            "64-bit-only donor: the a52sxq vendor needs a 32-bit runtime to "
            "boot, missing: " + ", ".join(missing)
        )

    with tempfile.TemporaryDirectory(prefix="a52sxq_arm32_") as tmp:
        payload = os.path.join(tmp, "apex_payload.img")
        found = (
            _extract_files_from_apex_payload(
                payload, _ARM32_RUNTIME_FILES, os.path.join(tmp, "out")
            )
            if _extract_tethering_apex_payload(runtime_apex, payload)
            else {}
        )
    absent = [name for name in _ARM32_RUNTIME_FILES if name not in found]
    if absent:
        raise RuntimeError(
            f"{runtime_apex} is not a 32+64-bit runtime APEX, missing: "
            + ", ".join(absent)
        )

    system = ctx.system_root()
    apex_dir = os.path.join(system, "apex")
    os.makedirs(apex_dir, exist_ok=True)
    for name in os.listdir(apex_dir):
        if name.startswith("com.android.runtime"):
            fsops.rmrf(os.path.join(apex_dir, name))
    dst_apex = os.path.join(apex_dir, "com.android.runtime.apex")
    fsops.copy_file(runtime_apex, dst_apex)
    os.chmod(dst_apex, 0o644)

    dst_linker = os.path.join(system, "bin", "linker")
    os.makedirs(os.path.dirname(dst_linker), exist_ok=True)
    fsops.rmrf(dst_linker)
    fsops.symlink("/apex/com.android.runtime/bin/linker", dst_linker)

    # Only /system/lib: the donor's own lib64 must stay untouched.
    dst_lib = os.path.join(system, "lib")
    shutil.copytree(lib_dir, dst_lib, symlinks=True, dirs_exist_ok=True)
    for root, _, files in os.walk(lib_dir):
        for name in files:
            dst = os.path.join(
                dst_lib, os.path.relpath(os.path.join(root, name), lib_dir)
            )
            if not os.path.islink(dst):
                os.chmod(dst, 0o644)
    for name in _BIONIC_LIBS:
        dst = os.path.join(dst_lib, name)
        fsops.rmrf(dst)
        fsops.symlink(f"/apex/com.android.runtime/lib/bionic/{name}", dst)
    ctx.log("Installed 32-bit vendor HAL runtime for 64-bit-only donor")
    return True


def _ensure_zygote_and_mediaserver(ctx: PatchContext) -> None:
    system = ctx.system_root()
    init_hw = os.path.join(system, "etc", "init", "hw")
    z64 = os.path.join(init_hw, "init.zygote64.rc")
    z64_32 = os.path.join(init_hw, "init.zygote64_32.rc")
    if os.path.isfile(z64) and not os.path.exists(z64_32):
        fsops.copy_file(z64, z64_32)

    ms64 = os.path.join(system, "bin", "mediaserver64")
    ms = os.path.join(system, "bin", "mediaserver")
    if os.path.isfile(ms64) and not os.path.lexists(ms):
        fsops.symlink("/system/bin/mediaserver64", ms)


# Kernel 5.4 (Samsung Galaxy A52s 5G / a52sxq) compatibility patches for
# Android 17 com.android.tethering APEX binaries. They retain all real BPF/BTF
# feature checks while bypassing only hardcoded newer-kernel version gates and
# the bind-mount st_dev rejection.
_A52SXQ_BPF_HEXPATCHES = {
    "bin/netbpfload": (
        "bin/netbpfload_a52sxq",
        0o755,
        (
            # Skip fstat().st_dev check (bind-mounted from /system).
            (
                "258340f99f0005eb41210054e11b40f93ffc00f1",
                "258340f99f0005eb1f2003d5e11b40f93ffc00f1",
            ),
            # Override parsed uname kver to 0x050a00ef (5.10.239) so netbpfload
            # loads the 5.8/5.10 BPF maps & progs backported in a52sxq's 5.4.302 kernel.
            (
                (
                    "081d08530841092ba2280054e90b40b90801092b62280054",
                    "081d08530841092ba2280054e81d805248a1a0721f2003d5",
                ),
                (
                    "081d08530841092b62280054e90b40b90801092b22280054",
                    "081d08530841092b62280054e81d805248a1a0721f2003d5",
                ),
            ),
        ),
        None,
    ),
    "lib64/libnetd_updatable.so": (
        "lib64/libnetd_updatable_a52sxq.so",
        0o644,
        (
            # Override both uname kver sites to 0x050a00ef (5.10.239) so netd1shot
            # matches netbpfload and attaches all loaded BPF programs cleanly.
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
            (
                "083d10530861090be90740b90801090b",
                "e81d805248a1a072e90740b91f2003d5",
            ),
        ),
        None,
    ),
    "lib64/libservice-connectivity.so": (
        "lib64/libservice-connectivity_a52sxq.so",
        0o644,
        (
            # Override all uname kver sites to 0x050a00ef (5.10.239).
            (
                "083d10530861090be90b40b9a0c2843ca08201ad0801090b",
                "e81d805248a1a072e90b40b9a0c2843ca08201ad1f2003d5",
            ),
            (
                "083d10530861090be90b40b960c2843c608201ad0801090b",
                "e81d805248a1a072e90b40b960c2843c608201ad1f2003d5",
            ),
            (
                "083d10530861090be90740b90801090b",
                "e81d805248a1a072e90740b91f2003d5",
            ),
        ),
        None,
    ),
}


def _extract_files_from_apex_payload(
    payload_img: str, rel_paths: Iterable[str], out_dir: str
) -> dict[str, str]:
    rel_paths = tuple(rel_paths)
    extracted: dict[str, str] = {}

    def copy_out(src_path: str, rel_path: str) -> None:
        dst_path = os.path.join(out_dir, rel_path)
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        fsops.copy_file(src_path, dst_path)
        extracted[rel_path] = dst_path

    try:
        with Ext4Filesystem(payload_img) as ext4:
            for rel_path in rel_paths:
                inode = ext4.lookup(rel_path)
                if not inode or not inode.is_file:
                    continue
                dst_path = os.path.join(out_dir, rel_path)
                os.makedirs(os.path.dirname(dst_path), exist_ok=True)
                with open(dst_path, "wb") as out_f:
                    ext4.write_file(inode, out_f)
                extracted[rel_path] = dst_path
        if len(extracted) == len(rel_paths):
            return extracted
    except (OSError, Ext4Error):
        extracted.clear()

    unpack_dir = os.path.join(out_dir, "_apex_payload_unpack")
    if (
        unpack_filesystem(payload_img, unpack_dir, logger=lambda message: None)
        != 0
    ):
        return extracted

    for rel_path in rel_paths:
        if rel_path in extracted:
            continue
        for root in (unpack_dir, os.path.join(unpack_dir, "apex_payload")):
            src_path = os.path.join(root, rel_path)
            if os.path.isfile(src_path):
                copy_out(src_path, rel_path)
                break
    return extracted


def _extract_tethering_apex_payload(apex_path: str, out_img: str) -> bool:
    try:
        with zipfile.ZipFile(apex_path, "r") as zf:
            names = set(zf.namelist())
            if "apex_payload.img" in names:
                with (
                    zf.open("apex_payload.img") as src,
                    open(out_img, "wb") as dst,
                ):
                    dst.write(src.read())
                return True
            if "original_apex" in names:
                with zipfile.ZipFile(
                    io.BytesIO(zf.read("original_apex")), "r"
                ) as inner:
                    if "apex_payload.img" not in inner.namelist():
                        return False
                    with (
                        inner.open("apex_payload.img") as src,
                        open(out_img, "wb") as dst,
                    ):
                        dst.write(src.read())
                    return True
    except (OSError, zipfile.BadZipFile):
        return False
    return False


def _patch_bluetooth_ldac(ctx: PatchContext) -> None:
    path = os.path.join(ctx.system_root(), "lib64", "libbluetooth_jni.so")
    if not os.path.isfile(path):
        return
    original = "e8334039680000340804403968021837"
    patched = "e8334039150000140804403968021837"
    try:
        with open(path, "rb") as f:
            if bytes.fromhex(original) not in f.read():
                return
    except OSError:
        return
    hexpatch(ctx, path, original, patched)
    ctx.log("Patched libbluetooth_jni.so to enable LDAC support")


def _resolve_bcond_drift(
    raw: bytes, old_hex: str, new_hex: str
) -> tuple[str, str] | None:
    """Match an AArch64 patch even if its b.cond targets moved.

    A rebuilt binary keeps the instructions but shifts branch distances, so
    ignore the imm19 of B.cond words. Returns the (old, new) hex carrying the
    binary's real branches, or None unless exactly one place matches.
    """
    old, new = bytes.fromhex(old_hex), bytes.fromhex(new_hex)
    if old in raw:
        return old_hex, new_hex

    def is_bcond(word: bytes) -> bool:
        return word[3] == 0x54 and not word[0] & 0x10

    words = [old[i : i + 4] for i in range(0, len(old), 4)]
    pattern = b"".join(
        b"[" + re.escape(bytes(b << 5 | w[0] & 0x1F for b in range(8))) + b"]"
        rb"[\x00-\xff]{2}\x54"
        if is_bcond(w)
        else re.escape(w)
        for w in words
    )
    hits = [
        m.start()
        for m in re.finditer(b"(?=" + pattern + b")", raw)
        if m.start() % 4 == 0
    ]
    if len(hits) != 1:
        return None

    found = raw[hits[0] : hits[0] + len(old)]
    patched = bytearray(new)
    for i, word in enumerate(words):
        if is_bcond(word) and new[i * 4 : i * 4 + 4] == word:
            patched[i * 4 : i * 4 + 4] = found[i * 4 : i * 4 + 4]
    return found.hex(), patched.hex()


def _prepare_a52sxq_bpf_compat(ctx: PatchContext) -> bool:
    """Stages the 5.4 BPF shims; False if any is missing (5.4 won't boot)."""
    system = ctx.system_root()
    apex_dir = os.path.join(system, "apex")
    candidates = sorted(
        glob.glob(os.path.join(apex_dir, "*android.tethering*.apex"))
        + glob.glob(os.path.join(apex_dir, "*android.tethering*.capex"))
    )
    if not candidates:
        ctx.log("a52sxq BPF: no tethering APEX found")
        return False

    staged = 0

    with tempfile.TemporaryDirectory(prefix="a52sxq_bpf_") as tmp:
        payload_img = os.path.join(tmp, "apex_payload.img")
        if not _extract_tethering_apex_payload(candidates[0], payload_img):
            ctx.log("a52sxq BPF: unable to extract tethering apex_payload.img")
            return False

        extract_dir = os.path.join(tmp, "extracted")
        extracted = _extract_files_from_apex_payload(
            payload_img, _A52SXQ_BPF_HEXPATCHES.keys(), extract_dir
        )
        for apex_rel, (
            sys_rel,
            mode,
            patches,
            stub_sym,
        ) in _A52SXQ_BPF_HEXPATCHES.items():
            src_path = extracted.get(apex_rel)
            if not src_path:
                ctx.log(
                    f"a52sxq BPF: {apex_rel} not found in tethering payload"
                )
                continue

            with open(src_path, "rb") as f:
                raw = f.read()
            resolved = []
            for patch_item in patches:
                # An entry is one (old, new) pair or a tuple of variants.
                variants = (
                    (patch_item,) if isinstance(patch_item[0], str) else patch_item
                )
                resolved.append(
                    next(
                        filter(None, (_resolve_bcond_drift(raw, *v) for v in variants)),
                        None,
                    )
                )
            if None in resolved:
                ctx.log(
                    f"a52sxq BPF: {apex_rel} pattern did not match; "
                    f"leaving {sys_rel} unstaged"
                )
                continue

            for old_hex, new_hex in resolved:
                hexpatch(ctx, src_path, old_hex, new_hex)
            if stub_sym and not patch_elf_symbol(
                ctx, src_path, stub_sym, "00008052c0035fd6"
            ):
                ctx.log(
                    f"a52sxq BPF: {stub_sym} not found in {apex_rel}; "
                    f"leaving {sys_rel} unstaged"
                )
                continue

            dst_path = os.path.join(system, sys_rel)
            os.makedirs(os.path.dirname(dst_path), exist_ok=True)
            fsops.copy_file(src_path, dst_path)
            os.chmod(dst_path, mode)
            ctx.log(f"a52sxq BPF: staged {sys_rel}")
            staged += 1

    return staged == len(_A52SXQ_BPF_HEXPATCHES)


def _ensure_llndk_camera_metadata(ctx: PatchContext) -> None:
    llndk = os.path.join(ctx.system_root(), "etc", "llndk.libraries.txt")
    if not os.path.isfile(llndk):
        return
    try:
        with open(llndk, "r", encoding="utf-8", errors="ignore") as f:
            lines = [line.strip() for line in f]
    except OSError:
        return
    if "libcamera_metadata.so" not in lines:
        ctx.log("Adding libcamera_metadata.so to llndk.libraries.txt")
        fsops.append_text(llndk, "libcamera_metadata.so")


def _find_smali(root: str, suffix: str) -> str | None:
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            if full.endswith(suffix):
                return full
    return None


def _method_block(
    text: str, signature: str
) -> tuple[re.Match[str] | None, re.Pattern[str]]:
    pat = re.compile(
        rf"^(\.method [^\n]*{re.escape(signature)}\n)"
        r".*?"
        r"^\.end method",
        re.M | re.S,
    )
    return pat.search(text), pat


def _replace_method_body(
    text: str, signature: str, body: str
) -> tuple[str, bool]:
    match, pat = _method_block(text, signature)
    if not match:
        return text, False

    def repl(m: re.Match[str]) -> str:
        return m.group(1) + body + "\n.end method"

    return pat.sub(repl, text, count=1), True


def _remove_stale_profiles(jar_path: str) -> None:
    fsops.rmrf(f"{jar_path}.prof")


_SIGNATURE_ALLOWLIST_PACKAGES = (
    "com.android.nfc",
    "com.android.imsstack",
    "com.android.telephony.imsmedia",
    "com.google.android.iwlan",
    "co.aospa.sense",
)


def _patch_signature_permission_allowlist(out_dir: str) -> bool:
    policy = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "permission",
            "access",
            "permission",
            "AppIdPermissionPolicy.smali",
        ),
    )
    if not policy:
        return False
    with open(policy, "r") as f:
        text = f.read()
    if ":cond_a52_sig_allow" in text:
        return False

    method_re = re.compile(
        r"(\.method private final shouldGrantPermissionBySignature\("
        r"Lcom/android/server/permission/access/MutateStateScope;"
        r"Lcom/android/server/pm/pkg/PackageState;"
        r"Lcom/android/server/permission/access/permission/Permission;\)Z\n"
        r"    \.locals \d+\n)"
    )
    match = method_re.search(text)
    if not match:
        return False

    lines = [
        "",
        "    invoke-interface/range {p2 .. p2}, Lcom/android/server/pm/pkg/PackageState;->isSystem()Z",
        "",
        "    move-result v1",
        "",
        "    if-eqz v1, :cond_a52_sig_orig",
        "",
        "    invoke-interface/range {p2 .. p2}, Lcom/android/server/pm/pkg/PackageState;->getPackageName()Ljava/lang/String;",
        "",
        "    move-result-object v1",
        "",
    ]
    for package in _SIGNATURE_ALLOWLIST_PACKAGES:
        lines += [
            f'    const-string v2, "{package}"',
            "",
            "    invoke-virtual {v2, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z",
            "",
            "    move-result v2",
            "",
            "    if-nez v2, :cond_a52_sig_allow",
            "",
        ]
    lines += [
        "    goto :cond_a52_sig_orig",
        "",
        "    :cond_a52_sig_allow",
        "    const/4 v1, 0x1",
        "",
        "    return v1",
        "",
        "    :cond_a52_sig_orig",
    ]
    injection = "\n".join(lines) + "\n"

    new_text = text[: match.end(1)] + injection + text[match.end(1) :]
    with open(policy, "w") as f:
        f.write(new_text)
    return True


def _install_a52sxq_ims_and_nfc(
    ctx: PatchContext, stock_root: str | None = None
) -> None:
    if stock_root is None:
        stock_root = os.path.abspath(
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "a52sxq_stock"
            )
        )
    system = ctx.system_root()

    def stage(source: str, target: str) -> None:
        fsops.copy_file(source, target)
        os.chmod(target, 0o644)

    ims_root = os.path.join(stock_root, "ims", "system_ext")
    system_ext = ctx.partition_dirs.get("system_ext")
    if os.path.isdir(ims_root) and system_ext:
        for dirpath, _dirnames, filenames in os.walk(ims_root):
            rel_dir = os.path.relpath(dirpath, ims_root)
            for filename in filenames:
                source = os.path.join(dirpath, filename)
                target = os.path.normpath(
                    os.path.join(system_ext, rel_dir, filename)
                )
                stage(source, target)
        ctx.log(
            "Installed a52sxq IMS stack (ImsStack, ImsMediaService, Iwlan)"
        )

    # Honor ships an extended INfcAdapter and its matching JNI libraries.
    if ctx.rom_type == "magicos":
        return

    nfc_apk = os.path.join(
        stock_root, "nfc", "priv-app", "NfcNci", "NfcNci.apk"
    )
    if os.path.isfile(nfc_apk):
        for root in {system, system_ext} - {None}:
            fsops.rmrf(os.path.join(root, "priv-app", "NfcNci"))

        nfc_root = os.path.join(stock_root, "nfc")
        target_dir = os.path.join(system, "priv-app", "NfcNci")
        stage(nfc_apk, os.path.join(target_dir, "NfcNci.apk"))

        for lib in ("libnfc_nci_jni.so", "libnfc-nci.so"):
            source = os.path.join(nfc_root, "lib64", lib)
            if os.path.isfile(source):
                stage(
                    source,
                    os.path.join(target_dir, "lib", "arm64", lib),
                )
                stage(source, os.path.join(system, "lib64", lib))

        for rel in (
            os.path.join("etc", "permissions", "com.android.nfc.xml"),
            os.path.join(
                "etc",
                "sysconfig",
                "preinstalled-packages-com.android.nfc.xml",
            ),
        ):
            source = os.path.join(nfc_root, rel)
            if os.path.isfile(source):
                stage(source, os.path.join(system, rel))

        ctx.log("Installed AOSP Android 17 NfcNci for a52sxq")


_MEGVII_SETPRIO_PROLOGUE = bytes.fromhex("f44fbea9fd7b01a9fd430091f303002a")


_ARM64_MOV_W0_MINUS_10 = bytes.fromhex("20018012")


_ARM64_MOV_W0_ZERO = bytes.fromhex("00008052")


def _patch_megvii_thread_priority(data: bytes) -> bytes:
    """Run the Megvii face workers at nice 0 instead of -10.

    libMegviiUnlock passes -10 to its set-priority helper (gettid +
    setpriority) for every mgu_detect / mgu_extract / mgu_compare worker. At
    -10 the nine workers preempt SystemUI and the launcher, and because face
    auth starts the moment the screen wakes they land right on top of the
    AOD -> lock screen -> home animation. Face auth still starts immediately;
    only its priority drops to that of a normal app thread.
    """
    out = bytearray(data)
    matches = []
    pos = data.find(_ARM64_MOV_W0_MINUS_10)
    while pos != -1:
        if pos % 4 == 0 and pos + 8 <= len(data):
            insn = int.from_bytes(data[pos + 4 : pos + 8], "little")
            # BL imm26, or B imm26 where the compiler made it a tail call
            if insn >> 26 in (0b100101, 0b000101):
                imm = insn & 0x3FFFFFF
                if imm & 0x2000000:
                    imm -= 1 << 26
                target = pos + 4 + imm * 4
                if data[target : target + 16] == _MEGVII_SETPRIO_PROLOGUE:
                    matches.append(pos)
        pos = data.find(_ARM64_MOV_W0_MINUS_10, pos + 1)
    for pos in matches:
        out[pos : pos + 4] = _ARM64_MOV_W0_ZERO
    return bytes(out)


def _patch_megvii_worker_affinity(data: bytes) -> bytes:
    # Mask arguments immediately before BL sched_setaffinity wrapper (0x18dec).
    # Keep the separate mgu_2pd path and Android's process cpusets untouched.
    sites = {
        0x156CC: bytes.fromhex('e003142ac70d0094'),  # prepare
        0x21114: bytes.fromhex('0001403935dfff97'),  # compare
        0x29AA8: bytes.fromhex('00014039d0bcff97'),  # detect / extract2
    }
    if not all(data.startswith(code, pos) for pos, code in sites.items()):
        return data
    out = bytearray(data)
    for pos in sites:
        out[pos:pos+4] = bytes.fromhex('e0018052')  # mov w0, #0x0f (CPUs 0-3)
    return bytes(out)


def _install_a52sxq_face_unlock(
    ctx: PatchContext, stock_root: str | None = None
) -> None:
    if stock_root is None:
        stock_root = os.path.abspath(
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "a52sxq_stock"
            )
        )
    face_root = os.path.join(stock_root, "face")
    system_ext = ctx.partition_dirs.get("system_ext")
    if not os.path.isdir(face_root) or not system_ext:
        return

    def stage(source: str, target: str) -> None:
        fsops.copy_file(source, target)
        os.chmod(target, 0o644)

    apk = os.path.join(face_root, "ParanoidSense.apk")
    if not os.path.isfile(apk):
        return
    priv_dir = os.path.join(system_ext, "priv-app", "ParanoidSense")
    stage(apk, os.path.join(priv_dir, "ParanoidSense.apk"))

    for lib in (
        "libmegface.so",
        "libFaceDetectCA.so",
        "libMegviiUnlock.so",
        "libMegviiUnlock-jni-1.2.so",
    ):
        source = os.path.join(face_root, lib)
        if os.path.isfile(source):
            targets = (
                os.path.join(system_ext, "lib64", lib),
                os.path.join(priv_dir, "lib", "arm64", lib),
            )
            for target in targets:
                stage(source, target)
                if lib == "libMegviiUnlock.so":
                    with open(target, "rb") as f:
                        original = f.read()
                    patched = _patch_megvii_thread_priority(original)
                    patched = _patch_megvii_worker_affinity(patched)
                    if patched != original:
                        with open(target, "wb") as f:
                            f.write(patched)

    def permission_xml(name: str) -> str:
        path = os.path.join(face_root, name)
        if os.path.isfile(path):
            return path
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(repo_root, "device", "a52sxq", "face", name)

    whitelist = permission_xml("privapp_whitelist_co.aospa.sense.xml")
    whitelist_dst = os.path.join(
        system_ext,
        "etc",
        "permissions",
        "privapp_whitelist_co.aospa.sense.xml",
    )
    if os.path.isfile(whitelist):
        stage(whitelist, whitelist_dst)
    else:
        os.makedirs(os.path.dirname(whitelist_dst), exist_ok=True)
        with open(whitelist_dst, "w") as f:
            f.write(
                '<?xml version="1.0" encoding="utf-8"?>\n'
                "<permissions>\n"
                '    <privapp-permissions package="co.aospa.sense">\n'
                '        <permission name="android.permission.SYSTEM_CAMERA" />\n'
                '        <permission name="android.permission.WRITE_SECURE_SETTINGS" />\n'
                '        <permission name="android.permission.USE_BIOMETRIC_INTERNAL" />\n'
                "    </privapp-permissions>\n"
                "</permissions>\n"
            )
        os.chmod(whitelist_dst, 0o644)

    hiddenapi = permission_xml("hiddenapi-whitelist-co.aospa.sense.xml")
    if os.path.isfile(hiddenapi):
        stage(
            hiddenapi,
            os.path.join(
                system_ext,
                "etc",
                "sysconfig",
                "hiddenapi-whitelist-co.aospa.sense.xml",
            ),
        )

    ctx.log("Installed ParanoidSense face unlock for a52sxq")


_SHARED_UID_ALLOWLIST = (
    ("com.android.telephony.imsmedia", "android.uid.phone"),
    ("com.google.android.iwlan", "android.uid.system"),
    ("co.aospa.sense", "android.uid.system"),
)


def _patch_shared_uid_allowlist(out_dir: str) -> bool:
    utils = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "pm",
            "PackageManagerServiceUtils.smali",
        ),
    )
    if not utils:
        return False
    with open(utils, "r") as f:
        text = f.read()
    if ":cond_a52_uid_allow" in text:
        return False

    method_re = re.compile(
        r"(\.method public static canJoinSharedUserId\("
        r"Ljava/lang/String;Landroid/content/pm/SigningDetails;"
        r"Lcom/android/server/pm/SharedUserSetting;I\)Z\n"
        r"    \.locals \d+\n)"
    )
    match = method_re.search(text)
    if not match:
        return False

    lines = [
        "",
        "    if-eqz p2, :cond_a52_uid_orig",
        "",
        "    if-eqz p0, :cond_a52_uid_orig",
        "",
        "    iget-object v0, p2, Lcom/android/server/pm/SharedUserSetting;->name:Ljava/lang/String;",
        "",
    ]
    for index, (package, suid) in enumerate(_SHARED_UID_ALLOWLIST):
        lines += [
            f'    const-string v1, "{package}"',
            "",
            "    invoke-virtual {v1, p0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z",
            "",
            "    move-result v1",
            "",
            f"    if-eqz v1, :cond_a52_uid_next{index}",
            "",
            f'    const-string v1, "{suid}"',
            "",
            "    invoke-virtual {v1, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z",
            "",
            "    move-result v1",
            "",
            "    if-nez v1, :cond_a52_uid_allow",
            "",
            f"    :cond_a52_uid_next{index}",
            "",
        ]
    lines += [
        "    goto :cond_a52_uid_orig",
        "",
        "    :cond_a52_uid_allow",
        "    const/4 v0, 0x1",
        "",
        "    return v0",
        "",
        "    :cond_a52_uid_orig",
    ]
    injection = "\n".join(lines) + "\n"
    new_text = text[: match.end(1)] + injection + text[match.end(1) :]
    with open(utils, "w") as f:
        f.write(new_text)
    changed = True

    reconcile = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "server", "pm", "ReconcilePackageUtils.smali"
        ),
    )
    if reconcile:
        with open(reconcile, "r") as f:
            rtext = f.read()
        if ":cond_a52_keep_sig" not in rtext:
            cond_re = re.compile(
                r"(?P<label>    :cond_[0-9a-f]+\n)"
                r"(?P<body>"
                r"    const/4 (?P<constreg>v\d+), 0x1\n+"
                r"    iget-object (?P<sigreg>v\d+), v\d+, "
                r"Lcom/android/server/pm/SharedUserSetting;->signatures:"
                r"Lcom/android/server/pm/PackageSignatures;\n+"
                r"    invoke-interface(?:/range)? "
                r"\{(?P<pkg>v\d+)(?: \.\. (?P=pkg))?\}, "
                r"Lcom/android/internal/pm/parsing/pkg/ParsedPackage;"
                r"->getSigningDetails\(\)Landroid/content/pm/SigningDetails;\n+"
                r"    move-result-object (?P<detailsreg>v\d+)\n+"
                r"    iput-object v\d+, v\d+, "
                r"Lcom/android/server/pm/PackageSignatures;->mSigningDetails:"
                r"Landroid/content/pm/SigningDetails;\n+"
                r"[\s\S]*?)"
                r"^    :(?P<skip>(?:goto|cond)_[0-9a-f]+)\n",
                re.MULTILINE,
            )
            rmatch = cond_re.search(rtext)
            if rmatch:
                package_reg = rmatch.group("pkg")
                regnum = int(package_reg[1:])
                if regnum <= 15:
                    package_invoke = f"invoke-interface {{{package_reg}}}"
                else:
                    package_invoke = (
                        f"invoke-interface/range {{{package_reg} .. {package_reg}}}"
                    )
                body = rmatch.group("body")
                goto_labels = re.findall(
                    r"^    goto :((?:goto|cond)_[0-9a-f]+)$", body, re.MULTILINE
                )
                skip_label = goto_labels[-1] if goto_labels else rmatch.group("skip")
                name_reg = rmatch.group("detailsreg")
                scratch_reg = rmatch.group("sigreg")
                rlines = [
                    "",
                    f"    {package_invoke}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->getPackageName()Ljava/lang/String;",
                    "",
                    f"    move-result-object {name_reg}",
                    "",
                ]
                for package, _suid in _SHARED_UID_ALLOWLIST:
                    rlines += [
                        f'    const-string {scratch_reg}, "{package}"',
                        "",
                        f"    invoke-virtual {{{scratch_reg}, {name_reg}}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z",
                        "",
                        f"    move-result {scratch_reg}",
                        "",
                        f"    if-nez {scratch_reg}, :{skip_label}",
                        "",
                    ]
                rlines.append("    :cond_a52_keep_sig")
                rinjection = "\n".join(rlines) + "\n"
                insert_at = rmatch.end("label")
                rtext = rtext[:insert_at] + rinjection + rtext[insert_at:]
                with open(reconcile, "w") as f:
                    f.write(rtext)
    return changed


_CARRIER_CONFIG_ENTRIES = (
    (
        '<int name="carrier_ussd_method_int" value="1"/>',
        "carrier_ussd_method_int",
    ),
    (
        '<boolean name="carrier_volte_available_bool" value="true"/>',
        "carrier_volte_available_bool",
    ),
    (
        '<boolean name="carrier_wfc_ims_available_bool" value="true"/>',
        "carrier_wfc_ims_available_bool",
    ),
    (
        '<boolean name="ims.support_sdp_precondition_bool" value="true"/>',
        "ims.support_sdp_precondition_bool",
    ),
    (
        '<boolean name="imsvoice.voice_qos_precondition_supported_bool" value="true"/>',
        "imsvoice.voice_qos_precondition_supported_bool",
    ),
    (
        '<boolean name="imsvoice.voice_on_default_bearer_supported_bool" value="true"/>',
        "imsvoice.voice_on_default_bearer_supported_bool",
    ),
    (
        '<int name="imsvoice.dedicated_bearer_wait_timer_millis_int" value="0"/>',
        "imsvoice.dedicated_bearer_wait_timer_millis_int",
    ),
    (
        '<boolean name="imsvoice.release_call_on_qos_lost_during_setup_bool" value="false"/>',
        "imsvoice.release_call_on_qos_lost_during_setup_bool",
    ),
    (
        '<boolean name="imsvoice.wait_qos_for_incoming_invite_without_precondition_bool" value="false"/>',
        "imsvoice.wait_qos_for_incoming_invite_without_precondition_bool",
    ),
    (
        '<boolean name="imsvoice.wait_qos_when_local_precondition_not_supported_bool" value="false"/>',
        "imsvoice.wait_qos_when_local_precondition_not_supported_bool",
    ),
    (
        '<int name="imsvoice.policy_on_audio_qos_deactivation_int" value="0"/>',
        "imsvoice.policy_on_audio_qos_deactivation_int",
    ),
    (
        '<int-array name="imsvoice.rat_condition_for_not_waiting_dedicated_bearer_before_established_int_array" num="4"><item value="13"/><item value="14"/><item value="18"/><item value="20"/></int-array>',
        "imsvoice.rat_condition_for_not_waiting_dedicated_bearer_before_established_int_array",
    ),
)


def _patch_a52sxq_carrier_config(ctx: PatchContext) -> None:
    my_region = ctx.partition_dirs.get("my_region")
    if not my_region:
        return
    config_path = os.path.join(
        my_region, "etc", "extension", "oplus_carrier_config.xml"
    )
    if not os.path.isfile(config_path):
        return
    with open(config_path, "r") as f:
        text = f.read()
    if "</carrier_config>" not in text:
        return

    # The CN donor pins SUPL to a Baidu/CAICT server; strip it so AOSP's
    # global default (supl.google.com) and per-carrier overrides apply.
    stripped, n_subs = re.subn(
        r'[ \t]*<string name="gps\.supl_host">supl\.bd-caict\.com</string>[ \t]*\r?\n?',
        "",
        text,
    )
    changed = n_subs > 0
    if changed:
        text = stripped

    additions = []
    for entry, name in _CARRIER_CONFIG_ENTRIES:
        if f'name="{name}"' not in text:
            additions.append(f"    {entry}")
    if additions:
        insertion = "\n" + "\n".join(additions) + "\n"
        text = text.replace(
            "</carrier_config>", insertion + "</carrier_config>", 1
        )
        changed = True
    if not changed:
        return
    with open(config_path, "w") as f:
        f.write(text)
    ctx.log("Enabled VoLTE/WFC carrier config defaults in oplus_carrier_config.xml")


# Optical UDFPS bridge for the Galaxy A52s 5G (Egis ET713).
#
# Enrollment + unlock verified live on ColorOS 17 + kernel 5.4.302-coloros
# (PixelOS 17 vendor) on 2026-12-10. All of these are needed together:
#   * the 238x238 spot (421,2018) is drawn into an ImageReader buffer with
#     Samsung FOD usage 0x400000933 (bit 34 is allowed in libui.so by
#     _patch_a52sxq_libui_fod_usage).
#   * the kernel's native FOD path must see the spot plane: its DRM zpos has to
#     carry FOD_PRESSED_LAYER_ZORDER (0x20000000). LineageOS SurfaceFlinger
#     sets that on PixelOS; ColorOS SurfaceFlinger never does. The ROM's
#     vendor libdrm.so hook (system/etc/a52sxq/libdrm_fod.so, sources in
#     tools/a52sxq_fodhook/) tags the plane while the finger mask is on. The
#     kernel then adds its own FOD dim layer, skips CSC/PCC on the spot and
#     syncs HBM with the frame. Without it every capture fails with
#     BAD_QUALITY (TA code 39).
#   * the finger mask is armed at 331 (~547 cd), the kernel/PixelOS FOD level,
#     through /sys/class/lcd/panel/mask_brightness. There is no SurfaceFlinger
#     dim layer (the kernel provides one).
#   * both ColorOS OnScreenFingerprint* icon windows are faded to alpha 0
#     in the same transaction that shows the spot. Restore both on removal.
#     Claim mask ownership before publishing the spot on geometry-aware SDE.
#   * illumination is pre-lit at enrollPreOperation() (onEnrollStart), stays up
#     between taps, and is torn down on remaining==0 / client change.
# The Samsung library reports enroll progress as a percentage (rem 98 -> 0), so
# ColorOS's own step counter says "last tap" before the sensor is done.
_A52SXQ_UDFPS_HELPER_SMALI = r""".class public Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;
.super Ljava/lang/Object;
.source "A52sxqUdfpsHelper.java"

# interfaces
.implements Landroid/view/WindowManagerPolicyConstants$PointerEventListener;


# static fields
.field private static final ACTUAL_MASK_PATH:Ljava/lang/String; = "/sys/class/lcd/panel/actual_mask_brightness"

.field private static final AUTH_RADIUS:F = 80.0f

.field private static final BACKLIGHT_PATH:Ljava/lang/String; = "/sys/class/backlight/panel0-backlight/brightness"

.field private static final ENROLL_RADIUS:F = 119.0f

.field private static final MASK_PATH:Ljava/lang/String; = "/sys/class/lcd/panel/mask_brightness"

.field private static final SPOT_SIZE:I = 0xee

.field private static final SPOT_USAGE:J = 0x400000933L

.field private static final SPOT_X:F = 421.0f

.field private static final SPOT_Y:F = 2018.0f

.field private static final TAG:Ljava/lang/String; = "A52sxqUdfps"

.field static sContext:Landroid/content/Context;

.field static sCx:F

.field static sCy:F

.field private static sDimSc:Landroid/view/SurfaceControl;

.field static sHandler:Landroid/os/Handler;

.field static sHitRadiusSq:F

.field private static sImage:Landroid/media/Image;

.field private static sLit:Z

.field private static sLitEnroll:Z

.field private static final sLock:Ljava/lang/Object;

.field static sRadius:F

.field private static sReader:Landroid/media/ImageReader;

.field static sRegistered:Z

.field static sReleaseRadiusSq:F

.field private static sSpotSc:Landroid/view/SurfaceControl;


# instance fields
.field private final mExt:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

.field private final mHandler:Landroid/os/Handler;

.field private final mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

.field private mTouching:Z

.field private mFodTouch:Z


# direct methods
.method static constructor <clinit>()V
    .locals 1

    .line 48
    new-instance v0, Ljava/lang/Object;

    invoke-direct {v0}, Ljava/lang/Object;-><init>()V

    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    .line 54
    const/high16 v0, 0x44070000    # 540.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    .line 55
    const v0, 0x45059000    # 2137.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    .line 56
    const/high16 v0, 0x42ee0000    # 119.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    .line 57
    const v0, 0x465d4400    # 14161.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHitRadiusSq:F

    .line 58
    const v0, 0x4696f200    # 19321.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReleaseRadiusSq:F

    return-void
.end method

.method public constructor <init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V
    .locals 0

    .line 73
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    .line 74
    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mExt:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    .line 75
    iput-object p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mHandler:Landroid/os/Handler;

    .line 76
    iput-object p3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    .line 77
    return-void
.end method

.method private static computeDimAlpha()F
    .locals 4

    .line 119
    const-string v0, "/sys/class/backlight/panel0-backlight/brightness"

    const/16 v1, 0x78

    invoke-static {v0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readIntFile(Ljava/lang/String;I)I

    move-result v0

    .line 120
    if-gez v0, :cond_0

    .line 121
    const/4 v0, 0x0

    .line 123
    :cond_0
    const/16 v1, 0x1e6

    if-le v0, v1, :cond_1

    .line 124
    move v0, v1

    .line 126
    :cond_1
    int-to-double v0, v0

    const-wide v2, 0x407e600000000000L    # 486.0

    div-double/2addr v0, v2

    const-wide v2, 0x3fdccccccccccccdL    # 0.45

    invoke-static {v0, v1, v2, v3}, Ljava/lang/Math;->pow(DD)D

    move-result-wide v0

    const-wide/high16 v2, 0x3ff0000000000000L    # 1.0

    sub-double/2addr v2, v0

    double-to-float v0, v2

    .line 127
    const v1, 0x3e19999a    # 0.15f

    cmpg-float v2, v0, v1

    if-gez v2, :cond_2

    .line 128
    move v0, v1

    .line 130
    :cond_2
    const v1, 0x3f3851ec    # 0.72f

    cmpl-float v2, v0, v1

    if-lez v2, :cond_3

    .line 131
    move v0, v1

    .line 133
    :cond_3
    return v0
.end method

.method public static ensureRegistered(Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;Landroid/content/Context;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V
    .locals 5

    .line 354
    const-string v0, "A52sxqUdfps"

    :try_start_0
    sput-object p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sContext:Landroid/content/Context;

    .line 355
    sput-object p2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHandler:Landroid/os/Handler;

    .line 356
    sget-boolean p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRegistered:Z

    if-eqz p1, :cond_0

    .line 357
    return-void

    .line 359
    :cond_0
    new-instance p1, Ljava/io/File;

    const-string v1, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {p1, v1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {p1}, Ljava/io/File;->exists()Z

    move-result p1

    if-nez p1, :cond_1

    .line 360
    return-void

    .line 362
    :cond_1
    const-string p1, "ro.vendor.fingerprint.sensor_location"

    const-string v1, "540|2137|119"

    invoke-static {p1, v1}, Landroid/os/SystemProperties;->get(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;

    move-result-object p1
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_2

    .line 364
    const/4 v1, 0x0

    const/4 v2, 0x1

    :try_start_1
    const-string v3, "\\|"

    invoke-virtual {p1, v3}, Ljava/lang/String;->split(Ljava/lang/String;)[Ljava/lang/String;

    move-result-object p1

    .line 365
    aget-object v3, p1, v1

    invoke-static {v3}, Ljava/lang/Float;->parseFloat(Ljava/lang/String;)F

    move-result v3

    sput v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    .line 366
    aget-object v3, p1, v2

    invoke-static {v3}, Ljava/lang/Float;->parseFloat(Ljava/lang/String;)F

    move-result v3

    sput v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    .line 367
    const/4 v3, 0x2

    aget-object p1, p1, v3

    invoke-static {p1}, Ljava/lang/Float;->parseFloat(Ljava/lang/String;)F

    move-result p1

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 372
    goto :goto_0

    .line 368
    :catchall_0
    move-exception p1

    .line 369
    const/high16 p1, 0x44070000    # 540.0f

    :try_start_2
    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    .line 370
    const p1, 0x45059000    # 2137.0f

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    .line 371
    const/high16 p1, 0x42ee0000    # 119.0f

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    .line 373
    :goto_0
    sget p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    sget v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    mul-float/2addr p1, v3

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHitRadiusSq:F

    .line 374
    sget p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    const/high16 v3, 0x41a00000    # 20.0f

    add-float/2addr p1, v3

    .line 375
    mul-float/2addr p1, p1

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReleaseRadiusSq:F

    .line 377
    nop

    .line 378
    const-class p1, Lcom/android/server/wm/WindowManagerInternal;

    invoke-static {p1}, Lcom/android/server/LocalServices;->getService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object p1
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_2

    .line 379
    if-eqz p1, :cond_2

    .line 381
    :try_start_3
    invoke-virtual {p1}, Ljava/lang/Object;->getClass()Ljava/lang/Class;

    move-result-object v3

    const-string v4, "this$0"

    invoke-virtual {v3, v4}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;

    move-result-object v3

    .line 382
    invoke-virtual {v3, v2}, Ljava/lang/reflect/Field;->setAccessible(Z)V

    .line 383
    invoke-virtual {v3, p1}, Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object p1
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_1

    .line 386
    goto :goto_1

    .line 384
    :catchall_1
    move-exception p1

    .line 385
    :try_start_4
    const-string v3, "wm reflect failed"

    invoke-static {v0, v3, p1}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 388
    :cond_2
    const/4 p1, 0x0

    :goto_1
    instance-of v3, p1, Lcom/android/server/policy/WindowManagerPolicy$WindowManagerFuncs;

    if-nez v3, :cond_3

    .line 389
    const-string p1, "window"

    invoke-static {p1}, Landroid/os/ServiceManager;->getService(Ljava/lang/String;)Landroid/os/IBinder;

    move-result-object p1

    .line 391
    :cond_3
    instance-of v3, p1, Lcom/android/server/policy/WindowManagerPolicy$WindowManagerFuncs;

    if-eqz v3, :cond_4

    .line 392
    new-instance v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-direct {v3, p0, p2, p3}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V

    .line 393
    check-cast p1, Lcom/android/server/policy/WindowManagerPolicy$WindowManagerFuncs;

    invoke-interface {p1, v3, v1}, Lcom/android/server/policy/WindowManagerPolicy$WindowManagerFuncs;->registerPointerEventListener(Landroid/view/WindowManagerPolicyConstants$PointerEventListener;I)V

    .line 394
    sput-boolean v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRegistered:Z

    new-instance v4, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;

    sget-object p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sContext:Landroid/content/Context;

    invoke-direct {v4, v3, p1, p2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;Landroid/content/Context;Landroid/os/Handler;)V

    invoke-virtual {v4}, Ljava/lang/Thread;->start()V

    .line 395
    const-string p0, "Registered optical UDFPS pointer listener"

    invoke-static {v0, p0}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I

    .line 396
    goto :goto_2

    .line 397
    :cond_4
    const-string p0, "ensureRegistered: no WindowManagerFuncs"

    invoke-static {v0, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_4
    .catchall {:try_start_4 .. :try_end_4} :catchall_2

    .line 401
    :goto_2
    goto :goto_3

    .line 399
    :catchall_2
    move-exception p0

    .line 400
    const-string p1, "ensureRegistered failed"

    invoke-static {v0, p1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 402
    :goto_3
    return-void
.end method

.method static cleanupAuthentication(Lcom/android/server/biometrics/sensors/BiometricScheduler;)V
    .locals 1

    if-eqz p0, :done

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->getCurrentClient()Lcom/android/server/biometrics/sensors/BaseClientMonitor;

    move-result-object v0

    if-eqz v0, :clean

    instance-of v0, v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintAuthenticationClient;

    if-eqz v0, :done

    :clean
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->forceCleanup()V

    :done
    return-void
.end method

.method final cleanupLostFodClient()V
    .locals 1

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    if-eqz v0, :done

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->getCurrentClient()Lcom/android/server/biometrics/sensors/BaseClientMonitor;

    move-result-object v0

    if-nez v0, :done

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->forceCleanup()V

    :done
    return-void
.end method

.method public static forceCleanup()V
    .locals 0

    .line 348
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIllumination()V

    .line 349
    return-void
.end method

.method static hideIllumination()V
    .locals 4

    .line 261
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    monitor-enter v0

    .line 263
    :try_start_0
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIlluminationLocked()V

    .line 264
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v1
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    if-lez v1, :cond_0

    .line 265
    const-wide/16 v1, 0x28

    :try_start_1
    invoke-static {v1, v2}, Ljava/lang/Thread;->sleep(J)V
    :try_end_1
    .catch Ljava/lang/InterruptedException; {:try_start_1 .. :try_end_1} :catch_0
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    goto :goto_0

    :catch_0
    move-exception v1

    .line 266
    :goto_0
    :try_start_2
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v1

    if-lez v1, :cond_0

    .line 267
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->writeMaskBrightnessZero()V

    .line 268
    const-string v1, "A52sxqUdfps"

    const-string v2, "hideIllumination: forced mask_brightness 0 fallback"

    invoke-static {v1, v2}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    .line 273
    :cond_0
    goto :goto_1

    .line 271
    :catchall_0
    move-exception v1

    .line 272
    :try_start_3
    const-string v2, "A52sxqUdfps"

    const-string v3, "hideIllumination failed"

    invoke-static {v2, v3, v1}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 274
    :goto_1
    monitor-exit v0

    .line 275
    return-void

    .line 274
    :catchall_1
    move-exception v1

    monitor-exit v0
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_1

    throw v1
.end method

.method private static hideIlluminationLocked()V
    .locals 5

    .line 227
    new-instance v0, Landroid/view/SurfaceControl$Transaction;

    invoke-direct {v0}, Landroid/view/SurfaceControl$Transaction;-><init>()V

    .line 228
    nop

    .line 229
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    const/4 v2, 0x1

    const/4 v3, 0x0

    if-eqz v1, :cond_0

    .line 230
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    invoke-virtual {v0, v1}, Landroid/view/SurfaceControl$Transaction;->remove(Landroid/view/SurfaceControl;)Landroid/view/SurfaceControl$Transaction;

    .line 231
    move v1, v2

    goto :goto_0

    .line 229
    :cond_0
    move v1, v3

    .line 233
    :goto_0
    sget-object v4, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    if-eqz v4, :cond_1

    .line 234
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    invoke-virtual {v0, v1}, Landroid/view/SurfaceControl$Transaction;->remove(Landroid/view/SurfaceControl;)Landroid/view/SurfaceControl$Transaction;

    .line 235
    goto :goto_1

    .line 233
    :cond_1
    move v2, v1

    .line 237
    :goto_1
    if-eqz v2, :cond_2

    const/high16 v4, 0x3f800000    # 1.0f
    invoke-static {v4, v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->setFpIconAlpha(FLandroid/view/SurfaceControl$Transaction;)V
    invoke-virtual {v0}, Landroid/view/SurfaceControl$Transaction;->apply()V

    .line 240
    :cond_2
    invoke-virtual {v0}, Landroid/view/SurfaceControl$Transaction;->close()V

    .line 241
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    if-eqz v0, :cond_3

    .line 242
    :try_start_0
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    invoke-virtual {v0}, Landroid/view/SurfaceControl;->release()V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    goto :goto_2

    :catchall_0
    move-exception v0

    .line 244
    :cond_3
    :goto_2
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    if-eqz v0, :cond_4

    .line 245
    :try_start_1
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    invoke-virtual {v0}, Landroid/view/SurfaceControl;->release()V
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_1

    goto :goto_3

    :catchall_1
    move-exception v0

    .line 247
    :cond_4
    :goto_3
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sImage:Landroid/media/Image;

    if-eqz v0, :cond_5

    .line 248
    :try_start_2
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sImage:Landroid/media/Image;

    invoke-virtual {v0}, Landroid/media/Image;->close()V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_2

    goto :goto_4

    :catchall_2
    move-exception v0

    .line 250
    :cond_5
    :goto_4
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReader:Landroid/media/ImageReader;

    if-eqz v0, :cond_6

    .line 251
    :try_start_3
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReader:Landroid/media/ImageReader;

    invoke-virtual {v0}, Landroid/media/ImageReader;->close()V
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_3

    goto :goto_5

    :catchall_3
    move-exception v0

    .line 253
    :cond_6
    :goto_5
    const/4 v0, 0x0

    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    .line 254
    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    .line 255
    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sImage:Landroid/media/Image;

    .line 256
    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReader:Landroid/media/ImageReader;

    .line 257
    sget-boolean v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    sput-boolean v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    if-eqz v0, :cond_skip_mask_zero

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->writeMaskBrightnessZero()V

    :cond_skip_mask_zero
    .line 258
    return-void
.end method

.method private static isEnrollClient(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)Z
    .locals 1

    .line 278
    if-eqz p0, :cond_0

    invoke-virtual {p0}, Ljava/lang/Object;->getClass()Ljava/lang/Class;

    move-result-object p0

    invoke-virtual {p0}, Ljava/lang/Class;->getName()Ljava/lang/String;

    move-result-object p0

    const-string v0, "Enroll"

    invoke-virtual {p0, v0}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result p0

    if-eqz p0, :cond_0

    const/4 p0, 0x1

    goto :goto_0

    :cond_0
    const/4 p0, 0x0

    :goto_0
    return p0
.end method

.method public static onHalPointerDown(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V
    .locals 7

    .line 283
    :try_start_0
    new-instance v0, Ljava/io/File;

    const-string v1, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {v0, v1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0}, Ljava/io/File;->exists()Z

    move-result v0

    if-nez v0, :cond_0

    .line 284
    return-void

    .line 286
    :cond_0
    instance-of v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;

    if-nez v0, :cond_1

    .line 287
    return-void

    .line 289
    :cond_1
    invoke-static {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->isEnrollClient(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)Z

    move-result v0

    .line 291
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    monitor-enter v1
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_1

    .line 292
    :try_start_1
    sget-boolean v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    const/4 v3, 0x0

    if-eqz v2, :cond_2

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v2

    if-lez v2, :cond_2

    const/4 v2, 0x1

    goto :goto_0

    :cond_2
    move v2, v3

    .line 293
    :goto_0
    monitor-exit v1
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 294
    :try_start_2
    invoke-static {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->showIllumination(Z)V

    .line 295
    nop

    .line 296
    move v1, v3

    move v4, v1

    :goto_1
    const/16 v5, 0x14

    if-ge v1, v5, :cond_4

    .line 297
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v4
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_1

    .line 298
    if-lez v4, :cond_3

    .line 299
    goto :goto_3

    .line 301
    :cond_3
    const-wide/16 v5, 0xf

    :try_start_3
    invoke-static {v5, v6}, Ljava/lang/Thread;->sleep(J)V
    :try_end_3
    .catch Ljava/lang/InterruptedException; {:try_start_3 .. :try_end_3} :catch_0
    .catchall {:try_start_3 .. :try_end_3} :catchall_1

    goto :goto_2

    :catch_0
    move-exception v5

    .line 296
    :goto_2
    add-int/lit8 v1, v1, 0x1

    goto :goto_1

    .line 303
    :cond_4
    :goto_3
    if-nez v2, :cond_5

    .line 304
    const-wide/16 v5, 0x23

    :try_start_4
    invoke-static {v5, v6}, Ljava/lang/Thread;->sleep(J)V
    :try_end_4
    .catch Ljava/lang/InterruptedException; {:try_start_4 .. :try_end_4} :catch_1
    .catchall {:try_start_4 .. :try_end_4} :catchall_1

    goto :goto_4

    :catch_1
    move-exception v1

    .line 306
    :cond_5
    :goto_4
    if-gtz v4, :cond_6

    .line 307
    :try_start_5
    const-string v1, "A52sxqUdfps"

    const-string v5, "HBM never lit (actual=0); dropping stuck illumination"

    invoke-static {v1, v5}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I

    .line 308
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIllumination()V

    goto :goto_5

    .line 310
    :cond_6
    const-string v1, "A52sxqUdfps"

    new-instance v5, Ljava/lang/StringBuilder;

    invoke-direct {v5}, Ljava/lang/StringBuilder;-><init>()V

    const-string v6, "HBM ready actual="

    invoke-virtual {v5, v6}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v5

    invoke-virtual {v5, v4}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v4

    const-string v5, " wasLit="

    invoke-virtual {v4, v5}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v4

    invoke-virtual {v4, v2}, Ljava/lang/StringBuilder;->append(Z)Ljava/lang/StringBuilder;

    move-result-object v2

    const-string v4, " isEnroll="

    invoke-virtual {v2, v4}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v2

    invoke-virtual {v2, v0}, Ljava/lang/StringBuilder;->append(Z)Ljava/lang/StringBuilder;

    move-result-object v0

    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v0

    invoke-static {v1, v0}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    .line 311
    new-instance v0, Landroid/hardware/biometrics/fingerprint/PointerContext;

    invoke-direct {v0}, Landroid/hardware/biometrics/fingerprint/PointerContext;-><init>()V

    .line 312
    iput v3, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->pointerId:I

    .line 313
    sget v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->x:F

    .line 314
    sget v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->y:F

    .line 315
    const/high16 v1, 0x41400000    # 12.0f

    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->minor:F

    .line 316
    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->major:F

    .line 317
    iput-boolean v3, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->isAod:Z

    .line 318
    check-cast p0, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;

    .line 319
    invoke-interface {p0, v0}, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;->onPointerDown(Landroid/hardware/biometrics/fingerprint/PointerContext;)V

    .line 320
    const/4 v0, 0x2

    invoke-interface {p0, v0}, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;->onUdfpsUiEvent(I)V
    :try_end_5
    .catchall {:try_start_5 .. :try_end_5} :catchall_1

    .line 323
    goto :goto_5

    .line 293
    :catchall_0
    move-exception p0

    :try_start_6
    monitor-exit v1
    :try_end_6
    .catchall {:try_start_6 .. :try_end_6} :catchall_0

    :try_start_7
    throw p0
    :try_end_7
    .catchall {:try_start_7 .. :try_end_7} :catchall_1

    .line 321
    :catchall_1
    move-exception p0

    .line 322
    const-string v0, "A52sxqUdfps"

    const-string v1, "onHalPointerDown failed"

    invoke-static {v0, v1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 324
    :goto_5
    return-void
.end method

.method public static onHalPointerUp(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V
    .locals 3

    .line 328
    :try_start_0
    instance-of v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;

    if-eqz v0, :cond_0

    .line 329
    new-instance v0, Landroid/hardware/biometrics/fingerprint/PointerContext;

    invoke-direct {v0}, Landroid/hardware/biometrics/fingerprint/PointerContext;-><init>()V

    .line 330
    const/4 v1, 0x0

    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->pointerId:I

    .line 331
    sget v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    iput v2, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->x:F

    .line 332
    sget v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    iput v2, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->y:F

    .line 333
    const/4 v2, 0x0

    iput v2, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->minor:F

    .line 334
    iput v2, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->major:F

    .line 335
    iput-boolean v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->isAod:Z

    .line 336
    move-object v1, p0

    check-cast v1, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;

    invoke-interface {v1, v0}, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;->onPointerUp(Landroid/hardware/biometrics/fingerprint/PointerContext;)V

    .line 338
    :cond_0
    invoke-static {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->isEnrollClient(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)Z

    move-result p0

    if-eqz p0, :cond_1

    .line 339
    return-void

    .line 341
    :cond_1
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIllumination()V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    .line 344
    goto :goto_0

    .line 342
    :catchall_0
    move-exception p0

    .line 343
    const-string v0, "A52sxqUdfps"

    const-string v1, "onHalPointerUp failed"

    invoke-static {v0, v1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 345
    :goto_0
    return-void
.end method

.method private postDispatch(Z)V
    .locals 3

    .line 405
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHandler:Landroid/os/Handler;

    if-eqz v0, :cond_0

    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHandler:Landroid/os/Handler;

    goto :goto_0

    :cond_0
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mHandler:Landroid/os/Handler;

    .line 406
    :goto_0
    if-nez v0, :cond_1

    .line 407
    return-void

    .line 409
    :cond_1
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mExt:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    .line 410
    new-instance v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;

    invoke-direct {v2, p0, p1, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;ZLcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;)V

    invoke-virtual {v0, v2}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    .line 423
    return-void
.end method

.method final claimFodTouch(Z)Z
    .locals 1

    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    if-ne v0, p1, :cond_0

    const/4 v0, 0x0

    return v0

    :cond_0
    if-nez p1, :cond_1

    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mFodTouch:Z

    if-nez v0, :cond_1

    const/4 v0, 0x0

    return v0

    :cond_1
    iput-boolean p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    iput-boolean p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mFodTouch:Z

    const/4 v0, 0x1

    return v0
.end method

.method final dispatchFodTouch(Z)V
    .locals 2

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mExt:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    if-eqz p1, :cond_1

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->dispatchTouchDown()V

    goto :goto_0

    :cond_1
    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->dispatchTouchUp()V

    :goto_0
    return-void
.end method

.method final keyguardClient()Ljava/lang/Object;
    .locals 3

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    if-eqz v0, :cond_0

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->getCurrentClient()Lcom/android/server/biometrics/sensors/BaseClientMonitor;

    move-result-object v0

    goto :goto_0

    :cond_0
    const/4 v0, 0x0

    :goto_0
    instance-of v1, v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintAuthenticationClient;

    if-eqz v1, :cond_1

    const-string v1, "com.android.systemui"

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/BaseClientMonitor;->getOwnerString()Ljava/lang/String;

    move-result-object v2

    invoke-virtual {v1, v2}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-eqz v1, :cond_1

    return-object v0

    :cond_1
    const/4 v0, 0x0

    return-object v0
.end method

.method static readActualMaskBrightness()I
    .locals 2

    .line 102
    const-string v0, "/sys/class/lcd/panel/actual_mask_brightness"

    const/4 v1, 0x0

    invoke-static {v0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readIntFile(Ljava/lang/String;I)I

    move-result v0

    return v0
.end method

.method private static readIntFile(Ljava/lang/String;I)I
    .locals 4

    .line 80
    nop

    .line 82
    const/4 v0, 0x0

    :try_start_0
    new-instance v1, Ljava/io/File;

    invoke-direct {v1, p0}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    .line 83
    invoke-virtual {v1}, Ljava/io/File;->exists()Z

    move-result p0

    if-nez p0, :cond_0

    .line 84
    nop

    .line 94
    nop

    .line 84
    return p1

    .line 86
    :cond_0
    new-instance p0, Ljava/io/FileInputStream;

    invoke-direct {p0, v1}, Ljava/io/FileInputStream;-><init>(Ljava/io/File;)V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_3

    .line 87
    const/16 v0, 0x20

    :try_start_1
    new-array v0, v0, [B

    .line 88
    invoke-virtual {p0, v0}, Ljava/io/FileInputStream;->read([B)I

    move-result v1

    .line 89
    if-lez v1, :cond_1

    .line 90
    new-instance v2, Ljava/lang/String;

    const/4 v3, 0x0

    invoke-direct {v2, v0, v3, v1}, Ljava/lang/String;-><init>([BII)V

    invoke-virtual {v2}, Ljava/lang/String;->trim()Ljava/lang/String;

    move-result-object v0

    invoke-static {v0}, Ljava/lang/Integer;->parseInt(Ljava/lang/String;)I

    move-result p1
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_2

    .line 94
    nop

    .line 95
    :try_start_2
    invoke-virtual {p0}, Ljava/io/FileInputStream;->close()V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    goto :goto_0

    :catchall_0
    move-exception p0

    .line 90
    :goto_0
    return p1

    .line 94
    :cond_1
    nop

    .line 95
    :try_start_3
    invoke-virtual {p0}, Ljava/io/FileInputStream;->close()V

    goto :goto_2

    :catchall_1
    move-exception p0

    goto :goto_2

    .line 92
    :catchall_2
    move-exception v0

    move-object v0, p0

    goto :goto_1

    :catchall_3
    move-exception p0

    .line 94
    :goto_1
    if-eqz v0, :cond_2

    .line 95
    invoke-virtual {v0}, Ljava/io/FileInputStream;->close()V
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_1

    .line 98
    :cond_2
    :goto_2
    return p1
.end method

.method static showIllumination(Z)V
    .locals 13

    .line 137
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    monitor-enter v1

    .line 139
    :try_start_0
    sget-boolean v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    if-eqz v0, :cond_0

    sget-boolean v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLitEnroll:Z

    if-ne v0, p0, :cond_0

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v0
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_8

    if-lez v0, :cond_0

    .line 140
    :try_start_1
    monitor-exit v1
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_9

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideFpIcon()V

    return-void

    .line 142
    :cond_0
    :try_start_2
    sget-boolean v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    if-eqz v0, :cond_1

    .line 143
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIlluminationLocked()V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_8

    .line 145
    :cond_1
    nop

    .line 146
    nop

    .line 147
    nop

    .line 148
    nop

    .line 150
    const/4 v5, 0x2

    const-wide v6, 0x400000933L

    const/4 v8, 0x0

    const/16 v2, 0xee

    const/16 v3, 0xee

    const/4 v4, 0x1

    :try_start_3
    invoke-static/range {v2 .. v7}, Landroid/media/ImageReader;->newInstance(IIIIJ)Landroid/media/ImageReader;

    move-result-object v2
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_3

    .line 152
    :try_start_4
    invoke-virtual {v2}, Landroid/media/ImageReader;->getSurface()Landroid/view/Surface;

    move-result-object v0

    invoke-virtual {v0, v8}, Landroid/view/Surface;->lockCanvas(Landroid/graphics/Rect;)Landroid/graphics/Canvas;

    move-result-object v0

    .line 153
    sget-object v3, Landroid/graphics/PorterDuff$Mode;->CLEAR:Landroid/graphics/PorterDuff$Mode;

    const/4 v4, 0x0

    invoke-virtual {v0, v4, v3}, Landroid/graphics/Canvas;->drawColor(ILandroid/graphics/PorterDuff$Mode;)V

    .line 154
    new-instance v3, Landroid/graphics/Paint;

    const/4 v5, 0x1

    invoke-direct {v3, v5}, Landroid/graphics/Paint;-><init>(I)V

    .line 155
    const/4 v6, -0x1

    invoke-virtual {v3, v6}, Landroid/graphics/Paint;->setColor(I)V

    .line 156
    const/high16 v6, 0x42ee0000    # 119.0f

    if-eqz p0, :cond_2

    move v7, v6

    goto :goto_0

    :cond_2
    const/high16 v7, 0x42a00000    # 80.0f

    :goto_0
    invoke-virtual {v0, v6, v6, v7, v3}, Landroid/graphics/Canvas;->drawCircle(FFFLandroid/graphics/Paint;)V

    .line 157
    invoke-virtual {v2}, Landroid/media/ImageReader;->getSurface()Landroid/view/Surface;

    move-result-object v3

    invoke-virtual {v3, v0}, Landroid/view/Surface;->unlockCanvasAndPost(Landroid/graphics/Canvas;)V
    :try_end_4
    .catchall {:try_start_4 .. :try_end_4} :catchall_2

    .line 158
    move v3, v4

    move-object v6, v8

    :goto_1
    const/16 v0, 0x32

    if-ge v3, v0, :cond_4

    if-nez v6, :cond_4

    .line 159
    :try_start_5
    invoke-virtual {v2}, Landroid/media/ImageReader;->acquireLatestImage()Landroid/media/Image;

    move-result-object v6
    :try_end_5
    .catchall {:try_start_5 .. :try_end_5} :catchall_1

    .line 160
    if-nez v6, :cond_3

    .line 161
    const-wide/16 v9, 0xa

    :try_start_6
    invoke-static {v9, v10}, Ljava/lang/Thread;->sleep(J)V
    :try_end_6
    .catch Ljava/lang/InterruptedException; {:try_start_6 .. :try_end_6} :catch_0
    .catchall {:try_start_6 .. :try_end_6} :catchall_1

    goto :goto_2

    :catch_0
    move-exception v0

    .line 158
    :cond_3
    :goto_2
    add-int/lit8 v3, v3, 0x1

    goto :goto_1

    .line 164
    :cond_4
    if-nez v6, :cond_5

    .line 165
    :try_start_7
    const-string p0, "A52sxqUdfps"

    const-string v0, "showIllumination: no illumination buffer"

    invoke-static {p0, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_7
    .catchall {:try_start_7 .. :try_end_7} :catchall_1

    :try_start_a52_r0
    invoke-virtual {v2}, Landroid/media/ImageReader;->close()V
    :try_end_a52_r0
    .catch Ljava/lang/Throwable; {:try_start_a52_r0 .. :try_end_a52_r0} :catchall_a52_r0

    goto :goto_a52_r0

    :catchall_a52_r0
    move-exception v0

    :goto_a52_r0
    .line 166
    :try_start_8
    monitor-exit v1
    :try_end_8
    .catchall {:try_start_8 .. :try_end_8} :catchall_9

    return-void

    .line 168
    :cond_5
    :try_start_9
    invoke-virtual {v6}, Landroid/media/Image;->getHardwareBuffer()Landroid/hardware/HardwareBuffer;

    move-result-object v0

    .line 169
    if-nez v0, :cond_6

    .line 170
    const-string p0, "A52sxqUdfps"

    const-string v0, "showIllumination: null HardwareBuffer"

    invoke-static {p0, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_9
    .catchall {:try_start_9 .. :try_end_9} :catchall_1

    :try_start_a52_i1
    invoke-virtual {v6}, Landroid/media/Image;->close()V
    :try_end_a52_i1
    .catch Ljava/lang/Throwable; {:try_start_a52_i1 .. :try_end_a52_i1} :catchall_a52_i1

    goto :goto_a52_i1

    :catchall_a52_i1
    move-exception v0

    :goto_a52_i1
    :try_start_a52_r1
    invoke-virtual {v2}, Landroid/media/ImageReader;->close()V
    :try_end_a52_r1
    .catch Ljava/lang/Throwable; {:try_start_a52_r1 .. :try_end_a52_r1} :catchall_a52_r1

    goto :goto_a52_r1

    :catchall_a52_r1
    move-exception v0

    :goto_a52_r1
    .line 171
    :try_start_a
    monitor-exit v1
    :try_end_a
    .catchall {:try_start_a .. :try_end_a} :catchall_9

    return-void

    .line 173
    :cond_6
    const/4 v3, 0x0

    .line 177
    :try_start_c
    new-instance v7, Landroid/view/SurfaceControl$Builder;

    invoke-direct {v7}, Landroid/view/SurfaceControl$Builder;-><init>()V

    const-string v9, "A52sOpticalSpot"

    .line 178
    invoke-virtual {v7, v9}, Landroid/view/SurfaceControl$Builder;->setName(Ljava/lang/String;)Landroid/view/SurfaceControl$Builder;

    move-result-object v7

    .line 179
    const/16 v9, 0xee

    invoke-virtual {v7, v9, v9}, Landroid/view/SurfaceControl$Builder;->setBufferSize(II)Landroid/view/SurfaceControl$Builder;

    move-result-object v7

    .line 180
    invoke-virtual {v7, v5}, Landroid/view/SurfaceControl$Builder;->setFormat(I)Landroid/view/SurfaceControl$Builder;

    move-result-object v7

    .line 181
    invoke-virtual {v7}, Landroid/view/SurfaceControl$Builder;->build()Landroid/view/SurfaceControl;

    move-result-object v8

    .line 182
    const/4 v7, 0x0

    new-instance v9, Landroid/view/SurfaceControl$Transaction;

    invoke-direct {v9}, Landroid/view/SurfaceControl$Transaction;-><init>()V

    .line 190
    invoke-virtual {v9, v8, v0}, Landroid/view/SurfaceControl$Transaction;->setBuffer(Landroid/view/SurfaceControl;Landroid/hardware/HardwareBuffer;)Landroid/view/SurfaceControl$Transaction;

    .line 191
    invoke-virtual {v9, v8, v4}, Landroid/view/SurfaceControl$Transaction;->setLayerStack(Landroid/view/SurfaceControl;I)Landroid/view/SurfaceControl$Transaction;

    .line 192
    const v4, 0x7fffffff

    invoke-virtual {v9, v8, v4}, Landroid/view/SurfaceControl$Transaction;->setLayer(Landroid/view/SurfaceControl;I)Landroid/view/SurfaceControl$Transaction;

    .line 193
    const v4, 0x43d28000    # 421.0f

    const v10, 0x44fc4000    # 2018.0f

    invoke-virtual {v9, v8, v4, v10}, Landroid/view/SurfaceControl$Transaction;->setPosition(Landroid/view/SurfaceControl;FF)Landroid/view/SurfaceControl$Transaction;

    .line 194
    invoke-virtual {v9, v8}, Landroid/view/SurfaceControl$Transaction;->show(Landroid/view/SurfaceControl;)Landroid/view/SurfaceControl$Transaction;

    invoke-static {v7, v9}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->setFpIconAlpha(FLandroid/view/SurfaceControl$Transaction;)V

    # A geometry-triggered mask is auto-cleared if HWC drops the plane
    # for even one frame. Claim sysfs ownership before the first commit.
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->writeMaskEnrollValue()V
    invoke-virtual {v9}, Landroid/view/SurfaceControl$Transaction;->apply()V
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->waitForSpot()V

    .line 196
    invoke-virtual {v9}, Landroid/view/SurfaceControl$Transaction;->close()V

    .line 197
    sput-object v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReader:Landroid/media/ImageReader;

    .line 198
    sput-object v6, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sImage:Landroid/media/Image;

    .line 199
    sput-object v8, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    .line 200
    sput-object v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    .line 201
    sput-boolean v5, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    .line 202
    sput-boolean p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLitEnroll:Z

    .line 203
    const-string v4, "A52sxqUdfps"

    new-instance v5, Ljava/lang/StringBuilder;

    invoke-direct {v5}, Ljava/lang/StringBuilder;-><init>()V

    const-string v9, "showIllumination isEnroll="

    invoke-virtual {v5, v9}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v5

    invoke-virtual {v5, p0}, Ljava/lang/StringBuilder;->append(Z)Ljava/lang/StringBuilder;

    move-result-object p0

    const-string v5, " dimAlpha="

    invoke-virtual {p0, v5}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p0

    invoke-virtual {p0, v7}, Ljava/lang/StringBuilder;->append(F)Ljava/lang/StringBuilder;

    move-result-object p0

    const-string v5, " usage=0x"

    invoke-virtual {p0, v5}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p0

    .line 204
    invoke-virtual {v0}, Landroid/hardware/HardwareBuffer;->getUsage()J

    move-result-wide v9

    :try_start_a52_hb
    invoke-virtual {v0}, Landroid/hardware/HardwareBuffer;->close()V
    :try_end_a52_hb
    .catch Ljava/lang/Throwable; {:try_start_a52_hb .. :try_end_a52_hb} :catchall_a52_hb

    goto :goto_a52_hb

    :catchall_a52_hb
    move-exception v0

    :goto_a52_hb
    invoke-static {v9, v10}, Ljava/lang/Long;->toHexString(J)Ljava/lang/String;

    move-result-object v0

    invoke-virtual {p0, v0}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p0

    invoke-virtual {p0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p0

    .line 203
    invoke-static {v4, p0}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_c
    .catchall {:try_start_c .. :try_end_c} :catchall_0

    .line 219
    goto :goto_8

    .line 205
    :catchall_0
    move-exception v0

    move-object p0, v0

    goto :goto_4

    :catchall_1
    move-exception v0

    move-object p0, v0

    move-object v3, v8

    goto :goto_4

    :catchall_2
    move-exception v0

    move-object p0, v0

    move-object v3, v8

    goto :goto_3

    :catchall_3
    move-exception v0

    move-object p0, v0

    move-object v2, v8

    move-object v3, v2

    :goto_3
    move-object v6, v3

    .line 206
    :goto_4
    :try_start_d
    const-string v0, "A52sxqUdfps"

    # apply() can fail after we armed the panel.
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->writeMaskBrightnessZero()V
    const-string v4, "showIllumination failed"

    invoke-static {v0, v4, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I
    :try_end_d
    .catchall {:try_start_d .. :try_end_d} :catchall_8

    .line 207
    if-eqz v8, :cond_7

    .line 208
    :try_start_e
    invoke-virtual {v8}, Landroid/view/SurfaceControl;->release()V
    :try_end_e
    .catchall {:try_start_e .. :try_end_e} :catchall_4

    goto :goto_5

    :catchall_4
    move-exception v0

    .line 210
    :cond_7
    :goto_5
    if-eqz v3, :cond_8

    .line 211
    :try_start_f
    invoke-virtual {v3}, Landroid/view/SurfaceControl;->release()V
    :try_end_f
    .catchall {:try_start_f .. :try_end_f} :catchall_5

    goto :goto_6

    :catchall_5
    move-exception v0

    .line 213
    :cond_8
    :goto_6
    if-eqz v6, :cond_9

    .line 214
    :try_start_10
    invoke-virtual {v6}, Landroid/media/Image;->close()V
    :try_end_10
    .catchall {:try_start_10 .. :try_end_10} :catchall_6

    goto :goto_7

    :catchall_6
    move-exception v0

    .line 216
    :cond_9
    :goto_7
    if-eqz v2, :cond_a

    .line 217
    :try_start_11
    invoke-virtual {v2}, Landroid/media/ImageReader;->close()V
    :try_end_11
    .catchall {:try_start_11 .. :try_end_11} :catchall_7

    goto :goto_8

    :catchall_7
    move-exception v0

    .line 222
    :cond_a
    :goto_8
    goto :goto_9

    .line 220
    :catchall_8
    move-exception v0

    move-object p0, v0

    .line 221
    :try_start_12
    const-string v0, "A52sxqUdfps"

    const-string v2, "showIllumination outer"

    invoke-static {v0, v2, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 223
    :goto_9
    monitor-exit v1

    .line 224
    return-void

    .line 223
    :catchall_9
    move-exception v0

    move-object p0, v0

    monitor-exit v1
    :try_end_12
    .catchall {:try_start_12 .. :try_end_12} :catchall_9

    throw p0


.end method

.method private static writeMaskBrightnessZero()V
    .locals 3

    .line 106
    nop

    .line 108
    const/4 v0, 0x0

    :try_start_0
    new-instance v1, Ljava/io/FileOutputStream;

    const-string v2, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {v1, v2}, Ljava/io/FileOutputStream;-><init>(Ljava/lang/String;)V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_2

    .line 109
    :try_start_1
    const-string v0, "0"

    invoke-virtual {v0}, Ljava/lang/String;->getBytes()[B

    move-result-object v0

    invoke-virtual {v1, v0}, Ljava/io/FileOutputStream;->write([B)V
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_1

    .line 112
    nop

    .line 113
    :try_start_2
    invoke-virtual {v1}, Ljava/io/FileOutputStream;->close()V

    goto :goto_1

    :catchall_0
    move-exception v0

    goto :goto_1

    .line 110
    :catchall_1
    move-exception v0

    move-object v0, v1

    goto :goto_0

    :catchall_2
    move-exception v1

    .line 112
    :goto_0
    if-eqz v0, :cond_0

    .line 113
    invoke-virtual {v0}, Ljava/io/FileOutputStream;->close()V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    .line 116
    :cond_0
    :goto_1
    return-void
.end method

.method private static writeMaskEnrollValue()V
    .locals 3

    .line 300
    :try_start_0
    new-instance v0, Ljava/io/FileOutputStream;

    const-string v1, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {v0, v1}, Ljava/io/FileOutputStream;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0}, Ljava/io/FileOutputStream;->flush()V

    const-string v1, "331"

    invoke-virtual {v1}, Ljava/lang/String;->getBytes()[B

    move-result-object v1

    invoke-virtual {v0, v1}, Ljava/io/FileOutputStream;->write([B)V

    invoke-virtual {v0}, Ljava/io/FileOutputStream;->flush()V

    invoke-virtual {v0}, Ljava/io/FileOutputStream;->close()V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    const-string v1, "A52sxqUdfps"

    const-string v2, "writeMaskEnrollValue failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method



# virtual methods
.method public onPointerEvent(Landroid/view/MotionEvent;)V
    .locals 1

    monitor-enter p0

    :start
    invoke-direct {p0, p1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->handlePointer(Landroid/view/MotionEvent;)V

    :end
    .catchall {:start .. :end} :failed

    monitor-exit p0

    return-void

    :failed
    move-exception v0

    monitor-exit p0

    throw v0
.end method

.method private handlePointer(Landroid/view/MotionEvent;)V
    .locals 9

    .line 427
    :try_start_0
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    if-eqz v0, :cond_0

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->getCurrentClient()Lcom/android/server/biometrics/sensors/BaseClientMonitor;

    move-result-object v0

    goto :goto_0

    :cond_0
    const/4 v0, 0x0

    .line 428
    :goto_0
    instance-of v0, v0, Lcom/android/server/biometrics/sensors/AcquisitionClient;

    const/4 v1, 0x0

    if-nez v0, :cond_3

    .line 429
    iget-boolean p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    .line 431
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    monitor-enter v0
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_1

    .line 432
    :try_start_1
    sget-boolean v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    .line 433
    monitor-exit v0
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 434
    if-nez p1, :cond_1

    if-eqz v2, :cond_2

    .line 435
    :cond_1
    :try_start_2
    iput-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    iput-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mFodTouch:Z

    .line 436
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->forceCleanup()V

    .line 437
    if-eqz p1, :cond_2

    .line 438
    invoke-direct {p0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->postDispatch(Z)V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_1

    .line 441
    :cond_2
    return-void

    .line 433
    :catchall_0
    move-exception p1

    :try_start_3
    monitor-exit v0
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_0

    :try_start_4
    throw p1

    .line 443
    :cond_3
    invoke-virtual {p1}, Landroid/view/MotionEvent;->getActionMasked()I

    move-result v0

    .line 444
    nop

    .line 445
    const/4 v2, 0x1

    if-eq v0, v2, :cond_a

    const/4 v3, 0x3

    if-ne v0, v3, :cond_4

    goto :goto_5

    .line 448
    :cond_4
    iget-boolean v3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    if-eqz v3, :cond_5

    sget v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReleaseRadiusSq:F

    goto :goto_1

    :cond_5
    sget v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHitRadiusSq:F

    .line 449
    :goto_1
    const/4 v4, 0x6

    if-ne v0, v4, :cond_6

    invoke-virtual {p1}, Landroid/view/MotionEvent;->getActionIndex()I

    move-result v0

    goto :goto_2

    :cond_6
    const/4 v0, -0x1

    .line 450
    :goto_2
    invoke-virtual {p1}, Landroid/view/MotionEvent;->getPointerCount()I

    move-result v4

    .line 451
    move v5, v1

    :goto_3
    if-ge v5, v4, :cond_9

    .line 452
    if-ne v5, v0, :cond_7

    .line 453
    goto :goto_4

    .line 455
    :cond_7
    invoke-virtual {p1, v5}, Landroid/view/MotionEvent;->getX(I)F

    move-result v6

    sget v7, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    sub-float/2addr v6, v7

    .line 456
    invoke-virtual {p1, v5}, Landroid/view/MotionEvent;->getY(I)F

    move-result v7

    sget v8, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    sub-float/2addr v7, v8

    .line 457
    mul-float/2addr v6, v6

    mul-float/2addr v7, v7

    add-float/2addr v6, v7

    cmpg-float v6, v6, v3

    if-gtz v6, :cond_8

    .line 458
    nop

    .line 459
    move p1, v2

    goto :goto_6

    .line 451
    :cond_8
    :goto_4
    add-int/lit8 v5, v5, 0x1

    goto :goto_3

    :cond_9
    move p1, v1

    goto :goto_6

    .line 446
    :cond_a
    :goto_5
    move p1, v1

    .line 463
    :goto_6
    if-eqz p1, :cond_b

    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    if-nez v0, :cond_b

    .line 464
    iput-boolean v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    .line 465
    invoke-direct {p0, v2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->postDispatch(Z)V

    goto :goto_7

    .line 466
    :cond_b
    if-nez p1, :cond_c

    iget-boolean p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    if-eqz p1, :cond_c

    .line 467
    iput-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    iput-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mFodTouch:Z

    .line 468
    invoke-direct {p0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->postDispatch(Z)V
    :try_end_4
    .catchall {:try_start_4 .. :try_end_4} :catchall_1

    .line 472
    :cond_c
    :goto_7
    goto :goto_8

    .line 470
    :catchall_1
    move-exception p1

    .line 471
    const-string v0, "A52sxqUdfps"

    const-string v1, "onPointerEvent failed"

    invoke-static {v0, v1, p1}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 473
    :goto_8
    return-void
.end method

.method static hideFpIcon()V
    .locals 2

    # Enrollment can reuse a lit spot after SystemUI recreated its icons.
    new-instance v1, Landroid/view/SurfaceControl$Transaction;
    invoke-direct {v1}, Landroid/view/SurfaceControl$Transaction;-><init>()V
    const/4 v0, 0x0
    invoke-static {v0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->setFpIconAlpha(FLandroid/view/SurfaceControl$Transaction;)V
    invoke-virtual {v1}, Landroid/view/SurfaceControl$Transaction;->apply()V
    invoke-virtual {v1}, Landroid/view/SurfaceControl$Transaction;->close()V
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->waitForSpot()V
    return-void
.end method

.method private static waitForSpot()V
    .locals 2

    :try_start_hf_sleep
    const-wide/16 v0, 0x19

    invoke-static {v0, v1}, Ljava/lang/Thread;->sleep(J)V
    :try_end_hf_sleep
    .catch Ljava/lang/Throwable; {:try_start_hf_sleep .. :try_end_hf_sleep} :catch_hf_sleep

    :catch_hf_sleep
    return-void
.end method

.method private static setFpIconAlpha(FLandroid/view/SurfaceControl$Transaction;)V
    .locals 9

    :try_start_fi
    const-string v0, "window"

    invoke-static {v0}, Landroid/os/ServiceManager;->getService(Ljava/lang/String;)Landroid/os/IBinder;

    move-result-object v0

    if-eqz v0, :ret_fi

    const-string v1, "com.android.server.wm.WindowManagerService"

    invoke-static {v1}, Ljava/lang/Class;->forName(Ljava/lang/String;)Ljava/lang/Class;

    move-result-object v1

    const-string v2, "mWindowMap"

    invoke-virtual {v1, v2}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;

    move-result-object v2

    const/4 v3, 0x1

    invoke-virtual {v2, v3}, Ljava/lang/reflect/Field;->setAccessible(Z)V

    invoke-virtual {v2, v0}, Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object v1

    check-cast v1, Ljava/util/Map;

    new-instance v2, Ljava/util/ArrayList;

    invoke-interface {v1}, Ljava/util/Map;->values()Ljava/util/Collection;

    move-result-object v3

    invoke-direct {v2, v3}, Ljava/util/ArrayList;-><init>(Ljava/util/Collection;)V

    invoke-virtual {v2}, Ljava/util/ArrayList;->iterator()Ljava/util/Iterator;

    move-result-object v2

    const/4 v4, 0x0

    :loop_fi
    invoke-interface {v2}, Ljava/util/Iterator;->hasNext()Z

    move-result v3

    if-eqz v3, :done_fi

    invoke-interface {v2}, Ljava/util/Iterator;->next()Ljava/lang/Object;

    move-result-object v3

    invoke-virtual {v3}, Ljava/lang/Object;->toString()Ljava/lang/String;

    move-result-object v5

    const-string v6, " OnScreenFingerprint"

    invoke-virtual {v5, v6}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v5

    if-eqz v5, :loop_fi

    invoke-virtual {v3}, Ljava/lang/Object;->getClass()Ljava/lang/Class;

    move-result-object v5

    const-string v6, "getSurfaceControl"

    const/4 v7, 0x0

    new-array v8, v7, [Ljava/lang/Class;

    invoke-virtual {v5, v6, v8}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;

    move-result-object v5

    new-array v8, v7, [Ljava/lang/Object;

    invoke-virtual {v5, v3, v8}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object v5

    if-eqz v5, :loop_fi

    check-cast v5, Landroid/view/SurfaceControl;

    invoke-virtual {p1, v5, p0}, Landroid/view/SurfaceControl$Transaction;->setAlpha(Landroid/view/SurfaceControl;F)Landroid/view/SurfaceControl$Transaction;

    add-int/lit8 v4, v4, 0x1

    goto :loop_fi

    :done_fi
    new-instance v0, Ljava/lang/StringBuilder;

    invoke-direct {v0}, Ljava/lang/StringBuilder;-><init>()V

    const-string v1, "fp icon alpha="

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    invoke-virtual {v0, p0}, Ljava/lang/StringBuilder;->append(F)Ljava/lang/StringBuilder;

    const-string v1, " windows="

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    invoke-virtual {v0, v4}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v0

    const-string v1, "A52sxqUdfps"

    invoke-static {v1, v0}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_fi
    .catch Ljava/lang/Throwable; {:try_start_fi .. :try_end_fi} :catch_fi

    :ret_fi
    return-void

    :catch_fi
    move-exception v0

    const-string v1, "A52sxqUdfps"

    const-string v2, "setFpIconAlpha failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method

.method public static onEnrollStart()V
    .locals 3

    :try_start_es
    new-instance v0, Ljava/io/File;

    const-string v1, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {v0, v1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0}, Ljava/io/File;->exists()Z

    move-result v0

    if-nez v0, :cond_es_go

    return-void

    :cond_es_go
    const/4 v0, 0x1

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->showIllumination(Z)V
    :try_end_es
    .catch Ljava/lang/Throwable; {:try_start_es .. :try_end_es} :catch_es

    return-void

    :catch_es
    move-exception v0

    const-string v1, "A52sxqUdfps"

    const-string v2, "onEnrollStart failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method
"""


# Anonymous Runnable used by postDispatch() to hop touch dispatch onto the
# biometrics handler thread.
_A52SXQ_UDFPS_HELPER_RUNNABLE_SMALI = r""".class Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;
.super Ljava/lang/Object;
.source "A52sxqUdfpsHelper.java"

# interfaces
.implements Ljava/lang/Runnable;


# annotations
.annotation system Ldalvik/annotation/EnclosingMethod;
    value = Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->postDispatch(Z)V
.end annotation

.annotation system Ldalvik/annotation/InnerClass;
    accessFlags = 0x0
    name = null
.end annotation


# instance fields
.field final synthetic this$0:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

.field final synthetic val$down:Z

.field final synthetic val$ext:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;


# direct methods
.method constructor <init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;ZLcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;)V
    .locals 0
    .annotation system Ldalvik/annotation/MethodParameters;
        accessFlags = {
            0x8010,
            0x1010,
            0x1010
        }
        names = {
            null,
            null,
            null
        }
    .end annotation

    .annotation system Ldalvik/annotation/Signature;
        value = {
            "()V"
        }
    .end annotation

    .line 410
    iput-boolean p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$down:Z

    iput-object p3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$ext:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->this$0:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method


# virtual methods
.method public run()V
    .locals 2

    .line 413
    :try_start_0
    const-string v0, "A52sxqUdfps"

    iget-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$down:Z

    if-eqz v1, :cond_0

    const-string v1, "dispatchTouchDown"

    goto :goto_0

    :cond_0
    const-string v1, "dispatchTouchUp"

    :goto_0
    invoke-static {v0, v1}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    .line 414
    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$down:Z
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    .line 417
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$ext:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    .line 414
    if-eqz v0, :cond_1

    .line 415
    :try_start_1
    invoke-virtual {v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->dispatchTouchDown()V

    goto :goto_1

    .line 417
    :cond_1
    invoke-virtual {v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->dispatchTouchUp()V
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 420
    :goto_1
    goto :goto_2

    .line 419
    :catchall_0
    move-exception v0

    .line 421
    :goto_2
    return-void
.end method
"""


def _a52sxq_last_smali_dir(out_dir: str) -> str | None:
    best = None
    best_index = -1
    for entry in os.listdir(out_dir):
        match = re.fullmatch(r"smali_classes(\d+)", entry)
        if match and os.path.isdir(os.path.join(out_dir, entry)):
            index = int(match.group(1))
            if index > best_index:
                best_index = index
                best = entry
    if best is None and os.path.isdir(os.path.join(out_dir, "smali")):
        best = "smali"
    return best


_A52SXQ_FACE_SYNC_HELPER_SMALI = """.class public final Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;
.super Ljava/lang/Object;
.source ""


# direct methods
.method public static onFacesRemoved(Landroid/content/Context;I)V
    .locals 5

    if-nez p0, :cond_begin

    return-void

    :cond_begin
    invoke-static {}, Landroid/os/Binder;->clearCallingIdentity()J

    move-result-wide v0

    :try_start_0
    invoke-static {}, Landroid/app/ActivityManager;->getCurrentUser()I

    move-result v2

    invoke-static {p1}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;

    move-result-object v3

    invoke-virtual {v3, p0, v2}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getBiometricsForUser(Landroid/content/Context;I)Ljava/util/List;

    move-result-object v3

    if-eqz v3, :cond_clear

    invoke-interface {v3}, Ljava/util/List;->isEmpty()Z

    move-result v3

    if-eqz v3, :cond_done

    :cond_clear
    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v3

    if-eqz v3, :cond_done

    const-string v4, "enrolled_face_id_to_name"

    const/4 p1, 0x0

    invoke-static {v3, v4, p1, v2}, Landroid/provider/Settings$Secure;->putStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;Ljava/lang/String;I)Z

    const-string v4, "key_face_templates_enrolled"

    const/4 p1, 0x0

    invoke-static {v3, v4, p1, v2}, Landroid/provider/Settings$Secure;->putIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)Z
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    :catchall_0
    :cond_done
    invoke-static {v0, v1}, Landroid/os/Binder;->restoreCallingIdentity(J)V

    return-void
.end method

.method public static postOrDelayAfterBind(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILjava/lang/Runnable;)V
    .locals 3

    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getService(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    if-nez v0, :cond_post

    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    move-result v0

    if-eqz v0, :cond_post

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    const-wide/16 v1, 0x1f4

    invoke-virtual {v0, p2, v1, v2}, Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z

    return-void

    :cond_post
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    invoke-virtual {v0, p2}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public static syncEnrolledFaces(Landroid/content/Context;ILjava/util/List;)V
    .locals 8

    if-eqz p0, :cond_ret

    if-eqz p2, :cond_ret

    invoke-interface {p2}, Ljava/util/List;->isEmpty()Z

    move-result v0

    if-eqz v0, :cond_begin

    :cond_ret
    return-void

    :cond_begin
    invoke-static {}, Landroid/os/Binder;->clearCallingIdentity()J

    move-result-wide v0

    :try_start_0
    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v2

    if-eqz v2, :cond_done

    const-string v3, "enrolled_face_id_to_name"

    invoke-static {v2, v3, p1}, Landroid/provider/Settings$Secure;->getStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;I)Ljava/lang/String;

    move-result-object v3

    invoke-static {v3}, Landroid/text/TextUtils;->isEmpty(Ljava/lang/CharSequence;)Z

    move-result v3

    if-eqz v3, :cond_done

    const-string v3, "enrolled_face_id_to_name_study"

    invoke-static {v2, v3, p1}, Landroid/provider/Settings$Secure;->getStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;I)Ljava/lang/String;

    move-result-object v3

    invoke-static {v3}, Landroid/text/TextUtils;->isEmpty(Ljava/lang/CharSequence;)Z

    move-result v3

    if-eqz v3, :cond_done

    new-instance v3, Ljava/lang/StringBuilder;

    invoke-direct {v3}, Ljava/lang/StringBuilder;-><init>()V

    invoke-interface {p2}, Ljava/util/List;->size()I

    move-result v4

    const/4 v5, 0x0

    :goto_0
    if-ge v5, v4, :cond_loop_done

    invoke-interface {p2, v5}, Ljava/util/List;->get(I)Ljava/lang/Object;

    move-result-object v6

    check-cast v6, Landroid/hardware/face/Face;

    if-eqz v6, :cond_next

    invoke-virtual {v3}, Ljava/lang/StringBuilder;->length()I

    move-result v7

    if-lez v7, :cond_append

    const/16 v7, 0x3b

    invoke-virtual {v3, v7}, Ljava/lang/StringBuilder;->append(C)Ljava/lang/StringBuilder;

    :cond_append
    invoke-virtual {v6}, Landroid/hardware/face/Face;->getBiometricId()I

    move-result v7

    invoke-virtual {v3, v7}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    const/16 v7, 0x2c

    invoke-virtual {v3, v7}, Ljava/lang/StringBuilder;->append(C)Ljava/lang/StringBuilder;

    :cond_next
    add-int/lit8 v5, v5, 0x1

    goto :goto_0

    :cond_loop_done
    invoke-virtual {v3}, Ljava/lang/StringBuilder;->length()I

    move-result v4

    if-lez v4, :cond_done

    const-string v4, "enrolled_face_id_to_name"

    invoke-virtual {v3}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v3

    invoke-static {v2, v4, v3, p1}, Landroid/provider/Settings$Secure;->putStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;Ljava/lang/String;I)Z

    const-string v4, "key_face_templates_enrolled"

    const/4 v5, 0x1

    invoke-static {v2, v4, v5, p1}, Landroid/provider/Settings$Secure;->putIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)Z
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    :catchall_0
    :cond_done
    invoke-static {v0, v1}, Landroid/os/Binder;->restoreCallingIdentity(J)V

    return-void
.end method
"""


_A52SXQ_FACE_WAS_USER_DETECTED_SMALI = """
.method public wasUserDetected()Z
    .locals 2

    iget v0, p0, Lcom/android/server/biometrics/sensors/face/sense/FaceAuthenticationClient;->mLastAcquire:I

    const/16 v1, 0xb

    if-eq v0, v1, :cond_0

    const/16 v1, 0x15

    if-eq v0, v1, :cond_0

    const/16 v1, 0x17

    if-eq v0, v1, :cond_0

    const/4 v0, 0x1

    return v0

    :cond_0
    const/4 v0, 0x0

    return v0
.end method
"""


_A52SXQ_FACE_GET_MODALITY_SMALI = """
.method protected getModality()I
    .locals 1

    const/4 v0, 0x4

    return v0
.end method
"""


def _adapt_a52sxq_face_sense_to_framework(out_dir: str) -> bool:
    """Reconcile the AOSPA sense classes with the target services.jar.

    A missing interface makes ART report the implementing class itself as
    ClassNotFoundException, and a missing abstract method throws
    AbstractMethodError on first use.
    """
    biometrics = os.path.join("com", "android", "server", "biometrics", "sensors")
    sense = os.path.join(biometrics, "face", "sense")
    changed = False

    provider = _find_smali(out_dir, os.path.join(sense, "SenseProvider.smali"))
    wrapper_iface = os.path.join(biometrics, "face", "IServiceProviderWrapper.smali")
    if provider and not _find_smali(out_dir, wrapper_iface):
        with open(provider, "r") as f:
            text = f.read()
        new_text = re.sub(
            r"^\.implements Lcom/android/server/biometrics/sensors/face/"
            r"IServiceProviderWrapper;\n",
            "",
            text,
            flags=re.M,
        )
        new_text = re.sub(
            r"^\.method public getServiceProviderWrapper\(\).*?^\.end method\n",
            "",
            new_text,
            flags=re.M | re.S,
        )
        if new_text != text:
            with open(provider, "w") as f:
                f.write(new_text)
            changed = True

    for base_name, child_name, signature, method in (
        (
            "AuthenticationClient.smali",
            "FaceAuthenticationClient.smali",
            "wasUserDetected()Z",
            _A52SXQ_FACE_WAS_USER_DETECTED_SMALI,
        ),
        (
            "InternalCleanupClient.smali",
            "FaceInternalCleanupClient.smali",
            "getModality()I",
            _A52SXQ_FACE_GET_MODALITY_SMALI,
        ),
    ):
        base = _find_smali(out_dir, os.path.join(biometrics, base_name))
        child = _find_smali(out_dir, os.path.join(sense, child_name))
        if not base or not child:
            continue
        with open(base, "r") as f:
            base_match, _ = _method_block(f.read(), signature)
        if not base_match or " abstract " not in base_match.group(0).split("\n")[0]:
            continue
        with open(child, "r") as f:
            text = f.read()
        if _method_block(text, signature)[0]:
            continue
        with open(child, "w") as f:
            f.write(text.rstrip() + "\n" + method)
        changed = True

    return changed


def _check_a52sxq_sense_smali(sense_smali: str) -> None:
    """Rejects sense smali that was not adapted for ColorOS.

    ActivityStarter is patched to call maybeRedirectFaceEnroll on every
    activity start, so without it system_server dies with NoSuchMethodError.
    """
    sense = os.path.join(
        sense_smali, "com", "android", "server", "biometrics", "sensors",
        "face", "sense",
    )
    for name, needle in (
        ("SenseUtils.smali", "maybeRedirectFaceEnroll(Landroid/content/Intent;)V"),
        ("SenseProvider.smali", "getServiceProviderWrapper()"),
    ):
        path = os.path.join(sense, name)
        text = ""
        if os.path.isfile(path):
            with open(path) as f:
                text = f.read()
        if needle not in text:
            raise RuntimeError(
                f"{path} is not adapted for ColorOS (no {needle}); the ROM "
                "would crash on boot. Use device/a52sxq/coloros/face/sense_smali."
            )


def _patch_a52sxq_face_sense(out_dir: str, stock_smali: bool = False) -> bool:
    """Adds the AOSPA face classes to a decoded services.jar.

    stock_smali uses PixelOS's own classes from a52sxq_stock and adapts them to
    the target framework (HyperOS). The default is the ColorOS-adapted copy
    tracked in git.
    """
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if stock_smali:
        sense_smali = os.path.join(repo_root, "a52sxq_stock", "face", "sense_smali")
        if not os.path.isdir(sense_smali):
            return False
    else:
        apk = os.path.join(repo_root, "a52sxq_stock", "face", "ParanoidSense.apk")
        if not os.path.isfile(apk):
            return False
        sense_smali = os.path.join(
            repo_root, "device", "a52sxq", "coloros", "face", "sense_smali"
        )
        _check_a52sxq_sense_smali(sense_smali)

    target_dir_name = _a52sxq_last_smali_dir(out_dir)
    if target_dir_name is None:
        return False
    target_root = os.path.join(out_dir, target_dir_name)

    changed = False
    for sub in (
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "face",
            "sense",
        ),
        os.path.join("vendor", "aospa", "biometrics", "face"),
    ):
        source = os.path.join(sense_smali, sub)
        target = os.path.join(target_root, sub)
        if not os.path.isdir(source):
            continue
        if os.path.isdir(target):
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copytree(source, target)
        changed = True

    if stock_smali:
        changed = _adapt_a52sxq_face_sense_to_framework(out_dir) or changed

    sense_provider = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "face",
            "sense",
            "SenseProvider.smali",
        ),
    )
    if sense_provider:
        helper_path = os.path.join(
            os.path.dirname(sense_provider), "A52sxqFaceSyncHelper.smali"
        )
        if (
            not os.path.isfile(helper_path)
            or open(helper_path).read() != _A52SXQ_FACE_SYNC_HELPER_SMALI
        ):
            with open(helper_path, "w") as f:
                f.write(_A52SXQ_FACE_SYNC_HELPER_SMALI)
            changed = True

        with open(sense_provider, "r") as f:
            sp_text = f.read()
        sp_orig = sp_text

        sync_body = (
            "    .locals 1\n\n"
            "    iget p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I\n\n"
            "    invoke-static {p1}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;\n\n"
            "    move-result-object p1\n\n"
            "    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;\n\n"
            "    invoke-virtual {p1, v0, p2}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getBiometricsForUser(Landroid/content/Context;I)Ljava/util/List;\n\n"
            "    move-result-object p0\n\n"
            "    invoke-static {v0, p2, p0}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->syncEnrolledFaces(Landroid/content/Context;ILjava/util/List;)V\n\n"
            "    return-object p0"
        )
        enrolled_match, _ = _method_block(
            sp_text, "getEnrolledFaces(II)Ljava/util/List;"
        )
        if (
            enrolled_match
            and "A52sxqFaceSyncHelper;->syncEnrolledFaces"
            not in enrolled_match.group(0)
        ):
            sp_text, _ = _replace_method_body(
                sp_text, "getEnrolledFaces(II)Ljava/util/List;", sync_body
            )

        for sig in (
            "scheduleRemove(ILandroid/os/IBinder;IILandroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;)V",
            "scheduleRemoveAll(ILandroid/os/IBinder;ILandroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;)V",
        ):
            m, _ = _method_block(sp_text, sig)
            if m and "postOrDelayAfterBind" not in m.group(0):
                post_call = "invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z"
                if post_call in m.group(0):
                    new_blk = m.group(0).replace(
                        post_call,
                        "invoke-static {p0, v2, v0}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->postOrDelayAfterBind(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILjava/lang/Runnable;)V",
                        1,
                    )
                    sp_text = (
                        sp_text[: m.start()] + new_blk + sp_text[m.end() :]
                    )

        if sp_text != sp_orig:
            with open(sense_provider, "w") as f:
                f.write(sp_text)
            changed = True

    hal_ctrl = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "face",
            "sense",
            "SenseProvider$HalResultController.smali",
        ),
    )
    if hal_ctrl:
        with open(hal_ctrl, "r") as f:
            hc_text = f.read()
        rm_match, _ = _method_block(hc_text, "lambda$onRemoved$4([I)V")
        if rm_match:
            rm_orig = rm_match.group(0)
            rm_blk = re.sub(
                r"(if-ge v1, v4, :cond_2\n)\n"
                r"    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider\$HalResultController;->mContext:Landroid/content/Context;\n\n"
                r"    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider\$HalResultController;->mSensorId:I\n\n"
                r"    invoke-static \{v0, v1\}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->onFacesRemoved\(Landroid/content/Context;I\)V\n",
                r"\1",
                rm_orig,
                count=1,
            )
            if (
                "A52sxqFaceSyncHelper;->onFacesRemoved" not in rm_blk
                and "\n    :cond_2\n" in rm_blk
            ):
                rm_blk = rm_blk.replace(
                    "\n    :cond_2\n",
                    "\n    :cond_2\n\n"
                    "    iget-object v4, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;->mContext:Landroid/content/Context;\n\n"
                    "    iget v5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;->mSensorId:I\n\n"
                    "    invoke-static {v4, v5}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->onFacesRemoved(Landroid/content/Context;I)V\n",
                    1,
                )
            if rm_blk != rm_orig:
                hc_text = (
                    hc_text[: rm_match.start()]
                    + rm_blk
                    + hc_text[rm_match.end() :]
                )
                with open(hal_ctrl, "w") as f:
                    f.write(hc_text)
                changed = True

    auth_service = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "server", "biometrics", "AuthService.smali"
        ),
    )
    if auth_service:
        with open(auth_service, "r") as f:
            text = f.read()
        if "SenseUtils;->canUseProvider" not in text:
            method_start = text.find(
                ".method private static registerFaceSensors("
            )
            if method_start != -1:
                anchor = 'const-string v1, "AuthService"\n'
                pos = text.find(anchor, method_start)
                if pos != -1:
                    insert_at = pos + len(anchor)
                    injection = (
                        "\n"
                        "    invoke-static {}, Lcom/android/server/biometrics"
                        "/sensors/face/sense/SenseUtils;->canUseProvider()Z\n"
                        "\n"
                        "    move-result v0\n"
                        "\n"
                        "    if-nez v0, :cond_1\n"
                    )
                    text = text[:insert_at] + injection + text[insert_at:]
                    with open(auth_service, "w") as f:
                        f.write(text)
                    changed = True

    wrapper_rel = os.path.join(
        "com",
        "android",
        "server",
        "biometrics",
        "sensors",
        "face",
        "FaceService$FaceServiceWrapper.smali",
    )
    wrapper = _find_smali(out_dir, wrapper_rel)
    if wrapper:
        with open(wrapper, "r") as f:
            text = f.read()
        modified = False

        if ":cond_a52_sense_orig" not in text:
            providers_start = text.find(
                ".method private getProviders("
                "Landroid/hardware/face/FaceSensorConfigurations;)"
                "Ljava/util/List;"
            )
            if providers_start != -1:
                anchor = (
                    "    invoke-direct {v0}, Ljava/util/ArrayList;"
                    "-><init>()V\n"
                )
                pos = text.find(anchor, providers_start)
                if pos != -1:
                    insert_at = pos + len(anchor)
                    injection = (
                        "\n"
                        "    invoke-static {}, Lcom/android/server/biometrics"
                        "/sensors/face/sense/SenseUtils;->canUseProvider()Z\n"
                        "\n"
                        "    move-result v1\n"
                        "\n"
                        "    if-eqz v1, :cond_a52_sense_orig\n"
                        "\n"
                        "    invoke-direct {p0}, Lcom/android/server"
                        "/biometrics/sensors/face/FaceService"
                        "$FaceServiceWrapper;->getSenseProviders()"
                        "Ljava/util/List;\n"
                        "\n"
                        "    move-result-object v1\n"
                        "\n"
                        "    invoke-interface {v0, v1}, Ljava/util/List;"
                        "->addAll(Ljava/util/Collection;)Z\n"
                        "\n"
                        "    return-object v0\n"
                        "\n"
                        "    :cond_a52_sense_orig\n"
                    )
                    text = text[:insert_at] + injection + text[insert_at:]
                    modified = True

        reg_start = text.find(
            ".method public registerAuthenticators("
            "Landroid/hardware/face/FaceSensorConfigurations;)V"
        )
        end = text.find("\n.end method", reg_start) if reg_start != -1 else -1
        if (
            reg_start != -1
            and end != -1
            and "canUseProvider" not in text[reg_start:end]
        ):
            anchor = "    if-nez v0, :cond_0\n"
            pos = text.find(anchor, reg_start)
            if pos != -1 and pos < end:
                insert_at = pos + len(anchor)
                injection = (
                    "\n"
                    "    invoke-static {}, Lcom/android/server/biometrics"
                    "/sensors/face/sense/SenseUtils;->canUseProvider()Z\n"
                    "\n"
                    "    move-result v0\n"
                    "\n"
                    "    if-nez v0, :cond_0\n"
                )
                text = text[:insert_at] + injection + text[insert_at:]
                modified = True

        if ".method private getSenseProviders" not in text:
            sense_method = """
.method private getSenseProviders()Ljava/util/List;
    .locals 10

    new-instance v0, Ljava/util/ArrayList;

    invoke-direct {v0}, Ljava/util/ArrayList;-><init>()V

    new-instance v1, Landroid/hardware/face/FaceSensorPropertiesInternal;

    new-instance v5, Ljava/util/ArrayList;

    invoke-direct {v5}, Ljava/util/ArrayList;-><init>()V

    const/4 v8, 0x0

    const/4 v9, 0x0

    const/16 v2, 0x3f0

    const/4 v3, 0x1

    const/4 v4, 0x1

    const/4 v6, 0x1

    const/4 v7, 0x0

    invoke-direct/range {v1 .. v9}, Landroid/hardware/face/FaceSensorPropertiesInternal;-><init>(IIILjava/util/List;IZZZ)V

    new-instance v2, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iget-object v3, p0, Lcom/android/server/biometrics/sensors/face/FaceService$FaceServiceWrapper;->this$0:Lcom/android/server/biometrics/sensors/face/FaceService;

    invoke-virtual {v3}, Lcom/android/server/biometrics/sensors/face/FaceService;->getContext()Landroid/content/Context;

    move-result-object v3

    iget-object v4, p0, Lcom/android/server/biometrics/sensors/face/FaceService$FaceServiceWrapper;->this$0:Lcom/android/server/biometrics/sensors/face/FaceService;

    invoke-static {v4}, Lcom/android/server/biometrics/sensors/face/FaceService;->-$$Nest$fgetmBiometricStateCallback(Lcom/android/server/biometrics/sensors/face/FaceService;)Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    move-result-object v4

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/FaceService$FaceServiceWrapper;->this$0:Lcom/android/server/biometrics/sensors/face/FaceService;

    invoke-static {p0}, Lcom/android/server/biometrics/sensors/face/FaceService;->-$$Nest$fgetmLockoutResetDispatcher(Lcom/android/server/biometrics/sensors/face/FaceService;)Lcom/android/server/biometrics/sensors/LockoutResetDispatcher;

    move-result-object p0

    invoke-direct {v2, v3, v4, v1, p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;-><init>(Landroid/content/Context;Lcom/android/server/biometrics/sensors/BiometricStateCallback;Landroid/hardware/face/FaceSensorPropertiesInternal;Lcom/android/server/biometrics/sensors/LockoutResetDispatcher;)V

    invoke-interface {v0, v2}, Ljava/util/List;->add(Ljava/lang/Object;)Z

    return-object v0
.end method
"""
            text = text.rstrip() + "\n" + sense_method
            modified = True

        if modified:
            with open(wrapper, "w") as f:
                f.write(text)
            changed = True

    starter_req = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "server", "wm", "ActivityStarter$Request.smali"
        ),
    )
    if starter_req:
        with open(starter_req, "r") as f:
            text = f.read()
        if "maybeRedirectFaceEnroll" not in text:
            resolve_start = text.find(
                ".method resolveActivity("
                "Lcom/android/server/wm/ActivityTaskSupervisor;)V"
            )
            if resolve_start != -1:
                anchor = "    move-object/from16 v1, p0\n"
                pos = text.find(anchor, resolve_start)
                end = text.find("\n.end method", resolve_start)
                if pos != -1 and (end == -1 or pos < end):
                    insert_at = pos + len(anchor)
                    injection = (
                        "\n"
                        "    iget-object v0, v1, Lcom/android/server/wm/"
                        "ActivityStarter$Request;->intent:"
                        "Landroid/content/Intent;\n"
                        "\n"
                        "    invoke-static {v0}, Lcom/android/server/biometrics"
                        "/sensors/face/sense/SenseUtils;"
                        "->maybeRedirectFaceEnroll(Landroid/content/Intent;)V\n"
                    )
                    text = text[:insert_at] + injection + text[insert_at:]
                    with open(starter_req, "w") as f:
                        f.write(text)
                    changed = True

    scheduler = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "BiometricScheduler.smali",
        ),
    )
    if scheduler:
        with open(scheduler, "r") as f:
            text = f.read()
        if ":cond_a52_has_retriever" not in text:
            anchor_line = (
                "    iget-object v0, p0, Lcom/android/server/biometrics"
                "/sensors/BiometricScheduler;->mCurrentUserRetriever:"
                "Ljava/util/function/Supplier;\n"
            )
            if text.count(anchor_line) == 1:
                injection = (
                    "\n"
                    "    if-nez v0, :cond_a52_has_retriever\n"
                    "\n"
                    "    invoke-virtual {p0}, Lcom/android/server/biometrics"
                    "/sensors/BiometricScheduler;"
                    "->startNextOperationIfIdle()V\n"
                    "\n"
                    "    return-void\n"
                    "\n"
                    "    :cond_a52_has_retriever\n"
                )
                text = text.replace(anchor_line, anchor_line + injection, 1)
                with open(scheduler, "w") as f:
                    f.write(text)
                changed = True

    return changed


_A52SXQ_DOLBY_C2_RC = """service a52sxq_dolby_c2 /system_ext/bin/a52sxq-dolby-c2-service
    class main
    user mediacodec
    group camera drmrpc mediadrm
    ioprio rt 4
    task_profiles ProcessCapacityHigh
"""


_A52SXQ_DOLBY_C2_VINTF = """<manifest version="9.0" type="framework">
    <hal format="hidl" max-level="8">
        <name>android.hardware.media.c2</name>
        <transport>hwbinder</transport>
        <fqname>@1.2::IComponentStore/dolby</fqname>
    </hal>
</manifest>
"""


_A52SXQ_DOLBY_C2_FILE_CONTEXT = (
    r"/(system_ext|system/system_ext)/bin/a52sxq-dolby-c2-service "
    r"u:object_r:mediaswcodec_exec:s0"
)


def _a52sxq_dolby_c2_media_codecs(source_xml: str) -> bytes:
    """Build a standalone media_codecs_c2.xml from the Dolby
    dax3_media_codecs_dolby_audio.xml fragment: license comment plus the
    <Decoders> content rewrapped in <MediaCodecs>."""
    data = open(source_xml, "rb").read()
    m = re.search(rb"<Decoders>(.*)</Decoders>", data, re.S)
    if not m:
        raise ValueError("no <Decoders> in " + source_xml)
    header_end = data.find(b"-->")
    header = data[: header_end + 3] if header_end > 0 else b""
    doc = (
        header
        + b"\n<MediaCodecs>\n    <Decoders>"
        + m.group(1)
        + b"</Decoders>\n</MediaCodecs>\n"
    )
    ET.fromstring(doc)  # fail loudly on malformed XML
    return doc


def _install_a52sxq_dolby_c2(ctx: PatchContext) -> None:
    """Install the HIDL android.hardware.media.c2@1.2::IComponentStore/dolby
    service (Samsung eac3-joc/ac4 decoders), its init service, VINTF
    manifest, SELinux label and the media_codecs_c2.xml decoder entries."""
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    c2svc = os.path.join(repo_root, "modules", "dolby", "c2service")
    stock = os.path.join(repo_root, "a52sxq_stock", "dolby_c2")
    codecs_xml = os.path.join(stock, "etc", "dax3_media_codecs_dolby_audio.xml")

    lib_names = [
        os.path.join(c2svc, "libSecC2ComponentStore.so"),
    ] + [
        os.path.join(stock, "lib64", name)
        for name in (
            "libcodec2_soft_eac3dec.so",
            "libcodec2_soft_ac4dec.so",
            "libcodec2_soft_common.so",
            "libdeccfg.so",
            "libprofileparamstorage.so",
            "libstagefright_foundation_vendor.so",
        )
    ] + [
        os.path.join(stock, "apex17", name)
        for name in (
            "libcodec2_hidl@1.0.so",
            "libcodec2_hidl@1.1.so",
            "libcodec2_hidl@1.2.so",
        )
    ]
    service_bin = os.path.join(c2svc, "a52sxq-dolby-c2-service")
    missing = [
        p for p in [service_bin, codecs_xml, *lib_names] if not os.path.isfile(p)
    ]
    if missing:
        ctx.log(
            "Skipping a52sxq Dolby Codec2 install; missing: "
            + ", ".join(os.path.basename(p) for p in missing)
        )
        return

    bin_target = os.path.join(system_ext, "bin", "a52sxq-dolby-c2-service")
    fsops.copy_file(service_bin, bin_target)
    os.chmod(bin_target, 0o755)

    lib_dir = os.path.join(system_ext, "lib64", "dolby_c2")
    for source in lib_names:
        target = os.path.join(lib_dir, os.path.basename(source))
        fsops.copy_file(source, target)
        os.chmod(target, 0o644)

    # libstagefright_foundation.so is 28+1 bytes of DT_NEEDED/SONAME string
    # but does not exist outside the media apex; a same-length alias library
    # (libstagefright_foundatn14.so) with the vendor flavour's real content
    # keeps the dynamic loader happy without touching the apex namespace.
    vendor_lib = os.path.join(lib_dir, "libstagefright_foundation_vendor.so")
    with open(vendor_lib, "rb") as f:
        vendor_data = f.read()
    soname_old = b"libstagefright_foundation_vendor.so\x00"
    soname_new = b"libstagefright_foundatn14.so" + b"\x00" * 8
    assert len(soname_old) == len(soname_new) == 36
    if soname_old in vendor_data:
        vendor_data = vendor_data.replace(soname_old, soname_new)
        with open(vendor_lib, "wb") as f:
            f.write(vendor_data)
        alias = os.path.join(lib_dir, "libstagefright_foundatn14.so")
        with open(alias, "wb") as f:
            f.write(vendor_data)
        os.chmod(alias, 0o644)

    needed_old = b"libstagefright_foundation.so\x00"
    needed_new = b"libstagefright_foundatn14.so\x00"
    assert len(needed_old) == len(needed_new) == 29
    for name in (
        "libcodec2_soft_common.so",
        "libcodec2_soft_eac3dec.so",
        "libcodec2_soft_ac4dec.so",
    ):
        target = os.path.join(lib_dir, name)
        with open(target, "rb") as f:
            data = f.read()
        if needed_old in data:
            data = data.replace(needed_old, needed_new)
            with open(target, "wb") as f:
                f.write(data)

    rc_target = os.path.join(
        system_ext, "etc", "init", "a52sxq_dolby_c2.rc"
    )
    os.makedirs(os.path.dirname(rc_target), exist_ok=True)
    with open(rc_target, "w") as f:
        f.write(_A52SXQ_DOLBY_C2_RC)
    os.chmod(rc_target, 0o644)

    vintf_target = os.path.join(
        system_ext, "etc", "vintf", "manifest", "a52sxq_dolby_c2.xml"
    )
    os.makedirs(os.path.dirname(vintf_target), exist_ok=True)
    with open(vintf_target, "w") as f:
        f.write(_A52SXQ_DOLBY_C2_VINTF)
    os.chmod(vintf_target, 0o644)

    fc_path = os.path.join(
        system_ext, "etc", "selinux", "system_ext_file_contexts"
    )
    os.makedirs(os.path.dirname(fc_path), exist_ok=True)
    existing = ""
    if os.path.isfile(fc_path):
        existing = open(fc_path).read()
    if _A52SXQ_DOLBY_C2_FILE_CONTEXT not in existing:
        with open(fc_path, "a") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write(_A52SXQ_DOLBY_C2_FILE_CONTEXT + "\n")

    codecs_target = os.path.join(
        ctx.system_root(), "etc", "media_codecs_c2.xml"
    )
    os.makedirs(os.path.dirname(codecs_target), exist_ok=True)
    with open(codecs_target, "wb") as f:
        f.write(_a52sxq_dolby_c2_media_codecs(codecs_xml))
    os.chmod(codecs_target, 0o644)

    ctx.log("Installed a52sxq Dolby Codec2 service (IComponentStore/dolby)")


_A52DAX_PRIVAPP_XML = (
    b"<permissions>\n"
    b'    <privapp-permissions package="io.github.quxng.a52dax">\n'
    b'        <permission name="android.permission.MODIFY_AUDIO_ROUTING"/>\n'
    b"    </privapp-permissions>\n"
    b"</permissions>\n"
)


_A52DAX_FEATURES_XML = (
    b"<oplus-config>\n"
    b'    <oplus-feature name="oplus.software.audio.dolby_support"/>\n'
    b'    <oplus-feature name="oplus.software.audio.audioeffect_support"/>\n'
    b"</oplus-config>\n"
)


_A52DAX_SYSCONFIG_XML = (
    b"<config>\n"
    b'    <allow-in-power-save package="io.github.quxng.a52dax"/>\n'
    b'    <hidden-api-whitelisted-app package="io.github.quxng.a52dax"/>\n'
    b"</config>\n"
)


_A52DAX_AUDIO_EFFECTS_SHA256 = (
    "7dc84485903fb675a8713eef62908dda0d6804de2a220902456a5ad1374176fc"
)


_A52DAX_DAP_UUID = "6ab06da4-c516-4611-8166-452799218539"


def _a52sxq_dax_audio_effects_overlay(source: bytes) -> bytes:
    import hashlib
    import xml.etree.ElementTree as ET

    if hashlib.sha256(source).hexdigest() != _A52DAX_AUDIO_EFFECTS_SHA256:
        raise ValueError("unexpected vendor audio_effects.xml contents")
    edits = [
        (
            b"    </libraries>",
            b'        <library name="a52_dap" path="libswdap.so"/>\n',
        ),
        (
            b"    </effects>",
            b'        <effect name="a52_dap" library="a52_dap"'
            b' uuid="' + _A52DAX_DAP_UUID.encode() + b'"/>\n',
        ),
    ]
    for mark, extra in edits:
        if source.count(mark) != 1:
            raise ValueError("ambiguous audio_effects.xml layout")
        source = source.replace(mark, extra + mark)
    tree = ET.fromstring(source)
    if tree.find(
        "{*}effects/{*}effect[@uuid='" + _A52DAX_DAP_UUID + "']"
    ) is None:
        raise ValueError("DAX effect registration missing after patch")
    return source


def _install_a52sxq_dolby(ctx: PatchContext) -> None:
    """Install the full Dolby Atmos stack into the ROM: the A52Dax DAX/EQ
    bridge app with its permissions/features/sysconfig, and the patched
    vendor audio_effects.xml (a52_dap/libswdap) staged in system so the
    a52sxq init script can bind-mount it over /vendor/etc."""
    system_root = ctx.system_root()
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    apk_src = os.path.join(repo_root, "modules", "dolby", "bridge", "A52Dax.apk")
    vendor_img = os.path.join(repo_root, "a52sxq_stock", "bundle", "vendor.img")
    missing = [p for p in (apk_src, vendor_img) if not os.path.isfile(p)]
    if missing:
        ctx.log(
            "Skipping a52sxq Dolby Atmos install; missing: "
            + ", ".join(os.path.basename(p) for p in missing)
        )
        return

    apk_target = os.path.join(system_root, "priv-app", "A52Dax", "A52Dax.apk")
    os.makedirs(os.path.dirname(apk_target), exist_ok=True)
    fsops.copy_file(apk_src, apk_target)
    os.chmod(apk_target, 0o644)

    perm_target = os.path.join(
        system_root, "etc", "permissions", "privapp-permissions-a52dax.xml"
    )
    os.makedirs(os.path.dirname(perm_target), exist_ok=True)
    with open(perm_target, "wb") as f:
        f.write(_A52DAX_PRIVAPP_XML)
    os.chmod(perm_target, 0o644)

    system_ext = ctx.partition_dirs.get("system_ext")
    if system_ext:
        feat_target = os.path.join(
            system_ext, "etc", "permissions", "oplus.system.features_a52dax.xml"
        )
        os.makedirs(os.path.dirname(feat_target), exist_ok=True)
        with open(feat_target, "wb") as f:
            f.write(_A52DAX_FEATURES_XML)
        os.chmod(feat_target, 0o644)

    sysconfig_target = os.path.join(system_root, "etc", "sysconfig", "a52dax.xml")
    os.makedirs(os.path.dirname(sysconfig_target), exist_ok=True)
    with open(sysconfig_target, "wb") as f:
        f.write(_A52DAX_SYSCONFIG_XML)
    os.chmod(sysconfig_target, 0o644)

    import io as _io

    from port.fs.ext4 import Ext4Filesystem

    with Ext4Filesystem(vendor_img) as fs:
        buf = _io.BytesIO()
        fs.write_file(fs.lookup("etc/audio_effects.xml"), buf)
    patched = _a52sxq_dax_audio_effects_overlay(buf.getvalue())
    effects_target = os.path.join(system_root, "etc", "a52sxq", "audio_effects.xml")
    os.makedirs(os.path.dirname(effects_target), exist_ok=True)
    with open(effects_target, "wb") as f:
        f.write(patched)
    os.chmod(effects_target, 0o644)

    fc_path = os.path.join(system_root, "etc", "selinux", "plat_file_contexts")
    if os.path.isfile(fc_path):
        fc_line = (
            "/(system/)?etc/a52sxq/audio_effects\\.xml "
            "u:object_r:vendor_configs_file:s0"
        )
        existing = open(fc_path).read()
        if "audio_effects\\.xml" not in existing:
            with open(fc_path, "a") as f:
                if existing and not existing.endswith("\n"):
                    f.write("\n")
                f.write(fc_line + "\n")

    ctx.log("Installed a52sxq Dolby Atmos (A52Dax + audio_effects overlay)")


def _extract_apk_v2_cert_hex(apk_path: str) -> str | None:
    """Return the lowercase DER hex of the first signer certificate from an
    APK's v2/v3 signing block (pair ids 0x7109871a / 0xf05368c0), or None
    when the APK has no signing block."""
    import struct

    with open(apk_path, "rb") as f:
        data = f.read()
    eocd = data.rfind(b"PK\x05\x06")
    if eocd < 0:
        return None
    cd_off = struct.unpack_from("<I", data, eocd + 16)[0]
    if cd_off < 32 or data[cd_off - 16 : cd_off] != b"APK Sig Block 42":
        return None
    blk_size = struct.unpack_from("<Q", data, cd_off - 24)[0]

    def read_lp(buf: bytes, pos: int) -> tuple[int, bytes]:
        n = struct.unpack_from("<I", buf, pos)[0]
        return pos + 4 + n, buf[pos + 4 : pos + 4 + n]

    pos = cd_off - blk_size
    end = cd_off - 24
    while pos + 12 <= end:
        seq_len = struct.unpack_from("<Q", data, pos)[0]
        seq_end = pos + 8 + seq_len
        if seq_end > end:
            return None
        pair_id = struct.unpack_from("<I", data, pos + 8)[0]
        if pair_id in (0x7109871A, 0xF05368C0):
            val = data[pos + 12 : seq_end]
            _p, signers = read_lp(val, 0)
            _p, signer = read_lp(signers, 0)
            p, signed_data = read_lp(signer, 0)
            p, _digests = read_lp(signed_data, 0)
            p, certs = read_lp(signed_data, p)
            _p, cert = read_lp(certs, 0)
            return cert.hex()
        pos = seq_end
    return None


_A52SXQ_ENFORCING_CIL = """\
; a52sxq enforcing sepolicy: stub display panel feature service + init
; helper domain + allow rules for AVCs observed on the permissive build.
(type a52sxq_displaypanelfeature_service)
(roletype object_r a52sxq_displaypanelfeature_service)
(typeattributeset service_manager_type (a52sxq_displaypanelfeature_service))
(typeattributeset system_api_service (a52sxq_displaypanelfeature_service))
(allow system_server a52sxq_displaypanelfeature_service (service_manager (add find)))
(allow domain a52sxq_displaypanelfeature_service (service_manager (find)))
(type a52sxq_cryptoeng_service)
(roletype object_r a52sxq_cryptoeng_service)
(typeattributeset service_manager_type (a52sxq_cryptoeng_service))
(typeattributeset system_api_service (a52sxq_cryptoeng_service))
(allow system_server a52sxq_cryptoeng_service (service_manager (add find)))
(allow system_app a52sxq_cryptoeng_service (service_manager (find)))
(allow platform_app a52sxq_cryptoeng_service (service_manager (find)))
(allow priv_app a52sxq_cryptoeng_service (service_manager (find)))
(type a52sxq_init)
(roletype object_r a52sxq_init)
(typeattributeset domain (a52sxq_init))
(typepermissive a52sxq_init)
(allow init a52sxq_init (process (transition rlimitinh siginh noatsecure)))
(allow a52sxq_init shell_exec (file (execute read open getattr map execute_no_trans)))
(allow a52sxq_init toolbox_exec (file (execute read open getattr map execute_no_trans)))
(allow a52sxq_init system_file (file (execute read open getattr map execute_no_trans)))
(allow a52sxq_init vendor_configs_file (file (mounton getattr read open)))
(allow a52sxq_init shell_data_file (dir (search)))
(allow a52sxq_init shell_data_file (file (read open getattr)))
(allow system_server sysfs_lcd_writable (file (read write open getattr)))
(allow system_server sysfs_battery (file (read write open getattr)))
(allow system_server sysfs_touchscreen_writable (file (read write open getattr)))
(allow system_server logd_exec (file (getattr read open map execute execute_no_trans)))
(allow system_server zygote (binder (call transfer)))
(allow zygote system_server (binder (transfer)))
(allow system_suspend sysfs_battery (file (read open getattr)))
(allow netd proc_net (dir (add_name write)))
(allow netd proc_net (file (create read write open getattr)))
(allow hal_graphics_allocator_default device (chr_file (ioctl read write open getattr)))
(allow mediaserver device (chr_file (ioctl read write open getattr)))
(allow mediacodec device (chr_file (ioctl read write open getattr)))
(allow hal_thermal_default sysfs (file (read open getattr)))
(allow vendor_hal_perf_default vendor_sysfs_msm_perf (dir (add_name write)))
(allow vendor_hal_perf_default vendor_sysfs_msm_perf (file (create read write open getattr)))
(allow vendor_hal_perf_default sysfs_devices_system_cpu (dir (add_name write)))
(allow vendor_hal_perf_default sysfs_devices_system_cpu (file (create read write open getattr)))
(allow vendor_hal_perf_default vendor_sysfs_devfreq (dir (add_name write)))
(allow vendor_hal_perf_default vendor_sysfs_devfreq (file (create read write open getattr)))
(allow vendor_hal_perf_default sysfs (dir (add_name write)))
(allow vendor_hal_perf_default sysfs (file (create read write open getattr)))
(allow system_app vendor_system_prop (file (read open getattr map)))
(allow priv_app vendor_system_prop (file (read open getattr map)))
(allow priv_app_36 vendor_system_prop (file (read open getattr map)))
(allow engineermode_app vendor_system_prop (file (read open getattr map)))
(allow device_as_webcam vendor_system_prop (file (read open getattr map)))
(allow cameraserver init (unix_stream_socket (connectto)))
(allow cameraserver property_socket (sock_file (write)))
(allow platform_app sysfs_net (dir (search)))
(allow platform_app sysfs_net (file (read open getattr)))
(allow mediaprovider vendor_hal_perf2_service (service_manager (find)))
(allow device_as_webcam vendor_hal_perf2_service (service_manager (find)))

; qzcs3/oplus-charger-hal ICharger service domain.  Permissive for the first
; enforcing builds: remaining AVCs land in a52sxq_boot_avcs.cil after
; on-device validation.
(type a52sxq_charger)
(roletype object_r a52sxq_charger)
(typeattributeset domain (a52sxq_charger))
(typeattributeset coredomain (a52sxq_charger))
(typepermissive a52sxq_charger)
(type a52sxq_charger_exec)
(roletype object_r a52sxq_charger_exec)
(typeattributeset file_type (a52sxq_charger_exec))
(typeattributeset exec_type (a52sxq_charger_exec))
(typeattributeset system_file_type (a52sxq_charger_exec))
(type a52sxq_charger_service)
(roletype object_r a52sxq_charger_service)
(typeattributeset service_manager_type (a52sxq_charger_service))
(typeattributeset system_api_service (a52sxq_charger_service))
(allow init a52sxq_charger_exec (file (execute read open getattr map execute_no_trans)))
(allow init a52sxq_charger (process (transition rlimitinh siginh noatsecure)))
(allow a52sxq_charger a52sxq_charger_exec (file (execute read open getattr map entrypoint)))
(allow a52sxq_charger servicemanager (binder (call transfer)))
(allow servicemanager a52sxq_charger (binder (call transfer)))
(allow a52sxq_charger a52sxq_charger_service (service_manager (add find)))
(allow system_server a52sxq_charger_service (service_manager (find)))
(allow system_server a52sxq_charger (binder (call transfer)))
(allow system_app a52sxq_charger_service (service_manager (find)))
(allow system_app a52sxq_charger (binder (call transfer)))
(allow platform_app a52sxq_charger_service (service_manager (find)))
(allow platform_app a52sxq_charger (binder (call transfer)))
(allow priv_app a52sxq_charger_service (service_manager (find)))
(allow priv_app a52sxq_charger (binder (call transfer)))
(allow hal_health_default a52sxq_charger_service (service_manager (find)))
(allow hal_health_default a52sxq_charger (binder (call transfer)))
(allow domain a52sxq_charger_service (service_manager (find)))
(allow coredomain a52sxq_charger (binder (call transfer)))
(allow a52sxq_charger sysfs_batteryinfo (file (read write open getattr)))
(allow a52sxq_charger sysfs_batteryinfo (dir (search)))
(allow a52sxq_charger sysfs (file (read write open getattr)))
(allow a52sxq_charger sysfs (dir (search)))
(allow a52sxq_charger self (netlink_kobject_uevent_socket (create bind read write setopt getopt)))
(allow a52sxq_charger property_socket (sock_file (write)))
(allow a52sxq_charger init (unix_stream_socket (connectto)))
(allow a52sxq_charger system_prop (file (read open getattr map)))
(allow a52sxq_charger vendor_system_prop (file (read open getattr map)))
(allow a52sxq_charger sysfs_battery (file (read write open getattr)))
(allow a52sxq_charger sysfs_battery (dir (search read open getattr)))
(allow a52sxq_charger sysfs_battery_writable (file (read write open getattr)))
(allow init sysfs_battery_writable (file (setattr)))
(allow system_suspend sysfs (file (read open getattr)))
(allow audioserver hal_audio_default (process (getsched)))
(allow hal_power_default platform_app (process (setsched)))
(allow system_app sysfs_battery (dir (search)))
(allow system_app sysfs_battery (file (read open getattr)))
(allow hal_power_default sysfs_devices_system_cpu (file (read write open getattr)))
(allow hal_power_default sysfs_devices_system_cpu (dir (search read open getattr)))
(allow init sysfs_devices_system_cpu (file (read write open getattr)))
(allow init sysfs_zram (file (read write open getattr)))
(allow init sysfs_lru_gen_enabled (file (read write open getattr)))
(allow init proc (file (read write open getattr)))
(allow hal_power_default appdomain (process (setsched)))
(allow oiface vendor_sysfs_kgsl (file (read open getattr)))
(allow oiface vendor_sysfs_kgsl_gpuclk (file (read open getattr)))
(allow oiface a52sxq_touchpanel_proc (dir (search read open getattr)))
(allow oiface a52sxq_touchpanel_proc (file (read write open getattr)))
(allow oiface sysfs_battery (dir (search read open getattr)))
(allow oiface sysfs_battery (file (read open getattr)))
(allow gatekeeperd a52sxq_cryptoeng_service (service_manager (find)))
(allow audioserver appdomain (process (getsched)))
(allow cameraserver vendor_display_prop (file (read open getattr map)))
(allow cameraserver vendor_perf_service (service_manager (find)))
(allow hal_camera_default system_prop (file (read open getattr map)))
"""


def _patch_a52sxq_usb_init(ctx: PatchContext) -> None:
    """Fix USB picker + USB ADB against Samsung's ffs-mtp vendor stack.

    ColorOS's init.usb.configfs.rc races with Samsung's init.qcom.usb.rc:
    - the Wi-Fi-ADB "none" block clears sys.usb.ffs.ready while adbd keeps
      running (tls_server), permanently blocking every later ffs trigger;
    - unguarded mtp.gs0/ptp.gs1 triggers bind UDC before Samsung's
      vendor.usb.use_ffs_mtp=1 ffs.mtp/ffs.ptp triggers can run;
    - cleanup only removes f1..f3 (Samsung binds up to f9 + os_desc/b.1).
    Also drops the boot-time persist.vendor.usb.config clobber in init.usb.rc
    (Samsung's empty string matches `*` and wipes sys.usb.config at boot).
    """
    system = ctx.system_root()
    if not system:
        return

    rc = os.path.join(system, "etc", "init", "hw", "init.usb.configfs.rc")
    if not os.path.isfile(rc):
        ctx.log(f"WARNING: {rc} not found; USB ffs-mtp fix skipped")
    else:
        with open(rc, "r") as f:
            text = f.read()
        if "# a52sxq ffs-mtp usb fix" not in text:
            # 1. Keep sys.usb.ffs.ready at 1 in the Wi-Fi ADB "none" block:
            #    adbd stays alive with tls_server enabled and never re-opens
            #    /dev/usb-ffs/adb/ep0, so clearing ffs.ready deadlocks every
            #    later ffs trigger (adb, mtp,adb, ...).
            tls_none = (
                "on property:sys.usb.config=none && property:sys.usb.configfs=1 "
                "&& property:persist.adb.tls_server.enable=1\n"
                '    write /config/usb_gadget/g1/UDC "none"\n'
                "    setprop sys.usb.ffs.ready 0\n"
            )
            tls_none_fixed = (
                "on property:sys.usb.config=none && property:sys.usb.configfs=1 "
                "&& property:persist.adb.tls_server.enable=1\n"
                '    write /config/usb_gadget/g1/UDC "none"\n'
            )
            if tls_none in text:
                text = text.replace(tls_none, tls_none_fixed, 1)

            # 2. Expand gadget teardown f1..f3 -> f1..f9 + os_desc/b.1
            #    (matches Samsung's init.qcom.usb.rc cleanup).
            old_rm = (
                "    rm /config/usb_gadget/g1/configs/b.1/f1\n"
                "    rm /config/usb_gadget/g1/configs/b.1/f2\n"
                "    rm /config/usb_gadget/g1/configs/b.1/f3\n"
            )
            new_rm = (
                "".join(
                    f"    rm /config/usb_gadget/g1/configs/b.1/f{i}\n"
                    for i in range(1, 10)
                )
                + "    rm /config/usb_gadget/g1/os_desc/b.1\n"
            )
            text = text.replace(old_rm, new_rm)

            # 3. Gate the legacy mtp.gs0 / ptp.gs1 triggers to non-ffs vendor
            #    stacks so they never bind UDC first on Samsung.
            legacy = [
                (
                    "on property:sys.usb.config=mtp && property:sys.usb.configfs=1\n",
                    "on property:sys.usb.config=mtp && property:sys.usb.configfs=1 "
                    "&& property:vendor.usb.use_ffs_mtp=0\n",
                ),
                (
                    "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=mtp,adb"
                    " && property:sys.usb.configfs=1\n",
                    "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=mtp,adb"
                    " && property:sys.usb.configfs=1"
                    " && property:vendor.usb.use_ffs_mtp=0\n",
                ),
                (
                    "on property:sys.usb.config=ptp && property:sys.usb.configfs=1\n",
                    "on property:sys.usb.config=ptp && property:sys.usb.configfs=1 "
                    "&& property:vendor.usb.use_ffs_mtp=0\n",
                ),
                (
                    "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=ptp,adb"
                    " && property:sys.usb.configfs=1\n",
                    "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=ptp,adb"
                    " && property:sys.usb.configfs=1"
                    " && property:vendor.usb.use_ffs_mtp=0\n",
                ),
            ]
            for old_line, new_line in legacy:
                text = text.replace(old_line, new_line, 1)

            # 4. Add ffs.mtp / ffs.ptp triggers for Samsung's use_ffs_mtp=1 stack
            #    (MtpService expects /dev/usb-ffs/mtp per sys.usb.mtp.device_type=3).
            #    Clear f1..f9 + os_desc/b.1 first so symlink never fails with EEXIST
            #    when racing with vendor's init.qcom.usb.rc triggers.
            rm_lines = (
                "".join(
                    f"    rm /config/usb_gadget/g1/configs/b.1/f{i}\n"
                    for i in range(1, 10)
                )
                + "    rm /config/usb_gadget/g1/os_desc/b.1\n"
            )
            ffs_block = (
                "\n# a52sxq ffs-mtp usb fix: Samsung vendor uses ffs.mtp/ffs.ptp\n"
                "on property:sys.usb.config=mtp && property:sys.usb.configfs=1"
                " && property:vendor.usb.use_ffs_mtp=1\n"
                + rm_lines
                + "    write /config/usb_gadget/g1/idVendor 0x18d1\n"
                "    write /config/usb_gadget/g1/idProduct 0x4ee1\n"
                '    write /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration "mtp"\n'
                "    symlink /config/usb_gadget/g1/functions/ffs.mtp"
                " /config/usb_gadget/g1/configs/b.1/f1\n"
                "    symlink /config/usb_gadget/g1/configs/b.1"
                " /config/usb_gadget/g1/os_desc/b.1\n"
                "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
                "    setprop sys.usb.state ${sys.usb.config}\n"
                "\n"
                "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=mtp,adb"
                " && property:sys.usb.configfs=1"
                " && property:vendor.usb.use_ffs_mtp=1\n"
                + rm_lines
                + "    write /config/usb_gadget/g1/idVendor 0x18d1\n"
                "    write /config/usb_gadget/g1/idProduct 0x4ee2\n"
                '    write /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration "mtp_adb"\n'
                "    symlink /config/usb_gadget/g1/functions/ffs.mtp"
                " /config/usb_gadget/g1/configs/b.1/f1\n"
                "    symlink /config/usb_gadget/g1/functions/ffs.adb"
                " /config/usb_gadget/g1/configs/b.1/f2\n"
                "    symlink /config/usb_gadget/g1/configs/b.1"
                " /config/usb_gadget/g1/os_desc/b.1\n"
                "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
                "    setprop sys.usb.state ${sys.usb.config}\n"
                "\n"
                "on property:sys.usb.config=ptp && property:sys.usb.configfs=1"
                " && property:vendor.usb.use_ffs_mtp=1\n"
                + rm_lines
                + "    write /config/usb_gadget/g1/idVendor 0x18d1\n"
                "    write /config/usb_gadget/g1/idProduct 0x4ee5\n"
                '    write /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration "ptp"\n'
                "    symlink /config/usb_gadget/g1/functions/ffs.ptp"
                " /config/usb_gadget/g1/configs/b.1/f1\n"
                "    symlink /config/usb_gadget/g1/configs/b.1"
                " /config/usb_gadget/g1/os_desc/b.1\n"
                "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
                "    setprop sys.usb.state ${sys.usb.config}\n"
                "\n"
                "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=ptp,adb"
                " && property:sys.usb.configfs=1"
                " && property:vendor.usb.use_ffs_mtp=1\n"
                + rm_lines
                + "    write /config/usb_gadget/g1/idVendor 0x18d1\n"
                "    write /config/usb_gadget/g1/idProduct 0x4ee6\n"
                '    write /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration "ptp_adb"\n'
                "    symlink /config/usb_gadget/g1/functions/ffs.ptp"
                " /config/usb_gadget/g1/configs/b.1/f1\n"
                "    symlink /config/usb_gadget/g1/functions/ffs.adb"
                " /config/usb_gadget/g1/configs/b.1/f2\n"
                "    symlink /config/usb_gadget/g1/configs/b.1"
                " /config/usb_gadget/g1/os_desc/b.1\n"
                "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
                "    setprop sys.usb.state ${sys.usb.config}\n"
            )
            text += ffs_block
            with open(rc, "w") as f:
                f.write(text)
            ctx.log(
                "Patched init.usb.configfs.rc for Samsung ffs-mtp USB stack"
            )

    usb_rc = os.path.join(system, "etc", "init", "hw", "init.usb.rc")
    if not os.path.isfile(usb_rc):
        ctx.log(f"WARNING: {usb_rc} not found; init.usb.rc clobber fix skipped")
    else:
        with open(usb_rc, "r") as f:
            text = f.read()
        if "# a52sxq ffs-mtp usb fix" not in text:
            clobber = (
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
            if clobber in text:
                text = text.replace(
                    clobber,
                    "# a52sxq ffs-mtp usb fix: dropped boot-time"
                    " persist.vendor.usb.config clobber (Samsung's empty"
                    " value matched '*')\n",
                    1,
                )
                with open(usb_rc, "w") as f:
                    f.write(text)
                ctx.log(
                    "Dropped persist.vendor.usb.config boot clobber in init.usb.rc"
                )


def _patch_a52sxq_libui_fod_usage(ctx: PatchContext) -> bool:
    """Allow gralloc usage bit 34 (0x400000933L optical FOD spot) in /system/lib64/libui.so."""
    system_root = ctx.system_root()
    if not system_root:
        return False
    libui = os.path.join(system_root, "lib64", "libui.so")
    if not os.path.isfile(libui):
        return False

    old = bytes.fromhex("e8ffdff289ffdff2")
    new = bytes.fromhex("68ffdff209ffdff2")
    with open(libui, "rb") as f:
        data = f.read()

    if data.count(new) == 1 and old not in data:
        return False
    if data.count(old) != 1:
        ctx.log(
            "WARNING: unexpected libui.so gralloc usage mask pattern; skipped FOD bit-34 patch"
        )
        return False

    offset = data.index(old)
    patched = data[:offset] + new + data[offset + len(old) :]
    tmp_path = libui + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(patched)
    os.replace(tmp_path, libui)
    ctx.log(
        f"Patched libui.so at 0x{offset:x} to accept optical FOD gralloc bit 34"
    )
    return True


# (relative libimsmedia.so path, ((old bytes, new bytes), ...)).
# ImsMediaAudioPlayer waits only 100 ms in Start() (0x05f5e100) and 300 ms in
# restartAudioStream() (0x11e1a300) for AAudioStream_waitForStateChange, while
# ImsMediaAudioSource uses 1000 ms (0x3b9aca00). During a Wi-Fi Calling call
# answer, AudioFlinger's compress_voip HAL switch blocks for ~321 ms, so the
# 100 ms wait returns AAUDIO_ERROR_TIMEOUT, deletes the decoder, and leaves
# RX silent for the rest of the call. Raise both Player timeouts to 1000 ms.
_IMSMEDIA_AAUDIO_TIMEOUT_PATCHES = (
    (
        os.path.join("lib64", "libimsmedia.so"),
        (
            (
                bytes.fromhex("600640f903209c52e233009161008052a3bea072"),
                bytes.fromhex("600640f903409952e2330091610080524373a772"),
            ),
            (
                bytes.fromhex("600640f903609452e203009161008052233ca272"),
                bytes.fromhex("600640f903409952e2030091610080524373a772"),
            ),
        ),
    ),
    (
        os.path.join("lib", "libimsmedia.so"),
        (
            (
                bytes.fromhex("4ef200116068c0f2f55103aacde90016032128f0d2ea"),
                bytes.fromhex("4cf600216068c3f69a3103aacde90016032128f0d2ea"),
            ),
            (
                bytes.fromhex("4af200316068c1f2e11103aacde90016032128f0d4e8"),
                bytes.fromhex("4cf600216068c3f69a3103aacde90016032128f0d4e8"),
            ),
        ),
    ),
)


def _patch_a52sxq_imsmedia_aaudio_timeout(ctx: PatchContext) -> bool:
    """Raise ImsMediaAudioPlayer AAudio start timeouts to 1000 ms.

    Fixes one-way Wi-Fi Calling audio (TX works, RX silent) caused by
    AAUDIO_ERROR_TIMEOUT in ImsMediaAudioPlayer::Start() when the
    compress_voip HAL device switch blocks AudioFlinger for ~321 ms.
    """
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return False

    changed = False
    found = False
    for rel_path, patterns in _IMSMEDIA_AAUDIO_TIMEOUT_PATCHES:
        path = os.path.join(system_ext, rel_path)
        if not os.path.isfile(path):
            continue
        found = True
        with open(path, "rb") as f:
            data = f.read()
        original = data
        ok = True
        for old, new in patterns:
            if data.count(old) == 1:
                data = data.replace(old, new, 1)
            elif data.count(new) == 1:
                continue
            else:
                ok = False
                ctx.log(
                    f"WARNING: unexpected {rel_path} AAudio timeout pattern; "
                    "skipped IMS media timeout patch"
                )
                break
        if ok and data != original:
            tmp_path = path + ".tmp"
            with open(tmp_path, "wb") as f:
                f.write(data)
            os.replace(tmp_path, path)
            ctx.log(
                f"Patched {rel_path} AAudio player start timeouts to 1000 ms"
            )
            changed = True
    if not found:
        ctx.log(
            "WARNING: libimsmedia.so not found; skipped AAudio timeout patch"
        )
    return changed


_BT_APEX_FIX_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "device", "a52sxq", "bt_apex_fix",
)


def install_a52sxq_bt_apex_fix(
    system_ext: str, permissive: bool = False, script_mode: int = 0o755
) -> int:
    """Binds Bluetooth libraries matching the a52sxq stack over the donor's APEX.

    Returns the number of files installed.
    """
    copied = 0
    for relative, mode in (
        (os.path.join("etc", "init", "init.a52sxq_bt.rc"), 0o644),
        (os.path.join("bin", "a52sxq-bt-apex-fix.sh"), script_mode),
    ):
        source = os.path.join(_BT_APEX_FIX_DIR, relative)
        if not os.path.isfile(source):
            continue
        target = os.path.join(system_ext, relative)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        fsops.copy_file(source, target)
        if permissive and relative.endswith(".rc"):
            fsops.sub_lines(target, r"u:r:a52sxq_init:s0", r"u:r:su:s0")
        os.chmod(target, mode)
        copied += 1
    return copied
