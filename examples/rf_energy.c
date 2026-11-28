#include "lib/include/rf_drv.h"
#include "timer.h"

/* Four RX-only measurements. Argument: low byte = MHz offset, high byte = step. */
unsigned int entry(unsigned int arg) {
    unsigned int base = arg & 255u, step = (arg >> 8) & 255u, result = 0;
    if (base < 2 || base > 80 || step > 78 || base + 3 * step > 80) return 0xffffffffu;
    unsigned char old_ctrl = read_reg8(0xf02), old_mode = read_reg8(0x428), old_dma = reg_dma_chn_en, old_acc = read_reg8(0x407);
    unsigned char old_f0 = read_reg8(0x1244), old_f1 = read_reg8(0x1245), old_f2 = read_reg8(0x1229);
    unsigned short old_irq = reg_rf_irq_status;
    if ((old_ctrl & 0x30) || old_irq || !(read_reg8(0x64) & 1)) return 0xffffffffu;
    rf_set_tx_rx_off_auto_mode();
    reg_dma_chn_en = old_dma & ~(FLD_DMA_CHN_RF_RX | FLD_DMA_CHN_RF_TX);
    rf_rx_acc_code_enable(0);
    for (unsigned int i = 0; i < 4; ++i) {
        write_reg8(0xf02, RF_TRX_OFF);
        rf_set_channel((signed char)(base + i * step), 0);
        rf_set_rxmode();
        sleep_us(150);
        unsigned char peak = 0;
        for (unsigned int j = 0; j < 16; ++j) {
            unsigned char r = read_reg8(0x441);
            if (r > peak) peak = r;
            sleep_us(10);
        }
        write_reg8(0xf02, RF_TRX_OFF);
        result |= (unsigned int)peak << (i * 8);
    }
    rf_set_tx_rx_off_auto_mode();
    write_reg8(0x1244, old_f0); write_reg8(0x1245, old_f1); write_reg8(0x1229, old_f2);
    write_reg8(0x428, old_mode); write_reg8(0x407, old_acc);
    reg_rf_irq_status = reg_rf_irq_status & ~old_irq;
    write_reg8(0xf02, old_ctrl); reg_dma_chn_en = old_dma;
    return result;
}
