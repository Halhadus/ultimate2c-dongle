import ctypes,shutil,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    work=Path(directory)
    for name in ('runtime.h','plugin.h','protocol.h','protocol.c'):shutil.copy2(ROOT/'firmware'/name,work/name)
    source=(ROOT/'programs/power_reset.c').read_text();start=source.index('asm(');end=source.index('static void trace')
    source=(source[:start]+'void retention_wake(void) {}\nunsigned char retention_boot[112];\n'+source[end:]).replace('asm volatile("tjl __reset" ::: "memory");','test_restart();return;')
    source=source.replace('0x840000+(unsigned)retention_boot','(unsigned long)retention_boot')
    (work/'power_reset.c').write_text(source)
    (work/'driver.h').write_text('''#include <stdint.h>
#define DEEPSLEEP_MODE 48
#define DEEPSLEEP_MODE_RET_SRAM_LOW32K 3
#define PM_WAKEUP_TIMER 32
unsigned clock_time_exceed(unsigned,unsigned);unsigned char analog_read(unsigned char);void analog_write(unsigned char,unsigned char);
void test_restart(void);int cpu_sleep_wakeup_32k_rc(unsigned,unsigned,unsigned);
''')
    (work/'mock.c').write_text('''#include "runtime.h"
#include <assert.h>
#include <setjmp.h>
#include <sys/mman.h>
static jmp_buf reset;static unsigned fault,wd,sleep_mode,in_resume;static unsigned char ana[256];
unsigned entry(struct lab_call *);void retention_resume(void);
void test_restart(void){if(!in_resume){in_resume=1;retention_resume();}longjmp(reset,1);}
unsigned char analog_read(unsigned char a){return ana[a];}void analog_write(unsigned char a,unsigned char v){ana[a]=v;}
unsigned clock_time_exceed(unsigned a,unsigned b){return 0;}static unsigned tick(void){return 1000;}static void watchdog(unsigned x){wd=x;}
static void read_flash(unsigned long a,unsigned long n,unsigned char *p){assert(a==0xb8d0&&n==80);for(unsigned i=0;i<n;i++)p[i]=0x17;}
int cpu_sleep_wakeup_32k_rc(unsigned mode,unsigned src,unsigned when){
    assert(wd==0&&src==32&&when==161000&&ana[0x38]==0xa5);sleep_mode=mode;
    if(mode==3){
        assert(*(unsigned *)0x840020!=0x11223344);
        for(unsigned i=0;i<7;i++)assert(*(unsigned *)(0x847100+256*i)==(0xa55a0000u|i));
        if(fault==1)*(unsigned char *)0x841234^=1;
        if(fault==2)*(unsigned char *)0x846123^=1;
        if(fault==3)*(unsigned *)0x847400^=1;
        ana[0x44]=2;ana[0x7e]=0;in_resume=1;retention_resume();
    }else assert(mode==48);
    longjmp(reset,1);
}
static struct lab_api api={.abi=2,.clock_hz=24000000,.tick=tick,.flash_read=read_flash,.size=sizeof(struct lab_api),.watchdog=watchdog};
void execute(unsigned op,unsigned corruption,unsigned *out){
    void *p=mmap((void *)0x840000,32768,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED,-1,0);assert(p==(void *)0x840000);
    for(unsigned i=0;i<32768;i++)((unsigned char *)p)[i]=0x66;
    *(unsigned *)0x840020=0x11223344;*(unsigned *)0x8477c0=0;fault=corruption;in_resume=0;sleep_mode=0;ana[0x3a]=0x8e;
    unsigned char data[248]={0x10,0x27};struct lab_call c={&api,op,data,4,248};
    if(!setjmp(reset))assert(entry(&c)==0);
    if(op!=20){
        assert(*(unsigned *)0x840020==0x11223344);
        for(unsigned i=0;i<80;i++)assert(((unsigned char *)0x8458d0)[i]==0x17);
        for(unsigned i=0;i<7;i++)assert(*(unsigned *)(0x847100+256*i)==0x66666666);
    }
    for(unsigned i=0;i<8;i++)out[i]=((unsigned *)0x8477c0)[i];out[8]=sleep_mode;out[9]=ana[0x38];out[10]=ana[0x3a];munmap(p,32768);
}
''')
    symbols={'__reset':0x20,'_start_data_':0x8458d0,'_end_data_':0x845920,'_retention_data_start_':0x845870,'_const_lma':0x6df8}
    subprocess.run(['cc','-std=gnu99','-Wno-pointer-to-int-cast','-Wno-int-to-pointer-cast','-shared','-fPIC',str(work/'power_reset.c'),str(work/'protocol.c'),str(work/'mock.c'),*[f'-Wl,--defsym,{n}={v}' for n,v in symbols.items()],'-o',str(work/'power.so')],check=True)
    lib=ctypes.CDLL(str(work/'power.so'));out=(ctypes.c_uint*11)()
    for fault in range(4):
        lib.execute(21,fault,out);assert out[0]==0x31525055 and list(out)[6:11]==[2,0,3,0xa5,0x4e]
        assert (out[1]!=out[2])==(fault==1) and (out[3]!=out[4])==(fault==2) and out[5]==(8 if fault==3 else 0)
    lib.execute(22,0,out);assert out[0]==0x31525055 and out[8]==0 and out[10]==0x4e
    lib.execute(20,0,out);assert out[0]==0 and out[8]==48 and out[9]==0xa5
print('PASS: actual power reset program restores vector/data/cache canaries, detects CRC corruption and uses a bootloader-independent marker')

# Run the emitted TC32 trampoline after relocating it to the actual reset entry.
import struct
folder=ROOT.parent/'build/standalone/programs/power_reset';raw=(folder/'plugin.elf').read_bytes();h=struct.unpack_from('<16sHHIIIIIHHHHHH',raw)
sections=[struct.unpack_from('<10I',raw,h[6]+i*h[11]) for i in range(h[12])];symbols={}
for section in sections:
    if section[1]!=2:continue
    strings=sections[section[6]];names=raw[strings[4]:strings[4]+strings[5]]
    for offset in range(section[4],section[4]+section[5],section[9]):
        name,value,size,info,other,index=struct.unpack_from('<IIIBBH',raw,offset)
        symbols[names[name:].split(b'\0',1)[0].decode()]=value
image=(folder/'plugin.bin').read_bytes();start=symbols['retention_boot']-0x6000;stub=bytearray(image[start:start+112]);target=symbols['retention_wake']|1
assert len(stub)==112 and int.from_bytes(stub[88:92],'little')==0x80060c
stub[108:112]=target.to_bytes(4,'little');registers=[0]*8;mmio={};pc=0x20;negative=False;trace=None
for step in range(100):
    if pc==(target&~1):break
    instruction=int.from_bytes(stub[pc-0x20:pc-0x20+2],'little');old=pc;pc+=2;d=instruction&7;s=(instruction>>3)&7
    if 0x0800<=instruction<0x1000:
        address=((old+4)&~3)+(instruction&255)*4;registers[(instruction>>8)&7]=int.from_bytes(stub[address-0x20:address-0x20+4],'little')
    elif 0xa000<=instruction<0xa800:registers[(instruction>>8)&7]=instruction&255
    elif 0xb000<=instruction<0xb800:registers[(instruction>>8)&7]+=instruction&255
    elif 0x4000<=instruction<0x4800:
        address=registers[s]+((instruction>>6)&31);mmio[address]=registers[d]
        if address==0x8000ba:
            if registers[d]==64:mmio[0x8000b9]=0x8e
            if registers[d]==96:trace=mmio[0x8000b9]
            mmio[address]=0
    elif 0x4800<=instruction<0x5000:registers[d]=mmio.get(registers[s]+((instruction>>6)&31),0)
    elif 0x5000<=instruction<0x5800:mmio[registers[s]+4*((instruction>>6)&31)]=registers[d]
    elif 0xf000<=instruction<0x10000:
        shift=(instruction>>6)&31;registers[d]=(registers[s]>>shift) if instruction&0x800 else (registers[s]<<shift)&0xffffffff;negative=bool(registers[d]&0x80000000)
    elif 0xc400<=instruction<0xc500:
        if negative:pc=old+4+((instruction&255)-256 if instruction&128 else instruction&255)*2
    elif instruction==0x0700:
        assert mmio[0x80060c]==0x70 and mmio[0x80060d]==0x71 and trace==0x1e
        assert mmio[0x800620]==0x8816e40 and mmio[0x800638]==0 and mmio[0x800061]==0
        assert mmio[0x800064]==255 and mmio[0x800064]&8, 'Analog master clock must remain enabled for C wake diagnostics'
        pc=registers[0]&~1
    else:raise AssertionError(hex(instruction))
assert pc==(target&~1) and pc<mmio[0x80060c]*256
print('PASS: emitted TC32 wake entry configures SRAM, preserves analog diagnostic bits and arms the watchdog before the high-address jump')
