#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,32)) return LAB_STATE;
    if(c->arg==0) {
        unsigned access=lab_arg(c,0,0x1234),wide=rf_access_code_16to32(access),back=rf_access_code_32to16(wide);
        lab_word(c,0,wide);lab_word(c,1,back);c->length=8;return back==(access&65535)?0:LAB_VERIFY;
    }
    if(c->arg==1) {
        uint8_t code[4],expected[4]={0xd6,0xbe,0x89,0x8e};rf_acc_len_set(4);rf_acc_code_set(0,expected);rf_acc_code_get(0,code);
        unsigned errors=0;for(unsigned i=0;i<4;i++) errors+=code[i]!=expected[i];
        lab_word(c,0,errors);c->length=4;return errors?LAB_VERIFY:0;
    }
    if(c->arg==2) {
        unsigned errors=0;for(unsigned i=0;i<4;i++) { rf_tx_acc_code_select(i);rf_rx_acc_code_enable(1u<<i); }
        rf_tx_acc_code_select(0);rf_rx_acc_code_enable(1);lab_word(c,0,errors);c->length=4;return 0;
    }
    return LAB_BAD_OP;
}
