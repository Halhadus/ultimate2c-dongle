#include "runtime.h"
#include "lib/include/pke/x25519.h"
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,32)) return LAB_STATE;
    if(c->arg>1 || c->length!=(c->arg?64:32)) return LAB_LENGTH;
    uint8_t out[32];int status=c->arg?x25519_compute_key(c->data,c->data+32,out,32,0):x25519_get_pubkey_from_prikey(c->data,out);
    if(status) return 0x100+status;for(unsigned i=0;i<32;i++) c->data[i]=out[i];c->length=32;return 0;
}
