/* Where a Blood app lives in the Pico's memory. Keep in step with api.h. */
ENTRY(app_header)
MEMORY { RAM (rwx) : ORIGIN = 0x20014000, LENGTH = 0x2C000 }
SECTIONS {
    .image : {
        KEEP(*(.header))
        *(.text .text.* .rodata .rodata.* .data .data.*)
        . = ALIGN(16);
    } > RAM
    .bss (NOLOAD) : {
        __bss_start = .;
        *(.bss .bss.* COMMON)
        . = ALIGN(16);
        __bss_end = .;
    } > RAM
    __heap_base = .;
    ASSERT(__heap_base + 0x2000 < 0x20040000, "the program is too big for the Pico's memory")
    /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .ARM.attributes .comment .note*) }
}
