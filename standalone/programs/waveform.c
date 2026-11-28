#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,c->arg==2?28:16)) return LAB_STATE;
    unsigned enable=reg_pwm_m_enable,clk=reg_pwm_clk,mode=reg_pwm0_mode,cycle0=reg_pwm_cycle(0),cycle1=reg_pwm_cycle(1),mask=reg_pwm_irq_mask,clk0=reg_clk_en0,clk1=reg_clk_en1;
    reg_clk_en0|=FLD_CLK0_PWM_EN|0x40;reg_clk_en1|=FLD_CLK1_DMA_EN;
    reg_pwm_m_enable=0;pwm_set_clk(c->api->clock_hz,1000000);pwm_set_cycle_and_duty(0,100,50);pwm_set_cycle_and_duty(1,1000,500);
    unsigned status=0;
    if(c->arg==0) {
        pwm_clear_interrupt_status(PWM_IRQ_PWM1_FRAME);pwm_set_interrupt_enable(PWM_IRQ_PWM1_FRAME);pwm_set_mode(PWM1_ID,PWM_NORMAL_MODE);pwm_start(PWM1_ID);
        unsigned start=c->api->tick();while(!(status=pwm_get_interrupt_status(PWM_IRQ_PWM1_FRAME)) && !clock_time_exceed(start,20000)) c->api->poll();pwm_stop(PWM1_ID);
    } else if(c->arg==1) {
        unsigned old_dma=reg_dma_chn_en,old_ready=reg_dma_tx_rdy0,addr=reg_dma_pwm_addr,size=reg_dma7_size,high=reg_dma7_addrHi,dmode=reg_dma_pwm_mode;
        uint32_t data[5] __attribute__((aligned(16)));data[0]=8;
        uint16_t *wave=(uint16_t *)(data+1);for(unsigned i=0;i<4;i++) wave[i]=pwm_config_dma_fifo_waveform(i&1,PWM0_PULSE_NORMAL,4);
        pwm_set_mode(PWM0_ID,PWM_IR_DMA_FIFO_MODE);pwm_ir_fifo_clr_data();pwm_clear_interrupt_status(PWM_IRQ_PWM0_IR_DMA_FIFO_DONE);pwm_set_interrupt_enable(PWM_IRQ_PWM0_IR_DMA_FIFO_DONE);pwm_set_dma_address(data);pwm_start_dma_ir_sending();pwm_start(PWM0_ID);
        unsigned start=c->api->tick();while(!(status=pwm_get_interrupt_status(PWM_IRQ_PWM0_IR_DMA_FIFO_DONE)) && !clock_time_exceed(start,50000)) c->api->poll();
        pwm_stop(PWM0_ID);reg_dma_chn_en=old_dma;reg_dma_tx_rdy0=old_ready;reg_dma_pwm_addr=addr;reg_dma7_size=size;reg_dma7_addrHi=high;reg_dma_pwm_mode=dmode;pwm_ir_fifo_clr_data();
    } else if(c->arg==2) {
        unsigned run=reg_il_run,cfg0=reg_il_cfg0,cfg1=reg_il_cfg1,imask=reg_il_mask_0,rst=reg_rst0,irqmask=reg_irq_mask;
        unsigned level=!!gpio_read(GPIO_PA0),selected=level?IL_EN_HIGH_STATUS_START_CNT:IL_EN_LOW_STATUS_START_CNT;
        reg_rst0&=~0x40;ir_learn_dis();reg_il_cfg0&=~FLD_IL_INPUT_SEL;
        ir_learn_set_mode(selected);ir_learn_set_timeout(TICK_VALUE_16383);ir_learn_set_irq_mask(TIMEOUT_IRQ);ir_learn_clr_irq_status(TIMEOUT_IRQ);reg_irq_mask|=FLD_IRQ_IR_LEARN_EN;ir_learn_en();
        unsigned start=c->api->tick();while(!(status=ir_learn_get_irq_status(TIMEOUT_IRQ)) && !clock_time_exceed(start,20000)) c->api->poll();
        lab_word(c,1,level);lab_word(c,2,selected);lab_word(c,3,reg_il_cnt_low|((unsigned)reg_il_cnt_high<<8));lab_word(c,4,reg_il_high_0);lab_word(c,5,reg_il_cycle_0);lab_word(c,6,reg_il_run|((unsigned)reg_il_cfg0<<8)|((unsigned)reg_il_cfg1<<16)|((unsigned)reg_il_mask_1<<24));
        ir_learn_dis();reg_irq_mask=irqmask;reg_il_mask_0=imask;reg_il_cfg0=cfg0;reg_il_cfg1=cfg1;reg_il_run=run;reg_rst0=rst;
    }
    reg_pwm_m_enable=0;reg_pwm_cycle(0)=cycle0;reg_pwm_cycle(1)=cycle1;reg_pwm0_mode=mode;reg_pwm_clk=clk;reg_pwm_irq_mask=mask;reg_pwm_m_enable=enable;
    reg_clk_en1=clk1;reg_clk_en0=clk0;
    lab_word(c,0,status);c->length=c->arg==2?28:4;return status?0:LAB_TIMEOUT;
}
