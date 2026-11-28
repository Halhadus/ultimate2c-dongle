#pragma once
#include "app_config.h"
#include "protocol.h"
#include "plugin.h"
#include "application/usbstd/usb.h"
#include "application/usb_app/usbcdc.h"
#define LAB_ARENA ((uint8_t *)0x846000)
#define LAB_ARENA_SIZE 4096
#define LAB_SCRATCH 0x1d000u
extern unsigned lab_clock_hz, lab_commands, lab_crc_errors, lab_usb_rx, lab_usb_tx, lab_reboot_pending;
extern unsigned lab_update_active;
extern uint8_t lab_scratch[256];
void lab_clock_poll(void);
int lab_clock_result(uint8_t *out,unsigned *length);
int lab_clock_probe(unsigned mhz,unsigned loops,uint8_t *out,unsigned *length);
int lab_aes_dma(unsigned decrypt,const uint8_t *key,uint8_t *source,uint8_t *target,unsigned size,unsigned capacity);
void lab_poll(void);
void lab_watchdog(unsigned ms);
void lab_radio_stop(void);
int lab_radio(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length);
int lab_storage(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length);
int lab_dispatch(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length);
int lab_service(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length);
int lab_irq_attach(lab_irq_fn handler,uint32_t mask);
extern lab_irq_fn lab_irq_callback;
void lab_native_invalidate(unsigned address,unsigned size);
int lab_native(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length,const struct lab_api *api);
