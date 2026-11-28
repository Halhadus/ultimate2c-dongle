ENTRY(entry)
SECTIONS
{
  . = 0x23c8;
  .text : { KEEP(*(.text.entry)) *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(2); }
  .data : { *(.data .data.*) }
  .bss : { *(.bss .bss.*) *(COMMON) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
ASSERT((entry & 0xFFFFFFFE) == 0x23c8, "entry must be at slot start")
ASSERT(SIZEOF(.text) <= 56, "SRAM executable slot is 56 bytes")
ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "No static writable data in this payload ABI")
