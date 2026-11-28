#!/usr/bin/env python3
import argparse, shlex, subprocess, sys, tempfile
from pathlib import Path
from config import ROOT, TC
REPO=ROOT
SLOT=0x8423c8; SIZE=56
VIRTUAL_SLOT=0x23c8
STATIC_PROBE=bytes.fromhex("00 a8 01 c1 78 06 70 07 01 a8 02 c1 02 0b 18 58 70 07 02 0b 18 58 70 07 0c 06 80 00 3c 06 80 00")

def compile_payload(source, linker=None, max_size=SIZE):
    source=Path(source).expanduser().resolve()
    with tempfile.TemporaryDirectory(prefix='u2c-payload-') as folder:
        p=Path(folder); obj=p/'payload.o'; elf=p/'payload.elf'; binary=p/'payload.bin'
        subprocess.run([str(TC/'tc32-elf-gcc'),'-Os','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-fno-common','-c',str(source),'-o',str(obj)],check=True)
        subprocess.run([str(TC/'tc32-elf-ld'),'--gc-sections','-T',str(linker or ROOT/'firmware/payload.ld'),str(obj),'-o',str(elf)],check=True)
        subprocess.run([str(TC/'tc32-elf-objcopy'),'-O','binary','-j','.text',str(elf),str(binary)],check=True)
        data=binary.read_bytes()
        if not 2<=len(data)<=max_size or len(data)%2: raise ValueError(f'Invalid payload size: {len(data)} (maximum {max_size})')
        return data

class Loader:
    def __init__(self, channel): self.channel=channel; self.loaded=False; self.selector=0xc5
    def rpc(self, address):
        from u2c_customfw.protocol import app
        data=app.read(self.channel,address,4,tries=1 if address >> 24 in (0xc2,0xc5) else 3)
        if data is None or len(data)!=4: raise RuntimeError(f'RPC failed: 0x{address:08x}')
        return int.from_bytes(data,'little')
    def handshake(self):
        if self.rpc(0xc4000000)!=SLOT: raise RuntimeError('SRAM loader firmware handshake failed')
    def verify_execution(self):
        self.selector=0xc5
        for expected in (42, 99):
            self.load(bytes((expected, 0xa0, 0x70, 0x07)))
            if self.call(0x1234)!=expected:
                self.loaded=False
                raise RuntimeError('Absolute SRAM execution verification failed')
        self.loaded=False
        print('Native SRAM execution verified (absolute VMA 0x23c8)')
    def load(self,data):
        if not 2<=len(data)<=SIZE or len(data)%2: raise ValueError('Payload must be 2..56 bytes and even')
        self.loaded=False; data=data.ljust(SIZE,b'\x00')
        for i in range(0,SIZE,2):
            v=int.from_bytes(data[i:i+2],'little'); got=self.rpc(0xc1000000|((i//2)<<16)|v)
            if got!=v: raise RuntimeError(f'Write echo mismatch at {i:#x}: {got:#x} != {v:#x}')
        actual=self.readback()
        if actual!=data: raise RuntimeError('SRAM read-back mismatch; execution refused')
        self.loaded=True
    def readback(self):
        values=[self.rpc(0xc3000000|(i<<16)) for i in range(SIZE//2)]
        if any(v>0xffff for v in values): raise RuntimeError('Invalid SRAM readback')
        return b''.join(v.to_bytes(2,'little') for v in values)
    def call(self,arg):
        if not self.loaded: raise RuntimeError('Load and verify a payload in this session first')
        if not 0<=arg<=0xffff: raise ValueError('Argument must be 0..0xffff')
        return self.rpc((self.selector<<24)|arg)
    def probe(self):
        raw=self.readback()
        print('Physical SRAM slot:',raw[:32].hex(' '))
        if raw[:len(STATIC_PROBE)]!=STATIC_PROBE:
            raise RuntimeError('Boot probe not present in SRAM. Unplug/replug dongle before probe; no code executed.')
        pc=self.rpc(0xc2000000);ic=self.rpc(0xc2000001);mapping=self.rpc(0xc2000002)
        print(f'Relative call PC: 0x{pc:08X} | IC[0x80060C]: 0x{ic:08X} | map[0x80063C]: 0x{mapping:08X}')
        if VIRTUAL_SLOT <= pc < VIRTUAL_SLOT+16:
            self.selector=0xc2
            print('Relative call resolves to expected instruction VMA.')
            if (ic&255)*256 < VIRTUAL_SLOT+SIZE:
                raise RuntimeError('Configured instruction-cache boundary does not cover slot; dynamic execution refused.')
        elif 0x83c8 <= pc < 0x83d8:
            if (ic&255)*256 < VIRTUAL_SLOT+SIZE:
                raise RuntimeError('Instruction-cache boundary does not cover slot; absolute execution not attempted.')
            print('Relative call resolves to Flash-offset PC; testing absolute instruction VMA.')
            abs_pc=self.rpc(0xc5000000);print(f'Absolute call PC: 0x{abs_pc:08X}')
            if not VIRTUAL_SLOT<=abs_pc<VIRTUAL_SLOT+16:raise RuntimeError('Absolute target not confirmed; execution refused.')
            self.selector=0xc5
        else:raise RuntimeError('Unexpected PC; dynamic execution refused.')
        return pc,ic,mapping
    def read_words(self,kind,offset,size):
        if kind not in ('reg','sram'): raise ValueError('Unknown memory region')
        limit=0x8000 if kind=='sram' else 0x10000
        if offset<0 or offset%4 or size<4 or size%4 or size>4096 or offset+size>limit:
            raise ValueError('Aligned offset and size required; size 4..4096 bytes within region')
        self.load(compile_payload(ROOT/'examples'/('mmio.c' if kind=='reg' else 'sram.c')))
        return b''.join(self.call(i).to_bytes(4,'little') for i in range(offset,offset+size,4))
    def inspect(self):
        self.load(compile_payload(ROOT/'examples/mmio.c'))
        for name,offset in [('chip',0x7c),('GPIO PA',0x580),('GPIO PA config',0x584),('GPIO PB',0x588),('GPIO PB config',0x58c),('system tick #1',0x740),('system tick #2',0x740)]:
            value=self.call(offset)
            print(f'{name:20s} 0x{0x800000+offset:06X}: 0x{value:08X} | {value.to_bytes(4,"little").hex(" ")}')
    def run(self,source,arg):
        code=compile_payload(source); self.load(code); value=self.call(arg)
        print(f'{len(code)} bytes | result: 0x{value:08X} | LE: {value.to_bytes(4,"little").hex(" ")}');return value

def main():
    p=argparse.ArgumentParser();p.add_argument('command',nargs=argparse.REMAINDER); args=p.parse_args()
    sys.path.insert(0,str(REPO/'third_party'))
    from u2c_customfw.ops import devices
    from u2c_customfw.transport import open_channel
    found=[d for d in devices.find() if d.mode=='dongle']
    if len(found)!=1: raise SystemExit(f'Expected one idle dongle, found {len(found)}')
    ch=open_channel(found[0].info,0x81); loader=Loader(ch)
    try:
        loader.handshake(); print('USB SRAM loader v2 connected: 0x8423C8, 56-byte executable slot'); loader.verify_execution()
        def execute(parts):
            if not parts:return True
            c,*a=parts
            if c in ('exit','quit'):return False
            if c=='test' and not a:
                loader.verify_execution()
                loader.load(bytes.fromhex('2a a0 70 07'));v=loader.call(0x1234);print(f'Raw native constant test: 0x{v:08X} (expected 0x0000002A)')
                if v!=42:raise RuntimeError('Instruction fetch still does not observe SRAM write; no C payload executed')
                if loader.run(ROOT/'examples/math.c',0x1234)!=0xc0de479e:raise RuntimeError('Native arithmetic test failed')
                if loader.run(ROOT/'examples/chip.c',0)!=0x5563fa00:raise RuntimeError('Native chip register test failed')
                print('PASS: native C execution, argument, return value, live MMIO')
            elif c=='test-wide' and not a:
                from overlay import Overlay, tail_test
                if Overlay(loader).run(tail_test(),0x1234)!=42:raise RuntimeError('120-byte overlay execution failed')
                print('PASS: native execution at the end of the 120-byte overlay')
            elif c=='run-wide' and 1<=len(a)<=2:
                from overlay import Overlay
                code=compile_payload(a[0],ROOT/'firmware/overlay.ld',120)
                Overlay(loader).run(code,int(a[1],0) if len(a)==2 else 0)
            elif c=='test-large' and not a:
                from large import Large, tail_test
                if Large(loader).run(tail_test(),0x1234)!=42:raise RuntimeError('4 KiB native execution test failed')
                print('PASS: native execution at end of 4 KiB overlay')
            elif c=='run-large' and 1<=len(a)<=2:
                from large import Large
                code=compile_payload(a[0],ROOT/'firmware/large.ld',4096)
                result=Large(loader).run(code,int(a[1],0) if len(a)==2 else 0)
                print(f'{len(code)} bytes | native result: 0x{result:08X}')
            elif c=='inspect' and not a:loader.inspect()
            elif c in ('reg','sram') and 1<=len(a)<=2:
                off=int(a[0],0);size=int(a[1],0) if len(a)==2 else 16
                base=0x800000 if c=='reg' else 0x840000
                if off>=base:off-=base
                data=loader.read_words(c,off,size)
                for i in range(0,len(data),16): print(f'{base+off+i:08X}  {data[i:i+16].hex(" ")}')
            elif c=='save-sram' and len(a)==3:
                off=int(a[0],0);size=int(a[1],0)
                if off>=0x840000:off-=0x840000
                data=loader.read_words('sram',off,size)
                with Path(a[2]).expanduser().open('xb') as f:f.write(data)
                print(f'Saved {len(data)} bytes')
            elif c=='run' and 1<=len(a)<=2:loader.run(a[0],int(a[1],0) if len(a)==2 else 0)
            elif c=='load' and len(a)==1:
                data=compile_payload(a[0]);loader.load(data);print(f'{len(data)} bytes loaded and verified')
            elif c=='call' and len(a)==1:print(f'0x{loader.call(int(a[0],0)):08X}')
            elif c=='dump' and not a:print(loader.readback().hex(' '))
            elif c in ('help','?'):print('test | test-wide | run-wide FILE.c [ARG] | test-large | run-large FILE.c [ARG] | inspect | reg OFFSET [SIZE] | sram OFFSET [SIZE] | save-sram OFFSET SIZE FILE | run FILE.c [ARG] | load FILE.c | call ARG | dump | exit')
            else:raise ValueError('Type help for syntax')
            return True
        if args.command:execute(args.command);return
        while True:
            try:
                if not execute(shlex.split(input('ram> '))):break
            except (EOFError,KeyboardInterrupt):print();break
            except (ValueError,RuntimeError,OSError,subprocess.CalledProcessError) as e:print(f'ERROR: {e}',file=sys.stderr)
    finally:ch.close()
if __name__=='__main__':main()
