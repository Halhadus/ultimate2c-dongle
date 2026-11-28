#include "protocol.h"
uint16_t lab_get16(const uint8_t *p) { return p[0] | ((uint16_t)p[1]<<8); }
uint32_t lab_get32(const uint8_t *p) { return lab_get16(p) | ((uint32_t)lab_get16(p+2)<<16); }
void lab_put16(uint8_t *p, uint16_t v) { p[0]=v; p[1]=v>>8; }
void lab_put32(uint8_t *p, uint32_t v) { lab_put16(p,v); lab_put16(p+2,v>>16); }
uint32_t lab_crc32(const uint8_t *data, unsigned n) {
    uint32_t crc=0xffffffffu;
    while (n--) { crc^=*data++; for (unsigned i=0;i<8;i++) crc=(crc>>1)^(0xedb88320u & (0u-(crc&1))); }
    return ~crc;
}
static uint32_t frame_crc(const uint8_t *p,unsigned n) {
    uint32_t crc=0xffffffffu;
    for (unsigned j=0;j<n;j++) {
        if (j>=12 && j<16) continue;
        crc^=p[j]; for (unsigned i=0;i<8;i++) crc=(crc>>1)^(0xedb88320u & (0u-(crc&1)));
    }
    return ~crc;
}
int lab_frame_valid(const uint8_t *p, unsigned n) {
    if (n<LAB_HEADER || lab_get32(p)!=LAB_MAGIC || p[4]!=LAB_VERSION || p[5] || lab_get16(p+10)>LAB_MAX_DATA+4 || n!=LAB_HEADER+(unsigned)lab_get16(p+10)) return 0;
    return lab_get32(p+12)==frame_crc(p,n);
}
unsigned lab_frame_make(uint8_t *out, uint16_t op, uint16_t seq, const uint8_t *data, unsigned n) {
    if (n>LAB_MAX_DATA+4) return 0;
    lab_put32(out,LAB_MAGIC); out[4]=LAB_VERSION; out[5]=0; lab_put16(out+6,op); lab_put16(out+8,seq); lab_put16(out+10,n);
    for (unsigned i=0;i<n;i++) out[LAB_HEADER+i]=data[i];
    lab_put32(out+12,frame_crc(out,LAB_HEADER+n)); return LAB_HEADER+n;
}
