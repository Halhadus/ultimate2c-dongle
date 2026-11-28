#include "lab.h"

int lab_aes_dma(unsigned decrypt,const uint8_t *key,uint8_t *source,uint8_t *target,unsigned size,unsigned capacity) {
    const unsigned mask=FLD_DMA_CHN_AES_IN|FLD_DMA_CHN_AES_OUT;
    if (decrypt>1 || !size || size%16 || capacity%16 || capacity>2048 || size+4>capacity || ((unsigned long)source&3) || ((unsigned long)target&3)) return LAB_RANGE;
    unsigned old=reg_dma_chn_en;
    for (unsigned offset=0;offset<size;offset+=256) {
        unsigned count=size-offset; if (count>256) count=256;
        uint8_t *input=source+offset,*output=target+offset; uint32_t next=0;
        if (offset+count<size) next=lab_get32(input+count);
        /* Each DMA job carries its own length word; preserve the following payload. */
        for (unsigned i=count;i;i--) input[i+3]=input[i-1];
        lab_put32(input,count); lab_put32(output,0);
        unsigned dma_size=(count+19)&~15u;
        reg_dma_chn_en=old&~mask; reg_dma_tx_rdy0&=~mask; reg_dma_irq_status=mask;
        reg_rst1|=FLD_RST1_AES; reg_rst1&=~FLD_RST1_AES; reg_clk_en1|=FLD_CLK1_AES_EN;
        int status=decrypt?aes_dma_decrypt((uint8_t *)key,(unsigned *)input,dma_size,(unsigned *)output,dma_size):aes_dma_encrypt((uint8_t *)key,(unsigned *)input,dma_size,(unsigned *)output,dma_size);
        reg_dma_chn_en&=~mask; reg_dma_tx_rdy0&=~mask; reg_dma_irq_status=mask;
        if (status) { reg_rst1|=FLD_RST1_AES; reg_rst1&=~FLD_RST1_AES; }
        reg_dma_chn_en=old;
        if (offset+count<size) lab_put32(input+count,next);
        if (status) return LAB_TIMEOUT;
        if (lab_get32(output)!=count) return LAB_VERIFY;
        for (unsigned i=0;i<count;i++) output[i]=output[i+4];
    }
    return 0;
}
