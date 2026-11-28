import struct
from large import STUB,SP_PROBE,writer,tail_test,VMA,SIZE,STAGE,RAM,TRAMP,BLANK,Large

def execute(code,pc,mem,arg=0,irq=3):
    regs=[0]*16;regs[0]=arg;regs[13]=0x847e00;regs[14]=0x7000;regs[15]=pc;regs[4:8]=[0x4444,0x5555,0x6666,0x7777];stack={};z=False
    mem[pc:pc+len(code)]=code
    writes=[]
    def addr(v):
        if RAM<=v<RAM+len(mem):return v-RAM
        if 0<=v<len(mem):return v
        raise AssertionError(hex(v))
    def read(a,n):return int.from_bytes(mem[addr(a):addr(a)+n],'little')
    def write(a,v,n):mem[addr(a):addr(a)+n]=(v&((1<<(8*n))-1)).to_bytes(n,'little')
    def sx(x,n):return (x^(1<<(n-1)))-(1<<(n-1))
    for _ in range(40000):
        p=regs[15]
        if p==0x7000:return regs[0],regs,irq,writes
        w=read(p,2);regs[15]+=2;d=w&7;s=(w>>3)&7
        if 0x6400<=w<0x6600:
            ids=[i for i in range(8) if w&(1<<i)]+([14] if w&0x100 else [])
            regs[13]-=4*len(ids)
            for i,k in enumerate(ids):stack[regs[13]+4*i]=regs[k]
        elif 0x6c00<=w<0x6e00:
            for k in [i for i in range(8) if w&(1<<i)]+([15] if w&0x100 else []):regs[k]=stack[regs[13]];regs[13]+=4
        elif 0x0800<=w<0x1000:regs[(w>>8)&7]=read(((p+4)&~3)+4*(w&255),4)
        elif 0x9000<=w<0x9800:regs[14]=p+4;regs[15]=p+4+sx(((w&2047)<<11)|(read(p+2,2)&2047),22)*2
        elif 0xc100<=w<0xc200:
            if not z:regs[15]=p+4+sx(w&255,8)*2
        elif 0x0280<=w<0x02c0:z=regs[d]==regs[s]
        elif 0x0000<=w<0x0040:regs[d]&=regs[s]
        elif 0x0600<=w<0x0700:regs[d+8*((w>>7)&1)]=regs[s+8*((w>>6)&1)]
        elif 0x0700<=w<0x0780:regs[15]=regs[(w>>3)&15]
        elif 0x0400<=w<0x0500:regs[d]+=regs[s]
        elif 0xa000<=w<0xa800:regs[(w>>8)&7]=w&255
        elif 0xb000<=w<0xb800:regs[(w>>8)&7]+=w&255
        elif 0xf800<=w<0x10000:regs[d]=regs[s]>>((w>>6)&31)
        elif 0x4800<=w<0x5000:
            a=regs[s]+((w>>6)&31);regs[d]=irq if a==0x800643 else read(a,1)
        elif 0x4000<=w<0x4800:
            a=regs[s]+((w>>6)&31)
            if a==0x800643:irq=regs[d]&255;writes.append(irq)
            else:write(a,regs[d],1)
        elif 0x5800<=w<0x6000:regs[d]=read(regs[s]+4*((w>>6)&31),4)
        elif 0x5000<=w<0x5800:write(regs[s]+4*((w>>6)&31),regs[d],4)
        else:raise AssertionError((hex(p),hex(w)))
    raise AssertionError('timeout')

mem=bytearray(0x8000);original=bytes(i%251 for i in range(SIZE));mem[VMA:VMA+SIZE]=original;mem[STAGE:STAGE+SIZE]=tail_test()
result,r,irq,writes=execute(STUB,TRAMP,mem,0x1234)
assert result==42 and r[4:8]==[0x4444,0x5555,0x6666,0x7777] and r[13]==0x847e00 and irq==3 and writes==[2,3]
assert mem[VMA:VMA+SIZE]==original and mem[STAGE:STAGE+SIZE]==tail_test()
for page in (0,1,15):
    result,*_=execute(writer(page),0x23c8,mem,0xff75)
    assert result==0x75 and mem[STAGE+page*256+255]==0x75
result,*_=execute(SP_PROBE,0x23c8,mem);assert result==0x847e00
print('PASS: TC32 4 KiB swap, final-instruction execution, IRQ bit preservation, register ABI, stage page write, SP read, restoration')
import large
class Mock:
    def __init__(self): self.mem=bytearray(BLANK*8);self.mem[VMA:VMA+SIZE]=original;self.loaded=False;self.writes=0;self.code=None
    def load(self,c):self.code=c;self.loaded=True
    def call(self,arg):
        if self.code==SP_PROBE:return 0x847e00
        p=(int.from_bytes(self.code[-4:],'little')-RAM-STAGE)//256
        assert self.code==writer(p);self.mem[STAGE+p*256+(arg>>8)]=arg&255;self.writes+=1;return arg&255
    def read_words(self,kind,offset,size):
        if kind=='sram':return bytes(self.mem[offset:offset+size])
        if offset==0x60c:return bytes.fromhex('24 25 3f 19')
        if offset==0xc00:return bytes(size)
        raise AssertionError(offset)
class MockOverlay:
    def __init__(self,loader):self.loader=loader
    def run(self,code,arg,restore_on_error):
        assert not restore_on_error
        result,*_=execute(code,TRAMP,self.loader.mem,arg);return result
large.Overlay=MockOverlay
m=Mock();assert Large(m).run(tail_test(),0x1234)==42;assert m.mem[STAGE:STAGE+SIZE]==BLANK and m.mem[VMA:VMA+SIZE]==original
m=Mock();m.mem[STAGE]=0
try:Large(m).run(tail_test())
except RuntimeError:assert m.writes==0
else:raise AssertionError('occupied staging region accepted')
print('PASS: host staging, readback, cleanup, and occupied-stage guard')
