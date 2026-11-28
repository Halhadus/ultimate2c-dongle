import ctypes,shutil,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    work=Path(directory)
    for name in ('runtime.h','plugin.h','protocol.h'):shutil.copy2(ROOT/'firmware'/name,work/name)
    shutil.copy2(ROOT/'programs/power.c',work/'power.c')
    (work/'driver.h').write_text('''#include <stdint.h>
#define SUSPEND_MODE 0
#define DEEPSLEEP_MODE 0x30
#define DEEPSLEEP_MODE_RET_SRAM_LOW32K 3
#define PM_WAKEUP_TIMER 32
#define PM_POWER_USB 2
#define DEEP_ANA_REG2 0x3c
extern unsigned char mock_tmr_ack;extern unsigned mock_irq_ack;
#define reg_tmr_sta mock_tmr_ack
#define reg_irq_src mock_irq_ack
unsigned clock_time_exceed(unsigned,unsigned);unsigned pm_get_32k_tick(void);void rc_24m_cal(void);
void cpu_stall_wakeup_by_timer0(unsigned);void cpu_stall_wakeup_by_timer1(unsigned);void cpu_stall_wakeup_by_timer2(unsigned);
void pm_set_suspend_power_cfg(unsigned,unsigned);int cpu_sleep_wakeup_32k_rc(unsigned,unsigned,unsigned);void irq_disable(void);void analog_write(unsigned,unsigned);
''')
    (work/'mock.c').write_text('''#include "runtime.h"
#include <assert.h>
static unsigned now,usb_power,watchdog,calibrated,irq_pending=0x190000,timer_pending,last_irq_ack,last_tmr_ack;unsigned saved[3];
unsigned char mock_tmr_ack;unsigned mock_irq_ack;
static unsigned tick(void){if(mock_irq_ack){last_irq_ack=mock_irq_ack;irq_pending&=~mock_irq_ack;mock_irq_ack=0;}if(mock_tmr_ack){last_tmr_ack=mock_tmr_ack;timer_pending&=~mock_tmr_ack;mock_tmr_ack=0;}return now+=16;}
static void poll(void){now+=16;}unsigned clock_time_exceed(unsigned start,unsigned us){return tick()-start>us*16;}
unsigned pm_get_32k_tick(void){return now/500;}
void rc_24m_cal(void){calibrated=1;now+=5000;}
static void stalled(unsigned x,unsigned bit){now+=x;irq_pending|=bit;timer_pending|=bit;last_irq_ack=last_tmr_ack=0;}
void cpu_stall_wakeup_by_timer0(unsigned x){stalled(x,1);}void cpu_stall_wakeup_by_timer1(unsigned x){stalled(x,2);}void cpu_stall_wakeup_by_timer2(unsigned x){stalled(x,4);}
void pm_set_suspend_power_cfg(unsigned value,unsigned on){assert(value==2);usb_power=on;}
void irq_disable(void){}void analog_write(unsigned a,unsigned b){(void)a;(void)b;}
void wd(unsigned ms){watchdog=ms;}
int cpu_sleep_wakeup_32k_rc(unsigned mode,unsigned src,unsigned when){assert(mode==0&&src==32&&usb_power==1&&watchdog==0&&calibrated);assert(irq_pending==0x190000&&!timer_pending);now=when;return 2;}
static struct lab_api api={.abi=2,.size=sizeof(struct lab_api),.clock_hz=24000000,.tick=tick,.poll=poll,.watchdog=wd};
unsigned entry(struct lab_call *);
int execute(unsigned op,unsigned *out){calibrated=0;unsigned char data[248]={0x10,0x27};struct lab_call c={&api,op,data,4,248};int status=entry(&c);for(unsigned i=0;i<c.length/4;i++)out[i]=lab_arg(&c,i,0);saved[0]=usb_power;saved[1]=watchdog;saved[2]=c.length;if(op>=1&&op<=3){assert(irq_pending==0x190000&&!timer_pending);assert(last_irq_ack==(1u<<(op-1))&&last_tmr_ack==last_irq_ack);}return status;}
''')
    subprocess.run(['cc','-std=gnu99','-shared','-fPIC',str(work/'power.c'),str(work/'mock.c'),'-o',str(work/'power.so')],check=True)
    c=ctypes.CDLL(str(work/'power.so'));out=(ctypes.c_uint*3)()
    assert c.execute(10,out)==0 and out[0]==2 and 160000<=out[1]<161000
    assert list((ctypes.c_uint*3).in_dll(c,'saved'))==[0,2000,8]
    assert c.execute(11,out)==0 and list(out)[:2]==[1,2] and 160000<=out[2]<161000
    for op in (1,2,3):
        assert c.execute(op,out)==0
        assert c.execute(10,out)==0 and out[0]==2 and 160000<=out[1]<161000
    for op in (20,21):assert c.execute(op,out)==-1
print('PASS: RC24 calibration, suspend result retention and timer-stall cleanup preserve unrelated IRQs before subsequent suspend')
