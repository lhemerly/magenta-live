#!/usr/bin/env python3
"""Lossless MRT3 Base importer, Python 3.10+ x64. Standard library only.

Tensor naming and layout adapted from audio.cpp magenta_realtime_{2,3}_convert.py
at 98d4ba3c1e08cbd43deba919a99d740dacb4945d, Apache 2.0. See ENGINE-NOTICES.txt.
Reuses only GGUF metadata and the 554 unchanged FP32 MusicCoCa tensors
from the pinned package. No generator bytes are taken from a reduced model.
"""
import array, collections, hashlib, json, math, os, re, shutil, struct, subprocess, sys
from pathlib import Path

def require(condition, message):
    if not condition:
        raise ValueError(message)

def logical(name):
    name = name.removeprefix("params/")
    if name.startswith("depthformer/decoder/decoder_embedding/"):
        target = "token_embedding.weight"
    elif name.startswith("depthformer/decoder/depth_body/transformer/"):
        target = "depth." + name.split("/transformer/", 1)[1]
    elif name.startswith("depthformer/decoder/temporal_body/transformer/"):
        target = "temporal." + name.split("/transformer/", 1)[1]
    elif name.startswith("depthformer/decoder/depth_body/"):
        target = "depth." + name.split("/depth_body/", 1)[1]
    elif name.startswith("depthformer/encoder/body/"):
        target = "condition." + name.split("/body/", 1)[1]
        target = target.replace("layers_1/branched_mulan_embedder/mulan_embedder/", "style/")
        target = target.replace("layers_1/branched_regular_embedder/regular_embedder/", "controls/")
    elif name.startswith("soundstream/"):
        target = "codec." + name.removeprefix("soundstream/")
    else:
        raise ValueError(f"Unrecognized checkpoint tensor: {name}")
    target = re.sub(r"x_layers_(\d+)/", r"\1/", target)
    for before, after in (("self_attention/", "self/"), ("cross_attention/", "cross/"),
                          ("attention/", ""), ("query_projection/", "q/"),
                          ("key_projection/", "k/"), ("value_projection/", "v/"),
                          ("output_projection/", "o/"), ("ffn_layer1/", "up/"),
                          ("ffn_layer2/", "down/"), ("conv/", ""),
                          ("shortcut_layer/", "shortcut/")):
        target = target.replace(before, after)
    if name.endswith("/kernel"):
        target = target.removesuffix("kernel") + "weight"
    elif name.endswith("/embedding") and not target.endswith(".weight"):
        target = target.removesuffix("embedding") + "weight"
    elif name.endswith("/scale"):
        target = target.removesuffix("scale") + "weight"
    target = target.replace("/", ".")
    if target.startswith("condition.transformer."):
        target = "encoder." + target.removeprefix("condition.transformer.")
    return "generator/" + target

def convert_words(data, name, shape, reverse=False):
    if not name.endswith('/kernel') or (len(shape)==3 and '/output_projection/' in name):
        return data
    # Rearrange 32-bit words without any floating point operations.
    words = array.array('I')
    words.frombytes(data)
    result = array.array('I')
    if len(shape)==4:
        h,w,cin,cout=shape
        if reverse:
            result=array.array('I',[0])*len(words)
        for o in range(cout):
            for i in range(cin):
                pos=i*cout+o
                if reverse:
                    off=(o*cin+i)*h*w
                    result[pos::cin*cout]=words[off:off+h*w]
                else:
                    result.extend(words[pos::cin*cout])
    else:
        require(len(shape) in (2,3),name)
        cols=shape[0] if reverse else math.prod(shape[1:])
        for i in range(cols):
            result.extend(words[i::cols])
    return result.tobytes()

def parse(f):
    def read(fmt):
        return struct.unpack('<'+fmt,f.read(struct.calcsize('<'+fmt)))[0]
    def string():
        return f.read(read('Q'))
    def skip(t):
        if t==8:
            string()
        elif t==9:
            k,n=read('I'),read('Q')
            if k in (0,1):
                f.seek(n,1)
            else:
                for _ in range(n):
                    skip(k)
        else:
            read('BbHhIif?xxQqd'[t])
    require(f.read(4)==b'GGUF' and read('I')==3,'Expected GGUF v3')
    count=read('Q')
    names=[]
    extra=None
    for _ in range(read('Q')):
        key,t=string(),read('I')
        if key==b'audiocpp.tensor_names':
            require(t==9 and read('I')==8 and read('Q')==count,'Bad tensor table')
            names=[string().decode() for _ in range(count)]
        else:
            if key==b'magenta.original.unused_codebooks':
                extra=f.tell()+12
            skip(t)
    pos=f.tell()
    rows=[]
    for i in range(count):
        string()
        shape=tuple(read('Q') for _ in range(read('I')))[::-1]
        rows.append((names[i],shape,read('I'),read('Q'),f.tell()-12))
    return pos,rows,(f.tell()+31)//32*32,extra

def checkpoint(f):
    n=struct.unpack('<Q',f.read(8))[0]
    header=json.loads(f.read(n))
    metadata={logical(k):(k,v['shape'],v['data_offsets'][0]+n+8) for k,v in header.items()}
    require(len(metadata)==len(header)==510 and all(v['dtype']=='F32' for v in header.values()),'Expected 510 original F32 tensors')
    return metadata,n+8

def pack(src, template, out):
    meta,start=checkpoint(src)
    pos,rows,base,_=parse(template)
    require(len(rows)==1064 and {r[0] for r in rows[:510]}==meta.keys(),'Incompatible generator layout')
    template.seek(0)
    header=bytearray(template.read(base))
    struct.pack_into('<Q',header,16,struct.unpack_from('<Q',header,16)[0]+1)
    key=b'magenta.original.unused_codebooks'
    src.seek(meta['generator/codec.quantizer.weight'][2]+12*1024*256*4)
    tail=src.read(52*1024*256*4)
    require(len(tail)==52*1024*256*4,'Incomplete original quantizer')
    extra=struct.pack('<Q',len(key))+key+struct.pack('<IIQ',9,0,len(tail))+tail
    offset=0
    for name,shape,t,old,at in rows:
        struct.pack_into('<IQ',header,at,0,offset)
        offset=(offset+4*math.prod(shape)+31)//32*32
    out.write(header[:pos])
    out.write(extra)
    out.write(header[pos:])
    out.write(bytes(-out.tell()%32))
    for i,(name,shape,t,old,at) in enumerate(rows):
        size=math.prod(shape)*4
        if i<510:
            if i%100==0:
                print('Converting generator',i,'of 510',flush=True)
            k,dims,where=meta[name]
            src.seek(where)
            data=convert_words(src.read(size),k,dims)
        else:
            require(name.startswith('musiccoca/') and t==0,'Expected original FP32 MusicCoCa')
            template.seek(base+old)
            data=template.read(size)
        require(len(data)==size,name)
        out.write(data)
        out.write(bytes(-out.tell()%32))
    print('Wrote',out.tell(),'bytes',flush=True)

def verify_roundtrip(src, converted, template):
    meta,start=checkpoint(src)
    _,rows,base,extra=parse(converted)
    _,old,oldbase,_=parse(template)
    require(extra and len(rows)==1064 and all(r[2]==0 for r in rows),'Expected FP32 output')
    src.seek(0)
    recovered=hashlib.sha256(src.read(start))
    order=sorted(range(510),key=lambda i:meta[rows[i][0]][2])
    cursor=start
    for i in order+list(range(510,len(rows))):
        name,shape,t,offset,at=rows[i]
        converted.seek(base+offset)
        size=math.prod(shape)*4
        data=converted.read(size)
        if i<510:
            k,dims,where=meta[name]
            src.seek(where)
            if name=='generator/codec.quantizer.weight':
                converted.seek(extra)
                data+=converted.read(52*1024*256*4)
            restored=convert_words(data,k,dims,True)
            require(cursor==where and restored==src.read(math.prod(dims)*4),name)
            recovered.update(restored)
            cursor+=len(restored)
            del restored
        else:
            template.seek(oldbase+old[i][3])
            require(data==template.read(size),name)
    require(recovered.hexdigest()=='7cf961f6b16a21e51ed10832051a9a7f7147e0d869d54d16d040edb411ab1b96','Original SHA-256 mismatch')
    print('Recovered source with original SafeTensors header:',recovered.hexdigest(),flush=True)
    print('Exact source comparison passed for 510 Google tensors including all 64 codebooks and 554 FP32 MusicCoCa tensors',flush=True)

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        while block:=f.read(8<<20):
            h.update(block)
    return h.hexdigest()

def checked(path,spec):
    require(path.stat().st_size==spec['size'] and digest(path)==spec['sha256'],'Incorrect file. Move it aside and retry: '+str(path))

def main():
    require(sys.byteorder=='little' and sys.maxsize>2**32 and array.array('I').itemsize==4,'Requires x64 Python')
    root=Path(__file__).resolve().parent
    manifest=json.loads((root/'models.json').read_text())
    models=root/'models'
    models.mkdir(exist_ok=True)
    target=models/manifest['original']['name']
    if target.exists():
        checked(target,manifest['original'])
        print('Already verified',target)
        return
    stage=target.with_suffix('.gguf.'+str(os.getpid())+'.part')
    urls={'google':'https://huggingface.co/google/magenta-realtime-3/resolve/'+manifest['google']['revision']+'/checkpoints/',
          'q8':'https://huggingface.co/audio-cpp/Magenta-RealTime-3-GGUF/resolve/'+manifest['revision']+'/'}
    missing=sum(manifest[k]['size'] for k in urls if not (models/manifest[k]['name']).exists())
    require(sys.version_info>=(3,10),'Requires Python 3.10 or newer')
    print('Original precision - Google Base FP32 9.47 GB + shared Q8 package 3.59 GB for metadata and FP32 MusicCoCa. Output 10.39 GB. Existing verified files are reused.',flush=True)
    require(shutil.disk_usage(models).free>=missing+10500000000,'Free at least 24 GB for a clean import.')
    if '--yes' not in sys.argv and input('Download and convert? [y/N] ').lower()!='y':
        return
    for key in ('q8','google'):
        spec=manifest[key]
        path=models/spec['name']
        if path.exists():
            checked(path,spec)
            continue
        part=path.with_name(path.name+'.part')
        if not part.exists() or part.stat().st_size!=spec['size']:
            curl=str(Path(os.environ['SystemRoot'])/'System32/curl.exe') if os.name=='nt' else 'curl'
            print('Downloading',spec['name'],flush=True)
            subprocess.run([curl,'-fLsS','--retry','4','-C','-','-o',str(part),urls[key]+spec['name']+'?download=true'],check=True)
        checked(part,spec)
        part.replace(path)
        print('Verified',key,spec['sha256'],flush=True)
    print('Converting and verifying every FP32 tensor. This can take several minutes.',flush=True)
    with (models/manifest['google']['name']).open('rb') as src,(models/manifest['q8']['name']).open('rb') as template:
        with stage.open('xb') as out:
            pack(src,template,out)
        src.seek(0)
        template.seek(0)
        with stage.open('rb') as saved:
            verify_roundtrip(src,saved,template)
    checked(stage,manifest['original'])
    print('Verified output',manifest['original']['sha256'],flush=True)
    stage.replace(target)
    print('Original precision ready. Refresh devices.')
if __name__=='__main__':
    main()
