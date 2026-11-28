#include "runtime.h"
static unsigned saved_status,saved_elapsed,saved_complete;
uint32_t entry(struct lab_call *c) {
    if (!lab_ready(c,32)) return LAB_STATE;
    unsigned op=c->arg,us=lab_arg(c,0,1000);if(!us || us>100000) return LAB_RANGE;
    if(op==0) { unsigned before=pm_get_32k_tick();lab_wait(c,10000);lab_word(c,0,pm_get_32k_tick()-before);c->length=4;return 0; }
    if(op>=1 && op<=3) {
        unsigned start=c->api->tick();
        if(op==1) cpu_stall_wakeup_by_timer0(us*(c->api->clock_hz/1000000));
        if(op==2) cpu_stall_wakeup_by_timer1(us*(c->api->clock_hz/1000000));
        if(op==3) { c->api->watchdog(0);cpu_stall_wakeup_by_timer2(us*(c->api->clock_hz/1000000));c->api->watchdog(2000); }
        irq_disable();reg_tmr_sta=1u<<(op-1);reg_irq_src=1u<<(op-1);
        lab_word(c,0,c->api->tick()-start);c->length=4;return 0;
    }
    if(op==10) {
        rc_24m_cal();
        unsigned start=c->api->tick();c->api->watchdog(0);
        saved_complete=0;
        pm_set_suspend_power_cfg(PM_POWER_USB,1);
        int status=cpu_sleep_wakeup_32k_rc(SUSPEND_MODE,PM_WAKEUP_TIMER,start+us*16);
        irq_disable();pm_set_suspend_power_cfg(PM_POWER_USB,0);c->api->watchdog(2000);saved_status=status;saved_elapsed=c->api->tick()-start;saved_complete=1;
        lab_word(c,0,saved_status);lab_word(c,1,saved_elapsed);c->length=8;return 0;
    }
    if(op==11) { lab_word(c,0,saved_complete);lab_word(c,1,saved_status);lab_word(c,2,saved_elapsed);c->length=12;return 0; }
    return LAB_BAD_OP;
}
