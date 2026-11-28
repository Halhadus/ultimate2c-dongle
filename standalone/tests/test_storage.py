import contextlib, ctypes, io, random, shutil, struct, subprocess, sys, tempfile, zlib
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'host'))
from client import OPS,u32

with tempfile.TemporaryDirectory() as temporary:
    work=Path(temporary)
    shutil.copy2(ROOT/'firmware/storage.c',work/'storage.c');shutil.copy2(ROOT/'firmware/protocol.c',work/'protocol.c');shutil.copy2(ROOT/'firmware/protocol.h',work/'protocol.h')
    (work/'flash').mkdir()
    (work/'flash/flash_mid1160c8.h').write_text('#define FLASH_WRITE_STATUS_BP_MID1160C8 0x1c\nunsigned char flash_read_status_mid1160c8(void);\nunsigned char flash_unlock_mid1160c8(void);\nunsigned char flash_lock_mid1160c8(unsigned);\n')
    (work/'lab.h').write_text('''#include "protocol.h"
#define LAB_SCRATCH 0x1d000u
#define FLASH_READ_STATUS_CMD_LOWBYTE 5
#define FLASH_READ_UID_CMD_GD_PUYA_ZB_TH 0x4b
extern unsigned char lab_scratch[256];
unsigned flash_read_mid(void);
unsigned char flash_read_status(unsigned char);
void flash_read_uid(unsigned char,unsigned char *);
void flash_read_page(unsigned,unsigned,unsigned char *);
void flash_write_page(unsigned,unsigned,unsigned char *);
void flash_erase_sector(unsigned);
void wd_clear(void);
void lab_radio_stop(void);
''')
    (work/'mock.c').write_text('''#include <string.h>
#include <stdlib.h>
unsigned char memory[0x20000];
unsigned char lab_scratch[256];
extern unsigned lab_update_active;
unsigned invalid, erases, programs, status=0x9c, unlockable=1, erase_fault, mid=0x1160c8;
void reset(const unsigned char *p) { memcpy(memory,p,sizeof(memory)); lab_update_active=0;invalid=erases=programs=erase_fault=0;status=0x9c;unlockable=1;mid=0x1160c8; }
unsigned flash_read_mid(void) { return mid; }
unsigned char flash_read_status_mid1160c8(void) {return status;}
unsigned char flash_unlock_mid1160c8(void) {if(unlockable)status&=~0x1c;return (status&0x1c)?0:1;}
unsigned char flash_lock_mid1160c8(unsigned value) {status=(status&~0x1c)|(value&0x1c);return 1;}
unsigned char flash_read_status(unsigned char c) { (void)c; return status; }
void flash_read_uid(unsigned char c,unsigned char *p) { (void)c;memset(p,0x5a,16); }
void flash_read_page(unsigned a,unsigned n,unsigned char *p) { if(a>sizeof(memory)||n>sizeof(memory)-a) abort();memcpy(p,memory+a,n); }
void flash_write_page(unsigned a,unsigned n,unsigned char *p) {
 if (!((a>=0x6000&&a+n<=0x10000)||(a>=0x1d000&&a+n<=0x1e000)) || (a&255)+n>256) { invalid++;return; }
 if ((status&0x1c) && a<0x10000)return;
 for(unsigned i=0;i<n;i++) memory[a+i]&=p[i];programs++;
}
void flash_erase_sector(unsigned a) {
 if ((a&4095)||!((a>=0x6000&&a+4096<=0x10000)||a==0x1d000)) { invalid++;return; }
 if ((status&0x1c) && a<0x10000)return;
 memset(memory+a,255,erase_fault?256:4096);erases++;
}
void wd_clear(void) {}
void lab_radio_stop(void) {}
''')
    library=work/'storage.so'
    subprocess.run(['cc','-std=c99','-shared','-fPIC',str(work/'storage.c'),str(work/'protocol.c'),str(work/'mock.c'),'-o',str(library)],check=True)
    lib=ctypes.CDLL(str(library));lib.lab_storage.argtypes=[ctypes.c_uint,ctypes.c_char_p,ctypes.c_uint,ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint)];lib.reset.argtypes=[ctypes.c_char_p]
    memory=(ctypes.c_ubyte*0x20000).in_dll(lib,'memory')
    def request(name,data=b''):
        out=ctypes.create_string_buffer(256);size=ctypes.c_uint();status=lib.lab_storage(OPS[name],data,len(data),out,ctypes.byref(size));return status,out.raw[:size.value]
    original=random.Random(7).randbytes(0x20000);bank=(ROOT.parent/'build/standalone/application.bin').read_bytes()
    lib.reset(original)
    ctypes.c_uint.in_dll(lib,'unlockable').value=0
    assert request('update_begin',u32(len(bank),zlib.crc32(bank)))[0]!=0
    assert bytes(memory)==original and ctypes.c_uint.in_dll(lib,'erases').value==0
    lib.reset(original);ctypes.c_uint.in_dll(lib,'erase_fault').value=1
    assert request('update_begin',u32(len(bank),zlib.crc32(bank)))[0]!=0
    state=struct.unpack('<7I',request('update_status')[1]);assert state[0]==1 and state[4]>=0x6100
    lib.reset(original)
    assert request('update_begin',u32(len(bank),zlib.crc32(bank)))==(0,b'')
    assert bytes(memory[0x6000:0x6020])==b'\xff'*32
    before=bytes(memory);assert request('update_write',u32(5)+b'wrong')[0]!=0;assert bytes(memory)==before
    offset=0;parts=(87,121,240)
    while offset<len(bank):
        data=bank[offset:offset+parts[(offset//17)%3]]
        assert request('update_write',u32(offset)+data)==(0,u32(offset+len(data)));offset+=len(data)
        assert bytes(memory[0x6000:0x6020])==b'\xff'*32
    assert bytes(memory[:0x6000])==original[:0x6000] and bytes(memory[0x10000:])==original[0x10000:]
    assert request('update_finish')==(0,u32(zlib.crc32(bank)))
    assert bytes(memory[0x6000:0x10000])==bank
    assert ctypes.c_uint.in_dll(lib,'status').value==0x9c
    assert ctypes.c_uint.in_dll(lib,'invalid').value==0
    assert ctypes.c_uint.in_dll(lib,'erases').value==10
    lib.reset(original);assert request('update_begin',u32(len(bank),zlib.crc32(bank)^1))[0]==0
    for offset in range(0,len(bank),240):assert request('update_write',u32(offset)+bank[offset:offset+240])[0]==0
    assert request('update_finish')[0]!=0 and bytes(memory[0x6000:0x6020])==b'\xff'*32
    assert request('scratch_erase',u32(0x1e000))[0]!=0
    assert request('scratch_write',u32(0x1dfff)+b'xx')[0]!=0
    assert ctypes.c_uint.in_dll(lib,'invalid').value==0
    sys.path.insert(0,str(ROOT));import lab
    previous=bytearray(bank);previous[0x9e00]^=1
    previous[0x9f40:0x9f44]=((~zlib.crc32(previous[:0x9f40]))&0xffffffff).to_bytes(4,'little')
    full=original[:0x6000]+previous+original[0x10000:]
    class Hardware:
        def __init__(self):self.arena=bytearray(4096);self.begins=0;self.rebooted=False
        def info(self):raise AssertionError('Updater must not request INFO')
        def request(self,op,data=b''):
            if op=='info':raise AssertionError('Updater must not request INFO')
            if op=='stats':return u32(0,0,0,0,0,0,0,ctypes.c_uint.in_dll(lib,'lab_update_active').value)
            if op=='native_info':return u32(0x6000,0x846000,4096,0)
            if op=='read':assert data==u32(0x80007c,4);return u32(0x5563fa00)
            if op=='ping':return data
            if op=='write':
                offset=int.from_bytes(data[:4],'little')-0x846000;self.arena[offset:offset+len(data)-4]=data[4:];return b''
            if op=='reboot':self.rebooted=True;return b''
            if op=='update_begin':self.begins+=1
            status,result=request(op,data)
            if status:raise RuntimeError(f'{op}: {status}')
            assert len(result)<=32,op
            return result
        def read_memory(self,address,size):return bytes(self.arena[address-0x846000:address-0x846000+size])
        def read_flash(self,address,size):return b''.join(self.request('flash_read',u32(address+i,min(32,size-i))) for i in range(0,size,32))
    def control(client,arg):
        before=ctypes.c_uint.in_dll(lib,'status').value
        if arg==1:
            if lib.flash_unlock_mid1160c8()!=1:raise RuntimeError('unlock rejected')
        elif arg&0x100:assert lib.flash_lock_mid1160c8(arg&0x1c)==1
        return before,ctypes.c_uint.in_dll(lib,'status').value
    lib.reset(bytes(full));hardware=Hardware()
    with patch.object(lab,'REPO',work),patch.object(lab,'flash_control',control),contextlib.redirect_stdout(io.StringIO()):lab.update(hardware,bank,True)
    assert hardware.begins==1 and hardware.rebooted and bytes(memory[0x6000:0x10000])==bank
    assert bytes(memory[:0x6000])==original[:0x6000] and bytes(memory[0x10000:])==original[0x10000:]
    assert ctypes.c_uint.in_dll(lib,'status').value==0x9c
    for failure in ('unlock','scratch'):
        lib.reset(bytes(full));hardware=Hardware()
        if failure=='unlock':ctypes.c_uint.in_dll(lib,'unlockable').value=0
        with patch.object(lab,'REPO',work),patch.object(lab,'flash_control',control),contextlib.redirect_stdout(io.StringIO()):
            with patch.object(lab,'scratch_test',side_effect=RuntimeError('scratch rejected')) if failure=='scratch' else contextlib.nullcontext():
                try:lab.update(hardware,bank,True)
                except RuntimeError:pass
                else:raise AssertionError('Preflight failure was ignored')
        assert hardware.begins==0 and not hardware.rebooted and bytes(memory)==bytes(full)
        assert ctypes.c_uint.in_dll(lib,'status').value==0x9c
    assert list((work/'build/recovery').glob('application-before-update-*.bin'))
print('PASS: host updater + actual C storage, scratch restoration, backup, protection restoration and preflight failures before application erase')
print('PASS: actual C updater, checked unlock, complete-sector erase verification, protection restore, CRC/header-last commit and protected regions')
