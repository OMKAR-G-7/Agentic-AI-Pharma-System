#!/usr/bin/env bash
set -euo pipefail
umask 022

base=/opt/pharmagent-v6-test
tools="$base/tools"
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
python_build=cpython-3.14.11-linux-x86_64-gnu
python_dir="$tools/python/$python_build"
python="$python_dir/bin/python3.14"
uv="$tools/bin/uv"
ollama_version=v0.40.24
ollama_sha256=0c19ca9dd31b1c942442ddbe2eb901a9961ee55d127e3d0828f34cb4beef2245
whisper_revision=ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66
playwright_version=1.66.0

if (( EUID != 0 )) || [[ $(uname -m) != x86_64 ]]; then
    echo "Run as root on the existing x86_64 Ubuntu staging host." >&2
    exit 2
fi

install -d -m 0755 "$tools"
exec 9>"$tools/.install.lock"
flock -n 9

install_runtime() (
    source_python="/home/ubuntu/.local/share/uv/python/$python_build"
    source_uv=/home/ubuntu/.local/bin/uv
    install -d -m 0755 "$tools/bin" "$tools/python"
    if [[ ! -x $python ]]; then
        incoming=$(mktemp -d "$tools/python/.cpython-incoming.XXXXXX")
        trap 'rm -rf -- "$incoming"' EXIT
        cp -a --no-preserve=ownership "$source_python"/. "$incoming"/
        chmod -R go-w "$incoming"
        chmod 0755 "$incoming"
        "$incoming/bin/python3.14" -c 'import sqlite3, ssl, sys; assert sys.version_info[:3] == (3, 14, 11)'
        mv -T "$incoming" "$python_dir"
    fi
    if [[ ! -x $uv ]]; then
        install -m 0755 "$source_uv" "$uv"
    fi
    "$python" --version
    "$uv" --version
)

install_ocr() (
    ocr="$tools/ocr"
    if [[ ! -x $ocr/bin/tesseract ]]; then
        incoming=$(mktemp -d "$tools/.ocr-incoming.XXXXXX")
        trap 'rm -rf -- "$incoming"' EXIT
        chmod 0755 "$incoming"
        install -d "$incoming/bin" "$incoming/root"
        install -d -m 0755 -o _apt "$incoming/packages"
        plan=$(apt-get -s --no-upgrade --no-install-recommends install tesseract-ocr tesseract-ocr-eng)
        mapfile -t packages < <(
            { printf '%s\n' tesseract-ocr tesseract-ocr-eng; awk '/^Inst / {print $2}' <<< "$plan"; } | sort -u
        )
        (cd "$incoming/packages" && runuser -u _apt -- apt-get download "${packages[@]}")
        for package in "$incoming"/packages/*.deb; do
            dpkg-deb -x "$package" "$incoming/root"
        done
        cat > "$incoming/bin/tesseract" <<'WRAPPER'
#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
export LD_LIBRARY_PATH="$base/root/usr/lib/x86_64-linux-gnu"
export TESSDATA_PREFIX="$base/root/usr/share/tesseract-ocr/5/tessdata"
exec "$base/root/usr/bin/tesseract" "$@"
WRAPPER
        chmod 0755 "$incoming/bin/tesseract"
        "$incoming/bin/tesseract" --list-langs | grep -Fx eng
        rm -rf -- "$incoming/packages"
        mv -T "$incoming" "$ocr"
    fi
    "$ocr/bin/tesseract" --version
    "$ocr/bin/tesseract" --list-langs | grep -Fx eng
)

install_whisper() (
    cache="$tools/whisper_models"
    install -d -m 0755 "$cache"
    HF_HUB_DISABLE_XET=1 HF_HUB_DISABLE_TELEMETRY=1 \
        "$base/venv/bin/python" - "$cache" "$whisper_revision" <<'PY'
from pathlib import Path
import sys

from huggingface_hub import snapshot_download

cache, revision = sys.argv[1:]
snapshot = Path(snapshot_download(
    "Systran/faster-whisper-base",
    revision=revision,
    cache_dir=cache,
    allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"],
))
required = {"config.json", "model.bin", "tokenizer.json"}
if not all((snapshot / name).is_file() for name in required):
    raise RuntimeError("The pinned Whisper snapshot is incomplete.")

# Faster Whisper resolves the named base model through the cache's main ref.
refs = snapshot.parents[1] / "refs"
refs.mkdir(exist_ok=True)
temporary = refs / ".pharmagent-main"
temporary.write_text(revision, encoding="utf-8")
temporary.replace(refs / "main")
print("Whisper base snapshot " + revision)
PY
    chmod -R a+rX "$cache"
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 "$base/venv/bin/python" - "$cache" <<'PY'
import sys

from faster_whisper import WhisperModel

model = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=2,
                     num_workers=1, local_files_only=True, download_root=sys.argv[1])
print(f"Whisper base loaded on {model.model.device}")
PY
)

install_browser() (
    browser="$tools/browser"
    install -d -m 0755 "$browser"
    if [[ ! -x $browser/venv/bin/python ]]; then
        "$uv" venv --python "$python" "$browser/venv"
    fi
    "$uv" pip install --no-cache --python "$browser/venv/bin/python" "playwright==$playwright_version"
    "$uv" pip check --python "$browser/venv/bin/python"
    PLAYWRIGHT_BROWSERS_PATH="$browser/chromium" "$browser/venv/bin/python" -m playwright install --only-shell chromium
)

install_ollama() (
    distribution="$tools/ollama/$ollama_version"
    install -d -m 0755 "$tools/ollama"
    if [[ ! -x $distribution/bin/ollama ]]; then
        incoming=$(mktemp -d "$tools/ollama/.incoming.XXXXXX")
        trap 'rm -rf -- "$incoming"' EXIT
        chmod 0755 "$incoming"
        archive="$incoming/ollama-linux-amd64.tar.zst"
        curl --proto '=https' --proto-redir '=https' --fail --silent --show-error --location \
            --retry 3 --connect-timeout 10 --max-time 850 \
            "https://github.com/ollama/ollama/releases/download/$ollama_version/ollama-linux-amd64.tar.zst" \
            -o "$archive"
        printf '%s  %s\n' "$ollama_sha256" "$archive" | sha256sum --check
        install -d "$incoming/distribution"
        tar --zstd --extract --file "$archive" --directory "$incoming/distribution" --no-same-owner
        test -x "$incoming/distribution/bin/ollama"
        mv -T "$incoming/distribution" "$distribution"
    fi

    unit=pharmagent-v6-ollama.service
    destination="/etc/systemd/system/$unit"
    if [[ -e $destination ]]; then
        cmp "$here/$unit" "$destination"
    else
        if [[ -n $(ss -H -ltn 'sport = :11434') ]]; then
            echo "Port 11434 is already in use." >&2
            return 1
        fi
        systemd-analyze verify "$here/$unit"
        install -m 0644 "$here/$unit" "$destination"
        systemctl daemon-reload
    fi
    systemctl enable --now "$unit"
    endpoint=http://127.0.0.1:11434
    curl --noproxy '*' --fail --silent --show-error --retry 20 --retry-connrefused \
        --retry-delay 1 --connect-timeout 2 "$endpoint/api/version"
    printf '\n'
    [[ $(ss -H -ltn 'sport = :11434' | awk '{print $4}') == 127.0.0.1:11434 ]]
    curl --noproxy '*' --fail --silent --show-error --max-time 720 "$endpoint/api/pull" \
        -H 'Content-Type: application/json' --data '{"model":"llama3.2","stream":false}' |
        /usr/bin/python3 -c 'import json, sys; result = json.load(sys.stdin); assert result.get("status") == "success"'
    echo "Llama 3.2 is available on local Ollama."
)

if (( $# == 0 )); then
    set -- runtime ocr whisper browser ollama
fi
for component in "$@"; do
    case "$component" in
        runtime) install_runtime ;;
        ocr) install_ocr ;;
        whisper) install_whisper ;;
        browser) install_browser ;;
        ollama) install_ollama ;;
        *) echo "Unknown tool component $component. Use runtime, ocr, whisper, browser or ollama." >&2; exit 2 ;;
    esac
done
