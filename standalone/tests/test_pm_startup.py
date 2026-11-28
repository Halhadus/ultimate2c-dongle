import hashlib,struct,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from devsys import elf_symbols
folder=ROOT.parent/'build/standalone';symbols=elf_symbols(folder/'sdk-image.elf');image=(folder/'sdk-image.bin').read_bytes()
address,size,kind=symbols['pm_tim_recover_32k_rc'];start=address&~1
assert address&1 and kind==2 and size==68
assert hashlib.sha256(image[start:start+52]).hexdigest()=='fc26e286a950bef48a27287fb5f6c013c4fd64a677e6cb97086631190a1aefff'
for offset,name in ((52,'pm_long_suspend'),(56,'tick_32k_cur'),(60,'tick_32k_calib'),(64,'tick_cur')):assert struct.unpack_from('<I',image,start+offset)[0]==symbols[name][0]

def recover(now,long_sleep):
    regs=[0]*8;regs[0]=now;pc=start;compare=0
    memory={symbols[n][0]:v for n,v in (('pm_long_suspend',long_sleep),('tick_32k_cur',0xfffffff0),('tick_32k_calib',8192),('tick_cur',0x12345000))}
    for _ in range(100):
        old=pc;instruction=struct.unpack_from('<H',image,pc)[0];pc+=2;d=instruction&7;s=(instruction>>3)&7
        if instruction==0x0770:return regs[0]
        if 0x0800<=instruction<0x1000:regs[(instruction>>8)&7]=struct.unpack_from('<I',image,((old+4)&~3)+(instruction&255)*4)[0]
        elif 0x4800<=instruction<0x5000:regs[d]=memory[regs[s]+((instruction>>6)&31)]&255
        elif 0x5800<=instruction<0x6000:regs[d]=memory[regs[s]+4*((instruction>>6)&31)]
        elif 0xa800<=instruction<0xb000:compare=regs[(instruction>>8)&7]-(instruction&255)
        elif 0xc000<=instruction<0xc200:
            if (compare!=0) if instruction&256 else (compare==0):pc=old+4+((instruction&255)-256 if instruction&128 else instruction&255)*2
        elif 0xe800<=instruction<0xec00:
            value=regs[(instruction>>6)&7];regs[d]=(regs[s]-value if instruction&512 else regs[s]+value)&0xffffffff
        elif instruction&0xffc0==0x0340:regs[d]=(regs[d]*regs[s])&0xffffffff
        elif 0xf800<=instruction<=0xffff:regs[d]=regs[s]>>((instruction>>6)&31)
        elif 0x8000<=instruction<0x8800:pc=old+4+((instruction&2047)-2048 if instruction&1024 else instruction&2047)*2
        else:raise AssertionError(hex(instruction))
    raise AssertionError('SDK timer recovery did not return')
for now in (0x10,0x12345,0x200000):
    delta=(now-0xfffffff0)&0xffffffff
    assert recover(now,0)==((((delta*8192)&0xffffffff)>>4)+0x12345000)&0xffffffff
    assert recover(now,1)==(((delta>>4)*8192+0x12345000)&0xffffffff)

source=(ROOT/'firmware/main.c').read_text();prefix=source[source.index('int main(void) {'):];prefix=prefix[:prefix.index('cpu_wakeup_init(LDO_MODE,INTERNAL_CAP_XTAL24M);')+len('cpu_wakeup_init(LDO_MODE,INTERNAL_CAP_XTAL24M);')]
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory);c=path/'main.c';program=path/'check'
    c.write_text('''#include <assert.h>
typedef unsigned (*pm_tim_recover_handler_t)(unsigned);
pm_tim_recover_handler_t pm_tim_recover;static unsigned calls;
#define LDO_MODE 0
#define INTERNAL_CAP_XTAL24M 0
void irq_disable(void){}void wd_stop(void){}
unsigned pm_tim_recover_32k_rc(unsigned n){calls++;return n+7;}
void cpu_wakeup_init(unsigned mode,unsigned cap){assert(pm_tim_recover);assert(pm_tim_recover(42)==49);}
'''+prefix+'return calls!=1;}\n')
    subprocess.run(['cc','-std=gnu99',str(c),'-o',str(program)],check=True);subprocess.run([str(program)],check=True)
print('PASS: SDK recovery code/relocations, 16-bit function pointer, wrap/long-sleep arithmetic and initialization before wake init')
