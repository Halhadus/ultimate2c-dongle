# Developing on the receiver

The default firmware exposes a native execution interface over the receiver's existing HID channel. Host tools compile C, verify the uploaded bytes, and call them with a 16-bit argument. There is no interpreter or C runtime on the receiver. A payload has the same hardware access as the firmware.

## Returning payloads

The entry point is `unsigned int entry(unsigned int arg)`. Input is `0–65535`; the return value is 32 bits. Preserve the compiler's TC32 calling convention and return normally. Use short routines: the 4 KiB runner disables IRQs and the OEM USB handler waits for the result.

| Tool | Instruction VMA | Limit | Intended use |
| --- | --- | ---: | --- |
| `ramloader.py run` | `0x23C8` | 56 bytes | Small self-contained functions |
| `ramloader.py run-wide` | `0x2350` | 120 bytes | Larger self-contained functions |
| `ramloader.py run-large` | `0x1000` | 4096 bytes | Short functions without writable static storage |
| `sdk_run.py` | `0x1000` | 4096 bytes | B87 SDK drivers, `.ram_code` and correctly mapped `.rodata` |

```sh
.venv/bin/python tools/ramloader.py run-large examples/wide_test.c 0x1234
.venv/bin/python tools/sdk_run.py examples/sdk_probe.c --driver analog --driver timer --driver flash
```

The simple runners put code and literal pools into the instruction section. Use `sdk_run.py` when C accesses read-only objects by pointer: it gives `.rodata` its physical SRAM data address. Returning runners reject `.data` and `.bss`; put mutable state on the stack or pass results through the return value. No libc is linked.

`sdk_run.py` accepts any top-level B87 driver C file present in the pinned SDK by its stem, for example `--driver gpio`, `--driver adc`, `--driver uart`, `--driver spi` or `--driver i2c`. Repeat `--extra-source path/to/helper.c` for additional translation units. `--rf-library` links `chip/B87/drivers/lib/libdriver.a`. Only referenced sections survive `--gc-sections`. Drivers with further dependencies may need more objects, and the complete linked image must still fit 4 KiB. Including a driver does not establish that its peripheral or pins work on this board.

```sh
.venv/bin/python tools/sdk_run.py --build-only
.venv/bin/python tools/rf_scan.py --build-only
.venv/bin/python tools/cdc_ram.py
```

These commands compile without opening a USB device. SDK and CDC builds leave ELF, BIN and disassembly under `build/`. All compiler and linker errors stay on stderr. Use the pinned SDK and matching TC32 toolchain when comparing reference hashes.

## USB applications and writable state

[firmware/cdc_ram.c](../firmware/cdc_ram.c) is a working nonreturning application. Its SDK build includes USB control requests, descriptors, CDC endpoints, analog, timer and string support. The linker and ELF packer map code at instruction VMA `0x1000`, constants/data at corresponding physical SRAM addresses, and explicitly zero BSS. The entire image, including BSS, must fit 4096 bytes.

To extend the application, edit its command handler, or build a separate C source:

```sh
.venv/bin/python tools/cdc_ram.py --source firmware/cdc_ram.c
.venv/bin/python tools/cdc_ram.py --source firmware/cdc_ram.c --launch
```

The source option replaces the application's translation unit; it uses the same USB dependencies and entry ABI. The supplied application checks argument `0x4344` and identification word `0x5563FA00` before taking USB ownership. Keep equivalent startup checks when adapting it. For a different USB device class, the demo configuration, descriptor sources and build dependencies must also be changed.

The launcher uses the 4 KiB swap trampoline, but the application never returns, so it does not swap memory back. HID disconnects and the host waits for a newly enumerated CDC port. Do not run HID tools during a CDC session. `exit` closes the host terminal; only reconnecting the receiver exits this application.

## Loader protocol

Loader requests use `app.read(channel, address, 4)` on HID report channel `0x81`. Replies are little-endian 32-bit values. Normal Flash reads remain available. Selector requests can write SRAM or execute code despite using the existing read transport.

| Selector | Encoded address | Operation |
| --- | --- | --- |
| `0xC4` | `0xC4000000` | Handshake; returns physical slot `0x8423C8` |
| `0xC1` | `0xC1000000 \| (index << 16) \| value16` | Write/readback a slot halfword; index `0–27` |
| `0xC3` | `0xC3000000 \| (index << 16)` | Independently read a slot halfword |
| `0xC5` | `0xC5000000 \| arg16` | Call absolute instruction VMA `0x23C8` |
| `0xC2` | `0xC2000000 \| arg16` | Legacy relative-call diagnostic; not used for payload execution |

The host forces `0xC5` and verifies 42 and 99 from separate constant-return uploads on every session. Execute requests are sent with one attempt; automatically retrying a native call could repeat its side effects. An upload is marked executable only after write echoes and full readback match.

`reg OFFSET [SIZE]` and `sram OFFSET [SIZE]` perform aligned 32-bit reads. Size must be a multiple of four, from 4 to 4096. SRAM offsets stay within 32 KiB; MMIO offsets within `0x10000`. `save-sram OFFSET SIZE FILE` creates a new file. Some peripheral reads can clear flags or have other side effects.

## Failure and recovery

A payload can corrupt memory, change hardware configuration or hang the CPU. There is no hardware sandbox. Avoid Flash/OTP programming, cache remapping and unrelated pin or clock changes unless your application deliberately implements them. A normal power cycle discards SRAM payloads; it cannot undo a payload that writes nonvolatile storage.

On a native timeout or uncertain execution state, reconnect before issuing further commands. The large runner deliberately avoids additional SRAM writes after an uncertain native call. Returning payloads restore their memory blocks on successful completion; RF applications still require a power cycle to restore the OEM RF initialization.

The Flash tool compares the receiver's bootloader and calibration bytes against the supplied full backup, rejects pending updates, writes only the application bank, verifies its body before committing the first chunk, and reads the full bank back. The initial write plan performs reads only. Recovery still requires a working USB application or reachable receiver bootloader.

## Offline checks

The repository includes instruction-level tests for the loader and swap trampoline, plus host bounds and ELF packing checks. They do not substitute for a receiver test.

```sh
PYTHONPATH=tools .venv/bin/python tests/test_host.py
PYTHONPATH=tools .venv/bin/python tests/test_large.py
PYTHONPATH=tools .venv/bin/python tests/test_images.py
PYTHONPATH=tools .venv/bin/python tests/test_flash.py
PYTHONPATH=tools .venv/bin/python tests/test_loader.py
```

The last test requires `build/loader.bin` from a supported local backup. An alternate image can be selected through `U2C_TEST_IMAGE`. The reference CDC binary is provided for comparison; use the source builder and launcher to run the application.
