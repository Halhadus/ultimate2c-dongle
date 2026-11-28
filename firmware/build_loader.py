#!/usr/bin/env python3
import argparse, hashlib, json, struct, zlib
from pathlib import Path
BASE, SLOT, END = 0x8350, 0x83c8, 0x8400
PHYSICAL = 0x8423c8
parser = argparse.ArgumentParser(description='Build SRAM loader v2 from a local receiver 1.03 full backup')
parser.add_argument('backup', type=Path)
parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1]/'build/loader.bin')
args = parser.parse_args()
original = args.backup.expanduser().read_bytes()
SUPPORTED = {'15caaa7c705629c768dc7c22417abf047cb06b499376c5c8b8fe14c0f606028c', '816f85bdde0947fa97767c34dce7794dad02bbe2d597e595ec7d856ad391ef0e', 'd2c7b8ad907fe5bf9578d80d5a0d320c9d7be33bbd6c01a6e70e613db40c8134'}
if len(original) != 0x20000 or hashlib.sha256(original[0x6000:0x10000]).hexdigest() not in SUPPORTED:
    raise ValueError('Expected a full backup with stock 1.03, Xbox/media 1.03 or SRAM loader v2 application')
code=bytearray(); labels={}; fix=[]
def pc():return BASE+len(code)
def w(v):code.extend(struct.pack('<H',v))
def mark(s):labels[s]=pc()
def cmp(r,n):w(0xa800|(r<<8)|n)
def mov(d,s):w(0x0600|(s<<3)|d)
def shift(d,s,n,right=False):w((0xf800 if right else 0xf000)|(n<<6)|(s<<3)|d)
def branch(name,cond=None):fix.append((pc(),'b',name,cond));w(0)
def call_label(name):fix.append((pc(),'bl',name,None));w(0);w(0)
def lit(r,name):fix.append((pc(),'ldr',name,r));w(0)
def call(dst):
 d=dst-(pc()+4);assert d%2==0 and -(1<<22)<=d<(1<<22);x=(d//2)&0x3fffff;w(0x9000|(x>>11));w(0x9800|(x&2047))
# r0=request, r1=output buffer, r2=length. Original wrapper saved LR.
w(0x6410);cmp(2,4);branch('normal',1)
shift(3,0,24,True);cmp(3,0xc1);branch('transfer',0);cmp(3,0xc3);branch('transfer',0);cmp(3,0xc2);branch('execute',0);cmp(3,0xc4);branch('hello',0);cmp(3,0xc5);branch('execute',0)
mark('normal');w(0x6c10);w(0xec0b);w(0xec11);call(0xcd9a)
mark('transfer');shift(2,0,16,True);shift(2,2,24);shift(2,2,24,True);cmp(2,(END-SLOT)//2-1);branch('bad',8);shift(2,2,1);lit(4,'slotptr');w(0xe912) # tadds r2,r2,r4
cmp(3,0xc3);branch('readback',0);w(0x2010) # tstorerh r0,[r2,#0]
mark('readback');w(0x2810);branch('reply') # tloadrh r0,[r2,#0]
mark('execute');mov(4,1);shift(0,0,16);shift(0,0,16,True);cmp(3,0xc5);branch('absolute',0);call(SLOT);branch('called');mark('absolute');call_label('absolute_stub');mark('called');mov(1,4);branch('reply')
mark('hello');lit(0,'slotptr');branch('reply')
mark('bad');w(0xa0ff);shift(0,0,24)
mark('reply');w(0x5008);w(0xa001);w(0x6c10);w(0x6d00)
mark('absolute_stub');lit(3,'execptr');w(0x0718)
if pc()%4:w(0x46c0)
mark('slotptr');code.extend(struct.pack('<I',PHYSICAL));mark('execptr');code.extend(struct.pack('<I',SLOT-0x6000))
assert pc()<=SLOT,(hex(pc()),hex(SLOT))
for a,k,name,v in fix:
 if k=='bl':
  d=labels[name]-(a+4);assert d%2==0 and -(1<<22)<=d<(1<<22);x=(d//2)&0x3fffff;struct.pack_into('<HH',code,a-BASE,0x9000|(x>>11),0x9800|(x&2047));continue
 if k=='ldr':
  d=labels[name]-((a+4)&~3);assert d%4==0 and 0<=d<=1020;ins=0x0800|(v<<8)|(d//4)
 else:
  d=labels[name]-(a+4);assert d%2==0
  if v is None:assert -2048<=d<=2046;ins=0x8000|((d//2)&2047)
  else:assert -256<=d<=254;ins=0xc000|(v<<8)|((d//2)&255)
 struct.pack_into('<H',code,a-BASE,ins)
fw=bytearray(original);fw[BASE:END]=bytes(END-BASE);fw[BASE:BASE+len(code)]=code
# Static diagnostic payload, with only read operations. arg 0 => PC; 1 => IC config; 2 => boot mapping.
# cmp r0,#0; bne +2; mov r0,pc; tjex lr; cmp r0,#1; bne +4;
# ldr r3,=0x80060c; ldr r0,[r3]; tjex lr; ldr r3,=0x80063c; ldr r0,[r3]; tjex lr.
probe=struct.pack('<12H2I',0xa800,0xc101,0x0678,0x0770,0xa801,0xc102,0x0b02,0x5818,0x0770,0x0b02,0x5818,0x0770,0x80060c,0x80063c)
assert len(probe)<=END-SLOT
fw[SLOT:SLOT+len(probe)]=probe
def bl(a,b):
 x=((b-a-4)//2)&0x3fffff;return struct.pack('<HH',0x9000|(x>>11),0x9800|(x&2047))
fw[0xcd96:0xcd9a]=bl(0xcd96,BASE);fw[0x74c8:0x74cc]=bl(0x74c8,0x7288)
struct.pack_into('<I',fw,0xff40,(~zlib.crc32(fw[0x6000:0xff40]))&0xffffffff)
assert fw[:0x6000]==original[:0x6000] and fw[0x10000:]==original[0x10000:]
assert all(a in range(BASE,END) or a in range(0xcd96,0xcd9a) or a in range(0x74c8,0x74cc) or a in range(0xff40,0xff44) for a,(x,y) in enumerate(zip(original,fw)) if x!=y)
expected = 'd2c7b8ad907fe5bf9578d80d5a0d320c9d7be33bbd6c01a6e70e613db40c8134'
if hashlib.sha256(fw[0x6000:0x10000]).hexdigest() != expected: raise ValueError('Generated application differs from the hardware-tested loader')
out=args.output.expanduser();out.parent.mkdir(parents=True,exist_ok=True)
if out.exists() or out.with_name(out.name+'.json').exists(): raise FileExistsError('Output or metadata already exists')
out.write_bytes(fw)
out.with_name(out.name+'.json').write_text(json.dumps({'target':'dongle','size':len(fw),'sha256':hashlib.sha256(fw).hexdigest()},indent=2)+'\n')
print('loader',len(code),'bytes; executable slot',END-SLOT,'bytes; labels',labels)
print('app sha256',hashlib.sha256(fw[0x6000:0x10000]).hexdigest())
