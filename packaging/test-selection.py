"""Check desktop admission and model routing without GPU, model downloads or audio."""
import hashlib, json, shutil, subprocess, sys, tempfile, threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'rehearsal-ui'))
import gpu

with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    shutil.copy(root/'mrt3',base)
    (base/'runtime').mkdir()
    cli = base/'runtime/audiocpp_cli'
    cli.write_text('#!/bin/sh\nprintf "%s\\n" "$@" >&2\n')
    cli.chmod(0o755)
    (base/'models').mkdir()
    data = json.loads((root/'models.json').read_text())
    for total,free in [(8<<30,8<<30),(16<<30,9<<30),(0,-1)]:
        try: gpu.admit(dict(total=total,free=free),'original',data['original'])
        except RuntimeError: pass
        else: raise AssertionError('Insufficient or unknown capacity accepted')
    gpu.admit(dict(total=16<<30,free=13<<30),'original',data['original'])
    live = SimpleNamespace(root=base,halt=threading.Event())
    for key in ('f16','q8','original'):
        content = key.encode()
        spec = data[key]
        spec.update(size=len(content),sha256=hashlib.sha256(content).hexdigest())
        (base/'models'/spec['name']).write_bytes(content)
    (base/'models.json').write_text(json.dumps(data))
    for v in ('q8','q4_k','q5_0','q6_k','f16','original','q8'):
        selected = v if v in ('f16','original') else 'q8'
        args=['--variant',v,'--device','1']
        p=subprocess.run([base/'mrt3','accompany','-','--stream-pcm','--stream-only',*args],
            input=b'',capture_output=True,check=True)
        cmd=p.stderr.decode().splitlines()
        path=base/'models'/data[selected]['name']
        assert cmd[cmd.index('--model')+1]==str(path)
        assert cmd[cmd.index('--device')+1]=='1'
        assert cmd[cmd.index('--backend')+1]=='vulkan'
        assert [s for s in cmd if s.startswith('magenta_realtime_3.weight_type=')]==(
            [] if v==selected else ['magenta_realtime_3.weight_type='+v])
        def reject(msg):
            try: gpu.check(live,args)
            except RuntimeError as e: assert msg in str(e),e
            else: raise AssertionError(msg)
        path.write_bytes(b'x'*len(selected))
        reject('Incorrect model.')
        path.write_bytes(b'')
        reject('Incorrect model size')
        path.write_bytes(selected.encode())
        with patch.object(gpu,'cards',return_value=[dict(id='0',total=16<<30,free=12<<30)]):
            reject('unavailable')
        with patch.object(gpu,'cards',return_value=[dict(id='1',total=6<<30,free=5<<30)]):
            reject('8 GB')
        with patch.object(gpu,'cards',return_value=[dict(id='1',total=8<<30,free=0)]):
            reject('Less GPU budget')
        if v=='original':
            with patch.object(gpu,'cards',return_value=[dict(id='1',total=0,free=-1)]):
                reject('larger GPU')
            with patch.object(gpu,'cards',return_value=[dict(id='1',total=16<<30,free=0)]):
                reject('Less GPU budget')
        print(v,'routing, integrity, missing adapter and memory checks passed')
