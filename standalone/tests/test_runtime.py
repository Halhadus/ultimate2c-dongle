import ctypes,hashlib,json,shutil,subprocess,sys,tempfile,zlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'host'))
from runtime import Program
from client import u32,words

with tempfile.TemporaryDirectory() as directory:
    work=Path(directory)
    for name in ('native.c','protocol.c','protocol.h','plugin.h'):shutil.copy2(ROOT/'firmware'/name,work/name)
    (work/'lab.h').write_text('''#include "protocol.h"
#include "plugin.h"
extern unsigned char arena[4096];
#define LAB_ARENA arena
extern unsigned reg_irq_mask,irq_enabled,watchdog_ms;
extern lab_irq_fn lab_irq_callback;
unsigned irq_disable(void);void irq_restore(unsigned);void lab_watchdog(unsigned);unsigned clock_time(void);
unsigned mock_entry(struct lab_call *);
#define LAB_ENTRY mock_entry
''')
    (work/'mock.c').write_text('''#include "lab.h"
#include <assert.h>
unsigned char arena[4096];unsigned reg_irq_mask=0x1234,irq_enabled=1,watchdog_ms;
lab_irq_fn lab_irq_callback;
unsigned irq_disable(void){unsigned old=irq_enabled;irq_enabled=0;return old;}
void irq_restore(unsigned x){irq_enabled=x;}
void lab_watchdog(unsigned x){watchdog_ms=x;}
unsigned clock_time(void){static unsigned tick;return ++tick;}
unsigned mock_entry(struct lab_call *c){assert(!irq_enabled);arena[31]++;reg_irq_mask=0xabcd;irq_enabled=1;lab_irq_callback=(lab_irq_fn)1;c->length=c->arg==99?300:4;c->data[0]=arena[31];return 42;}
''')
    subprocess.run(['cc','-std=gnu99','-shared','-fPIC',str(work/'native.c'),str(work/'protocol.c'),str(work/'mock.c'),'-o',str(work/'native.so')],check=True)
    c=ctypes.CDLL(str(work/'native.so'));c.lab_native.argtypes=[ctypes.c_uint,ctypes.c_char_p,ctypes.c_uint,ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint),ctypes.c_void_p]
    out=ctypes.create_string_buffer(256);length=ctypes.c_uint()
    def request(op,data=b''):
        status=c.lab_native(op,data,len(data),out,ctypes.byref(length),None);return status,out.raw[:length.value]
    image=bytes(range(31))+b'\0';packet=u32(len(image),zlib.crc32(image),0)
    assert request(0x50,u32(0)+image)==(0,u32(len(image)))
    assert request(0x51,u32(32,0,0))[0]==-6
    for expected in (1,2):
        status,data=request(0x51,packet);assert status==0 and words(data[:4])==[42] and data[8]==expected
        assert ctypes.c_uint.in_dll(c,'reg_irq_mask').value==0x1234 and ctypes.c_uint.in_dll(c,'irq_enabled').value==1
        assert ctypes.c_void_p.in_dll(c,'lab_irq_callback').value is None and ctypes.c_uint.in_dll(c,'watchdog_ms').value==2000
    assert request(0x51,packet[:8]+u32(99))[0]==-2
    c.lab_native_invalidate(0x846100,4);assert words(request(0x52)[1])[3]==32
    c.lab_native_invalidate(0x846000,4);assert words(request(0x52)[1])[3]==0 and request(0x51,packet)[0]==-6
    for data in (u32(4095)+b'xx',u32(1)+b'x',u32(0)):
        assert request(0x50,data)[0]==-2

    image=b'\x2a\xa0\x70\x07';bank=b'firmware';folder=work/'program';folder.mkdir()
    meta={'sha256':hashlib.sha256(image).hexdigest(),'firmware_sha256':hashlib.sha256(bank).hexdigest()}
    (folder/'plugin.bin').write_bytes(image);(folder/'manifest.json').write_text(json.dumps(meta))
    class Device:
        abi=6
        def __init__(self):self.calls=[]
        def read_flash(self,a,n):assert(a,n)==(0x6000,0xa000);return bank
        def request(self,op,data):
            self.calls.append((op,data))
            if op=='native_load':return u32(len(data)-4)
            assert op=='native_call' and words(data[:12])==[4,zlib.crc32(image),7]
            return u32(42,10)+b'OK'
    device=Device();program=Program(device,folder).load();assert program.call(7,b'input')=={'return':42,'ticks':10,'data':b'OK'}
    device=Device();device.abi=5
    try:Program(device,folder).load()
    except RuntimeError:pass
    else:raise AssertionError('Old firmware accepted')
    assert not device.calls
    device=Device();meta['firmware_sha256']='0'*64;(folder/'manifest.json').write_text(json.dumps(meta))
    try:Program(device,folder).load()
    except RuntimeError:pass
    else:raise AssertionError('Wrong resident imports accepted')
    assert not device.calls
    meta['firmware_sha256']=hashlib.sha256(bank).hexdigest();(folder/'manifest.json').write_text(json.dumps(meta))
    device=Device();program=Program(device,folder).load()
    def interrupted_upload(op,data):raise TimeoutError('Upload interrupted')
    device.request=interrupted_upload
    try:program.load()
    except TimeoutError:pass
    else:raise AssertionError('Failed reload accepted')
    assert not program.loaded
    try:program.call()
    except RuntimeError as error:assert 'Load the program' in str(error)
    else:raise AssertionError('Program remained callable after failed reload')
print('PASS: actual native loader, persistent BSS, initial CRC, write invalidation, IRQ cleanup, response limits and host firmware binding')
