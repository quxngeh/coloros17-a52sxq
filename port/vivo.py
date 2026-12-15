"""Vivo OriginOS vendor support for the direct a52sxq port."""

import io
import os
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile

from port.core import binary, fsops
from port.core.context import PatchContext
from port.core.framework import edit_framework
from port.extractor.formats.payload import extract_payload
from port.fs import detect_filesystem, unpack_filesystem

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HYPEROS_ASSETS_DIR = os.path.join(REPO_ROOT, "device", "a52sxq", "hyperos")

NEUTRAL_OEM_ZIPS = (
    ("vgc_V000_PD2425MA.zip", "vgc"),
    ("oem_PD2425_ALL_IN_ONE_01.zip", "oem"),
)

_DROP_INIT_IMPORTS = {
    "/init.vivo.project.rc",
    "/init.vivo.platform.rc",
    "/system/etc/init/hw/init.vivo.zygote64.rc",
    "/vendor/etc/init/hw/init.factory.rc",
    "/vendor/vgc/vgc.rc",
    "/mnt/vendor/vgc/vgc.rc",
}

_BPF_BIND_MOUNTS = (
    (
        "bin/netbpfload_a52sxq",
        "/apex/com.android.tethering/bin/netbpfload",
    ),
    (
        "lib64/libnetd_updatable_a52sxq.so",
        "/apex/com.android.tethering/lib64/libnetd_updatable.so",
    ),
    (
        "lib64/libservice-connectivity_a52sxq.so",
        "/apex/com.android.tethering/lib64/libservice-connectivity.so",
    ),
)


def get_display_name(ctx: PatchContext) -> str | None:
    system_prop = ctx.partition_prop("system")
    if not system_prop:
        return None
    display = system_prop.get_value("ro.vivo.os.build.display.id")
    version = system_prop.get_value("ro.vivo.os.version")
    if display and version:
        return f"{display} [{version}]"
    return display or None


def _extract_nested_payload(
    ctx: PatchContext,
    firmware_path: str,
    zip_name: str,
    partition: str,
    work_dir: str,
) -> str | None:
    """Extracts one small nested oem_zip payload and returns its inner tree."""
    if not firmware_path or not zipfile.is_zipfile(firmware_path):
        return None
    suffix = "/" + zip_name
    with zipfile.ZipFile(firmware_path) as outer:
        matches = [
            name
            for name in outer.namelist()
            if name == zip_name or name.endswith(suffix)
        ]
        if not matches:
            return None
        nested_data = outer.read(sorted(matches)[0])

    with zipfile.ZipFile(io.BytesIO(nested_data)) as nested:
        payload_member = next(
            (
                name
                for name in nested.namelist()
                if os.path.basename(name) == "payload.bin"
            ),
            None,
        )
        if payload_member is None:
            return None
        payload_path = os.path.join(work_dir, f"{partition}-payload.bin")
        with (
            nested.open(payload_member) as source,
            open(payload_path, "wb") as out,
        ):
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)

    raw_dir = os.path.join(work_dir, "raw")
    extract_payload(
        payload_path,
        raw_dir,
        target_partitions={partition},
    )
    image = os.path.join(raw_dir, partition + ".img")
    if not os.path.isfile(image):
        return None
    unpacked = os.path.join(work_dir, "unpacked")
    fs_type = detect_filesystem(image)
    if unpack_filesystem(image, unpacked, fs_type=fs_type) != 0:
        return None

    inner = os.path.join(unpacked, partition)
    if os.path.isdir(inner):
        return inner
    if os.path.isfile(os.path.join(unpacked, partition + ".prop")):
        return unpacked
    return None


def merge_neutral_oem_zip(
    ctx: PatchContext, firmware_path: str | None = None
) -> dict[str, bool]:
    """Merges only the tiny neutral V000/ALL_IN_ONE_01 configuration trees.

    Carrier V1901/ALL_IN_ONE_02 variants and both DYN payloads are deliberately
    ignored for the boot-first port. Failures are non-fatal because the main
    system image already contains the boot-critical framework.
    """
    merged: dict[str, bool] = {}
    if not firmware_path or not zipfile.is_zipfile(firmware_path):
        ctx.log("No OriginOS oem_zip source; neutral VGC/OEM merge skipped")
        return merged

    with tempfile.TemporaryDirectory(prefix="originos-oem-") as work_dir:
        for zip_name, partition in NEUTRAL_OEM_ZIPS:
            try:
                inner = _extract_nested_payload(
                    ctx, firmware_path, zip_name, partition, work_dir
                )
            except (
                OSError,
                RuntimeError,
                ValueError,
                zipfile.BadZipFile,
            ) as exc:
                ctx.log(
                    f"WARNING: nested {zip_name} extraction skipped: {exc}"
                )
                inner = None
            if not inner:
                continue
            target = os.path.join(ctx.partition_dirs["system"], partition)
            fsops.mkdirp(target)
            # copytree includes dotfiles such as .oem.prop/.vgc.prop; the
            # glob-based fsops.copy_into would silently skip them.
            shutil.copytree(
                inner, target, symlinks=True, dirs_exist_ok=True
            )
            merged[partition] = True
            ctx.log(
                f"Merged neutral {partition} configuration from {zip_name}"
            )

    ctx.log("Skipped DYN and carrier-specific oem_zip variants")
    return merged


def _service_executable_missing(rootfs: str, executable: str) -> bool:
    if not executable:
        return False
    # Vivo's vendor services are SM8650/vendor-image programs. They are not
    # present in Samsung's stock a52sxq vendor image and must not autostart.
    if executable.startswith(("/vendor/", "/system/vendor/")):
        return True
    if executable.startswith("/system_ext/"):
        local = os.path.join(
            rootfs, "system", "system_ext", executable[len("/system_ext/") :]
        )
    elif executable.startswith("/system/"):
        local = os.path.join(rootfs, "system", executable[len("/system/") :])
    elif executable.startswith("/"):
        local = os.path.join(rootfs, executable.lstrip("/"))
    else:
        return False
    return not os.path.lexists(local)


def _audit_vivo_init(ctx: PatchContext) -> dict[str, object]:
    """Removes unresolved Vivo imports and disables missing autostart services."""
    rootfs = ctx.partition_dirs.get("system")
    result: dict[str, object] = {
        "imports": [],
        "services": [],
        "configstore": False,
    }
    if not rootfs:
        return result
    path = os.path.join(rootfs, "init.vivo.rc")
    if not os.path.isfile(path):
        return result

    with open(path, encoding="utf-8", errors="surrogateescape") as stream:
        original_lines = stream.readlines()

    removed_imports: list[str] = []
    filtered: list[str] = []
    for line in original_lines:
        if line.startswith("import "):
            target = line.split(None, 1)[1].strip()
            missing_vgc = target == "/vgc/vgc.rc" and not os.path.isfile(
                os.path.join(rootfs, "vgc", "vgc.rc")
            )
            if (
                target in _DROP_INIT_IMPORTS
                or target == "/init.${ro.vivo.project}.rc"
                or missing_vgc
            ):
                removed_imports.append(target)
                continue
        filtered.append(line)

    services: list[tuple[int, str, str, bool]] = []
    in_service = False
    service_pos = 0
    service_name = ""
    service_exe = ""
    service_disabled = False

    def finish_service() -> None:
        if in_service and not service_disabled:
            services.append(
                (service_pos, service_name, service_exe, service_disabled)
            )

    output: list[str] = []
    for line in filtered:
        if line.startswith("service "):
            if in_service:
                finish_service()
            parts = line.split()
            in_service = True
            service_pos = len(output)
            service_name = parts[1] if len(parts) > 1 else ""
            service_exe = parts[2] if len(parts) > 2 else ""
            service_disabled = False
        elif in_service and (line.startswith((" ", "\t")) or not line.strip()):
            if line.strip() == "disabled":
                service_disabled = True
        elif in_service:
            finish_service()
            in_service = False
        output.append(line)
    if in_service:
        finish_service()

    insertions: list[tuple[int, str]] = []
    for pos, name, executable, _disabled in services:
        if _service_executable_missing(rootfs, executable) or name == "bspconfigd":
            insertions.append((pos, name))
    for pos, name in reversed(insertions):
        output.insert(pos + 1, "    disabled\n")

    bspconfigd_commented = False
    for index, line in enumerate(output):
        stripped = line.strip()
        if stripped == "start bspconfigd":
            indent = line[: len(line) - len(line.lstrip())]
            newline = "\n" if line.endswith("\n") else ""
            output[index] = f"{indent}# start bspconfigd{newline}"
            bspconfigd_commented = True
        elif stripped in ("# start bspconfigd", "#start bspconfigd"):
            bspconfigd_commented = True

    if removed_imports or insertions or bspconfigd_commented:
        with open(
            path, "w", encoding="utf-8", errors="surrogateescape"
        ) as stream:
            stream.writelines(output)
    if removed_imports:
        ctx.log(
            "Removed unresolved Vivo init imports: "
            + ", ".join(removed_imports)
        )
    if insertions:
        names = [name for _pos, name in insertions]
        ctx.log(
            "Disabled Vivo init services with missing executables: "
            + ", ".join(names)
        )

    init_rc = os.path.join(ctx.system_root(), "etc", "init", "hw", "init.rc")
    if os.path.isfile(init_rc):
        with open(
            init_rc, encoding="utf-8", errors="surrogateescape"
        ) as stream:
            text = stream.read()
        start_line = "    start vivo-configstore-hal-1-0\n"
        if start_line in text:
            text = text.replace(start_line, "", 1)
            with open(
                init_rc, "w", encoding="utf-8", errors="surrogateescape"
            ) as stream:
                stream.write(text)
            result["configstore"] = True
            ctx.log("Removed startup of absent vivo-configstore-hal-1-0")

    if bspconfigd_commented:
        ctx.log("Disabled Vivo bspconfigd bootloader check")
    result["imports"] = removed_imports
    result["services"] = [name for _pos, name in insertions]
    result["bspconfigd"] = bspconfigd_commented
    return result


def _append_prop_line(path: str, line: str) -> None:
    fsops.mkdirp(os.path.dirname(path))
    needs_newline = False
    if os.path.isfile(path) and os.path.getsize(path):
        with open(path, "rb") as stream:
            stream.seek(-1, os.SEEK_END)
            needs_newline = stream.read(1) != b"\n"
    with open(path, "a", encoding="utf-8", errors="surrogateescape") as stream:
        if needs_newline:
            stream.write("\n")
        stream.write(line + "\n")


def _set_or_append_props(path: str, values: dict[str, str]) -> None:
    for key, value in values.items():
        if not fsops.set_props(path, key, value):
            _append_prop_line(path, f"{key}={value}")


def _configure_abi(ctx: PatchContext) -> str:
    """Configures future 64-bit-only donors while preserving PD2425 dual ABI."""
    system = ctx.system_root()
    has32 = os.path.isfile(os.path.join(system, "lib", "libandroid.so"))
    has64 = os.path.isfile(os.path.join(system, "lib64", "libandroid.so"))
    if has32 and has64:
        ctx.is_64bit_only = False
        return "32/64"
    if not has64 or has32:
        return "unknown"

    values = {
        "dalvik.vm.dex2oat64.enabled": "true",
        "ro.zygote": "zygote64",
        "ro.product.cpu.abilist": "arm64-v8a",
        "ro.product.cpu.abilist32": "",
        "ro.product.cpu.abilist64": "arm64-v8a",
    }
    _set_or_append_props(os.path.join(system, "build.prop"), values)
    product = ctx.partition_dirs.get("product")
    if product:
        # /vendor/build.prop wins over /system/build.prop on a52sxq; product
        # loads later and is the reliable override point for a 64-bit donor.
        _set_or_append_props(
            os.path.join(product, "etc", "build.prop"), values
        )
    ctx.is_64bit_only = True
    ctx.log(
        "Configured 64-bit-only zygote/ABI properties in system and product"
    )
    return "64"


def _install_cppreopt_and_bpf_init(ctx: PatchContext) -> None:
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    lines = [
        "# a52sxq OriginOS first-boot helpers\n",
        "on property:sys.cppreopt=requested\n",
        "    setprop sys.cppreopt finished\n",
    ]
    mounts = []
    system = ctx.system_root()
    for source_rel, target in _BPF_BIND_MOUNTS:
        if os.path.isfile(os.path.join(system, source_rel)):
            mounts.append((source_rel, target))
    if mounts:
        lines.extend(
            [
                "\n",
                "on post-fs-data && property:ro.product.vendor.device=a52sxq\n",
            ]
        )
        for source_rel, target in mounts:
            lines.append(
                f"    mount none /system/{source_rel} {target} bind\n"
            )
    target = os.path.join(system_ext, "etc", "init", "init.a52sxq_originos.rc")
    fsops.mkdirp(os.path.dirname(target))
    with open(target, "w", encoding="utf-8") as stream:
        stream.writelines(lines)
    os.chmod(target, 0o644)
    ctx.log("Installed OriginOS cppreopt completion and BPF bind triggers")


def patch(ctx: PatchContext, firmware_path: str | None = None) -> None:
    merge_neutral_oem_zip(ctx, firmware_path)
    _audit_vivo_init(ctx)
    _configure_abi(ctx)

    from port import xiaomi

    xiaomi._rewrite_merged_system_ext_file_contexts(ctx)
    xiaomi._patch_zygote_system_ext_allowlist(ctx)


def _vendor_property_context_keys() -> set[str]:
    path = os.path.join(
        REPO_ROOT,
        "device",
        "a52sxq",
        "sepolicy",
        "vendor_property_contexts_keys.txt",
    )
    keys: set[str] = set()
    try:
        with open(path, encoding="utf-8") as stream:
            for line in stream:
                key = line.strip()
                if key and not key.startswith("#"):
                    keys.add(key.split()[0])
    except OSError:
        pass
    return keys


def _strip_colliding_property_contexts(ctx: PatchContext) -> int:
    """Drops platform property keys already owned by stock vendor/odm.

    Android init rejects duplicate prefix keys while merging split
    property_contexts. OriginOS carries several vendor-owned Samsung/QTI keys in
    its platform files, so keep the stock vendor/odm copies authoritative.
    """
    vendor_keys = _vendor_property_context_keys()
    candidates: list[tuple[str, str]] = []

    def add(path: str, label: str) -> None:
        if path not in {existing for existing, _ in candidates}:
            candidates.append((path, label))

    system = ctx.partition_dirs.get("system")
    if system:
        add(
            os.path.join(system, "etc", "selinux", "plat_property_contexts"),
            "plat_property_contexts",
        )
    add(
        os.path.join(
            ctx.system_root(), "etc", "selinux", "plat_property_contexts"
        ),
        "plat_property_contexts",
    )
    for partition, filename in (
        ("system_ext", "system_ext_property_contexts"),
        ("product", "product_property_contexts"),
        ("product_h", "product_property_contexts"),
        ("hw_product", "product_property_contexts"),
    ):
        part_dir = ctx.partition_dirs.get(partition)
        if part_dir:
            add(
                os.path.join(part_dir, "etc", "selinux", filename),
                f"{partition}/{filename}",
            )

    seen_keys: set[str] = set()
    total = 0
    for path, label in candidates:
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="surrogateescape") as stream:
            lines = stream.readlines()
        kept: list[str] = []
        vendor_count = 0
        duplicate_count = 0
        stripped_keys: set[str] = set()
        for line in lines:
            stripped = line.strip()
            key = stripped.split(None, 1)[0] if stripped else ""
            if not stripped or stripped.startswith("#"):
                kept.append(line)
            elif key in vendor_keys:
                vendor_count += 1
                stripped_keys.add(key)
            elif key in seen_keys:
                duplicate_count += 1
                stripped_keys.add(key)
            else:
                seen_keys.add(key)
                kept.append(line)
        count = vendor_count + duplicate_count
        if not count:
            continue
        with open(
            path, "w", encoding="utf-8", errors="surrogateescape"
        ) as stream:
            stream.writelines(kept)
        total += count
        keys_text = ", ".join(sorted(stripped_keys))
        ctx.log(
            f"Stripped {count} colliding property contexts from {label} "
            f"({vendor_count} vendor, {duplicate_count} duplicate): {keys_text}"
        )
    if total:
        ctx.log(f"Stripped {total} colliding property contexts total")
    return total


def _disable_tango(ctx: PatchContext) -> None:
    system = ctx.system_root()
    system_ext = ctx.partition_dirs.get("system_ext")
    candidates = [
        os.path.join(system, "etc", "init", "tango-binfmt.rc"),
    ]
    if system_ext:
        candidates.insert(
            0, os.path.join(system_ext, "etc", "init", "tango-binfmt.rc")
        )
    removed = 0
    for path in candidates:
        if os.path.lexists(path):
            fsops.rmrf(path)
            removed += 1
            ctx.log(
                f"Removed {os.path.basename(path)} from {os.path.dirname(path)}"
            )

    system_build_prop = os.path.join(system, "build.prop")
    if os.path.isfile(system_build_prop):
        if not fsops.set_props(system_build_prop, "tango.enabled", "0"):
            fsops.append_text(system_build_prop, "tango.enabled=0")
    if system_ext:
        system_ext_prop = os.path.join(system_ext, "etc", "build.prop")
        if os.path.isfile(system_ext_prop):
            fsops.set_props(system_ext_prop, "tango.enabled", "0")
    if removed:
        ctx.log("Disabled Tango 32-bit binfmt translator")


_SENSOR_CONVERT_SYMBOL = (
    "_ZN7android8hardware7sensors14implementation20convertToSensorEvent"
    "ERKN4aidl7android8hardware7sensors5EventEP15sensors_event_t"
)


def _elf64_layout(data: bytes):
    if len(data) < 64 or data[:5] != b"\x7fELF\x02":
        return None
    e_phoff, e_shoff = struct.unpack_from("<QQ", data, 32)
    e_phentsize, e_phnum, e_shentsize, e_shnum = struct.unpack_from(
        "<HHHH", data, 54
    )
    e_shstrndx = struct.unpack_from("<H", data, 62)[0]
    loads = []
    for index in range(e_phnum):
        off = e_phoff + index * e_phentsize
        if off + 56 > len(data):
            return None
        p_type, _, p_offset, p_vaddr, _, p_filesz, _, _ = struct.unpack_from(
            "<IIQQQQQQ", data, off
        )
        if p_type == 1:
            loads.append((p_vaddr, p_vaddr + p_filesz, p_offset))

    sections = []
    for index in range(e_shnum):
        off = e_shoff + index * e_shentsize
        if off + 64 > len(data):
            return None
        sections.append(struct.unpack_from("<IIQQQQIIQQ", data, off))

    names = []
    if e_shstrndx < len(sections):
        string_section = sections[e_shstrndx]
        strings = data[
            string_section[4] : string_section[4] + string_section[5]
        ]
        for section in sections:
            end = strings.find(b"\x00", section[0])
            names.append(
                strings[section[0] : end].decode("ascii", "replace")
                if end >= 0
                else ""
            )
    else:
        names = [""] * len(sections)
    return loads, sections, names


def _elf64_vaddr_to_offset(loads, vaddr: int) -> int | None:
    for start, stop, offset in loads:
        if start <= vaddr < stop:
            return offset + (vaddr - start)
    return None


def _elf64_symbol_info(data: bytes, symbol_name: str):
    layout = _elf64_layout(data)
    if layout is None:
        return None
    loads, sections, _names = layout
    target = symbol_name.encode("ascii")
    candidates = []
    for section in sections:
        sh_type, sh_offset, sh_size, sh_link, sh_entsize = (
            section[1],
            section[4],
            section[5],
            section[6],
            section[9],
        )
        if (
            sh_type not in (2, 11)
            or sh_entsize < 24
            or sh_link >= len(sections)
        ):
            continue
        string_section = sections[sh_link]
        strings = data[
            string_section[4] : string_section[4] + string_section[5]
        ]
        for position in range(sh_offset, sh_offset + sh_size, sh_entsize):
            if position + 24 > len(data):
                break
            st_name, _, _, st_shndx, st_value, st_size = struct.unpack_from(
                "<IBBHQQ", data, position
            )
            if st_shndx == 0 or st_value == 0:
                continue
            end = strings.find(b"\x00", st_name)
            if end < 0 or strings[st_name:end] != target:
                continue
            file_offset = _elf64_vaddr_to_offset(loads, st_value)
            if file_offset is not None:
                candidates.append((st_value, st_size, file_offset))
    if not candidates:
        return None
    nonzero = [candidate for candidate in candidates if candidate[1] > 0]
    return max(nonzero or candidates, key=lambda candidate: candidate[1])


def _elf64_dynamic_symbol_indexes(data: bytes, symbol_name: str) -> set[int]:
    layout = _elf64_layout(data)
    if layout is None:
        return set()
    _loads, sections, _names = layout
    target = symbol_name.encode("ascii")
    result = set()
    for section in sections:
        sh_type, sh_offset, sh_size, sh_link, sh_entsize = (
            section[1],
            section[4],
            section[5],
            section[6],
            section[9],
        )
        if sh_type != 11 or sh_entsize < 24 or sh_link >= len(sections):
            continue
        string_section = sections[sh_link]
        strings = data[
            string_section[4] : string_section[4] + string_section[5]
        ]
        for index, position in enumerate(
            range(sh_offset, sh_offset + sh_size, sh_entsize)
        ):
            if position + 24 > len(data):
                break
            st_name = struct.unpack_from("<I", data, position)[0]
            end = strings.find(b"\x00", st_name)
            if end >= 0 and strings[st_name:end] == target:
                result.add(index)
    return result


def _elf64_assert2_plt_addresses(data: bytes) -> set[int]:
    layout = _elf64_layout(data)
    if layout is None:
        return set()
    _loads, sections, names = layout
    symbol_indexes = _elf64_dynamic_symbol_indexes(data, "__assert2")
    if not symbol_indexes:
        return set()

    got_offsets = set()
    for section in sections:
        sh_type, sh_offset, sh_size, sh_entsize = (
            section[1],
            section[4],
            section[5],
            section[9],
        )
        if sh_type != 4 or sh_entsize < 24:
            continue
        for position in range(sh_offset, sh_offset + sh_size, sh_entsize):
            if position + 24 > len(data):
                break
            r_offset, r_info, _r_addend = struct.unpack_from(
                "<QQq", data, position
            )
            if r_info >> 32 in symbol_indexes:
                got_offsets.add(r_offset)
    if not got_offsets:
        return set()

    result = set()
    for section, name in zip(sections, names, strict=False):
        if name != ".plt":
            continue
        sh_addr, sh_offset, sh_size = section[3], section[4], section[5]
        end = min(sh_offset + sh_size, len(data))
        for position in range(sh_offset, end - 8, 4):
            pc = sh_addr + (position - sh_offset)
            adrp = struct.unpack_from("<I", data, position)[0]
            if (adrp & 0x9F000000) != 0x90000000 or (adrp & 0x1F) != 16:
                continue
            immediate = ((adrp >> 5) & 0x7FFFF) << 2 | ((adrp >> 29) & 0x3)
            if immediate & (1 << 20):
                immediate -= 1 << 21
            page = (pc & ~0xFFF) + (immediate << 12)
            for lookahead in range(
                position + 4, min(position + 16, end - 4), 4
            ):
                ldr = struct.unpack_from("<I", data, lookahead)[0]
                if (
                    (ldr & 0xFFC00000) == 0xF9400000
                    and (ldr & 0x1F) == 17
                    and ((ldr >> 5) & 0x1F) == 16
                ):
                    got_address = page + (((ldr >> 10) & 0xFFF) * 8)
                    if got_address in got_offsets:
                        result.add(pc)
                        previous = struct.unpack_from(
                            "<I", data, position - 4
                        )[0]
                        if previous == 0xD503245F:  # bti c
                            result.add(pc - 4)
                    break
    return result


def _parse_objdump_instructions(text: str):
    instructions = []
    instruction_re = re.compile(
        r"^\s*([0-9a-f]+):\s+([a-z][a-z0-9.]*)\s*(.*?)\s*$"
    )
    target_re = re.compile(r"\b(?:0x)?([0-9a-f]+)\s*(?:<([^>]+)>)?")
    for line in text.splitlines():
        match = instruction_re.match(line)
        if not match:
            continue
        address = int(match.group(1), 16)
        mnemonic = match.group(2)
        operands = match.group(3)
        target = None
        label = None
        if mnemonic in ("b", "bl"):
            target_match = target_re.search(operands)
            if target_match:
                target = int(target_match.group(1), 16)
                label = target_match.group(2)
        instructions.append((address, mnemonic, operands, target, label))
    return instructions


def _objdump_instructions(path: str, start: int, end: int):
    objdump = (
        "/usr/bin/objdump" if os.path.isfile("/usr/bin/objdump") else "objdump"
    )
    try:
        completed = subprocess.run(
            [
                objdump,
                "-d",
                "--no-show-raw-insn",
                f"--start-address=0x{start:x}",
                f"--stop-address=0x{end:x}",
                path,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if completed.returncode != 0:
        return []
    return _parse_objdump_instructions(completed.stdout)


def _select_convert_epilogue(instructions, start: int, end: int) -> int | None:
    addresses = {
        instruction[0]: index for index, instruction in enumerate(instructions)
    }
    scores = {}
    for _address, mnemonic, _operands, target, _label in instructions:
        if mnemonic != "b" or target is None or not start <= target < end:
            continue
        index = addresses.get(target)
        if index is None:
            continue
        saw_canary_load = False
        for lookahead in instructions[index : index + 48]:
            look_mnemonic = lookahead[1]
            look_operands = lookahead[2]
            if (
                look_mnemonic == "ldr"
                and "x8" in look_operands
                and "[x20, #0x28]" in look_operands
            ):
                saw_canary_load = True
            if look_mnemonic == "ret":
                if saw_canary_load:
                    scores[target] = scores.get(target, 0) + 1
                break
    if scores:
        return max(scores, key=scores.get)

    for index, instruction in enumerate(instructions):
        if instruction[1] != "ret":
            continue
        for candidate in reversed(instructions[max(0, index - 12) : index]):
            if (
                candidate[1] == "ldr"
                and "x8" in candidate[2]
                and "[x20, #0x28]" in candidate[2]
            ):
                return candidate[0]

    # The PD2425 build uses PAC/autiasp frame protection instead of the
    # stack-canary layout seen in the MagicOS donor. Recognise the shared
    # frame epilogue by its x29/x30 restore, SP restore and authenticated
    # return, then choose the epilogue with the most incoming branches.
    frame_scores = {}
    for index, instruction in enumerate(instructions):
        window = instructions[index : index + 12]
        if not any(lookahead[1] == "ret" for lookahead in window):
            continue
        restores_frame = any(
            lookahead[1] == "ldp"
            and "x29" in lookahead[2]
            and "x30" in lookahead[2]
            for lookahead in window
        )
        restores_stack = any(
            lookahead[1] == "add" and lookahead[2].startswith("sp, sp")
            for lookahead in window
        )
        authenticates = any(
            lookahead[1] in ("autiasp", "retaa", "retab")
            for lookahead in window
        )
        if not (restores_frame and restores_stack and authenticates):
            continue
        candidate = instruction[0]
        incoming = sum(
            1
            for branch in instructions
            if branch[3] == candidate and branch[1] != "bl"
        )
        if incoming:
            frame_scores[candidate] = incoming
    if frame_scores:
        return max(frame_scores, key=frame_scores.get)
    return None


def _patch_convert_to_sensor_event(path: str) -> int:
    with open(path, "rb+") as stream:
        data = stream.read()
        symbol = _elf64_symbol_info(data, _SENSOR_CONVERT_SYMBOL)
        if symbol is None:
            return -1
        start, size, file_offset = symbol
        if size <= 0:
            return -2
        end = start + size
        instructions = _objdump_instructions(path, start, end)
        if not instructions:
            return -3
        epilogue = _select_convert_epilogue(instructions, start, end)
        if epilogue is None:
            return -4
        assert_plt_addresses = _elf64_assert2_plt_addresses(data)
        patch_sites = []
        for address, mnemonic, _operands, target, label in instructions:
            if mnemonic != "bl":
                continue
            is_assert = bool(label and "__assert2@plt" in label)
            if target in assert_plt_addresses:
                is_assert = True
            if is_assert:
                patch_sites.append(address)
        if not patch_sites:
            return -5
        for address in patch_sites:
            encoded = 0x14000000 | (((epilogue - address) >> 2) & 0x03FFFFFF)
            stream.seek(file_offset + (address - start))
            stream.write(struct.pack("<I", encoded))
    return len(patch_sites)


def _patch_libsensorservice(ctx: PatchContext) -> bool:
    path = os.path.join(ctx.system_root(), "lib64", "libsensorservice.so")
    if not os.path.isfile(path):
        ctx.log(
            f"WARNING: {path} not found; SensorService assert patch skipped"
        )
        return False
    patched = _patch_convert_to_sensor_event(path)
    if patched > 0:
        ctx.log(
            "Patched libsensorservice.so convertToSensorEvent assert sites "
            f"({patched} sites)"
        )
        return True
    reasons = {
        -1: "convertToSensorEvent symbol not found",
        -2: "convertToSensorEvent has no symbol size",
        -3: "objdump produced no function instructions",
        -4: "convertToSensorEvent epilogue not found",
        -5: "no convertToSensorEvent __assert2 calls found",
    }
    ctx.log(
        "WARNING: libsensorservice.so SensorService assert patch skipped: "
        + reasons.get(patched, "unknown ELF layout")
    )
    return False


_RECONCILE_IF_LE_RE = re.compile(
    r"^(?P<indent>\s*)if-le\s+[vp]\d+,\s*[vp]\d+,\s*(?P<label>:cond_[^\s]+)"
)
_RECONCILE_IF_NEZ_RE = re.compile(
    r"^(?P<indent>\s*)if-nez\s+[vp]\d+,\s*(?P<label>:cond_[^\s]+)"
)
_RECONCILE_CONST_RE = re.compile(r"^\s*const/16\s+[vp]\d+,\s*0x1d\b")


def _patch_reconcile_package_utils_smali(text: str) -> tuple[str, int]:
    lines = text.splitlines(keepends=True)
    replacements = 0
    for index, line in enumerate(lines):
        if '"ro.product.first_api_level"' not in line:
            continue
        following = lines[index : index + 80]
        if not any(
            '"Signature mismatch on system package "' in candidate
            for candidate in following
        ) or not any(
            _RECONCILE_CONST_RE.match(candidate) for candidate in following
        ):
            continue
        for candidate in range(index - 1, max(-1, index - 10), -1):
            if candidate < 0:
                break
            match = _RECONCILE_IF_NEZ_RE.match(lines[candidate])
            if not match:
                continue
            newline = "\n" if lines[candidate].endswith("\n") else ""
            lines[candidate] = (
                f"{match.group('indent')}goto {match.group('label')}{newline}"
            )
            replacements += 1
            break
    for index, line in enumerate(lines):
        if '"Signature mismatch on system package "' not in line:
            continue
        for candidate in range(index - 1, max(-1, index - 10), -1):
            if candidate < 0:
                break
            match = _RECONCILE_IF_LE_RE.match(lines[candidate])
            if not match:
                continue
            prefix_start = max(0, candidate - 5)
            if not any(
                _RECONCILE_CONST_RE.match(lines[prefix])
                for prefix in range(prefix_start, candidate)
            ):
                continue
            newline = "\n" if lines[candidate].endswith("\n") else ""
            lines[candidate] = (
                f"{match.group('indent')}goto {match.group('label')}{newline}"
            )
            replacements += 1
            break
    return "".join(lines), replacements


def _patch_reconcile_package_utils_tree(out_dir: str) -> int:
    count = 0
    for root, _dirs, files in os.walk(out_dir):
        if "ReconcilePackageUtils.smali" not in files:
            continue
        path = os.path.join(root, "ReconcilePackageUtils.smali")
        with open(path, encoding="utf-8", errors="surrogateescape") as stream:
            original = stream.read()
        rewritten, replacements = _patch_reconcile_package_utils_smali(
            original
        )
        if replacements:
            with open(
                path, "w", encoding="utf-8", errors="surrogateescape"
            ) as stream:
                stream.write(rewritten)
            count += replacements
    return count


_BATTERY_LOWBAT_FIELDS = ("mLowBat", "mLastmodeflag", "mLastLowBat")


def _patch_vivo_battery_lowbat_smali(text: str) -> tuple[str, int]:
    lines = text.splitlines(keepends=True)
    replacements = 0
    field_pattern = "|".join(_BATTERY_LOWBAT_FIELDS)
    iput_re = re.compile(
        r"^(?P<indent>\s*)iput (?P<register>[vp]\d+), p0, "
        rf"Lcom/android/server/BatteryService;->(?:{field_pattern}):I"
    )
    and_re = re.compile(
        r"^(?P<indent>\s*)and-int/lit8 (?P<register>[vp]\d+), "
        r"(?P=register), 0x1\s*$"
    )
    for index, line in enumerate(lines):
        iput = iput_re.match(line)
        if not iput:
            continue
        candidate = index - 1
        while candidate >= 0 and not lines[candidate].strip():
            candidate -= 1
        if candidate < 0:
            continue
        masked = and_re.match(lines[candidate])
        if not masked or masked.group("register") != iput.group("register"):
            continue
        newline = "\n" if lines[candidate].endswith("\n") else ""
        lines[candidate] = (
            f"{masked.group('indent')}const/4 {masked.group('register')}, 0x0"
            f"{newline}"
        )
        replacements += 1
    return "".join(lines), replacements


def _patch_vivo_battery_lowbat_tree(out_dir: str) -> int:
    count = 0
    for root, _dirs, files in os.walk(out_dir):
        if "BatteryService.smali" not in files:
            continue
        path = os.path.join(root, "BatteryService.smali")
        with open(path, encoding="utf-8", errors="surrogateescape") as stream:
            original = stream.read()
        rewritten, replacements = _patch_vivo_battery_lowbat_smali(original)
        if replacements:
            with open(
                path, "w", encoding="utf-8", errors="surrogateescape"
            ) as stream:
                stream.write(rewritten)
            count += replacements
    return count


def _remove_framework_prebuilt(system: str, module: str) -> None:
    framework = os.path.join(system, "framework")
    for extension in ("art", "odex", "vdex"):
        fsops.rmrf(
            os.path.join(framework, "oat", "arm64", f"{module}.{extension}")
        )
    fsops.rmrf(os.path.join(framework, f"{module}.jar.fsv_meta"))


def _patch_services_reconcile_fallback(ctx: PatchContext) -> bool:
    system = ctx.system_root()
    jar = os.path.join(system, "framework", "services.jar")
    if not os.path.isfile(jar):
        return False

    result = {"count": 0, "battery_count": 0}

    def edit(out_dir: str) -> bool:
        result["count"] = _patch_reconcile_package_utils_tree(out_dir)
        result["battery_count"] = _patch_vivo_battery_lowbat_tree(out_dir)
        return result["count"] > 0 or result["battery_count"] > 0

    modified = edit_framework(jar, edit, no_debug_info=True)
    if modified:
        _remove_framework_prebuilt(system, "services")
        ctx.log(
            "Patched services.jar signature-mismatch fallback "
            f"({result['count']} sites) and BatteryService lowbat flags "
            f"({result['battery_count']} sites); removed stale oat metadata"
        )
    return modified


_VMOUNT_VERIFY_ORIGINAL = "689D0694A70E009440008052E1031FAA"
_VMOUNT_VERIFY_PATCHED = "689D06941F2003D540008052E1031FAA"
_VFCHECK_ORIGINAL = "E027013700E4006FA86301D1C0F1FFB0"
_VFCHECK_PATCHED = "E0270137BA010014A86301D1C0F1FFB0"


def _patch_init_vmount_verify(ctx: PatchContext) -> bool:
    path = os.path.join(ctx.system_root(), "bin", "init")
    if not os.path.isfile(path):
        ctx.log(f"WARNING: {path} not found; VMountVerifyPartitions patch skipped")
        return False

    with open(path, "rb") as stream:
        data = stream.read()
    original = bytes.fromhex(_VMOUNT_VERIFY_ORIGINAL)
    patched = bytes.fromhex(_VMOUNT_VERIFY_PATCHED)
    if original not in data:
        if patched in data:
            return True
        ctx.log(
            "WARNING: init VMountVerifyPartitions patch pattern not found"
        )
        return False

    binary.hexpatch(
        ctx,
        path,
        _VMOUNT_VERIFY_ORIGINAL,
        _VMOUNT_VERIFY_PATCHED,
    )
    with open(path, "rb") as stream:
        patched_data = stream.read()
    if original in patched_data or patched not in patched_data:
        ctx.log("WARNING: init VMountVerifyPartitions patch verification failed")
        return False
    ctx.log("Patched init VMountVerifyPartitions call to nop")
    return True


def _patch_init_vfcheck(ctx: PatchContext) -> bool:
    path = os.path.join(ctx.system_root(), "bin", "init")
    if not os.path.isfile(path):
        ctx.log(f"WARNING: {path} not found; vfcheck patch skipped")
        return False

    with open(path, "rb") as stream:
        data = stream.read()
    original = bytes.fromhex(_VFCHECK_ORIGINAL)
    patched = bytes.fromhex(_VFCHECK_PATCHED)
    if original not in data:
        if patched in data:
            return True
        ctx.log("WARNING: init vfcheck patch pattern not found")
        return False

    binary.hexpatch(
        ctx,
        path,
        _VFCHECK_ORIGINAL,
        _VFCHECK_PATCHED,
    )
    with open(path, "rb") as stream:
        patched_data = stream.read()
    if original in patched_data or patched not in patched_data:
        ctx.log("WARNING: init vfcheck patch verification failed")
        return False
    ctx.log("Patched init vfcheck to jump to standard SetupSelinux")
    return True


_F2FS_COMPRESS_BINARIES = (
    os.path.join("bin", "init"),
    os.path.join("bin", "vold"),
    os.path.join("lib64", "libfs_mgr.so"),
    os.path.join("lib64", "libfs_mgr_binder.so"),
)
_F2FS_COMPRESS_PREFIX = bytes.fromhex("091d01531f01007229018a9a1f0009eb")
_F2FS_COMPRESS_SUFFIX = bytes.fromhex("e20300aa1f0400b1")


def _f2fs_compress_branch_candidates(
    data: bytes, unconditional: bool
) -> list[tuple[int, int]]:
    candidates = []
    start = 0
    while True:
        position = data.find(_F2FS_COMPRESS_PREFIX, start)
        if position == -1:
            break
        branch_offset = position + len(_F2FS_COMPRESS_PREFIX)
        suffix_offset = branch_offset + 4
        if data[suffix_offset : suffix_offset + 8] == _F2FS_COMPRESS_SUFFIX:
            insn = struct.unpack_from("<I", data, branch_offset)[0]
            if unconditional:
                matches = (insn & 0xFC000000) == 0x14000000
                imm = insn & 0x03FFFFFF
            else:
                matches = (insn & 0xFF00001F) == 0x54000001
                imm = (insn >> 5) & 0x7FFFF
            delta = imm * 4
            if matches and 0x700 <= delta <= 0x1000:
                candidates.append((position, imm))
        start = position + 1
    return candidates


def _patch_vivo_f2fs_compress_fstab(ctx: PatchContext) -> bool:
    patched_names = []
    for relative in _F2FS_COMPRESS_BINARIES:
        path = os.path.join(ctx.system_root(), relative)
        if not os.path.isfile(path):
            continue
        with open(path, "rb") as stream:
            data = stream.read()
        if b",compress_cache" not in data:
            continue

        candidates = _f2fs_compress_branch_candidates(data, unconditional=False)
        if not candidates:
            already = _f2fs_compress_branch_candidates(data, unconditional=True)
            if len(already) == 1:
                ctx.log(f"init fstab compression patch already present in {relative}")
                patched_names.append(relative)
            else:
                ctx.log(
                    "WARNING: init fstab compression patch pattern not found "
                    f"in {relative}"
                )
            continue
        if len(candidates) != 1:
            ctx.log(
                "WARNING: init fstab compression patch pattern is not unique "
                f"in {relative} ({len(candidates)} matches)"
            )
            continue

        position, imm19 = candidates[0]
        branch_offset = position + len(_F2FS_COMPRESS_PREFIX)
        replacement = struct.pack("<I", 0x14000000 | (imm19 & 0x03FFFFFF))
        rewritten = (
            data[:branch_offset]
            + replacement
            + data[branch_offset + 4 :]
        )
        if len(_f2fs_compress_branch_candidates(rewritten, True)) != 1:
            ctx.log(
                "WARNING: init fstab compression patch verification failed "
                f"in {relative}"
            )
            continue
        with open(path, "wb") as stream:
            stream.write(rewritten)
        patched_names.append(relative)

    if patched_names:
        ctx.log(
            "Patched Vivo /data F2FS compression fstab injection in "
            + ", ".join(patched_names)
        )
    return bool(patched_names)


_CODEC2_FETCH_ION_SYMBOL = (
    "_ZN7android28C2PlatformAllocatorStoreImpl17fetchIonAllocatorEv"
)


def _patch_libcodec2_vndk(ctx: PatchContext) -> bool:
    path = os.path.join(ctx.system_root(), "lib64", "libcodec2_vndk.so")
    if not os.path.isfile(path):
        ctx.log(f"WARNING: {path} not found; codec2 ION patch skipped")
        return False
    patch_hex = struct.pack("<II", 0xA9007D1F, 0xD65F03C0).hex()
    patched = binary.patch_elf_symbol(
        ctx, path, _CODEC2_FETCH_ION_SYMBOL, patch_hex
    )
    if patched:
        ctx.log("Patched libcodec2_vndk.so fetchIonAllocator to return null")
    else:
        ctx.log(
            "WARNING: libcodec2_vndk.so fetchIonAllocator patch not applied"
        )
    return patched


def apply_originos_a52sxq_patches(
    ctx: PatchContext, permissive: bool = False
) -> None:
    _strip_colliding_property_contexts(ctx)
    _disable_tango(ctx)
    _install_cppreopt_and_bpf_init(ctx)
    _patch_init_vmount_verify(ctx)
    _patch_init_vfcheck(ctx)
    _patch_vivo_f2fs_compress_fstab(ctx)
    _patch_services_reconcile_fallback(ctx)
    _patch_libsensorservice(ctx)
    _patch_libcodec2_vndk(ctx)

    system_ext = ctx.partition_dirs.get("system_ext")
    if system_ext:
        copied = 0
        for relative, mode in (
            (os.path.join("etc", "init", "init.a52sxq_bt.rc"), 0o644),
            (os.path.join("bin", "a52sxq-bt-apex-fix.sh"), 0o755),
        ):
            source = os.path.join(HYPEROS_ASSETS_DIR, "system_ext", relative)
            if not os.path.isfile(source):
                continue
            target = os.path.join(system_ext, relative)
            fsops.copy_file(source, target)
            if permissive:
                fsops.sub_lines(target, r"u:r:a52sxq_init:s0", r"u:r:su:s0")
            os.chmod(target, mode)
            copied += 1
        if copied:
            ctx.log("Installed OriginOS Bluetooth APEX boot fix")

    if not permissive:
        ctx.log(
            "WARNING: production OriginOS SELinux policy is not implemented; "
            "build first-boot images with --permissive"
        )
