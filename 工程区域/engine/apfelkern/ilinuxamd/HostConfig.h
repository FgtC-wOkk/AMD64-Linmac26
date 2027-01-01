// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QString>
#include <QStringList>

namespace il {

// Returns "zh" or "en". Follows HostConfig::lang unless overridden.
QString uiLang();
void setUiLang(const QString& code);
bool isChinese();

// Localized literal: ILTR("中文", "English")
inline QString trText(const char* zh, const char* en) {
  return isChinese() ? QString::fromUtf8(zh) : QString::fromUtf8(en);
}

#define ILTR_1(zh) (::il::trText((zh), (zh)))
#define ILTR_2(zh, en) (::il::trText((zh), (en)))
#define ILTR_PICK(_1, _2, NAME, ...) NAME
#define ILTR(...) ILTR_PICK(__VA_ARGS__, ILTR_2, ILTR_1)(__VA_ARGS__)

}  // namespace il

struct HostConfig {
  bool setupDone = false;
  QString root;             // prepared root; empty -> <dataDir>/system/root
  QString firmwareFolder;   // installer folder; empty -> <dataDir>/firmware
  QString panel = QStringLiteral("1440x900");
  int refresh = 120;        // 0 -> ikernel default; guest display rate (30/60/120)
  quint16 port = 0;         // 0 -> Edition::kDefaultPort
  bool clipboard = true;
  bool gpu = true;          // GPU acceleration (gpu-host + Metal compositor / Liquid Glass)
  QString share;            // host folder shown as /Users/darwin/Desktop/Shared (empty: none)
  bool swapAltCmd = false;
  bool naturalScroll = true;
  bool topHandle = true;
  QString theme = QStringLiteral("dark");  // dark | light | system
  QString lang = QStringLiteral("auto");   // auto | zh | en (iLinuxAMD interface)
  QString guestLocale = QStringLiteral("auto");  // auto | zh | en (macOS guest system language)
  int downloadConnections = 6;             // parallel range connections (1..16)
  QStringList logCats;                     // ikernel --log categories

  static HostConfig load();
  void save() const;

  static QString dataDir();
  static QString settingsPath();
  QString effectiveRoot() const;
  QString effectiveFirmwareFolder() const;
  QString installerPath() const;  // <firmwareFolder>/InstallAssistant.pkg
  quint16 effectivePort() const;
  QString resolvedLang() const;
};
