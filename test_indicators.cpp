// Host-side checks for the same RGB565 tiles the display driver receives.
#include "firmware/main/indicators.hpp"
#include <cassert>
#include <cstdio>
#include <vector>

namespace {
using Tile = std::vector<uint8_t>;
Tile draw(indicators::State s, bool music=false) {
    const uint8_t bg[] = {0x10, 0x82};
    const auto* data = indicators::render(bg, music, s);
    return Tile(data,data+indicators::work.w*indicators::work.h*2);
}

int pixel(const Tile& tile, int x, int y) {
    const int offset = 2*(y*indicators::work.w+x);
    return (tile.at(offset)<<8) | tile.at(offset+1);
}
}

int main() {
    constexpr int bg=0x1082;
    for (bool music : {false,true}) {
        const auto normal=draw({3,76,false},music);
        const auto charging=draw({3,76,true},music);
        assert(normal!=charging);
        assert(pixel(normal,36,5)==bg && pixel(charging,36,5)!=bg);
        assert(pixel(normal,45,8)!=pixel(draw({3,15,false},music),45,8));
        assert(pixel(normal,45,8)==pixel(draw({3,16,false},music),45,8));
        assert(draw({2,-1,false},music)!=draw({2,0,false},music));
        for (int bars=-1; bars<3; ++bars)
            assert(draw({bars,76,false},music)!=draw({bars+1,76,false},music));
        int last=0;
        for (int pct=0; pct<=100; ++pct) {
            const auto tile=draw({2,pct,false},music);
            int filled=0;
            for(int x=47; x<65; ++x) filled+=pixel(tile,x,8)!=bg;
            assert(filled>=last && (filled==0)==(pct==0));
            last=filled;
            for(int x=0; x<indicators::work.w; ++x) {
                assert(pixel(tile,x,0)==bg);
                assert(pixel(tile,x,indicators::work.h-1)==bg);
            }
        }
        assert(last==18);
        assert(normal==draw({3,76,false},music));
    }
    puts("Indicator tests passed");
}
