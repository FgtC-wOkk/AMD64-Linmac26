// SPDX-License-Identifier: GPL-3.0-or-later

// The host's display, on Linux: none. The panel's pictures are read by amd64-linmac26 from the
// surfaces' pages through the kernel's panel link; the GPU host runs headless, the library's
// device has no window, and a present is answered from the GPU's picture of the surface
// (kernel/gpu.cpp, kPresent). The class keeps the interface gpu-host.cpp expects so the
// Android window path drops out without touching the rest of the host.
#pragma once
#include <chrono>
#include <cstdint>
#include <cstring>
#include <string>

#include "gpu_link.h"

// Display colour state staged in the renderer for a presented frame (swap_images.hpp).
struct DisplayColorState {
  bool applied = false;
  float matrix[9] = {1, 0, 0, 0, 1, 0, 0, 0, 1};

  bool same_as(const DisplayColorState& o) const {
    return applied == o.applied && memcmp(matrix, o.matrix, sizeof matrix) == 0;
  }
};

class DisplayOut {
 public:
  using ReleaseFn = void (*)(void* ctx, uint64_t name, uint64_t value);
  using AdmitFn = bool (*)(void* ctx, uint64_t name);
  using ShowingFn = void (*)(void* ctx, bool showing, bool defers_color);
  using Shown = idroid::gpulink::Shown;

  explicit DisplayOut(void (*)(const char* fmt, ...)) {}

  // No window: a present is not shown by the host.
  bool start(uint32_t, uint32_t, const std::string&) { return false; }
  void* window() const { return nullptr; }
  uint32_t width() const { return 0; }
  uint32_t height() const { return 0; }
  int64_t display_period_ns() const { return 0; }
  bool showing() const { return false; }
  bool wait_until_showing(std::chrono::milliseconds, bool* still_hidden = nullptr) {
    if (still_hidden) *still_hidden = true;
    return false;
  }
  void set_release_callback(ReleaseFn, void*, AdmitFn = nullptr) {}
  bool defers_color() const { return false; }
  void set_showing_callback(ShowingFn, void*) {}
  bool defer_release(uint64_t, uint64_t, uint64_t) { return false; }
  void begin_unname(uint64_t) {}
  void end_unname(uint64_t) {}
  void note_presented(uint32_t, uint64_t = 0, const DisplayColorState& = {}) {}
  void forget_presented(uint32_t) {}
  void note_drawn(uint32_t) {}
  int take_shown(Shown*, int, uint64_t, unsigned) { return 0; }
  void hide() {}
};
