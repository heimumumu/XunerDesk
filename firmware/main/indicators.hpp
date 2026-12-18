#pragma once
#include "panel.hpp"
#include "work_clock.hpp"
#include <algorithm>
#include <cstdint>

namespace indicators {
constexpr Rect work{343,273,112,18}, music{209,18,112,18};
static_assert(work.w == music.w && work.h == music.h);

struct State {
    int signal = -1;
    int percent = -1;
    bool charging = false;

    bool operator!=(const State& other) const {
        return signal != other.signal || percent != other.percent || charging != other.charging;
    }
};

// Both tiles have a flat background at the top left. The music tile replaces
// the middle of the original rule, keeping the clock and page hint untouched.
inline const uint8_t* render(const uint8_t* bg, bool on_music, State s) {
    constexpr int w = work.w, h = work.h;
    constexpr uint16_t gold = 0xedaf, cream = 0xff9b, rose = 0xf32f, dim = 0x6a0a;
    const uint16_t base = (bg[0] << 8) | bg[1];
    static uint8_t pixels[w*h*2];
    auto dot = [](int x, int y, uint16_t color) {
        const int pos = (y * w + x) * 2;
        pixels[pos] = color >> 8;
        pixels[pos + 1] = color & 255;
    };
    for (int y=0; y<h; ++y)
        for (int x=0; x<w; ++x) dot(x,y,base);

    if (on_music) {
        for (int x : {2,w-3}) {
            for (int i=-2; i<=2; ++i) {
                dot(x+i,9,gold);
                dot(x,9+i,gold);
            }
        }
    }

    // Three stepped arcs and a diamond point.
    constexpr int arc[] = {0,0,0,0,1,1,1,2,2,3};
    for (int ring=1; ring<=3; ++ring) {
        const int span = ring*3;
        for (int dx=-span; dx<=span; ++dx) {
            const int y = 14 - ring*4 + arc[(dx<0 ? -dx : dx)*3/ring];
            for (int dy=0; dy<2; ++dy)
                dot(18+dx,y+dy,s.signal>=ring ? gold : dim);
        }
    }
    for (int y=-1; y<=1; ++y)
        for (int x=-1; x<=1; ++x)
            if (!x || !y) dot(18+x,15+y,s.signal>0 ? cream : dim);
    if (s.signal<=0) {
        for (int i=0; i<14; ++i) {
            dot(11+i,2+i,base);
            dot(12+i,2+i,s.signal<0 ? gold : rose);
            dot(13+i,2+i,s.signal<0 ? gold : rose);
        }
    }

    if (s.charging) {
        constexpr uint8_t bolt[] = {6,12,28,56,120,255,30,28,24,48,32,64};
        for (int y=0; y<12; ++y)
            for (int x=0; x<8; ++x)
                if (bolt[y] & (128>>x)) dot(33+x,y+3,gold);
    } else {
        for (int i=-1; i<=1; ++i) {
            dot(36+i,9,dim);
            dot(36,9+i,dim);
        }
    }

    const bool low = s.percent>=0 && s.percent<=15 && !s.charging;
    const uint16_t ink = low ? rose : gold;
    const int fill = s.percent>0 ? std::max(1,(s.percent*18+50)/100) : 0;
    for (int y=0; y<12; ++y) {
        for (int x=0; x<22; ++x) {
            const bool end = x==0 || x==21, edge = y==0 || y==11;
            if (end != edge) dot(45+x,3+y,s.percent<0 ? dim : ink);
            if (x>=2 && x<2+fill && y>=2 && y<10)
                dot(45+x,3+y,y==2 && !low ? cream : ink);
        }
        if (y>=3 && y<9)
            for (int x=67; x<=68; ++x) dot(x,3+y,s.percent<0 ? dim : ink);
    }

    char text[5] = "--";
    constexpr uint8_t percent[] = {25,26,2,4,8,11,19};
    constexpr uint8_t dash[] = {0,0,0,31,0,0,0};
    if (s.percent>=0 && s.percent<=100)
        std::snprintf(text,sizeof(text),"%d%%",s.percent);
    int left = 73 + (s.percent<0 ? 7 : s.percent<10 ? 7 : s.percent<100 ? 3 : 0);
    for (const char* c=text; *c; ++c, left+=8) {
        const auto* glyph = *c=='%' ? percent : *c=='-' ? dash : work_clock::digits[*c-'0'];
        for (int y=0; y<10; ++y)
            for (int x=0; x<6; ++x)
                if (glyph[y*7/10] & (16 >> (x*4+2)/5))
                    dot(left+x,4+y,low ? rose : cream);
    }
    return pixels;
}
} // namespace indicators
