#include "lab.h"
#ifndef LAB_ENTRY
#define LAB_ENTRY ((uint32_t (*)(struct lab_call *))0x6001)
#endif
static unsigned image_size,image_crc,verified;
void lab_native_invalidate(unsigned address,unsigned size) {
    if (size && address<0x846000+image_size && address+size>0x846000) image_size=verified=0;
}
int lab_native(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length,const struct lab_api *api) {
    unsigned a=n>=4?lab_get32(in):0;*length=0;
    if(op==OP_NATIVE_LOAD) {
        if(n<5 || a>4096 || n-4>4096-a || (a && a!=image_size)) return LAB_RANGE;
        if(!a) image_size=0;verified=0;
        for(unsigned i=4;i<n;i++) LAB_ARENA[a+i-4]=in[i];image_size=a+n-4;
        lab_put32(out,image_size);*length=4;return 0;
    }
    if(op==OP_NATIVE_INFO) {
        lab_put32(out,0x6000);lab_put32(out+4,0x846000);lab_put32(out+8,4096);lab_put32(out+12,image_size);*length=16;return 0;
    }
    if(op!=OP_NATIVE_CALL) return LAB_BAD_OP;
    if(n<12 || a!=image_size || a<4) return LAB_VERIFY;
    /* Verify the upload once; later calls may legitimately change .data and BSS. */
    if(!verified) { image_crc=lab_crc32(LAB_ARENA,a);verified=1; }
    if(lab_get32(in+4)!=image_crc) return LAB_VERIFY;
    for(unsigned i=12;i<n;i++) out[8+i-12]=in[i];
    struct lab_call call={api,lab_get32(in+8),out+8,n-12,LAB_MAX_DATA-8};
    unsigned enabled=irq_disable(),mask=reg_irq_mask;uint32_t start=clock_time(),value=LAB_ENTRY(&call);
    irq_disable();lab_irq_callback=0;reg_irq_mask=mask;irq_restore(enabled);lab_watchdog(2000);
    if(call.length>LAB_MAX_DATA-8) return LAB_RANGE;
    lab_put32(out,value);lab_put32(out+4,clock_time()-start);*length=8+call.length;return 0;
}
