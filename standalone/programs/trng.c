#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if (!lab_ready(c,16)) return LAB_STATE;
    unsigned count=lab_arg(c,0,224),timeout=lab_arg(c,1,100000);
    if (!count || count%4 || count>c->capacity-12 || !timeout || timeout>500000) return LAB_RANGE;
    uint8_t rst=read_reg8(0x62),clk=read_reg8(0x65),control=read_reg8(0x4400);
    uint32_t fifo=read_reg32(0x4404),start=c->api->tick(),status=0;unsigned done=0;
    write_reg8(0x62,rst&~8);write_reg8(0x65,clk|8);
    write_reg8(0x4400,0x1e);write_reg32(0x4404,0);write_reg8(0x4400,0x1f);
    while (done<count) {
        status=read_reg32(0x4408);
        if (status&1) { lab_word(c,3+done/4,read_reg32(0x440c));done+=4; }
        else { if (clock_time_exceed(start,timeout)) break;c->api->poll(); }
    }
    unsigned ticks=c->api->tick()-start;
    write_reg8(0x4400,0x1e);write_reg32(0x4404,fifo);write_reg8(0x4400,control);write_reg8(0x65,clk);write_reg8(0x62,rst);
    lab_word(c,0,done);lab_word(c,1,ticks);lab_word(c,2,status);c->length=12+done;return done==count?0:LAB_TIMEOUT;
}
