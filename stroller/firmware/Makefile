# make size   compile the core for a Cortex-M4F and show what it needs
# make qemu   replay a simulated visit through it on an emulated Cortex-M4
CC    = arm-none-eabi-gcc
CPU   = -mcpu=cortex-m4 -mthumb -mfloat-abi=hard -mfpu=fpv4-sp-d16
FLAGS = $(CPU) -std=c99 -O2 -Wall -Wextra -Wconversion -Wdouble-promotion -Werror \
        -ffunction-sections -fdata-sections -Icore
B     = build
CORE  = $(B)/footguard.o $(B)/stl19p.o $(B)/wheel.o

$(B)/%.o: core/%.c $(wildcard core/*.h) | $(B)
	$(CC) $(FLAGS) -fstack-usage -c $< -o $@

$(B):
	mkdir -p $@

size: $(CORE)
	arm-none-eabi-size $(CORE)
	@sort -t'	' -k2 -nr $(B)/*.su | head -3

# It also holds the PC build's decisions, so it goes stale when the core changes.
$(B)/replay.c: ../sim/make_replay.py ../sim/guard.py ../sim/lidar.py ../sim/gait.py core/footguard.c core/footguard.h | $(B)
	python3 ../sim/make_replay.py $@

$(B)/replay.elf: $(CORE) port_qemu/main.c port_qemu/startup.c port_qemu/mps2.ld $(B)/replay.c
	$(CC) $(CPU) -std=gnu99 -O2 -Icore -nostartfiles --specs=rdimon.specs -Wl,--gc-sections \
	  -T port_qemu/mps2.ld -o $@ port_qemu/main.c port_qemu/startup.c $(B)/replay.c $(CORE) -lm

qemu: $(B)/replay.elf
	@timeout 60 qemu-system-arm -M mps2-an386 -icount shift=0 -nographic -monitor none -serial none \
	  -semihosting-config enable=on,target=native -kernel $<

clean:
	rm -rf $(B)

.PHONY: size qemu clean
