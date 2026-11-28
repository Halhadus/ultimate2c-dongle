#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if (!lab_ready(c,128)) return LAB_STATE;
    if (c->arg==0) {
        uint8_t a=reg_codec_clk_step,b=reg_codec_clk_mod;unsigned errors=0;
        for(unsigned i=1;i<=4;i++) { audio_set_codec_clk(i,2*i);errors+=(reg_codec_clk_step&127)!=i || reg_codec_clk_mod!=2*i; }
        reg_codec_clk_step=a;reg_codec_clk_mod=b;lab_word(c,0,errors);c->length=4;return errors?LAB_VERIFY:0;
    }
    unsigned rate=lab_arg(c,0,AUDIO_16K),us=lab_arg(c,1,10000);if(rate>=RATE_SIZE || us>100000) return LAB_RANGE;
    static signed short samples[64] __attribute__((aligned(16)));
    if (c->arg==10 || c->arg==11) {
        unsigned mode=reg_dfifo_mode,addr=reg_dfifo0_addr,size=reg_dfifo0_size,hi=reg_dfifo0_addHi;
        reg_dfifo0_addr=(unsigned)samples;reg_dfifo0_size=sizeof(samples)/16-1;reg_dfifo0_addHi=0x04;
        if(c->arg==10) audio_amic_init(rate);else { gpio_set_func(GPIO_PA0,AS_DMIC);gpio_set_func(GPIO_PA1,AS_DMIC);gpio_set_input_en(GPIO_PA0,1);audio_dmic_init(rate); }
        lab_wait(c,us);unsigned pointer=get_mic_wr_ptr();reg_dfifo_mode=0;audio_codec_and_pga_disable();
        for(unsigned i=0;i<sizeof(samples);i++) c->data[i]=((uint8_t *)samples)[i];c->length=sizeof(samples);
        reg_dfifo0_addr=addr;reg_dfifo0_size=size;reg_dfifo0_addHi=hi;reg_dfifo_mode=mode;return pointer?0:LAB_TIMEOUT;
    }
    if (c->arg==12) {
        unsigned pins=lab_arg(c,2,0);if(pins>1) return LAB_RANGE;
        for(unsigned i=0;i<64;i++) samples[i]=(i&8)?12000:-12000;
        unsigned mode=reg_dfifo_mode,addr=reg_dfifo0_addr,size=reg_dfifo0_size,hi=reg_dfifo0_addHi;
        reg_dfifo0_addr=(unsigned)samples;reg_dfifo0_size=sizeof(samples)/16-1;reg_dfifo0_addHi=0x04;
        audio_buff_init(rate);audio_set_sdm_output(pins,BUF_IN,rate,1);lab_wait(c,us);audio_set_sdm_output(pins,BUF_IN,rate,0);
        reg_dfifo_mode=0;reg_dfifo0_addr=addr;reg_dfifo0_size=size;reg_dfifo0_addHi=hi;reg_dfifo_mode=mode;c->length=0;return 0;
    }
    return LAB_BAD_OP;
}
