#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,64)) return LAB_STATE;
    if(c->arg==0) {
        uint8_t old=reg_7816_clk_div;unsigned errors=0;
        const unsigned div[]={6,4,2};for(unsigned i=0;i<3;i++) { s7816_set_clk(div[i]);errors+=((reg_7816_clk_div>>4)&7)!=div[i]; }
        reg_7816_clk_div=old;lab_word(c,0,errors);c->length=4;return errors?LAB_VERIFY:0;
    }
    if(c->arg==10) {
        unsigned rst=lab_arg(c,0,0),vcc=lab_arg(c,1,0),trx=lab_arg(c,2,99);
        if(!rst || !vcc || trx>3) return LAB_RANGE;
        s7816_set_pin(rst,vcc,S7817_CLK_PA1,trx);s7816_init(S7816_4MHZ,372,1);uart_dma_enable(0,0);uart_ndma_clear_rx_index();s7816_coldreset();
        unsigned start=c->api->tick(),size=0;
        while(!clock_time_exceed(start,100000) && size<64) { if(reg_uart_buf_cnt&15) c->data[size++]=uart_ndma_read_byte();else c->api->poll(); }
        s7816_release_trig();c->length=size;return size?0:LAB_TIMEOUT;
    }
    return LAB_BAD_OP;
}
