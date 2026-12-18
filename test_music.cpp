// Portable input tests for the exact touch decoder and state machine used on the board.
#include "firmware/main/navigation.hpp"
#include "firmware/main/music_rotation.hpp"
#include <cassert>
#include <vector>
#include <cstdio>

int main() {
    unsigned starts=0;
    for (unsigned seed=0;seed<6;++seed) {
        music::Rotation r;
        int64_t now=0;
        unsigned draw=0;
        auto rng=[&](){ return draw; };
        auto shuffle=[&](){ return seed; };
        assert(r.select(now,false,rng)==0);
        int clip=r.select(now,true,shuffle);
        starts |= 1u<<r.current;
        unsigned seen=0;
        for (unsigned i=0;i<153;++i) {
            assert((clip==1 || clip==2 || clip==3) && r.current>=0 && r.current<3);
            seen |= 1u<<r.current;
            if (i%3==2) { assert(seen==7); seen=0; }
            auto end=now+int64_t(r.duration)*1000000;
            assert(r.select(now+1000000,false,rng)==0);
            assert(r.select(now+601000000,true,rng)==clip);
            end+=600000000;
            r.suspend(end-1);
            end+=500000000;
            assert(r.select(end-1,true,rng)==clip);
            draw=i+151;
            const auto previous=clip;
            clip=r.select(end,true,rng);
            assert(clip!=previous && r.duration==30+int(i%151));
            now=end;
        }
    }
    assert(starts==7);
    for (int n : {1,2}) {
        music::Rotation partial;
        int previous=0;
        for (int64_t i=0;i<10;i++) {
            int slot=partial.select(i*181000000,true,[]{return 7u;},n);
            assert(slot>=1 && slot<=n && (n==1 || previous!=slot));
            previous=slot;
        }
    }
    puts("Rotation tests passed");
    Navigation nav;
    using C=Navigation::Command;
    std::vector<C> actions;
    int value=-1;
    nav.command=[&](C c,int n){actions.push_back(c);value=n;};
    auto send=[&](int t,int count,int x=0,int y=0,bool swapped=false) {
        mc::Point points[2]={{float(x),float(y),0},{float(x+80),float(y+5),1}};
        if (swapped) std::swap(points[0],points[1]);
        nav.touch(t,points,count);
    };
    mc::Point p[2];
    uint8_t sample[13]={2,0,100,0,70,0,0,0x80,120,0x11,0,0,0};
    assert(mc::decode_touch(sample,13,p)==2);
    assert(p[0].x==70 && p[0].y==219 && p[1].x==256 && p[1].y==199);
    sample[1]=0x40;
    assert(mc::decode_touch(sample,13,p)==1 && p[0].id==1);
    send(0,1,350,25); send(105,0); send(181,0);
    assert(actions.size()==1 && actions.back()==C::Drink);
    send(500,1,350,25); send(990,1,350,25); assert(!nav.menu);
    send(1010,1,350,25); assert(nav.menu);
    send(1100,0); send(1180,0); assert(nav.menu && actions.size()==1);
    send(1300,1,351,168); send(1380,0); send(1460,0); send(1880,0);
    assert(nav.music && !nav.menu && actions.size()==1);
    send(2000,2,120,80); send(2060,2,120,115);
    send(2110,2,121,180,true); send(2150,1,120,180);
    send(2200,0); send(2270,0);
    assert(actions.size()==2 && actions.back()==C::Next);
    send(2600,2,120,220); send(2660,2,122,130); send(2690,0); send(2770,0);
    assert(actions.size()==3 && actions.back()==C::Previous);
    send(3000,2,120,80); send(3060,2,120,127); send(3120,0); send(3200,0);
    assert(actions.size()==3);
    nav.volume=50;
    send(3400,2,120,80); send(3470,2,216,80); send(3550,0); send(3630,0);
    assert(actions.back()==C::Volume && value>50);
    send(4000,1,340,235); send(4080,0); send(4220,0); send(4500,0);
    assert(actions.back()==C::Play);
    send(4700,2,60,130); send(4780,0); send(4850,0);
    send(4920,2,60,130); send(5000,0); send(5080,0);
    assert(actions.back()==C::Mute);
    const auto before=actions.size();
    send(5300,1,170,130); send(5820,1,170,130); send(6030,1,90,130);
    send(6110,0); send(6220,0); send(6500,0);
    assert(!nav.music && !nav.menu && actions.size()==before);
    send(7000,1,280,130); send(7540,1,280,130); send(7600,0); send(7700,0);
    send(14000,0); assert(!nav.menu && !nav.music);
    puts("Touch tests passed");
}

