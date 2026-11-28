#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,16)) return LAB_STATE;
    lab_word(c,0,pmParam.wakeup_src);lab_word(c,1,pmParam.is_deepretn_back);lab_word(c,2,pmParam.is_pad_wakeup);lab_word(c,3,analog_read(0x44));c->length=16;return 0;
}
