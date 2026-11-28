#!/usr/bin/env python3
"""Build a volatile B87 CDC application and optionally hand USB ownership to it."""
import argparse, hashlib, shutil, struct, subprocess, sys, tempfile, time
from pathlib import Path
from ramloader import Loader, REPO, TC
from large import Large, STUB, VMA, SIZE, STAGE
from overlay import Overlay, JUMP, EXPECTED_MIRROR
from sdk_run import SDK
ROOT = Path(__file__).resolve().parents[1]

def image_from_elf(path):
    raw = path.read_bytes()
    if raw[:6] != b'\x7fELF\x01\x01': raise ValueError('Expected ELF32 little endian')
    e = struct.unpack_from('<16sHHIIIIIHHHHHH',raw)
    if (e[4] & ~1) != VMA: raise ValueError(f'Unexpected entry: {e[4]:#x}')
    sh = [struct.unpack_from('<10I',raw,e[6]+i*e[11]) for i in range(e[12])]
    names=sh[e[13]]; strings=raw[names[4]:names[4]+names[5]]
    image=bytearray(SIZE); occupied=set(); extent=0
    for s in sh:
        if not s[2]&2 or not s[5]: continue
        name=strings[s[0]:].split(b'\0',1)[0].decode('ascii')
        if name not in ('.text','.rodata','.data','.bss'): raise ValueError(f'Unexpected allocated section: {name}')
        off=s[3]-VMA-(0 if name=='.text' else 0x840000)
        if off<0 or off+s[5]>SIZE or (name=='.text' and off!=0): raise ValueError(f'Section outside overlay: {name}')
        addresses=set(range(off,off+s[5]));
        if addresses & occupied: raise ValueError(f'Overlapping section: {name}')
        occupied |= addresses; extent=max(extent,off+s[5]);
        if s[1]!=8:
            content=raw[s[4]:s[4]+s[5]]
            if len(content)!=s[5]: raise ValueError('Truncated section')
            image[off:off+s[5]]=content
        elif name!='.bss': raise ValueError('Unexpected NOBITS section')
        print(f'{name:8s} VMA={s[3]:#010x} size={s[5]:4d} offset={off:#05x}')
    if not extent or 0 not in occupied: raise ValueError('Missing entry code')
    return bytes(image[:(extent+1)&~1])

def build(output, source=None):
    base=SDK/'chip/B87/drivers'; demo=SDK/'demo/vendor/USB_Demo'
    with tempfile.TemporaryDirectory(prefix='u2c-cdc-') as tmp:
        work=Path(tmp); local=work/'USB_Demo'; shutil.copytree(demo,local)
        # Minimal demo config: no EVK pin/clock initialization, no modifications to user's SDK.
        (local/'app_config.h').write_text('#pragma once\n#include "driver.h"\n#define USB_CDC_ENABLE 1\n')
        sources=[Path(source).expanduser().resolve() if source else ROOT/'firmware/cdc_ram.c',local/'application/usbstd/usb.c',local/'application/usbstd/usbdesc.c',local/'application/usb_app/usbcdc.c',base/'usbhw.c',base/'analog.c',base/'timer.c',SDK/'common/string.c']
        flags=['-Os','-std=gnu99','-fpack-struct','-fshort-enums','-fshort-wchar','-fms-extensions','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-fcommon','-DMCU_CORE_B87=1','-I'+str(base),'-I'+str(SDK/'common'),'-I'+str(local)]
        objs=[]
        for i,source in enumerate(sources):
            obj=work/f'{i}.o'; subprocess.run([str(TC/'tc32-elf-gcc'),*flags,'-c',str(source),'-o',str(obj)],check=True); objs.append(str(obj))
        elf=work/'cdc.elf'
        subprocess.run([str(TC/'tc32-elf-ld'),'--gc-sections','-T',str(ROOT/'firmware/cdc_ram.ld'),*objs,'-o',str(elf)],check=True)
        data=image_from_elf(elf)
        output.mkdir(parents=True,exist_ok=True); (output/'cdc.elf').write_bytes(elf.read_bytes()); (output/'cdc.bin').write_bytes(data)
        with (output/'cdc.lst').open('w') as f: subprocess.run([str(TC/'tc32-elf-objdump'),'-h','-d','-r',str(elf)],stdout=f,check=True)
        print(f'Built {len(data)} bytes including zeroed BSS | SHA256 {hashlib.sha256(data).hexdigest()}',flush=True)
        return data

def cdc_ports():
    ports=set()
    for tty in Path('/sys/class/tty').glob('ttyACM*'):
        p=(tty/'device').resolve()
        for parent in (p,*p.parents):
            try: vid=(parent/'idVendor').read_text().strip(); pid=(parent/'idProduct').read_text().strip()
            except OSError: continue
            if (vid,pid)==('248a','8002'): ports.add('/dev/'+tty.name)
            break
    return ports

def launch(data):
    sys.path.insert(0,str(REPO/'third_party'))
    from u2c_customfw.ops import devices
    from u2c_customfw.transport import open_channel
    found=[d for d in devices.find() if d.mode=='dongle']
    if len(found)!=1: raise RuntimeError(f'Expected one idle dongle, found {len(found)}')
    before=cdc_ports()
    if before: raise RuntimeError(f'Telink CDC demo already present: {before}; disconnect it first')
    ch=open_channel(found[0].info,0x81); loader=Loader(ch)
    launched=False
    try:
        loader.handshake(); loader.verify_execution(); large=Large(loader); original=large.preflight(); overlay=Overlay(loader)
        mirror=overlay.read(); flash=overlay.flash_read()
        if mirror!=flash or hashlib.sha256(flash).hexdigest()!=EXPECTED_MIRROR: raise RuntimeError('Unexpected loader mirror; unplug/replug')
        staged=data.ljust(SIZE,b'\xff'); n=large.patch(original,staged)
        if large.read(STAGE)!=staged: raise RuntimeError('Staging read-back mismatch; launch refused')
        print(f'{len(data)} bytes staged and verified ({n} byte writes)',flush=True)
        overlay.write(STUB.ljust(120,b'\0')); loader.load(JUMP)
        print('Switching HID to CDC; HID timeout/disconnect is expected. No Flash writes.',flush=True)
        launched=True
        try:
            value=loader.call(0x4344)
        except Exception as exc:
            print(f'HID call ended: {type(exc).__name__}: {exc}',flush=True)
        else: raise RuntimeError(f'Payload unexpectedly returned {value:#010x}; unplug/replug')
    finally:
        try: ch.close()
        except Exception as exc: print(f"HID close: {exc}")
        if not launched: print('No CDC launch issued. Unplug/replug before retrying if staging started.')
    for _ in range(50):
        ports=cdc_ports()-before
        if ports:
            print('CDC enumeration detected:',', '.join(sorted(ports))); return
        time.sleep(0.2)
    raise RuntimeError('CDC tty not detected. Check lsusb / kernel log; unplug/replug restores loader.')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,help='Replace the CDC application C source');p.add_argument('--launch',action='store_true',help='Explicitly switch USB to volatile CDC (disconnects HID)');p.add_argument('--output',type=Path,default=ROOT/'build/cdc');args=p.parse_args()
    data=build(args.output,args.source)
    if args.launch: launch(data)
    else: print('Build only; no USB access. Run with --launch to test.')
if __name__=='__main__':main()
