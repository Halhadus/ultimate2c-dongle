import ctypes,shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as temporary:
    work=Path(temporary)
    for name in ('crypto.c','clock_probe.c','protocol.c','protocol.h'):shutil.copy2(ROOT/'firmware'/name,work/name)
    (work/'lab.h').write_text('''#include "protocol.h"
#include <assert.h>
#define FLD_DMA_CHN_AES_IN 0x20
#define FLD_DMA_CHN_AES_OUT 0x10
#define FLD_RST1_AES 0x10
#define FLD_CLK1_AES_EN 0x10
#define SYS_CLK_24M_Crystal 0x42
extern volatile unsigned dma_en,dma_ready,dma_irq,rst1,clk1,mock_ctrl,mock_tick,mock_capture,mock_tmr_status;
volatile unsigned *checked(volatile unsigned *);
volatile unsigned char *clock_register(void);
#define reg_dma_chn_en (*checked(&dma_en))
#define reg_dma_tx_rdy0 (*checked(&dma_ready))
#define reg_dma_irq_status (*checked(&dma_irq))
#define reg_rst1 (*checked(&rst1))
#define reg_clk_en1 (*checked(&clk1))
#define reg_tmr_ctrl (*checked(&mock_ctrl))
#define reg_tmr0_tick (*checked(&mock_tick))
#define reg_tmr0_capt (*checked(&mock_capture))
#define reg_tmr_sta (*checked(&mock_tmr_status))
#define reg_clk_sel (*clock_register())
int aes_dma_encrypt(unsigned char *,unsigned *,unsigned short,unsigned *,unsigned short);
int aes_dma_decrypt(unsigned char *,unsigned *,unsigned short,unsigned *,unsigned short);
unsigned clock_time(void);
void wd_clear(void);void wd_set_interval_ms(unsigned,unsigned long);void wd_start(void);void lab_watchdog(unsigned);
''')
    (work/'mock.c').write_text('''#include "lab.h"
#include <string.h>
volatile unsigned dma_en,dma_ready,dma_irq,rst1,clk1,mock_ctrl,mock_tick,mock_capture,mock_tmr_status;
static volatile unsigned char clock_value=0x42;
unsigned dma_calls,failure,clock_seen,guard_calls,restore_calls,generic;
static unsigned ticks;
volatile unsigned *checked(volatile unsigned *p) {assert(clock_value==0x42);return p;}
volatile unsigned char *clock_register(void) {if(clock_value!=0x42){clock_seen=clock_value;mock_tick=430030;}return &clock_value;}
unsigned clock_time(void) {assert(clock_value==0x42);ticks+=1000;return ticks;}
void wd_clear(void) {assert(clock_value==0x42);}
void wd_set_interval_ms(unsigned ms,unsigned long hz) {assert(clock_value==0x42&&ms==500&&hz==4000);guard_calls++;}
void wd_start(void) {assert(clock_value==0x42);}
void lab_watchdog(unsigned ms) {assert(clock_value==0x42&&ms==2000);restore_calls++;}
void reset(void) {clock_value=0x42;dma_en=4;dma_ready=5;dma_irq=0;rst1=0x80;clk1=2;mock_ctrl=0x800040;mock_tick=13;mock_capture=17;dma_calls=failure=clock_seen=guard_calls=restore_calls=ticks=generic=0;}
static const unsigned char plain[16]={0,0x11,0x22,0x33,0x44,0x55,0x66,0x77,0x88,0x99,0xaa,0xbb,0xcc,0xdd,0xee,0xff};
static const unsigned char cipher[16]={0x69,0xc4,0xe0,0xd8,0x6a,0x7b,4,0x30,0xd8,0xcd,0xb7,0x80,0x70,0xb4,0xc5,0x5a};
static int transfer(unsigned char *key,unsigned *input,unsigned short in_size,unsigned *output,unsigned short out_size,unsigned decrypt) {
 unsigned char *source=(unsigned char *)input,*target=(unsigned char *)output;
 unsigned n=lab_get32(source);dma_calls++;
 assert(n&&n<=256&&!(n%16)&&n+4<=in_size&&n+4<=out_size&&in_size<=2048&&out_size<=2048);
 assert(!(in_size%16)&&!(out_size%16));assert((dma_en&0x30)==0&&(dma_ready&0x30)==0);
 for(unsigned i=0;i<16;i++)assert(key[i]==i);
 dma_en|=0x30;dma_ready|=0x30;
 if(failure==1)return 1;
 for(unsigned i=0;i<n;i++){if(generic)target[i+4]=source[i+4]^key[i%16]^0xa5;else{assert(source[i+4]==(decrypt?cipher:plain)[i%16]);target[i+4]=(decrypt?plain:cipher)[i%16];}}
 lab_put32(target,n+(failure==2?16:0));dma_ready&=~0x30;return 0;
}
int aes_dma_encrypt(unsigned char *k,unsigned *s,unsigned short n,unsigned *t,unsigned short m) {return transfer(k,s,n,t,m,0);}
int aes_dma_decrypt(unsigned char *k,unsigned *s,unsigned short n,unsigned *t,unsigned short m) {return transfer(k,s,n,t,m,1);}
''')
    library=work/'peripherals.so'
    subprocess.run(['cc','-std=gnu99','-Wall','-Wextra','-Werror','-shared','-fPIC',str(work/'crypto.c'),str(work/'clock_probe.c'),str(work/'protocol.c'),str(work/'mock.c'),'-o',str(library)],check=True)
    c=ctypes.CDLL(str(library));c.lab_aes_dma.argtypes=[ctypes.c_uint,ctypes.c_char_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint]
    c.lab_clock_probe.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint)]
    def value(name):return ctypes.c_uint.in_dll(c,name)
    plain=bytes.fromhex('00112233445566778899aabbccddeeff');cipher=bytes.fromhex('69c4e0d86a7b0430d8cdb78070b4c55a');key=bytes(range(16))
    for size,capacity in [(n,144) for n in range(16,129,16)]+[(n,2048) for n in (16,128,256,512,1024,2032)]:
        for decrypt in (0,1):
            c.reset();source=ctypes.create_string_buffer(b'\xa5'*(capacity+32));target=ctypes.create_string_buffer(b'\x5a'*(capacity+32))
            sp,tp=ctypes.addressof(source)+16,ctypes.addressof(target)+16
            expected=(plain if decrypt else cipher)*(size//16);ctypes.memmove(sp,(cipher if decrypt else plain)*(size//16),size)
            assert c.lab_aes_dma(decrypt,key,sp,tp,size,capacity)==0
            assert ctypes.string_at(tp,size)==expected and int.from_bytes(ctypes.string_at(sp,4),'little')==min(size,256)
            assert source.raw[:16]==b'\xa5'*16 and source.raw[16+capacity:16+capacity+16]==b'\xa5'*16
            assert target.raw[:16]==b'\x5a'*16 and target.raw[16+capacity:16+capacity+16]==b'\x5a'*16
            assert value('dma_calls').value==(size+255)//256 and value('dma_en').value==4 and value('dma_ready').value==5
    for size in (272,480,496,512,768,1008,1024,1536,2016,2032):
        for decrypt in (0,1):
            c.reset();value('generic').value=1;source=ctypes.create_string_buffer(2080);target=ctypes.create_string_buffer(2080)
            sp,tp=ctypes.addressof(source)+16,ctypes.addressof(target)+16
            plain_data=bytes((i*37+(i//16)*11)&255 for i in range(size));cipher_data=bytes(b^key[i%16]^0xa5 for i,b in enumerate(plain_data))
            ctypes.memmove(sp,cipher_data if decrypt else plain_data,size)
            assert c.lab_aes_dma(decrypt,key,sp,tp,size,2048)==0
            assert ctypes.string_at(tp,size)==(plain_data if decrypt else cipher_data)
            assert value('dma_calls').value==(size+255)//256 and value('dma_en').value==4
    for failure,expected in ((1,-4),(2,-6)):
        c.reset();value('failure').value=failure;source=ctypes.create_string_buffer(144);target=ctypes.create_string_buffer(144);ctypes.memmove(source,plain,16)
        assert c.lab_aes_dma(0,key,source,target,16,144)==expected
        assert value('dma_en').value==4 and value('dma_ready').value==5 and value('rst1').value==0x80
    c.reset();source=ctypes.create_string_buffer(2048);target=ctypes.create_string_buffer(2048)
    for n,cap in ((2048,2048),(2033,2048),(16,16),(16,143),(0,144)):
        assert c.lab_aes_dma(0,key,source,target,n,cap)==-2
    assert value('dma_calls').value==0
    c.lab_clock_result.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint)]
    retained=ctypes.create_string_buffer(40);retained_size=ctypes.c_uint()
    generation=0
    checksum=0x12345678
    for _ in range(10000):checksum^=(checksum<<13)&0xffffffff;checksum^=checksum>>17;checksum^=(checksum<<5)&0xffffffff
    for mhz,selected in ((4,0x4c),(6,0x48),(8,0x46),(12,0x44),(16,0x43),(24,0x42),(32,0x60),(48,0x20)):
        c.reset();out=ctypes.create_string_buffer(32);size=ctypes.c_uint()
        assert c.lab_clock_probe(mhz,10000,out,ctypes.byref(size))==0 and size.value==32
        assert c.lab_clock_result(retained,ctypes.byref(retained_size))==0 and retained_size.value==40
        saved=list((ctypes.c_uint*10).from_buffer_copy(retained.raw));generation+=1
        assert saved[:2]==[generation,2] and bytes(retained.raw[8:])==out.raw
        result=list((ctypes.c_uint*8).from_buffer_copy(out.raw));assert result[0]==mhz*1000000 and result[3:]==[checksum,selected,24000000,0x42,10000]
        assert value('guard_calls').value==1 and value('restore_calls').value==1
        assert value('mock_tick').value==13 and value('mock_capture').value==17 and value('mock_ctrl').value==0x800040
    for mhz,n in ((5,10000),(4,0),(4,10001)):
        c.reset();assert c.lab_clock_probe(mhz,n,out,ctypes.byref(size))==-2 and value('guard_calls').value==0
print('PASS: actual AES DMA wrapper, 256-byte jobs, varying data across chunk boundaries, canaries, timeout cleanup and payload limits')
print('PASS: actual clock probe, all selectors, checksum, watchdog guard, register restoration and no peripheral reads at reduced clock')
