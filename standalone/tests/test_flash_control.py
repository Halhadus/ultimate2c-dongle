import ctypes,shutil,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    work=Path(directory);(work/'flash').mkdir()
    shutil.copy2(ROOT/'examples/flash_control.c',work/'flash_control.c');shutil.copy2(ROOT/'firmware/plugin.h',work/'plugin.h')
    (work/'driver.h').write_text('unsigned flash_read_mid(void);\n')
    (work/'flash/flash_mid1160c8.h').write_text('unsigned flash_read_status_mid1160c8(void);unsigned flash_unlock_mid1160c8(void);unsigned flash_lock_mid1160c8(unsigned);\n')
    (work/'mock.c').write_text('''#include "plugin.h"
#include <stddef.h>
static unsigned status,mid,sdk_result;
unsigned reads,writes;
unsigned flash_read_mid(void){reads++;return mid;}
unsigned flash_read_status_mid1160c8(void){reads++;return status;}
unsigned flash_unlock_mid1160c8(void){writes++;if(sdk_result==1)status&=~0x1c;return sdk_result;}
unsigned flash_lock_mid1160c8(unsigned value){writes++;if(sdk_result==1)status=(status&~0x1c)|value;return sdk_result;}
static void delay(unsigned long us){(void)us;}
unsigned entry(struct lab_call *);
int execute(unsigned abi,unsigned arg,unsigned capacity,unsigned chip,unsigned result,unsigned *out){
 struct lab_api table={.abi=abi,.delay_us=delay,.size=sizeof(struct lab_api)};
 uint8_t data[16]={0};struct lab_call call={&table,arg,data,0,capacity};status=0xb0;mid=chip;sdk_result=result;reads=writes=0;
 int returned=entry(&call);out[0]=call.length;for(unsigned i=0;i<4;i++){unsigned value=0;for(unsigned j=0;j<4;j++)value|=(unsigned)data[4*i+j]<<(8*j);out[i+1]=value;}out[5]=status;return returned;
}
''')
    library=work/'flash_control.so';subprocess.run(['cc','-std=gnu99','-shared','-fPIC',str(work/'flash_control.c'),str(work/'mock.c'),'-o',str(library)],check=True)
    c=ctypes.CDLL(str(library));out=(ctypes.c_uint*6)()
    for abi in (1,2):
        assert c.execute(abi,0,16,0x1160c8,1,out)==0 and list(out)==[16,0x1160c8,0xb0,0xb0,1,0xb0]
        assert ctypes.c_uint.in_dll(c,'writes').value==0
        assert c.execute(abi,1,16,0x1160c8,1,out)==0 and list(out)==[16,0x1160c8,0xb0,0xa0,1,0xa0]
        assert c.execute(abi,0x110,16,0x1160c8,1,out)==0 and out[3]==0xb0
    for abi,capacity in ((0,16),(3,16),(1,15),(2,15)):
        assert c.execute(abi,1,capacity,0x1160c8,1,out)==0xe001
        assert ctypes.c_uint.in_dll(c,'reads').value==0 and ctypes.c_uint.in_dll(c,'writes').value==0
    assert c.execute(2,1,16,0,1,out)==0xe002 and ctypes.c_uint.in_dll(c,'writes').value==0
    assert c.execute(2,2,16,0x1160c8,1,out)==0xe003 and ctypes.c_uint.in_dll(c,'writes').value==0
    assert c.execute(2,1,16,0x1160c8,0,out)==0xe004
print('PASS: actual Flash control helper accepts runtime ABI 1/2, preserves status bits and rejects invalid ABI/capacity/chip/arguments before writes')
