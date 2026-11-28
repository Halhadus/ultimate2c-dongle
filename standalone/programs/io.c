#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if (!lab_ready(c,32)) return LAB_STATE;
    unsigned errors=0;
    if (c->arg==0) {
        uint8_t cfg[7];uint32_t cycles[6];for(unsigned i=0;i<7;i++) cfg[i]=read_reg8(0x780+i);
        for(unsigned i=0;i<6;i++) cycles[i]=reg_pwm_cycle(i);
        reg_pwm_m_enable=0;
        for(unsigned i=0;i<6;i++) { pwm_set_cycle_and_duty(i,1000+i,250+i);errors+=reg_pwm_max(i)!=1000+i || reg_pwm_cmp(i)!=250+i; }
        const uint8_t modes[]={0,1,3,7,15};unsigned mode=reg_pwm0_mode;for(unsigned i=0;i<5;i++) { pwm_set_mode(PWM0_ID,modes[i]);errors+=reg_pwm0_mode!=modes[i]; }reg_pwm0_mode=mode;
        for(unsigned i=0;i<6;i++) reg_pwm_cycle(i)=cycles[i];for(unsigned i=2;i<7;i++) write_reg8(0x780+i,cfg[i]);reg_pwm_m_enable=cfg[0]|((unsigned)cfg[1]<<8);
    } else if (c->arg==1) {
        uint8_t cfg0=reg_il_cfg0,cfg1=reg_il_cfg1,run=reg_il_run;ir_learn_dis();
        for(unsigned i=0;i<4;i++) { ir_learn_set_mode(i);errors+=((reg_il_cfg0>>5)&3)!=i; }
        for(unsigned i=0;i<11;i++) { ir_learn_set_timeout(i);errors+=((reg_il_cfg1>>4)&15)!=i; }
        reg_il_cfg0=cfg0;reg_il_cfg1=cfg1;reg_il_run=run;
    } else if (c->arg==2) {
        uint8_t a=analog_read(0x0b),b=analog_read(0x0d);
        for(unsigned mode=0;mode<2;mode++) for(unsigned scale=0;scale<4;scale++) {
            lpc_set_input_ref(mode,LPC_NORMAL_REF_819MV);lpc_set_scaling_coeff(scale);
            errors+=((analog_read(0x0b)>>4)&3)!=scale;errors+=((analog_read(0x0d)>>7)&1)!=mode;
        }
        analog_write(0x0b,a);analog_write(0x0d,b);
    } else if (c->arg==3) {
        unsigned old[3]={reg_dfifo0_addr,reg_dfifo0_size,reg_dfifo0_addHi};
        uint8_t buffer[64] __attribute__((aligned(16)));
        reg_dfifo0_addr=(unsigned)buffer;reg_dfifo0_size=3;reg_dfifo0_addHi=0x04;
        errors+=reg_dfifo0_addr!=((unsigned)buffer&65535) || reg_dfifo0_size!=3;
        reg_dfifo0_addr=old[0];reg_dfifo0_size=old[1];reg_dfifo0_addHi=old[2];
    } else if (c->arg==10) {
        unsigned pin=lab_arg(c,0,0),us=lab_arg(c,1,10000);
        if (!pin || (pin&255)==0 || ((pin&255)&((pin&255)-1)) || pin>>8>4 || pin==GPIO_PA5 || pin==GPIO_PA6 || us>100000) return LAB_RANGE;
        unsigned func=reg_gpio_func(pin),oen=reg_gpio_oen(pin),out=reg_gpio_out(pin),ie=pin>>8==2?analog_read(areg_gpio_pc_ie):reg_gpio_ie(pin);
        BM_SET(reg_gpio_func(pin),pin&255);gpio_set_input_en(pin,1);gpio_set_output_en(pin,1);gpio_write(pin,0);lab_wait(c,us);unsigned low=gpio_read(pin);
        gpio_write(pin,1);lab_wait(c,us);unsigned high=gpio_read(pin);reg_gpio_out(pin)=out;reg_gpio_oen(pin)=oen;reg_gpio_func(pin)=func;
        if(pin>>8==2) analog_write(areg_gpio_pc_ie,ie);else reg_gpio_ie(pin)=ie;
        lab_word(c,0,low);lab_word(c,1,high);c->length=8;return 0;
    } else if (c->arg==11) {
        unsigned channel=lab_arg(c,0,0);if(channel<1 || channel>7) return LAB_RANGE;
        uint8_t old[4]={analog_read(6),analog_read(7),analog_read(11),analog_read(13)};
        lpc_set_input_chn(channel);lpc_set_input_ref(LPC_NORMAL,LPC_NORMAL_REF_819MV);lpc_set_scaling_coeff(LPC_SCALING_PER100);lpc_power_on();lab_wait(c,1000);
        unsigned value=lpc_get_result();analog_write(13,old[3]);analog_write(11,old[2]);analog_write(7,old[1]);analog_write(6,old[0]);
        lab_word(c,0,value);c->length=4;return 0;
    } else if (c->arg==12) {
        unsigned pin=lab_arg(c,0,0),us=lab_arg(c,1,100000);if (!pin || pin==GPIO_PA5 || pin==GPIO_PA6 || us>500000) return LAB_RANGE;
        uint8_t run=reg_il_run,cfg0=reg_il_cfg0,cfg1=reg_il_cfg1;ir_learn_dis();ir_learn_set_pin(pin);ir_learn_set_mode(RISING_EDGE_START_CNT);ir_learn_set_timeout(TICK_VALUE_4194303);ir_learn_en();lab_wait(c,us);
        unsigned high=ir_learn_get_high(),cycle=ir_learn_get_cycle();ir_learn_dis();reg_il_cfg0=cfg0;reg_il_cfg1=cfg1;reg_il_run=run;
        lab_word(c,0,high);lab_word(c,1,cycle);c->length=8;return cycle?0:LAB_TIMEOUT;
    } else return LAB_BAD_OP;
    lab_word(c,0,errors);c->length=4;return errors?LAB_VERIFY:0;
}
