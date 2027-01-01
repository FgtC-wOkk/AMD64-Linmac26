// SPDX-License-Identifier: GPL-3.0-or-later

// The display modes of the emulated framebuffer. The panel named on the command line is the
// default mode (added to the presets when it is not one of them); the mode IDs are stable
// for the life of the boot and are what macOS passes to setDisplayMode.
#pragma once
#include <cstdint>

#include "panel_modes.h"

class DisplayModes {
 public:
  struct Mode {
    int32_t id;
    uint32_t width;
    uint32_t height;
  };
  static constexpr uint32_t kMax = 16;

  // Builds the list from the shared presets and the requested panel size, and selects that
  // size as the default mode.
  void init(uint32_t width, uint32_t height) {
    count_ = 0;
    auto add = [&](uint32_t w, uint32_t h) {
      if (!w || !h || w > 8192 || h > 8192 || count_ >= kMax) return;
      for (uint32_t i = 0; i < count_; ++i)
        if (modes_[i].width == w && modes_[i].height == h) return;
      modes_[count_++] = {static_cast<int32_t>(count_ + 1), w, h};
    };
    for (uint32_t i = 0; i < kPanelModePresetCount; ++i)
      add(kPanelModePresets[i].width, kPanelModePresets[i].height);
    add(width, height);
    if (!count_) {
      // No usable panel size: one conservative fallback so the display still exists.
      modes_[count_++] = {1, 1280, 900};
      count_ = 1;
    }
    default_index_ = 0;
    for (uint32_t i = 0; i < count_; ++i)
      if (modes_[i].width == width && modes_[i].height == height) {
        default_index_ = i;
        break;
      }
    current_ = default_index_;
  }

  uint32_t count() const { return count_; }
  int32_t idAt(uint32_t index) const { return index < count_ ? modes_[index].id : 0; }
  bool find(int32_t id, uint32_t* index) const {
    for (uint32_t i = 0; i < count_; ++i)
      if (modes_[i].id == id) {
        if (index) *index = i;
        return true;
      }
    return false;
  }

  int32_t currentId() const { return modes_[current_].id; }
  uint32_t currentWidth() const { return modes_[current_].width; }
  uint32_t currentHeight() const { return modes_[current_].height; }
  int32_t defaultId() const { return modes_[default_index_].id; }

  // A display mode ID of 0 is macOS's "the current mode" (kIODisplayModeIDCurrent).
  bool setCurrent(int32_t id) {
    if (id == 0) return true;
    uint32_t index = 0;
    if (!find(id, &index)) return false;
    current_ = index;
    return true;
  }

  bool setStartup(int32_t id) {
    if (id == 0) return true;
    uint32_t index = 0;
    if (!find(id, &index)) return false;
    startup_id_ = id;
    return true;
  }

  uint32_t maxWidth() const {
    uint32_t w = 0;
    for (uint32_t i = 0; i < count_; ++i) w = modes_[i].width > w ? modes_[i].width : w;
    return w;
  }
  uint32_t maxHeight() const {
    uint32_t h = 0;
    for (uint32_t i = 0; i < count_; ++i) h = modes_[i].height > h ? modes_[i].height : h;
    return h;
  }

  bool mode(int32_t id, uint32_t* width, uint32_t* height) const {
    uint32_t index = 0;
    if (!find(id, &index)) return false;
    *width = modes_[index].width;
    *height = modes_[index].height;
    return true;
  }

  // IODisplayModeInformation flags: valid and safe for every mode, default for the panel
  // size chosen by the host.
  uint32_t infoFlags(int32_t id) const {
    return (id == defaultId() ? 0x4u : 0u) | 0x3u;
  }

 private:
  Mode modes_[kMax]{};
  uint32_t count_ = 0;
  uint32_t default_index_ = 0;
  uint32_t current_ = 0;
  int32_t startup_id_ = 0;
};
