"""Temporary 4 KiB native overlay, using the hardware-verified 120-byte trampoline.
No Flash or cache writes. Only use short, self-contained, ABI-compliant functions.
"""
import struct
from overlay import Overlay

VMA, SIZE, STAGE = 0x1000, 0x1000, 0x4000
RAM = 0x840000
TRAMP = 0x2350
BLANK = b'\xff' * SIZE
SP_PROBE = bytes.fromhex('68067007')  # tmov r0,sp; tjex lr

def stub():
    code = bytearray(); labels = {}; refs = []
    def pc(): return TRAMP + len(code)
    def w(v): code.extend(struct.pack('<H', v))
    def mark(s): labels[s] = pc()
    def literal(r, name): refs.append((pc(),'literal',name,r)); w(0)
    def bl(name): refs.append((pc(),'bl',name,0)); w(0); w(0)
    def bne(name): refs.append((pc(),'bne',name,0)); w(0)
    w(0x65f0); w(0x0604)  # push r4-r7,lr; r4=arg
    literal(5,'irq'); w(0x482e)  # r6=old IRQ enable
    w(0xa1fe); w(0x0031); w(0x4029)  # preserve other bits; clear bit0; store
    bl('swap'); w(0x0620); bl(VMA); w(0x0604)
    bl('swap'); w(0x402e); w(0x0620); w(0x6df0)
    mark('swap'); literal(0,'target'); literal(1,'stage'); literal(2,'end')
    mark('loop'); w(0x5803); w(0x580f); w(0x5007); w(0x500b)
    w(0xb004); w(0xb104); w(0x0290); bne('loop'); w(0x0770)
    while pc()%4: w(0x06c0)
    for name,value in [('irq',0x800643),('target',RAM+VMA),('stage',RAM+STAGE),('end',RAM+VMA+SIZE)]:
        mark(name); code.extend(struct.pack('<I',value))
    for a,k,name,r in refs:
        dst = name if isinstance(name,int) else labels[name]
        if k=='literal':
            d=dst-((a+4)&~3); assert d%4==0 and 0<=d<=1020
            struct.pack_into('<H',code,a-TRAMP,0x0800|(r<<8)|(d//4))
        elif k=='bl':
            d=dst-a-4; assert d%2==0 and -(1<<22)<=d<(1<<22)
            v=(d//2)&0x3fffff; struct.pack_into('<HH',code,a-TRAMP,0x9000|(v>>11),0x9800|(v&2047))
        else:
            d=dst-a-4; assert d%2==0 and -256<=d<=254
            struct.pack_into('<H',code,a-TRAMP,0xc100|((d//2)&255))
    assert len(code)<=120
    return bytes(code)

STUB=stub()

def writer(page):
    if not 0<=page<16: raise ValueError('invalid stage page')
    # r0 packs (byte index << 8) | byte; max index 255 by 16-bit RPC argument.
    # tshftr r1,r0,#8; tloadr r2,=page; tadd r2,r1; store/read byte; return.
    return struct.pack('<6HI',0xfa01,0x0a02,0x040a,0x4010,0x4810,0x0770,RAM+STAGE+page*256)

def tail_test():
    # Jump over the entire slot to the final instructions (no BL, LR preserved).
    return struct.pack('<HHI',0x0b00,0x0718,VMA+SIZE-4)+b'\xff'*(SIZE-12)+bytes.fromhex('2aa07007')

class Large:
    def __init__(self, loader): self.loader=loader
    def read(self, offset): return self.loader.read_words('sram',offset,SIZE)
    def sp(self): self.loader.load(SP_PROBE); return self.loader.call(0)
    def patch(self, before, after):
        if len(before)!=SIZE or len(after)!=SIZE: raise ValueError('invalid stage block')
        n=0
        for p in range(16):
            changes=[(i,after[p*256+i]) for i in range(256) if before[p*256+i]!=after[p*256+i]]
            if not changes: continue
            self.loader.load(writer(p))
            for i,v in changes:
                if self.loader.call((i<<8)|v)!=v: raise RuntimeError(f'Stage write failed at {p*256+i:#x}')
                n+=1
        return n
    def preflight(self):
        sp=self.sp()
        if not RAM+STAGE+SIZE+0x800 <= sp <= RAM+0x8000: raise RuntimeError(f'Stack too close to staging area: {sp:#010x}; no staging written')
        ic=int.from_bytes(self.loader.read_words('reg',0x60c,4),'little')
        if (ic&255)!=0x24: raise RuntimeError(f'Unexpected executable RAM configuration: {ic:#010x}')
        dma=self.loader.read_words('reg',0xc00,0x24)
        for bit,index in ((0,0),(1,1),(2,2),(3,3),(4,4),(5,5),(7,6)):
            if not dma[0x20]&(1<<bit): continue
            ptr=int.from_bytes(dma[4*index:4*index+2],'little')&0x7fff
            length=max(16,dma[4*index+2]*16)*(2 if dma[4*index+3]&2 else 1)
            if any(ptr<end and ptr+length>start for start,end in ((VMA,VMA+SIZE),(STAGE,STAGE+SIZE),(TRAMP,0x2400))):
                raise RuntimeError(f'Active DMA channel {bit} overlaps overlay/stage: {ptr:#x}+{length:#x}; no staging written')
        stage=self.read(STAGE)
        if stage!=BLANK: raise RuntimeError('Stage 0x844000..0x844fff is not all FF; no staging written. Do not force.')
        print(f'Preflight: SP={sp:#010x}; 4096-byte stage is all FF; no cache remapping')
        return stage
    def run(self, data, arg=0):
        if not 2<=len(data)<=SIZE or len(data)%2 or not 0<=arg<=0xffff: raise ValueError('Payload 2..4096 even bytes; argument 0..65535')
        original=self.preflight(); target=self.read(VMA); staged=data.ljust(SIZE,b'\xff')
        swapped=False
        try:
            count=self.patch(original,staged)
            if self.read(STAGE)!=staged: raise RuntimeError('Stage verification failed; execution refused')
            print(f'{len(data)} bytes staged and independently verified ({count} byte writes)')
            # Overlay.run restores the 120-byte trampoline after the swap routine returns.
            result=Overlay(self.loader).run(STUB,arg,restore_on_error=False)
            swapped=True
            if self.read(VMA)!=target: raise RuntimeError('Executable RAM restore verification failed; unplug/replug dongle')
            if self.read(STAGE)!=staged: raise RuntimeError('Stage changed unexpectedly; unplug/replug dongle')
            print('Original 4 KiB executable RAM restored and verified')
            return result
        finally:
            # If a native call has hung or execution state is uncertain, do not issue more writes.
            # Only clean up on a confirmed intact target and reachable transport.
            if swapped and self.read(VMA)==target:
                current=self.read(STAGE)
                if current==staged:
                    self.patch(current,original)
                    if self.read(STAGE)!=original: raise RuntimeError('Stage cleanup failed; unplug/replug dongle')
                    print('Staging RAM restored and verified')
            self.loader.loaded=False
