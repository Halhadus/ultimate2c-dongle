ENTRY(entry)
SECTIONS {
  . = 0x1000;
  .text : { KEEP(*(.text.entry)) *(.text .text.*) *(.ram_code .ram_code.*) . = ALIGN(4); }
  _const_lma = ADDR(.text) + SIZEOF(.text);
  .rodata (0x840000 + _const_lma) : AT(_const_lma) { *(.rodata .rodata.* .srodata .srodata.*) . = ALIGN(4); }
  .data : AT(ADDR(.data)-0x840000) { *(.data .data.* .sdata .sdata.* .retention_data .retention_data.*) . = ALIGN(4); }
  .bss (NOLOAD) : { *(.bss .bss.* .sbss .sbss.*) *(COMMON) . = ALIGN(4); }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
ASSERT((entry & 0xFFFFFFFE) == 0x1000, "entry address")
ASSERT(ADDR(.bss)+SIZEOF(.bss) <= 0x842000, "4 KiB RAM image limit")
