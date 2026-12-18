if(NOT EXISTS "${CMAKE_CURRENT_LIST_DIR}/music.bin")
    message(FATAL_ERROR "Missing music.bin. Run python pack_music.py before building.")
endif()
idf_component_register(SRCS "screen.cpp" "panel.cpp" "wireless.cpp" INCLUDE_DIRS "."
    EMBED_FILES "music.bin"
    REQUIRES esp_driver_gpio esp_driver_i2c esp_driver_spi esp_driver_ledc esp_driver_usb_serial_jtag
             esp_wifi esp_event esp_netif nvs_flash lwip mbedtls esp_psram esp_lcd esp_timer esp_partition esp_lcd_st7796 XPowersLib)

set_source_files_properties(screen.cpp panel.cpp PROPERTIES COMPILE_OPTIONS "-O2")
