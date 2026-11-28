#pragma once
#ifdef MCU_CORE_B87
#include "types.h"
#else
#include <stdint.h>
#endif
#define LAB_MAGIC 0x21433255u
#define LAB_VERSION 1
#define LAB_MAX_DATA 256
#define LAB_HEADER 16
#define LAB_FRAME (LAB_HEADER + LAB_MAX_DATA + 4)
enum { LAB_OK=0, LAB_BAD_OP=-1, LAB_RANGE=-2, LAB_LENGTH=-3, LAB_TIMEOUT=-4, LAB_BUSY=-5, LAB_VERIFY=-6, LAB_STATE=-7 };
enum {
    OP_PING=1, OP_INFO, OP_STATS, OP_REBOOT,
    OP_READ=0x10, OP_WRITE, OP_ANALOG_READ, OP_ANALOG_WRITE, OP_MEMTEST, OP_BENCH, OP_DELAY, OP_CLOCK, OP_TIMER, OP_PWM, OP_GPIO, OP_POWER, OP_CLOCK_PROBE, OP_CLOCK_RESULT, OP_POWER_CONFIG,
    OP_AES=0x20, OP_AES_DMA, OP_RANDOM, OP_ADC, OP_PKE, OP_AES_DMA_ARENA,
    OP_FLASH_INFO=0x30, OP_FLASH_READ, OP_SCRATCH_ERASE, OP_SCRATCH_WRITE,
    OP_RF_CONFIG=0x40, OP_RF_RSSI, OP_RF_RX, OP_RF_TX, OP_RF_STOP, OP_RF_TONE,
    OP_NATIVE_LOAD=0x50, OP_NATIVE_CALL, OP_NATIVE_INFO,
    OP_UPDATE_BEGIN=0x60, OP_UPDATE_WRITE, OP_UPDATE_FINISH, OP_WATCHDOG, OP_UPDATE_STATUS
};
uint32_t lab_crc32(const uint8_t *data, unsigned length);
uint16_t lab_get16(const uint8_t *p);
uint32_t lab_get32(const uint8_t *p);
void lab_put16(uint8_t *p, uint16_t v);
void lab_put32(uint8_t *p, uint32_t v);
int lab_frame_valid(const uint8_t *p, unsigned n);
unsigned lab_frame_make(uint8_t *out, uint16_t op, uint16_t seq, const uint8_t *data, unsigned n);
