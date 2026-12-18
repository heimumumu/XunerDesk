#pragma once
#include <cstdint>
#include <cstddef>

namespace wireless {
void init();
void poll(int64_t now, void (*on_packet)(const uint8_t*,size_t,int64_t));
void control(uint8_t kind,const uint8_t* data,size_t len);
bool connected();
int signal_level(); // -1 disabled, 0 offline, 1..3 associated with an IP
void write(const char* data,size_t length);
}
