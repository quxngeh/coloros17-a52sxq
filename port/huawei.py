"""Huawei/Honor EMUI, HarmonyOS and MagicOS vendor support."""

import os
import re
import struct
import subprocess

from port.core import binary, fsops
from port.core.context import PatchContext
from port.core.framework import edit_framework
from port.core.properties import SettingsProp
from port import xiaomi

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HYPEROS_ASSETS_DIR = os.path.join(REPO_ROOT, "device", "a52sxq", "hyperos")
ARM32_VENDOR_HAL_DIR = os.path.join(
    REPO_ROOT, "a52sxq_stock", "arm32_vendor_hal"
)


def get_display_name(ctx: PatchContext) -> str | None:
    local_prop = ctx.props.get("h_product")
    if not local_prop:
        return None

    version = local_prop.get_value("ro.comp.hl.product_base_version")
    system_prop = ctx.partition_prop("system")
    try:
        android_version = (
            system_prop.get_android_version() if system_prop else ""
        )
    except (ValueError, AttributeError):
        android_version = ""
    result = f"{android_version}.0"
    if version is not None:
        parts = version.split(" ")
        if len(parts) == 2:
            result = parts[1]
        else:
            ctx.log(f"Unexpected EMUI version format: {version}")

    names = {"magicos": "MagicOS", "harmonyos": "HarmonyOS"}
    name = names.get(ctx.rom_type, "EMUI")
    return f"{name} [{result}]"


def _ensure_trailing_newline(path: str) -> None:
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        return
    with open(path, "rb") as stream:
        stream.seek(-1, os.SEEK_END)
        if stream.read(1) == b"\n":
            return
    fsops.append_text(path, "")


def _append_filtered_prop(source: str, system_build_prop: str) -> None:
    fsops.drop_lines(source, "media.settings.xml")
    _ensure_trailing_newline(system_build_prop)
    fsops.append_file(source, system_build_prop)
    fsops.drop_lines(system_build_prop, "media.settings.xml")


def patch(ctx: PatchContext) -> None:
    system = ctx.system_root()
    system_build_prop = os.path.join(system, "build.prop")

    preas = ctx.partition_dirs.get("preas")
    if preas:
        for subdir in ("app", "priv-app"):
            source = os.path.join(preas, subdir)
            if os.path.isdir(source):
                target = os.path.join(system, subdir)
                fsops.mkdirp(target)
                fsops.move(os.path.join(source, "*"), target)

    h_product = ctx.partition_dirs.get("hw_product") or ctx.partition_dirs.get(
        "product_h"
    )
    if not h_product:
        ctx.log(f"No huawei/honor product partition found for {ctx.rom_type}")
        return

    local_prop_path = os.path.join(h_product, "etc", "prop", "local.prop")
    if os.path.isfile(local_prop_path):
        local_prop = SettingsProp()
        local_prop.init_from_file(local_prop_path)

        ctx.info.device_manufacturer = local_prop.get_device_manufacturer()
        ctx.info.device_brand = local_prop.get_device_brand()
        ctx.info.device_model = (
            local_prop.get_market_name() or ctx.info.device_model
        )

        _append_filtered_prop(local_prop_path, system_build_prop)
        ctx.props["h_product"] = local_prop

    region_comm = os.path.join(h_product, "region_comm")
    if os.path.isdir(region_comm):
        for region in sorted(os.listdir(region_comm)):
            region_dir = os.path.join(region_comm, region)
            if not os.path.isdir(region_dir):
                continue
            region_local_prop_path = os.path.join(
                region_dir, "prop", "local.prop"
            )
            if os.path.isfile(region_local_prop_path):
                region_local_prop = SettingsProp()
                region_local_prop.init_from_file(region_local_prop_path)
                ctx.info.device_model = (
                    region_local_prop.get_market_name()
                    or ctx.info.device_model
                )
                _append_filtered_prop(region_local_prop_path, system_build_prop)

            system_region_folder = None
            for base in ("emui", "magic"):
                possible_path = os.path.join(system, base, region)
                if os.path.isdir(possible_path):
                    system_region_folder = possible_path
                    break

            if system_region_folder:
                for subdir in ("themes", "media", "screenlock"):
                    source = os.path.join(region_dir, subdir)
                    if os.path.isdir(source):
                        target = os.path.join(system_region_folder, subdir)
                        fsops.mkdirp(target)
                        fsops.move(os.path.join(source, "*"), target)

    for oem_name in ("hw_oem", "hn_oem"):
        oem_folder = os.path.join(h_product, oem_name)
        if not os.path.isdir(oem_folder):
            continue
        for dev in sorted(os.listdir(oem_folder)):
            device_dir = os.path.join(oem_folder, dev)
            if not os.path.isdir(device_dir):
                continue
            device_prop_path = os.path.join(device_dir, "prop", "local.prop")
            if not os.path.isfile(device_prop_path):
                continue
            device_prop = SettingsProp()
            device_prop.init_from_file(device_prop_path)
            fsops.drop_lines(device_prop_path, "media.settings.xml")
            if device_prop.get_market_name():
                ctx.log(f"Using Huawei/Honor device properties: {dev}")
                ctx.info.device_codename = (
                    device_prop.get_device_name() or ctx.info.device_codename
                )
                ctx.info.device_model = device_prop.get_market_name()
                _append_filtered_prop(device_prop_path, system_build_prop)

    ctx.reload_props("system", system_build_prop)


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
    property_contexts. MagicOS carries several vendor-owned Samsung/QTI keys in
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
        with open(path, "w", encoding="utf-8", errors="surrogateescape") as stream:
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


_HWFACTORY_GETSERVICE_RE = re.compile(
    r"(?m)^(?P<indent>[ \t]*)invoke-static \{[^}]*\}, "
    r"Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;"
    r"->getService\([^)]*\)"
    r"Lvendor/honor/hardware/hwfactoryinterface/V1_1/IHwFactoryInterface;"
    r"[ \t]*\n(?:[ \t]*\n)*[ \t]*move-result-object (?P<register>[vp]\d+)"
)


def _replace_hwfactory_getservice_smali(text: str) -> tuple[str, int]:
    """Turns uncaught IHwFactoryInterface.getService calls into null returns."""

    def replace(match: re.Match) -> str:
        register = match.group("register")
        use_wide = register.startswith("p") or int(register[1:]) >= 16
        instruction = "const/16" if use_wide else "const/4"
        return f"{match.group('indent')}{instruction} {register}, 0x0"

    return _HWFACTORY_GETSERVICE_RE.subn(replace, text)


def _patch_hwfactory_getservice_smali_tree(out_dir: str) -> int:
    count = 0
    for root, _dirs, files in os.walk(out_dir):
        for name in files:
            if not name.endswith(".smali"):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8", errors="surrogateescape") as stream:
                original = stream.read()
            rewritten, replacements = _replace_hwfactory_getservice_smali(
                original
            )
            if replacements:
                with open(
                    path, "w", encoding="utf-8", errors="surrogateescape"
                ) as stream:
                    stream.write(rewritten)
                count += replacements
    return count


_DEVICELOCK_FINANCED_RE = re.compile(
    r"\.method public (?:declared-synchronized )?"
    r"isFiancedDevicedEnable\(\)Z[\s\S]*?\.end method"
)

_DEVICELOCK_FINANCED_FALSE = """.method public isFiancedDevicedEnable()Z
    .locals 1

    const/4 v0, 0x0

    return v0
.end method"""


def _replace_devicelock_financed_smali(text: str) -> tuple[str, int]:
    """Makes Honor's financed-device check report an unlocked device."""
    return _DEVICELOCK_FINANCED_RE.subn(_DEVICELOCK_FINANCED_FALSE, text)


def _patch_devicelock_financed_smali_tree(out_dir: str) -> int:
    count = 0
    for root, _dirs, files in os.walk(out_dir):
        for name in files:
            if not name.endswith(".smali"):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8", errors="surrogateescape") as stream:
                original = stream.read()
            rewritten, replacements = _replace_devicelock_financed_smali(
                original
            )
            if replacements:
                with open(
                    path, "w", encoding="utf-8", errors="surrogateescape"
                ) as stream:
                    stream.write(rewritten)
                count += replacements
    return count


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
            ctx.log(f"Removed {os.path.basename(path)} from {os.path.dirname(path)}")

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


def _install_cppreopt_noop(ctx: PatchContext) -> None:
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    target = os.path.join(
        system_ext, "etc", "init", "init.a52sxq_magicos.rc"
    )
    fsops.mkdirp(os.path.dirname(target))
    with open(target, "w", encoding="utf-8") as stream:
        stream.write(
            "on property:sys.cppreopt=requested\n"
            "    setprop sys.cppreopt finished\n"
        )
    os.chmod(target, 0o644)
    ctx.log("Installed MagicOS sys.cppreopt completion trigger")


def _install_arm32_vendor_hal(ctx: PatchContext) -> bool:
    if not ctx.is_64bit_only:
        return False

    source_root = os.path.join(ARM32_VENDOR_HAL_DIR, "system")
    runtime_apex = os.path.join(
        source_root, "apex", "com.android.runtime.apex"
    )
    linker = os.path.join(source_root, "bin", "linker")
    if not os.path.isfile(runtime_apex) or not os.path.lexists(linker):
        return False

    system = ctx.system_root()
    apex_dir = os.path.join(system, "apex")
    if os.path.isdir(apex_dir):
        for name in os.listdir(apex_dir):
            if name.startswith("com.android.runtime."):
                fsops.rmrf(os.path.join(apex_dir, name))

    fsops.copy_into(source_root, system)
    lib_dir = os.path.join(source_root, "lib")
    lib_count = len(os.listdir(lib_dir)) if os.path.isdir(lib_dir) else 0
    vndk_note = ""
    if os.path.isfile(
        os.path.join(source_root, "apex", "com.android.vndk.v34.apex")
    ):
        vndk_note = ", dual-ABI VNDK v34 APEX"
    ctx.log(
        "Installed 32-bit vendor HAL runtime "
        f"({lib_count} /system/lib entries, dual-ABI runtime APEX{vndk_note})"
    )
    return True


def _remove_services_magic_prebuilt(system: str) -> None:
    framework = os.path.join(system, "framework")
    for name in ("services-magic.art", "services-magic.odex", "services-magic.vdex"):
        fsops.rmrf(os.path.join(framework, "oat", "arm64", name))
    fsops.rmrf(os.path.join(framework, "services-magic.jar.fsv_meta"))


def _patch_services_magic(ctx: PatchContext) -> bool:
    system = ctx.system_root()
    jar = os.path.join(system, "framework", "services-magic.jar")
    if not os.path.isfile(jar):
        return False

    result = {"hwfactory": 0, "devicelock": 0}

    def edit(out_dir: str) -> bool:
        result["hwfactory"] = _patch_hwfactory_getservice_smali_tree(out_dir)
        result["devicelock"] = _patch_devicelock_financed_smali_tree(out_dir)
        return bool(result["hwfactory"] or result["devicelock"])

    modified = edit_framework(jar, edit, no_debug_info=True)
    if modified:
        _remove_services_magic_prebuilt(system)
        ctx.log(
            "Patched services-magic.jar IHwFactoryInterface.getService "
            f"calls ({result['hwfactory']} sites) and "
            "isFiancedDevicedEnable "
            f"({result['devicelock']} sites); removed stale oat metadata"
        )
    return modified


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
        if sh_type not in (2, 11) or sh_entsize < 24 or sh_link >= len(sections):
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
            r_offset, r_info, _r_addend = struct.unpack_from("<QQq", data, position)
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
            for lookahead in range(position + 4, min(position + 16, end - 4), 4):
                ldr = struct.unpack_from("<I", data, lookahead)[0]
                if (
                    (ldr & 0xFFC00000) == 0xF9400000
                    and (ldr & 0x1F) == 17
                    and ((ldr >> 5) & 0x1F) == 16
                ):
                    got_address = page + (((ldr >> 10) & 0xFFF) * 8)
                    if got_address in got_offsets:
                        result.add(pc)
                        previous = struct.unpack_from("<I", data, position - 4)[0]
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
    objdump = "/usr/bin/objdump" if os.path.isfile("/usr/bin/objdump") else "objdump"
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
    addresses = {instruction[0]: index for index, instruction in enumerate(instructions)}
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
        ctx.log(f"WARNING: {path} not found; SensorService assert patch skipped")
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
_RECONCILE_CONST_RE = re.compile(r"^\s*const/16\s+[vp]\d+,\s*0x1d\b")


def _patch_reconcile_package_utils_smali(text: str) -> tuple[str, int]:
    lines = text.splitlines(keepends=True)
    replacements = 0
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
        rewritten, replacements = _patch_reconcile_package_utils_smali(original)
        if replacements:
            with open(path, "w", encoding="utf-8", errors="surrogateescape") as stream:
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

    result = {"count": 0}

    def edit(out_dir: str) -> bool:
        result["count"] = _patch_reconcile_package_utils_tree(out_dir)
        return result["count"] > 0

    modified = edit_framework(jar, edit, no_debug_info=True)
    if modified:
        _remove_framework_prebuilt(system, "services")
        ctx.log(
            "Patched services.jar signature-mismatch fallback "
            f"({result['count']} sites); removed stale oat metadata"
        )
    return modified


_CODEC2_FETCH_ION_SYMBOL = (
    "_ZN7android28C2PlatformAllocatorStoreImpl17fetchIonAllocatorEv"
)


def _patch_libcodec2_vndk(ctx: PatchContext) -> bool:
    path = os.path.join(
        ctx.system_root(), "lib64", "libcodec2_vndk.so"
    )
    if not os.path.isfile(path):
        ctx.log(f"WARNING: {path} not found; codec2 ION patch skipped")
        return False
    patch_hex = struct.pack("<II", 0xA9007D1F, 0xD65F03C0).hex()
    patched = binary.patch_elf_symbol(
        ctx, path, _CODEC2_FETCH_ION_SYMBOL, patch_hex
    )
    if patched:
        ctx.log(
            "Patched libcodec2_vndk.so fetchIonAllocator to return null"
        )
    else:
        ctx.log(
            "WARNING: libcodec2_vndk.so fetchIonAllocator patch not applied"
        )
    return patched


def apply_magicos_a52sxq_patches(
    ctx: PatchContext, permissive: bool = False
) -> None:
    xiaomi._rewrite_merged_system_ext_file_contexts(ctx)
    _strip_colliding_property_contexts(ctx)
    _disable_tango(ctx)
    _install_cppreopt_noop(ctx)
    _install_arm32_vendor_hal(ctx)
    _patch_services_magic(ctx)
    _patch_services_reconcile_fallback(ctx)
    _patch_libsensorservice(ctx)
    _patch_libcodec2_vndk(ctx)

    system_ext = ctx.partition_dirs.get("system_ext")
    if system_ext:
        for relative, mode in (
            (os.path.join("etc", "init", "init.a52sxq_bt.rc"), 0o644),
            (os.path.join("bin", "a52sxq-bt-apex-fix.sh"), 0o755),
        ):
            source = os.path.join(
                HYPEROS_ASSETS_DIR, "system_ext", relative
            )
            if not os.path.isfile(source):
                continue
            target = os.path.join(system_ext, relative)
            fsops.copy_file(source, target)
            if permissive:
                fsops.sub_lines(
                    target, r"u:r:a52sxq_init:s0", r"u:r:su:s0"
                )
            os.chmod(target, mode)
        ctx.log("Installed MagicOS Bluetooth APEX boot fix")

    if not permissive:
        xiaomi.patch_selinux_enforcing(ctx)
