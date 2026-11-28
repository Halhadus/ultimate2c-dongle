#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if (!lab_ready(c,32) || c->length!=96 || c->arg>3) return LAB_LENGTH;
    unsigned m[8],x[8],y[8],z[8];
    for (unsigned i=0;i<8;i++) { m[i]=lab_arg(c,i,0);x[i]=lab_arg(c,8+i,0);y[i]=lab_arg(c,16+i,0); }
    if (!(m[0]&1) || !(m[7]&0x80000000u)) return LAB_RANGE;
    int status=c->arg==0?pke_mod_add(m,x,y,z,8):c->arg==1?pke_mod_sub(m,x,y,z,8):c->arg==2?pke_mod_mul(m,x,y,z,8):pke_mod_inv(m,x,z,8,valid_words_get(x,8));
    if (status) return (uint32_t)(0x100+status);
    for (unsigned i=0;i<8;i++) lab_word(c,i,z[i]);c->length=32;return 0;
}
