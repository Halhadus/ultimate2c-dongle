#!/usr/bin/env python3
from pathlib import Path
import os, struct, zlib
from ramloader import Loader, SLOT, SIZE
f=Path(os.environ.get('U2C_TEST_IMAGE', Path(__file__).resolve().parents[1]/'build/loader.bin')).read_bytes(); mem=bytearray(f[0x6000:0x8400]); slot=0x23c8
assert len(f)==0x20000 and int.from_bytes(f[0xff40:0xff44],'little')==(~zlib.crc32(f[0x6000:0xff40]))&0xffffffff

def sx(v,n):return (v^(1<<(n-1)))-(1<<(n-1))
def vm(addr,length=4,origin=0):
 r=[0]*16;r[0]=addr;r[1]=0x843200;r[2]=length;r[4]=0x12345678;r[13]=0x847f00;r[14]=0x4444;r[15]=0x2350+origin
 # stock wrapper has pushed return address already
 stack={0x847f00:0x4444};out={};z=hi=False
 def fetch(a,n):return f[a:a+n] if a>=0x6000 else mem[a:a+n]
 def h(a):return int.from_bytes(fetch(a,2),'little')
 for _ in range(100):
  p=r[15]
  if p==0x4444:return 'special',out[0x843200],r
  if p==0x6d9a+origin:return 'normal',None,r
  w=h(p);r[15]+=2
  if 0x6400<=w<0x6600:
   regs=[i for i in range(8) if w&(1<<i)]+([14] if w&256 else []);r[13]-=4*len(regs)
   for i,k in enumerate(regs):stack[r[13]+4*i]=r[k]
  elif 0x6c00<=w<0x6e00:
   for k in [i for i in range(8) if w&(1<<i)]+([15] if w&256 else []):r[k]=stack[r[13]];r[13]+=4
  elif 0xa800<=w<0xb000:
   x,y=r[(w>>8)&7],w&255;z=x==y;hi=x>y
  elif 0xc000<=w<0xce00:
   c=(w>>8)&15;take={0:z,1:not z,8:hi}[c]
   if take:r[15]=p+4+sx(w&255,8)*2
  elif 0x9000<=w<0x9800:
   r[14]=p+4;r[15]=p+4+sx(((w&2047)<<11)|(h(p+2)&2047),22)*2
  elif 0x8000<=w<0x8800:r[15]=p+4+sx(w&2047,11)*2
  elif 0xf000<=w<0x10000:
   v=r[(w>>3)&7];n=(w>>6)&31;r[w&7]=(v>>n) if w&0x800 else (v<<n)&0xffffffff
  elif 0x0800<=w<0x1000:
   a=((p+4)&~3)+4*(w&255);r[(w>>8)&7]=int.from_bytes(fetch(a,4),'little')
  elif 0xe800<=w<0xea00:r[w&7]=(r[(w>>3)&7]+r[(w>>6)&7])&0xffffffff
  elif 0x2000<=w<0x3000:
   a=r[(w>>3)&7]+2*((w>>6)&31)-0x840000;assert slot<=a<slot+SIZE and a%2==0
   if w&0x800:r[w&7]=int.from_bytes(mem[a:a+2],'little')
   else:mem[a:a+2]=(r[w&7]&65535).to_bytes(2,'little')
  elif 0x0600<=w<0x0700:
   d=(w&7)+8*((w>>7)&1);src=((w>>3)&7)+8*((w>>6)&1);r[d]=p+4 if src==15 else r[src]
  elif 0x0700<=w<0x0780:r[15]=r[(w>>3)&15]
  elif 0x5800<=w<0x6000:
   a=r[(w>>3)&7]+4*((w>>6)&31);r[w&7]={0x80060c:0x00002524,0x80063c:0x00006000}[a]
  elif 0x5000<=w<0x5800:out[r[(w>>3)&7]+4*((w>>6)&31)]=r[w&7]
  elif 0xa000<=w<0xa800:r[(w>>8)&7]=w&255
  elif 0xec00<=w<0xee00:r[w&7]=r[(w>>3)&7]+((w>>6)&7)
  elif w==0x0770:r[15]=r[14]
  else:raise AssertionError((hex(p),hex(w)))
 raise AssertionError('VM timeout')

class Mock(Loader):
 def __init__(self,origin=0):self.loaded=False;self.origin=origin;self.selector=0xc2
 def rpc(self,address):
  status,val,r=vm(address,origin=self.origin);assert status=='special' and r[4]==0x12345678 and r[13]==0x847f04 and r[0]==1
  return val
# Native probe, writable SRAM and code fetch tested separately for zero-based and flash-offset PC.
for origin in (0,0x6000):
 mem[:]=f[0x6000:0x8400]
 m=Mock(origin);m.handshake();m.probe();assert m.selector==(0xc2 if origin==0 else 0xc5)
 m.load(bytes.fromhex('2aa07007'));assert m.call(0x1234)==42
 assert m.readback()==bytes.fromhex('2aa07007')+bytes(SIZE-4)
 assert m.rpc(0xc11c1234)==0xff000000 and m.rpc(0xc31c0000)==0xff000000
 if origin:assert m.rpc(0xc2000000)==0x83d0 # original Flash probe remains; absolute fetch sees SRAM
 for a,n in [(0,4),(0x6000,16),(0x1fff0,4),(0xc1000000,8)]:
  status,_,r=vm(a,n,origin);assert status=='normal' and r[0]==a and r[1]==n and r[2]==n and r[3]==0x843200 and r[4]==0x12345678
print('PASS: separate Flash/SRAM instruction maps, PC probe, absolute branch, readback, raw native constant, bounds, original path')
