// The functions the firmware offers to a Blood app. Shared by both sides.
// Only ever add to the end, and raise API_VERSION when you do.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define API_VERSION 2
#define APP_MAGIC   0x31444c42u  // "BLD1"
#define APP_STACK   0x20010000u  // the app's stack grows down to here
#define APP_BASE    0x20014000u  // the app is loaded here
#define APP_END     0x20040000u  // everything after the app is its heap

typedef struct {
    uint32_t version;
    void (*print)(const uint8_t *text, uint32_t len);
    void (*trap)(uint32_t kind, uint32_t fn, uint32_t expr);
    void (*led)(bool on);
    void (*set)(uint32_t pin, bool on);
    bool (*read)(uint32_t pin);
    bool (*button)(uint32_t pin);
    uint32_t (*analog)(uint32_t pin);
    void (*pwm)(uint32_t pin, uint32_t percent);
    void (*tone)(uint32_t pin, uint32_t hz);
    double (*temperature)(void);
    void (*wait_ms)(uint32_t ms);
    uint64_t (*millis)(void);
    uint32_t (*random)(void);
    double (*math1[13])(double);
    double (*math2[2])(double, double);
    // Version 2
    void (*glow)(uint32_t percent);
    void (*color)(uint32_t red, uint32_t green, uint32_t blue);
    bool (*boot_button)(void);
} api_t;

typedef struct {
    uint32_t magic;
    uint32_t api_version;
    void (*start)(const api_t *api);
    uint32_t reserved;
} app_header_t;
