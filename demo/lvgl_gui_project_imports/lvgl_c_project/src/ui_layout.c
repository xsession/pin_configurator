#include <lvgl.h>

lv_obj_t * ui_build_main(void) {
    lv_obj_t * screen = lv_obj_create(NULL);
    lv_obj_set_size(screen, 480, 272);
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x0F172A), LV_PART_MAIN);

    lv_obj_t * btn_start = lv_btn_create(screen);
    lv_obj_set_pos(btn_start, 20, 30);
    lv_obj_set_size(btn_start, 120, 48);
    lv_obj_set_style_bg_color(btn_start, lv_color_hex(0x2563EB), LV_PART_MAIN);
    lv_obj_set_style_radius(btn_start, 10, LV_PART_MAIN);
    lv_obj_t * label = lv_label_create(btn_start);
    lv_label_set_text(label, "Start");

    lv_obj_t * sw_enable = lv_switch_create(screen);
    lv_obj_set_pos(sw_enable, 160, 30);
    lv_obj_set_size(sw_enable, 90, 48);
    lv_obj_add_state(sw_enable, LV_STATE_CHECKED);

    return screen;
}
