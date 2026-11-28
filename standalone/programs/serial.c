#include "runtime.h"
#ifndef SERIAL_OPERATION
#define SERIAL_OPERATION 0
#endif
uint32_t entry(struct lab_call *c) {
    if (!lab_ready(c,128)) return LAB_STATE;
    uint8_t spi[3]={reg_spi_ctrl,reg_spi_sp,reg_spi_inv_clk},clk=reg_clk_en0;unsigned errors=0;
    if (SERIAL_OPERATION==0 && c->arg==0) {
        for(unsigned i=0;i<4;i++) { spi_master_init(SPI_CLK_1M,i);errors+=(reg_spi_inv_clk&3)!=i || (reg_spi_sp&127)!=SPI_CLK_1M; }
        reg_spi_ctrl=spi[0];reg_spi_sp=spi[1];reg_spi_inv_clk=spi[2];reg_clk_en0=clk;
    } else if (SERIAL_OPERATION==1 && c->arg==1) {
        uint8_t speed=reg_i2c_speed,id=reg_i2c_id,mode=reg_i2c_mode;
        i2c_master_init(0x50,60);errors+=reg_i2c_id!=0x50 || reg_i2c_speed!=60;
        reg_i2c_speed=speed;reg_i2c_id=id;reg_i2c_mode=mode;reg_spi_sp=spi[1];reg_clk_en0=clk;
    } else if (SERIAL_OPERATION==2 && c->arg==2) {
        uint8_t old[8];for(unsigned i=0;i<8;i++) old[i]=read_reg8(0x94+i);
        for(unsigned i=0;i<3;i++) { uart_init_baudrate(115200,c->api->clock_hz,i,STOP_BIT_ONE);errors+=(reg_uart_clk_div&0x7fff)==0; }
        unsigned divider=reg_uart_clk_div;for(unsigned i=0;i<8;i++) write_reg8(0x94+i,old[i]);reg_clk_en0=clk;
        lab_word(c,0,divider);c->length=4;return divider?0:LAB_VERIFY;
    } else if (SERIAL_OPERATION==10 && c->arg==10) {
        unsigned tx=lab_arg(c,0,0),rx=lab_arg(c,1,0),baud=lab_arg(c,2,115200),timeout=lab_arg(c,3,100000);
        if (!tx || !rx || tx==GPIO_PA5 || tx==GPIO_PA6 || rx==GPIO_PA5 || rx==GPIO_PA6 || !baud || baud>1000000 || timeout>500000 || c->length<17 || c->length>80) return LAB_RANGE;
        unsigned size=c->length-16;uint8_t sent[64],got[64];for(unsigned i=0;i<size;i++) sent[i]=c->data[16+i];
        uart_reset();uart_gpio_set(tx,rx);uart_init_baudrate(baud,c->api->clock_hz,PARITY_NONE,STOP_BIT_ONE);uart_dma_enable(0,0);uart_irq_enable(0,0);uart_ndma_clear_tx_index();uart_ndma_clear_rx_index();
        unsigned received=0,start=c->api->tick();
        for(unsigned i=0;i<size;i++) {
            uart_send_byte(sent[i]);
            while(!(reg_uart_buf_cnt&15) && !clock_time_exceed(start,timeout)) c->api->poll();
            if (!(reg_uart_buf_cnt&15)) break;got[received++]=uart_ndma_read_byte();
        }
        uart_dma_enable(0,0);reg_clk_en0=clk;
        for(unsigned i=0;i<received;i++) c->data[i]=got[i];c->length=received;return received==size?0:LAB_TIMEOUT;
    } else if (SERIAL_OPERATION==11 && c->arg==11) {
        unsigned sclk=lab_arg(c,0,0),cs=lab_arg(c,1,0),sdo=lab_arg(c,2,0),sdi=lab_arg(c,3,0);
        if(c->length<17 || c->length>80 || !sclk || !cs || !sdo || !sdi) return LAB_RANGE;
        unsigned size=c->length-16;uint8_t got[64];spi_master_gpio_set(sclk,cs,sdo,sdi);spi_master_init(SPI_CLK_200K,SPI_MODE0);gpio_write(cs,0);
        for(unsigned i=0;i<size;i++) { reg_spi_data=c->data[16+i];unsigned start=c->api->tick();while(reg_spi_ctrl&FLD_SPI_BUSY) { if(clock_time_exceed(start,10000)) {gpio_write(cs,1);return LAB_TIMEOUT;}c->api->poll(); }got[i]=reg_spi_data; }
        gpio_write(cs,1);reg_spi_ctrl=spi[0];reg_spi_sp=spi[1];reg_spi_inv_clk=spi[2];reg_clk_en0=clk;
        for(unsigned i=0;i<size;i++) c->data[i]=got[i];c->length=size;return 0;
    } else if (SERIAL_OPERATION==12 && c->arg==12) {
        unsigned sda=lab_arg(c,0,0),scl=lab_arg(c,1,0),id=lab_arg(c,2,0),address=lab_arg(c,3,0),size=lab_arg(c,4,16);
        if(c->length!=20 || !sda || !scl || id>254 || !size || size>128) return LAB_RANGE;
        i2c_gpio_set(sda,scl);i2c_master_init(id,60);c->api->watchdog(500);i2c_read_series(address,1,c->data,size);c->api->watchdog(2000);c->length=size;return 0;
    } else return LAB_BAD_OP;
    lab_word(c,0,errors);c->length=4;return errors?LAB_VERIFY:0;
}
