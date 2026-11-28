#!/usr/bin/env python3
"""Build multiple B87 C translation units and execute on the existing 4 KiB loader."""
import argparse, hashlib, struct, subprocess, sys, tempfile
from pathlib import Path
from ramloader import Loader, REPO, TC
from large import Large
ROOT = Path(__file__).resolve().parents[1]
from config import SDK
DRIVERS = {p.stem: p.name for p in (SDK/'chip/B87/drivers').glob('*.c')}

def check_elf(path):
    raw = path.read_bytes()
    if raw[:6] != b'\x7fELF\x01\x01': raise ValueError('Expected 32-bit little-endian ELF')
    e = struct.unpack_from('<16sHHIIIIIHHHHHH', raw)
    if (e[4] & ~1) != 0x1000: raise ValueError(f'Unexpected ELF entry {e[4]:#x}')
    shoff, entsize, count, namesidx = e[6], e[11], e[12], e[13]
    sections = [struct.unpack_from('<10I', raw, shoff+i*entsize) for i in range(count)]
    names = sections[namesidx]; strings = raw[names[4]:names[4]+names[5]]
    result = {}
    for s in sections:
        name = strings[s[0]:].split(b'\0',1)[0].decode('ascii')
        if not s[2]&2 or not s[5]: continue
        if name not in ('.text','.rodata'): raise ValueError(f'Unexpected allocated section: {name} ({s[5]} bytes)')
        result[name] = (s[3], s[5])
    text_addr, text_size = result['.text']
    if text_addr != 0x1000 or text_size > 4096: raise ValueError('Invalid text mapping')
    if '.rodata' in result:
        addr, size = result['.rodata']
        if addr != 0x841000+text_size or text_size+size > 4096: raise ValueError('Invalid rodata mapping')
    return result

def compile_sdk(source, drivers, output=None, extra_sources=(), rf_library=False):
    base = SDK/'chip/B87/drivers'; common = SDK/'common'
    paths = [Path(source).expanduser().resolve()] + [base/DRIVERS[k] for k in dict.fromkeys(drivers)] + [Path(p).expanduser().resolve() for p in extra_sources]
    for p in paths:
        if not p.is_file(): raise FileNotFoundError(p)
    flags = ['-Os','-std=gnu99','-fpack-struct','-fshort-enums','-fshort-wchar','-fms-extensions','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-fno-common','-DMCU_CORE_B87=1','-I'+str(base),'-I'+str(common)]
    with tempfile.TemporaryDirectory(prefix='u2c-b87-') as tmp:
        work = Path(tmp); objs = []
        for i, path in enumerate(paths):
            obj = work/f'{i}.o'; subprocess.run([str(TC/'tc32-elf-gcc'),*flags,'-c',str(path),'-o',str(obj)],check=True); objs.append(str(obj))
        elf = work/'payload.elf'; binary = work/'payload.bin'
        subprocess.run([str(TC/'tc32-elf-ld'),'--gc-sections','-T',str(ROOT/'firmware/sdk_payload.ld'),*objs,*([str(base/'lib/libdriver.a')] if rf_library else []),'-o',str(elf)],check=True)
        sections = check_elf(elf)
        subprocess.run([str(TC/'tc32-elf-objcopy'),'-O','binary','-j','.text','-j','.rodata',str(elf),str(binary)],check=True)
        data = binary.read_bytes()
        if len(data) != sum(n for _, n in sections.values()) or not 2<=len(data)<=4096 or len(data)%2: raise ValueError('Unexpected linked payload length')
        if output:
            output.mkdir(parents=True,exist_ok=True)
            for p in (elf,binary): (output/p.name).write_bytes(p.read_bytes())
            with (output/'payload.lst').open('w') as f: subprocess.run([str(TC/'tc32-elf-objdump'),'-h','-d','-r',str(elf)],stdout=f,check=True)
        print(f'Built {len(data)} bytes; SHA256 {hashlib.sha256(data).hexdigest()}')
        for name,(addr,size) in sections.items(): print(f'{name}: VMA {addr:#010x}, {size} bytes')
        return data

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('source',type=Path,nargs='?',default=ROOT/'examples/sdk_probe.c'); p.add_argument('--driver',action='append',choices=sorted(DRIVERS)); p.add_argument('--extra-source',action='append',type=Path,default=[]); p.add_argument('--rf-library',action='store_true'); p.add_argument('--arg',type=lambda s:int(s,0),default=0); p.add_argument('--build-only',action='store_true'); p.add_argument('--output',type=Path,default=ROOT/'build/sdk'); args=p.parse_args()
    default_probe=args.source.resolve()==(ROOT/'examples/sdk_probe.c').resolve()
    if not 0<=args.arg<=65535:p.error('arg must be 0..65535')
    drivers=args.driver if args.driver is not None else ['analog','timer','flash'] if default_probe else []
    data=compile_sdk(args.source,drivers,args.output,args.extra_source,args.rf_library)
    if args.build_only:return
    sys.path.insert(0,str(REPO/'third_party'))
    from u2c_customfw.ops import devices
    from u2c_customfw.transport import open_channel
    found=[d for d in devices.find() if d.mode=='dongle']
    if len(found)!=1:raise SystemExit(f'Expected one idle dongle, found {len(found)}')
    ch=open_channel(found[0].info,0x81); loader=Loader(ch)
    try:
        loader.handshake();loader.verify_execution()
        result=Large(loader).run(data,args.arg)
        print(f'Native SDK result: 0x{result:08X}')
        if default_probe:
            if result==0xE0010001:raise RuntimeError('SDK system timer test failed')
            print(f'Analog[0x01]: 0x{result>>24:02X}; JEDEC MID: 0x{result&0xffffff:06X}')
            if result&0xffffff!=0x1160c8:raise RuntimeError('SDK flash_read_mid did not match measured JEDEC')
            print('PASS: separately compiled SDK analog_read, sleep_us and flash_read_mid returned')
    finally:ch.close()
if __name__=='__main__':main()
