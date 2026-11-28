ENTRY(entry)
SECTIONS {
  . = 0x1000;
  .text : { KEEP(*(.text.entry)) *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(2); }
  .data : { *(.data .data.*) }
  .bss : { *(.bss .bss.*) *(COMMON) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
ASSERT((entry & 0xFFFFFFFE) == 0x1000, "entry must be at overlay start")
ASSERT(SIZEOF(.text) <= 4096, "4 KiB payload limit")
ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "No static writable data")
