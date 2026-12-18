#pragma once
#include <cstdint>
#include <utility>

namespace music {
// Index 0 is idle, indices 1..3 are playback slots in the local pack.
constexpr int action_count = 3;

struct Rotation {
    int current = -1;
    int order[action_count]{};
    int next = action_count;
    int duration = 0;
    int64_t remaining = 0;
    int64_t last = -1;

    // Count only visible playback. Pauses, page changes and menus keep the draw.
    void suspend(int64_t now) {
        if (last >= 0) remaining -= now-last;
        last = -1;
    }
    template<class Random>
    int select(int64_t now, bool playing, Random random, int available=action_count) {
        suspend(now);
        if (!playing) return 0;
        if (remaining <= 0) {
            // Play each action once per round, without repeats across rounds.
            if (next >= available) {
                for (int i=0;i<available;++i) order[i]=i;
                for (int i=available-1;i>0;--i) {
                    std::swap(order[i],order[random()%(i+1)]);
                }
                if (available>1 && order[0]==current) {
                    std::swap(order[0],order[1+random()%(available-1)]);
                }
                next=0;
            }
            current=order[next++];
            duration = 30 + random() % 151;
            remaining = int64_t(duration)*1000000;
        }
        last = now;
        return 1 + current;
    }
};
}
