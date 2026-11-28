"""Temporary 120-byte executable SRAM overlay, no Flash writes or cache remapping."""
import struct
from pathlib import Path
BASE=0x2350; SIZE=120; PHYS=0x842350; SLOT=0x23c8; FLASH=0x8350
ROOT=Path(__file__).resolve().parents[1]
# r0: byte offset in bits 8..15, value in bits 0..7. Only 0..119 permitted.
# lsr r1,r0,#8; cmp r1,#119; bhi bad; ldr r2,=PHYS; add r2,r1;
# strb r0,[r2]; ldrb r0,[r2]; return; bad: mov r0,#255; lsl r0,#24; return.
WRITER=struct.pack('<12HI',0xfa01,0xa977,0xc805,0x0a04,0x040a,0x4010,0x4810,0x0770,0xa0ff,0xf600,0x0770,0x46c0,PHYS)
# Literal at slot+24, ldr at slot+6, aligned PC=slot+8 => (24-8)/4=4.
# Branch at slot+4 to slot+16: (16-8)/2=4, not 5.
WRITER=WRITER[:4]+struct.pack('<H',0xc804)+WRITER[6:]
JUMP=struct.pack('<H',0x8000|(((BASE-(SLOT+4))//2)&0x7ff))

def tail_test():
    # Branch over 114 bytes, execute final two instructions in the 120-byte slot.
    return struct.pack('<H',0x8000|((SIZE-4-4)//2))+bytes(SIZE-6)+bytes.fromhex('2a a0 70 07')

class Overlay:
    def __init__(self,loader):self.loader=loader
    def read(self):return self.loader.read_words('sram',BASE,SIZE)
    def flash_read(self):
        from u2c_customfw.protocol import app
        parts=[]
        for i in range(0,SIZE,16):
            n=min(16,SIZE-i); data=app.read(self.loader.channel,FLASH+i,n,tries=3)
            if data is None or len(data)!=n:raise RuntimeError('Flash baseline read failed')
            parts.append(bytes(data))
        return b''.join(parts)
    def write(self,data):
        if len(data)!=SIZE:raise ValueError('Invalid overlay length')
        self.loader.load(WRITER)
        for i,v in enumerate(data):
            if self.loader.call((i<<8)|v)!=v:raise RuntimeError(f'Overlay write/read-back mismatch at {i:#x}')
        if self.read()!=data:raise RuntimeError('Overlay independent verification failed')
    def run(self,data,arg=0,restore_on_error=True):
        if not 2<=len(data)<=SIZE or len(data)%2:raise ValueError('Overlay payload must be 2..120 bytes and even')
        if not 0<=arg<=0xffff:raise ValueError('Argument must be 0..0xffff')
        original=self.read(); flash=self.flash_read()
        if original!=flash:raise RuntimeError('RAM loader mirror differs from original Flash; unplug/replug first. No overlay written.')
        # Ensure the Flash-resident loader is the known v2 implementation, not another firmware.
        import hashlib
        if hashlib.sha256(flash).hexdigest()!=EXPECTED_MIRROR:raise RuntimeError('Unexpected v2 Flash hook; no overlay written')
        completed=False
        try:
            self.write(data.ljust(SIZE,b'\0'))
            self.loader.load(JUMP)
            result=self.loader.call(arg)
            completed=True
            print(f'{len(data)} bytes | overlay result: 0x{result:08X}')
        finally:
            if completed or restore_on_error:
                self.write(original)
                print('Original SRAM mirror restored and verified')
            else:
                print('Execution state uncertain: unplug/replug before further commands')
            self.loader.loaded=False
        return result

EXPECTED_MIRROR='d862836e6258ad20c9234907050c1b0372f82bd5405cfc4c71635354c91b0549'
