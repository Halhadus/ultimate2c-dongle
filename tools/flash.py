#!/usr/bin/env python3
"""Back up or restore the Ultimate 2C receiver application bank on Linux."""
import argparse, hashlib, json, sys, zlib
from pathlib import Path
from config import ROOT

sys.path.insert(0, str(ROOT/'third_party'))
from u2c_customfw.ops import devices, dongle
from u2c_customfw.protocol import boot
from u2c_customfw.transport import open_channel

def digest(data): return hashlib.sha256(data).hexdigest()

def read_backup(path):
    data = path.read_bytes()
    meta = json.loads(Path(str(path)+'.json').read_text())
    if len(data) != 0x20000 or meta.get('target') != 'dongle' or meta.get('size') != len(data) or meta.get('sha256') != digest(data):
        raise ValueError('Backup size or metadata mismatch')
    return data

def validate_bank(bank):
    if len(bank) != 0xa000 or bank[8:12] != b'KNLT' or bank[2] != 103 or int.from_bytes(bank[24:28], 'little') != 0x9f44:
        raise ValueError('Expected a receiver 1.03 application bank')
    if int.from_bytes(bank[0x9f40:0x9f44], 'little') != (~zlib.crc32(bank[:0x9f40])) & 0xffffffff:
        raise ValueError('Application CRC mismatch')

def connected():
    found = [d for d in devices.find() if d.mode in ('dongle', 'boot')]
    if len(found) != 1: raise RuntimeError(f'Expected one idle receiver or receiver bootloader, found {len(found)}')
    dev = found[0]; ch = open_channel(dev.info, 0 if dev.mode == 'boot' else 0x81)
    try:
        if dev.mode == 'boot' and boot.identify(ch) != boot.DONGLE_ID: raise RuntimeError('Boot device is not the receiver')
    except Exception:
        ch.close(); raise
    return dev.mode, ch

def main():
    p = argparse.ArgumentParser(description=__doc__); sub = p.add_subparsers(dest='command', required=True)
    b = sub.add_parser('backup'); b.add_argument('--output', type=Path, required=True)
    w = sub.add_parser('restore'); w.add_argument('--backup', type=Path, required=True); w.add_argument('--image', type=Path); w.add_argument('--write', action='store_true')
    args = p.parse_args()
    if args.command == 'backup':
        path = args.output.expanduser(); meta = Path(str(path)+'.json')
        if path.exists() or meta.exists(): raise FileExistsError('Backup or metadata already exists')
        mode, ch = connected()
        try:
            read = (lambda: boot.read(ch, 0, 0x20000)) if mode == 'boot' else (lambda: dongle._read(ch, 0, 0x20000))
            first = read(); print('Backup pass 1 complete', flush=True)
            if len(first) != 0x20000 or first != read(): raise RuntimeError('Two full Flash reads did not match')
        finally: ch.close()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f: f.write(first)
        path.chmod(0o600)
        with meta.open('x') as f: json.dump({'target':'dongle', 'size':len(first), 'sha256':digest(first)}, f, indent=2); f.write('\n')
        print(f'Backup: {path}\nSHA256: {digest(first)}'); return
    backup = read_backup(args.backup.expanduser())
    image = read_backup(args.image.expanduser()) if args.image else backup
    if image[:0x6000] != backup[:0x6000] or image[0x10000:] != backup[0x10000:]: raise ValueError('Image changes bytes outside the application bank')
    bank = image[0x6000:0x10000]; validate_bank(bank)
    mode, ch = connected()
    try:
        if dongle.read_unit(ch, mode == 'boot') != dongle.unit_of(backup): raise RuntimeError('Receiver does not match the backup')
        read = (lambda a,n: boot.read(ch,a,n)) if mode == 'boot' else (lambda a,n: dongle._read(ch,a,n))
        if dongle.staged(read(0x12000,0x24)): raise RuntimeError(dongle.STAGED)
        current = read(0x6000,0xa000)
        if len(current) != len(bank): raise RuntimeError('Incomplete application read')
        print(f'Application 0x6000..0x10000: {sum(a != b for a,b in zip(current,bank))} changed bytes\nSHA256: {digest(bank)}')
    finally: ch.close()
    if not args.write: print('PLAN ONLY; add --write to apply.'); return
    if current == bank: print('Application already matches.'); return
    last = [-1]
    def progress(label, done, total):
        percent = done*100//total//10*10
        if percent != last[0]: print(f'{label}: {percent}%', flush=True); last[0] = percent
    online = dongle.apply(devices.find, open_channel, backup, bank, progress)
    print('Application written and read back.' if online else 'Application written and read back; unplug/replug the receiver.')

if __name__ == '__main__': main()
