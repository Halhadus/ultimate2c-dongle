#!/usr/bin/env python3
"""Find B87 RF tables in a local full receiver Flash dump."""
import argparse, csv, struct, subprocess, sys
from pathlib import Path
from config import SDK, TC

SYMBOLS = ('tbl_rf_hybee_2m', 'tbl_rf_hybee_500k', 'tbl_rf_hybee_1m', 'tbl_rf_zigbee_250k')

def sections(raw):
    if raw[:6] != b'\x7fELF\x01\x01': raise ValueError('Expected ELF32 little endian')
    e = struct.unpack_from('<16sHHIIIIIHHHHHH', raw)
    table = [struct.unpack_from('<10I', raw, e[6]+i*e[11]) for i in range(e[12])]
    names = table[e[13]]; strings = raw[names[4]:names[4]+names[5]]
    return {strings[s[0]:].split(b'\0',1)[0].decode(): raw[s[4]:s[4]+s[5]] for s in table if s[1] != 8}

def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('dump', type=Path); args = p.parse_args()
    firmware = args.dump.read_bytes()
    if len(firmware) != 0x20000: p.error('Expected a 128 KiB full dump')
    writer = csv.writer(sys.stdout); writer.writerow(('platform','symbol','bytes','flash_offsets'))
    for platform in ('B87','B85'):
        raw = subprocess.check_output([str(TC/'tc32-elf-ar'),'p',str(SDK/f'chip/{platform}/drivers/lib/libdriver.a'),'rf_drv.o'])
        parts = sections(raw)
        for symbol in SYMBOLS:
            data = parts.get('.rodata.'+symbol, b''); matches = []
            if data:
                start = 0
                while (offset := firmware.find(data, start)) != -1: matches.append(hex(offset)); start = offset+1
            writer.writerow((platform,symbol,len(data),';'.join(matches)))

if __name__ == '__main__': main()
