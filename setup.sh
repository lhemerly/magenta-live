#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"

engine_revision=98d4ba3c1e08cbd43deba919a99d740dacb4945d
weights_revision=fb49737d6362de908cd4528406252ca534791cd1
weights_name=magenta-rt3-base-q8_0.gguf
weights_size=3594652384
weights_sha=a2446c79d8dac9d6558a8decefbc7f442008caf31c05ee1a744de0980ae5a429
weights_url="https://huggingface.co/audio-cpp/Magenta-RealTime-3-GGUF/resolve/$weights_revision/$weights_name?download=true"
source_path=".runtime/audio.cpp-$engine_revision"

usage() {
    echo "Usage: ./setup.sh [all|engine|weights|verify]"
}
download() {
    curl --fail --location --retry 3 --connect-timeout 20 "$@"
}
verify_weights() {
    printf '%s  %s\n' "$weights_sha" "$1" | sha256sum --check
}
install_engine() {
    if [[ ! -f "$source_path/CMakeLists.txt" ]]; then
        (
            staging=$(mktemp -d .runtime/source.XXXXXXXX)
            trap 'rm -rf -- "$staging"' EXIT
            download --retry-all-errors --output "$staging/source.tar.gz" \
                "https://codeload.github.com/0xShug0/audio.cpp/tar.gz/$engine_revision"
            tar -xzf "$staging/source.tar.gz" -C "$staging"
            mv -T "$staging/audio.cpp-$engine_revision" "$source_path"
        )
    fi
    (
        cd "$source_path"
        local pcm_patch="../../stream-pcm.patch"
        local only_patch="../../stream-only.patch"
        # Check the complete patch first because it changes live PCM context lines.
        if ! patch --batch --reverse --dry-run -p1 < "$only_patch" >/dev/null; then
            if patch --batch --forward --dry-run -p1 < "$pcm_patch" >/dev/null; then
                patch --batch --forward -p1 < "$pcm_patch"
            elif ! patch --batch --reverse --dry-run -p1 < "$pcm_patch" >/dev/null; then
                echo "Unable to apply the live PCM patch to the pinned engine." >&2
                return 1
            fi
            patch --batch --forward -p1 < "$only_patch"
        fi
        # This target builds only MRT3 and its dependencies.
        bash scripts/build_linux.sh --deployment-build --backend vulkan \
            --model-set custom --models magenta_realtime_3 --target audiocpp_cli \
            --jobs "${JOBS:-4}"
    )
    ./"$source_path/build/linux-vulkan-release/bin/audiocpp_cli" --list-devices
}
install_weights() {
    local model="models/$weights_name"
    if [[ -f "$model" ]]; then
        verify_weights "$model"
        return
    fi
    if [[ ! -f "$model.part" ]] || [[ "$(stat -c %s "$model.part")" != "$weights_size" ]]; then
        for attempt in 1 2 3; do
            if curl --fail --location --connect-timeout 20 --speed-time 60 --speed-limit 1024 \
                --continue-at - --output "$model.part" "$weights_url"; then
                break
            fi
            if [[ "$attempt" == 3 ]]; then
                return 1
            fi
            sleep "$attempt"
        done
    fi
    if ! verify_weights "$model.part"; then
        echo "Invalid download. Remove $model.part before retrying." >&2
        return 1
    fi
    mv -- "$model.part" "$model"
}

mkdir -p .runtime models
# Separate locks permit the engine build and weight download to run concurrently.
case "${1:-all}" in
    all) (flock -x 9; install_engine) 9>.runtime/engine.lock
         (flock -x 9; install_weights) 9>.runtime/weights.lock ;;
    engine) (flock -x 9; install_engine) 9>.runtime/engine.lock ;;
    weights) (flock -x 9; install_weights) 9>.runtime/weights.lock ;;
    verify) (flock -s 9; verify_weights "models/$weights_name") 9>.runtime/weights.lock ;;
    -h|--help) usage ;;
    *) usage >&2; exit 2 ;;
esac
