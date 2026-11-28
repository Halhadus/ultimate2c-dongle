import ctypes,shutil,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    work=Path(directory)
    for name in ('runtime.h','plugin.h','protocol.h'):shutil.copy2(ROOT/'firmware'/name,work/name)
    shutil.copy2(ROOT/'programs/trng.c',work/'trng.c')
    (work/'driver.h').write_text('''#include <stdint.h>
unsigned read_reg8(unsigned);unsigned read_reg32(unsigned);void write_reg8(unsigned,unsigned);void write_reg32(unsigned,unsigned);unsigned clock_time_exceed(unsigned,unsigned);
''')
    (work/'mock.c').write_text('''#include "runtime.h"
#include <assert.h>
static unsigned ticks,available,serial;unsigned registers[5],writes;
static unsigned tick(void){return ticks+=16;}
static void poll(void){tick();}
unsigned clock_time_exceed(unsigned start,unsigned us){return (tick()-start)>us*16;}
unsigned read_reg8(unsigned a){return a==0x62?registers[0]:a==0x65?registers[1]:registers[2];}
unsigned read_reg32(unsigned a){if(a==0x4404)return registers[3];if(a==0x4408)return available?1:0;assert(a==0x440c);return ++serial;}
void write_reg8(unsigned a,unsigned x){writes++;registers[a==0x62?0:a==0x65?1:2]=x;}
void write_reg32(unsigned a,unsigned x){assert(a==0x4404);writes++;registers[3]=x;}
static struct lab_api api={.abi=2,.clock_hz=24000000,.tick=tick,.poll=poll,.size=sizeof(struct lab_api)};
unsigned entry(struct lab_call *);
int execute(unsigned count,unsigned ready,unsigned char *data,unsigned *size){registers[0]=8;registers[1]=2;registers[2]=0x10;registers[3]=0x9876;ticks=serial=writes=0;available=ready;struct lab_call c={&api,0,data,8,248};lab_word(&c,0,count);lab_word(&c,1,100);int result=entry(&c);*size=c.length;return result;}
''')
    subprocess.run(['cc','-std=gnu99','-Wall','-Wextra','-shared','-fPIC',str(work/'trng.c'),str(work/'mock.c'),'-o',str(work/'trng.so')],check=True)
    c=ctypes.CDLL(str(work/'trng.so'));c.execute.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint)]
    data=ctypes.create_string_buffer(248);size=ctypes.c_uint()
    assert c.execute(224,1,data,ctypes.byref(size))==0 and size.value==236
    assert int.from_bytes(data.raw[:4],'little')==224 and int.from_bytes(data.raw[12:16],'little')==1 and int.from_bytes(data.raw[232:236],'little')==56
    assert list((ctypes.c_uint*5).in_dll(c,'registers'))[:4]==[8,2,0x10,0x9876]
    assert c.execute(224,0,data,ctypes.byref(size))==-4 and size.value==12 and int.from_bytes(data.raw[:4],'little')==0
    assert list((ctypes.c_uint*5).in_dll(c,'registers'))[:4]==[8,2,0x10,0x9876]
    for count in (0,3,240,256):
        assert c.execute(count,1,data,ctypes.byref(size))==-2 and ctypes.c_uint.in_dll(c,'writes').value==0
print('PASS: actual direct hardware-RBG reader, FIFO words, bounds, timeout and register restoration')
