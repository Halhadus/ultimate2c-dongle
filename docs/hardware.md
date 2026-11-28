# Hardware findings

Measurements below are from one Ultimate 2C Wireless 2.4 GHz receiver. Native execution, SDK calls, RX scanning and CDC were tested on that device. The enclosure was not opened.

## Identification

| Item | Finding |
| --- | --- |
| CPU | Telink TC32, 32-bit |
| SDK target | `MCU_CORE_B87` |
| Best part match | TLSR8355F128ET24; exact SKU unconfirmed |
| Digital identification word | `0x5563FA00` at `0x80007C` |
| Silicon ID | `0x5563` from `0x80007E–0x80007F` |
| Revision byte | `0xFA` at `0x80007D` |
| SRAM | 32 KiB, physical `0x840000–0x847FFF` |
| Flash | 128 KiB SPI NOR, JEDEC `C8 60 11` |
| Flash family | SDK MID group GD25LD10C / GD25LD10E |
| Idle USB | `2DC8:301C`, HID update channel |
| Paired XInput USB | `2DC8:310A`, from existing receiver research |
| RAM CDC USB | `248A:8002`, Telink demo descriptors |

There is no established public mapping from `0x5563` to the full part number. The measured SRAM, Flash and USB configuration fits TLSR8355F128ET24. Package, GPIO count and PCB routing have not been checked physically. Reading a SPI NOR JEDEC ID does not establish whether Flash is inside or outside the SoC package. The revision byte is retained as a raw value; the B80 SDK's A4 label is not established for this B87 device.

### B87 binary matches

The B87 SDK's compiled driver archive contains the following exact data matches in both receiver images. Addresses are full Flash offsets.

| SDK symbol | Bytes | Firmware 1.03 | Firmware 1.00 |
| --- | ---: | --- | --- |
| `tbl_rf_hybee_2m` | 152 | `0xF8F4` | `0xBA5C` |
| `tbl_rf_hybee_500k` | 152 | `0xFBB8` | `0xBD20` |
| `tbl_rf_hybee_1m` | 144 | `0xFE3C` | `0xBFA4` |
| `tbl_rf_zigbee_250k` | 128 | `0xFAEC` | `0xBC54` |

The compared B85 archive lacks those Hybee tables and has a 112-byte Zigbee table. Shared driver functions alone do not distinguish the platforms. In 1.03, `cpu_set_32k_tick` also matches 92/92 bytes at `0x7C1C`; `rf_set_power_level_index` matches 100 relocation-independent bytes out of its 112-byte section at `0xE5B0`.

This identifies the SDK target. Separately compiled B87 drivers working on the receiver provide execution evidence as well. [compare_sdk.py](../tools/compare_sdk.py) reproduces the RF table search against a local full dump.

## Memory layout

| Physical SRAM | Use |
| --- | --- |
| `0x840000–0x8423FF` | Startup copy of executable code; instruction VMA `0x0000–0x23FF` |
| `0x841000–0x841FFF` | Temporary 4 KiB application overlay within that copy |
| `0x842350–0x8423C7` | 120-byte loader mirror, temporarily used as a trampoline |
| `0x8423C8–0x8423FF` | 56-byte upload slot, instruction VMA `0x23C8` |
| `0x842400–0x8424FF` | Cache tags |
| `0x842500–0x842CFF` | Instruction cache |
| `0x842D00–0x842D5F` | Initialized data |
| `0x842D60–0x843207` | BSS |
| `0x843208–0x847FFF` | Remaining memory and stack; not a reserved application heap |
| `0x844000–0x844FFF` | Temporary staging area, subject to preflight checks |
| `0x848000` | Startup stack top |

Reads at five pairs of addresses separated by `0x8000` returned matching data, including `0x840000/0x848000`, `0x840100/0x848100` and `0x844000/0x84C000`. Together with startup and stack behavior, this supports 32 KiB SRAM. Mirrored addresses do not add capacity.

Code fetch and data addresses differ. The upload slot is physical `0x8423C8`, but its working instruction address is `0x23C8`. A relative call using the Flash offset fetched the original code; an absolute branch to the instruction VMA executed the uploaded code. The host verifies this on each connection with two different constant-return payloads. Readback alone is not an execution test.

The 4 KiB runner swaps the block at `0x841000` with staging at `0x844000`, calls instruction VMA `0x1000`, then swaps back. IRQ enable bit 0 at `0x800643` is temporarily cleared. The trampoline, executable block and staging contents are checked after a returning call. Cache mapping is unchanged.

Preflight requires stack pointer at least `0x845800`, executable boundary byte `0x24` at `0x80060C`, no observed DMA overlap, and all-`FF` staging memory. The measured call-site SP was `0x847EA4`. These checks describe a snapshot; they do not reserve memory against future DMA or arbitrary payload writes.

## Flash layout

| Flash range | Use in this project |
| --- | --- |
| `0x00000–0x05FFF` | Bootloader; preserved |
| `0x06000–0x0FFFF` | 40 KiB application bank; the only region written by the host tool |
| `0x10000–0x1FFFF` | Update, reserved and device-specific data; preserved |
| `0x12000` | Pending-update record checked before writing |
| `0x1E000` | Calibration region used in receiver identity checks |
| `0x1F000` | Signature region described by upstream bootloader research |

Receiver 1.03 has version byte `0x67` at `0x6002`, `KNLT` at `0x6008`, and application length `0x9F44` at `0x6018`. Its little-endian CRC at `0xFF40` is `(~zlib.crc32(full[0x6000:0xFF40])) & 0xFFFFFFFF`. The 1.00 application has a different length and is not supported by the builder or restore validator.

The loader patches the Flash-read wrapper's call at `0xCD96` to `0x8350`. Requests outside the loader selectors replay the displaced instructions and continue at `0xCD9A`. The former media hook at `0x74C8` is restored to its original call to `0x7288`.

| Application bank | SHA-256 |
| --- | --- |
| Stock 1.03 | `15caaa7c705629c768dc7c22417abf047cb06b499376c5c8b8fe14c0f606028c` |
| Xbox/media 1.03 | `816f85bdde0947fa97767c34dce7794dad02bbe2d597e595ec7d856ad391ef0e` |
| Loader v2 | `d2c7b8ad907fe5bf9578d80d5a0d320c9d7be33bbd6c01a6e70e613db40c8134` |

These hash only `[0x6000,0x10000)`, not a full device backup. The generated loader bank must match its reference hash before the builder writes an output file.

## Peripheral observations

Digital MMIO reads worked at the GPIO block starting at `0x800580`. Example values were `40 7F 1F 00` at `0x800580`, `00 FF 9B 00` at `0x800584`, and `00 DF DF 00` at `0x800588`. PA input changed between reads. The system tick at `0x800740` advanced.

Analog register 1 returned `0x4D` through both the OEM routine and the separately compiled SDK driver. An initial `0x00–0x0F` analog snapshot was `18 4D A4 4F 48 02 CE 00 00 44 40 B8 C4 80 30 00`. These are configuration values, not part-number fields.

The SDK probe calls `analog_read(1)`, checks the timer across `sleep_us(4)`, and calls `flash_read_mid()`. Its hardware result was `0x4D1160C8`. Returning execution and memory restoration both completed.

OTP access remains unverified. An earlier probe using a different platform's register assumptions returned zeros throughout. That result does not establish OTP contents, presence or absence. GPIO register access also does not establish which pins are available on the PCB. UART, SPI, I²C, ADC, PWM and other SDK peripherals require their own board and hardware tests.

## RF

Three idle RF register snapshots ranked Private 1M at 13/15 common fields, ahead of BLE 1M at 12/15. The two Private 1M differences were `0x0402: 41 != 44` and `0x0405: 05 != 04`. RF/ZB clock gating was enabled; RX and TX enable bits were clear and RF IRQ status was zero. Configuration similarity does not establish an active PHY or packet format.

The scanner uses the B87 `rf_set_channel()` driver, manual RX and live RSSI at `0x800441`. Each channel gets 150 µs settling followed by 16 samples spaced by 10 µs; the peak raw byte is reported as `raw - 110` dBm. RF DMA and access-code filtering are disabled during measurement. No TX is initiated. Saved configuration bytes are restored, but full RF state restoration is not established; power cycle after a session.

The 1 MHz scan covered 79 frequencies in two sweeps, with 158 per-frequency measurements and 40 native calls. Executable SRAM and staging restoration passed.

| Measurement | Result |
| --- | --- |
| Range | 2402–2480 MHz |
| Sweep 1 peak | −58 dBm estimate at 2446 MHz |
| Sweep 2 peak | −75 dBm estimate at 2428 MHz |
| Lowest peak estimate | −106 dBm |
| Median of all 158 per-frequency peaks | −97 dBm |

[data/rf-energy.csv](../data/rf-energy.csv) contains the per-frequency summary from that scan. It describes one local RF environment. A 1 MHz tuning step is not a resolution bandwidth measurement. Packet capture, I/Q capture, protocol recognition, Wi-Fi decoding and calibrated power measurements have not been demonstrated.

## USB CDC

A 2824-byte RAM application took over USB, enumerated a Linux ACM port, and answered:

```text
ping: PONG B87 RAM CDC
chip: 0x5563FA00
tick: 0x0567CFE8 0x05741818
PASS: native USB CDC command/response
```

Its linked layout was 2256 bytes of code, 328 bytes of read-only data, 8 bytes of initialized data and 232 bytes of BSS. The reference flat image includes zeroed BSS. The application disables IRQs, watchdog, RF and DMA, retains the OEM USB clock/pin/calibration setup, detaches USB, resets its controller and polls the SDK USB stack.

This supports writable global state and a persistent loop for the powered session. It depends on OEM startup and is not a standalone cold-boot firmware. Reset recovery and long-duration operation have not been established. Reconnecting the receiver loads the Flash-resident SRAM loader again.
