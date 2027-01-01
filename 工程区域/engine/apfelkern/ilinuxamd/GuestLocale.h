// SPDX-License-Identifier: GPL-3.0-or-later
// Guest system language: writes AppleLanguages / AppleLocale into the macOS preferences of
// a prepared root. Both the system-wide domain and the guest user's own domain are written,
// because the user domain is the one macOS reads for the interface language.
#pragma once

#include <QString>

namespace il {

// code: "auto" (follow the host language), "zh" (简体中文) or "en" (English).
// Returns false and fills error when the root cannot be written.
bool applyGuestLocale(const QString& root, const QString& code, QString* error = nullptr);

// Reads the language currently stored in the root ("zh", "en" or "" when unknown).
QString guestLocaleInRoot(const QString& root);

}  // namespace il
