# RAM program API

Programs use the public B87 headers from Telink Platform SDK commit `19fbf0cd289e558a4c299734380746e91ebdcd3f`. `runtime.h` includes `driver.h`, the command operation numbers and the runtime ABI. `lib/include/pke/ecdh.h`, `ecdsa.h` and `x25519.h` expose the additional crypto interfaces. SDK signatures and enums are unchanged.

The build compiles the B87 driver sources into a local archive and links only the required functions. Existing resident symbols are imported from `sdk-image.elf`; other functions come from the source archive and Telink's `libdriver.a`. Explicit `driver` arguments remain available. The generated `build/standalone/programs/index.json` indexes the public headers and linkable library symbols. Inclusion in that index establishes software availability, not the presence of every package pin or external component.

The local MDEC build corrects the SDK's PM interrupt acknowledgement: it writes the PM bit to `reg_irq_src` directly. The pinned source passes the register's value as a register address. The installed SDK checkout is left unchanged.

## Entry and services

The entry signature is `uint32_t entry(struct lab_call *call)`. The return value is application-defined. The supplied programs use zero for success, negative `LAB_*` values for runtime errors and `0x100 + status` for an SDK crypto error. `lab.py` displays the return value as an unsigned integer.

| Field | Meaning |
| --- | --- |
| `call->api` | Resident service table; `abi == 2`, `size == 52` on TC32 |
| `call->arg` | 32-bit operation or program argument |
| `call->data` | Input/output bytes owned by this call |
| `call->length` | Input length on entry; program sets output length before returning |
| `call->capacity` | Output capacity, currently 248 bytes |

| Service | Contract |
| --- | --- |
| `tick()` | 16 MHz system counter |
| `delay_us(us)` | SDK delay |
| `analog_read/write` | SDK analog bus access |
| `flash_read(address, size, buffer)` | SDK Flash read |
| `poll()` | Services USB, clock lease and watchdog; does not dispatch another host command |
| `crc32(data, size)` | Protocol CRC-32 |
| `request(op, input, size, output, output_size)` | Synchronous resident command; output needs a 256-byte buffer |
| `irq_attach(handler, mask)` | Installs a temporary callback and enables selected non-USB IRQ sources; null detaches |
| `watchdog(ms)` | 100–5000 ms is suitable for experiments; zero stops the watchdog |

Interface revision 7 exports `pm_set_suspend_power_cfg()` from the resident image so RAM programs and the resident sleep path share the SDK's power configuration state. The `power_config` command (`0x1E`) accepts two little-endian words: a nonzero baseband/USB/audio mask (bits 0/1/2) and 0 for power off or 1 for power on. The runtime ABI remains revision 2.

`request` excludes native load/call/info, application update, memory patterns and arena AES operations because those can replace the executing program. Ordinary MMIO and analog access remain unrestricted. Direct SDK register access has the same privileges as the firmware.

Callbacks receive the pending IRQ mask and must acknowledge their peripheral sources. The IRQ stack is 384 bytes, including the interrupt entry frame. USB remains polled. On return from `entry`, the firmware disables the callback, restores the previous IRQ mask/enable state and restores its normal watchdog interval. Programs must stop their DMA and restore peripheral configuration before returning. External fixture programs may leave pin mux and interface setup active; reconnect after those sessions. A callback cannot remain installed between host calls.

## Memory and loading

The program occupies `0x846000–0x846FFF`, with instruction addresses `0x6000–0x6FFF`. Code, constants, initialized data, BSS and static DMA buffers share these 4096 bytes. The linker rejects larger programs. `.bss` starts cleared on upload and survives repeated calls to the same image. SDK functions execute on the resident main stack; it is not part of the program's 4 KiB allocation. There is no allocator or memory isolation.

The initial image CRC is checked before execution. The remembered CRC identifies that upload during subsequent calls, allowing the program to modify its own data and BSS. Host writes overlapping the image invalidate it. Uploading a different program replaces all previous program state. A reset also invalidates the upload.

Programs importing resident symbols contain absolute addresses. Each manifest records both the program hash and the required application hash. `host/runtime.py` checks both before upload. The same source should be rebuilt after changing the resident firmware. Standalone builds without resident imports remain available through the Python build API, as used by the older-firmware Flash control program.

`host.runtime.Program(client, folder).load()` uploads a built program. `program.call(arg, data)` returns `return`, `ticks` and raw `data`. Input is limited to 244 bytes by the command frame. Larger buffers can be declared inside the program and filled or consumed incrementally by successive calls. Host SRAM reads can inspect them. Host writes overlapping the loaded image invalidate it and require a reload before execution.

## Included programs

| Program | Operations |
| --- | --- |
| `services` | 0: ABI/CRC/resident command; 1: persistent sequence; 2: timer IRQ, input timer index |
| `trng` | Direct hardware RBG output; input byte count and total timeout in microseconds |
| `pke_math` | 0 add, 1 subtract, 2 multiply, 3 inverse; input modulus, x, y as three 32-byte little-endian integers |
| `ecc_mul`, `ecc_add`, `ecc_verify` | P-256 point operations; 32-byte little-endian scalars/coordinates |
| `ecdh` | P-256 key agreement; 32-byte private scalar and 64-byte peer point, big-endian |
| `x25519` | 0 public key from private key; 1 shared key; RFC 7748 byte order |
| `decoders` | 0 QDEC configuration; 1 MDEC configuration; 2 external MDEC frame; 3 external quadrature count |
| `io` | 0 PWM channels/modes; 1 IR configuration; 2 comparator configuration; 3 DFIFO address; 10 GPIO levels; 11 external comparator input; 12 IR capture |
| `waveform` | 0 internal PWM frame; 1 PWM IR DMA completion; 2 IR idle timeout using the existing PA0 input level, with counter/register diagnostics |
| `spi`, `i2c`, `uart` | Peripheral configuration without pin mux; operation 0, 1, 2 respectively |
| `uart_loopback`, `spi_loopback`, `i2c_read` | External transfer programs; operations 10, 11, 12 |
| `dma_uart` | UART DMA TX completion without selecting pins |
| `audio` | 0 codec clock; 10 AMIC capture; 11 DMIC capture; 12 SDM output |
| `i2s_input`, `i2s_output` | 0 clock configuration; 10 SDK I²S capture or generated sample output; package pins required |
| `smartcard` | 0 clock divider; 10 external ATR capture |
| `adc_input` | External ADC voltage; input SDK pin enum |
| `oscillators` | 0 internal 32 kHz calibration; 1 internal 24 MHz calibration; 2 internal 48 MHz calibration |
| `power` | 0 32 kHz counter; 1/2/3 timer stall; 10 suspend; 11 retained suspend result |
| `power_reset` | 20 deep sleep; 21 32 KiB retention with SRAM wake handler; 22 wake-entry dry run without sleep |
| `power_status` | SDK boot wakeup reason, retention/pad flags and raw wakeup status |
| `rf_sdk` | Access-code conversion/readback; raw RX/TX and PHY selection also remain available as resident commands |
| `rf_iq` | Single-antenna IQ capture from a known CTE transmitter; frequency, access code and timeout inputs |

ECDSA signing and verification in `host/crypto.py` compose the PKE modular and P-256 point operations across RAM programs. This avoids fitting Telink's complete signing/verification implementation into one 4 KiB image. Signing takes an explicit nonce. The included fixed nonces and keys are test vectors.

The `random` resident command follows Telink's `random_generator_init()`/`rand()` path: hardware seeds software state, then `rand()` mixes that state with the system counter. The `trng` program instead reads the hardware RBG data register after readiness checks. It does not expose unconditioned ring-oscillator noise or establish an entropy certification.

The SDK also exposes ADC configuration, audio/I²S, RF automatic state-machine/timing, AoA/AoD, PTA, EMI, GPIO wakeup, IR FIFO, DMA and Flash driver APIs beyond the supplied program operations. They are directly available to custom RAM programs through the same build. Radio protocol stacks are separate software. Switching a PHY does not install BLE GATT, Zigbee networking, ANT profiles or Hybee application logic. Pin and package limits still apply.

## CDC protocol

All integers are little-endian. The frame header is 16 bytes:

| Offset | Width | Field |
| --- | --- | --- |
| 0 | 4 | Magic `U2C!` |
| 4 | 1 | Protocol version, 1 |
| 5 | 1 | Flags, 0 |
| 6 | 2 | Operation; replies set bit 15 |
| 8 | 2 | Sequence, echoed in the reply |
| 10 | 2 | Payload length |
| 12 | 4 | CRC-32 of bytes 0–11 followed by the payload |

Requests contain at most 256 payload bytes. Replies begin with a signed 32-bit status, followed by up to 256 data bytes. Status values are `0` success, `-1` unknown operation, `-2` range, `-3` length, `-4` timeout, `-5` busy, `-6` verification failure and `-7` state. A successful native command returns the program's unsigned result and elapsed ticks before its output bytes; the program result is separate from the transport status.

Operation numbers are defined in `firmware/protocol.h` and mirrored by `host/client.py`. The host matches sequence and operation and verifies the response CRC. Mutating requests are not retried. INFO permits two retries; hardware reports count them. The updater uses short replies and an independent chip/Flash/arena/application-marker check, allowing it to maintain older Lab revisions without relying on a full INFO reply.

`clock_result` returns a generation, state (0 empty, 1 running, 2 complete) and eight result words. A clock probe increments its generation before work; recovery requires the next generation and a complete state. This record survives USB session resets and is cleared by an MCU reset. `update-status` reads transport/updater state and validates the current application without an INFO handshake.

Digital reads accept `0x800000–0x80FFFF` and SRAM `0x840000–0x847FFF`. Ordinary writes accept digital MMIO and the program arena. Analog accesses use byte indices 0–255. Native C and SDK drivers have full machine access; these protocol bounds are not a hardware security boundary.

## Tests and fixtures

The resident suite and extended suite write a result after each case. Results distinguish functional comparisons, configuration/readback and completion flags. External fixtures are disabled unless supplied explicitly. The external JSON object is keyed by the case names listed by `exercise.py`. Each entry contains `args` (32-bit integers), optional `payload_hex`, and an expected result from the known fixture. `expect_hex` compares the complete returned bytes. `expect_words` compares a prefix of little-endian words; entries can be exact integers or objects containing `min`, `max` and an optional `signed` flag. This permits voltage tolerances, quadrature counts and IQ sample counts. RF peer cases require a nonempty `expect_hex` packet slice and its capture `offset`. Missing fixture entries are reported as `skipped`.

Non-disruptive RAM, crypto and RF checks run before suspend. Suspend keeps USB powered through the SDK policy and restores the default policy after wakeup. If enumeration or a reply is lost, the host waits for a responsive receiver before reading the retained suspend result. It does not repeat the sleep request or reload the program. Reset checks also wait for loss of the uploaded image, distinguishing a responsive old session from a completed reset.

External cases include Manchester input, quadrature input, GPIO levels, comparator voltage, IR pulses, UART/SPI loopback, I²C reads, ADC voltage, audio, smartcard ATR, CTE IQ capture and a known-packet receive case for each PHY. Pins are SDK enum values and must be checked against the actual board routing. USB pins PA5/PA6 belong to the runtime. Serial and audio fixtures can change pin mux; unplugging and replugging resets the board to the resident configuration. A missing slave can stall an SDK routine until the watchdog resets the receiver.

Audio output and GPIO register results alone cannot verify a measured waveform. Those cases require the instrument result in addition to a successful program return. RF peer tests require a matching transmitter/receiver with a known packet; RX-idle checks only establish that the bounded receive operation returns and USB remains responsive.

Audio output fixtures require an `instrument` object with `command` (an argument array, executed without a shell) and `expect_hex`. The instrument adapter emits `READY` on its first stdout line once capture is armed, then emits the captured hexadecimal bytes and exits. The runner arms it before calling the RAM program and compares its capture after the call. Other external cases can use the same adapter. Adapter diagnostics remain on stderr.

### Power and reset checks

Watchdog reset, software reset, deep sleep and 32 KiB retention reset/re-enumerate the receiver and therefore run only with `reset-tests`.

Power-mode cases use analog marker `0x38`; the retained OEM bootloader owns and clears `0x3C`. The 32 KiB case redirects the SRAM reset entry temporarily, records CRCs of resident code/constants and program code, and checks seven saved canaries at `0x847100` through `0x847700`. A 112-byte trampoline replaces the first bytes of the SRAM reset entry. It sets instruction RAM/cache boundaries to `0x70`/`0x71` at `0x80060C`/`0x80060D` before branching to the uploaded wake handler. Clock1 gates are enabled with `0xFF` at `0x800064`, matching SDK startup and keeping the analog master available alongside the timers. It records stage `0x10` in the high nibble of analog register `0x3A` and arms timer 2/watchdog for recovery if the later wake path stalls. No resident code or stack is needed for these initial writes. The C handler records `0x20` on entry, `0x30` after CRC capture and `0x40` before startup. The low nibble, including SDK crystal/PLL fault bits, is preserved; the runner restores the original high nibble after reading the report. Stage `0xA0` means the probe was armed but no wake-entry progress has been recorded. The wake handler restores the original reset-entry bytes and canary words, reloads the resident non-retention `.data` defaults from a saved copy of the application Flash bytes, then enters the resident startup. The report at `0x8477C0` contains a committed magic, CRC pairs, canary error mask and raw wakeup/retention flags. The host also requires timer wakeup, the SDK retention flag, the analog marker and an empty native loader. This tests SRAM retention plus a fresh runtime session, rather than resuming the interrupted C call.

The temporary vector and SRAM changes do not write Flash. `power.retention-entry` is an explicit diagnostic case: it exercises this exact wake entry without entering sleep. If it fails, the runner stops before the requested retention sleep. It is excluded from the default hardware-case count. The 16 KiB SRAM retention mode is incompatible with this image layout: the resident firmware and program arena extend above the retained region. External 32.768 kHz operation, antenna switching, physical audio/serial interfaces and sensor inputs need the corresponding board components or fixture.

The `power` timer-stall operations acknowledge only their selected timer status and matching IRQ source before returning. The suspend operation calibrates the 24 MHz RC before calculating its wake deadline. Enabling `watchdog(ms)` takes ownership of Timer2: it stops its counter, selects system-clock mode, clears the timer compare capture and acknowledges only the Timer2 status/IRQ before restarting the watchdog. `watchdog(0)` only disables watchdog protection and leaves Timer2 configuration available to the program. Peripheral cleanup remains the RAM program's responsibility.

## SDK attribution

The resident startup initializes `pm_tim_recover` with the SDK's `pm_tim_recover_32k_rc` before calling `cpu_wakeup_init`. The SDK archive places that 68-byte routine in the same section as its sleep implementations. The build extracts its instruction bytes and four ABS32 relocations into a separate section so the complete PM section does not consume resident SRAM. The routine's behavior is unchanged; RAM programs can still link the full SDK PM implementation. The receiver passed actual 32 KiB retention with matching CRCs, zero canary errors, the SDK retention-wake flag and return to Lab CDC.

Telink Platform SDK code is Copyright Telink Semiconductor and distributed under Apache License 2.0; see the SDK source headers and [license](../third_party/Apache-2.0.txt). The SDK checkout and toolchain are external build dependencies and are not included in the package.
