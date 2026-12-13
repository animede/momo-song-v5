#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
runtime="${MOMO_FLASH_RUNTIME_DIR:-$script_dir/.flash-runtime}"
mkdir -p "$runtime/bin" "$runtime/data" "$runtime/config" "$runtime/cache"
export XDG_DATA_HOME="$runtime/data"
export XDG_CONFIG_HOME="$runtime/config"
export XDG_CACHE_HOME="$runtime/cache"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
    echo "Usage: ./setup_flash.sh [--help]"
    echo "Installs the official ACE Music V1 Flash CLI, environment, and weights into .flash-runtime."
    exit 0
fi
if [[ $# -ne 0 ]]; then
    echo "Unknown argument: $1" >&2
    exit 2
fi

binary="$runtime/bin/acemusic"
if [[ ! -x "$binary" ]]; then
    installer="$(mktemp)"
    trap 'rm -f "$installer"' EXIT
    curl -fsSL --retry 3 \
        https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.sh \
        -o "$installer"
    # The official installer verifies the published SHA-256 of the CLI archive.
    sh "$installer" --prefix "$runtime/bin"
else
    "$binary" setup
    "$binary" download
fi

cat > "$runtime/start-service.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
runtime="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export XDG_DATA_HOME="$runtime/data"
export XDG_CONFIG_HOME="$runtime/config"
export XDG_CACHE_HOME="$runtime/cache"
exec "$runtime/bin/acemusic" service start --port 23765 "$@"
EOF
chmod +x "$runtime/start-service.sh"
echo "ACE Music V1 Flash is ready: $binary"
