# Development

The repository has two USB paths: the retained stock transport for backup/first installation, and the Lab CDC runtime for experiments and later application updates. Native programs use the CDC runtime. The former OEM slot and swap-overlay loaders are no longer part of the working tree.

## Build products

Run the commands in the root [README](../README.md) to install the pinned SDK and TC32 toolchain. `standalone/build.py` builds the resident image and an independent Flash protection helper. `standalone/exercise.py build` builds the SDK programs and a header/symbol index.

| Output under `build/standalone/` | Purpose |
| --- | --- |
| `application.bin` | 40 KiB receiver application bank for install/update |
| `sdk-image.bin` | Flat SRAM boot image before receiver wrapping |
| `sdk-image.elf`, `sdk-image.lst`, `link.map` | Symbols, disassembly and placement |
| `manifest.json` | SDK revision, section addresses, sizes and hashes |
| `flash-control/` | Self-contained SRAM program for Flash protection, including older Lab builds |
| `programs/<name>/` | Program ELF/BIN, disassembly, link map and manifest |
| `programs/index.json` | Public SDK header functions, linkable symbols and all program manifests |

Build output is not tracked. Keep the resident ELF and application together: programs import absolute addresses from that ELF and their manifests bind those imports to the application SHA-256. After a resident rebuild, rebuild programs before loading them.

`U2C_SDK` selects the Platform SDK checkout. `U2C_TC` selects the directory containing `tc32-elf-gcc`, `ld`, `ar`, `nm` and `objdump`. The build checks the SDK Git revision and expected source patterns. The SDK checkout is not edited. Local substitutions adapt CDC transport, ADC GPIO setup, AES DMA timeouts and MDEC IRQ acknowledgement; [sources](../SOURCES.md) describes their origins. The build extracts a checked 68-byte SDK timer-recovery routine so its surrounding PM implementation does not consume resident SRAM.

## A first program

`standalone/examples/probe.c` reads the chip ID, obtains the runtime clock and returns a value derived from the argument. Build and execute it with:

```sh
.venv/bin/python standalone/lab.py run standalone/examples/probe.c --arg 0x1234
```

A custom source can include `runtime.h` and the SDK headers. Use `--define NAME=value` for a preprocessor definition and repeat `--driver stem` to add specific B87 driver translation units. Referenced functions not already resident are resolved from the local SDK source archive and vendor library. Unused sections are discarded. All linked code, constants, writable state and static buffers must fit the arena.

For a build without opening USB:

```sh
.venv/bin/python standalone/build.py --plugin standalone/examples/probe.c --output build/probe
```

The Python interface is `host.runtime.Program(client, folder).load()` followed by `program.call(arg, data)`. The service table and driver contract are documented in [API.md](../standalone/API.md). There is no interpreter, allocator or memory sandbox. A native call is sent once; automatically repeating it could repeat hardware side effects.

## Resident commands

Use `standalone/lab.py --help` and `<command> --help` for parameters. Put `--port /dev/ttyACM0` before the subcommand when selecting a port explicitly. Device discovery requires exactly one matching Lab port.

| Command | Operation |
| --- | --- |
| `info`, `stats`, `gpio`, `flash-info` | Device/build layout, transport counters, GPIO snapshot, Flash identification |
| `read ADDRESS SIZE`, `write ADDRESS HEX` | Physical SRAM/MMIO reads and permitted writes |
| `analog ADDRESS [SIZE]` | Analog bus reads; `--write-hex` writes bytes |
| `bench`, `delay`, `random`, `adc` | Bounded CPU/timing/random/ADC operations |
| `clock`, `clock-probe`, `clock-result` | Temporary selection, measured probe and retained probe result |
| `timer`, `pwm`, `power`, `watchdog` | Resident timer, waveform configuration, CPU stall and watchdog control |
| `aes KEY HEX` | One AES-128 ECB block; `--decrypt` reverses it, `--dma` accepts up to 2032 bytes |
| `rf-config`, `scan`, `rf-rx`, `rf-tx`, `rf-tone`, `rf-stop` | Radio configuration and bounded operations |
| `run SOURCE` | Compile, bind, upload and call a C program |
| `backup FILE`, `flash FILE`, `restore FILE` | Full backup or application-only maintenance |
| `update-status`, `reboot`, `rpc` | Update inspection, reset and named raw protocol requests |

For example, configure a PHY before scanning or receiving:

```sh
.venv/bin/python standalone/lab.py rf-config --phy private-1m --mhz 2440 --power -30
.venv/bin/python standalone/lab.py scan --start 2402 --end 2480 --step 1
.venv/bin/python standalone/lab.py rf-rx --us 1000
.venv/bin/python standalone/lab.py rf-stop
```

Radio configuration persists between commands until changed or reset. A raw transmit buffer starts with its four-byte DMA length and the PHY-specific packet bytes. The default `rf-tx` wrapper supplies a one-byte packet length; `--raw` accepts the complete DMA buffer. Matching access code, PHY, channel, packet format and CRC policy are required for peer tests.

A failed native call can leave peripheral state uncertain. Stop testing and reconnect if the receiver cannot answer. A power cycle clears RAM programs; it cannot undo Flash or OTP writes performed by arbitrary C. The standard host writes are bounded, but register access and SDK calls can change clocks, pins, DMA and nonvolatile storage.

## Hardware tests

The resident suite has 20 default cases, with options expanding it to 46:

```sh
.venv/bin/python standalone/lab.py selftest --clocks --rf-modes --pke --flash --tx --report build/standalone/resident.json
```

The extended suite adds RAM programs, hardware crypto comparisons, bounded receive in every PHY and power tests. The full selection contains 114 internal cases plus 31 external cases:

```sh
.venv/bin/python standalone/exercise.py build
.venv/bin/python standalone/exercise.py test --reset-tests --report build/standalone/hardware.json
```

`--reset-tests` enables watchdog reset, software reset, deep sleep and 32 KiB retention. Without it those four cases are not run. Each result is written immediately. A transport failure is distinguished from an operation failure, and unrecoverable loss of the receiver stops the run. Reports retain raw program data and recovery errors.

For an individual extended case, skip the resident suite explicitly:

```sh
.venv/bin/python standalone/exercise.py test --no-base --case power.suspend --report build/standalone/suspend.json
.venv/bin/python standalone/exercise.py test --no-base --reset-tests --case power.retention-entry --case power.retention32k --report build/standalone/retention.json
```

Repeated `--case` selects from the extended case list; it does not filter the resident suite. Unknown names and reset cases without `--reset-tests` are rejected before opening USB. `power.retention-entry` is an explicitly selected wake-entry diagnostic, excluded from the default count. A failed dry run prevents the requested retention sleep.

The stress command exchanges 256-byte echo payloads and records latency and firmware counters. Its `payload_bytes` counts both request and echo data, excluding framing overhead:

```sh
.venv/bin/python standalone/lab.py stress --seconds 60 --report build/standalone/stress.json
```

A passing configuration case does not verify a waveform or external signal path. The hardware document separates known-answer tests, completion flags and register readback. Test keys, fixed nonces and short random-output samples are laboratory inputs, not cryptographic deployment guidance.

## External fixtures

`standalone/exercise.py list` names the fixture cases and their arguments. Pass a JSON profile with `--external PATH`. The runner executes only entries supplied in that profile and reports the others as skipped. A profile entry must contain expected bytes or bounded expected words from the fixture.

For example, after checking that PA2/PA3 are available on the board and wiring UART TX/RX together, the profile shape is:

```json
{
  "uart.loopback": {
    "args": [4, 8, 115200, 100000],
    "payload_hex": "55423243",
    "expect_hex": "55423243"
  }
}
```

Here `4` and `8` are the B87 SDK GPIO values for PA2 and PA3, not board connector numbers. This is a profile example, not a verified pin assignment for the unopened receiver. Select only pins established by board inspection. The runtime uses PA5/PA6 for USB.

Audio output requires an instrument adapter that arms capture before the native call. RF peer cases require a nonempty known packet slice and a valid receive CRC. [API.md](../standalone/API.md) defines the remaining fixture parameters, range comparisons and adapter protocol. External programs can change pin mux or leave peripheral setup active; reconnect after a fixture session.

## Offline verification

The checks require Python, the native C compiler and built TC32 artifacts, but no connected receiver. Run each script as a separate process; several use native mocks or instruction models instead of `unittest` test classes:

```sh
PYTHONPATH=tools .venv/bin/python tests/test_flash.py
.venv/bin/python - <<'PY'
import subprocess, sys
from pathlib import Path
for path in sorted(Path('standalone/tests').glob('test_*.py')):
    subprocess.run([sys.executable, str(path)], check=True)
PY
```

Coverage includes actual compiled protocol/storage/native-loader code, fragmented CDC transport, Flash bounds, update entry checks, persistent RAM state, resident hash binding, crypto composition, sleep recovery, retention entry instructions and watchdog/Timer2 ownership. ELF checks enforce section addresses, zeroed BSS and the 4 KiB program limit. Hardware measurements remain a separate requirement.

## Diagnostic tools

`tools/compare_sdk.py DUMP` searches a private 128 KiB dump for B87/B85 RF tables using the pinned SDK. It does not contact the receiver.

`standalone/devsys.py` is for the Telink `248A:5320` debug interface. It supports protocol diagnosis, paced SRAM reads and focused wake-state capture. It can temporarily detach the kernel driver; `--keep-detached` leaves it detached. `--memory-only` and `--wake-state` use memory IN requests and skip analog-controller writes. Ordinary analog capture first verifies the chip and checks the analog-master clock, then changes only the controller address/read-control fields. It does not reset, halt or flash the receiver.

The tested extended protocol recovered chip ID and focused retention evidence; full SRAM/analog capture remains unreliable. Partial files and transfer errors are preserved. Lab CDC is the supported path for normal experiments and application maintenance. Do not treat a DevSys USB identity as proof that the Lab application is running or that recovery has completed.
