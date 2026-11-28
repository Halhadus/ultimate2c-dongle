#include "plugin.h"
#include "driver.h"
#include "flash/flash_mid1160c8.h"
static const struct lab_api *api;
void sleep_us(unsigned long us) { api->delay_us(us); }
uint32_t entry(struct lab_call *call) {
    api=call->api;
    if (call->capacity<16 || (api->abi!=1 && api->abi!=LAB_API_ABI)) return 0xe001;
    unsigned mid=flash_read_mid(),before=flash_read_status_mid1160c8(),after=before,result=1;
    if (mid!=0x1160c8) return 0xe002;
    if (call->arg==1) result=flash_unlock_mid1160c8();
    else if ((call->arg&~0x1cu)==0x100u) result=flash_lock_mid1160c8(call->arg&0x1c);
    else if (call->arg) return 0xe003;
    after=flash_read_status_mid1160c8(); unsigned values[]={mid,before,after,result};
    for (unsigned i=0;i<16;i++) call->data[i]=values[i/4]>>(8*(i%4));
    call->length=16; return result==1?0:0xe004;
}
