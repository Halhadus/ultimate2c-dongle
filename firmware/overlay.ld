ENTRY(entry)
SECTIONS {
  . = 0x2350;
  .text : { KEEP(*(.text.entry)) *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(2); }
  .data : { *(.data .data.*) }
  .bss : { *(.bss .bss.*) *(COMMON) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
ASSERT((entry & 0xFFFFFFFE) == 0x2350, "entry must be at overlay start")
ASSERT(SIZEOF(.text) <= 120, "overlay executable slot is 120 bytes")
ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "No static writable data")
