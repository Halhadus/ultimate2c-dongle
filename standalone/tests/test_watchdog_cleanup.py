import subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];source=(ROOT/'firmware/main.c').read_text();function=source[source.index('void lab_watchdog('):source.index('void lab_poll(')]
with tempfile.TemporaryDirectory() as directory:
    folder=Path(directory);c=folder/'watchdog.c';program=folder/'check'
    c.write_text('''#include <assert.h>
#include <stdint.h>
#define FLD_TMR2_EN 64
#define FLD_TMR2_MODE 384
#define FLD_TMR_STA_TMR2 4
#define FLD_IRQ_TMR2_EN 4
static uint16_t reg_tmr_ctrl16;
static uint8_t reg_tmr_sta;
static uint32_t reg_tmr2_capt,reg_irq_src,pending,timer_status,tick2;
static unsigned lab_clock_hz=24000000,enabled,interval_calls,start_calls,last_ms,last_rate;
void wd_stop(void){enabled=0;}
void wd_set_interval_ms(unsigned ms,unsigned rate){
    pending&=~reg_irq_src;timer_status&=~reg_tmr_sta;
    tick2=0;interval_calls++;last_ms=ms;last_rate=rate;
}
void wd_start(void){reg_tmr_ctrl16|=FLD_TMR2_EN;enabled=1;start_calls++;}
static void advance(unsigned ticks){tick2+=ticks;if((reg_tmr_ctrl16&FLD_TMR2_EN)&&reg_tmr2_capt&&tick2>=reg_tmr2_capt){pending|=4;timer_status|=4;}}
'''+function+'''
int main(void){
    reg_tmr_ctrl16=0x81ff;reg_tmr2_capt=24000;pending=0x190005;timer_status=5;
    unsigned other=reg_tmr_ctrl16&~(FLD_TMR2_EN|FLD_TMR2_MODE);
    lab_watchdog(2000);
    assert(enabled&&interval_calls==1&&start_calls==1&&last_ms==2000&&last_rate==24000);
    assert(reg_tmr2_capt==0&&!(reg_tmr_ctrl16&FLD_TMR2_MODE));
    assert((reg_tmr_ctrl16&~(FLD_TMR2_EN|FLD_TMR2_MODE))==other);
    assert(reg_irq_src==4&&reg_tmr_sta==4&&pending==0x190001&&timer_status==1);
    advance(2400000);assert(pending==0x190001&&timer_status==1);
    reg_tmr_ctrl16=0x1234;reg_tmr2_capt=9000;reg_irq_src=reg_tmr_sta=0;pending=0x190005;timer_status=5;
    lab_watchdog(0);
    assert(!enabled&&interval_calls==1&&start_calls==1);
    assert(reg_tmr_ctrl16==0x1234&&reg_tmr2_capt==9000&&reg_irq_src==0&&reg_tmr_sta==0);
    assert(pending==0x190005&&timer_status==5);
    return 0;
}
''')
    subprocess.run(['cc','-std=c99','-Wall','-Wextra','-Werror',str(c),'-o',str(program)],check=True);subprocess.run([str(program)],check=True)
print('PASS: actual watchdog rearm clears recurring Timer2 compare IRQs, preserves other timers/IRQs and leaves disabled-mode experiments intact')
