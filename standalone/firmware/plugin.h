#pragma once
#ifdef MCU_CORE_B87
#include "types.h"
#else
#include <stdint.h>
#endif
#define LAB_API_ABI 2
typedef void (*lab_irq_fn)(uint32_t pending);
struct lab_api {
    uint32_t abi, clock_hz;
    uint32_t (*tick)(void);
    void (*delay_us)(unsigned long);
    unsigned char (*analog_read)(unsigned char);
    void (*analog_write)(unsigned char,unsigned char);
    void (*flash_read)(unsigned long,unsigned long,unsigned char *);
    void (*poll)(void);
    uint32_t (*crc32)(const uint8_t *,unsigned);
    uint32_t size;
    int (*request)(unsigned,const uint8_t *,unsigned,uint8_t *,unsigned *);
    int (*irq_attach)(lab_irq_fn,uint32_t);
    void (*watchdog)(unsigned);
};
struct lab_call { const struct lab_api *api; uint32_t arg; uint8_t *data; uint32_t length, capacity; };
/* uint32_t entry(struct lab_call *call); instruction VMA 0x6000. */
