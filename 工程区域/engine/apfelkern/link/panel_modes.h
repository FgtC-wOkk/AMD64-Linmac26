// SPDX-License-Identifier: GPL-3.0-or-later

// The panel sizes offered by the host settings. The guest framebuffer reports the same list
// as its display modes, so the host's resolution menu and macOS's Displays pane agree.
#pragma once
#include <stdint.h>

struct PanelModePreset {
  uint32_t width;
  uint32_t height;
};

static const struct PanelModePreset kPanelModePresets[] = {
    {1280, 800},
    {1440, 900},
    {1600, 1000},
    {1680, 1050},
    {1920, 1080},
    {1920, 1200},
    {2560, 1440},
    {2560, 1600},
};
#define kPanelModePresetCount \
  (sizeof(kPanelModePresets) / sizeof(kPanelModePresets[0]))
