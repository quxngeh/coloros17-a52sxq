# ColorOS 17 for Samsung Galaxy A52s 5G (`a52sxq`)

Firmware-to-TWRP port script for the Samsung Galaxy A52s 5G.

## Device Info

| | |
|---|---|
| Device | Samsung Galaxy A52s 5G (`SM-A528B` / `a52sxq`) |
| SoC | Qualcomm Snapdragon 778G (`sm7325`) |
| Display | 1080×2400, 60/120 Hz |
| `super` size | `10,643,046,400` bytes (`samsung_dynamic_partitions`) |

### Reference Source Firmware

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
