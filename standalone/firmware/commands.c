#include "lab.h"
#include "lib/include/pke/pke.h"

extern uint8_t _start_bss_, _end_bss_, _start_data_, _end_data_, _bin_size_;
extern unsigned short adc_vbat_calib_vref;
static uint32_t tick_value(void) { return clock_time(); }
static struct lab_api api={LAB_API_ABI,24000000,tick_value,sleep_us,analog_read,analog_write,flash_read_data,lab_poll,lab_crc32,sizeof(struct lab_api),lab_service,lab_irq_attach,lab_watchdog};
static uint32_t clock_changed;
static int set_clock(unsigned mhz) {
    const uint8_t rates[]={4,6,8,12,16,24,32,48},values[]={0x4c,0x48,0x46,0x44,0x43,0x42,0x60,0x20};
    for (unsigned i=0;i<8;i++) if (mhz==rates[i]) {
        clock_init((SYS_CLK_TypeDef)values[i]); api.clock_hz=lab_clock_hz=mhz*1000000u;
        lab_watchdog(2000); clock_changed=clock_time(); return 0;
    }
    return LAB_RANGE;
}
void lab_clock_poll(void) { if (lab_clock_hz!=24000000 && clock_time_exceed(clock_changed,500000)) set_clock(24); }
static uint32_t words(uint8_t *out,const uint32_t *in,unsigned n) { for (unsigned i=0;i<n;i++) lab_put32(out+4*i,in[i]); return n*4; }
static int span(uint32_t address,unsigned n,uint32_t lo,uint32_t hi) { return address>=lo && address<=hi && n<=hi-address; }
int lab_service(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length) {
    if (n>LAB_MAX_DATA || (op>=OP_NATIVE_LOAD && op<=OP_NATIVE_INFO) || (op>=OP_UPDATE_BEGIN && op<=OP_UPDATE_FINISH) || op==OP_MEMTEST || op==OP_AES_DMA_ARENA) return LAB_BAD_OP;
    return lab_dispatch(op,in,n,out,length);
}

int lab_dispatch(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length) {
    uint32_t a=n>=4?lab_get32(in):0, b=n>=8?lab_get32(in+4):0; *length=0;
    if (lab_update_active && op!=OP_UPDATE_BEGIN && op!=OP_UPDATE_WRITE && op!=OP_UPDATE_FINISH && op!=OP_UPDATE_STATUS && op!=OP_INFO && op!=OP_FLASH_INFO && op!=OP_STATS && op!=OP_PING && op!=OP_REBOOT && op!=OP_FLASH_READ) return LAB_BUSY;
    if (op>=OP_RF_CONFIG && op<=OP_RF_TONE) return lab_radio(op,in,n,out,length);
    if ((op>=OP_FLASH_INFO && op<=OP_SCRATCH_WRITE) || (op>=OP_UPDATE_BEGIN && op<=OP_UPDATE_FINISH) || op==OP_UPDATE_STATUS) return lab_storage(op,in,n,out,length);
    if (op>=OP_NATIVE_LOAD && op<=OP_NATIVE_INFO) return lab_native(op,in,n,out,length,&api);
    switch (op) {
    case OP_PING:
        for (unsigned i=0;i<n;i++) out[i]=in[i]; *length=n; return 0;
    case OP_INFO: {
        uint32_t info[]={0x3142414c,7,read_reg32(0x7c),flash_read_mid(),lab_clock_hz,0x840000,32768,0x846000,4096,(uint32_t)&_bin_size_,(uint32_t)&_start_bss_,(uint32_t)&_end_bss_,0x6000,0x10000,0x1d000,0x248a8002};
        *length=words(out,info,sizeof(info)/4); return 0;
    }
    case OP_STATS: {
        uint32_t stats[]={clock_time(),lab_commands,lab_crc_errors,lab_usb_rx,lab_usb_tx,reg_dma_chn_en,reg_irq_src,lab_update_active};
        *length=words(out,stats,8); return 0;
    }
    case OP_REBOOT: lab_reboot_pending=1; return 0;
    case OP_READ:
        if (n!=8 || b>LAB_MAX_DATA || (!span(a,b,0x800000,0x810000) && !span(a,b,0x840000,0x848000))) return LAB_RANGE;
        for (unsigned i=0;i<b;i++) out[i]=*(volatile uint8_t *)(a+i); *length=b; return 0;
    case OP_WRITE:
        if (n<5 || (!span(a,n-4,0x800000,0x810000) && !span(a,n-4,0x846000,0x847000))) return LAB_RANGE;
        if (a>=0x846000) lab_native_invalidate(a,n-4);
        for (unsigned i=4;i<n;i++) *(volatile uint8_t *)(a+i-4)=in[i]; return 0;
    case OP_ANALOG_READ:
        if (n!=8 || a>255 || b>LAB_MAX_DATA || b>256-a) return LAB_RANGE;
        for (unsigned i=0;i<b;i++) out[i]=analog_read(a+i); *length=b; return 0;
    case OP_ANALOG_WRITE:
        if (n<5 || a>255 || n-4>256-a) return LAB_RANGE;
        for (unsigned i=4;i<n;i++) analog_write(a+i-4,in[i]); return 0;
    case OP_MEMTEST: {
        if (n!=8 || !a || a>4096 || b>4096-a) return LAB_RANGE;
        volatile uint8_t *p=LAB_ARENA+b; uint32_t errors=0,start=clock_time(); lab_native_invalidate(0x846000,4096);
        for (unsigned pass=0;pass<6;pass++) {
            for (unsigned i=0;i<a;i++) p[i]=pass==0?0:pass==1?255:pass==2?0x55:pass==3?0xaa:pass==4?(uint8_t)i:(uint8_t)~i;
            for (unsigned i=0;i<a;i++) { uint8_t expected=pass==0?0:pass==1?255:pass==2?0x55:pass==3?0xaa:pass==4?(uint8_t)i:(uint8_t)~i; errors+=p[i]!=expected; }
            wd_clear();
        }
        lab_put32(out,errors); lab_put32(out+4,clock_time()-start); *length=8; return errors?LAB_VERIFY:0;
    }
    case OP_BENCH: {
        if (n!=4 || a>1000000) return LAB_RANGE;
        volatile uint32_t x=0x12345678; uint32_t start=clock_time();
        for (unsigned i=0;i<a;i++) { x^=x<<13; x^=x>>17; x^=x<<5; if (!(i&1023)) wd_clear(); }
        lab_put32(out,x); lab_put32(out+4,clock_time()-start); *length=8; return 0;
    }
    case OP_DELAY: {
        if (n!=4 || a>100000) return LAB_RANGE; uint32_t start=clock_time(); sleep_us(a); lab_put32(out,clock_time()-start); *length=4; return 0;
    }
    case OP_CLOCK: {
        if (n!=4) return LAB_LENGTH;
        lab_radio_stop(); reg_dma_chn_en=0; int status=set_clock(a); if (status) return status;
        lab_put32(out,lab_clock_hz); *length=4; return 0;
    }
    case OP_CLOCK_RESULT: return n?LAB_LENGTH:lab_clock_result(out,length);
    case OP_CLOCK_PROBE: {
        if (n!=8 || !b || b>10000) return LAB_RANGE;
        lab_radio_stop(); reg_dma_chn_en=0; set_clock(24);
        return lab_clock_probe(a,b,out,length);
    }
    case OP_TIMER: {
        if (n!=8 || a>2 || b>100000) return LAB_RANGE;
        if (a==2 && (reg_tmr_ctrl&FLD_TMR_WD_EN)) return LAB_BUSY;
        uint32_t ctrl=reg_tmr_ctrl&0x00ffffffu,old_tick=reg_tmr_tick(a),old_capture=reg_tmr_capt(a),start=clock_time(),delta;
        reg_tmr_ctrl=ctrl&~(7u<<(a*3)); reg_tmr_tick(a)=0; reg_tmr_capt(a)=0xffffffffu; reg_tmr_sta=1u<<a;
        reg_tmr_ctrl=(ctrl&~(7u<<(a*3)))|(1u<<(a*3)); sleep_us(b); delta=reg_tmr_tick(a);
        reg_tmr_ctrl=ctrl&~(1u<<(a*3)); reg_tmr_tick(a)=old_tick; reg_tmr_capt(a)=old_capture; reg_tmr_sta=1u<<a; reg_tmr_ctrl=ctrl;
        lab_put32(out,delta); lab_put32(out+4,clock_time()-start); lab_put32(out+8,lab_clock_hz); *length=12; return 0;
    }
    case OP_PWM:
        if (n!=16 || a>5 || !b || b>lab_clock_hz || lab_clock_hz/b>256) return LAB_RANGE;
        if (lab_get32(in+8)>65535 || lab_get32(in+12)>lab_get32(in+8)) return LAB_RANGE;
        pwm_set_clk(lab_clock_hz,b); pwm_set_mode(a,PWM_NORMAL_MODE); pwm_set_cycle(a,lab_get32(in+8)); pwm_set_cmp(a,lab_get32(in+12));
        if (lab_get32(in+8)) pwm_start(a); else pwm_stop(a);
        lab_put32(out,reg_pwm_clk); lab_put32(out+4,reg_pwm_max(a)); lab_put32(out+8,reg_pwm_cmp(a)); *length=12; return 0;
    case OP_GPIO:
        for (unsigned i=0;i<40;i++) out[i]=read_reg8(0x580+i); *length=40; return 0;
    case OP_POWER: {
        if (n!=4 || !a || a>10000) return LAB_RANGE;
        uint32_t start=clock_time(); cpu_stall_wakeup_by_timer0(a*(lab_clock_hz/1000000)); irq_disable(); lab_put32(out,clock_time()-start); *length=4; return 0;
    }
    case OP_POWER_CONFIG:
        if(n!=8 || !a || (a&~7u) || b>1) return LAB_RANGE;
        pm_set_suspend_power_cfg(a,b);return 0;
    case OP_AES:
        if (n!=36 || a>1) return LAB_LENGTH;
        if (a) aes_decrypt((uint8_t *)in+4,(uint8_t *)in+20,out); else aes_encrypt((uint8_t *)in+4,(uint8_t *)in+20,out);
        *length=16; return 0;
    case OP_AES_DMA: {
        _attribute_aligned_(16) uint8_t source[144],target[144];
        if (n<36 || a>1 || (n-20)%16 || n-20>128) return LAB_LENGTH;
        for (unsigned i=20;i<n;i++) source[i-20]=in[i];
        int status=lab_aes_dma(a,in+4,source,target,n-20,sizeof(source)); if (status) return status;
        for (unsigned i=20;i<n;i++) out[i-20]=target[i-20]; *length=n-20; return 0;
    }
    case OP_RANDOM:
        if (n!=4 || !a || a>LAB_MAX_DATA || a%4) return LAB_RANGE;
        random_generator_init(); for (unsigned i=0;i<a;i+=4) lab_put32(out+i,rand()); *length=a; return 0;
    case OP_AES_DMA_ARENA: {
        if (n!=24 || a>1 || !b || b>2032 || b%16) return LAB_RANGE;
        lab_native_invalidate(0x846000,4096); unsigned start=clock_time();
        int status=lab_aes_dma(a,in+8,LAB_ARENA,LAB_ARENA+2048,b,2048); if (status) return status;
        lab_put32(out,lab_crc32(LAB_ARENA+2048,b)); lab_put32(out+4,clock_time()-start); *length=8; return 0;
    }
    case OP_ADC: {
        if (n!=4 || a>1) return LAB_RANGE; lab_radio_stop(); adc_init();
        if (a) adc_temp_init(); else adc_vbat_channel_init();
        adc_power_on_sar_adc(1); sleep_us(200); uint32_t value=a?(uint32_t)(int32_t)adc_temp_result():adc_sample_and_get_result(); adc_power_on_sar_adc(0);
        lab_put32(out,value); lab_put32(out+4,adc_vbat_calib_vref); *length=8; return 0;
    }
    case OP_PKE: {
        unsigned modulus[8],x[8],y[8],z[8];
        if (n!=100 || a>1) return LAB_LENGTH;
        for (unsigned i=0;i<8;i++) { modulus[i]=lab_get32(in+4+4*i); x[i]=lab_get32(in+36+4*i); y[i]=lab_get32(in+68+4*i); }
        if (!(modulus[0]&1) || !(modulus[7]&0x80000000u)) return LAB_RANGE;
        int status=a?pke_mod_sub(modulus,x,y,z,8):pke_mod_add(modulus,x,y,z,8);
        if (status) return LAB_VERIFY;
        *length=words(out,z,8); return 0;
    }
    case OP_WATCHDOG:
        if (n!=8 || (a && (a<100 || a>5000)) || b>1) return LAB_RANGE;
        lab_watchdog(a); if (b) for (;;) {} return 0;
    default: return LAB_BAD_OP;
    }
}
