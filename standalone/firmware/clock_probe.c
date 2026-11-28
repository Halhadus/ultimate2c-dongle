#include "lab.h"

static uint32_t probe_generation,probe_state,probe_result[8];
int lab_clock_result(uint8_t *out,unsigned *length) {
    lab_put32(out,probe_generation);lab_put32(out+4,probe_state);
    for (unsigned i=0;i<8;i++) lab_put32(out+8+4*i,probe_result[i]);
    *length=40;return 0;
}

int lab_clock_probe(unsigned mhz,unsigned loops,uint8_t *out,unsigned *length) {
    const uint8_t rates[]={4,6,8,12,16,24,32,48},values[]={0x4c,0x48,0x46,0x44,0x43,0x42,0x60,0x20};
    unsigned selected=0;
    for (unsigned i=0;i<8;i++) if (mhz==rates[i]) selected=values[i];
    if (!selected || !loops || loops>10000) return LAB_RANGE;
    probe_generation++;probe_state=1;
    uint32_t ctrl=reg_tmr_ctrl&0x00ffffffu,tick=reg_tmr0_tick,capt=reg_tmr0_capt;
    wd_clear(); wd_set_interval_ms(500,4000); wd_start();
    reg_tmr_ctrl&=~7u; reg_tmr0_tick=0; reg_tmr0_capt=0xffffffffu; reg_tmr_sta=1; reg_tmr_ctrl|=1;
    uint32_t x=0x12345678,start=clock_time(); unsigned count=loops;
    asm volatile("" : "+r"(x), "+r"(count) :: "memory");
    reg_clk_sel=selected;
    asm volatile("" : "+r"(x), "+r"(count) :: "memory");
    while (count--) { x^=x<<13; x^=x>>17; x^=x<<5; }
    asm volatile("" : "+r"(x) :: "memory");
    reg_clk_sel=SYS_CLK_24M_Crystal;
    uint32_t elapsed=clock_time()-start,counter=reg_tmr0_tick;
    reg_tmr_ctrl&=~1u; reg_tmr0_tick=tick; reg_tmr0_capt=capt; reg_tmr_sta=1; reg_tmr_ctrl=ctrl;
    lab_watchdog(2000);
    uint32_t result[]={mhz*1000000u,elapsed,counter,x,selected,24000000,reg_clk_sel,loops};
    for (unsigned i=0;i<8;i++) { probe_result[i]=result[i];lab_put32(out+4*i,result[i]); }
    probe_state=2;
    *length=32; return 0;
}
