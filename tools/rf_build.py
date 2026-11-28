#!/usr/bin/env python3
"""Experimental RX-only channel energy scan using the existing 4 KiB B87 loader."""
import argparse, csv, hashlib, subprocess, sys, tempfile
from pathlib import Path
from ramloader import Loader, REPO, TC
from large import Large
from sdk_run import SDK, check_elf
ROOT = Path(__file__).resolve().parents[1]

def build():
    base = SDK/'chip/B87/drivers'
    flags = ['-Os','-std=gnu99','-fpack-struct','-fshort-enums','-fshort-wchar','-fms-extensions','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-fno-common','-DMCU_CORE_B87=1','-I'+str(base),'-I'+str(SDK/'common')]
    with tempfile.TemporaryDirectory(prefix='u2c-rf-') as tmp:
        p=Path(tmp); objs=[]
        for i,source in enumerate((ROOT/'examples/rf_energy.c',base/'timer.c')):
            obj=p/f'{i}.o'; subprocess.run([str(TC/'tc32-elf-gcc'),*flags,'-c',str(source),'-o',str(obj)],check=True); objs.append(str(obj))
        elf=p/'payload.elf'; binary=p/'payload.bin'
        subprocess.run([str(TC/'tc32-elf-ld'),'--gc-sections','-T',str(ROOT/'firmware/sdk_payload.ld'),*objs,str(base/'lib/libdriver.a'),'-o',str(elf)],check=True)
        sections=check_elf(elf)
        subprocess.run([str(TC/'tc32-elf-objcopy'),'-O','binary','-j','.text','-j','.rodata',str(elf),str(binary)],check=True)
        data=binary.read_bytes()
        if len(data)!=sum(n for _,n in sections.values()) or not 2<=len(data)<=4096 or len(data)%2: raise ValueError('Unexpected payload layout')
        print(f'Built {len(data)} bytes; SHA256 {hashlib.sha256(data).hexdigest()}',flush=True)
        for name,(addr,n) in sections.items(): print(f'{name}: {addr:#010x}, {n} bytes')
        return data

