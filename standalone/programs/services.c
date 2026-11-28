#include "runtime.h"
static unsigned sequence;
static volatile unsigned interrupts;
static unsigned timer_index;
static void timer_irq(uint32_t pending) {
    if (pending&(1u<<timer_index)) { reg_tmr_sta=1u<<timer_index; interrupts++; }
    reg_irq_src=pending;
}
uint32_t entry(struct lab_call *c) {
    if (!lab_ready(c,32)) return LAB_STATE;
    if (c->arg==0) {
        uint8_t out[256]; unsigned size=0; int status=c->api->request(OP_INFO,0,0,out,&size);
        if (status || size!=64) return LAB_VERIFY;
        lab_word(c,0,c->api->abi);lab_word(c,1,c->api->size);lab_word(c,2,c->api->clock_hz);
        lab_word(c,3,c->api->crc32((const uint8_t *)"123456789",9));c->length=16;return 0;
    }
    if (c->arg==1) { lab_word(c,0,++sequence);c->length=4;return 0; }
    if (c->arg==2) {
        timer_index=lab_arg(c,0,0);if(timer_index>2) return LAB_RANGE;
        if(timer_index==2) c->api->watchdog(0);
        unsigned shift=timer_index*3,ctrl=reg_tmr_ctrl&0x00ffffffu,tick=reg_tmr_tick(timer_index),cap=reg_tmr_capt(timer_index);interrupts=0;
        reg_tmr_ctrl&=~(7u<<shift);reg_tmr_tick(timer_index)=0;reg_tmr_capt(timer_index)=c->api->clock_hz/1000;reg_tmr_sta=1u<<timer_index;
        c->api->irq_attach(timer_irq,1u<<timer_index);reg_tmr_ctrl|=1u<<shift;
        if(timer_index==2) { unsigned start=c->api->tick();while(!clock_time_exceed(start,10000)) {} }else lab_wait(c,10000);
        c->api->irq_attach(0,0);reg_tmr_ctrl&=~(1u<<shift);reg_tmr_tick(timer_index)=tick;reg_tmr_capt(timer_index)=cap;reg_tmr_sta=1u<<timer_index;reg_tmr_ctrl=ctrl;
        lab_word(c,0,interrupts);c->length=4;return interrupts?0:LAB_VERIFY;
    }
    return LAB_BAD_OP;
}
