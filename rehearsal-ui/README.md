# Live audio setup

1. Plug in your audio interface and choose its input and your accompaniment output.
2. Select parts and enter a style prompt. Expand **Model parameters** for GPU and sampling settings.
3. Start the stream. The stereo return starts muted at 15% gain. Unmute and bring it up deliberately; stop before changing devices or model settings.

Keep the dry signal on your interface or mixer. If using a mixer, send Magenta a dedicated mix that excludes its own return. Use headphones if a microphone could pick up the speakers. The live path sends the generated accompaniment to the output you select and keeps the audio on your computer.

Launch with `./open-magenta` from the project root, or run `./open-magenta --serve` for foreground logs. The page binds to `127.0.0.1:4188`.

To exercise the full live path with synthetic audio on virtual PipeWire endpoints, run `python3 rehearsal-ui/smoke_live.py` after installing the engine, weights and Rust helper. Device routing, timing and feedback depend on your hardware and mixer configuration; verify them during soundcheck.
