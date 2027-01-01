// SPDX-License-Identifier: GPL-3.0-or-later

// A stable copy of the display pipe's latest frame. The GPU compositor gets a surface back
// as soon as its transaction completes and draws the next frame into it, so the panel link
// must never read the surface directly: the submitter stages each presented frame into one
// of two buffers here and publishes it under the scan mutex, while the panel link reads the
// published buffer for as long as it holds that mutex.
#pragma once
#include <atomic>
#include <cstdint>
#include <cstring>
#include <vector>

class ScanoutCapture {
 public:
  struct Frame {
    const uint8_t* pixels = nullptr;
    uint32_t width = 0, height = 0;
    uint64_t bytes_per_row = 0;
    bool rgba16f = false;
  };

  // Copies a frame into the buffer that is not published. Only the display pipe's single
  // submitter calls this, and it is safe while the panel link is reading the other buffer.
  void stage(const Frame& frame) {
    if (!frame.pixels || !frame.width || !frame.height || !frame.bytes_per_row) return;
    const size_t bytes = static_cast<size_t>(frame.height) * frame.bytes_per_row;
    Slot& dst = slots_[active_.load(std::memory_order_relaxed) ^ 1];
    if (dst.bytes.size() < bytes) dst.bytes.resize(bytes);
    std::memcpy(dst.bytes.data(), frame.pixels, bytes);
    dst.width = frame.width;
    dst.height = frame.height;
    dst.bytes_per_row = frame.bytes_per_row;
    dst.rgba16f = frame.rgba16f;
  }

  // Makes the staged buffer current. Called with the scan mutex held.
  void publish() {
    active_.store(active_.load(std::memory_order_relaxed) ^ 1, std::memory_order_release);
  }

  // The published frame; its pixels stay valid while the scan mutex is held.
  bool frame(Frame* out) const {
    const Slot& s = slots_[active_.load(std::memory_order_acquire)];
    if (!s.width) return false;
    *out = {s.bytes.data(), s.width, s.height, s.bytes_per_row, s.rgba16f};
    return true;
  }

 private:
  struct Slot {
    std::vector<uint8_t> bytes;
    uint32_t width = 0, height = 0;
    uint64_t bytes_per_row = 0;
    bool rgba16f = false;
  };
  Slot slots_[2];
  std::atomic<int> active_{0};
};
