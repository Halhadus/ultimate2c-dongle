#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,32)) return LAB_STATE;
    unsigned before=c->api->tick();
    if(c->arg==0) rc_32k_cal();else if(c->arg==1) rc_24m_cal();else if(c->arg==2) rc_48m_cal();else return LAB_BAD_OP;
    lab_word(c,0,c->api->tick()-before);lab_word(c,1,reg_clk_sel);lab_word(c,2,pm_get_32k_tick());c->length=12;return 0;
}
