# Ultimate 2C dongle

Reverse engineering and native C development on the 8BitDo Ultimate 2C Wireless USB receiver.

I only needed XInput from the controller. I changed its Bluetooth firmware to use an Xbox-compatible profile with working rumble, which left the 2.4 GHz dongle sitting unused. I wanted to find out what was inside it and whether it could do something else.

## Hardware

| Item | Finding on this receiver |
| --- | --- |
| Device | 8BitDo Ultimate 2C Wireless 2.4 GHz USB receiver |
| Probable SoC | **Telink TLSR8355F128ET24**; exact ordering code unconfirmed |
| SDK platform | **B87**, build target `MCU_CORE_B87` |
| CPU | 32-bit **TC32** |
| SRAM | **32 KiB**, physical `0x840000–0x847FFF` |
| Flash | **128 KiB SPI NOR** |
| Identification word | `0x5563FA00` at `0x80007C` |
| Silicon ID | `0x5563` |
| Revision byte | `0xFA`, retained as a raw value |
| Flash JEDEC ID | `C8 60 11`; SDK MID `0x1160C8`, GD25LD10C / GD25LD10E driver family |
| Original idle USB | `2DC8:301C` |
| Receiver bootloader USB | `2DC8:3208` |
| Paired XInput USB | `2DC8:310A`, from the preceding receiver research |
| Lab USB CDC | `248A:8002`, product `Ultimate 2C Lab` |
| Telink USB DevSys | `248A:5320` |

B87 is Telink's SDK platform for the TLSR827x/TLSR8355 family; TC32 is the CPU architecture. On this receiver, the B87 target is established by exact RF-table matches in the original firmware and working separately compiled B87 drivers. The Hybee tables match byte for byte in receiver firmware 1.00 and 1.03, and the standalone B87 application boots and runs the hardware tests.

The strongest commercial part match is **TLSR8355F128ET24**. Its memory configuration and USB capability fit the measurements, but the chip marking and package have not been inspected. Neither the full identification word nor the Flash JEDEC ID proves the complete ordering code. SRAM size, Flash capacity and the working SDK target are measured findings; the full part number remains an inference. [Hardware findings](docs/hardware.md) includes the binary matches, memory maps, register observations and test limits. Telink's [platform reference](https://doc.telink-semi.cn/doc/en/software/res/sdk/driver/platform_sdk_handbook_en/) and [TLSR8355 datasheet](https://wiki.telink-semi.cn/doc/ds/DS-TLSR8355-E_Datasheet%20for%20Telink%202.4%20GHz%20RF%20SoC%20TLSR8355.pdf) describe the family and commercial device.

## Lab firmware

Ultimate 2C Lab is a small Telink SDK application for hardware experiments. It boots independently of the 8BitDo application and exposes a USB CDC interface for register access, measurements, Flash maintenance and native C programs. A separate 4 KiB SRAM arena holds an uploaded program, including its constants, initialized data, BSS and DMA buffers. Programs can call resident services and use the public B87 SDK drivers.

## What is available

| Area | Interface and measured coverage |
| --- | --- |
| SDK drivers | Separately compiled B87 analog, timer and Flash ID routines verified; resident firmware and RAM programs use the pinned B87 SDK |
| Native C | 4 KiB programs with writable state, resident SDK imports, synchronous calls and temporary IRQ callbacks |
| USB | Framed CDC command/reply, CRC checks, counters, reconnect handling and a throughput test |
| CPU and memory | SRAM patterns, digital MMIO, analog registers, benchmark and 4–48 MHz clock probes |
| Timers | System tick, timers 0/1/2, IRQ delivery and timed CPU stall |
| Crypto | AES-128 ECB and DMA, hardware RBG output, SDK RNG, 256-bit modular arithmetic, P-256, ECDH, X25519 and host-composed ECDSA |
| ADC | Internal supply measurement and temperature estimate; external-input program included |
| Waveforms and decoders | PWM channels/modes, frame and DMA completion, IR timeout, QDEC and Manchester decoder configuration |
| Serial and audio | UART baud/DMA TX, SPI/I²C configuration, audio/I²S/smartcard clocks; external transfer programs included |
| RF | 15 SDK PHY selections, RSSI scans, bounded raw RX, raw TX and timed carrier |
| Power | Timed suspend, deep sleep, 32 KiB SRAM retention, software and watchdog reset |
| Flash | Backup, application install/update/restore, protection handling, reads and a scratch-sector test |

The full hardware run passed **114 cases**, with **31 external fixture cases skipped**. A 60-second CDC stress test completed **13,002 exchanges**, transferring 6,657,024 payload bytes in both directions, with zero firmware CRC errors, 4.612 ms median latency and 5.302 ms maximum latency. The [hardware report](data/hardware.json) records the results and application hash; [hardware findings](docs/hardware.md) explain what each kind of result establishes.

BLE, Zigbee, Hybee and ANT entries refer to radio PHY support in the SDK. This firmware does not include their networking stacks or implement the controller's original pairing protocol. RX-idle tests returned no matching packets. Peer reception, transmitted waveforms and physical peripheral pins need an external source or instrument. The included fixture tests cover those paths without marking them as verified on this receiver.

## Set up the build

Linux, Python 3.10 or newer, Git, a native C compiler, `curl`, `tar`, `xz` and `libusb` are required. The TC32 toolchain is a separate Linux dependency; it is not an ARM GCC toolchain.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p deps
git clone https://github.com/telink-semi/tc_platform_sdk.git deps/tc_platform_sdk
git -C deps/tc_platform_sdk checkout 19fbf0cd289e558a4c299734380746e91ebdcd3f
curl -fL https://doc.telink-semi.cn/tools/vsc/linux/toolchains/tc32_130_Linux.tar.xz -o deps/tc32_130_Linux.tar.xz
tar -xf deps/tc32_130_Linux.tar.xz -C deps
.venv/bin/python standalone/build.py
.venv/bin/python standalone/exercise.py build
```

The build uses **Telink Platform SDK V3.5.1**, commit `19fbf0cd289e558a4c299734380746e91ebdcd3f`, and expects `deps/tc32/bin/tc32-elf-gcc`. To use existing installations, set `U2C_SDK` to the SDK root and `U2C_TC` to the toolchain's `bin` directory. A TC32 compiler on `PATH` is also accepted. Keep the SDK at the pinned commit: driver substitutions, binary-library extraction and resident imports depend on it.

Build output stays under `build/`. `application.bin` is the 40 KiB receiver application bank; `sdk-image.bin` is the unwrapped SRAM boot image. Only `application.bin` is accepted by the CDC updater. The ELF, disassembly and manifests are retained for debugging and for linking RAM programs. Neither the SDK nor the toolchain is vendored here.

Install the device permission rules as an administrator, then unplug and reconnect the receiver:

```sh
sudo install -m 644 standalone/70-u2c-lab.rules /etc/udev/rules.d/70-u2c-lab.rules
sudo udevadm control --reload-rules
```

The rules use `uaccess` for the active local desktop session. Headless sessions need an appropriate device group or a local rule. The Lab serial port is `/dev/ttyACM*`; commands also accept an explicit `--port`. The VID/PID `248A:8002` comes from the Telink USB demo and is used here for local development.

## Install on an idle receiver

Turn off the controller and connect only the receiver. The stock idle interface is `2DC8:301C`; the receiver update interface is `2DC8:3208`. Installation requires a full backup from that same unit, including its JSON metadata:

```sh
.venv/bin/python tools/flash.py backup --output backups/original.bin &&
.venv/bin/python standalone/install.py --backup backups/original.bin
```

The backup command compares two complete reads. The installer checks the application CRC and build manifest, preserves the bootloader and all bytes outside the application bank, and prints a plan. Apply it explicitly:

```sh
.venv/bin/python standalone/install.py --backup backups/original.bin --write
```

Reconnect the receiver, then check it:

```sh
.venv/bin/python standalone/lab.py info
```

Lab enumerates as `248A:8002 Ultimate 2C Lab`, firmware interface 7. Its application uses Telink startup, drivers and USB code; it contains no 8BitDo executable code. The original bootloader and calibration remain on the receiver. Full backups contain device-specific data and should stay private.

## Run programs and hardware checks

```sh
.venv/bin/python standalone/lab.py run standalone/examples/probe.c --arg 0x1234
.venv/bin/python standalone/exercise.py list
.venv/bin/python standalone/exercise.py test --reset-tests --report build/standalone/hardware.json
.venv/bin/python standalone/lab.py stress --seconds 60 --report build/standalone/stress.json
```

The probe returns `0xC0DE479E`, the chip ID and the current clock. `exercise.py build` builds 29 SDK program variants. The extended runner includes the resident checks, RAM programs, crypto vectors, radio idle checks and optional reset tests. Its full run writes the scratch Flash sector, briefly transmits an RF packet/carrier and resets the device during power tests. See [development](docs/development.md) for narrower runs and external fixture profiles.

RAM programs use `entry(struct lab_call *)`. The runtime supplies the argument, a shared input/output buffer and a service table; SDK drivers retain their normal signatures. IRQ callbacks last for one call. Programs have direct hardware access and must stop DMA and release peripheral state before returning. [The RAM program API](standalone/API.md) covers the ABI, memory layout, program operations and fixtures.

## Update or restore

With Lab running, a new application can be installed over CDC:

```sh
.venv/bin/python standalone/lab.py flash build/standalone/application.bin
.venv/bin/python standalone/lab.py flash build/standalone/application.bin --write
```

The first command prints the plan. Before writing, the updater saves two matching application reads, verifies the Flash protection change and tests the scratch sector with restoration. It writes the application body, verifies it, commits the boot header last, restores protection and reboots. RAM programs must be rebuilt against the new resident ELF because imported addresses can change.

To restore the original application while Lab is running:

```sh
.venv/bin/python standalone/lab.py restore backups/original.bin
.venv/bin/python standalone/lab.py restore backups/original.bin --write
```

For a stock idle receiver or a reachable `2DC8:3208` bootloader, use `tools/flash.py restore --backup backups/original.bin`, then repeat with `--write` after reviewing its plan. Restore writes only the application bank and checks the receiver against the backup. The supported layout is receiver firmware 1.03.

An interrupted application update can leave the bank unbootable. If a write fails, keep the receiver connected and inspect `standalone/lab.py update-status` before power cycling. Preserving the OEM bootloader does not guarantee recovery over USB; an unreachable device may require physical SWS access.

## Repository

- [Hardware findings](docs/hardware.md): identification, memory/Flash layout and measured coverage.
- [Development](docs/development.md): build details, CLI usage, tests and diagnostics.
- [RAM program API](standalone/API.md): services, SDK linking, included programs and fixture contracts.
- [Sources](SOURCES.md): upstream work, dependencies and licensing.

The standalone runtime replaces the OEM-patched slot/overlay loaders. Their sources remain in Git history; the current tree has one RAM execution path. The stock USB backup/install transport remains for first installation and recovery.

Local host and firmware code is GPL-3.0-or-later, with the Telink startup and linked SDK components retaining their Apache-2.0 notices. Vendor firmware is not distributed. This is an independent project, unaffiliated with 8BitDo or Telink.
