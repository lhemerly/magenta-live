import json,re,subprocess,time,threading,math,hashlib
from array import array
def cards(root):
    try:
        lines=subprocess.check_output([root/'mrt3','devices'],text=True,timeout=8,stderr=subprocess.DEVNULL)
    except (OSError,subprocess.SubprocessError):return []
    try:
        stats=[line.split('\t',2) for line in subprocess.check_output([root/'budget'],text=True,timeout=4).splitlines()]
    except (OSError,subprocess.SubprocessError):stats=[]
    result=[]
    for n,label in re.findall(r'^Vulkan:(\d+) "(.+)"',lines,re.M):
        matches=[(int(t),int(f)) for t,f,name in stats if name==label]
        total,free=matches[0] if len(matches)==1 else (0,-1)
        result.append(dict(id=n,label=label,total=total,free=free))
    return result
def admit(card,base,spec):
    if card['total'] and card['total']<8300000000:raise RuntimeError('8 GB of dedicated VRAM is required.')
    if base=='original' and card['total']<spec['size']:raise RuntimeError('Original FP32 requires a confirmed larger GPU. Try Q8 or F16.')
    if 0<=card['free']<spec['size']:raise RuntimeError('Less GPU budget than the checkpoint size. Free GPU memory or choose another adapter.')

def check(live,args):
    variant=args[args.index('--variant')+1]
    base=variant if variant in ('f16','original') else 'q8'
    spec=json.loads((live.root/'models.json').read_text())[base]
    p=live.root/'models'/spec['name']
    if not p.exists():raise RuntimeError('Download the model with ./get-model '+base)
    if p.stat().st_size!=spec['size']:raise RuntimeError('Incorrect model size. Verify '+spec['name'])
    with p.open('rb') as f:
        h=hashlib.sha256()
        while data:=f.read(8*1024*1024):
            if live.halt.is_set():raise RuntimeError('Stopped')
            h.update(data)
    if h.hexdigest()!=spec['sha256']:
        raise RuntimeError('Incorrect model. Verify the selected model before starting.')
    selected=args[args.index('--device')+1]
    card=next((d for d in cards(live.root) if d['id']==selected),None)
    if not card:raise RuntimeError('Selected Vulkan device unavailable. Refresh devices.')
    admit(card,base,spec)
    model=live._spawn([str(live.root/'mrt3'),'accompany','-','--stream-pcm','--stream-only',*args],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def timeout():live._error('Vulkan check timed out. Check the driver and available GPU memory.')
    timer=threading.Timer(240,timeout);timer.start()
    try:
        times=[]
        for i in range(61):
            start=time.monotonic()
            model.stdin.write(bytes(7680));model.stdin.flush()
            if i==0:continue
            out=model.stdout.read(15360)
            if len(out)!=15360 or not all(map(math.isfinite,array('f',out))):raise RuntimeError('Vulkan check failed. Check driver, GPU memory and selected device.')
            if i>10:times.append((time.monotonic()-start)*1000)
        summary=f"{sum(times)/len(times):.1f} ms mean · {sorted(times)[47]:.1f} ms p95"
        print('Preflight',card,summary,flush=True)
        if sum(times)/len(times)>40 or sorted(times)[47]>40:
            raise RuntimeError('GPU missed the 40 ms deadline. '+summary+'. Input stayed closed.')
        live.timing=summary
        return model
    finally:
        timer.cancel();timer.join()
