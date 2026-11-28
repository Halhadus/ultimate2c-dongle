ENTRY(entry)
SECTIONS {
  . = 0x6000;
  .text : { KEEP(*(.text.entry)) *(.text .text.* .ram_code .ram_code.*) . = ALIGN(4); }
  _const_lma = .;
  .rodata (0x840000 + _const_lma) : AT(_const_lma) { *(.rodata .rodata.* .srodata .srodata.*) . = ALIGN(4); }
  .data (0x840000 + _const_lma + SIZEOF(.rodata)) : AT(ADDR(.data)-0x840000) { *(.data .data.* .retention_data .retention_data.* .sdata .sdata.*) . = ALIGN(4); }
  .bss (0x840000 + _const_lma + SIZEOF(.rodata) + SIZEOF(.data)) (NOLOAD) : { *(.bss .bss.* .sbss .sbss.*) *(COMMON) . = ALIGN(4); }
  /DISCARD/ : { *(.comment .note* .eh_frame* .sdk_version) }
}
ASSERT((entry & 0xFFFFFFFE) == 0x6000, "Plugin entry must be 0x6000")
ASSERT(ADDR(.bss)+SIZEOF(.bss) <= 0x847000, "Plugin exceeds 4 KiB")
