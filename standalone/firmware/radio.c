#include "lab.h"
#include "lib/include/emi.h"

static unsigned configured, phy_index, channel=40, power_index;
#define packet lab_scratch
#define rx_packet packet
#define tx_packet packet
static const unsigned modes[]={RF_MODE_BLE_1M,RF_MODE_BLE_2M,RF_MODE_BLE_1M_NO_PN,RF_MODE_BLE_2M_NO_PN,RF_MODE_LR_S2_500K,RF_MODE_LR_S8_125K,RF_MODE_PRIVATE_250K,RF_MODE_PRIVATE_500K,RF_MODE_PRIVATE_1M,RF_MODE_PRIVATE_2M,RF_MODE_ZIGBEE_250K,RF_MODE_HYBEE_500K,RF_MODE_HYBEE_1M,RF_MODE_HYBEE_2M,RF_MODE_ANT};
static const uint8_t powers[]={RF_POWER_N50dBm,RF_POWER_N30dBm,RF_POWER_N24p28dBm,RF_POWER_N18p40dBm,RF_POWER_N12p57dBm,RF_POWER_N6p83dBm,RF_POWER_N0p28dBm,RF_POWER_P3p50dBm,RF_POWER_P5p92dBm,RF_POWER_P8p92dBm,RF_POWER_P11p26dBm};
void lab_radio_stop(void) {
    rf_set_tx_rx_off_auto_mode(); write_reg8(0xf02,RF_TRX_OFF);
    reg_dma_chn_en&=~(FLD_DMA_CHN_RF_RX|FLD_DMA_CHN_RF_TX); reg_rf_irq_status=0xffff;
}
int lab_radio(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length) {
    unsigned a=n>=4?lab_get32(in):0,b=n>=8?lab_get32(in+4):0; *length=0;
    if (op==OP_RF_STOP) { lab_radio_stop(); return 0; }
    if (op==OP_RF_CONFIG) {
        if (n!=20 || a>=sizeof(modes)/sizeof(modes[0]) || b<2402 || b>2480 || lab_get32(in+8)>=sizeof(powers)) return LAB_RANGE;
        lab_radio_stop(); phy_index=a; channel=b-2400; power_index=lab_get32(in+8);
        rf_drv_init((RF_ModeTypeDef)modes[phy_index]); rf_set_power_level_index((RF_PowerTypeDef)powers[power_index]);
        rf_acc_len_set(4); uint8_t access[4]; for (unsigned i=0;i<4;i++) access[i]=in[12+i];
        rf_acc_code_set(0,access); rf_tx_acc_code_select(0); rf_rx_acc_code_enable(lab_get32(in+16)?1:0);
        rf_set_channel(channel,0); lab_radio_stop(); configured=1;
        lab_put32(out,modes[phy_index]); lab_put32(out+4,powers[power_index]); *length=8; return 0;
    }
    if (!configured) return LAB_STATE;
    if (op==OP_RF_RSSI) {
        if (n!=20) return LAB_LENGTH;
        unsigned last=lab_get32(in+8),samples=lab_get32(in+12),dwell=lab_get32(in+16);
        if (a<2402 || last>2480 || a>last || !b || b>78 || !samples || samples>64 || dwell<50 || dwell>2000) return LAB_RANGE;
        lab_radio_stop(); unsigned count=0;
        for (unsigned mhz=a;mhz<=last;mhz+=b) {
            rf_set_channel(mhz-2400,0); rf_set_rxmode(); sleep_us(dwell);
            unsigned peak=0,total=0;
            for (unsigned j=0;j<samples;j++) { unsigned raw=read_reg8(0x441); if (raw>peak) peak=raw; total+=raw; sleep_us(10); }
            write_reg8(0xf02,RF_TRX_OFF); out[count++]=peak; out[count++]=total/samples; lab_poll();
        }
        lab_radio_stop(); *length=count; return 0;
    }
    if (op==OP_RF_RX) {
        if (n!=4 || !a || a>100000) return LAB_RANGE;
        lab_radio_stop(); for (unsigned i=0;i<sizeof(rx_packet);i++) rx_packet[i]=0;
        rf_set_channel(channel,0); rf_rx_buffer_set(rx_packet,sizeof(rx_packet),0); RFDMA_RX_ENABLE;
        rf_rx_finish_clear_flag(); rf_set_rxmode(); unsigned start=clock_time();
        while (!rf_is_rx_finish() && !clock_time_exceed(start,a)) lab_poll();
        unsigned received=rf_is_rx_finish(),valid=received?rf_is_rx_right():0,raw=read_reg8(0x441); lab_radio_stop();
        lab_put32(out,received); lab_put32(out+4,valid); lab_put32(out+8,clock_time()-start); lab_put32(out+12,raw);
        if (received) { for (unsigned i=0;i<240;i++) out[16+i]=rx_packet[i]; *length=256; }
        else *length=16;
        return 0;
    }
    if (op==OP_RF_TX) {
        if (n<8 || n>256) return LAB_LENGTH;
        unsigned dma_size=lab_get32(in); if (dma_size!=n-4) return LAB_LENGTH;
        lab_radio_stop(); for (unsigned i=0;i<n;i++) tx_packet[i]=in[i];
        rf_set_channel(channel,0); rf_tx_finish_clear_flag(); RFDMA_TX_ENABLE; rf_set_txmode(); rf_tx_pkt(tx_packet);
        unsigned start=clock_time(); while (!rf_tx_finish() && !clock_time_exceed(start,20000)) lab_poll();
        unsigned sent=rf_tx_finish(); lab_radio_stop(); lab_put32(out,clock_time()-start); *length=4; return sent?0:LAB_TIMEOUT;
    }
    if (op==OP_RF_TONE) {
        if (n!=4 || !a || a>100000) return LAB_RANGE;
        lab_radio_stop(); rf_emi_single_tone((RF_PowerTypeDef)powers[power_index],channel);
        unsigned start=clock_time(); while (!clock_time_exceed(start,a)) lab_poll();
        rf_emi_stop(); lab_radio_stop(); return 0;
    }
    return LAB_BAD_OP;
}
