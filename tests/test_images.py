import contextlib, io, struct, tempfile
from pathlib import Path
from cdc_ram import image_from_elf
from flash import validate_bank
from rf_scan import groups, decode

def elf_fixture(extra=0):
    names = b'\0.text\0.rodata\0.data\0.bss\0.shstrtab\0'
    raw = bytearray(512)
    struct.pack_into('<16sHHIIIIIHHHHHH', raw, 0, b'\x7fELF\x01\x01'+bytes(10), 2, 0, 1, 0x1001, 0, 256, 0, 52, 0, 0, 40, 6, 5)
    entries = [(0,0,0,0,0,0,0,0,0,0), (1,1,6,0x1000,64,4,0,0,2,0), (7,1,2,0x841004,68,4,0,0,4,0), (15,1,3,0x841008,72,4,0,0,4,0), (21,8,3,0x84100c,0,4+extra,0,0,4,0), (26,3,0,0,128,len(names),0,0,1,0)]
    raw[64:76] = bytes(range(1,13)); raw[128:128+len(names)] = names
    for i,s in enumerate(entries): struct.pack_into('<10I',raw,256+40*i,*s)
    return raw

with tempfile.TemporaryDirectory() as d:
    path = Path(d)/'fixture.elf'; path.write_bytes(elf_fixture())
    with contextlib.redirect_stdout(io.StringIO()): image = image_from_elf(path)
    assert image == bytes(range(1,13))+bytes(4)
    path.write_bytes(elf_fixture(4096))
    try:
        with contextlib.redirect_stdout(io.StringIO()): image_from_elf(path)
    except ValueError: pass
    else: raise AssertionError('Oversize BSS accepted')
    raw = elf_fixture(); struct.pack_into('<I',raw,256+2*40+12,0x841000); path.write_bytes(raw)
    try:
        with contextlib.redirect_stdout(io.StringIO()): image_from_elf(path)
    except ValueError: pass
    else: raise AssertionError('Overlapping data accepted')
for step in range(1,27):
    plan = groups(step); observed = []
    for base, stride, indices in plan:
        assert 2 <= base <= 80 and base+3*stride <= 80
        observed.extend(mhz for mhz,_ in decode(0x20202020,base,stride,indices))
    expected = [2400+i for i in range(2,81,step)]
    if expected[-1] != 2480: expected.append(2480)
    assert observed == expected and len(observed) == len(set(observed))
try: validate_bank(bytes(0xa000))
except ValueError: pass
else: raise AssertionError('Unknown firmware accepted')
print('PASS: CDC section mapping/BSS/bounds, scan plans for every step, invalid firmware rejection')
