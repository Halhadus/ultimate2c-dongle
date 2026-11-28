/* Reads only documented B87 digital registers. Intentionally larger than the original slot. */
unsigned int entry(unsigned int arg) {
    volatile unsigned int *gpio = (volatile unsigned int *)0x800580u;
    unsigned int a = gpio[0], b = gpio[1], c = gpio[2], d = gpio[3];
    return (a ^ (b << 3) ^ (c >> 5) ^ (d << 7)) + arg;
}
