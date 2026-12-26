"""User-configurable debloat lists for the direct a52sxq port."""

import fnmatch
import glob
import os
from collections.abc import Sequence

from port.core import fsops

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIGS_DIR = os.path.join(REPO_ROOT, "configs")


def default_log(message: str) -> None:
    print(message, flush=True)


def default_debloat_file(rom_type: str) -> str:
    if rom_type in ("magicos", "harmonyos", "emui"):
        name = "magicos"
    elif rom_type in ("hyperos", "miui"):
        name = "hyperos"
    elif rom_type == "originos":
        name = "originos"
    else:
        name = "coloros"
    return os.path.join(CONFIGS_DIR, f"debloat_{name}.txt")


def load_debloat_file(path: str) -> list[str]:
    entries: list[str] = []
    seen: set[str] = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            entry = line.split("#", 1)[0].strip().lstrip("/")
            if not entry or entry in seen:
                continue
            seen.add(entry)
            entries.append(entry)
    return entries


def resolve_debloat_path(
    entry: str, stage_system: str, stage_product: str
) -> str:
    entry = entry.strip().lstrip("/")
    if entry.startswith("product/"):
        return os.path.join(stage_product, entry[len("product/"):])
    if entry.startswith("system/system_ext/"):
        return os.path.join(
            stage_system,
            "system",
            "system_ext",
            entry[len("system/system_ext/"):],
        )
    if entry.startswith("system_ext/"):
        return os.path.join(
            stage_system, "system", "system_ext", entry[len("system_ext/"):]
        )
    if entry.startswith("system/system/"):
        return os.path.join(stage_system, entry)
    if entry.startswith("system/"):
        return os.path.join(stage_system, "system", entry[len("system/"):])
    if entry.startswith("mi_ext/"):
        return os.path.join(stage_system, "mi_ext", entry[len("mi_ext/"):])
    for partition in ("product_h", "hw_product", "preas", "preavs", "cust"):
        prefix = partition + "/"
        if entry.startswith(prefix):
            return os.path.join(stage_system, partition, entry[len(prefix):])
    return os.path.join(stage_system, entry)


def _is_kept(
    match: str,
    entry: str,
    keep: Sequence[str],
    stage_system: str,
    stage_product: str,
) -> bool:
    match_norm = os.path.normpath(match)
    basename = os.path.basename(match)
    entry_norm = entry.strip("/")
    for kept in keep:
        key = kept.strip("/")
        if not key:
            continue
        if os.path.normpath(
            resolve_debloat_path(key, stage_system, stage_product)
        ) == match_norm:
            return True
        if key == entry_norm:
            return True
        if basename == key:
            return True
        if fnmatch.fnmatch(basename, key):
            return True
    return False


def _display_path(match: str, stage_system: str, stage_product: str) -> str:
    if os.path.normpath(match).startswith(os.path.normpath(stage_product) + os.sep):
        return "product/" + os.path.relpath(match, stage_product)
    return os.path.relpath(match, stage_system)


def apply_debloat(
    stage_system: str,
    stage_product: str,
    rom_type: str,
    *,
    debloat_file: str | None = None,
    keep: Sequence[str] | None = None,
    extra_debloat: Sequence[str] | None = None,
    no_debloat: bool = False,
    extra_defaults: Sequence[str] | None = None,
    log=default_log,
) -> list[str]:
    if no_debloat:
        log("Debloating disabled (--no-debloat)")
        return []

    path = debloat_file or default_debloat_file(rom_type)
    if debloat_file and not os.path.isfile(debloat_file):
        raise FileNotFoundError(f"debloat file not found: {debloat_file}")
    entries = load_debloat_file(path)
    for extra in (*(extra_defaults or ()), *(extra_debloat or ())):
        cleaned = extra.strip().lstrip("/")
        if cleaned and cleaned not in entries:
            entries.append(cleaned)

    removed: list[str] = []
    keep = tuple(keep or ())
    for entry in entries:
        resolved = resolve_debloat_path(entry, stage_system, stage_product)
        matches = (
            glob.glob(resolved)
            if any(ch in entry for ch in "*?[")
            else [resolved]
        )
        for match in matches:
            if not os.path.lexists(match):
                continue
            rel = _display_path(match, stage_system, stage_product)
            if keep and _is_kept(
                match, entry, keep, stage_system, stage_product
            ):
                log(f"Kept {rel} (--keep)")
                continue
            fsops.rmrf(match)
            removed.append(match)
            log(f"Debloated {rel}")
    return removed
