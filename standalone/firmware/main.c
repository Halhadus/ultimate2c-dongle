#include "lab.h"
#include "calibration.h"
extern unsigned char user_calib_adc_vref(user_calib_from_e,unsigned int);
extern unsigned char user_calib_freq_offset(user_calib_from_e,unsigned int);
extern unsigned char user_calib_vdd_f(user_calib_from_e,unsigned int);

unsigned lab_clock_hz=24000000, lab_commands, lab_crc_errors, lab_usb_rx, lab_usb_tx, lab_reboot_pending;
static uint8_t rx[LAB_FRAME], tx[LAB_FRAME];
static unsigned rx_used, tx_size, tx_pos, tx_zlp;
static uint32_t rx_started;
_attribute_aligned_(16) uint8_t lab_scratch[256];
void lab_usb_control(unsigned state);

/* Timer2 compare and watchdog share a counter; a stale capture can block suspend. */
void lab_watchdog(unsigned ms) {
    wd_stop(); if (ms) {
        reg_tmr_ctrl16&=~(FLD_TMR2_EN|FLD_TMR2_MODE);reg_tmr2_capt=0;
        reg_tmr_sta=FLD_TMR_STA_TMR2;reg_irq_src=FLD_IRQ_TMR2_EN;
        wd_set_interval_ms(ms,lab_clock_hz/1000);wd_start();
    }
}
void lab_poll(void) {
    if (irq_get_src()&FLD_IRQ_USB_RST_EN) lab_usb_control(0);
    usb_handle_irq(); lab_clock_poll(); wd_clear();
}
lab_irq_fn lab_irq_callback;
int lab_irq_attach(lab_irq_fn handler,uint32_t mask) {
    irq_disable(); lab_irq_callback=handler; reg_irq_mask=mask&0x7ce0f7u;
    if (handler && reg_irq_mask) irq_enable(); return 0;
}
_attribute_ram_code_sec_noinline_ void irq_handler(void) {
    unsigned pending=reg_irq_src&reg_irq_mask;
    if (lab_irq_callback) lab_irq_callback(pending); else reg_irq_src=pending;
}

void lab_usb_control(unsigned state) {
    (void)state; rx_used=tx_size=tx_pos=tx_zlp=usb_cdc_data_len=0;
    reg_usb_ep_ctrl(USB_PHYSICAL_EDP_CDC_IN)=0;
    usbhw_data_ep_ack(USB_PHYSICAL_EDP_CDC_OUT);
}
void usb_cdc_irq_data_process(void) {
    unsigned irq=usbhw_get_eps_irq();
    if (irq&BIT(USB_PHYSICAL_EDP_CDC_IN)) usbhw_clr_eps_irq(BIT(USB_PHYSICAL_EDP_CDC_IN));
    if ((irq&BIT(USB_PHYSICAL_EDP_CDC_OUT)) && !usb_cdc_data_len) {
        usbhw_clr_eps_irq(BIT(USB_PHYSICAL_EDP_CDC_OUT)); usb_cdc_rx_data_from_host(usb_cdc_data);
        if (!usb_cdc_data_len) usbhw_data_ep_ack(USB_PHYSICAL_EDP_CDC_OUT);
    }
}
static void send_pending(void) {
    if (!tx_size || usbhw_is_ep_busy(USB_PHYSICAL_EDP_CDC_IN)) return;
    if (tx_pos==tx_size) {
        if (tx_zlp) { usbhw_reset_ep_ptr(USB_PHYSICAL_EDP_CDC_IN); usbhw_data_ep_ack(USB_PHYSICAL_EDP_CDC_IN); tx_zlp=0; }
        else tx_size=tx_pos=0;
        return;
    }
    usbhw_reset_ep_ptr(USB_PHYSICAL_EDP_CDC_IN);
    unsigned n=tx_size-tx_pos; if (n>64) n=64;
    for (unsigned i=0;i<n;i++) reg_usb_ep_dat(USB_PHYSICAL_EDP_CDC_IN)=tx[tx_pos++];
    usbhw_data_ep_ack(USB_PHYSICAL_EDP_CDC_IN); lab_usb_tx+=n;
    if (tx_pos==tx_size && n==64) tx_zlp=1;
}
static void receive_byte(uint8_t value) {
    if (tx_size) return;
    if (!rx_used) rx_started=clock_time();
    rx[rx_used++]=value;
    if (rx_used<=4 && value!=(uint8_t)(LAB_MAGIC>>(8*(rx_used-1)))) { rx_used=0; if (value=='U') rx[rx_used++]=value; return; }
    if (rx_used<LAB_HEADER) return;
    unsigned size=lab_get16(rx+10);
    if (size>LAB_MAX_DATA || rx[4]!=LAB_VERSION || rx[5]) { rx_used=0; return; }
    if (rx_used!=LAB_HEADER+size) return;
    if (!lab_frame_valid(rx,rx_used)) { lab_crc_errors++; rx_used=0; return; }
    unsigned n=0; int status;
    lab_commands++; wd_clear();
    status=lab_dispatch(lab_get16(rx+6),rx+LAB_HEADER,size,tx+LAB_HEADER+4,&n);
    if (n>LAB_MAX_DATA) { status=LAB_RANGE; n=0; }
    lab_put32(tx+LAB_HEADER,(uint32_t)status);
    tx_size=lab_frame_make(tx,lab_get16(rx+6)|0x8000,lab_get16(rx+8),tx+LAB_HEADER,n+4);
    tx_pos=tx_zlp=0; rx_used=0;
}
static void lab_step(void) {
    lab_poll(); send_pending();
    if (rx_used && clock_time_exceed(rx_started,500000)) rx_used=0;
    if (usb_cdc_data_len && !tx_size) {
        unsigned n=usb_cdc_data_len; usb_cdc_data_len=0;
        if (n>CDC_TXRX_EPSIZE) n=CDC_TXRX_EPSIZE;
        lab_usb_rx+=n;
        for (unsigned i=0;i<n;i++) receive_byte(usb_cdc_data[i]);
        usbhw_data_ep_ack(USB_PHYSICAL_EDP_CDC_OUT);
    }
    if (lab_reboot_pending && !tx_size && !usbhw_is_ep_busy(USB_PHYSICAL_EDP_CDC_IN)) {
        sleep_us(10000); start_reboot();
    }
}
int main(void) {
    irq_disable(); wd_stop();
    pm_tim_recover=pm_tim_recover_32k_rc;
    cpu_wakeup_init(LDO_MODE,INTERNAL_CAP_XTAL24M);
    user_calib_adc_vref(USER_CALIB_FROM_FLASH,FLASH_ADC_VREF_CALIB_ADDR_128K);
    user_calib_freq_offset(USER_CALIB_FROM_FLASH,FLASH_CAP_VALUE_ADDR_128K);
    user_calib_vdd_f(USER_CALIB_FROM_FLASH,FLASH_VDDF_CALIB_ADDR_128K);
    clock_init(SYS_CLK_24M_Crystal);
    clock_init_calib_24m_rc_cfg(0);
    reg_dma_chn_en=0; reg_irq_mask=0; reg_rf_irq_mask=0; write_reg8(0xf02,RF_TRX_OFF);
    usb_dp_pullup_en(0); sleep_us(300000);
    reg_rst0|=FLD_RST0_USB; sleep_us(20); reg_rst0&=~FLD_RST0_USB;
    reg_clk_en0|=FLD_CLK0_USB_EN; reg_usb_iso_mode=0;
    usb_init(); gpio_set_input_en(GPIO_PA5,1); gpio_set_input_en(GPIO_PA6,1);
    BM_CLR(reg_gpio_func(GPIO_PA5),BIT(5)|BIT(6)); usb_dp_pullup_en(1); dp_through_swire_en(1);
    usbhw_set_eps_en(BIT(CDC_NOTIFICATION_EPNUM)|BIT(USB_PHYSICAL_EDP_CDC_IN)|BIT(USB_PHYSICAL_EDP_CDC_OUT));
    usbhw_data_ep_ack(USB_PHYSICAL_EDP_CDC_OUT);
    lab_watchdog(2000);
    for (;;) lab_step();
}
