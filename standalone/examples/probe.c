#include "plugin.h"
unsigned int entry(struct lab_call *call) {
    volatile unsigned int *chip=(volatile unsigned int *)0x80007c;
    if (call->capacity>=8) {
        uint32_t value=*chip;
        for (unsigned i=0;i<4;i++) { call->data[i]=value>>(i*8); call->data[4+i]=call->api->clock_hz>>(i*8); }
        call->length=8;
    }
    return 0xc0de0000u | ((call->arg^0x55aau)&0xffffu);
}
