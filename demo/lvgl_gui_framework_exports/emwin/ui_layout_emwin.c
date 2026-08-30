// Generated SEGGER emWin starter draw module.
#include "GUI.h"

void ui_draw_screen_main(void) {
    GUI_SetBkColor(0x0F172A);
    GUI_Clear();
    GUI_SetColor(0x0F172A);
    GUI_FillRoundedRect(12, 12, 192, 42, 0);
    GUI_SetColor(0xFFFFFF);
    GUI_DrawRoundedRect(12, 12, 192, 42, 0);
    GUI_DispStringAt("Controller", 18, 19);
    GUI_SetColor(0x2563EB);
    GUI_FillRoundedRect(16, 56, 116, 96, 10);
    GUI_SetColor(0xFFFFFF);
    GUI_DrawRoundedRect(16, 56, 116, 96, 10);
    GUI_DispStringAt("Start", 22, 68);
    GUI_SetColor(0x334155);
    GUI_FillRoundedRect(132, 56, 252, 96, 16);
    GUI_SetColor(0xFFFFFF);
    GUI_DrawRoundedRect(132, 56, 252, 96, 16);
    GUI_DispStringAt("Enable: ON", 138, 68);
    GUI_SetColor(0x1E293B);
    GUI_FillRoundedRect(16, 116, 236, 142, 8);
    GUI_SetColor(0xF8FAFC);
    GUI_DrawRoundedRect(16, 116, 236, 142, 8);
    GUI_DispStringAt("Temp: 42", 22, 121);
    GUI_SetColor(0x312E81);
    GUI_FillRoundedRect(16, 158, 166, 194, 8);
    GUI_SetColor(0xFFFFFF);
    GUI_DrawRoundedRect(16, 158, 166, 194, 8);
    GUI_DispStringAt("Mode", 22, 168);
}