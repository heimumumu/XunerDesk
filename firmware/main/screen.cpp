#include "panel.hpp"
#include "indicators.hpp"
#include "wireless.hpp"
#include "esp_attr.h"
#include "work_clock.hpp"
#include "music.hpp"
#include "navigation.hpp"

#include <algorithm>
#include <array>
#include <cstdio>
#include <cstring>
#include "driver/usb_serial_jtag.h"
#include "esp_partition.h"
#include "esp_rom_crc.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

extern "C" size_t tinfl_decompress_mem_to_mem(void*, size_t, const void*, size_t, int);

namespace {
constexpr Rect wall_area{28, 14, work_clock::wall_width, work_clock::height};
constexpr Rect timer_area{150, 14, work_clock::work_width, work_clock::height};
int64_t midnight_us;
bool time_synced;
uint32_t wall_drawn = UINT32_MAX;
uint32_t wall_crc;
uint32_t elapsed_seconds = 0;
uint32_t drawn_seconds = UINT32_MAX;
uint32_t clock_crc = 0;
constexpr Rect full{0, 0, 480, 320}, portrait{18, 56, 228, 244}, status{263, 95, 192, 61};
constexpr Rect quota{263, 198, 192, 61}, connection{263, 273, 192, 18};
constexpr Rect button{308, 12, 145, 33}, meter{25, 277, 166, 22}, roll_area{159, 280, 28, 16};
constexpr int states = 6;
constexpr int clip_count = 18;
constexpr int toast_a = 14, toast_b = 15, drink_low = 16, drink_high = 17;
constexpr int meter_count = 102, roll_count = 11;
constexpr int parse_zlib_header = 1;
constexpr int fps = 24;
constexpr int64_t second = 1000000;
constexpr int64_t timeout = 6 * second;
constexpr size_t area(Rect rect) { return rect.w * rect.h; }
constexpr bool contains(Rect outer, Rect inner) {
    return inner.x >= outer.x && inner.y >= outer.y &&
           inner.x + inner.w <= outer.x + outer.w && inner.y + inner.h <= outer.y + outer.h;
}
static_assert(contains(portrait, meter) && contains(meter, roll_area));
static_assert(wall_area.x + wall_area.w <= timer_area.x && timer_area.x + timer_area.w <= button.x);
constexpr size_t quota_bytes = area(quota) * 2;
constexpr size_t frame_pixels = area(portrait);
constexpr size_t header_size = 11;
constexpr uint8_t signature[] = {'X', 'S', '2', '!'};
constexpr char pack_magic[] = "XUNER06";
constexpr int slot_count = clip_count + 1 + music::action_count;

struct Clip {
    const uint8_t* frames;
    const uint8_t* offsets;
    uint32_t count;
    std::array<uint16_t, 256> palette;
};

std::array<Clip, clip_count> clips;
const uint8_t *base, *initial_quota, *offline_quota, *offline_link, *online_link, *status_tiles;
const uint8_t *meter_tiles, *roll_tiles;
EXT_RAM_BSS_ATTR uint8_t message[header_size + quota_bytes];
size_t received;
EXT_RAM_BSS_ATTR uint8_t balance[quota_bytes];
bool has_balance, quota_dirty;
int active;
int active_clip;
uint32_t active_token;
bool play_once;
uint32_t shown_clip;
int64_t last_seen;
uint32_t frames_rendered;
uint32_t draw_us_max;
uint32_t balance_crc;
uint32_t tap_count;
int usage = 255, roll;
EXT_RAM_BSS_ATTR uint8_t decoded[frame_pixels];
static_assert(frame_pixels >= music::sprite_size*music::sprite_size);
Navigation nav;
indicators::State indicator;
static_assert(contains(connection, indicators::work));
uint32_t command_id;
bool drink_tapped;
uint8_t meter_layer[area(meter) * 2];

uint32_t u32(const uint8_t* data) {
    return uint32_t(data[0]) | uint32_t(data[1]) << 8 | uint32_t(data[2]) << 16 | uint32_t(data[3]) << 24;
}

void load_assets() {
    const auto* partition = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, static_cast<esp_partition_subtype_t>(0x40), "screen");
    ESP_ERROR_CHECK(partition ? ESP_OK : ESP_ERR_NOT_FOUND);
    const void* mapped;
    esp_partition_mmap_handle_t handle;
    ESP_ERROR_CHECK(esp_partition_mmap(partition, 0, partition->size, ESP_PARTITION_MMAP_DATA, &mapped, &handle));
    const auto* bytes = static_cast<const uint8_t*>(mapped);
    ESP_ERROR_CHECK(memcmp(bytes, pack_magic, sizeof(pack_magic)) == 0 ? ESP_OK : ESP_ERR_INVALID_CRC);
    base = bytes + sizeof(pack_magic) + slot_count * 8;
    initial_quota = base + area(full) * 2;
    offline_quota = initial_quota + quota_bytes;
    offline_link = offline_quota + quota_bytes;
    online_link = offline_link + area(connection) * 2;
    status_tiles = online_link + area(connection) * 2;
    meter_tiles = status_tiles + states * area(status) * 2;
    roll_tiles = meter_tiles + meter_count * area(meter) * 2;
    size_t minimum_offset = roll_tiles + roll_count * area(roll_area) * 2 - bytes;
    for (int slot = 0; slot < slot_count; ++slot) {
        const auto* entry = bytes + sizeof(pack_magic) + slot * 8;
        const auto offset = u32(entry), count = u32(entry + 4);
        // Missing actions can reuse an earlier clip within the same format.
        bool shared = false;
        for (int i = slot < clip_count ? 0 : clip_count; i < slot; ++i)
            if (!memcmp(entry,bytes+sizeof(pack_magic)+8*i,8)) shared=true;
        const size_t header = 512 + (size_t(count)+1)*4;
        ESP_ERROR_CHECK(count && count<=144 && (shared || offset>=minimum_offset) &&
                        uint64_t(offset)+header<=partition->size ? ESP_OK : ESP_ERR_INVALID_SIZE);
        const auto* offsets = bytes+offset+512;
        const auto* frames = bytes+offset+header;
        const auto end = u32(offsets+4*count);
        ESP_ERROR_CHECK(uint64_t(offset)+header+end<=partition->size && !u32(offsets)
                        ? ESP_OK : ESP_ERR_INVALID_SIZE);
        for (uint32_t i=0; i<count; ++i)
            ESP_ERROR_CHECK(u32(offsets+4*i)<u32(offsets+4*(i+1)) ? ESP_OK : ESP_ERR_INVALID_SIZE);
        if (!shared) minimum_offset = offset+header+end;
        if (slot < clip_count) {
            auto& clip = clips[slot];
            clip.frames=frames;
            clip.offsets=offsets;
            clip.count=count;
            memcpy(clip.palette.data(),bytes+offset,512);
        } else {
            music::sprites[slot-clip_count]={bytes+offset, offsets, frames, count};
        }
    }
}

void report_page() {
    char line[64];
    const int len = snprintf(line, sizeof(line), "XUNER_MUSIC %d %08lx\n", int(nav.music),
                            (unsigned long)music::player.checksum);
    wireless::write(line, len);
}

void media_command(Navigation::Command cmd, int value) {
    using C=Navigation::Command;
    if (cmd==C::Drink) { drink_tapped=true; return; }
    const auto now=esp_timer_get_time();
    if (!last_seen || now-last_seen>=timeout) return;
    const char* verb=cmd==C::Play ? "play" : cmd==C::Next ? "next" :
                     cmd==C::Previous ? "prev" : cmd==C::Mute ? "mute" : "volume";
    if (cmd==C::Next || cmd==C::Previous) {
        music::player.hint=cmd==C::Next ? 6 : 5;
        music::player.hint_until=now+700000;
    }
    char line[64];
    const int len=snprintf(line,sizeof(line),"XUNER_KEY %lu %s %d\n",(unsigned long)++command_id,verb,value);
    wireless::write(line, len);
}

void handle_message(uint8_t kind, const uint8_t* data, size_t size, int64_t now) {
    if (kind == 1 && size == 0) {
        last_seen = now;
        char reply[96];
        const int length = snprintf(reply, sizeof(reply), "XUNER4 %lu %lu %d %08lx %lu %lu %lu %d %d\n", (unsigned long)frames_rendered,
                                    (unsigned long)draw_us_max, active, (unsigned long)balance_crc,
                                    (unsigned long)shown_clip, (unsigned long)active_token, (unsigned long)tap_count, usage, roll);
        wireless::write(reply, length);
        static constexpr char capability[] = "XUNER_CLOCK\nXUNER_TIME\n";
        wireless::write(capability, sizeof(capability) - 1);
        char lengths[80];
        const int n=snprintf(lengths,sizeof(lengths),"XUNER_LENGTHS %u %u %u %u %u\n",
            unsigned(clips[9].count),unsigned(clips[14].count),unsigned(clips[15].count),
            unsigned(clips[16].count),unsigned(clips[17].count));
        wireless::write(lengths,n);
        report_page();
    } else if (kind==10 && size==music::update_size && nav.music) {
        music::player.update(data,now);
        if (data[1]<=100) nav.volume=data[1];
        last_seen=now;
    } else if (kind==11 && (size==music::info_size || !size) && nav.music) {
        memcpy(music::player.text,data,size);
        music::player.checksum=esp_rom_crc32_le(0,data,size);
        music::player.dirty=true;
        report_page();
    } else if (kind==12 && size==1 && data[0]<=1) {
        nav.select(data[0]);
    } else if (kind==13 && !size) {
        char line[128];
        auto& p=music::player;
        const int len=snprintf(line,sizeof(line),"XUNER_AUDIO %d %d %lu %d %d %d %d %d %d %d %d %d %ld %08lx\n",
            int(nav.music), int(nav.menu), (unsigned long)p.frames, p.status, p.position, p.duration,
            p.size, *std::max_element(p.heights,p.heights+39), p.beat, p.clip_palette, p.clip_frame,
            p.rotation.duration, (long)(p.rotation.remaining/1000),
            (unsigned long)esp_rom_crc32_le(0,p.sprite,sizeof(p.sprite)));
        wireless::write(line, len);
    } else if (kind == 8 && size == 4 && u32(data) < 86400000u) {
        midnight_us = now - int64_t(u32(data)) * 1000;
        time_synced = true;
    } else if (kind == 9 && size == 0) {
        char reply[48];
        const int length = snprintf(reply, sizeof(reply), "XUNER_TIME_DRAWN %lu %08lx\n",
                                    (unsigned long)wall_drawn, (unsigned long)wall_crc);
        wireless::write(reply, length);
    } else if (kind == 7 && size == 0) {
        // Read-only diagnostic for the most recent timer tile sent to the LCD.
        char reply[48];
        const int length = snprintf(reply, sizeof(reply), "XUNER_DRAWN %lu %08lx\n",
                                    (unsigned long)drawn_seconds, (unsigned long)clock_crc);
        wireless::write(reply, length);
    } else if (kind == 6 && size == 4) {
        elapsed_seconds = u32(data);
        last_seen = now;
    } else if (kind == 2 && size == 1 && data[0] < states) {
        constexpr int legacy[] = {0, 6, 7, 12, 9, 13};
        active = data[0];
        active_clip = legacy[active];
        play_once = active >= 4;
        ++active_token;
        last_seen = now;
    } else if (kind == 4 && size == 7 && data[0] < states && data[1] < clip_count && data[2] <= 1) {
        active = data[0];
        active_clip = data[1];
        play_once = data[2];
        active_token = u32(data + 3);
        last_seen = now;
    } else if (kind == 5 && size == 2 && (data[0] <= 100 || data[0] == 255) && data[1] <= 10) {
        usage = data[0];
        roll = data[1];
        last_seen = now;
    } else if (kind == 3 && size == quota_bytes) {
        memcpy(balance, data, size);
        balance_crc = esp_rom_crc32_le(0, data, size);
        has_balance = quota_dirty = true;
        last_seen = now;
    }
}

bool permitted(uint8_t kind,size_t size) {
    return ((kind == 1 && size == 0) || (kind == 2 && size == 1) || (kind == 3 && size == quota_bytes) ||
              (kind == 4 && size == 7) || (kind == 5 && size == 2) ||
              (kind == 6 && size == 4) || (kind == 7 && size == 0) ||
              (kind == 8 && size == 4) || (kind == 9 && size == 0) ||
              (kind == 10 && size == music::update_size) || (kind == 11 && (size == music::info_size || !size)) ||
              (kind == 12 && size == 1) || (kind == 13 && size == 0));
}

void on_wireless(const uint8_t* bytes,size_t n,int64_t now) {
    if(n<header_size || memcmp(bytes,signature,4))return;
    size_t len=bytes[5]+size_t(bytes[6])*256;
    if(n==header_size+len && permitted(bytes[4],len) &&
       u32(bytes+7)==esp_rom_crc32_le(0,bytes+header_size,len))
        handle_message(bytes[4],bytes+header_size,len,now);
}

void poll_usb(int64_t now) {
    uint8_t chunk[1024];
    const int count = usb_serial_jtag_read_bytes(chunk, sizeof(chunk), 0);
    for (int index = 0; index < count; ++index) {
        const uint8_t byte = chunk[index];
        if (received < sizeof(signature) && byte != signature[received]) {
            received = byte == signature[0] ? 1 : 0;
            message[0] = signature[0];
            continue;
        }
        message[received++] = byte;
        if (received < header_size) continue;
        const size_t size = size_t(message[5]) | (size_t(message[6]) << 8);
        const uint8_t kind = message[4];
        if (!permitted(kind,size) && !((kind==14 || kind==16 || kind==17) && size==0) && !(kind==15 && size>=43 && size<=129)) {
            received = 0;
            continue;
        }
        if (received == header_size + size) {
            const auto* payload = message + header_size;
            if (u32(message + 7) == esp_rom_crc32_le(0, payload, size)) {
                if (kind==17) {
                    // Read-only USB diagnostics, independent of the active transport.
                    char line[80];
                    const int n = snprintf(line,sizeof(line),"XUNER_POWER %d %d %d %d %d %lu\n",
                        indicator.signal,indicator.percent,int(indicator.charging),int(nav.music),
                        int(wireless::connected()),(unsigned long)frames_rendered);
                    usb_serial_jtag_write_bytes(line,n,0);
                } else if(kind>=14)wireless::control(kind,payload,size);
                else if(!wireless::connected())handle_message(kind,payload,size,now);
            }
            if(kind==15)memset(message,0,received);
            received = 0;
        }
    }
}
}

static void screen_loop(void*) {
    load_assets();
    panel_init();
    music::player.init();
    nav.command=media_command;
    nav.volume=255;
    const auto *wall_bg = base + (wall_area.y * full.w + wall_area.x) * 2;
    const auto *startup = work_clock::render(wall_bg, full.w * 2, UINT32_MAX, true);
    panel_draw(full, base, nullptr, wall_area, startup);
    wall_crc = esp_rom_crc32_le(0, startup, area(wall_area) * 2);
    usb_serial_jtag_driver_config_t usb{};
    usb.tx_buffer_size = 256;
    usb.rx_buffer_size = 8192;
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb));
    wireless::init();
    bool previous_online = true;
    int64_t next_sample = 0;
    int previous_state = -1;
    int previous_clip = -1;
    int offline_clip = esp_random() % 2 ? 0 : 4;
    int offline_drink = -1;
    int offline_roll = 0;
    int shown_usage = -1, shown_roll = -1;
    uint32_t previous_token = 0;
    uint32_t previous_frame = UINT32_MAX;
    int64_t state_time = esp_timer_get_time();
    int64_t offline_since = state_time, drink_since = 0, next_touch = 0;
    for (;;) {
        const int64_t now = esp_timer_get_time();
        poll_usb(now);
        wireless::poll(now,on_wireless);
        const bool online = last_seen && now - last_seen < timeout;
        if (now>=next_touch) {
            next_touch=now+12000;
            mc::Point points[2];
            const int contacts=panel_touch(points);
            nav.touch(now/1000,points,contacts);
        }
        if (!online && previous_online) {
            has_balance=false; active=0; received=0; balance_crc=0;
            usage=255; roll=0;
            music::player.clear();
            nav.volume=255;
        }
        if (nav.menu || !nav.music) music::player.rotation.suspend(now);
        if (nav.menu) {
            if (nav.menu_dirty) {
                panel_draw(music::picker,music::asset(nav.highlight ? 2 : 1));
                nav.menu_dirty=false;
            }
            vTaskDelay(pdMS_TO_TICKS(3));
            continue;
        }
        const bool refresh=nav.refresh;
        bool redraw_indicator = refresh;
        if (now >= next_sample) {
            indicators::State current;
            current.signal = wireless::signal_level();
            current.percent = panel_battery(current.charging);
            redraw_indicator |= !next_sample || current != indicator;
            indicator = current;
            next_sample = now + 2 * second;
        }
        const auto local = time_synced ? uint32_t((now-midnight_us)/second%86400) : UINT32_MAX;
        if (refresh) {
            nav.refresh=false;
            if (!nav.music) music::player.clear();
            report_page();
        }
        if (nav.music) {
            auto& p=music::player;
            if (online!=previous_online) p.dirty=true;
            previous_online=online;
            auto before=p.frames;
            music::render(now,online,refresh,decoded,reinterpret_cast<uint16_t*>(decoded));
            if (p.frames!=before) ++frames_rendered;
            if (redraw_indicator) {
                constexpr auto r = indicators::music;
                const auto* bg = music::asset(0) + (r.y * full.w + r.x)*2;
                panel_draw(r,indicators::render(bg,true,indicator));
            }
        } else if (refresh) {
            const auto* overlay = work_clock::render(wall_bg,full.w*2,local,true);
            panel_draw(full,base,nullptr,wall_area,overlay);
            wall_drawn=local;
            wall_crc=esp_rom_crc32_le(0,overlay,area(wall_area)*2);
            previous_clip=previous_state=shown_usage=-1;
            drawn_seconds=UINT32_MAX;
            quota_dirty=true;
            offline_drink=-1;
            offline_roll=0;
        }
        if ((refresh && nav.music) || local != wall_drawn) {
            const auto area_to_draw = nav.music ? music::clock_area : wall_area;
            const auto* bg = (nav.music ? music::asset(0) : base)
                             + (area_to_draw.y * full.w + area_to_draw.x)*2;
            const auto* tile = work_clock::render(bg, full.w*2, local, true);
            panel_draw(area_to_draw, tile);
            wall_crc = esp_rom_crc32_le(0, tile, area(area_to_draw)*2);
            wall_drawn = local;
        }
        if (nav.music) {
            vTaskDelay(pdMS_TO_TICKS(2));
            continue;
        }
        if (drawn_seconds != elapsed_seconds) {
            const auto *background = base + (timer_area.y * full.w + timer_area.x) * 2;
            const auto *tile = work_clock::render(background, full.w * 2, elapsed_seconds, false);
            panel_draw(timer_area, tile);
            clock_crc = esp_rom_crc32_le(0, tile, area(timer_area) * 2);
            drawn_seconds = elapsed_seconds;
        }
        const int state = online ? active : 0;
        if (state != previous_state) {
            previous_state = state;
            panel_draw(status, status_tiles + state * area(status) * 2);
        }
        if (online != previous_online || quota_dirty) {
            panel_draw(quota, online ? (has_balance ? balance : initial_quota) : offline_quota);
            redraw_indicator = true;
            if (online != previous_online) previous_clip = -1;
            previous_online = online;
            quota_dirty = false;
            if (online) {
                offline_drink = -1; offline_roll = 0;
            }
        }
        if (redraw_indicator) {
            const auto* link = online ? online_link : offline_link;
            const auto* bg = link + (indicators::work.x - connection.x)*2;
            panel_draw(connection,link,nullptr,indicators::work,indicators::render(bg,false,indicator));
        }
        if (drink_tapped) {
            drink_tapped=false;
            if (online) {
                char event[32];
                const int length = snprintf(event, sizeof(event), "XUNER_TAP %lu\n", (unsigned long)++tap_count);
                wireless::write(event, length);
            } else if (offline_drink < 0) {
                offline_drink = esp_random() % 2 ? toast_a : toast_b;
                drink_since = now;
            }
        }
        if (!online && offline_drink >= 0) {
            const auto duration = clips[offline_drink].count * second / fps;
            if (!offline_roll && now - drink_since >= duration) {
                offline_roll = 1 + esp_random() % 10;
                offline_drink = offline_roll <= 5 ? drink_low : drink_high;
                drink_since = now;
            } else if (offline_roll && now - drink_since >= duration + second) {
                offline_drink = -1;
                offline_roll = 0;
                offline_since = now;
            }
        }
        if (!online && offline_drink < 0 && now - offline_since >= 60 * second) {
            offline_clip = esp_random() % 2 ? 0 : 4;
            offline_since = now;
        }
        const int meter_value = online && usage != 255 ? usage : 101;
        const int meter_roll = online ? roll : offline_roll;
        const bool meter_changed = meter_value != shown_usage || meter_roll != shown_roll;
        if (meter_changed) {
            memcpy(meter_layer, meter_tiles + meter_value * area(meter) * 2, sizeof(meter_layer));
            const auto* roll_pixels = roll_tiles + meter_roll * area(roll_area) * 2;
            for (int y = 0; y < roll_area.h; ++y) {
                const auto offset = ((roll_area.y - meter.y + y) * meter.w + roll_area.x - meter.x) * 2;
                memcpy(meter_layer + offset, roll_pixels + y * roll_area.w * 2, roll_area.w * 2);
            }
            shown_usage = meter_value;
            shown_roll = meter_roll;
        }
        const int slot = online ? active_clip : offline_drink >= 0 ? offline_drink : offline_clip;
        if (slot != previous_clip || (online && active_token != previous_token)) {
            previous_clip = slot;
            previous_token = active_token;
            previous_frame = UINT32_MAX;
            state_time = now;
        }
        shown_clip = slot;
        const auto& clip = clips[slot];
        uint32_t tick = ((now - state_time) * fps) / second;
        tick = (online ? play_once : offline_drink >= 0) ? std::min(tick, clip.count - 1) : tick % clip.count;
        if (tick != previous_frame) {
            const auto began = esp_timer_get_time();
            const auto start = u32(clip.offsets + tick * 4);
            const auto end = u32(clip.offsets + (tick + 1) * 4);
            ESP_ERROR_CHECK(tinfl_decompress_mem_to_mem(decoded, sizeof(decoded), clip.frames + start, end - start,
                                                       parse_zlib_header) == sizeof(decoded) ? ESP_OK : ESP_ERR_INVALID_CRC);
            panel_draw(portrait, decoded, clip.palette.data(), meter, meter_layer);
            draw_us_max = std::max(draw_us_max, static_cast<uint32_t>(esp_timer_get_time() - began));
            ++frames_rendered;
            previous_frame = tick;
        } else if (meter_changed) {
            panel_draw(meter, meter_layer);
        }
        vTaskDelay(pdMS_TO_TICKS(2));
    }
}

extern "C" void app_main() {
    // The ROM PNG-style inflater holds its Huffman tables on the caller's stack.
    ESP_ERROR_CHECK(xTaskCreatePinnedToCore(screen_loop, "xuner-screen", 24 * 1024, nullptr, 5, nullptr, 1) == pdPASS
                        ? ESP_OK : ESP_ERR_NO_MEM);
}
