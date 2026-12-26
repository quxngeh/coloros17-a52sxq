#!/usr/bin/env bash
# Direct ColorOS / HyperOS / MagicOS / OriginOS firmware-to-TWRP port for Samsung Galaxy A52s 5G (a52sxq).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
    cat <<USAGE
Usage: ./port.sh <firmware.zip|dir> [output_twrp.zip] [options]
       ./port.sh --repack <old_port.zip> <output_twrp.zip> [--bundle <dir>|--no-bundle]
       ./port.sh --delta <old.zip|dir> <new.zip|dir> <output_delta.zip>

Options:
  --fs erofs|ext4     system.img filesystem (default: erofs)
  --work-dir <dir>    work directory (default: ./tmp/a52sxq_port)
  --reuse-cache       skip payload extraction if unpacked tree exists
  --keep-work         keep staging dir after zip creation
  --adb-pubkey <path> embed personal ADB public key (e.g. ~/.android/adbkey.pub)
  --release           public build: ADB off by default, no debug props, no ADB key
  --permissive        build a permissive SELinux port
  --no-aperture       skip bundling LineageOS Aperture camera
  --cn-cards          keep the ColorOS CN widget picker (Quick Glance + cards)
  --no-cn-cards       remove Quick Glance and Intelligent Service Framework
  --debloat-file <f>  commentable debloat list (default depends on detected ROM)
  --keep <entry>      keep a debloat path/basename/glob (repeatable)
  --debloat <entry>   add an extra debloat path/glob (repeatable)
  --no-debloat        disable all debloating
  --dsu               output a DSU Sideloader zip with only system/product images
  --allow-oversize    bypass super budget check
  --bundle <dir>      vendor/odm/boot/dtbo/vendor_boot/vbmeta(_system) images to
                      flash as-is (default: a52sxq_stock/bundle when it exists)
  --no-bundle         system/product only; keep the installed vendor/odm/boot
  --repack <zip>      reuse system/product from an existing port zip; only the
                      installer and bundled images are regenerated (minutes)
  -h, --help          show this help
USAGE
}

FS="erofs"
WORK_DIR="./tmp/a52sxq_port"
EXTRA_ARGS=()
POSITIONAL=()
REPACK=""
DELTA=""
SKIP_BUNDLE_FETCH=0

while [ $# -gt 0 ]; do
    case "$1" in
        --fs)
            FS="$2"; shift 2 ;;
        --fs=*)
            FS="${1#*=}"; shift ;;
        --work-dir)
            WORK_DIR="$2"; shift 2 ;;
        --work-dir=*)
            WORK_DIR="${1#*=}"; shift ;;
        --reuse-cache|--keep-work|--no-aperture|--allow-oversize|--release|--permissive|--cn-cards|--no-cn-cards|--no-debloat|--dsu)
            EXTRA_ARGS+=("$1"); shift ;;
        --no-bundle)
            SKIP_BUNDLE_FETCH=1
            EXTRA_ARGS+=("$1"); shift ;;
        --debloat-file|--keep|--debloat)
            EXTRA_ARGS+=("$1" "$2"); shift 2 ;;
        --debloat-file=*|--keep=*|--debloat=*)
            EXTRA_ARGS+=("$1"); shift ;;
        --bundle)
            SKIP_BUNDLE_FETCH=1
            EXTRA_ARGS+=(--bundle "$2"); shift 2 ;;
        --bundle=*)
            SKIP_BUNDLE_FETCH=1
            EXTRA_ARGS+=(--bundle "${1#*=}"); shift ;;
        --repack)
            REPACK="$2"; shift 2 ;;
        --repack=*)
            REPACK="${1#*=}"; shift ;;
        --delta)
            DELTA="$2"; shift 2 ;;
        --delta=*)
            DELTA="${1#*=}"; shift ;;
        --adb-pubkey)
            EXTRA_ARGS+=(--adb-pubkey "$2"); shift 2 ;;
        --adb-pubkey=*)
            EXTRA_ARGS+=(--adb-pubkey "${1#*=}"); shift ;;
        -h|--help)
            usage; exit 0 ;;
        -*)
            echo "Unknown option: $1" >&2; usage; exit 1 ;;
        *)
            POSITIONAL+=("$1"); shift ;;
    esac
done

if [ -n "$DELTA" ]; then
    if [ ! -e "$DELTA" ] || [ "${#POSITIONAL[@]}" -ne 2 ]; then
        usage
        exit 1
    fi
    if [ -x "$SCRIPT_DIR/.venv/bin/python" ]; then
        PYTHON="$SCRIPT_DIR/.venv/bin/python"
    else
        PYTHON="$(command -v python3)"
    fi
    cd "$SCRIPT_DIR"
    exec "$PYTHON" -m port.cli --delta-from "$DELTA" "${POSITIONAL[0]}" "${POSITIONAL[1]}" \
        --work-dir "$WORK_DIR"
fi

if [ -n "$REPACK" ]; then
    if [ ! -f "$REPACK" ] || [ "${#POSITIONAL[@]}" -ne 1 ]; then
        usage
        exit 1
    fi
    if [ -x "$SCRIPT_DIR/.venv/bin/python" ]; then
        PYTHON="$SCRIPT_DIR/.venv/bin/python"
    else
        PYTHON="$(command -v python3)"
    fi
    cd "$SCRIPT_DIR"
    exec "$PYTHON" -m port.cli --repack-from "$REPACK" "${POSITIONAL[0]}" \
        --work-dir "$WORK_DIR" "${EXTRA_ARGS[@]}"
fi

if [ "${#POSITIONAL[@]}" -lt 1 ]; then
    usage
    exit 1
fi

FIRMWARE="${POSITIONAL[0]}"
OUTPUT="${POSITIONAL[1]:-}"

if [ "$FS" != "erofs" ] && [ "$FS" != "ext4" ]; then
    echo "Error: --fs must be erofs or ext4 (got: $FS)" >&2
    exit 1
fi

if [ ! -e "$FIRMWARE" ]; then
    echo "Error: firmware not found: $FIRMWARE" >&2
    exit 1
fi

if [ ! -d "$SCRIPT_DIR/a52sxq_stock" ]; then
    STOCK_REPO="${A52SXQ_STOCK_REPO:-quxngeh/a52sxq_stock}"
    if ! command -v gh >/dev/null 2>&1; then
        echo "Error: a52sxq_stock/ not found and 'gh' CLI is not installed to fetch $STOCK_REPO" >&2
        exit 1
    fi
    echo "a52sxq_stock/ not found; fetching from $STOCK_REPO..."
    if ! gh repo clone "$STOCK_REPO" "$SCRIPT_DIR/a52sxq_stock" -- --depth 1; then
        rm -rf "$SCRIPT_DIR/a52sxq_stock"
        echo "Error: failed to clone $STOCK_REPO (ensure 'gh auth status' is logged in)" >&2
        exit 1
    fi
    if [ "$SKIP_BUNDLE_FETCH" -eq 0 ]; then
        echo "Fetching bundle from $STOCK_REPO latest release..."
        mkdir -p "$SCRIPT_DIR/a52sxq_stock/bundle" "$SCRIPT_DIR/tmp"
        if ! gh release download --repo "$STOCK_REPO" -p "bundle.tar.*" -D "$SCRIPT_DIR/tmp"; then
            rm -rf "$SCRIPT_DIR/a52sxq_stock"
            echo "Error: failed to download bundle.tar.* from $STOCK_REPO" >&2
            exit 1
        fi
        BUNDLE_ARCHIVE="$(find "$SCRIPT_DIR/tmp" -maxdepth 1 -name 'bundle.tar.*' | head -n 1)"
        if [ -z "$BUNDLE_ARCHIVE" ]; then
            rm -rf "$SCRIPT_DIR/a52sxq_stock"
            echo "Error: no bundle.tar.* asset found in $STOCK_REPO release" >&2
            exit 1
        fi
        tar -xf "$BUNDLE_ARCHIVE" -C "$SCRIPT_DIR/a52sxq_stock/bundle"
        rm -f "$BUNDLE_ARCHIVE"
    fi
fi

if [ ! -x "$SCRIPT_DIR/.venv/bin/python" ]; then
    echo "Creating .venv and installing requirements.txt..."
    if command -v uv >/dev/null 2>&1; then
        uv venv --python 3.12 "$SCRIPT_DIR/.venv" || uv venv "$SCRIPT_DIR/.venv"
        uv pip install --python "$SCRIPT_DIR/.venv/bin/python" -r "$SCRIPT_DIR/requirements.txt"
    else
        SYS_PYTHON="$(command -v python3 || true)"
        if [ -z "$SYS_PYTHON" ]; then
            echo "Error: no python3 interpreter found to create .venv" >&2
            exit 1
        fi
        "$SYS_PYTHON" -m venv "$SCRIPT_DIR/.venv"
        "$SCRIPT_DIR/.venv/bin/pip" install -r "$SCRIPT_DIR/requirements.txt"
    fi
fi
PYTHON="$SCRIPT_DIR/.venv/bin/python"
if ! "$PYTHON" -c "import lz4, zstandard, google.protobuf" >/dev/null 2>&1; then
    echo "Installing missing Python dependencies into .venv..."
    if command -v uv >/dev/null 2>&1; then
        uv pip install --python "$PYTHON" -r "$SCRIPT_DIR/requirements.txt"
    else
        "$SCRIPT_DIR/.venv/bin/pip" install -r "$SCRIPT_DIR/requirements.txt"
    fi
fi

if [ "$FS" = "erofs" ] && ! command -v mkfs.erofs >/dev/null 2>&1 && [ ! -x /opt/homebrew/bin/mkfs.erofs ] && [ ! -x "$SCRIPT_DIR/prebuilts/bin/Darwin/x86_64/mkfs.erofs" ]; then
    echo "Error: mkfs.erofs not found (brew install erofs-utils), or use --fs ext4" >&2
    exit 1
fi

if ! command -v java >/dev/null 2>&1; then
    echo "Error: java not found (needed for apktool framework patches)" >&2
    exit 1
fi

cd "$SCRIPT_DIR"
if [ -n "$OUTPUT" ]; then
    exec "$PYTHON" -m port.cli "$FIRMWARE" "$OUTPUT" \
        --fs "$FS" --work-dir "$WORK_DIR" "${EXTRA_ARGS[@]}"
else
    exec "$PYTHON" -m port.cli "$FIRMWARE" \
        --fs "$FS" --work-dir "$WORK_DIR" "${EXTRA_ARGS[@]}"
fi
