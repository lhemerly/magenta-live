#!/bin/bash
set -eu
pipewire > "$RUNNER_TEMP/pw.log" 2>&1 &
sleep 1
wireplumber > "$RUNNER_TEMP/wp.log" 2>&1 &
sleep 2
pw-loopback -c 2 --capture-props='media.class=Audio/Sink node.name=QAfeed node.description=QAfeed audio.position=[FL FR]' --playback-props='media.class=Audio/Source node.name=QAinput node.description=QAinput audio.position=[FL FR]' &
pw-cli create-node adapter '{ factory.name=support.null-audio-sink node.name=QAoutput node.description=QAoutput media.class=Audio/Sink object.linger=true audio.position=[FL FR] }'
sleep 2
pw-dump | jq -r '.[]|select(.type=="PipeWire:Interface:Node")|.info.props | [.["node.name"],.["media.class"]]|@tsv'
python3 -c 'import math,sys,struct
b=b"".join(struct.pack("<hh",s,s) for i in range(24000) for s in [int(15000*math.sin(2*math.pi*220*i/48000)*math.exp(-i/3500))])
for _ in range(100):sys.stdout.buffer.write(b)' | pw-cat --playback --target QAfeed --rate 48000 --channels 2 --format s16 - &
app="$XDG_DATA_HOME/magenta-live-preview/current"
export PYTHONPATH="$PWD/packaging/virtual-test"
touch "$app/models/magenta-rt3-base-q8_0.gguf" "$app/models/magenta-rt3-base-original.gguf"
timeout 60 xvfb-run -a "$app/open-magenta"
test -e "$app/route.ok"
test -e "$app/synthetic-input.ok"
! pgrep -fa '^python3 -u -c import sys,struct'
"$app/../uninstall"
