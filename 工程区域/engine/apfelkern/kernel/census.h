// SPDX-License-Identifier: GPL-3.0-or-later

// Census of the simulation boundary (C2, Issue #6-a).
//
// Every kMissing log site and every tolerant "success with zeroes" hit is counted once per
// (category, name) in a table shared by all guest processes. The counts are written as one
// JSON line (`ikernel-census: {...}`) when a guest process exits and, for a running system,
// periodically. Kernel logging stays off (g_log_mask = 0) and the counts are still kept;
// `--log missing` only adds the detail lines. No default is flipped here (zero behaviour
// change).
#pragma once
#include <cstdarg>
#include <cstdint>

namespace idroid::census {

// Maps the shared table; call once in main() after shm::init(), before the first fork.
void init();
// Writes the JSON summary line to the kernel log fd.
void dump_json();
// Called from the panel's frame path: dumps the line when 10 s passed and counts changed.
void maybe_periodic();

// Count one missing site by its module (file stem) and format string.
void note_missing(const char* file, int line, const char* fmt);
// Count one tolerant hit by category and concrete name (both copied, truncated).
void note_tolerant_at(const char* file, int line, const char* category, const char* fmt, va_list ap);
void note_tolerant_va(const char* file, int line, const char* category, const char* fmt, ...)
    __attribute__((format(printf, 4, 5)));

}  // namespace idroid::census

// Automatic kMissing counting from existing ILOG(kMissing, fmt, ...) sites (log.h).
#define NOTE_TOLERANT(category, ...) \
  ::idroid::census::note_tolerant_va(__FILE__, __LINE__, category, __VA_ARGS__)
