// SPDX-License-Identifier: GPL-3.0-or-later
// Facts about the macOS 26 system installer package (InstallAssistant.pkg) that the
// first-run guide downloads or imports.
#pragma once

#include <QString>

namespace il {

inline constexpr const char* kMacOSVersion = "26.7.3";
inline constexpr const char* kMacOSBuild = "25G342";
inline constexpr const char* kMacOSVersionText = "26.7.3（25G342）";
inline constexpr const char* kMacOSDevice = "MacBook Air（x86_64 桌面版）";
inline constexpr const char* kInstallerFileName = "InstallAssistant.pkg";
inline constexpr qint64 kInstallerSize = 18388869343LL;
inline constexpr const char* kInstallerSha256 =
    "3d9551b7a18c1fa2f86e7002a132ec3db34d7915fa842cb1e890480b51be4ef3";
inline const QString kInstallerUrl = QStringLiteral(
    "https://swcdn.apple.com/content/downloads/02/21/142-54128-A_OWMUBNYT6S/"
    "xlorkwl2msc8dgn34ayr8dk2jm8xka68z3/InstallAssistant.pkg");

}  // namespace il
