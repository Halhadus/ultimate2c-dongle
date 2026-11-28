#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if (!lab_ready(c,32)) return LAB_STATE;
    unsigned a=lab_arg(c,0,0),b=lab_arg(c,1,1),timeout=lab_arg(c,2,100000);
    if (timeout>500000) return LAB_RANGE;
    if (c->arg==0) {
        uint8_t old[8];for (unsigned i=0;i<8;i++) old[i]=read_reg8(0xd0+i);
        unsigned errors=0;
        for (unsigned mode=0;mode<2;mode++) for (unsigned filter=0;filter<8;filter++) {
            qdec_set_mode(mode);qdec_set_debouncing(filter);qdec_set_pin(PA2A,PA3B);
            errors+=(reg_qdec_mode&1)!=mode;errors+=(reg_qdec_dbntime&7)!=filter;
            errors+=reg_qdec_channel_a!=PA2A || reg_qdec_channel_b!=PA3B;
        }
        for (unsigned i=1;i<8;i++) write_reg8(0xd0+i,old[i]);lab_word(c,0,errors);c->length=4;return errors?LAB_VERIFY:0;
    }
    if (c->arg==1) {
        uint8_t old=analog_read(0x16),match=analog_read(0x17);unsigned errors=0;
        for (unsigned i=0;i<4;i++) { analog_write(0x16,(old&0xe0)|(1u<<i));errors+=(analog_read(0x16)&31)!=(1u<<i); }
        analog_write(0x17,(match&0xf0)|5);errors+=(analog_read(0x17)&15)!=5;
        analog_write(0x17,match);analog_write(0x16,old);lab_word(c,0,errors);c->length=4;return errors?LAB_VERIFY:0;
    }
    if (c->arg==2) {
        if (a>3) return LAB_RANGE;
        uint8_t old=analog_read(0x16),data[5];mdec_reset();mdec_init(a);unsigned start=c->api->tick(),ok=0;
        do { ok=mdec_read_dat(data);if(ok) break;c->api->poll(); } while (!clock_time_exceed(start,timeout));
        analog_write(0x16,old);for (unsigned i=0;i<5;i++) c->data[i]=data[i];c->length=5;return ok?0:LAB_TIMEOUT;
    }
    if (c->arg==3) {
        if (a>7 || b>7 || a==b) return LAB_RANGE;
        const unsigned pins[]={GPIO_PA2,GPIO_PA3,GPIO_PB6,GPIO_PB7,GPIO_PC2,GPIO_PC3,GPIO_PD6,GPIO_PD7};
        gpio_set_func(pins[a],AS_GPIO);gpio_set_func(pins[b],AS_GPIO);gpio_set_output_en(pins[a],0);gpio_set_output_en(pins[b],0);gpio_set_input_en(pins[a],1);gpio_set_input_en(pins[b],1);
        unsigned clk=reg_clk_en0;uint8_t old[8];for (unsigned i=0;i<8;i++) old[i]=read_reg8(0xd0+i);
        qdec_clk_en();qdec_set_pin(a,b);qdec_set_mode(DOUBLE_ACCURACY_MODE);qdec_set_debouncing(0);
        qdec_get_count_value();lab_wait(c,timeout);int count=qdec_get_count_value();
        for (unsigned i=1;i<8;i++) write_reg8(0xd0+i,old[i]);reg_clk_en0=clk;lab_word(c,0,count);c->length=4;return count?0:LAB_VERIFY;
    }
    return LAB_BAD_OP;
}
