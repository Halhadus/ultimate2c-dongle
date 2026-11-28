# Ultimate 2C dongle

Reverse engineering and native C development on the 8BitDo Ultimate 2C Wireless USB receiver.

I only needed XInput from the controller. I changed its Bluetooth firmware to use an Xbox-compatible profile with working rumble, which left the 2.4 GHz dongle sitting unused. I wanted to find out what was inside it and whether it could do something else. Everything here was done over USB, with the case closed and no controller connected.

The receiver runs native TC32 C code uploaded to SRAM. The default firmware is a small loader patched into receiver firmware 1.03. It provides a common starting point for peripheral experiments, USB applications and RF work.

## What works

| Feature | Result on the receiver |
| --- | --- |
| Platform | Telink B87; TC32 CPU, 32 KiB SRAM, 128 KiB SPI NOR |
| Identification | Silicon ID `0x5563`, revision byte `0xFA`, JEDEC `C8 60 11` |
| Native C | 56-byte slot, 120-byte overlay and 4 KiB overlay tested |
| SDK drivers | Separately compiled B87 analog, timer and Flash ID routines tested |
| Memory access | Live digital MMIO and SRAM reads; analog bus access |
| RF | Receive-only RSSI scans from 2402 to 2480 MHz |
| USB CDC | RAM application enumerates as a serial port and answers commands |

The strongest commercial part match is **TLSR8355F128ET24**. B87 is established by binary matches and working drivers; the exact orderable part number is still unconfirmed. BLE, Zigbee, RF transmission and access to physical peripheral pins have not been demonstrated. See [the hardware findings](docs/hardware.md) for the measurements and limits.

## Getting started

The host tools support Linux and Python 3.10 or newer. Install `libusb` through your distribution and create a Python environment:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Use Telink's [TC32 Linux toolchain](https://doc.telink-semi.cn/tools/vsc/linux/toolchains/tc32_130_Linux.tar.xz) and [Platform SDK](https://github.com/telink-semi/tc_platform_sdk) commit `19fbf0cd289e558a4c299734380746e91ebdcd3f` (V3.5.1):

```sh
mkdir -p deps
git clone https://github.com/telink-semi/tc_platform_sdk.git deps/tc_platform_sdk
git -C deps/tc_platform_sdk checkout 19fbf0cd289e558a4c299734380746e91ebdcd3f
curl -fL https://doc.telink-semi.cn/tools/vsc/linux/toolchains/tc32_130_Linux.tar.xz -o deps/tc32_130_Linux.tar.xz
tar -xf deps/tc32_130_Linux.tar.xz -C deps
```

The expected compiler is `deps/tc32/bin/tc32-elf-gcc`. An existing installation also works: set `U2C_TC` to its `bin` directory and `U2C_SDK` to the SDK root. A compiler found on `PATH` is used when `U2C_TC` is unset. The SDK and toolchain are separate dependencies.

### Install the loader

Connect only the idle receiver (`2DC8:301C`). The controller should be off. Take a full backup before changing firmware:

```sh
.venv/bin/python tools/flash.py backup --output backups/original.bin
.venv/bin/python firmware/build_loader.py backups/original.bin
.venv/bin/python tools/flash.py restore --backup backups/original.bin --image build/loader.bin
```

The backup command compares two full reads. The builder accepts stock 1.03, the [Xbox/media 1.03 application](https://github.com/Halhadus/ultimate2c-xbox-media), or loader v2. Other images are refused. It always generates the same tested application, preserving everything outside `0x6000–0xFFFF` from your backup. Full backups contain device-specific data; keep yours locally.

The last command prints the write plan. Apply it with:

```sh
.venv/bin/python tools/flash.py restore --backup backups/original.bin --image build/loader.bin --write
```

Unplug and reconnect the receiver. If loader v2 is already installed, start below. The loader replaces the receiver's media hook and is intended for development. A failed Flash update can require physical recovery; retaining the bootloader does not guarantee USB recovery from every failure.

### Run C code

```sh
.venv/bin/python tools/ramloader.py test
.venv/bin/python tools/ramloader.py run examples/math.c 0x1234
.venv/bin/python tools/sdk_run.py
.venv/bin/python tools/ramloader.py
```

The arithmetic example returns `0xC0DE479E`; the SDK probe returned `0x4D1160C8` on this receiver. The interactive `ram>` console has `help`, `inspect`, `reg`, `sram`, `run`, `run-wide` and `run-large` commands. [Writing payloads](docs/development.md) covers their memory layouts and SDK linking.

### Try the included applications

```sh
.venv/bin/python tools/rf_inspect.py
.venv/bin/python tools/rf_scan.py --step 1 --sweeps 2 --csv build/scan.csv
```

RF inspection reads the current configuration. The scanner uses manual RX and reports uncalibrated peak RSSI estimates. Unplug and reconnect after an RF session.

The CDC application takes over USB until the next power cycle:

```sh
.venv/bin/python tools/cdc_ram.py --launch
.venv/bin/python tools/cdc_terminal.py --test
.venv/bin/python tools/cdc_terminal.py
```

It provides `ping`, `chip`, `tick` and `help`. The host reports the new `/dev/ttyACM*` port. During the transition the HID request times out because the application never returns; successful CDC enumeration and replies confirm the launch. Its `248A:8002` identity comes from the Telink demo and is used for local development.

Device permissions apply to both HID and the serial port. If access is denied, use your distribution's device group or udev setup; running the affected host command with `sudo .venv/bin/python ...` also worked during testing. Build as your normal user. Reconnecting exits CDC and restores the loader.

### Restore your application

```sh
.venv/bin/python tools/flash.py restore --backup backups/original.bin
.venv/bin/python tools/flash.py restore --backup backups/original.bin --write
```

This restores only the 1.03 application bank. Reconnect first if a RAM application owns USB. The Flash tool can also use a reachable receiver bootloader, but this project's restore validator supports the 1.03 layout only.

## Project notes

- [Hardware findings](docs/hardware.md): identification, memory map, firmware layout and test results.
- [Development](docs/development.md): C ABI, loader protocol, SDK drivers and USB applications.
- [Sources](SOURCES.md): dependencies, attribution and reference artifacts.

Host tools and local firmware sources are GPL-3.0-or-later. Vendor firmware is obtained from your own receiver and is not included. Telink SDK components retain their own notices. This is an independent project, unaffiliated with 8BitDo or Telink.
