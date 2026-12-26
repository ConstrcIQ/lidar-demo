#include <stdint.h>
#include <stdlib.h>

extern uint32_t _estack;
extern int main(void);
extern void initialise_monitor_handles(void);
void Reset_Handler(void);
static void Halt(void) { exit(1); }

__attribute__((section(".vectors"), used))
static void (*const vectors[16])(void) = {
    (void (*)(void))(&_estack), Reset_Handler, Halt, Halt, Halt, Halt, Halt,
};

void Reset_Handler(void)
{
    *(volatile uint32_t *)0xE000ED88 |= 0xFu << 20;     /* switch the FPU on  */
    __asm volatile("dsb\nisb");
    initialise_monitor_handles();
    exit(main());
}
