#!/bin/bash
set -euo pipefail
cargo build --manifest-path stage-core/Cargo.toml --locked --release --bin magenta-arrangement
mkdir -p dist/{runtime,rehearsal-ui,stage-core/target/release}
cp runtime/{audiocpp_cli,ENGINE-NOTICES.txt} dist/runtime/
cp runtime/budget dist/
cp rehearsal-ui/{controls.py,desktop.py,gpu.py,live_audio.py,panel.html,pulse.py} dist/rehearsal-ui/
cp stage-core/target/release/magenta-arrangement dist/stage-core/target/release/
cp open-magenta get-model mrt3 original.py models.json README.md dist/
chmod +x dist/{budget,get-model,open-magenta,mrt3,runtime/audiocpp_cli}
(cd dist; find . -type f ! -name SHA256SUMS -print0 |sort -z|xargs -0 sha256sum >SHA256SUMS)
out=Magenta-Live-Linux-x86_64.run
cat packaging/linux-header >"$out"
tar --sort=name --mtime=@0 --owner=0 --group=0 -C dist -czf - . >>"$out"
chmod +x "$out"
