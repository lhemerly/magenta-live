# Magenta Live · desktop preview

Play into a dedicated window and generate one stereo accompaniment with Google Magenta RealTime 3 Base on your GPU. The preview uses native audio and a local embedded interface. No browser tab, account, audio upload or microphone recording is needed. The separate model download contacts Hugging Face.

## Install

Choose your platform in [Releases](https://github.com/lhemerly/magenta-live/releases). These preview installers are unsigned. Compare the SHA-256 with SHA256SUMS before running. Windows GPU and physical audio performance still need hardware validation.

**Windows 11 x64** — Install an up-to-date Vulkan GPU driver, the Microsoft Visual C++ x64 2015–2022 runtime and Microsoft Edge WebView2 Evergreen Runtime. Use PowerShell `Get-FileHash .\Magenta-Live-Windows-x64-Setup.exe`. Run Setup as your own user, use **Get model** in the Magenta Live Preview Start menu folder and press Q, then open **Magenta Live**. Use F for the optional larger model. Remove the preview under Installed apps.

**Linux x86-64** — Targeted at recent CachyOS with a Vulkan driver and loader, PipeWire and WirePlumber, pw-cat, pw-dump, GTK 3, WebKitGTK 4.1, Python 3 with PyGObject, curl and tar. Use your regular desktop account.

```sh
sha256sum -c --ignore-missing SHA256SUMS
bash Magenta-Live-Linux-x86_64.run
cd "${XDG_DATA_HOME:-$HOME/.local/share}/magenta-live-preview/current"
./get-model q8
./open-magenta
```

Use the app menu for later launches. Run `./get-model f16` from that same folder for the larger model. Close the app before updating or running `../uninstall`. Both platforms keep downloaded files in the installation's models folder after uninstall. Remove those separately if no longer needed.

## Original precision (optional)

Choose **Original precision · Base FP32** for Google's original generator and codec values. Leave Q8 selected to avoid this additional download. This is an experimental option for larger GPUs. An 8 GB card cannot pass its memory gate.

- Windows x64 requires 64-bit Python 3.10 or newer for this import only. Open **Get model** and choose **O**.
- On Linux, use `./get-model original` from the installed folder. The importer needs Python 3.10+ and uses only the standard library.
- Review the sizes and confirm. Allow 24 GB free on the destination drive for the 9.47 GB [Google Base checkpoint](https://huggingface.co/google/magenta-realtime-3/blob/d432ee581d834114ee99e1b11cca1b1d91f5b61b/checkpoints/mrt3_base.safetensors), the shared 3.59 GB package and a 10.39 GB output. Place already downloaded inputs with the exact names from models.json under models to import offline. An existing Q8 installation saves 3.59 GB of network transfer.
- Refresh the app after verification. The original source stays in models and can be archived separately once conversion succeeds. An interrupted transfer can resume. Move a corrupt input or leftover conversion file ending in .part aside before retrying.

[The pinned converter](https://github.com/0xShug0/audio.cpp/blob/98d4ba3c1e08cbd43deba919a99d740dacb4945d/tools/gguf/magenta_realtime_3_convert.py) supports `--type orig`. The bundled importer implements its tensor layout using 32-bit words. It takes all 510 generator and codec tensors directly from Google. The shared Q8 file supplies only layout metadata, embedded resources and 554 already-FP32 MusicCoCa tensors. The engine uses the first 12 codec codebooks. The importer retains the other 52 in GGUF metadata so the complete source tensor values can be recovered. It reverses every layout transformation and compares every byte against the source. Both input hashes and the deterministic output hash are checked before activation.

All 1,064 runtime tensors use FP32 storage. This describes weight storage. The [upstream attention code](https://github.com/0xShug0/audio.cpp/blob/98d4ba3c1e08cbd43deba919a99d740dacb4945d/src/models/magenta_realtime_3/runtime.cpp#L291-L296) still casts keys, values and the streaming mask to F16 during inference. The app requires a confirmed local heap of at least 10,387,375,584 bytes, checks the driver budget when available and tests the model before capture. A larger GPU with additional headroom is necessary. No GPU size guarantees live speed. Plan for 24 GB or more system RAM as a precaution. In the [Linux CPU conversion and loader check](https://github.com/lhemerly/magenta-live/actions/runs/48981485129), the import used approximately 546 MiB peak resident memory and the runtime used 8.87 GiB. A four-block CPU generation test took 43.75 seconds including load. The live app uses Vulkan and rejects slow sessions. FP32 live GPU performance has not been verified.

## First session

1. Start with headphones and a low return level. Route only your dry input to the model. Monitor your own signal at the interface and keep the accompaniment out of the input mix.
2. Refresh devices after a download. Choose input and output, the physical GPU, Q8, instruments and style. Parts guide a single generated mix. They are not separate stems.
3. Press Start. The app checks the selected file, loads the model and measures synthetic input before starting capture. Wait for live status. The accompaniment starts muted. Unmute when ready. Escape mutes the return while capture continues.
4. Stop releases audio and the model. Stop before changing the GPU or model. Confirm closing an active window to end the session.

## Hardware and model selection

**Minimum 8 GB dedicated VRAM.** Plan for 16 GB system RAM or more and at least 4 GB of free disk for Q8, 6 GB for F16 or 10 GB for both, plus installer space. RAM is planning guidance. Use a current Vulkan 1.2+ driver with 16-bit storage-buffer access. Shared-memory graphics and 6 GB cards are outside the supported target. Vulkan support alone cannot predict speed. Other AMD, NVIDIA and Intel adapters are unverified.

Start with Q8. Use Q4_K if memory is tight. Q5_0 and Q6_K give intermediate transformer precision. All three convert the transformer **from Q8_0** in memory on every start. They share the 3,594,652,384-byte file, can change the sound and take longer to start. They cannot recover the original precision. **F16** uses a separate 5,721,034,144-byte floating-point GGUF without integer weight quantization. This higher-precision Base conversion has 202 F16 and 862 F32 tensors. It is distinct from Google's original checkpoint. The [Linux CPU loader test](https://github.com/lhemerly/magenta-live/actions/runs/48978689252/job/150649203583) verified SHA-256 and generated four finite nonzero stereo blocks with 4.72 GiB peak resident memory. This test only checks loading and generation. F16 is experimental and may need more than 8 GB. No F16 live GPU result yet.

| Selection | Initial wait (s) | Warm p95 (ms) | Approx. additional GPU memory (GiB) |
|---|---:|---:|---:|
| Q8_0 | 2.04 | 33.95 | 3.28 |
| Q4_K | 74.05 | 27.51 | 2.15 |
| Q5_0 | 5.11 | 31.30 | 2.44 |
| Q6_K | 35.48 | 32.38 | 2.72 |

These are individual RX 6600 XT 8 GB RADV Linux engine trials with synthetic input. All four produced finite nonzero output. Each p95 covers 150 warm 40 ms blocks after 10 warmups. These are processing times, not input-to-speaker latency or listening tests. Memory is the peak device-wide change from baseline and includes other graphics activity.

The adapter list comes from the inference engine. Driver memory estimates are hints and may be absent when adapter names repeat or budget reporting is unavailable. Close other GPU applications and try again if memory is short. Each Start tests 50 warm blocks and refuses live capture if the mean or p95 exceeds 40 ms. There is no CPU rescue mode. Later contention can still cause dropouts.

## Sources and terms

Read the [Google Magenta RealTime 3 usage terms](https://huggingface.co/google/magenta-realtime-3#terms-of-use) before downloading. The model is credited to Google Magenta under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [audio-cpp GGUF conversions](https://huggingface.co/audio-cpp/Magenta-RealTime-3-GGUF/tree/fb49737d6362de908cd4528406252ca534791cd1) are distributed separately. File names, immutable revision and SHA-256 values are in [models.json](models.json). Move a damaged download aside before retrying.

The [pinned audio.cpp engine](https://github.com/0xShug0/audio.cpp/tree/98d4ba3c1e08cbd43deba919a99d740dacb4945d) includes local patches for bounded live PCM and platform integration. See [licenses](licenses) and the packaged engine notices. To rebuild, run **Pinned Vulkan engines** from the desired revision, then **Desktop installers** at the same revision with the successful engine run ID. The workflows document native dependencies. The F16 loader test downloads the model on a disposable runner and retains no weights.
