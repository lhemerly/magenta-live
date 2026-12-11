# Magenta arrangement core

This dependency-free Rust crate provides a wet-channel gate and translates selected instruments and a style prompt into the Magenta RealTime 3 role controls. Bass, drums and other can share one model session. Piano, organ, guitar, pads and strings guide the other role in the generated stereo mix.

```sh
cargo test --locked --manifest-path stage-core/Cargo.toml
cargo build --release --locked --manifest-path stage-core/Cargo.toml
```

The live UI can use the release `magenta-arrangement` binary from this crate. PipeWire audio routing and Vulkan process management live in the Python app.
