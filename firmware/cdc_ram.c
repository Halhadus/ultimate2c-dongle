#include "driver.h"
#include "application/usbstd/usb.h"
#include "application/usb_app/usbcdc.h"

/* The existing USB clock, pin mux and calibration are retained. All changes are volatile. */
static unsigned char line[32], reply[64];
static unsigned int used, overflow;
static void text(const char *s) {
    unsigned int n = 0;
    while (*s && n < sizeof(reply)) reply[n++] = (unsigned char)*s++;
    usb_cdc_tx_data_to_host(reply, n);
}
static int equal(const unsigned char *a, const char *b) {
    while (*a && *a == (unsigned char)*b) { ++a; ++b; }
    return !*a && !*b;
}
static void hex_reply(unsigned int v) {
    static const char digits[] = "0123456789ABCDEF";
    reply[0] = '0'; reply[1] = 'x';
    for (unsigned int i = 0; i < 8; ++i) reply[2+i] = digits[(v >> (28-4*i)) & 15];
    reply[10] = '\r'; reply[11] = '\n';
    usb_cdc_tx_data_to_host(reply, 12);
}
static void command(void) {
    line[used] = 0;
    if (overflow) text("ERR line too long\r\n");
    else if (equal(line, "ping")) text("PONG B87 RAM CDC\r\n");
    else if (equal(line, "chip")) hex_reply(read_reg32(0x7c));
    else if (equal(line, "tick")) hex_reply((unsigned int)clock_time());
    else if (equal(line, "help")) text("ping chip tick help\r\n");
    else if (used) text("ERR unknown command\r\n");
    used = overflow = 0;
}
/* No return: the loader's swapped executable region stays resident until power cycle. */
unsigned int entry(unsigned int arg) {
    if (arg != 0x4344u || read_reg32(0x7c) != 0x5563fa00u) return 0xE0010001u;
    irq_disable(); wd_stop();
    rf_set_tx_rx_off_auto_mode(); write_reg8(0xf02, RF_TRX_OFF); reg_dma_chn_en = 0;
    unsigned short cyc = reg_usb_cyc_cali;
    unsigned char sups = reg_usb_sups_cyc_cali;
    usb_dp_pullup_en(0); sleep_us(300000);
    /* Datasheet RST0: 1 asserts reset, 0 releases reset. */
    reg_rst0 |= FLD_RST0_USB; sleep_us(20); reg_rst0 &= ~FLD_RST0_USB;
    reg_clk_en0 |= FLD_CLK0_USB_EN;
    reg_usb_cyc_cali = cyc; reg_usb_sups_cyc_cali = sups;
    reg_usb_iso_mode = 0;
    usb_init();
    usbhw_set_eps_en(BIT(CDC_NOTIFICATION_EPNUM) | BIT(USB_PHYSICAL_EDP_CDC_IN) | BIT(USB_PHYSICAL_EDP_CDC_OUT));
    usbhw_data_ep_ack(USB_PHYSICAL_EDP_CDC_OUT);
    usb_dp_pullup_en(1);
    for (;;) {
        usb_handle_irq();
        if (usb_cdc_data_len) {
            unsigned int n = usb_cdc_data_len;
            usb_cdc_data_len = 0;
            if (n > CDC_TXRX_EPSIZE) n = CDC_TXRX_EPSIZE;
            for (unsigned int i = 0; i < n; ++i) {
                unsigned char c = usb_cdc_data[i];
                if (c == '\r' || c == '\n') { if (used || overflow) command(); }
                else if (used < sizeof(line)-1) line[used++] = c;
                else overflow = 1;
            }
        }
    }
}
