#pragma once
#include "gesture.hpp"

// Touch input is processed on the rendering thread. Only the music page can
// issue playback commands. Never treat releasing the long press as a tap.
struct Navigation {
    enum class Command { Drink, Play, Next, Previous, Mute, Volume };
    mc::Gesture gesture;
    std::function<void(Command,int)> command;
    bool music = false, menu = false, highlight = false, refresh = false, menu_dirty = false;
    int volume = 0, start_volume = 0, last_volume = 0, last_x = 0, last_y = 0;
    uint64_t now = 0, expires = 0, sent = 0;
    Navigation() {
        gesture.emit = [this](mc::Action action, float x, float y){ handle(action,x,y); };
    }
    void select(bool page) {
        menu = false;
        music = page;
        refresh = true;
        gesture.single_due = gesture.double_due = 0;
    }
    void touch(uint64_t ms, mc::Point* p, int count) {
        now=ms;
        const bool choosing=menu;
        if (count>=0) gesture.sample(ms,p,count,music && !menu);
        if (choosing || !music) gesture.single_due=0;
        if (menu && !gesture.active && ms>expires) select(music);
    }
    void handle(mc::Action action, float x, float y) {
        using A=mc::Action;
        if (action==A::Long) {
            menu=true;
            highlight=music;
            menu_dirty=true;
            expires=now+6000;
        }
        if (menu) {
            if (action==A::Pager) {
                bool page = std::abs(x)>=60 ? !music : music;
                if (highlight!=page) { highlight=page; menu_dirty=true; }
            } else if (action==A::PageEnd) {
                if (!y && std::abs(x)>=60) select(!music);
                else expires=now+6000;
            } else if (action==A::ControlEnd) {
                if (gesture.movement<14 && y>=129 && y<192 && x>=75 && x<405)
                    select(x>=240);
                else select(music);
            } else if (action==A::Tap) gesture.single_due=0;
            return;
        }
        if (action==A::ControlEnd) {
            last_x=int(x); last_y=int(y);
            if (!music && gesture.movement<12 && x>=308 && x<453 && y>=12 && y<45)
                command(Command::Drink,0);
        }
        if (!music) return;
        if (action==A::Tap) {
            if (last_y>=211 && last_y<275 && last_x>=256 && last_x<460) {
                if (last_x<324) return command(Command::Previous,0);
                if (last_x>=392) return command(Command::Next,0);
            }
            command(Command::Play,0);
        } else if (action==A::Track) command(x>0 ? Command::Next : Command::Previous,0);
        else if (action==A::Mute) command(Command::Mute,0);
        else if (action==A::TwoBegin) start_volume=last_volume=volume;
        else if ((action==A::Volume || action==A::VolumeEnd) && start_volume<=100) {
            int target=std::clamp(start_volume+int(std::lround(x*100/480)),0,100);
            if (target!=last_volume && (action==A::VolumeEnd || now>=sent+65)) {
                sent=now;
                last_volume=target;
                command(Command::Volume,target);
            }
        }
    }
};

