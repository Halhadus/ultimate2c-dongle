#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,16)) return LAB_STATE;
    uint8_t old[12],clk=reg_clk_en0,en=reg_dma_chn_en,ready=reg_dma_tx_rdy0;
    for(unsigned i=0;i<8;i++) old[i]=read_reg8(0x94+i);for(unsigned i=0;i<4;i++) old[8+i]=read_reg8(0xc04+i);
    unsigned high=reg_dma1_addrHi;uint32_t data[8] __attribute__((aligned(16)));data[0]=16;for(unsigned i=1;i<8;i++) data[i]=0x12345678u+i;
    reg_clk_en0|=FLD_CLK0_UART_EN;
    uart_init_baudrate(115200,c->api->clock_hz,PARITY_NONE,STOP_BIT_ONE);uart_dma_enable(0,1);uart_clr_tx_done();uart_send_dma((uint8_t *)data);
    unsigned start=c->api->tick(),done=0;while(!(done=!uart_tx_is_busy()) && !clock_time_exceed(start,50000)) c->api->poll();
    reg_dma_chn_en=en;reg_dma_tx_rdy0=ready;for(unsigned i=0;i<4;i++) write_reg8(0xc04+i,old[8+i]);reg_dma1_addrHi=high;
    for(unsigned i=0;i<8;i++) write_reg8(0x94+i,old[i]);reg_clk_en0=clk;
    lab_word(c,0,done);lab_word(c,1,c->api->tick()-start);c->length=8;return done?0:LAB_TIMEOUT;
}
