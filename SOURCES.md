# Sources

Local research, loader, payloads and host integration: **Halhadus <eneshakan45@proton.me>**.

## Dependencies and prior work

- [Halhadus/ultimate2c-xbox-media](https://github.com/Halhadus/ultimate2c-xbox-media), commit `3e84a0caa40d05ac24ec12056c15cece932eb52c`: the preceding controller firmware project. The Linux transport, update protocol and receiver flashing subset under `third_party/u2c_customfw/` are copied from that tree. GPL-3.0-or-later; existing file notices are retained.
- [U2C Firmware Toolkit](https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit), formerly carlosbrownef-source: original implementation behind that transport/flashing subset, and the controller's Xbox Bluetooth/rumble work. GPL-3.0-or-later.
- [jgus-org/8bitdo-2c-re-flake](https://github.com/jgus-org/8bitdo-2c-re-flake): update and bootloader protocols, receiver Flash layout and recovery research. MIT; reference, no source copied here.
- [Telink Platform SDK](https://github.com/telink-semi/tc_platform_sdk/tree/19fbf0cd289e558a4c299734380746e91ebdcd3f), V3.5.1: B87 headers, drivers, compiled RF library and USB demo. The SDK remains an external dependency. The reference CDC image links its USB, analog, timer and string components. Their copyright and Apache-2.0 notices apply; see [third_party/Apache-2.0.txt](third_party/Apache-2.0.txt).
- [Telink TC32 Linux toolchain](https://doc.telink-semi.cn/tools/vsc/linux/toolchains/tc32_130_Linux.tar.xz): compiler, linker and binary utilities. Distributed separately under its own terms.
- [TLSR835x catalog](https://wiki.telink-semi.cn/wiki/chip-series/TLSR835x-Series/) and [TLSR8355 datasheet](https://wiki.telink-semi.cn/doc/ds/DS-TLSR8355-E_Datasheet%20for%20Telink%202.4%20GHz%20RF%20SoC%20TLSR8355.pdf): commercial part and memory-map references.

The imported host subset does not include controller report descriptors, controller firmware recipes or the other toolkit tweaks. Their broader credits remain in the preceding project's [CREDITS.md](https://github.com/Halhadus/ultimate2c-xbox-media/blob/main/upstream/CREDITS.md).

## Reference artifacts

| File | Origin | SHA-256 |
| --- | --- | --- |
| `firmware/cdc-reference.bin` | Hardware-tested 2824-byte RAM CDC image, including zeroed BSS | `4f26a5b42f996bf82a515ddb8019a5bd76740e1b8a3f7555885f9f7bb75a9178` |
| `data/rf-energy.csv` | Per-frequency summary of the two hardware sweeps | See the recorded scan results in [hardware.md](docs/hardware.md) |

The CDC image is a volatile application, not a Flash image. Its source is `firmware/cdc_ram.c`; `tools/cdc_ram.py` specifies the external SDK translation units and build flags. The build uses `-fcommon` for the SDK USB header's tentative global and masks the TC32 entry-point tag with `0xFFFFFFFE` in the linker script.

Vendor firmware belongs to 8BitDo. Full dumps, device identifiers, calibration data, toolchain executables and SDK source copies are not distributed in this repository. The loader builder operates on a local backup and checks the resulting application against the tested bank hash.
