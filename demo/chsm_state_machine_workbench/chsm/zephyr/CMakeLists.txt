cmake_minimum_required(VERSION 3.20.0)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(TrafficLightController_zephyr_smf)

target_sources(app PRIVATE
    src/main.c
    src/TrafficLightController_smf.c
    src/TrafficLightController_hooks.c
)
