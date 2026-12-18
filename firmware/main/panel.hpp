#pragma once
#include <cstdint>

struct Rect { int x, y, w, h; };
void panel_init();
void panel_draw(Rect rect, const uint8_t* pixels, const uint16_t* palette = nullptr,
                Rect overlay = {}, const uint8_t* overlay_pixels = nullptr);
using PaintRows = void (*)(int y, int rows, uint16_t* buffer);
void panel_rows(Rect rect, PaintRows paint);
namespace mc { struct Point; }
int panel_touch(mc::Point* points);

// -1 if the AXP2101 has no valid battery reading.
int panel_battery(bool& charging);
