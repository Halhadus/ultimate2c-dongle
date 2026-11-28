import hashlib,json,struct,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import exercise
from build import elf_image
folder=ROOT.parent/'build/standalone';firmware=hashlib.sha256((folder/'application.bin').read_bytes()).hexdigest()
index=json.loads((folder/'programs/index.json').read_text());assert set(index['programs'])==set(exercise.PROGRAMS)
def symbols(path):
    raw=path.read_bytes();elf=struct.unpack_from('<16sHHIIIIIHHHHHH',raw);table=[struct.unpack_from('<10I',raw,elf[6]+i*elf[11]) for i in range(elf[12])];result={}
    for section in table:
        if section[1]!=2:continue
        strings=table[section[6]];names=raw[strings[4]:strings[4]+strings[5]]
        for offset in range(section[4],section[4]+section[5],section[9]):
            name,value,size,info,other,index=struct.unpack_from('<IIIBBH',raw,offset)
            if name:result[names[name:].split(b'\0',1)[0].decode()]=(value,index)
    return result
resident=symbols(folder/'sdk-image.elf');power=symbols(folder/'programs/power/plugin.elf')
assert power['pm_set_suspend_power_cfg']==(resident['pm_set_suspend_power_cfg'][0],0xfff1)
assert 'g_pm_suspend_power_cfg' not in power
assert all(header in index['headers'] for header in ('mdec.h','qdec.h','lpc.h','audio.h','uart.h','i2c.h','spi.h','lib/include/pke/ecdsa.h'))
assert all(symbol in index['linkable_symbols'] for symbol in ('mdec_init','qdec_set_pin','lpc_power_on','audio_i2s_init','pke_mod_mul','pke_mod_inv','ecdsa_sign','ecdsa_verify','x25519_compute_key'))
for name in exercise.PROGRAMS:
    path=folder/'programs'/name;meta=json.loads((path/'manifest.json').read_text());image,sections=elf_image(path/'plugin.elf',True)
    assert 4<=len(image)<=4096 and image==(path/'plugin.bin').read_bytes()
    assert hashlib.sha256(image).hexdigest()==meta['sha256'] and meta['firmware_sha256']==firmware
    assert meta==index['programs'][name]
    for section in sections:
        assert 0<=section['offset']<4096 and section['offset']+section['size']<=4096
        if section['name']=='.bss':assert image[section['offset']:section['offset']+section['size']]==bytes(section['size'])
print(f'PASS: {len(exercise.PROGRAMS)} SDK programs, ELF/RAM limits, zeroed BSS, binary hashes, resident imports and public SDK index')
