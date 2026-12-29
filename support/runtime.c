// Linked into every Blood app: start-up code and calls into the firmware.
#include <stddef.h>
#include "api.h"

extern uint8_t __bss_start[], __bss_end[];
int main(int argc, char **argv, char **envp);
static const api_t *api;

__attribute__((used)) static void start(const api_t *table) {
    for (volatile uint8_t *p = __bss_start; p < __bss_end; p++) *p = 0;
    api = table;
    main(0, 0, 0);
}
__attribute__((used, section(".header")))
const app_header_t app_header = { APP_MAGIC, API_VERSION, start, 0 };

void pico_print(const uint8_t *t, uint32_t n)   { api->print(t, n); }
void pico_led(bool on)                          { api->led(on); }
void pico_set(uint32_t pin, bool on)            { api->set(pin, on); }
bool pico_read(uint32_t pin)                    { return api->read(pin); }
bool pico_button(uint32_t pin)                  { return api->button(pin); }
uint32_t pico_analog(uint32_t pin)              { return api->analog(pin); }
void pico_pwm(uint32_t pin, uint32_t percent)   { api->pwm(pin, percent); }
void pico_tone(uint32_t pin, uint32_t hz)       { api->tone(pin, hz); }
double pico_temperature(void)                   { return api->temperature(); }
void pico_wait_ms(uint32_t ms)                  { api->wait_ms(ms); }
uint64_t pico_millis(void)                      { return api->millis(); }
void pico_glow(uint32_t percent)                { api->glow(percent); }
void pico_color(uint32_t r, uint32_t g, uint32_t b) { api->color(r, g, b); }
bool pico_boot_button(void)                     { return api->boot_button(); }
uint32_t pico_random(void)                      { return api->random(); }

// Blood's own runtime calls these (see patch_ir in microblood.py).
__attribute__((noreturn)) void mb_trap(uint32_t kind, uint32_t fn, uint32_t expr) {
    api->trap(kind, fn, expr);
    for (;;) {}
}
uint32_t mb_memory_pages(void) { return APP_END >> 16; }

#define MATH1(i, name) double name(double x) { return api->math1[i](x); }
MATH1(0, sin) MATH1(1, cos) MATH1(2, tan) MATH1(3, asin) MATH1(4, acos) MATH1(5, atan) MATH1(6, exp)
MATH1(7, log) MATH1(8, log2) MATH1(9, log10) MATH1(10, sqrt) MATH1(11, floor) MATH1(12, ceil)
double atan2(double y, double x) { return api->math2[0](y, x); }
double pow(double x, double y)   { return api->math2[1](x, y); }

void *memcpy(void *restrict to, const void *restrict from, size_t n) {
    uint8_t *d = to;
    const uint8_t *s = from;
    if ((((uintptr_t)d | (uintptr_t)s) & 3) == 0) {
        for (; n >= 4; n -= 4, d += 4, s += 4) *(uint32_t *)d = *(const uint32_t *)s;
    }
    while (n--) *d++ = *s++;
    return to;
}
void *memmove(void *to, const void *from, size_t n) {
    uint8_t *d = to;
    const uint8_t *s = from;
    if (d <= s || d >= s + n) return memcpy(to, from, n);
    while (n--) d[n] = s[n];
    return to;
}
void *memset(void *to, int value, size_t n) {
    uint8_t *d = to;
    while (n--) *d++ = (uint8_t)value;
    return to;
}
int memcmp(const void *a, const void *b, size_t n) {
    const uint8_t *x = a, *y = b;
    for (; n--; x++, y++) if (*x != *y) return *x - *y;
    return 0;
}
size_t strlen(const char *s) {
    size_t n = 0;
    while (s[n]) n++;
    return n;
}
