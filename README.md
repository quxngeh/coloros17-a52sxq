# ColorOS, HyperOS, MagicOS and OriginOS for Samsung Galaxy A52s 5G (`a52sxq`)

Ports another phone's Android firmware to the Samsung Galaxy A52s 5G and packs it
as a TWRP zip. `./port.sh` detects which ROM the firmware is and applies that
ROM's patches on top of the shared A52s hardware fixes.

## Supported ROMs

| ROM | Detected by | Patches | Debloat list | Notes |
|---|---|---|---|---|
| ColorOS / OxygenOS | default | `port/oplus.py` | `configs/debloat_coloros.txt` | Developed against ColorOS 17 |
| HyperOS / MIUI | `ro.mi.os.version.incremental` or an `mi_ext` partition | `port/xiaomi.py` | `configs/debloat_hyperos.txt` | Developed against HyperOS 4 |
| MagicOS | a `product_h` or `hw_product` partition | `port/huawei.py` | `configs/debloat_magicos.txt` | Needs `a52sxq_stock/arm32_vendor_hal/` |
| OriginOS | `ro.vivo.os.build.display.id` starting with `OriginOS` | `port/vivo.py` | `configs/debloat_originos.txt` | Build with `--permissive`; there is no enforcing policy yet |

Fixes that more than one ROM uses (fingerprint, face unlock, BPF, SELinux and so
on) live in `port/hardware.py`.

## Device Info

| | |
|---|---|
| Device | Samsung Galaxy A52s 5G (`SM-A528B` / `a52sxq`) |
| SoC | Qualcomm Snapdragon 778G (`sm7325`) |
| Display | 1080×2400, 60/120 Hz |
| `super` size | `10,643,046,400` bytes (`samsung_dynamic_partitions`) |

### ColorOS Reference Firmware

| | |
|---|---|
| Device | OnePlus 13T (`PKX110`, board `OP60F5L1`) |
| OS | ColorOS 17 (`PKX110_17.0.1.201(CN01)`, Android 17 / API 37) |
| Format | Full OTA zip (`payload.bin`) |

## Requirements

- macOS or Linux build host
- `python3` (or repo `.venv`) with packages from `requirements.txt`
- `java`
- `mkfs.erofs` (Android-capable build, or use `--fs ext4`). The bundled Apple Silicon
  build needs `brew install pcre2 lz4 xz zstd xxhash`
- Local `a52sxq_stock/` directory next to `port.sh`

## Usage

```bash
./port.sh <firmware.zip|dir> [output_twrp.zip] [options]
./port.sh --repack <old_port.zip> <output_twrp.zip> [--bundle <dir>|--no-bundle]
```

### Options

| Option | Description |
|---|---|
| `--fs erofs\|ext4` | `system.img` filesystem (default: `erofs`) |
| `--work-dir <dir>` | Work directory (default: `./tmp/a52sxq_port`) |
| `--reuse-cache` | Skip payload extraction if unpacked tree exists |
| `--keep-work` | Keep staging directory after zip creation |
| `--adb-pubkey <path>` | Embed an ADB public key (e.g. `~/.android/adbkey.pub`) |
| `--release` | Release build (ADB off by default, no debug props, no ADB key) |
| `--no-aperture` | Skip bundling Aperture camera |
| `--permissive` | Build with SELinux permissive (default: enforcing) |
| `--debloat-file <file>` | Debloat list to use instead of the ROM's own |
| `--keep <entry>` / `--debloat <entry>` | Keep or add a debloat path (repeatable) |
| `--no-debloat` | Turn debloating off |
| `--dsu` | DSU Sideloader zip with only `system` and `product` |
| `--cn-cards` | Keep Quick Glance and Intelligent Service Framework (default) |
| `--no-cn-cards` | Remove Quick Glance and Intelligent Service Framework |
| `--allow-oversize` | Bypass `super` size budget check |
| `--bundle <dir>` | Directory of partition images to flash as-is (default: `a52sxq_stock/bundle` when present) |
| `--no-bundle` | Build `system`/`product` only |
| `--repack <zip>` | Reuse `system`/`product` from an existing port zip and regenerate the installer and bundled images |
| `-h`, `--help` | Show help |

### Examples

```bash
# Full build
./port.sh <firmware.zip>

# Rebuild reusing the unpacked cache
./port.sh <firmware.zip> out.zip --reuse-cache

# Repack an existing port zip with a different bundle
./port.sh --repack old.zip new.zip --bundle a52sxq_stock/bundle
```

HyperOS builds also pick up Google apps from a local, untracked
`saved_google_apps/` directory when it exists.

## Device files

| Path under `device/a52sxq/` | Used by |
| --- | --- |
| `bin/`, `etc/`, `init/`, `overlay/`, `sepolicy/`, `rw-system-add.sh`, `config.json` | Shared hardware fixes (OriginOS installs only part of them) |
| `face/` | Face unlock permission files |
| `system.prop` | ColorOS; HyperOS and MagicOS take it without the OPlus-only lines |
| `bt_apex_fix/` | HyperOS, MagicOS, OriginOS |
| `coloros/` | ColorOS / OxygenOS only |
| `hyperos/` | HyperOS / MIUI only |
| `originos/` | OriginOS only |

## Tests

```bash
python3 -m pytest -q tests
```
