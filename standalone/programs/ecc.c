#include "runtime.h"
#include "lib/include/pke/ecdh.h"
#ifndef ECC_OPERATION
#define ECC_OPERATION 0
#endif
uint32_t entry(struct lab_call *c) {
    if (!lab_ready(c,128)) return LAB_STATE;
    unsigned char output[128];int status;
#if ECC_OPERATION == 0
    if (c->length!=96) return LAB_LENGTH;
    unsigned k[8],x[8],y[8];for (unsigned i=0;i<8;i++) { k[i]=lab_arg(c,i,0);x[i]=lab_arg(c,8+i,0);y[i]=lab_arg(c,16+i,0); }
    unsigned qx[8],qy[8];status=pke_eccp_point_mul(secp256r1,k,x,y,qx,qy);
    if (!status) { for (unsigned i=0;i<8;i++) { lab_word(c,i,qx[i]);lab_word(c,8+i,qy[i]); }c->length=64; }
#elif ECC_OPERATION == 1
    if (c->length!=96) return LAB_LENGTH;
    status=ecdh_compute_key(secp256r1,c->data,c->data+32,output,32,0);
    if (!status) { for (unsigned i=0;i<32;i++) c->data[i]=output[i];c->length=32; }
#elif ECC_OPERATION == 2
    if (c->length!=128) return LAB_LENGTH;
    unsigned x[8],y[8],u[8],v[8],qx[8],qy[8];
    for(unsigned i=0;i<8;i++) { x[i]=lab_arg(c,i,0);y[i]=lab_arg(c,8+i,0);u[i]=lab_arg(c,16+i,0);v[i]=lab_arg(c,24+i,0); }
    status=pke_eccp_point_add(secp256r1,x,y,u,v,qx,qy);
    if(!status) { for(unsigned i=0;i<8;i++) { lab_word(c,i,qx[i]);lab_word(c,8+i,qy[i]); }c->length=64; }
#else
    if(c->length!=64) return LAB_LENGTH;
    unsigned x[8],y[8];for(unsigned i=0;i<8;i++) { x[i]=lab_arg(c,i,0);y[i]=lab_arg(c,8+i,0); }
    status=pke_eccp_point_verify(secp256r1,x,y);c->length=0;
#endif
    return status?0x100+status:0;
}
