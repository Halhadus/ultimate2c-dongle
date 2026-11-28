#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,248)) return LAB_STATE;
    unsigned mhz=lab_arg(c,0,2440),access=lab_arg(c,1,0x8e89bed6),us=lab_arg(c,2,100000);
    if(mhz<2402 || mhz>2480 || !us || us>500000) return LAB_RANGE;
    static uint8_t packet[512] __attribute__((aligned(16)));
    for(unsigned i=0;i<sizeof(packet);i++) packet[i]=0;
    rf_set_tx_rx_off_auto_mode();rf_set_tx_rx_off();rf_drv_init(RF_MODE_BLE_1M_NO_PN);
    rf_aoa_aod_set_ant_num(1);rf_aoa_aod_sample_init(IQ_8_BIT_MODE,SAMPLE_AOA_4US_AOD_CTEINFO_INTERVAL,-4);rf_aoa_aod_set_rx_mode(RF_RX_ACL_AOA_AOD_EN);
    rf_access_code_comm(access);rf_set_channel(mhz-2400,0);rf_rx_buffer_set(packet,sizeof(packet),0);rf_rx_finish_clear_flag();RFDMA_RX_ENABLE;rf_set_rxmode();
    unsigned start=c->api->tick();while(!rf_is_rx_finish() && !clock_time_exceed(start,us)) c->api->poll();
    unsigned received=rf_is_rx_finish(),crc=received?rf_is_rx_right():0,groups=0,valid=0,raw=read_reg8(0x441);rf_set_tx_rx_off();RFDMA_RX_DISABLE;
    unsigned dma_len=packet[0]|((unsigned)packet[1]<<8);
    if(received && crc && dma_len+4<=sizeof(packet) && dma_len>16) { valid=rf_aoa_aod_is_rx_pkt_len_ok(packet);if(valid) groups=rf_aoa_aod_iq_group_number(packet); }
    lab_word(c,0,received);lab_word(c,1,valid);lab_word(c,2,groups);lab_word(c,3,raw);
    for(unsigned i=0;i<232;i++) c->data[16+i]=packet[i];c->length=248;return received && valid && groups?0:LAB_TIMEOUT;
}
