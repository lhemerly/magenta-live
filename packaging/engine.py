"""Fetch the exact upstream and apply bounded PCM streaming patches."""
import os,pathlib,subprocess as sp,sys,tarfile
P=pathlib.Path
rev='98d4ba3c1e08cbd43deba919a99d740dacb4945d'
sp.run(['curl','-fsSL','--retry','4',f'https://codeload.github.com/0xShug0/audio.cpp/tar.gz/{rev}','-o','engine.tar.gz'],check=True)
P('engine').mkdir()
sp.run(['tar','xzf','engine.tar.gz','--strip-components=1','-C','engine'],check=True)
for file in ['stream-pcm.patch','stream-only.patch']:
 sp.run(['git','apply','--ignore-space-change','--whitespace=nowarn','--directory=engine',file],check=True)
if sys.platform=='win32':
 sp.run([sys.executable,'packaging/winfix.py'],check=True)
 assert 'pcm_fd = _dup' in P('engine/app/cli/main.cpp').read_text()
out=P('runtime');out.mkdir()
notices=[P('engine/LICENSE')]
for name in ['cJSON/LICENSE','ggml/LICENSE','libyaml/License','lz4/LICENSE','sentencepiece/LICENSE','sentencepiece/third_party/*/LICENSE','utf8proc/LICENSE.md']:
 notices+=list(P('engine/external').glob(name))
(out/'ENGINE-NOTICES.txt').write_text('Modified audio.cpp '+rev+' with bounded stream-only PCM and Windows stdio changes.\n'+'\n'.join(str(p)+'\n'+p.read_text(errors='replace') for p in notices),encoding='utf8')
