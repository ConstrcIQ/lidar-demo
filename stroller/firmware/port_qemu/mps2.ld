/* QEMU loads everything straight into RAM, so there is no .data copy to do. */
ENTRY(Reset_Handler)
MEMORY { CODE (rx) : ORIGIN = 0x00000000, LENGTH = 4M
         RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 4M }
SECTIONS {
  .text : { KEEP(*(.vectors)) *(.text*) *(.rodata*) *(.init*) *(.fini*) *(.eh_frame*) } > CODE
  .ARM.exidx : { *(.ARM.exidx*) } > CODE
  .data : { *(.data*) } > RAM
  .bss (NOLOAD) : { *(.bss*) *(COMMON) . = ALIGN(8); end = .; _end = .; } > RAM
  _estack = ORIGIN(RAM) + LENGTH(RAM);
}
