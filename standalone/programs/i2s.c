#include "runtime.h"
#ifndef I2S_TX
#define I2S_TX 0
#endif
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,128)) return LAB_STATE;
    if(c->arg==0) {
        unsigned step=reg_i2s_step,mod=reg_i2s_mod,errors=0;
        for(unsigned i=1;i<5;i++) { audio_set_i2s_clk(i,24);errors+=(reg_i2s_step&127)!=i || reg_i2s_mod!=24; }
        reg_i2s_step=step;reg_i2s_mod=mod;lab_word(c,0,errors);c->length=4;return errors?LAB_VERIFY:0;
    }
    unsigned us=lab_arg(c,0,10000);if(us>100000 || c->arg!=10) return LAB_RANGE;
    static short samples[64] __attribute__((aligned(16)));
    unsigned addr=reg_dfifo0_addr,size=reg_dfifo0_size,high=reg_dfifo0_addHi,mode=reg_dfifo_mode,ctrl=reg_audio_ctrl,pwm=reg_pwm0_enable,cycle=reg_pwm_cycle(0);
    reg_dfifo0_addr=(unsigned)samples;reg_dfifo0_size=sizeof(samples)/16-1;reg_dfifo0_addHi=4;
#if I2S_TX
    for(unsigned i=0;i<64;i++) samples[i]=(i&8)?12000:-12000;
    audio_buff_init(AUDIO_16K);audio_set_i2s_output(BUF_IN,AUDIO_16K);lab_wait(c,us);c->length=0;
#else
    audio_i2s_init();lab_wait(c,us);for(unsigned i=0;i<sizeof(samples);i++) c->data[i]=((uint8_t *)samples)[i];c->length=sizeof(samples);
#endif
    reg_dfifo_mode=0;reg_audio_ctrl=ctrl;reg_dfifo0_addr=addr;reg_dfifo0_size=size;reg_dfifo0_addHi=high;reg_dfifo_mode=mode;reg_pwm_cycle(0)=cycle;reg_pwm0_enable=pwm;return 0;
}
