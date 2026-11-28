# Hardware findings

These findings come from one Ultimate 2C Wireless 2.4 GHz receiver, tested over USB with its enclosure closed. The [recorded hardware run](../data/hardware.json) contains 114 passing cases and 31 skipped external fixture cases. Register readback, peripheral completion and a known-answer comparison establish different levels of coverage; the report identifies the assessment used for each case.

## Identification

| Item | Finding |
| --- | --- |
| CPU | Telink TC32, 32-bit |
| SDK target | B87 (`MCU_CORE_B87`) |
| Best commercial part match | TLSR8355F128ET24; exact ordering code unconfirmed |
| Identification word | `0x5563FA00` at digital address `0x80007C` |
| Silicon ID | `0x5563` at `0x80007E–0x80007F` |
| Revision byte | `0xFA` at `0x80007D`, retained as a raw value |
| SRAM | 32 KiB, physical `0x840000–0x847FFF` |
| Flash | 128 KiB SPI NOR; JEDEC `C8 60 11`, SDK MID `0x1160C8` |
| Flash driver family | GD25LD10C / GD25LD10E MID group |
| Stock idle USB | `2DC8:301C` |
| Stock receiver bootloader USB | `2DC8:3208` |
| Paired XInput USB | `2DC8:310A`, from the preceding receiver research |
| Lab CDC USB | `248A:8002`, product `Ultimate 2C Lab` |
| Telink USB DevSys | `248A:5320` |

B87 is the SDK platform name for the TLSR827x/TLSR8355 family, as listed in Telink's [driver handbook](https://doc.telink-semi.cn/doc/en/software/res/sdk/driver/platform_sdk_handbook_en/). It selects the B87 register definitions, startup and drivers; it is not the receiver's complete commercial part number. TC32 names the CPU architecture.

There is no established public mapping from silicon ID `0x5563` to the full ordering code. SRAM size, Flash capacity and USB capability fit TLSR8355F128ET24. Package, bonded GPIO count and PCB routing have not been checked physically. The Flash JEDEC ID does not establish whether the memory is inside or outside the SoC package. The B80 SDK's revision labels have not been established for this B87 device.

SRAM reads at five address pairs separated by `0x8000` matched, including `0x840000/0x848000`, `0x840100/0x848100` and `0x844000/0x84C000`. Together with startup and stack behavior, this supports 32 KiB SRAM. Mirrored addresses do not add capacity.

### B87 binary identification

The pinned B87 SDK library contains the following exact RF table matches in the original receiver applications. Addresses are full Flash offsets.

| SDK symbol | Bytes | Firmware 1.03 | Firmware 1.00 |
| --- | ---: | --- | --- |
| `tbl_rf_hybee_2m` | 152 | `0xF8F4` | `0xBA5C` |
| `tbl_rf_hybee_500k` | 152 | `0xFBB8` | `0xBD20` |
| `tbl_rf_hybee_1m` | 144 | `0xFE3C` | `0xBFA4` |
| `tbl_rf_zigbee_250k` | 128 | `0xFAEC` | `0xBC54` |

The compared B85 library lacks the Hybee tables and has a 112-byte Zigbee table. In 1.03, `cpu_set_32k_tick` matches 92/92 bytes at `0x7C1C`; `rf_set_power_level_index` matches 100 relocation-independent bytes out of its 112-byte section at `0xE5B0`. Shared functions alone would not distinguish the platforms. The RF tables, working separately compiled B87 drivers and the standalone B87 application provide independent evidence for the SDK target.

`tools/compare_sdk.py` reproduces the table search against a local 128 KiB dump. Vendor dumps are not included.

## Standalone SRAM layout

| Physical address | Use |
| --- | --- |
| `0x840000–0x845FFF` | Resident code, constants, initialized data and BSS; linker-enforced limit |
| `0x846000–0x846FFF` | 4 KiB native program arena |
| `0x847000–0x8470FF` | Instruction cache tags |
| `0x847100–0x8478FF` | Instruction cache storage; retention probes temporarily use canaries and a result record here |
| `0x847900–0x847FFF` | Main stack space above cache storage; stack starts at `0x848000` and grows down |

The tested resident boot image is 22,944 bytes. BSS ends at `0x845FC0`, leaving only 64 bytes before the program arena. A separate 384-byte IRQ stack is included in resident BSS. The linker enforces the resident and program limits; it does not detect stack exhaustion.

Instruction and data addresses differ. Resident instructions start at VMA `0`; program instructions start at VMA `0x6000`, while their physical data address is `0x846000`. Linker scripts give constants and writable objects physical SRAM addresses. Using a Flash offset as a branch target does not execute the corresponding SRAM code.

Programs share all 4096 arena bytes between code, constants, `.data`, `.bss` and static DMA storage. Resident code and SDK calls use the main stack. Larger SDK operations can be composed on the host across several programs, as in the included ECDSA implementation.

## Original receiver 1.03 SRAM layout

The OEM application has a different executable/cache boundary from Lab. Its startup and live memory observations give this layout:

| Physical SRAM | Original application use |
| --- | --- |
| `0x840000–0x8423FF` | Startup copy of executable code; instruction VMA `0x0000–0x23FF` |
| `0x842400–0x8424FF` | Cache tags |
| `0x842500–0x842CFF` | Instruction cache |
| `0x842D00–0x842D5F` | Initialized data |
| `0x842D60–0x843207` | BSS |
| `0x843208–0x847FFF` | Remaining SRAM and stack; not a reserved application heap |
| `0x848000` | Startup stack top |

The measured call-site stack pointer was `0x847EA4`; the executable boundary byte at `0x80060C` was `0x24`. The retired OEM-based runners verified execution in a 56-byte slot at physical `0x8423C8` / instruction VMA `0x23C8`, a 120-byte region at `0x842350` / VMA `0x2350`, and a 4 KiB overlay at `0x841000` / VMA `0x1000`. The overlay used temporary staging at `0x844000` and checked executable/staging restoration after returning. Those addresses describe the OEM-based layout and are not allocations in the standalone runtime.

The absolute instruction address matters: branching using the Flash offset fetched the original code, while the SRAM instruction VMA executed the uploaded code. Distinct constant-return programs verified execution independently of memory readback.

## Flash layout

| Flash range | Use |
| --- | --- |
| `0x00000–0x05FFF` | Original bootloader, preserved |
| `0x06000–0x0FFFF` | 40 KiB application bank |
| `0x10000–0x1CFFF` | Reserved/update storage, preserved; pending-update record at `0x12000` |
| `0x1D000–0x1DFFF` | Lab scratch sector; backed up and restored by its test |
| `0x1E000–0x1EFFF` | Calibration sector, preserved |
| `0x1F000–0x1FFFF` | Signature sector, preserved |

Application install/update/restore writes only `0x6000–0xFFFF`. The scratch test separately writes `0x1D000–0x1DFFF`. Ordinary commands do not program the bootloader, calibration or signature sectors. Arbitrary native C has no such isolation.

The receiver 1.03 application header has version byte `0x67` at `0x6002`, `KNLT` at `0x6008`, and validation length `0x9F44` at `0x6018`. Its CRC at `0xFF40` is `(~zlib.crc32(full[0x6000:0xFF40])) & 0xFFFFFFFF`. Lab uses that wrapping format around a Telink SRAM boot image and places `U2CLAB1\0` at `0xFF00`. The header's length field describes the receiver bank format; the startup copy length separately describes the resident image.

| Application bank `[0x6000,0x10000)` | SHA-256 |
| --- | --- |
| Original receiver 1.03 | `15caaa7c705629c768dc7c22417abf047cb06b499376c5c8b8fe14c0f606028c` |
| Xbox/media 1.03 application | `816f85bdde0947fa97767c34dce7794dad02bbe2d597e595ec7d856ad391ef0e` |
| Retired OEM-based loader v2 | `d2c7b8ad907fe5bf9578d80d5a0d320c9d7be33bbd6c01a6e70e613db40c8134` |
| Lab, interface 7, recorded hardware run | `cd33479dab17d9f137fbc2edf402cc3df417e33a34cac2d99867162edf250c0b` |

These identify application banks, not complete unit backups. The 1.00 application has a different layout and is not supported by the installer/restore validator.

On this Flash, status `0x10` protects the lower application region. The updater clears the documented BP bits, verifies the change, writes and reads back the application, then restores the previous protection. It preserves other status bits. A scratch erase/program/readback test precedes application erasure. The boot header is committed after body verification. Power loss during either operation can leave modified Flash; a retained bootloader alone is not a recovery guarantee.

## Digital and analog observations

The GPIO block starts at digital MMIO `0x800580`. Recorded reads include:

| Address | Four bytes read |
| --- | --- |
| `0x800580` | `40 7F 1F 00` |
| `0x800584` | `00 FF 9B 00` |
| `0x800588` | `00 DF DF 00` |

PA input changed between reads, and the system tick at `0x800740` advanced. These are live peripheral values, not fixed identity fields.

Analog register `0x01` returned `0x4D` through both the OEM routine and a separately compiled SDK driver. A recorded `0x00–0x0F` analog snapshot was:

```text
18 4D A4 4F 48 02 CE 00 00 44 40 B8 C4 80 30 00
```

The SDK probe called `analog_read(1)`, checked the timer across `sleep_us(4)` and called `flash_read_mid()`. It returned `0x4D1160C8`; native return and memory restoration completed. This provides direct driver-execution evidence in addition to binary matching. The snapshot describes configuration under that application and should not be treated as required startup values for Lab.

A probe based on another platform's OTP register assumptions returned zeros. It did not establish OTP contents, presence or absence; OTP access/programming remains unverified on this receiver. GPIO register access likewise does not identify package bonding or PCB routing.

### USB application execution

An OEM-started 2824-byte SRAM CDC application enumerated a Linux ACM port and answered `ping`, `chip` and `tick`. Its chip reply was `0x5563FA00`; its linked image contained 2256 bytes of code, 328 bytes of read-only data, 8 bytes of initialized data and 232 bytes of BSS. The flat image included zeroed BSS. It used the SDK's polled USB stack and the OEM clock/pin/calibration setup, establishing writable global state and a persistent native loop in that memory layout.

The current standalone image supplies its own SDK startup and initialization and has separately passed reset, retention and transport stress tests. The OEM-started CDC image is an execution measurement, not the firmware to install from the current tree.

## Measured coverage

| Area | Result and limit |
| --- | --- |
| USB | Framing through 256-byte payloads; 13,002 stress exchanges in 60 s, zero firmware CRC errors |
| SRAM/native | 4 KiB memory patterns, native argument/return, writable state and timer IRQ callbacks passed |
| Clocks | 4, 6, 8, 12, 16, 24, 32 and 48 MHz bounded probes passed; a retained result recovered the lost 4 MHz USB reply |
| Timers | Three counters, three IRQ sources and three stall paths passed |
| AES | NIST AES-128 ECB vector and DMA encrypt/decrypt through 2032 bytes passed |
| PKE/ECC | 256-bit add/subtract/multiply/inverse, P-256 point operations, ECDH, X25519 vectors and composed ECDSA passed |
| Random output | SDK RNG variation and direct hardware RBG sampling passed; no entropy certification |
| ADC | Supply 3332 mV and temperature estimate 31 °C in the recorded run; reference 1172 mV |
| PWM/UART/IR | Internal frame/DMA/TX completion and IR timeout passed; pin waveforms unmeasured |
| QDEC/MDEC and buses | Configuration/readback passed; no quadrature/Manchester/bus peer input supplied |
| Oscillators | SDK RC32K/RC24M/RC48M calibration calls completed and clock state was restored; absolute accuracy unmeasured |
| Power | Suspend, deep sleep, 32 KiB retention and software/watchdog reset passed; current consumption unmeasured |
| RF | Configuration, RSSI and bounded RX in 15 PHY selections passed; packet TX-complete and a 10 ms carrier command completed |

AES DMA jobs include a four-byte little-endian length followed by complete AES blocks. The tested direct job limit is 256 payload bytes. Larger direct jobs stalled or returned incomplete data, so the firmware splits larger transfers into jobs of at most 256 bytes. A 2048-byte staging buffer accommodates 2032 payload bytes. The test compares all output bytes for 13 lengths spanning chunk boundaries, then checks RISC AES again. DMA waits are bounded and pending requests are disabled on exit.

The 16 MHz system timer remains the timing reference across CPU clock probes. A temporary clock change has a 500 ms lease; polling restores 24 MHz. A completed probe stores a generation and result so the host can recover a measurement after a lost reply without repeating the clock change.

Timer2 shares its counter with the watchdog. Enabling the runtime watchdog takes ownership of Timer2, stops the counter, resets its mode/capture, acknowledges its status and IRQ, then rearms the watchdog. Disabling the watchdog leaves Timer2 available to the program. A stale timer compare must not survive rearming because it can prevent suspend entry.

### Suspend and retention

Timed suspend preserved the uploaded program and reported timer wakeup after 10.018 ms. The direct CDC reply was lost; the host reconnected and read a completed result from that same RAM program. It does not repeat the sleep request. A reset that loses the program is a failure, even if CDC returns.

Deep sleep and 32 KiB retention returned to Lab CDC with analog marker `0xA5` at register `0x38`. The retention test also compared resident/program CRC pairs and checked seven upper-SRAM canaries: both CRC pairs matched and the canary error mask was zero. Raw wake status was `0x86`, retention mode `0x03`, and the SDK retention-wake flag was set.

Retention uses a temporary SRAM wake entry that restores the reset-entry bytes, records memory checks, restores initialized resident data and enters startup. Startup initializes `pm_tim_recover` before SDK wake initialization. The test validates memory retention followed by a fresh runtime session; it does not resume a suspended C call. The 16 KiB retention mode cannot preserve the resident image and arena. The OEM bootloader clears analog `0x3C`, so it is not used for the application marker.

### Radio

The exposed PHY selections are BLE 1M/2M, BLE 1M/2M without PN, BLE LR 500K/125K, Private 250K/500K/1M/2M, Zigbee 250K, Hybee 500K/1M/2M and ANT. Each completed configuration, RSSI sampling and bounded idle receive on the receiver. Idle receive recorded zero packets and zero valid CRCs.

RSSI scans cover 2402–2480 MHz in 1 MHz steps. The raw byte and average are available; CLI values use the SDK-style `raw - 110` dBm estimate. This is not calibrated power or a measured resolution bandwidth. PHY table selection does not verify protocol interoperability. TX-complete is an internal flag, not a measurement of radiated output.

Peer packet reception, single-antenna CTE IQ capture, antenna switching, external audio/serial/decoder inputs and physical GPIO behavior remain unverified. Thirty-one fixture cases are included for known sources and instruments. Package pin availability and board routing must be established before connecting them. OTP contents and programming have not been established on this unit.

### Original idle RF configuration and scan

Three OEM idle RF register snapshots matched Private 1M in 13 of 15 compared common fields, versus 12 of 15 for BLE 1M. The Private 1M differences were `0x0402: 41 != 44` and `0x0405: 05 != 04`. RF/ZB clock gating was enabled, RX/TX enable bits were clear and RF IRQ status was zero. This is a configuration comparison; it does not identify the active over-the-air packet format or the controller's pairing protocol.

The recorded receive-only scan used the B87 `rf_set_channel()` driver, manual RX and live RSSI at `0x800441`, with RF DMA and access-code filtering disabled. Each frequency had 150 µs settling followed by 16 samples spaced by 10 µs. The 1 MHz step covered 79 frequencies in two sweeps, giving 158 per-frequency measurements across 40 native calls. Executable SRAM and staging restoration passed. Saved configuration bytes were restored, while complete RF-state restoration was not established for that OEM-based scanner.

| Measurement | Recorded result |
| --- | --- |
| Range | 2402–2480 MHz |
| Sweep 1 peak | −58 dBm estimate at 2446 MHz |
| Sweep 2 peak | −75 dBm estimate at 2428 MHz |
| Lowest peak estimate | −106 dBm |
| Median of all 158 per-frequency peaks | −97 dBm |

[data/rf-energy.csv](../data/rf-energy.csv) retains the per-frequency summary. These observations describe one local RF environment and use the uncalibrated `raw - 110` estimate. A tuning step is not a resolution bandwidth measurement. They do not establish packet decoding, Wi-Fi decoding or calibrated output power.

## DevSys observations

The `248A:5320` interface accepted extended BDT chip-ID reads and focused SRAM reads. A retention capture recovered matching CRC pairs and zero canary errors, but full SRAM and analog captures did not complete reliably. Subsequent requests could return I/O or PIPE errors, including standard USB requests. `standalone/devsys.py` preserves partial results; this path is a diagnostic aid, not the normal runtime or a proven recovery/flashing method.
