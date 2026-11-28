#!/usr/bin/env python3
"""Read-only B87 RF configuration fingerprint using the existing SRAM loader.
Reads configuration registers only. No RF initialization, TX, RX or Flash writes.
"""
import collections, struct, subprocess, sys
from pathlib import Path
from ramloader import Loader, REPO, TC, compile_payload

ROOT = Path(__file__).resolve().parents[1]
from config import SDK
# Common, mode-dependent configuration fields in the B87 RF tables. Group correlated bytes.
GROUPS = [(0x400, (0, 2)), (0x404, (0, 1)), (0x420, (1,)), (0x460, (0, 1, 2, 3)), (0x464, (0, 1)), (0x1220, (0, 1, 2, 3))]
LABELS = {'tbl_rf_1m':'BLE 1M', 'tbl_rf_2m':'BLE 2M', 'tbl_rf_1m_no_pn':'BLE 1M no PN', 'tbl_rf_2m_no_pn':'BLE 2M no PN', 'tbl_rf_s2_500k':'BLE LR S2 500k', 'tbl_rf_s8_125k':'BLE LR S8 125k', 'tbl_rf_zigbee_250k':'Zigbee 250k', 'tbl_rf_private_250k':'Private 250k', 'tbl_rf_private_500k':'Private 500k', 'tbl_rf_private_1m':'Private 1M', 'tbl_rf_private_2m':'Private 2M', 'tbl_rf_hybee_500k':'Hybee 500k', 'tbl_rf_hybee_1m':'Hybee 1M', 'tbl_rf_hybee_2m':'Hybee 2M', 'TblRFANT':'ANT'}


def tables(raw):
    if raw[:6] != b'\x7fELF\x01\x01': raise ValueError('Expected ELF32 little-endian RF object')
    e = struct.unpack_from('<16sHHIIIIIHHHHHH', raw)
    sections = [struct.unpack_from('<10I',raw,e[6]+i*e[11]) for i in range(e[12])]
    strings = sections[e[13]]; names = raw[strings[4]:strings[4]+strings[5]]
    out = {}
    for s in sections:
        name = names[s[0]:].split(b'\0',1)[0].decode('ascii').removeprefix('.rodata.')
        if name not in LABELS: continue
        # TBLCMDSET: uint16 ADR, uint8 DAT, uint8 CMD. 0xc3 = valid digital write.
        out[name] = {addr:val for addr,val,cmd in struct.iter_unpack('<HBB',raw[s[4]:s[4]+s[5]]) if cmd&0x40 and cmd&0x3f==3}
    if set(out)!=set(LABELS): raise ValueError(f'Unexpected B87 RF table set; missing {set(LABELS)-set(out)}')
    return out


def rank(t, observed):
    # Use the same common fields for every candidate. One point per matching field.
    fields = [base+i for base,inds in GROUPS for i in inds]
    fields = [p for p in fields if all(p in d for n,d in t.items() if n!='TblRFANT')]
    rows = []
    for n,d in t.items():
        if n=='TblRFANT': continue  # ANT table lacks common comparison fields.
        mismatches = [(p,observed[p],d[p]) for p in fields if observed[p]!=d[p]]
        rows.append((len(fields)-len(mismatches),len(fields),n,mismatches))
    return sorted(rows,key=lambda r:(-r[0],r[2]))


def main():
    lib = SDK/'chip/B87/drivers/lib/libdriver.a'
    raw = subprocess.check_output([str(TC/'tc32-elf-ar'),'p',str(lib),'rf_drv.o'])
    t = tables(raw)
    print('B87 SDK mode tables:',len(t)-1,'comparable; ANT table present but excluded from scoring')
    sys.path.insert(0,str(REPO/'third_party'))
    from u2c_customfw.ops import devices
    from u2c_customfw.transport import open_channel
    found = [d for d in devices.find() if d.mode=='dongle']
    if len(found)!=1: raise SystemExit(f'Expected one idle dongle, found {len(found)}')
    code = compile_payload(ROOT/'examples/mmio.c'); ch = open_channel(found[0].info,0x81); loader = Loader(ch)
    try:
        loader.handshake(); loader.verify_execution(); loader.load(code)
        offsets = sorted({p for p,_ in GROUPS}|{0x64,0x428,0xf00,0xf1c,0xf20,0xc08,0xc0c,0xc20})
        snapshots=[]
        for _ in range(3):
            snapshots.append({p:loader.call(p).to_bytes(4,'little') for p in offsets})
        for p in offsets:
            vals=[s[p] for s in snapshots]; suffix=' (changed)' if len(set(vals))>1 else ''
            print(f'0x{0x800000+p:06X}: '+ ' | '.join(v.hex(' ') for v in vals)+suffix)
        for idx,s in enumerate(snapshots,1):
            observed={p+i:v for p,b in s.items() for i,v in enumerate(b)}
            rows=rank(t,observed)
            print(f'\nSnapshot {idx}:')
            for score,total,n,miss in rows[:5]:
                print(f'  {LABELS[n]:18s} {score:2d}/{total} | '+', '.join(f'{p:04x}:{got:02x}!={want:02x}' for p,got,want in miss))
            tied=[LABELS[n] for score,_,n,_ in rows if score==rows[0][0]]
            print('Best match (not proof of active PHY):', ', '.join(tied))
            clk=s[0x64][0]; ctrl=s[0xf00][2]; irq=int.from_bytes(s[0xf20][:2],'little')
            print(f'RF/ZB clock gate: {bool(clk&1)} | RX enable bit: {bool(ctrl&0x20)} | TX enable bit: {bool(ctrl&0x10)} | RF IRQ status: 0x{irq:04x}')
        print('\nRead-only RF snapshot complete. No RF state changes requested.')
    finally: ch.close()

if __name__=='__main__': main()
