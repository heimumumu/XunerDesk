#include "wireless.hpp"
#include <algorithm>
#include <atomic>
#include <cstring>
#include <cstdio>
#include <cerrno>
#include "driver/usb_serial_jtag.h"
#include "esp_wifi.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_attr.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "nvs_flash.h"
#include "nvs.h"
#include "lwip/sockets.h"
#include "mbedtls/gcm.h"
#include "mbedtls/md.h"

namespace wireless {
namespace {
constexpr int port=38471;
constexpr size_t max_packet=192*61*2+11;
struct Config { uint8_t ssid_len,pass_len,key[32],ssid[32],pass[63]; };
Config config{};
bool nvs_ok, started, enabled, active;
std::atomic<uint32_t> address{0};
std::atomic<int> reason{0};
std::atomic<bool> lost{false};
int64_t retry, last_rx, next_io;
int listener=-1, udp=-1, peer=-1;
uint8_t challenge[36];
mbedtls_gcm_context cipher;
uint64_t tx,rx;
size_t used,needed;
bool established;
EXT_RAM_BSS_ATTR uint8_t frame[max_packet+18];
EXT_RAM_BSS_ATTR uint8_t cleartext[max_packet];

void close_fd(int& fd) {
    if(fd>=0) { close(fd); fd=-1; }
}
void drop() {
    close_fd(peer);
    if(established) mbedtls_gcm_free(&cipher);
    established=active=false;
    used=0;
}
void close_all() {drop();close_fd(listener);close_fd(udp);}
void event(void*,esp_event_base_t base,int32_t id,void* info) {
    if(base==IP_EVENT && id==IP_EVENT_STA_GOT_IP) {
        address=static_cast<ip_event_got_ip_t*>(info)->ip_info.ip.addr;
        reason=0;
    } else if(base==WIFI_EVENT && id==WIFI_EVENT_STA_DISCONNECTED) {
        reason=static_cast<wifi_event_sta_disconnected_t*>(info)->reason;
        address=0;lost=true;
    } else if(base==IP_EVENT && id==IP_EVENT_STA_LOST_IP) {
        address=0;lost=true;
    }
}
bool start_wifi() {
    if(started) return true;
    if(esp_netif_init()!=ESP_OK || esp_event_loop_create_default()!=ESP_OK ||
       !esp_netif_create_default_wifi_sta()) return false;
    wifi_init_config_t opts=WIFI_INIT_CONFIG_DEFAULT();
    opts.nvs_enable=0;
    if(esp_wifi_init(&opts)!=ESP_OK || esp_wifi_set_storage(WIFI_STORAGE_RAM)!=ESP_OK ||
       esp_event_handler_register(WIFI_EVENT,WIFI_EVENT_STA_DISCONNECTED,event,nullptr)!=ESP_OK ||
       esp_event_handler_register(IP_EVENT,IP_EVENT_STA_GOT_IP,event,nullptr)!=ESP_OK ||
       esp_event_handler_register(IP_EVENT,IP_EVENT_STA_LOST_IP,event,nullptr)!=ESP_OK ||
       esp_wifi_set_mode(WIFI_MODE_STA)!=ESP_OK || esp_wifi_start()!=ESP_OK) return false;
    started=true;
    return true;
}
bool valid(const Config& c) {
    return c.ssid_len>0 && c.ssid_len<=32 && c.pass_len>=8 && c.pass_len<=63 &&
           !memchr(c.ssid,0,c.ssid_len) && !memchr(c.pass,0,c.pass_len);
}
bool connect_wifi() {
    if(!valid(config) || !start_wifi()) return false;
    wifi_config_t c{};
    memcpy(c.sta.ssid,config.ssid,config.ssid_len);
    memcpy(c.sta.password,config.pass,config.pass_len);
    c.sta.threshold.authmode=WIFI_AUTH_WPA2_PSK;
    c.sta.pmf_cfg.capable=true;
    c.sta.scan_method=WIFI_ALL_CHANNEL_SCAN;
    if(esp_wifi_set_config(WIFI_IF_STA,&c)!=ESP_OK) return false;
    enabled=true;
    retry=esp_timer_get_time()+12000000;
    esp_wifi_connect();
    return true;
}
bool save(const Config* data) {
    nvs_handle_t h;
    if(!nvs_ok || nvs_open("xuner",NVS_READWRITE,&h)!=ESP_OK)return false;
    auto e=data ? nvs_set_blob(h,"wifi",data,sizeof(Config)) : nvs_erase_key(h,"wifi");
    if(!data && e==ESP_ERR_NVS_NOT_FOUND)e=ESP_OK;
    if(e==ESP_OK)e=nvs_commit(h);
    nvs_close(h);
    return e==ESP_OK;
}
void usb_status(bool ok) {
    char line[100];
    const uint32_t ip=address.load();
    int n=snprintf(line,sizeof line,"XUNER_NET %d %u.%u.%u.%u %d %d\n",
        !ok ? 3 : !enabled ? 0 : ip ? 2 : 1,
        unsigned(ip&255),unsigned((ip>>8)&255),unsigned((ip>>16)&255),unsigned(ip>>24),
        reason.load(),active?1:0);
    usb_serial_jtag_write_bytes(line,n,0);
}
int bind_socket(int type) {
    int fd=socket(AF_INET,type,0);
    if(fd<0)return -1;
    sockaddr_in addr{};
    addr.sin_family=AF_INET;
    addr.sin_port=htons(port);
    addr.sin_addr.s_addr=address.load();
    int yes=1;
    setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&yes,sizeof yes);
    if(type==SOCK_DGRAM)addr.sin_addr.s_addr=INADDR_ANY;
    if(fcntl(fd,F_SETFL,O_NONBLOCK)<0 || bind(fd,(sockaddr*)&addr,sizeof addr)<0 ||
       (type==SOCK_STREAM && listen(fd,1)<0))close_fd(fd);
    return fd;
}
void discover() {
    uint8_t buf[32];
    sockaddr_in from{};
    socklen_t len=sizeof from;
    int n=recvfrom(udp,buf,sizeof buf,0,(sockaddr*)&from,&len);
    if(n==20 && !memcmp(buf,"XUD1",4)) {
        memcpy(buf,"XUA1",4);
        sendto(udp,buf,20,0,(sockaddr*)&from,len);
    }
}
// USB provisioning installs a 256-bit random key. Each endpoint contributes
// fresh randomness, and direction-specific counters never repeat in a session.
bool key_setup() {
    memcpy(challenge+20,frame,16);
    uint8_t key[32];
    if(mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),config.key,32,
                       challenge,sizeof challenge,key)!=0)return false;
    mbedtls_gcm_init(&cipher);
    int rc=mbedtls_gcm_setkey(&cipher,MBEDTLS_CIPHER_ID_AES,key,256);
    memset(key,0,sizeof key);
    if(rc){mbedtls_gcm_free(&cipher);return false;}
    tx=rx=0;
    established=true;
    return true;
}
void notify(const char* data,size_t n) {
    if(!established || n>192)return;
    uint8_t out[210],iv[12]={'X','S','2','B'};
    memcpy(iv+4,&tx,8);++tx;
    out[0]=n;out[1]=n>>8;
    if(mbedtls_gcm_crypt_and_tag(&cipher,MBEDTLS_GCM_ENCRYPT,n,iv,sizeof iv,out,2,
       (const uint8_t*)data,out+2,16,out+2+n)!=0 ||
       send(peer,out,n+18,0)!=int(n+18))drop();
}
void accept_client(int64_t now) {
    peer=accept(listener,nullptr,nullptr);
    if(peer<0)return;
    int yes=1;
    setsockopt(peer,IPPROTO_TCP,TCP_NODELAY,&yes,sizeof yes);
    memcpy(challenge,"XUW1",4);esp_fill_random(challenge+4,16);
    if(fcntl(peer,F_SETFL,O_NONBLOCK)<0 || send(peer,challenge,20,0)!=20){drop();return;}
    used=0;needed=16;last_rx=now;
}
}
void init() {
    // Never erase someone else's NVS partition on an initialization failure.
    nvs_ok=nvs_flash_init()==ESP_OK;
    nvs_handle_t h;
    if(!nvs_ok || nvs_open("xuner",NVS_READONLY,&h)!=ESP_OK)return;
    size_t n=sizeof config;
    bool ok=nvs_get_blob(h,"wifi",&config,&n)==ESP_OK && n==sizeof config;
    nvs_close(h);
    if(ok)connect_wifi();
}
void control(uint8_t kind,const uint8_t* data,size_t n) {
    if(kind==14){usb_status(true);return;}
    Config next{};
    if(kind==15) {
        if(n<34 || n!=size_t(34+data[0]+data[1]) || data[0]>32 || data[1]>63){usb_status(false);return;}
        next.ssid_len=data[0];next.pass_len=data[1];
        memcpy(next.key,data+2,32);
        memcpy(next.ssid,data+34,next.ssid_len);
        memcpy(next.pass,data+34+next.ssid_len,next.pass_len);
        if(!valid(next)){usb_status(false);return;}
    }
    if(!save(kind==15 ? &next : nullptr)){usb_status(false);return;}
    enabled=false;close_all();
    if(started)esp_wifi_disconnect();
    address=0;reason=0;config=next;
    if(kind==16 && started)esp_wifi_stop();
    if(kind==15 && started)esp_wifi_start();
    usb_status(kind==16 || connect_wifi());
}
bool connected(){return active;}

int signal_level() {
    // Wi-Fi association is independent of the desktop session (including USB).
    if (!enabled) return -1;
    wifi_ap_record_t ap{};
    if (!address.load() || esp_wifi_sta_get_ap_info(&ap) != ESP_OK) return 0;
    return ap.rssi >= -60 ? 3 : ap.rssi >= -73 ? 2 : 1;
}
void write(const char* data,size_t n){
    if(active)notify(data,n);
    else usb_serial_jtag_write_bytes(data,n,0);
}
void poll(int64_t now,void (*on_packet)(const uint8_t*,size_t,int64_t)) {
    if(!enabled || now<next_io)return;
    next_io=now+(peer<0?50000:4000);
    if(lost.exchange(false)){close_all();retry=now+3500000;}
    if(!address.load()){
        if(now>=retry){esp_wifi_connect();retry=now+12000000;}
        return;
    }
    if(listener<0)listener=bind_socket(SOCK_STREAM);
    if(udp<0)udp=bind_socket(SOCK_DGRAM);
    if(udp>=0 && peer<0)discover();
    if(listener<0)return;
    if(peer<0){accept_client(now);return;}
    if(now-last_rx>(active?6000000:2500000)){drop();return;}
    for(int iter=0;iter<8 && peer>=0;++iter) {
        int n=recv(peer,frame+used,needed-used,0);
        if(n<0 && (errno==EAGAIN || errno==EWOULDBLOCK))return;
        if(n<=0){drop();return;}
        used+=n;
        if(used<needed)continue;
        if(!established){
            if(!key_setup()){drop();return;}
            used=0;needed=2;notify("XUNER_SECURE\n",13);
        } else if(needed==2){
            size_t sz=frame[0]+size_t(frame[1])*256;
            if(sz<11 || sz>max_packet){drop();return;}
            needed=sz+18;
        } else {
            size_t sz=needed-18;
            uint8_t iv[12]={'X','S','2','P'};
            memcpy(iv+4,&rx,8);++rx;
            if(mbedtls_gcm_auth_decrypt(&cipher,sz,iv,sizeof iv,frame,2,
                frame+2+sz,16,frame+2,cleartext)!=0){drop();return;}
            if(!active && (sz!=11 || memcmp(cleartext,"XS2!\x01",5))){drop();return;}
            active=true;last_rx=now;used=0;needed=2;
            on_packet(cleartext,sz,now);
        }
    }
}
}
