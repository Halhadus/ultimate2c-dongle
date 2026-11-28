/* Native B87 driver smoke test; no flash programming or RF transmission. */
#include "analog.h"
#include "flash.h"
#include "timer.h"

unsigned int entry(unsigned int arg) {
    unsigned char a = analog_read(1);
    unsigned long start = clock_time();
    sleep_us(4);
    if ((unsigned long)(clock_time() - start) < 64) return 0xE0010001u;
    unsigned int mid = (unsigned int)flash_read_mid();
    return ((unsigned int)a << 24) | (mid & 0xFFFFFFu);
}
