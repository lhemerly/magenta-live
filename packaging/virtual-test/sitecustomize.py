"""CI-only routing fixture. No GPU or model claims. Only runs in temporary CI installation."""
import os, sys
if os.environ.get('GITHUB_ACTIONS')=='true' and sys.argv[0].endswith('desktop.py'):
 import gi, time, subprocess
 from pathlib import Path
 gi.require_version('Gtk','3.0')
 from gi.repository import Gtk,GLib
 real=Gtk.main
 def test():
    import gpu
    app=sys.modules['__main__']
    original_check=gpu.check
    gpu.cards=lambda root:[dict(id="0",label="CI test DSP",total=8<<30,free=7<<30),dict(id="1",label="CI test large",total=16<<30,free=14<<30)]
    def fixture(live,args):
        print('Fixture',args,flush=True)
        if 'original' in args:
            assert args[args.index('--device')+1]=='1'
            return original_check(live,args)
        assert 'q5_0' in args
        live.timing='TEST DSP'
        return live._spawn(['python3','-u','-c',"""import sys,struct
from pathlib import Path
seen=False
while True:
 b=sys.stdin.buffer.read(7680)
 if len(b)!=7680:break
 if not seen and any(b):
  seen=True;Path('synthetic-input.ok').touch()
 sys.stdout.buffer.write(struct.pack('<f',0.08)*3840)
"""],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    gpu.check=fixture
    stage=0
    since=time.monotonic()
    def answer(code):
        for w in Gtk.Window.list_toplevels():
            if isinstance(w,Gtk.MessageDialog):
                w.response(code)
                return False
        return True
    def tick():
        nonlocal stage,since
        status=app.live.status()
        print(stage,status,flush=True)
        if status['state']=='error' and stage not in (10,11): os._exit(2)
        if stage==0 and time.monotonic()-since>2:
            app.js("""(()=>{
              const set=(s,v)=>{s.value=v;s.dispatchEvent(new Event('change',{bubbles:true}))};
              const pick=(s,n)=>set(s,Array.from(s.options).find(o=>o.text.includes(n)).value);
              pick(input,'QAinput');pick(output,'QAoutput');set(variant,'original');set(gpu,'0');
              if (!start.disabled || !q('#budget').textContent.includes('10.39')) return;
              set(gpu,'1');
              if (start.disabled) return;
              document.querySelector('[name=bass]').checked=true;
              start.click()
            })()""")
            stage=10
        elif stage==10 and status['state']=='error':
            assert 'Incorrect model size' in status['message'] and not app.live.procs
            print('PASS 8GB blocked, 16GB invalid original refused before capture',flush=True)
            stage=11
        elif stage==11:
            app.js("variant.value='q5_0';variant.dispatchEvent(new Event('change',{bubbles:true}));start.click()")
            stage=1
        elif stage==1 and status['state']=='running':
            assert status['muted']
            app.js('mute.click()')
            stage=2
            since=time.monotonic()
        elif stage==2 and not status['muted'] and time.monotonic()-since>6:
            GLib.timeout_add(150,answer,Gtk.ResponseType.CANCEL)
            app.window.close()
            stage=3
        elif stage==3:
            assert status['state']=='running' and not status['muted']
            app.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
            stage=4
        elif stage==4 and status['muted']:
            app.js("stop.click()")
            stage=5
        elif stage==5 and status['state']=='idle' and not app.live.procs:
            app.js("start.click()")
            stage=6
        elif stage==6 and status['state']=='running':
            assert status['muted']
            GLib.timeout_add(150,answer,Gtk.ResponseType.OK)
            app.window.close()
            stage=7
            return False
        return True
    GLib.timeout_add(500,tick)
    real()
    assert stage==7 and not app.live.procs and app.live.status()['state']=='idle'
    Path('route.ok').touch()
    print('PASS installed window and PipeWire with injected DSP, mute, Stop, restart, cancel, confirmed close, cleanup',flush=True)
 Gtk.main=test
