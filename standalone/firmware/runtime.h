#pragma once
#include "driver.h"
#include "plugin.h"
#include "protocol.h"
static inline uint32_t lab_arg(struct lab_call *c,unsigned i,uint32_t fallback) {
    if (4*i+4>c->length) return fallback;
    const uint8_t *p=c->data+4*i; return p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
static inline void lab_word(struct lab_call *c,unsigned i,uint32_t v) {
    for (unsigned j=0;j<4;j++) c->data[4*i+j]=v>>(8*j);
}
static inline int lab_ready(struct lab_call *c,unsigned bytes) {
    return c && c->api && c->api->abi>=LAB_API_ABI && c->api->size>=sizeof(struct lab_api) && c->capacity>=bytes;
}
static inline void lab_wait(struct lab_call *c,unsigned us) {
    unsigned start=c->api->tick(); while (!clock_time_exceed(start,us)) c->api->poll();
}
/* Peripheral cleanup belongs to the program. IRQ callbacks are detached on return. */
