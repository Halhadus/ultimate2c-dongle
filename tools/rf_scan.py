#!/usr/bin/env python3
"""Repeated B87 RX energy scans. Reuses the already hardware-tested RF payload."""
import argparse, csv, statistics, sys
from pathlib import Path


def groups(step):
    if not 1 <= step <= 26: raise ValueError('Step must be 1..26 MHz')
    offsets = list(range(2, 81, step)); result = []
    for start in range(0, len(offsets), 4):
        chunk = offsets[start:start+4]; base = chunk[-1] - 3*step
        result.append((base, step, tuple((v-base)//step for v in chunk)))
    if offsets[-1] != 80: result.append((80, 0, (0,)))
    return result


def decode(value, base, step, indices):
    if value == 0xffffffff: raise RuntimeError('RF preflight refused; unplug/replug before another scan')
    raw = value.to_bytes(4, 'little')
    if step == 0:
        valid = [v for v in raw if v <= 127]
        return [(2400+base, max(valid) if valid else None)]
    return [(2400+base+i*step, raw[i] if raw[i] <= 127 else None) for i in indices]


def check_live_safety(large):
    from large import RAM, STAGE, SIZE, VMA, TRAMP
    sp = large.sp()
    if not RAM+STAGE+SIZE+0x800 <= sp <= RAM+0x8000: raise RuntimeError('Stack moved too close to staging area')
    loader = large.loader
    ic = int.from_bytes(loader.read_words('reg', 0x60c, 4), 'little')
    if ic & 255 != 0x24: raise RuntimeError('Instruction mapping changed')
    dma = loader.read_words('reg', 0xc00, 0x24)
    for bit, index in ((0,0),(1,1),(2,2),(3,3),(4,4),(5,5),(7,6)):
        if not dma[0x20] & (1<<bit): continue
        ptr = int.from_bytes(dma[4*index:4*index+2], 'little') & 0x7fff
        length = max(16, dma[4*index+2]*16) * (2 if dma[4*index+3]&2 else 1)
        if any(ptr < end and ptr+length > start for start,end in ((VMA,VMA+SIZE),(STAGE,STAGE+SIZE),(TRAMP,0x2400))):
            raise RuntimeError(f'Active DMA channel {bit} overlaps overlay or stage')


def scan(loader, data, plan, sweeps):
    from large import Large, STUB, SIZE, VMA, STAGE
    from overlay import Overlay
    if not 2 <= len(data) <= SIZE or len(data)%2: raise ValueError('Invalid native payload')
    large = Large(loader); original = large.preflight(); target = large.read(VMA); staged = data.ljust(SIZE, b'\xff')
    completed = False; samples = {}
    try:
        count = large.patch(original, staged)
        if large.read(STAGE) != staged: raise RuntimeError('Stage verification failed; no RF call performed')
        print(f'{len(data)} bytes staged once ({count} byte writes)', flush=True)
        for sweep in range(1, sweeps+1):
            print(f'Sweep {sweep}/{sweeps}', flush=True)
            for base, step, indices in plan:
                check_live_safety(large)
                if large.read(VMA) != target or large.read(STAGE) != staged: raise RuntimeError('SRAM changed before RF call')
                value = Overlay(loader).run(STUB, base | step<<8, restore_on_error=False)
                if large.read(VMA) != target or large.read(STAGE) != staged: raise RuntimeError('SRAM restoration verification failed')
                for mhz, raw in decode(value, base, step, indices):
                    samples.setdefault(mhz, []).append(raw)
                    print(f'{mhz} MHz | '+(f'{raw-110:+d} dBm peak estimate' if raw is not None else 'invalid RSSI'), flush=True)
        completed = True
    finally:
        if completed:
            if large.read(VMA) != target or large.read(STAGE) != staged: raise RuntimeError('SRAM changed before cleanup; unplug/replug')
            large.patch(staged, original)
            if large.read(STAGE) != original: raise RuntimeError('Stage cleanup failed; unplug/replug')
            print('Original executable SRAM and staging RAM restored and verified', flush=True)
        else: print('Scan incomplete; no further SRAM writes attempted. Unplug/replug before reuse.', file=sys.stderr)
        loader.loaded = False
    return samples


def summarize(samples):
    rows = []
    for mhz, values in sorted(samples.items()):
        valid = [v-110 for v in values if v is not None]
        rows.append((mhz, len(valid), min(valid) if valid else None, statistics.median(valid) if valid else None, max(valid) if valid else None))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--step', type=int, default=5, choices=range(1,27), metavar='MHz')
    p.add_argument('--sweeps', type=int, default=1, choices=range(1,11), metavar='N')
    p.add_argument('--csv', type=Path); p.add_argument('--build-only', action='store_true'); args = p.parse_args()
    if args.csv and args.csv.exists(): p.error(f'CSV already exists: {args.csv}')
    from rf_build import build
    from ramloader import Loader, REPO
    plan = groups(args.step); data = build()
    if args.build_only: return
    sys.path.insert(0, str(REPO/'third_party'))
    from u2c_customfw.ops import devices
    from u2c_customfw.transport import open_channel
    found = [d for d in devices.find() if d.mode == 'dongle']
    if len(found) != 1: raise SystemExit(f'Expected one idle dongle, found {len(found)}')
    ch = open_channel(found[0].info, 0x81); loader = Loader(ch)
    try:
        loader.handshake(); loader.verify_execution()
        print(f'{sum(len(i) for _,_,i in plan)} distinct frequencies; {len(plan)*args.sweeps} RX batches', flush=True)
        rows = summarize(scan(loader, data, plan, args.sweeps))
    finally:
        ch.close(); print('Unplug/replug dongle to restore stock RF initialization. No Flash writes requested.')
    print('MHz     n     min    median    peak (dBm; per-sweep peaks)')
    for row in rows: print(' '.join(f'{v:>8}' if v is not None else '       -' for v in row))
    if args.csv:
        with args.csv.open('x', newline='') as f:
            w = csv.writer(f); w.writerow(('frequency_mhz','valid_sweeps','min_peak_dbm','median_peak_dbm','max_peak_dbm')); w.writerows(rows)


if __name__ == '__main__': main()
