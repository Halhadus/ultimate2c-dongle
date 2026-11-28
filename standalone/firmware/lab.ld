ENTRY(__start)
SECTIONS {
  . = 0;
  .vectors : { KEEP(*(.vectors .vectors.*)) }
  .text : { *(.ram_code .ram_code.*) *(.text .text.*) . = ALIGN(16); }
  _const_lma = .;
  .rodata (0x840000 + _const_lma) : AT(_const_lma) { *(.rodata .rodata.* .srodata .srodata.*) . = ALIGN(16); }
  .data : AT(ADDR(.data) - 0x840000) {
    _retention_data_start_ = .; *(.retention_data .retention_data.*) . = ALIGN(4); _retention_data_end_ = .;
    _start_data_ = .; *(.data .data.* .sdata .sdata.*) . = ALIGN(16); _end_data_ = .;
  }
  _bin_size_ = _end_data_ - 0x840000;
  _bin_size_div_16 = (_bin_size_ + 15) / 16;
  _rstored_ = _retention_data_start_;
  _dstored_ = _start_data_;
  .bss (NOLOAD) : { _start_bss_ = .; *(.bss .bss.* .sbss .sbss.*) *(COMMON) . = ALIGN(16); _end_bss_ = .; }
  .arena 0x846000 (NOLOAD) : { _arena_start = .; . += 4096; _arena_end = .; }
  _ramcode_size_align_256_ = 0x7000;
  _ramcode_size_div_16_ = 0x700;
  _ramcode_size_div_256_ = 0x70;
  _ramcode_size_div_16_align_256_ = 0x700;
  _ictag_start_ = 0x847000;
  _ictag_end_ = 0x847100;
  /DISCARD/ : { *(.comment .note* .eh_frame* .sdk_version) }
}
ASSERT(_end_bss_ <= 0x846000, "Firmware overlaps native arena")
ASSERT(_bin_size_ <= 0x6000, "SRAM boot image too large")
ASSERT((main & 0xFFFFFFFE) < 0x6000, "Main must execute from SRAM")
