#include "runtime.h"
extern unsigned char __reset[],_start_data_[],_end_data_[],_retention_data_start_[],_const_lma[];
#define BOOT_WORDS 28
static unsigned vector_words[BOOT_WORDS],resident_crc,program_crc,canary_before[7];
static unsigned char initial_data[96];
#define RESULT ((volatile unsigned *)0x8477c0)
#define VECTOR ((volatile unsigned *)(0x840000+(unsigned)__reset))
#define CANARY(i) (*(volatile unsigned *)(0x847100+256*(i)))
void retention_wake(void);
extern unsigned char retention_boot[];
asm(".section .text.retention_wake,\"ax\"\n.global retention_wake\nretention_wake:\n"
    "tloadr r0,1f\ntmcsr r0\ntloadr r0,1f+4\ntmov sp,r0\ntjl retention_resume\n"
    ".balign 4\n1: .word 0x13,0x848000\n.text\n");
asm(".section .text.retention_boot,\"ax\"\n.global retention_boot\nretention_boot:\n"
    "tloadr r0,1f\ntmov r1,#112\ntstorerb r1,[r0,#0]\ntmov r1,#113\ntstorerb r1,[r0,#1]\n"
    "tloadr r0,1f+4\ntmov r1,#58\ntstorerb r1,[r0,#0]\ntmov r1,#64\ntstorerb r1,[r0,#2]\n"
    "2: tloadrb r1,[r0,#2]\ntshftl r1,r1,#31\ntjmi 2b\ntloadrb r1,[r0,#1]\n"
    "tshftl r1,r1,#28\ntshftr r1,r1,#28\ntadd r1,#16\ntstorerb r1,[r0,#1]\n"
    "tmov r1,#96\ntstorerb r1,[r0,#2]\n3: tloadrb r1,[r0,#2]\ntshftl r1,r1,#31\ntjmi 3b\n"
    "tmov r1,#0\ntstorerb r1,[r0,#2]\ntloadr r0,1f+8\ntstorer r1,[r0,#24]\n"
    "tloadr r1,1f+12\ntstorer r1,[r0,#0]\ntloadr r0,1f+16\ntmov r1,#0\ntstorerb r1,[r0,#1]\n"
    "tmov r1,#255\ntstorerb r1,[r0,#4]\ntloadr r0,1f+20\ntjex r0\n"
    ".org retention_boot+88\n1: .word 0x80060c,0x8000b8,0x800620,0x8816e40,0x800060,0\n.text\n");
static void trace(unsigned stage) { analog_write(0x3a,(analog_read(0x3a)&15)|stage); }
static void reset_entry(void) { asm volatile("tjl __reset" ::: "memory");for(;;) {} }
void retention_resume(void) {
    trace(0x20);
    for(unsigned i=0;i<BOOT_WORDS;i++) VECTOR[i]=vector_words[i];
    unsigned errors=0;
    for(unsigned i=0;i<7;i++) { if(CANARY(i)!=(0xa55a0000u|i)) errors|=1u<<i;CANARY(i)=canary_before[i]; }
    RESULT[1]=resident_crc;RESULT[2]=lab_crc32((const uint8_t *)0x840000,(unsigned)_retention_data_start_-0x840000);
    RESULT[3]=program_crc;RESULT[4]=lab_crc32((const uint8_t *)0x846000,(unsigned)_const_lma-0x6000);
    RESULT[5]=errors;RESULT[6]=analog_read(0x44);RESULT[7]=analog_read(0x7e);
    trace(0x30);
    for(unsigned i=0;i<(unsigned)(_end_data_-_start_data_);i++) _start_data_[i]=initial_data[i];
    RESULT[0]=0x31525055; /* UPR1: committed after both CRC checks and .data restoration. */
    trace(0x40);reset_entry();
}
uint32_t entry(struct lab_call *c) {
    if(!lab_ready(c,4)) return LAB_STATE;
    unsigned us=lab_arg(c,0,10000),size=(unsigned)(_end_data_-_start_data_);
    if(!us || us>100000 || size>sizeof(initial_data)) return LAB_RANGE;
    if(c->arg<20 || c->arg>22) return LAB_BAD_OP;
    analog_write(0x38,0xa5);
    if(analog_read(0x38)!=0xa5) return LAB_VERIFY;
    if(c->arg!=20) {
        trace(0xa0);
        c->api->flash_read(0x6000+(unsigned)_start_data_-0x840000,size,initial_data);
        resident_crc=lab_crc32((const uint8_t *)0x840000,(unsigned)_retention_data_start_-0x840000);
        program_crc=lab_crc32((const uint8_t *)0x846000,(unsigned)_const_lma-0x6000);
        for(unsigned i=0;i<7;i++) { canary_before[i]=CANARY(i);CANARY(i)=0xa55a0000u|i; }
        RESULT[0]=0;
        const unsigned *boot=(const unsigned *)(0x840000+(unsigned)retention_boot);
        for(unsigned i=0;i<BOOT_WORDS;i++) { vector_words[i]=VECTOR[i];VECTOR[i]=boot[i]; }
        VECTOR[BOOT_WORDS-1]=(unsigned)retention_wake|1u;
        asm volatile("" ::: "memory");
    }
    c->api->watchdog(0);
    if(c->arg==22) { reset_entry();return LAB_STATE; }
    cpu_sleep_wakeup_32k_rc(c->arg==20?DEEPSLEEP_MODE:DEEPSLEEP_MODE_RET_SRAM_LOW32K,PM_WAKEUP_TIMER,c->api->tick()+us*16);
    if(c->arg==21) { for(unsigned i=0;i<BOOT_WORDS;i++) VECTOR[i]=vector_words[i];for(unsigned i=0;i<7;i++) CANARY(i)=canary_before[i]; }
    c->api->watchdog(2000);return LAB_STATE;
}
