import ctypes, shutil, struct, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'host'))
from client import encode,u32

with tempfile.TemporaryDirectory() as temporary:
    work=Path(temporary)
    for name in ('main.c','protocol.c','protocol.h'):shutil.copy2(ROOT/'firmware'/name,work/name)
    (work/'calibration.h').write_text('typedef int user_calib_from_e;\n#define USER_CALIB_FROM_FLASH 0\n#define FLASH_ADC_VREF_CALIB_ADDR_128K 0\n#define FLASH_CAP_VALUE_ADDR_128K 0\n#define FLASH_VDDF_CALIB_ADDR_128K 0\n')
    (work/'lab.h').write_text('''#include "protocol.h"
#include <string.h>
typedef void (*lab_irq_fn)(uint32_t);
#define _attribute_aligned_(n) __attribute__((aligned(n)))
#define _attribute_ram_code_sec_noinline_
#define BIT(n) (1u<<(n))
#define USB_PHYSICAL_EDP_CDC_IN 4
#define USB_PHYSICAL_EDP_CDC_OUT 5
#define CDC_NOTIFICATION_EPNUM 2
#define CDC_TXRX_EPSIZE 64
#define GPIO_PA5 5
#define GPIO_PA6 6
#define reg_gpio_func(pin) reg_rst0
#define BM_CLR(r,b) ((r)&=~(b))
void gpio_set_input_en(unsigned,unsigned);void dp_through_swire_en(int);
#define LDO_MODE 0
#define INTERNAL_CAP_XTAL24M 0
#define SYS_CLK_24M_Crystal 0x42
#define RF_TRX_OFF 0
#define FLD_IRQ_USB_RST_EN 1
unsigned irq_get_src(void);
#define FLD_RST0_USB 1
#define FLD_CLK0_USB_EN 1
#define FLD_TMR2_EN 64
#define FLD_TMR2_MODE 384
#define FLD_TMR_STA_TMR2 4
#define FLD_IRQ_TMR2_EN 4
extern unsigned reg_tmr2_capt,reg_tmr_sta;
#define reg_tmr_ctrl16 reg_tmr_ctrl
extern unsigned lab_clock_hz,lab_commands,lab_crc_errors,lab_usb_rx,lab_usb_tx,lab_reboot_pending;
extern unsigned char usb_cdc_data[64],in_fifo[64],ep_ctrl[8];
extern unsigned short usb_cdc_data_len;
extern unsigned in_write,reg_irq_src,reg_tmr_ctrl,reg_dma_chn_en,reg_irq_mask,reg_rf_irq_mask,reg_rst0,reg_clk_en0,reg_usb_iso_mode;
#define reg_usb_ep_dat(ep) in_fifo[in_write++]
#define reg_usb_ep_ctrl(ep) ep_ctrl[ep]
void lab_clock_poll(void);
void wd_stop(void);void wd_start(void);void wd_clear(void);void wd_set_interval_ms(unsigned,unsigned);
void usb_handle_irq(void);unsigned clock_time(void);int clock_time_exceed(unsigned,unsigned);
unsigned usbhw_get_eps_irq(void);void usbhw_clr_eps_irq(unsigned);void usb_cdc_rx_data_from_host(unsigned char *);
unsigned usbhw_is_ep_busy(unsigned);void usbhw_reset_ep_ptr(unsigned);void usbhw_data_ep_ack(unsigned);
int lab_dispatch(unsigned,const unsigned char *,unsigned,unsigned char *,unsigned *);
void irq_disable(void);void irq_enable(void);void cpu_wakeup_init(int,int);void clock_init(int);void clock_init_calib_24m_rc_cfg(int);
extern unsigned (*pm_tim_recover)(unsigned);unsigned pm_tim_recover_32k_rc(unsigned);
void write_reg8(unsigned,unsigned);void usb_dp_pullup_en(int);void sleep_us(unsigned);void usb_init(void);void usb_set_pin(int);void usbhw_set_eps_en(unsigned);void start_reboot(void);
''')
    (work/'harness.c').write_text('''#include <assert.h>
#include "main.c"
unsigned char usb_cdc_data[64],in_fifo[64],ep_ctrl[8];unsigned short usb_cdc_data_len;
unsigned in_write,reg_irq_src,reg_tmr_ctrl,reg_dma_chn_en,reg_irq_mask,reg_rf_irq_mask,reg_rst0,reg_clk_en0,reg_usb_iso_mode;
unsigned reg_tmr2_capt,reg_tmr_sta;
static unsigned irq_enabled,callback_pending;
void irq_disable(void){irq_enabled=0;}void irq_enable(void){irq_enabled=1;}
static void callback(uint32_t pending){callback_pending=pending;}
void exercise_irq(void){lab_irq_attach(callback,0xffffffff);assert(reg_irq_mask==0x7ce0f7&&irq_enabled);reg_irq_src=0xff;irq_handler();assert(callback_pending==0xf7);lab_irq_attach(0,0);assert(!irq_enabled&&!lab_irq_callback&&!reg_irq_mask);}
static unsigned flags,ticks,ready,out_size,packet_size,acks;
static unsigned char out_fifo[64];
void lab_clock_poll(void) {} void wd_stop(void) {} void wd_start(void) {} void wd_clear(void) {} void wd_set_interval_ms(unsigned a,unsigned b) {(void)a;(void)b;}
unsigned clock_time(void) {return ticks;} int clock_time_exceed(unsigned start,unsigned us) {return ticks-start>us*16u;}
unsigned usbhw_get_eps_irq(void) {return flags;} void usbhw_clr_eps_irq(unsigned bits) {flags&=~bits;}
void usb_cdc_rx_data_from_host(unsigned char *out) {memcpy(out,out_fifo,out_size);usb_cdc_data_len=out_size;}
unsigned usbhw_is_ep_busy(unsigned ep) {return ep_ctrl[ep]&1;} void usbhw_reset_ep_ptr(unsigned ep) {if(ep==4)in_write=0;}
void usbhw_data_ep_ack(unsigned ep) {
 if(ep==4) {assert(!usbhw_is_ep_busy(4));assert(in_write<=64);packet_size=in_write;ep_ctrl[4]=1;}
 else {assert(ep==5);ready=1;acks++;}
}
unsigned irq_get_src(void) {return 0;}
void usb_handle_irq(void) {ticks+=100;usb_cdc_irq_data_process();}
int lab_dispatch(unsigned op,const unsigned char *in,unsigned n,unsigned char *out,unsigned *size) {
 if(op==2){memset(out,0x6a,64);*size=64;return 0;}memcpy(out,in,n);*size=n;return 0;
}
void reset(void) {memset(ep_ctrl,0,sizeof(ep_ctrl));flags=ticks=acks=0;lab_reboot_pending=0;lab_usb_control(0);}
void step(void) {lab_step();}
void control(unsigned state) {lab_usb_control(state);}
int put(const unsigned char *p,unsigned n) {assert(n<=64);if(!ready)return 0;ready=0;memcpy(out_fifo,p,n);out_size=n;flags|=1u<<5;return 1;}
int get(unsigned char *p) {if(!usbhw_is_ep_busy(4))return -1;memcpy(p,in_fifo,packet_size);ep_ctrl[4]=0;flags|=1u<<4;return packet_size;}
unsigned held(void) {return usb_cdc_data_len;} unsigned can_put(void) {return ready;} unsigned pending(void) {return tx_size;}
void sleep_us(unsigned us) {ticks+=us*16u;}void start_reboot(void) {}
''')
    (work/'exports').write_text('{global:reset;step;control;put;get;held;can_put;pending;exercise_irq;local:*;};\n')
    library=work/'transport.so'
    subprocess.run(['cc','-std=c99','-Werror=implicit-function-declaration','-ffunction-sections','-fdata-sections','-shared','-fPIC',str(work/'harness.c'),str(work/'protocol.c'),'-Wl,--gc-sections','-Wl,--version-script='+str(work/'exports'),'-o',str(library)],check=True)
    c=ctypes.CDLL(str(library));c.put.argtypes=[ctypes.c_char_p,ctypes.c_uint];c.get.argtypes=[ctypes.c_void_p]
    c.exercise_irq()
    def receive():
        out=ctypes.create_string_buffer(64);n=c.get(out);return None if n<0 else out.raw[:n]
    def exchange(payload,seq=1):
        packet=encode(1,seq,payload);offset=0;reply=bytearray();zlps=0
        for _ in range(1000):
            if offset<len(packet):
                part=packet[offset:offset+64]
                if c.put(part,len(part)):offset+=len(part)
            c.step();part=receive()
            if part is not None:reply.extend(part);zlps+=not part
            if offset==len(packet) and not c.pending():break
        else:raise AssertionError('Endpoint deadlock')
        assert bytes(reply)==encode(0x8001,seq,u32(0)+payload)
        assert zlps==int((len(payload)+20)%64==0)
    c.reset()
    for n in (0,1,31,44,48,63,64,108,128,172,236,252,256):exchange(bytes(i&255 for i in range(n)))
    # Queue the next request after the final full IN packet, before its ZLP is ACKed.
    first=encode(1,20,bytes(range(44)));assert c.put(first,len(first));c.step();c.step();assert len(receive())==64
    following=encode(1,21,bytes(range(256)));assert c.put(following[:64],64);c.step()
    assert c.held()==64 and not c.can_put() and c.pending()
    assert receive()==b'';c.step();offset=64;reply=bytearray()
    for _ in range(1000):
        if offset<len(following):
            part=following[offset:offset+64]
            if c.put(part,len(part)):offset+=len(part)
        c.step();part=receive()
        if part is not None:reply.extend(part)
        if offset==len(following) and not c.pending():break
    assert bytes(reply)==encode(0x8001,21,u32(0)+bytes(range(256)))
    # A CDC session transition discards a partial request and an abandoned IN reply.
    assert c.put(b'U2C!',4);c.step();c.control(0);c.control(3);exchange(b'new session',30)
    request=encode(1,31,bytes(range(236)))
    for offset in range(0,len(request),64):
        part=request[offset:offset+64];assert c.put(part,len(part));c.step()
    c.step();assert c.pending();c.control(0);c.control(3);exchange(b'aborted IN recovered',32)
    for seq in range(100,200):c.control(0);c.control(3);exchange(b'reopen',seq)
print('PASS: actual C transport, packet/ZLP boundaries, OUT backpressure, queued request, aborted transfers and 100 CDC session resets')
