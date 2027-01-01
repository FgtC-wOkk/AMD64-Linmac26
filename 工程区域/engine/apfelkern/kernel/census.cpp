// SPDX-License-Identifier: GPL-3.0-or-later

#include "census.h"

#include <pthread.h>
#include <time.h>
#include <unistd.h>

#include <cstdio>
#include <cstring>

#include "log.h"
#include "shm.h"

namespace idroid::census {
namespace {

constexpr int kMaxEntries = 256;
constexpr uint8_t kMissingKind = 1;
constexpr uint8_t kTolerantKind = 2;

struct Entry {
  uint8_t used;
  uint8_t kind;
  uint16_t pad;
  uint64_t count;
  char category[32];
  char name[112];
  char position[48];
};

struct Table {
  shm::Lock lock;
  Entry entries[kMaxEntries];
  uint64_t last_dump_ns;
  uint64_t dumped_total;
};

Table* g_table = nullptr;

uint64_t now_ns() {
  struct timespec ts = {};
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return static_cast<uint64_t>(ts.tv_sec) * 1000000000ull + static_cast<uint64_t>(ts.tv_nsec);
}

void copy_trunc(char* dst, size_t n, const char* src) {
  if (n == 0) return;
  if (!src) src = "";
  size_t i = 0;
  for (; i + 1 < n && src[i]; ++i) dst[i] = src[i];
  dst[i] = 0;
}

// "kernel/bsd_fs.cpp" -> "bsd_fs" (category of a kMissing site).
void module_of(const char* file, char* out, size_t n) {
  const char* base = strrchr(file, '/');
  base = base ? base + 1 : file;
  copy_trunc(out, n, base);
  char* dot = strrchr(out, '.');
  if (dot) *dot = 0;
}

void position_of(const char* file, int line, char* out, size_t n) {
  const char* base = strrchr(file, '/');
  base = base ? base + 1 : file;
  snprintf(out, n, "%s:%d", base, line);
}

void note(uint8_t kind, const char* file, int line, const char* category, const char* name) {
  if (!g_table) return;
  char cat[32];
  char pos[48];
  copy_trunc(cat, sizeof cat, category);
  position_of(file, line, pos, sizeof pos);
  shm::Hold hold(g_table->lock);
  for (int i = 0; i < kMaxEntries; ++i) {
    Entry& e = g_table->entries[i];
    if (!e.used) {
      e.used = 1;
      e.kind = kind;
      e.count = 1;
      copy_trunc(e.category, sizeof e.category, cat);
      copy_trunc(e.name, sizeof e.name, name ? name : "");
      copy_trunc(e.position, sizeof e.position, pos);
      return;
    }
    if (e.kind == kind && !strcmp(e.category, cat) && !strcmp(e.name, name ? name : "")) {
      e.count++;
      return;
    }
  }
}

void put_escaped(char* out, size_t cap, size_t* at, const char* s) {
  auto putc = [&](char c) {
    if (*at + 1 < cap) out[(*at)++] = c;
  };
  putc('"');
  for (const unsigned char* p = reinterpret_cast<const unsigned char*>(s ? s : ""); *p; ++p) {
    switch (*p) {
      case '"': putc('\\'); putc('"'); break;
      case '\\': putc('\\'); putc('\\'); break;
      case '\n': putc('\\'); putc('n'); break;
      case '\r': putc('\\'); putc('r'); break;
      case '\t': putc('\\'); putc('t'); break;
      default:
        if (*p < 0x20) {
          char tmp[8];
          snprintf(tmp, sizeof tmp, "\\u%04x", *p);
          for (const char* q = tmp; *q; ++q) putc(*q);
        } else {
          putc(static_cast<char>(*p));
        }
    }
  }
  putc('"');
}

void append(char* out, size_t cap, size_t* at, const char* s) {
  while (*s && *at + 1 < cap) out[(*at)++] = *s++;
}

void append_json_entry(char* out, size_t cap, size_t* at, const Entry& e) {
  char num[32];
  append(out, cap, at, "{\"category\":");
  put_escaped(out, cap, at, e.category);
  append(out, cap, at, ",\"name\":");
  put_escaped(out, cap, at, e.name);
  append(out, cap, at, ",\"position\":");
  put_escaped(out, cap, at, e.position);
  snprintf(num, sizeof num, ",\"count\":%llu}", static_cast<unsigned long long>(e.count));
  append(out, cap, at, num);
}

}  // namespace

void init() {
  if (g_table) return;
  g_table = shm::make<Table>();
  g_table->last_dump_ns = now_ns();
  pthread_t t;
  pthread_attr_t attr;
  pthread_attr_init(&attr);
  pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
  if (pthread_create(&t, &attr, [](void*) -> void* {
        for (;;) {
          struct timespec ts = {10, 0};
          nanosleep(&ts, nullptr);
          maybe_periodic();
        }
      }, nullptr) != 0) {
    // No timer thread: counts are still dumped when a guest process exits.
  }
  pthread_attr_destroy(&attr);
}

void note_missing(const char* file, int line, const char* fmt) {
  char mod[32];
  module_of(file, mod, sizeof mod);
  note(kMissingKind, file, line, mod, fmt);
}

void note_tolerant_at(const char* file, int line, const char* category, const char* fmt, va_list ap) {
  char name[112];
  vsnprintf(name, sizeof name, fmt ? fmt : "", ap);
  note(kTolerantKind, file, line, category, name);
}

void note_tolerant_va(const char* file, int line, const char* category, const char* fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  note_tolerant_at(file, line, category, fmt, ap);
  va_end(ap);
}

void dump_json() {
  if (!g_table) return;
  static char out[65536];
  size_t at = 0;
  // Snapshot the indices under the lock, then format outside it.
  uint16_t missing[kMaxEntries], tolerant[kMaxEntries];
  Entry copy[128];
  int nm = 0, nt = 0;
  {
    shm::Hold hold(g_table->lock);
    for (int i = 0; i < kMaxEntries; ++i) {
      const Entry& e = g_table->entries[i];
      if (!e.used) continue;
      if (e.kind == kMissingKind) { if (nm < 64) missing[nm++] = static_cast<uint16_t>(i); }
      else if (e.kind == kTolerantKind) { if (nt < 64) tolerant[nt++] = static_cast<uint16_t>(i); }
    }
    int n = 0;
    for (int i = 0; i < nm && n < 128; ++i) copy[n++] = g_table->entries[missing[i]];
    for (int i = 0; i < nt && n < 128; ++i) copy[n++] = g_table->entries[tolerant[i]];
    g_table->last_dump_ns = now_ns();
    g_table->dumped_total = 0;
    for (int i = 0; i < n; ++i) g_table->dumped_total += copy[i].count;
    // replace lists with the snapshot copies
    nm = 0; nt = 0;
    for (int i = 0; i < n; ++i) {
      if (copy[i].kind == kMissingKind) missing[nm++] = static_cast<uint16_t>(i);
      else tolerant[nt++] = static_cast<uint16_t>(i);
    }
  }
  // Sort by count descending (small n; selection sort).
  auto sort_desc = [&](uint16_t* idx, int n) {
    for (int i = 0; i < n; ++i) {
      int best = i;
      for (int j = i + 1; j < n; ++j)
        if (copy[idx[j]].count > copy[idx[best]].count) best = j;
      if (best != i) { uint16_t t = idx[i]; idx[i] = idx[best]; idx[best] = t; }
    }
  };
  sort_desc(missing, nm);
  sort_desc(tolerant, nt);
  append(out, sizeof out, &at, "ikernel-census: {\"version\":1,\"missing\":[");
  for (int i = 0; i < nm; ++i) {
    if (i) append(out, sizeof out, &at, ",");
    append_json_entry(out, sizeof out, &at, copy[missing[i]]);
  }
  append(out, sizeof out, &at, "],\"tolerant\":[");
  for (int i = 0; i < nt; ++i) {
    if (i) append(out, sizeof out, &at, ",");
    append_json_entry(out, sizeof out, &at, copy[tolerant[i]]);
  }
  append(out, sizeof out, &at, "]}\n");
  if (at < sizeof out) {
    ssize_t ignored = write(kLogFd, out, at);
    (void)ignored;
  }
}

void maybe_periodic() {
  if (!g_table) return;
  bool needed = false;
  {
    shm::Hold hold(g_table->lock);
    uint64_t total = 0;
    for (int i = 0; i < kMaxEntries; ++i)
      if (g_table->entries[i].used) total += g_table->entries[i].count;
    needed = total > 0 && total != g_table->dumped_total;
  }
  if (needed) dump_json();
}

}  // namespace idroid::census
