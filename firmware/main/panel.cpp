#include "panel.hpp"
#include "gesture.hpp"

#include <algorithm>
#include <cstring>
#include "XPowersAXP2101.tpp"
#include "driver/i2c_master.h"
#include "driver/ledc.h"
#include "driver/spi_master.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_st7796.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

namespace {
constexpr int ROWS = 16;
constexpr int WIDTH = 480;
i2c_master_bus_handle_t bus;
i2c_master_dev_handle_t pmu;
i2c_master_dev_handle_t touch;
esp_lcd_panel_handle_t lcd;
SemaphoreHandle_t transfer_done;
uint16_t* dma[2];
bool transfer_pending;
int next_buffer;
XPowersAXP2101 rails;

i2c_master_dev_handle_t i2c_device(uint8_t address) {
    i2c_device_config_t config{};
    config.dev_addr_length = I2C_ADDR_BIT_LEN_7;
    config.device_address = address;
    config.scl_speed_hz = 400000;
    i2c_master_dev_handle_t device;
    ESP_ERROR_CHECK(i2c_master_bus_add_device(bus, &config, &device));
    return device;
}

int pmu_read(uint8_t, uint8_t reg, uint8_t* bytes, uint8_t size) {
    return i2c_master_transmit_receive(pmu, &reg, 1, bytes, size, 60) == ESP_OK ? 0 : -1;
}

int pmu_write(uint8_t, uint8_t reg, uint8_t* bytes, uint8_t size) {
    uint8_t message[256] = {reg};
    memcpy(message + 1, bytes, size);
    return i2c_master_transmit(pmu, message, size + 1, 60) == ESP_OK ? 0 : -1;
}

void write_register(i2c_master_dev_handle_t device, uint8_t address, uint8_t value) {
    const uint8_t message[] = {address, value};
    ESP_ERROR_CHECK(i2c_master_transmit(device, message, sizeof(message), 60));
}

bool color_done(esp_lcd_panel_io_handle_t, esp_lcd_panel_io_event_data_t*, void*) {
    BaseType_t woke = pdFALSE;
    xSemaphoreGiveFromISR(transfer_done, &woke);
    return woke == pdTRUE;
}

void board_power() {
    i2c_master_bus_config_t wiring{};
    wiring.i2c_port = I2C_NUM_0;
    wiring.sda_io_num = GPIO_NUM_8;
    wiring.scl_io_num = GPIO_NUM_7;
    wiring.clk_source = I2C_CLK_SRC_DEFAULT;
    wiring.glitch_ignore_cnt = 7;
    wiring.flags.enable_internal_pullup = true;
    ESP_ERROR_CHECK(i2c_new_master_bus(&wiring, &bus));
    pmu = i2c_device(0x34);
    ESP_ERROR_CHECK(rails.begin(0x34, pmu_read, pmu_write) ? ESP_OK : ESP_FAIL);
    // Waveshare ESP32-S3-Touch-LCD-3.5 power-rail settings, in millivolts.
    rails.setDC1Voltage(3300); rails.setDC2Voltage(1000); rails.setDC3Voltage(3300);
    rails.setDC4Voltage(1000); rails.setDC5Voltage(3300);
    rails.setALDO1Voltage(3300); rails.setALDO2Voltage(3300);
    rails.setALDO3Voltage(3300); rails.setALDO4Voltage(3300);
    rails.setBLDO1Voltage(1500); rails.setBLDO2Voltage(2800);
    rails.setCPUSLDOVoltage(1000); rails.setDLDO1Voltage(3300);
    rails.enableDC2(); rails.enableDC3(); rails.enableDC4(); rails.enableDC5();
    rails.enableALDO1(); rails.enableALDO2(); rails.enableALDO3(); rails.enableALDO4();
    rails.enableBLDO1(); rails.enableBLDO2(); rails.enableCPUSLDO(); rails.enableDLDO1();
    rails.disableTSPinMeasure(); rails.disableWatchdog();
    rails.enableBattDetection();
    rails.enableBattVoltageMeasure();
    rails.enableGauge();
    const auto expander = i2c_device(0x20);
    write_register(expander, 1, 0x80);
    write_register(expander, 3, 0x7d);
    vTaskDelay(pdMS_TO_TICKS(50));
    write_register(expander, 1, 0x82);
    vTaskDelay(pdMS_TO_TICKS(100));
    if (i2c_master_probe(bus, 0x38, 20) == ESP_OK) {
        touch = i2c_device(0x38);
        write_register(touch, 0xd0, 0);
    }
}
}

void panel_init() {
    board_power();
    transfer_done = xSemaphoreCreateBinary();
    dma[0] = static_cast<uint16_t*>(heap_caps_malloc(WIDTH * ROWS * 2, MALLOC_CAP_DMA));
    dma[1] = static_cast<uint16_t*>(heap_caps_malloc(WIDTH * ROWS * 2, MALLOC_CAP_DMA));
    ESP_ERROR_CHECK(transfer_done && dma[0] && dma[1] ? ESP_OK : ESP_ERR_NO_MEM);
    spi_bus_config_t spi{};
    spi.mosi_io_num = 1; spi.miso_io_num = -1; spi.sclk_io_num = 5;
    spi.quadwp_io_num = -1; spi.quadhd_io_num = -1; spi.max_transfer_sz = WIDTH * ROWS * 2;
    ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &spi, SPI_DMA_CH_AUTO));
    esp_lcd_panel_io_spi_config_t io{};
    io.dc_gpio_num = 3; io.cs_gpio_num = -1; io.pclk_hz = 80000000;
    io.lcd_cmd_bits = 8; io.lcd_param_bits = 8; io.trans_queue_depth = 2;
    io.on_color_trans_done = color_done;
    esp_lcd_panel_io_handle_t io_handle;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(static_cast<esp_lcd_spi_bus_handle_t>(SPI2_HOST), &io, &io_handle));
    esp_lcd_panel_dev_config_t config{};
    config.reset_gpio_num = -1; config.rgb_ele_order = LCD_RGB_ELEMENT_ORDER_BGR; config.bits_per_pixel = 16;
    ESP_ERROR_CHECK(esp_lcd_new_panel_st7796(io_handle, &config, &lcd));
    ESP_ERROR_CHECK(esp_lcd_panel_reset(lcd));
    ESP_ERROR_CHECK(esp_lcd_panel_init(lcd));
    ESP_ERROR_CHECK(esp_lcd_panel_invert_color(lcd, true));
    ESP_ERROR_CHECK(esp_lcd_panel_swap_xy(lcd, true));
    ESP_ERROR_CHECK(esp_lcd_panel_mirror(lcd, false, false));
    ESP_ERROR_CHECK(esp_lcd_panel_disp_on_off(lcd, true));

    ledc_timer_config_t timer{};
    timer.speed_mode = LEDC_LOW_SPEED_MODE; timer.timer_num = LEDC_TIMER_0;
    timer.duty_resolution = LEDC_TIMER_10_BIT; timer.freq_hz = 5000; timer.clk_cfg = LEDC_AUTO_CLK;
    ESP_ERROR_CHECK(ledc_timer_config(&timer));
    ledc_channel_config_t backlight{};
    backlight.gpio_num = 6; backlight.speed_mode = LEDC_LOW_SPEED_MODE;
    backlight.channel = LEDC_CHANNEL_0; backlight.timer_sel = LEDC_TIMER_0; backlight.duty = 800;
    ESP_ERROR_CHECK(ledc_channel_config(&backlight));
}

static void draw(Rect rect, const uint8_t* pixels, const uint16_t* palette,
                 Rect overlay, const uint8_t* overlay_pixels, PaintRows paint) {
    for (int y = 0; y < rect.h; y += ROWS) {
        const int rows = std::min(ROWS, rect.h - y);
        const int count = rect.w * rows;
        auto* buffer = dma[next_buffer];
        if (paint) {
            paint(y, rows, buffer);
        } else if (palette) {
            for (int i = 0; i < count; ++i) buffer[i] = palette[pixels[i]];
            pixels += count;
        } else {
            memcpy(buffer, pixels, count * 2);
            pixels += count * 2;
        }
        if (overlay_pixels) {
            const int top = rect.y + y;
            const int first = std::max(top, overlay.y);
            const int last = std::min(top + rows, overlay.y + overlay.h);
            for (int row = first; row < last; ++row) {
                auto* target = buffer + (row - top) * rect.w + overlay.x - rect.x;
                const auto* source = overlay_pixels + (row - overlay.y) * overlay.w * 2;
                memcpy(target, source, overlay.w * 2);
            }
        }
        if (transfer_pending) {
            ESP_ERROR_CHECK(xSemaphoreTake(transfer_done, pdMS_TO_TICKS(100)) == pdTRUE ? ESP_OK : ESP_ERR_TIMEOUT);
        }
        ESP_ERROR_CHECK(esp_lcd_panel_draw_bitmap(lcd, rect.x, rect.y + y, rect.x + rect.w, rect.y + y + rows, buffer));
        transfer_pending = true;
        next_buffer ^= 1;
    }
}

void panel_draw(Rect rect, const uint8_t* pixels, const uint16_t* palette,
                Rect overlay, const uint8_t* overlay_pixels) {
    draw(rect, pixels, palette, overlay, overlay_pixels, nullptr);
}

void panel_rows(Rect rect, PaintRows paint) {
    draw(rect, nullptr, nullptr, {}, nullptr, paint);
}

int panel_battery(bool& charging) {
    charging = false;
    const int percent = rails.getBatteryPercent();
    if (percent < 0 || percent > 100) return -1;
    charging = rails.isCharging();
    return percent;
}

int panel_touch(mc::Point* points) {
    uint8_t reg = 0x02;
    uint8_t points_raw[13];
    if (!touch || i2c_master_transmit_receive(touch, &reg, 1, points_raw, sizeof(points_raw), 8) != ESP_OK) return -1;
    return mc::decode_touch(points_raw, sizeof(points_raw), points);
}
