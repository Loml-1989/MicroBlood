// MicroBlood firmware. Core 0 listens on USB and loads apps; core 1 runs the Blood app.
// Because the app has its own core, a crash or an endless loop can't block the next upload.
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "hardware/adc.h"
#include "hardware/clocks.h"
#include "hardware/flash.h"
#include "hardware/pwm.h"
#include "hardware/sync.h"
#include "pico/multicore.h"
#include "pico/rand.h"
#include "pico/stdio/driver.h"
#include "pico/stdio_usb.h"
#include "pico/stdlib.h"
#ifdef CYW43_WL_GPIO_LED_PIN
#include "pico/cyw43_arch.h"
#endif
#ifdef PICO_DEFAULT_WS2812_PIN
#include "hardware/pio.h"
#include "ws2812.pio.h"
#endif
#include "hardware/structs/ioqspi.h"
#include "hardware/structs/sio.h"
#include "../support/api.h"

#define SAVE_OFFSET (1024 * 1024)  // where a saved app is kept in flash
#define SAVE_MAGIC  0x56415342u
#define APP_MAX     (APP_END - APP_BASE)
#define CANARY      0xB100DB10u

typedef struct { uint32_t magic, len, crc; } saved_t;

// ---- Things the app does on core 1 and core 0 reports ----
enum { IDLE, RUNNING, FINISHED, TRAPPED, FAULTED };
static volatile uint32_t state = IDLE;
static volatile uint32_t trap_info[3];
static volatile bool led_wanted;

static uint8_t ring[4096];
static volatile uint32_t ring_head, ring_tail;  // head: core 1 writes, tail: core 0 reads

// ---- What Blood code can call (runs on core 1, takes no locks, so core 1 can be reset any time) ----
static void api_print(const uint8_t *text, uint32_t len) {
    for (uint32_t i = 0; i < len; i++) {
        while (ring_head - ring_tail >= sizeof ring) tight_loop_contents();
        ring[ring_head % sizeof ring] = text[i];
        __dmb();
        ring_head++;
    }
}
static void api_trap(uint32_t kind, uint32_t fn, uint32_t expr) {
    trap_info[0] = kind; trap_info[1] = fn; trap_info[2] = expr;
    __dmb();
    state = TRAPPED;
    for (;;) __wfi();
}
// ---- What each board has ----
// Apps only get the pins on the edge. The others are wired to parts on the board.
#if defined(SEEED_XIAO_RP2040)
#define EDGE_PINS   0x3C0000DFu  // 0-4, 6, 7, 26-29
#define USER_LEDS   (1u << 16 | 1u << 17 | 1u << 25)  // on when low
#else
#define EDGE_PINS   0x1C7FFFFFu  // 0-22, 26-28
#endif
#if PICO_DEFAULT_LED_PIN_INVERTED
#define LED_INVERTED true
#else
#define LED_INVERTED false
#endif
static bool pin_ok(uint32_t pin) { return pin < 30 && (EDGE_PINS >> pin & 1); }

static void use_pin(uint32_t pin, bool out) {
    if (gpio_get_function(pin) != GPIO_FUNC_SIO) gpio_init(pin);
    gpio_set_dir(pin, out);
}
static void api_set(uint32_t pin, bool on) {
    if (!pin_ok(pin)) return;
    use_pin(pin, true);
    gpio_put(pin, on);
}
static bool api_read(uint32_t pin) {
    if (!pin_ok(pin)) return false;
    use_pin(pin, false);
    return gpio_get(pin);
}
static bool api_button(uint32_t pin) {
    if (!pin_ok(pin)) return false;
    use_pin(pin, false);
    gpio_pull_up(pin);
    busy_wait_us_32(5);  // let the pull-up settle
    return !gpio_get(pin);
}
static uint32_t api_analog(uint32_t pin) {
    if (pin < 26 || !pin_ok(pin)) return 0;
    adc_gpio_init(pin);
    adc_select_input(pin - 26);
    return adc_read();
}
// Neighbouring pins (0 and 1, 2 and 3, ...) share a timer. A tone decides its speed, and dimming
// adapts to whatever speed the timer has, so a buzzer and an LED can sit next to each other.
static uint16_t dimmed[30];  // brightness 0-1000, plus 1, for a dimmed pin; 0 for others
static int8_t tone_pin[8];   // the pin that sets each timer's speed, or -1
static uint32_t timer_top[8];

static void set_timer(uint slice, float divider, uint32_t top) {
    timer_top[slice] = top;
    pwm_set_clkdiv(slice, divider);
    pwm_set_wrap(slice, top - 1);
    for (uint pin = slice * 2; pin < 30; pin += pin % 2 ? 15 : 1)
        if (dimmed[pin]) pwm_set_gpio_level(pin, top * (dimmed[pin] - 1) / 1000);
    pwm_set_enabled(slice, true);
}
static void dimming_speed(uint slice) {
    tone_pin[slice] = -1;
    set_timer(slice, clock_get_hz(clk_sys) / 50000000.0f, 50000);  // 1 kHz
}
static void dim(uint pin, uint32_t level) {
    uint slice = pwm_gpio_to_slice_num(pin);
    dimmed[pin] = (level > 1000 ? 1000 : level) + 1;
    if (tone_pin[slice] < 0 || tone_pin[slice] == (int)pin) dimming_speed(slice);
    else pwm_set_gpio_level(pin, timer_top[slice] * (dimmed[pin] - 1) / 1000);
    gpio_set_function(pin, GPIO_FUNC_PWM);
}
static void api_pwm(uint32_t pin, uint32_t percent) {
    if (pin_ok(pin)) dim(pin, percent > 100 ? 1000 : percent * 10);
}
static void api_tone(uint32_t pin, uint32_t hz) {
    if (!pin_ok(pin)) return;
    uint slice = pwm_gpio_to_slice_num(pin);
    dimmed[pin] = 0;
    if (hz < 20) {
        api_set(pin, false);
        if (tone_pin[slice] == (int)pin) dimming_speed(slice);
        return;
    }
    if (hz > 20000) hz = 20000;
    tone_pin[slice] = pin;
    set_timer(slice, clock_get_hz(clk_sys) / 1000000.0f, 1000000 / hz);  // counts at 1 MHz
    pwm_set_gpio_level(pin, timer_top[slice] / 2);
    gpio_set_function(pin, GPIO_FUNC_PWM);
}

// ---- The lights on the board ----
// On a board with a NeoPixel that is the only light programs use. Its tiny user LEDs stay off.
#ifdef PICO_DEFAULT_WS2812_PIN
static void api_color(uint32_t r, uint32_t g, uint32_t b) {
    if (r > 255) r = 255;
    if (g > 255) g = 255;
    if (b > 255) b = 255;
    // At a quarter of full power, which is still bright.
    pio_sm_put_blocking(pio0, 0, (g / 4) << 24 | (r / 4) << 16 | (b / 4) << 8);
}
static void api_glow(uint32_t percent) {
    uint32_t level = percent > 100 ? 255 : percent * 255 / 100;
    api_color(level, 0, 0);  // blood red
}
#else
static void api_glow(uint32_t percent) {
#if defined(CYW43_WL_GPIO_LED_PIN)
    led_wanted = percent > 0;  // this LED hangs off the Wi-Fi chip, which core 0 talks to
#elif defined(PICO_DEFAULT_LED_PIN)
    dim(PICO_DEFAULT_LED_PIN, percent > 100 ? 1000 : percent * 10);
    if (LED_INVERTED) gpio_set_outover(PICO_DEFAULT_LED_PIN, GPIO_OVERRIDE_INVERT);  // set_function clears it
#endif
}
static void api_color(uint32_t r, uint32_t g, uint32_t b) {
    uint32_t most = r > g ? r : g;
    if (b > most) most = b;
    api_glow(most > 255 ? 100 : (most * 100 + 254) / 255);
}
#endif
static void api_led(bool on) { api_glow(on ? 100 : 0); }
static void lights_init(void) {
#ifdef USER_LEDS
    gpio_init_mask(USER_LEDS);
    gpio_set_mask(USER_LEDS);
    gpio_set_dir_out_masked(USER_LEDS);
#endif
#ifdef PICO_DEFAULT_WS2812_PIN
#ifdef PICO_DEFAULT_WS2812_POWER_PIN
    gpio_init(PICO_DEFAULT_WS2812_POWER_PIN);
    gpio_set_dir(PICO_DEFAULT_WS2812_POWER_PIN, GPIO_OUT);
    gpio_put(PICO_DEFAULT_WS2812_POWER_PIN, 1);
#endif
    uint at = pio_add_program(pio0, &ws2812_program);
    pio_sm_config c = ws2812_program_get_default_config(at);
    sm_config_set_sideset_pins(&c, PICO_DEFAULT_WS2812_PIN);
    sm_config_set_out_shift(&c, false, true, 24);
    sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_TX);
    sm_config_set_clkdiv(&c, clock_get_hz(clk_sys) / 8000000.0f);
    pio_gpio_init(pio0, PICO_DEFAULT_WS2812_PIN);
    pio_sm_set_consecutive_pindirs(pio0, 0, PICO_DEFAULT_WS2812_PIN, 1, true);
    pio_sm_init(pio0, 0, at, &c);
    pio_sm_set_enabled(pio0, 0, true);
    sleep_ms(1);
#endif
}

// ---- The BOOTSEL button ----
// It shares a wire with the flash chip, so nobody may use flash while we look at it. Core 1 waits
// in RAM while core 0, also from RAM, takes the wire for a moment.
enum { NO_LOOK, LOOK, UP, DOWN };
static volatile uint32_t boot_look;

static bool __no_inline_not_in_flash_func(api_boot_button)(void) {
    boot_look = LOOK;
    while (boot_look == LOOK) tight_loop_contents();
    return boot_look == DOWN;
}
static void __no_inline_not_in_flash_func(look_at_boot_button)(void) {
    const uint cs = 1;
#ifdef SIO_GPIO_HI_IN_QSPI_CSN_BITS
    const uint32_t cs_bit = SIO_GPIO_HI_IN_QSPI_CSN_BITS;
#else
    const uint32_t cs_bit = 1u << 1;
#endif
    uint32_t irq = save_and_disable_interrupts();
    hw_write_masked(&ioqspi_hw->io[cs].ctrl, GPIO_OVERRIDE_LOW << IO_QSPI_GPIO_QSPI_SS_CTRL_OEOVER_LSB,
                    IO_QSPI_GPIO_QSPI_SS_CTRL_OEOVER_BITS);
    for (volatile int i = 0; i < 1000; i++) {}
    bool down = !(sio_hw->gpio_hi_in & cs_bit);
    hw_write_masked(&ioqspi_hw->io[cs].ctrl, GPIO_OVERRIDE_NORMAL << IO_QSPI_GPIO_QSPI_SS_CTRL_OEOVER_LSB,
                    IO_QSPI_GPIO_QSPI_SS_CTRL_OEOVER_BITS);
    restore_interrupts(irq);
    boot_look = down ? DOWN : UP;
}

static double api_temperature(void) {
    adc_set_temp_sensor_enabled(true);
    adc_select_input(NUM_ADC_CHANNELS - 1);
    adc_read();  // the first reading after switching is unreliable
    double volts = adc_read() * 3.3 / 4096;
    return 27 - (volts - 0.706) / 0.001721;
}
static void api_wait_ms(uint32_t ms) {
    uint64_t end = time_us_64() + (uint64_t)ms * 1000;
    while (time_us_64() < end) tight_loop_contents();
}
static uint64_t api_millis(void) { return time_us_64() / 1000; }
static uint32_t random_state;
static uint32_t api_random(void) {  // xorshift32, for games and lights, not for secrets
    random_state ^= random_state << 13;
    random_state ^= random_state >> 17;
    random_state ^= random_state << 5;
    return random_state;
}

static const api_t api = {
    API_VERSION, api_print, api_trap, api_led, api_set, api_read, api_button, api_analog, api_pwm,
    api_tone, api_temperature, api_wait_ms, api_millis, api_random,
    { sin, cos, tan, asin, acos, atan, exp, log, log2, log10, sqrt, floor, ceil },
    { atan2, pow },
    api_glow, api_color, api_boot_button,
};

// A hard fault on core 1 only stops the app.
void isr_hardfault(void) {
    if (get_core_num() == 1) state = FAULTED;
    for (;;) tight_loop_contents();
}

// ---- Starting and stopping the app ----
static void core1_main(void) {
    ((const app_header_t *)APP_BASE)->start(&api);
    state = FINISHED;
    for (;;) __wfi();
}
static void stop_app(void) {
    multicore_reset_core1();
    state = IDLE;
    for (uint pin = 0; pin < 30; pin++) {
        if (!pin_ok(pin)) continue;
        gpio_deinit(pin);
        gpio_disable_pulls(pin);
    }
    for (uint s = 0; s < 8; s++) { pwm_set_enabled(s, false); tone_pin[s] = -1; }
    memset(dimmed, 0, sizeof dimmed);
    boot_look = NO_LOOK;
    led_wanted = false;
    api_led(false);
    api_color(0, 0, 0);
    ring_head = ring_tail = 0;
}
static bool start_app(void) {
    const app_header_t *h = (const app_header_t *)APP_BASE;
    if (h->magic != APP_MAGIC || h->api_version > API_VERSION) return false;
    random_state = get_rand_32() | 1;
    uint32_t *stack = (uint32_t *)APP_STACK;
    for (int i = 0; i < 16; i++) stack[i] = CANARY;
    __dsb();
    state = RUNNING;
    multicore_launch_core1_with_stack(core1_main, stack, APP_BASE - APP_STACK);
    return true;
}

// ---- Keeping an app in flash, so it runs at power-on ----
static uint32_t crc32(const uint8_t *p, uint32_t n) {
    uint32_t c = ~0u;
    while (n--) {
        c ^= *p++;
        for (int i = 0; i < 8; i++) c = (c >> 1) ^ (0xEDB88320u & -(c & 1));
    }
    return ~c;
}
static void write_saved(uint32_t len, uint32_t crc) {  // len 0 only erases
    static uint8_t page[FLASH_PAGE_SIZE];
    uint32_t bytes = (FLASH_SECTOR_SIZE + len + FLASH_SECTOR_SIZE - 1) & ~(FLASH_SECTOR_SIZE - 1);
    uint32_t irq = save_and_disable_interrupts();
    flash_range_erase(SAVE_OFFSET, bytes);
    if (len) {
        flash_range_program(SAVE_OFFSET + FLASH_SECTOR_SIZE, (const uint8_t *)APP_BASE,
                            (len + FLASH_PAGE_SIZE - 1) & ~(FLASH_PAGE_SIZE - 1));
        saved_t s = { SAVE_MAGIC, len, crc };
        memset(page, 0xff, sizeof page);
        memcpy(page, &s, sizeof s);
        flash_range_program(SAVE_OFFSET, page, sizeof page);  // last, so a cut-off save isn't valid
    }
    restore_interrupts(irq);
}
static bool load_saved(void) {
    const saved_t *s = (const saved_t *)(XIP_BASE + SAVE_OFFSET);
    const uint8_t *image = (const uint8_t *)(XIP_BASE + SAVE_OFFSET + FLASH_SECTOR_SIZE);
    if (s->magic != SAVE_MAGIC || s->len > APP_MAX || crc32(image, s->len) != s->crc) return false;
    memcpy((void *)APP_BASE, image, s->len);
    return true;
}

// ---- USB: small framed messages both ways ----
static void send(char type, const void *data, uint16_t len) {
    if (!stdio_usb_connected()) return;
    uint8_t head[4] = { 0x02, (uint8_t)type, (uint8_t)len, (uint8_t)(len >> 8) };
    stdio_usb.out_chars((const char *)head, 4);
    if (len) stdio_usb.out_chars(data, len);
    if (stdio_usb.out_flush) stdio_usb.out_flush();
}
static void send_text(char type, const char *text) { send(type, text, strlen(text)); }

static bool receive(void *to, uint32_t len) {  // false if the computer goes quiet for a second
    uint8_t *p = to;
    uint32_t last = time_us_32();
    while (len) {
        int n = stdio_usb.in_chars((char *)p, len);
        if (n > 0) { p += n; len -= n; last = time_us_32(); }
        else if (time_us_32() - last > 1000000) return false;
    }
    return true;
}

static void handle_command(void) {
    static const char magic[3] = { 'M', 'B', 0x01 };
    static int matched;
    char c;
    if (stdio_usb.in_chars(&c, 1) != 1) return;
    if (c != magic[matched]) { matched = c == magic[0]; return; }
    if (++matched < 3) return;
    matched = 0;

    struct __attribute__((packed)) { char cmd; uint32_t len, crc; } h;
    if (!receive(&h, sizeof h)) return;
    switch (h.cmd) {
    case 'H': send_text('H', "MicroBlood 4 " PICO_BOARD); break;
    case 'R':
    case 'S':
        stop_app();
        if (h.len > APP_MAX) { send_text('E', "the program is too big"); break; }
        if (!receive((void *)APP_BASE, h.len) || crc32((void *)APP_BASE, h.len) != h.crc) {
            send_text('E', "the upload was damaged, try again");
            break;
        }
        if (h.cmd == 'S') write_saved(h.len, h.crc);
        if (start_app()) send_text('K', h.cmd == 'S' ? "saved" : "running");
        else send_text('E', "this program needs newer firmware");
        break;
    case 'D': stop_app(); write_saved(0, 0); send_text('K', "cleared"); break;
    case 'X': stop_app(); send_text('K', "stopped"); break;
    default: send_text('E', "unknown command");
    }
}

static void forward_prints(void) {
    uint32_t tail = ring_tail, n = ring_head - tail;
    if (!n) return;
    __dmb();
    uint32_t at = tail % sizeof ring;
    if (n > sizeof ring - at) n = sizeof ring - at;
    if (n > 256) n = 256;
    send('P', ring + at, n);
    ring_tail = tail + n;
}

static void watch_app(void) {
    static uint32_t reported = IDLE;
    uint32_t s = state;
    if (s == RUNNING && *(volatile uint32_t *)APP_STACK != CANARY) s = FAULTED;
    if (s == reported) return;
    reported = s;
    if (s == TRAPPED || s == FAULTED) {
        uint32_t info[3] = { 0, trap_info[1], trap_info[2] };
        if (s == TRAPPED) info[0] = trap_info[0];
        while (ring_tail != ring_head) forward_prints();
        stop_app();
        reported = IDLE;
        send('T', info, sizeof info);
    } else if (s == FINISHED) {
        while (ring_tail != ring_head) forward_prints();
        send('F', NULL, 0);
    }
}

static void apply_led(void) {
#if defined(CYW43_WL_GPIO_LED_PIN)
    static int shown = -1;
    if (shown == led_wanted) return;
    shown = led_wanted;
    cyw43_arch_gpio_put(CYW43_WL_GPIO_LED_PIN, shown);
#endif
}

int main(void) {
    extern char end;  // end of the firmware's own memory
    if ((uint32_t)&end >= APP_STACK) panic("firmware memory overlaps the app");
    stdio_usb_init();
    adc_init();
#if defined(CYW43_WL_GPIO_LED_PIN)
    cyw43_arch_init();
#endif
    lights_init();
    stop_app();
    if (load_saved()) start_app();
    for (;;) {
        handle_command();
        forward_prints();
        watch_app();
        apply_led();
        if (boot_look == LOOK) look_at_boot_button();
    }
}
