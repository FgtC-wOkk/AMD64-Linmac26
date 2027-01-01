// SPDX-License-Identifier: GPL-3.0-or-later
// iLinuxAMD identity: ONE application package (ilinuxamd / iLinuxAMD).
// The macOS system package (InstallAssistant.pkg) is a separate file, imported in the app.

#pragma once
#include <QString>

namespace il {

#ifndef ILINUXAMD_VERSION
#define ILINUXAMD_VERSION "00.12"
#endif

inline const QString kProductName = QStringLiteral("iLinuxAMD");
inline const QString kPackageName = QStringLiteral("ilinuxamd");
inline const QString kDesktopId = QStringLiteral("org.ilinuxamd.App");
inline const QString kIconName = QStringLiteral("ilinuxamd");
inline const QString kConfigDir = QStringLiteral("ilinuxamd");
// "standard.conf" is the historical file name; kept so an existing installation keeps its settings.
inline const QString kConfigFile = QStringLiteral("standard.conf");
inline const QString kDataFolder = QStringLiteral("ilinuxamd");
inline const QString kVersion = QStringLiteral(ILINUXAMD_VERSION);
constexpr quint16 kDefaultPort = 27042;

}  // namespace il
