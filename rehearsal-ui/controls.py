import math,subprocess,urllib.parse
from pathlib import Path
from live_audio import Live
DIR=Path(__file__).resolve().parent
ROOT=DIR.parent
NAMES = ("piano", "organ", "guitar", "pads", "strings")

def params(query):
    values = urllib.parse.parse_qs(query, keep_blank_values=True, max_num_fields=16,
                                  errors="strict")
    defaults = dict(variant="q8",input="", output="", bass="0", drums="0", other="0", named="",
                    style="", seed="0", temperature="1", top_k="30", threads="4", device="0")
    if any(k not in defaults or len(v) != 1 for k, v in values.items()):
        raise ValueError("Unrecognized or duplicate rehearsal settings.")
    opts = defaults | {k: v[0] for k, v in values.items()}
    endpoints = (opts["input"], opts["output"])
    if any(not v.isascii() or not v.isdecimal() or len(v) > 20 for v in endpoints):
        raise ValueError("Select an audio input and output before starting.")
    if any(opts[k] not in ("0", "1") for k in ("bass", "drums", "other")):
        raise ValueError("Invalid instrument selection.")
    chosen = set(opts["named"].split(",")) if opts["named"] else set()
    if not chosen.issubset(NAMES):
        raise ValueError("Invalid instrument selection.")
    roles = [k for k in ("bass", "drums", "other")
             if opts[k] == "1" or (k == "other" and chosen)]
    if not roles:
        raise ValueError("Select at least one instrument.")
    style = opts["style"].strip()
    if len(style) > 240 or any(ord(c) < 32 or ord(c) == 127 for c in style):
        raise ValueError("Keep the style to 240 characters on one line.")
    parts = [k for k in ("bass", "drums") if opts[k] == "1"]
    parts += [k for k in NAMES if k in chosen]
    if opts["other"] == "1" and not chosen:
        parts.append("other")
    arranger = ROOT / "stage-core" / "target" / "release" / "magenta-arrangement"
    try:
        arrangement = subprocess.run([arranger, style, *parts], check=True, timeout=2,
                                     stdout=subprocess.PIPE, text=True)
        role, prompt = arrangement.stdout.strip().split("\n", 1)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError("Could not start the Magenta arrangement core.") from error
    if opts["variant"] not in ("q8","f16","original","q4_k","q5_0","q6_k"):
        raise ValueError("Select an available model.")
    args = ["--variant",opts["variant"],"--role", role, "--prompt=" + prompt]
    for key, label, parse, low, high in (
        ("seed", "Seed", int, 0, 2**32 - 1), ("temperature", "Temperature", float, 0, 2),
        ("top_k", "Top-k", int, 0, 1024), ("threads", "Threads", int, 1, 32),
        ("device", "Vulkan device", int, 0, 16),
    ):
        try:
            value = parse(opts[key])
            if not math.isfinite(value) or not low <= value <= high:
                raise ValueError()
        except (ValueError, OverflowError) as error:
            raise ValueError(f"{label} must be between {low} and {high}.") from error
        args.extend(("--" + key.replace("_", "-"), str(value)))
    return *endpoints, args
