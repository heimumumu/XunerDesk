#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include "panel.hpp"
#include "work_clock.hpp"
#include "music_rotation.hpp"
#include "esp_random.h"

extern const uint8_t music_blob[] asm("_binary_music_bin_start");
extern "C" size_t tinfl_decompress_mem_to_mem(void*, size_t, const void*, size_t, int);

namespace music {
constexpr Rect stage{14,45,236,260}, info{256,80,204,100}, progress{256,182,204,32};
constexpr Rect clock_area{54,13,work_clock::wall_width,work_clock::height};
constexpr Rect picker{54,83,372,154}, buttons{256,218,204,54}, badge{256,51,118,26};
constexpr int info_size = info.w * info.h / 2, band_count = 24, update_size = 7 + band_count;
constexpr int sprite_size = 212;
constexpr size_t empty_bytes = info.w * info.h * 2;
static_assert(empty_bytes <= sprite_size*sprite_size);
constexpr uint16_t rgb(int r, int g, int b) {
    return __builtin_bswap16(uint16_t((r>>3)<<11 | (g>>2)<<5 | (b>>3)));
}
constexpr uint16_t bg = rgb(25,15,24), cream = rgb(255,240,214), gold = rgb(236,183,122);
inline const uint8_t* asset(int id) {
    uint32_t offset;
    memcpy(&offset, music_blob + 4 * id, 4);
    return music_blob + offset;
}
inline uint16_t word(const uint8_t* p) { return p[0] | uint16_t(p[1])<<8; }

// Four variable-length clips share the work-page table format. Bytes are
// memory-mapped from the user's resource partition, never from the app.
struct SpriteClip {
    const uint8_t* palette;
    const uint8_t* offsets;
    const uint8_t* frames;
    uint32_t count;
    uint32_t offset(int i) const {
        uint32_t value;
        memcpy(&value, offsets + 4*i, 4);
        return value;
    }
};
inline SpriteClip sprites[1+action_count]{};

struct Player {
    uint8_t text[info_size]{}, levels[band_count]{};
    uint16_t palette[256]{}, gradient[128]{};
    uint32_t checksum = 0, frames = 0;
    uint8_t status = 0, volume = 255, beat = 0;
    int position = 0, duration = 0;
    int64_t updated = 0, next_frame = 0, hint_until = 0, sound_until = 0;
    int shown_status = -1, shown_volume = -1, shown_pos = -1, shown_duration = -1;
    int hint = 0;
    bool dirty = true, shown_playing = false;
    int clip_palette = -1, clip_frame = 0;
    float scale = 1, speed = 0, bands[band_count]{};
    Rotation rotation;
    int unique_slots[action_count+1]{}, available = 0;
    uint8_t sprite[sprite_size*sprite_size]{};
    int left = 0, top = 0, size = 0, source_x[stage.w]{}, heights[39]{};

    void init() {
        // A partial local set may reuse one animation for multiple slots.
        for (int i=1; i<=action_count; ++i) {
            bool duplicate=false;
            for (int j=1; j<i; ++j)
                if (sprites[j].frames==sprites[i].frames) duplicate=true;
            if (!duplicate) unique_slots[++available]=i;
        }
        for (int i=0; i<128; ++i)
            gradient[i] = rgb(186+i/2,44+i,83+i/3);
    }
    void clear() {
        checksum = 0;
        status = beat = 0;
        position = duration = 0;
        volume = 255;
        memset(levels,0,sizeof(levels));
        dirty = true;
        hint_until = sound_until = 0;
        scale = 1;
        speed = 0;
        memset(bands,0,sizeof(bands));
    }
    void update(const uint8_t* packet, int64_t now) {
        status = packet[0] <= 3 ? packet[0] : 0;
        // System audio without a media session can briefly go silent between beats.
        if (status==3) sound_until=now+800000;
        else if (status!=0) sound_until=0;
        volume = packet[1];
        position = word(packet+2);
        duration = word(packet+4);
        beat = packet[6];
        memcpy(levels, packet+7, band_count);
        updated = now;
    }
    void animate(int64_t now, uint8_t* decoded, bool playing) {
        const auto selected = unique_slots[rotation.select(now, playing, esp_random, available)];
        const auto& clip = sprites[selected];
        if (clip_palette != selected) {
            clip_palette = selected;
            clip_frame = 0;
            memcpy(palette, clip.palette, sizeof(palette));
        }
        const auto start = clip.offset(clip_frame);
        const auto* raw = clip.frames + start;
        const auto length = clip.offset(clip_frame + 1) - start;
        // Keep the previous frame separate from the scratch space used for UI tiles.
        auto* dst = clip_frame ? decoded : sprite;
        if (tinfl_decompress_mem_to_mem(dst,sizeof(sprite),raw,length,1) != sizeof(sprite)) {
            memset(sprite,255,sizeof(sprite));
            clip_frame = 0;
        } else {
            if (clip_frame)
                for (size_t i=0;i<sizeof(sprite);++i) sprite[i] += decoded[i];
            clip_frame = (clip_frame+1) % clip.count;
        }
        const bool live = now-updated < 280000;
        // Keep the base anchored. A full kick adds at most eight pixels.
        const float target = 1.f + (live && playing ? beat*(.038f/255) : 0);
        speed = .43f*speed + .30f*(target-scale);
        scale = std::clamp(scale+speed,.995f,1.04f);
        size = int(196*scale+.5f);
        left = (stage.w-size)/2;
        top = 239-size;
        for (int x=0;x<size;++x) source_x[x] = x*sprite_size/size;
        for (int i=0;i<band_count;++i) {
            const float value = live ? levels[i] : 0;
            bands[i] += (value-bands[i])*(value>bands[i] ? .83f : .30f);
        }
        for (int i=0;i<39;++i) {
            // Low frequencies are visible at both edges, even at maximum scale.
            const int edge = std::min(i,38-i);
            const int channel = edge + (i>19 ? 4 : 0);
            heights[i] = 1 + int(bands[channel] * .38f);
        }
        ++frames;
        next_frame += 1000000/24;
        if (next_frame <= now) next_frame = now+1000000/24;
    }
    void stage_rows(int y, int rows, uint16_t* out) const {
        const auto* image = asset(0);
        for (int j=y;j<y+rows;++j,out+=stage.w) {
            memcpy(out,image+((stage.y+j)*480+stage.x)*2,stage.w*2);
            const int dy = std::abs(138-j);
            if (dy<100) for (int i=0;i<39;++i) {
                const int h = heights[i];
                if (dy<=h) {
                    const uint16_t col = dy==h && h>4 ? gold : gradient[dy+16];
                    int x = 2+i*6;
                    out[x] = out[x+1] = out[x+2] = col;
                }
            }
            if (j>=top && j<top+size) {
                const auto* row = sprite + ((j-top)*sprite_size/size)*sprite_size;
                for (int x=0;x<size;++x) {
                    const auto pixel=row[source_x[x]];
                    if (pixel!=255) out[left+x] = palette[pixel];
                }
            }
        }
    }
    void info_rows(int y, int rows, uint16_t* out) const {
        for (int j=y;j<y+rows;++j) {
            const uint16_t ink = j<58 ? cream : j<82 ? gold : rgb(205,165,160);
            uint16_t colors[16];
            const int to = __builtin_bswap16(ink);
            for (int i=0;i<16;++i) {
                const int r=(to>>11)*8, g=((to>>5)&63)*4, b=(to&31)*8;
                colors[i]=rgb(25+(r-25)*i/15,15+(g-15)*i/15,24+(b-24)*i/15);
            }
            for (int x=0;x<info.w/2;++x) {
                uint8_t v = text[j*(info.w/2)+x];
                *out++ = colors[v>>4];
                *out++ = colors[v&15];
            }
        }
    }
    static void number(uint16_t* pixels, int stride, int x, int y, const char* s) {
        for (;*s;++s,x+=8) {
            for (int j=0;j<7;++j) {
                int bits = *s==':' ? (j==2||j==5 ? 4 : 0) :
                           *s=='-' ? (j==3 ? 14 : 0) : work_clock::digits[*s-'0'][j];
                for (int i=0;i<5;++i) if (bits & (16>>i))
                    pixels[(y+j)*stride+x+i]=pixels[(y+j)*stride+x+i+1]=cream;
            }
        }
    }
    void draw_progress(uint16_t* tmp) {
        std::fill_n(tmp,progress.w*progress.h,bg);
        const int done=duration ? std::min(199,position*199/duration) : 0;
        for (int i=0;i<200;++i)
            for (int j=5;j<8;++j)
                tmp[j*204+i+2]=i<done ? rgb(246,102,123) : rgb(85,49,58);
        for (int j=-2;j<=2;++j)
            for(int x=std::abs(j)-2;x<=2-std::abs(j);++x)
                tmp[(6+j)*204+2+done+x]=gold;
        char time[16];
        for (int i=0;i<2;++i) {
            int n=i ? duration : position;
            if (i && !duration) strcpy(time,"--:--");
            else std::snprintf(time,sizeof(time),"%02d:%02d",n/60,n%60);
            number(tmp,204,i ? 204-int(strlen(time))*8 : 2,17,time);
        }
        panel_draw(progress,reinterpret_cast<uint8_t*>(tmp));
    }
    void draw_volume(uint16_t* tmp) {
        std::fill_n(tmp,84*26,bg);
        const bool muted = volume==101;
        const int value=volume<=100 ? volume : 0;
        for (int i=0;i<10;++i)
            for (int j=0;j<5+i;++j)
                for (int k=0;k<3;++k)
                    tmp[(19-j)*84+i*5+k] = i*10<value ? gold : rgb(98,56,65);
        char text[8];
        std::snprintf(text,sizeof(text),"%d",value);
        number(tmp,84,58,10,muted ? "--" : volume==255 ? "---" : text);
        panel_draw({376,51,84,26},reinterpret_cast<uint8_t*>(tmp));
    }
};
inline Player player;

inline void render(int64_t now, bool online, bool refresh, uint8_t* decoded, uint16_t* tmp) {
    auto& p=player;
    if (refresh) {
        panel_draw({0,0,480,320},asset(0));
        p.next_frame=now;
    }
    const int status = p.status==0 && now<p.sound_until ? 3 : p.status;
    int state=!online ? 0 : now<p.hint_until ? p.hint : status+1;
    bool playing=online && (status==1 || status==3);
    if (refresh || p.shown_status!=state || playing!=p.shown_playing) {
        panel_draw(badge,asset(7+state));
        panel_draw(buttons,asset(5+playing));
        p.shown_playing=playing;
        p.shown_status=state;
    }
    if (refresh || p.dirty) {
        if (online && p.checksum)
            panel_rows(info,[](int y,int n,uint16_t* out){player.info_rows(y,n,out);});
        else {
            const int id = online ? 3 : 4;
            const auto* raw = asset(id);
            if (tinfl_decompress_mem_to_mem(decoded,empty_bytes,raw,asset(id+1)-raw,1)==empty_bytes)
                panel_draw(info,decoded);
        }
        p.dirty=false;
    }
    if (refresh || p.shown_pos!=p.position || p.shown_duration!=p.duration) {
        p.draw_progress(tmp);
        p.shown_pos=p.position;
        p.shown_duration=p.duration;
    }
    if (refresh || p.shown_volume!=p.volume) {
        p.draw_volume(tmp);
        p.shown_volume=p.volume;
    }
    if (now>=p.next_frame) {
        p.animate(now,decoded,playing);
        panel_rows(stage,[](int y,int n,uint16_t* out){player.stage_rows(y,n,out);});
    }
}
}

