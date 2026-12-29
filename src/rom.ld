ENTRY(_start)
MEMORY {
  rom : ORIGIN = 0x08000000, LENGTH = 1M
  iw : ORIGIN = 0x03000000, LENGTH = 30K
}
SECTIONS {
  .text : { *(.start) *(.text*) *(.rodata*) . = ALIGN(4); } > rom
  .iw : { __iw_start = .; *(.iwram*) *(.data*) . = ALIGN(4); __iw_end = .; } > iw AT > rom
  __iw_load = LOADADDR(.iw);
  .bss (NOLOAD) : { *(.bss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > iw
  /DISCARD/ : { *(.ARM*) *(.comment) *(.note*) }
}
