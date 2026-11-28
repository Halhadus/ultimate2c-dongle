import hashlib,json,re,struct,sys,zlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from build import elf_image

folder=ROOT.parent/'build/standalone';meta=json.loads((folder/'manifest.json').read_text());bank=(folder/'application.bin').read_bytes();image,sections=elf_image(folder/'sdk-image.elf')
assert hashlib.sha256(image).hexdigest()==meta['sha256']
assert hashlib.sha256(bank).hexdigest()==meta['application_sha256']
assert len(bank)==40960 and bank[2]==103 and bank[8:12]==b'KNLT'
assert struct.unpack_from('<I',bank,24)[0]==0x9f44
assert struct.unpack_from('<I',bank,0x9f40)[0]==((~zlib.crc32(bank[:0x9f40]))&0xffffffff)
assert (struct.unpack_from('<I',bank,12)[0]-0x880000)*16==len(image)
assert bank[0x9f00:0x9f08]==b'U2CLAB1\0'
assert bank[0x9f08:0x9f40]==b'\xff'*0x38
assert bank[len(image):0x9f00]==b'\xff'*(0x9f00-len(image))
for section in sections:
    assert section['offset']+section['size']<=0x6000
    if section['name'] in ('.rodata','.data','.bss'):assert section['address']>=0x840000
    else:assert section['address']<0x6000
startup=(ROOT/'firmware/startup.S').read_text()
assert re.search(r'#define\s+SRAM_SIZE\s+SRAM_32K',startup)
assert re.search(r'#define\s+MULTI_ADDRESS_START\s+0',startup)
assert re.search(r'#define\s+IC_TAG_CACHE_ADDR_EQU_EN\s+0',startup)
assert '\t.word\t_start_data_\t' in startup
print('PASS: ELF mapping, 32 KiB SRAM limits, copy length, compatibility header, CRC and application padding')

plugin=folder/'flash-control';pm=json.loads((plugin/'manifest.json').read_text());image,sections=elf_image(plugin/'plugin.elf',True)
assert hashlib.sha256(image).hexdigest()==pm['sha256'] and (plugin/'plugin.bin').read_bytes()==image
assert len(image)<=4096
for section in sections:
    if section['name'] in ('.rodata','.data','.bss'):assert 0x846000<=section['address']<0x847000
    if section['name']=='.bss':assert image[section['offset']:section['offset']+section['size']]==bytes(section['size'])
print('PASS: Flash control plugin, empty rodata/data sections, physical SRAM BSS address and image hash')
