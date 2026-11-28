ENTRY(entry)
SECTIONS {
  . = 0x1000;
  .text : { KEEP(*(.text.entry)) *(.text .text.*) *(.ram_code .ram_code.*) . = ALIGN(4); }
  _const_lma = ADDR(.text) + SIZEOF(.text);
  .rodata (0x840000 + _const_lma) : AT(_const_lma) { *(.rodata .rodata.* .srodata .srodata.*) . = ALIGN(4); }
  .data : { *(.data .data.* .sdata .sdata.* .retention_data .retention_data.*) }
  .bss (NOLOAD) : { *(.bss .bss.* .sbss .sbss.*) *(COMMON) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
ASSERT((entry & 0xFFFFFFFE) == 0x1000, "entry must start at 0x1000")
ASSERT(SIZEOF(.text) + SIZEOF(.rodata) <= 4096, "4 KiB overlay limit")
ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "Writable static storage not supported")
