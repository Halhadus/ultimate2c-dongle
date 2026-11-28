#include "runtime.h"
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,16) || c->length!=4) return LAB_LENGTH;
    unsigned pin=lab_arg(c,0,0);if(!pin || pin==GPIO_PA5 || pin==GPIO_PA6) return LAB_RANGE;
    adc_init();adc_base_init(pin);adc_power_on_sar_adc(1);lab_wait(c,1000);unsigned mv=adc_sample_and_get_result();adc_power_on_sar_adc(0);
    lab_word(c,0,mv);c->length=4;return 0;
}
