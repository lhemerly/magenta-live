"""CPU-only loader test in CI. No GPU performance claims."""
import collections,hashlib,json,math,os,struct,subprocess,resource
spec=json.load(open('models.json'))['original']
path='models/'+spec['name']
types=collections.Counter()
with open(path,'rb') as f:
 def read(fmt):return struct.unpack('<'+fmt,f.read(struct.calcsize('<'+fmt)))[0]
 def string():return f.read(read('Q'))
 def skip(t):
  if t==8:string()
  elif t==9:
   k=read('I')
   n=read('Q')
   if k==0:f.seek(n,1)
   else:
    for _ in range(n):skip(k)
  else:read('BbHhIif?xxQqd'[t])
 assert f.read(4)==b'GGUF' and read('I')==3
 count=read('Q')
 for _ in range(read('Q')):string();skip(read('I'))
 for _ in range(count):
  string()
  for _ in range(read('I')):read('Q')
  types[read('I')]+=1;read('Q')
 print('GGUF type counts',types,flush=True)
 assert types=={0:1064}
r,w=os.pipe()
cmd=['runtime/audiocpp_cli','--model',path,'--family','magenta_realtime_3','--task','gen','--mode','streaming','--backend','cpu','--threads','3','--audio','-','--input-rate','48000','--input-channels','2','--input-format','s16le','--out-format','float32','--request-option','target_role=bass','--request-option','seed=0']
env=dict(os.environ,MRT3_STREAM_PCM_ONLY='1',MRT3_STREAM_PCM_PATH='/proc/self/fd/'+str(w))
with subprocess.Popen(cmd,stdin=subprocess.PIPE,pass_fds=(w,),env=env) as p:
 os.close(w)
 with os.fdopen(r,'rb') as src:
  b=b''.join(struct.pack('<hh',v,v) for i in range(1920) for v in [int(9000*math.sin(2*math.pi*220*i/48000))])
  p.stdin.write(b*2);p.stdin.flush()
  pcm=src.read(15360)
  for _ in range(39):
   p.stdin.write(b);p.stdin.flush();pcm+=src.read(15360)
  p.stdin.close()
  assert p.wait(timeout=60)==0
assert len(pcm)==614400 and any(pcm) and all(map(math.isfinite,memoryview(pcm).cast('f')))
samples=memoryview(pcm).cast('f')
print('Peak',max(map(abs,samples)),'last half RMS',math.sqrt(sum(v*v for v in samples[len(samples)//2:])/(len(samples)//2)),flush=True)
assert max(map(abs,samples))>1e-5
print('Verified FP32 CPU render',len(pcm),hashlib.sha256(pcm).hexdigest(),'max RSS KiB',resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
