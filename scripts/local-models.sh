#!/usr/bin/env bash
# Explicit downloads only. No account, API key, paid endpoint or automatic cloud fallback.
set -euo pipefail
root="${ABA_LOCAL_DIR:-$HOME/.cache/aba-local/b13800}"
mkdir -p "$root"
hash_file() {
  if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1; fi
}
download() {
  local url="$1" dest="$2" expected="$3"
  if [ -f "$dest" ] && [ "$(hash_file "$dest")" = "$expected" ]; then
    printf 'Verified: %s\n' "$dest"; return
  fi
  curl --fail --location --retry 2 --connect-timeout 15 --output "$dest.partial" "$url"
  if [ "$(hash_file "$dest.partial")" != "$expected" ]; then
    echo "Checksum mismatch: $dest" >&2; exit 1
  fi
  mv "$dest.partial" "$dest"
}
chat_hash=3d0b790534fe4b79525fc3692950408dca41171676ed7e21db57af5c65ef6ab6
embed_hash=06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439
chat="$root/qwen3-1.7b.gguf"
embed="$root/qwen3-embedding-0.6b.gguf"
release=https://github.com/ggml-org/llama.cpp/releases/download/b13800
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) platform=macos-arm64; runtime_hash=e161a1fbccdbb485384f97a6fde84aeff79f9de22802e675d36a60fc8f32c971;;
  Linux-x86_64) platform=ubuntu-x64; runtime_hash=7c3d012802bdb004a4b0a07fdd750e6aff465504d827337c91697bec0888aa08;;
  *) echo "Pinned binaries: Apple Silicon macOS or Ubuntu-compatible x86_64 Linux only. Intel Mac requires separately building llama.cpp b13800." >&2; exit 1;;
esac
archive="llama-b13800-bin-$platform.tar.gz"
case "${1:-}" in
  setup)
    download "$release/$archive" "$root/$archive" "$runtime_hash"
    mkdir -p "$root/bin"
    tar -xzf "$root/$archive" -C "$root/bin"
    download "https://registry.ollama.ai/v2/library/qwen3/blobs/sha256:$chat_hash" "$chat" "$chat_hash"
    download "https://registry.ollama.ai/v2/library/qwen3-embedding/blobs/sha256:$embed_hash" "$embed" "$embed_hash"
    echo "Ready: run chat and embed in separate terminal tabs."
    ;;
  chat|embed)
    server=$(find "$root/bin" -type f -name llama-server -print -quit)
    test -n "$server" && test -x "$server" || { echo "Run setup first" >&2; exit 1; }
    export LD_LIBRARY_PATH="$(dirname "$server"):${LD_LIBRARY_PATH:-}"
    export DYLD_LIBRARY_PATH="$(dirname "$server"):${DYLD_LIBRARY_PATH:-}"
    # CPU is the verified baseline. Apple Metal acceleration is optional and unverified here.
    common=(--host 127.0.0.1 --parallel 1 --threads "${ABA_LOCAL_THREADS:-4}" --n-gpu-layers "${ABA_LOCAL_GPU_LAYERS:-0}")
    if [ "$1" = chat ]; then
      test "$(hash_file "$chat")" = "$chat_hash"
      exec "$server" -m "$chat" "${common[@]}" --port 8085 --alias aba-qwen3-1.7b --ctx-size 4096 --reasoning off --reasoning-budget 0
    else
      test "$(hash_file "$embed")" = "$embed_hash"
      exec "$server" -m "$embed" "${common[@]}" --port 8086 --alias aba-qwen3-embedding-0.6b --ctx-size 2048 --embeddings --pooling last --ubatch-size 2048 --batch-size 2048
    fi
    ;;
  *) echo "Usage: $0 setup|chat|embed" >&2; exit 2;;
esac
