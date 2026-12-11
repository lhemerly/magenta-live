# Magenta Live

Play an instrument or feed a live mix into your audio interface. Magenta Live listens and generates accompaniment on your computer. Pick instruments, describe a style, and send the stereo accompaniment to the output of your choice.

The app runs on Linux with PipeWire and Vulkan. It uses the Magenta RealTime 3 Base model with Q8 weights and gives you live control of mute, return level, and sampling settings.

## Start streaming

Install Bash, Python 3.10+, Rust and Cargo, a C++ compiler (GCC 13+), CMake, Make or Ninja, curl, patch, and Vulkan development headers with `glslc`. Use a working PipeWire session with `pw-cat` and `pw-dump`. Install `xdg-utils` for automatic browser launch.

```sh
./setup.sh
cargo build --release --locked --manifest-path stage-core/Cargo.toml
./open-magenta
```

Open [localhost:4188](http://127.0.0.1:4188/) if the browser doesn't open automatically. Select your input and output, choose parts and a style, and start. The return starts muted. Unmute it when you're ready. Keep your dry instrument or vocal path on your interface or mixer, and keep the accompaniment out of the input mix to avoid feedback.

Bass, drums and named instruments guide one generated stereo mix. The Q8 weights are a separate 3.59 GB download verified by SHA-256. The launcher and streaming controls run locally. Test the timing with your own audio interface before performing live.

## Command line

```sh
./mrt3 devices
./mrt3 generate --seconds 10 --prompt 'warm analog synth and brushed drums' --out generated.wav
./mrt3 accompany song.wav --role bass --prompt 'disco funk bass' --out bass.wav
```

The live UI accepts real input devices. For piping audio into the engine, `mrt3 accompany -` reads 48 kHz stereo signed 16-bit PCM from stdin and `--stream-pcm` emits 48 kHz stereo float PCM. Run `./mrt3 accompany --help` for file and streaming options. See the [live setup guide](rehearsal-ui/README.md) for routing and verification.

## Upstream components

- [Google Magenta RealTime 3](https://huggingface.co/google/magenta-realtime-3): model and usage terms.
- [audio.cpp at the pinned revision](https://github.com/0xShug0/audio.cpp/tree/98d4ba3c1e08cbd43deba919a99d740dacb4945d): native Vulkan inference engine. The two streaming patches adapt this engine; upstream copyright and license are included in [licenses/audio.cpp-Apache-2.0.txt](licenses/audio.cpp-Apache-2.0.txt).
- [Pinned Q8 model package](https://huggingface.co/audio-cpp/Magenta-RealTime-3-GGUF/tree/fb49737d6362de908cd4528406252ca534791cd1): downloaded separately by `setup.sh`.
