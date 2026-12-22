#include <stdio.h>
#include <stdlib.h>
#include "evdev-mt-touchpad-buttons.c"

struct identity {
    unsigned int bus, vendor, product;
    const char *name;
};
static const struct identity sensel = {BUS_I2C, 0x2c2f, 0x002d,
                                       "SNSL002D:00 2C2F:002D Touchpad"};
static struct identity pad;

unsigned int evdev_device_get_id_vendor(struct evdev_device *d) { return pad.vendor; }
unsigned int evdev_device_get_id_product(struct evdev_device *d) { return pad.product; }
unsigned int evdev_device_get_id_bustype(struct evdev_device *d) { return pad.bus; }
const char *evdev_device_get_name(struct evdev_device *d) { return pad.name; }
bool tp_thumb_ignored(const struct tp_dispatch *tp, const struct tp_touch *t) {
    return false;
}

static int count;
static void verify(struct tp_dispatch *tp, int expected, int line) {
    int actual = evdev_usage_enum(tp_clickfinger_set_button(tp));
    if (actual != expected) {
        fprintf(stderr, "line %d expected %d got %d\n", line, expected, actual);
        exit(1);
    }
    ++count;
}
#define CHECK(button) verify(&tp, EVDEV_BTN_##button, __LINE__)
int main(void) {
    pad = sensel;
    struct input_absinfo axis = {.resolution = 10, .maximum = 800};
    struct evdev_device dev = {0};
    dev.abs.absinfo_x = &axis;
    dev.abs.absinfo_y = &axis;
    dev.abs.dimensions.y = 800;
    struct tp_touch fingers[3] = {0};
    struct tp_dispatch tp = {.device = &dev, .touches = fingers, .ntouches = 2};
    tp.buttons.map = LIBINPUT_CONFIG_CLICKFINGER_MAP_LRM;
    for (int i = 0; i < 3; i++) {
        fingers[i].state = TOUCH_UPDATE;
        fingers[i].point.x = 100 + i * 130;
        fingers[i].point.y = 300;
    }
    for (int i = 0; i < 2; i++) {
        fingers[i].initial_time = usec_from_millis(1000);
        fingers[1 - i].initial_time = usec_from_millis(1000);
        CHECK(RIGHT);
        fingers[1 - i].initial_time = usec_from_millis(1150);
        CHECK(RIGHT);
        fingers[1 - i].initial_time = usec_from_uint64_t(1150001);
        CHECK(LEFT);
        fingers[1 - i].initial_time = usec_from_millis(1800);
        CHECK(LEFT);
    }

    fingers[0].initial_time = usec_from_millis(1000);
    fingers[1].initial_time = usec_from_millis(1800);
    CHECK(LEFT);
    tp.ntouches = 1;
    CHECK(LEFT);
    tp.ntouches = 3;
    CHECK(MIDDLE);
    tp.ntouches = 2;
    tp.buttons.map = LIBINPUT_CONFIG_CLICKFINGER_MAP_LMR;
    CHECK(MIDDLE);
    tp.buttons.map = LIBINPUT_CONFIG_CLICKFINGER_MAP_LRM;

    pad = sensel;
    pad.bus = BUS_USB;
    CHECK(RIGHT);
    pad = sensel;
    pad.vendor = 1;
    CHECK(RIGHT);
    pad = sensel;
    pad.product = 1;
    CHECK(RIGHT);
    pad = sensel;
    pad.name = "Other";
    CHECK(RIGHT);

    pad = sensel;
    fingers[0].initial_time = fingers[1].initial_time;
    fingers[1].point.x = 600;
    CHECK(LEFT);
    printf("%d click checks passed\n", count);
}
