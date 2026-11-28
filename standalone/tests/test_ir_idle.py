import ctypes,shutil,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    work=Path(directory)
    for name in ('runtime.h','plugin.h','protocol.h'):shutil.copy2(ROOT/'firmware'/name,work/name)
    shutil.copy2(ROOT/'programs/waveform.c',work/'waveform.c')
    registers='reg_pwm_m_enable reg_pwm_clk reg_pwm0_mode reg_pwm_irq_mask reg_clk_en0 reg_clk_en1 reg_dma_chn_en reg_dma_tx_rdy0 reg_dma_pwm_addr reg_dma7_size reg_dma7_addrHi reg_dma_pwm_mode reg_il_run reg_il_cfg0 reg_il_cfg1 reg_il_mask_0 reg_rst0 reg_irq_mask reg_il_cnt_low reg_il_cnt_high reg_il_high_0 reg_il_cycle_0 reg_il_mask_1'.split()
    (work/'driver.h').write_text('''#include <stdint.h>
extern unsigned '''+','.join(registers)+''',cycles[2],input_level,fail_flag;
#define reg_pwm_cycle(i) cycles[i]
#define FLD_CLK0_PWM_EN 16
#define FLD_CLK1_DMA_EN 4
#define FLD_IL_INPUT_SEL 31
#define FLD_IRQ_IR_LEARN_EN 128
#define IL_EN_HIGH_STATUS_START_CNT 1
#define IL_EN_LOW_STATUS_START_CNT 3
#define TICK_VALUE_16383 6
#define TIMEOUT_IRQ 4
#define GPIO_PA0 1
#define PWM0_ID 0
#define PWM1_ID 1
#define PWM_NORMAL_MODE 0
#define PWM_IR_DMA_FIFO_MODE 15
#define PWM_IRQ_PWM1_FRAME 8
#define PWM_IRQ_PWM0_IR_DMA_FIFO_DONE 2
#define PWM0_PULSE_NORMAL 0
#define gpio_read(p) input_level
#define pwm_set_clk(a,b) (reg_pwm_clk=(a)/(b)-1)
#define pwm_set_cycle_and_duty(i,a,b) (cycles[i]=((a)<<16)|(b))
#define pwm_set_mode(i,m) (reg_pwm0_mode=(m))
#define pwm_set_interrupt_enable(x) (reg_pwm_irq_mask|=(x))
#define pwm_clear_interrupt_status(x) ((void)(x))
#define pwm_start(x) ((void)(x))
#define pwm_stop(x) ((void)(x))
#define pwm_get_interrupt_status(x) 1
#define pwm_config_dma_fifo_waveform(a,b,c) (c)
#define pwm_ir_fifo_clr_data() ((void)0)
#define pwm_set_dma_address(p) ((void)(p))
#define pwm_start_dma_ir_sending() ((void)0)
#define ir_learn_dis() (reg_il_run&=~1u)
#define ir_learn_set_mode(m) (reg_il_cfg0=(reg_il_cfg0&~96u)|((m)<<5))
#define ir_learn_set_timeout(m) (reg_il_cfg1=(reg_il_cfg1&15)|((m)<<4))
#define ir_learn_set_irq_mask(m) (reg_il_mask_0|=(m))
#define ir_learn_clr_irq_status(m) (reg_il_mask_1&=~(m))
void ir_learn_en(void);unsigned ir_learn_get_irq_status(unsigned);unsigned clock_time_exceed(unsigned,unsigned);
''')
    (work/'mock.c').write_text('''#include "runtime.h"
#include <assert.h>
unsigned '''+','.join(registers)+''',cycles[2],input_level,fail_flag;static unsigned now;
static unsigned tick(void){return now;}static void poll(void){now+=16000;}unsigned clock_time_exceed(unsigned start,unsigned us){return now-start>us*16;}
void ir_learn_en(void){assert(!(reg_rst0&64)&&(reg_clk_en0&64)&&(reg_irq_mask&128));assert(!(reg_il_cfg0&31));assert(((reg_il_cfg0>>5)&3)==(input_level?1:3));assert((reg_il_cfg1>>4)==6);reg_il_run|=1;}
unsigned ir_learn_get_irq_status(unsigned mask){if(!fail_flag){reg_il_mask_1|=4;reg_il_cnt_low=0x56;reg_il_cnt_high=0x34;}return reg_il_mask_1&mask;}
static struct lab_api api={.abi=2,.size=sizeof(struct lab_api),.clock_hz=24000000,.tick=tick,.poll=poll};unsigned entry(struct lab_call *);
int execute(unsigned level,unsigned fail,unsigned *out){input_level=level;fail_flag=fail;now=0;reg_il_run=0x80;reg_il_cfg0=0x12;reg_il_cfg1=0x50;reg_il_mask_0=0x11;reg_il_mask_1=0;reg_rst0=64;reg_irq_mask=32;reg_clk_en0=8;reg_clk_en1=0;uint8_t data[248]={0};struct lab_call c={&api,2,data,0,248};int status=entry(&c);assert(c.length==28);for(unsigned i=0;i<7;i++)out[i]=lab_arg(&c,i,0);assert(reg_il_run==0x80&&reg_il_cfg0==0x12&&reg_il_cfg1==0x50&&reg_il_mask_0==0x11&&reg_rst0==64&&reg_irq_mask==32&&reg_clk_en0==8&&reg_clk_en1==0);return status;}
''')
    subprocess.run(['cc','-std=gnu99','-shared','-fPIC',str(work/'waveform.c'),str(work/'mock.c'),'-o',str(work/'ir.so')],check=True)
    c=ctypes.CDLL(str(work/'ir.so'));out=(ctypes.c_uint*7)()
    for level,mode in ((0,3),(1,1)):
        assert c.execute(level,0,out)==0 and list(out)[:4]==[4,level,mode,0x3456]
    assert c.execute(0,1,out)==-4 and out[0]==0
print('PASS: actual IR idle test selects PA0 and the matching count mode, clears reset, exposes timeout diagnostics and restores configuration')
