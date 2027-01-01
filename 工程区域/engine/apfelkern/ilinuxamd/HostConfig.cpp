// SPDX-License-Identifier: GPL-3.0-or-later
#include "HostConfig.h"

#include <QCoreApplication>
#include <QDir>
#include <QLocale>
#include <QFileInfo>
#include <QSettings>
#include <QStandardPaths>

#include "Edition.h"

namespace il {

static QString g_lang = QStringLiteral("zh");

QString uiLang() { return g_lang; }
void setUiLang(const QString& code) { g_lang = (code == QStringLiteral("en")) ? QStringLiteral("en") : QStringLiteral("zh"); }
bool isChinese() { return g_lang != QLatin1String("en"); }

}  // namespace il

HostConfig HostConfig::load() {
  HostConfig c;
  QSettings s(settingsPath(), QSettings::IniFormat);
  c.setupDone = s.value(QStringLiteral("setup/done"), false).toBool();
  c.root = s.value(QStringLiteral("system/root")).toString();
  c.firmwareFolder = s.value(QStringLiteral("system/firmwareFolder")).toString();
  c.panel = s.value(QStringLiteral("display/panel"), c.panel).toString();
  c.refresh = s.value(QStringLiteral("display/refresh"), c.refresh).toInt();
  c.port = static_cast<quint16>(s.value(QStringLiteral("display/port"), 0).toUInt());
  c.clipboard = s.value(QStringLiteral("input/clipboard"), true).toBool();
  c.gpu = s.value(QStringLiteral("display/gpuAcceleration"), true).toBool();
  c.share = s.value(QStringLiteral("files/share")).toString();
  c.swapAltCmd = s.value(QStringLiteral("input/swapAltCmd"), false).toBool();
  c.naturalScroll = s.value(QStringLiteral("input/naturalScroll"), true).toBool();
  c.topHandle = s.value(QStringLiteral("display/topHandle"), true).toBool();
  c.theme = s.value(QStringLiteral("ui/theme"), QStringLiteral("dark")).toString();
  c.lang = s.value(QStringLiteral("ui/lang"), QStringLiteral("auto")).toString();
  c.guestLocale = s.value(QStringLiteral("system/guestLocale"), QStringLiteral("auto")).toString();
  if (c.guestLocale != QStringLiteral("auto") && c.guestLocale != QStringLiteral("zh") && c.guestLocale != QStringLiteral("en"))
    c.guestLocale = QStringLiteral("auto");
  c.downloadConnections = s.value(QStringLiteral("firmware/connections"), 6).toInt();
  if (c.downloadConnections < 1 || c.downloadConnections > 16) c.downloadConnections = 6;
  c.logCats = s.value(QStringLiteral("advanced/logCats")).toStringList();
  il::setUiLang(c.resolvedLang());
  return c;
}

void HostConfig::save() const {
  QSettings s(settingsPath(), QSettings::IniFormat);
  s.beginGroup(QStringLiteral("setup"));
  s.setValue(QStringLiteral("done"), setupDone);
  s.endGroup();
  s.beginGroup(QStringLiteral("system"));
  s.setValue(QStringLiteral("root"), root);
  s.setValue(QStringLiteral("firmwareFolder"), firmwareFolder);
  s.setValue(QStringLiteral("guestLocale"), guestLocale);
  s.endGroup();
  s.beginGroup(QStringLiteral("display"));
  s.setValue(QStringLiteral("panel"), panel);
  s.setValue(QStringLiteral("refresh"), refresh);
  s.setValue(QStringLiteral("port"), port);
  s.setValue(QStringLiteral("topHandle"), topHandle);
  s.setValue(QStringLiteral("gpuAcceleration"), gpu);
  s.endGroup();
  s.beginGroup(QStringLiteral("input"));
  s.setValue(QStringLiteral("clipboard"), clipboard);
  s.setValue(QStringLiteral("swapAltCmd"), swapAltCmd);
  s.setValue(QStringLiteral("naturalScroll"), naturalScroll);
  s.endGroup();
  s.beginGroup(QStringLiteral("files"));
  s.setValue(QStringLiteral("share"), share);
  s.endGroup();
  s.beginGroup(QStringLiteral("ui"));
  s.setValue(QStringLiteral("theme"), theme);
  s.setValue(QStringLiteral("lang"), lang);
  s.endGroup();
  s.beginGroup(QStringLiteral("firmware"));
  s.setValue(QStringLiteral("connections"), downloadConnections);
  s.endGroup();
  s.beginGroup(QStringLiteral("advanced"));
  s.setValue(QStringLiteral("logCats"), logCats);
  s.endGroup();
  s.sync();
  il::setUiLang(resolvedLang());
}

QString HostConfig::dataDir() {
  return QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + QLatin1Char('/') + il::kDataFolder;
}

QString HostConfig::settingsPath() {
  return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QLatin1Char('/') +
         il::kConfigDir + QLatin1Char('/') + il::kConfigFile;
}

QString HostConfig::effectiveRoot() const {
  return root.isEmpty() ? dataDir() + QStringLiteral("/system/root") : root;
}

QString HostConfig::effectiveFirmwareFolder() const {
  return firmwareFolder.isEmpty() ? dataDir() + QStringLiteral("/firmware") : firmwareFolder;
}

QString HostConfig::installerPath() const {
  return effectiveFirmwareFolder() + QStringLiteral("/InstallAssistant.pkg");
}

quint16 HostConfig::effectivePort() const { return port == 0 ? il::kDefaultPort : port; }

QString HostConfig::resolvedLang() const {
  if (lang == QLatin1String("zh") || lang == QLatin1String("en")) return lang;
  const QString sys = QLocale::system().name();
  return sys.startsWith(QLatin1String("zh")) ? QStringLiteral("zh") : QStringLiteral("en");
}
