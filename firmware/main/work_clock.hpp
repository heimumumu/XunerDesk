#pragma once

#include <cstdint>
#include <cstdio>

// Two independent tiles in the header. panel_draw copies into DMA buffers before returning.
namespace work_clock {
constexpr int wall_width = 120, work_width = 148, height = 28;
constexpr uint16_t label[2][16] = { // 工作
    {0x0000, 0x0000, 0x3ffc, 0x3ffc, 0x0180, 0x0180, 0x0180, 0x0180, 0x0180, 0x0180, 0x0180, 0x0180, 0x0180, 0xffff, 0xffff, 0x0000},
    {0x0cc0, 0x0cc0, 0x1980, 0x19ff, 0x31ff, 0x7360, 0x7360, 0xf67e, 0x307e, 0x3060, 0x3060, 0x307f, 0x307f, 0x3060, 0x3060, 0x3060},
};
constexpr uint8_t digits[10][7] = {
    {14,17,17,17,17,17,14}, {4,12,4,4,4,4,14}, {14,17,1,2,4,8,31},
    {30,1,1,14,1,1,30}, {2,6,10,18,31,2,2}, {31,16,16,30,1,1,30},
    {14,16,16,30,17,17,14}, {31,1,2,4,8,8,8}, {14,17,17,14,17,17,14},
    {14,17,17,15,1,1,14}
};

inline const uint8_t *render(const uint8_t *base, int stride, uint32_t seconds, bool wall) {
    static_assert(wall_width <= work_width);
    static uint8_t pixels[work_width * height * 2];
    const int width = wall ? wall_width : work_width;
    for (int y = 0; y < height; ++y) {
        for (int i = 0; i < width * 2; ++i) {
            // Replace the baked-in title with a clean sample from the same scanline.
            const int source = wall && i < 52 * 2 ? 52 * 2 + i % 2 : i;
            pixels[y * width * 2 + i] = base[y * stride + source];
        }
    }
    auto dot = [width](int x, int y, uint16_t color) {
        const int pos = (y * width + x) * 2;
        pixels[pos] = static_cast<uint8_t>(color >> 8);
        pixels[pos + 1] = static_cast<uint8_t>(color);
    };
    constexpr uint16_t gold = 0xe5b2, cream = 0xff9b;
    if (wall) {
        for (int y = 5; y <= 22; ++y) dot(110, y, 0x7a66);
        for (int r = -2; r <= 2; ++r) {
            int span = 2 - (r < 0 ? -r : r);
            for (int col = -span; col <= span; ++col) dot(110 + col, 14 + r, gold);
        }
    } else {
        for (int i = 0; i < 2; ++i)
            for (int y = 0; y < 16; ++y)
                for (int x = 0; x < 16; ++x)
                    if (label[i][y] & (0x8000u >> x))
                        dot(2 + 18 * i + x, 6 + y, gold);
    }
    char text[16] = "--:--:--";
    if (!wall || seconds != UINT32_MAX) {
        if (seconds > 3599999u) seconds = 3599999u;
        std::snprintf(text, sizeof(text), "%02u:%02u:%02u",
                      unsigned(seconds / 3600), unsigned(seconds / 60 % 60),
                      unsigned(seconds % 60));
    }
    int x = wall ? 5 : 44;
    for (const char *c = text; *c; ++c) {
        if (*c == ':') {
            for (int j = 0; j < 4; ++j) {
                dot(x + 2 + j % 2, 10 + j / 2, gold);
                dot(x + 2 + j % 2, 16 + j / 2, gold);
            }
            x += 7;
        } else {
            for (int row = 0; row < 14; ++row)
                for (int col = 0; col < 10; ++col)
                    if (*c == '-' ? row / 2 == 3 : (digits[*c - '0'][row / 2] & (16u >> (col / 2))))
                        dot(x + col, 7 + row, cream);
            x += wall ? 14 : 13;
        }
    }
    return pixels;
}
} // namespace work_clock
