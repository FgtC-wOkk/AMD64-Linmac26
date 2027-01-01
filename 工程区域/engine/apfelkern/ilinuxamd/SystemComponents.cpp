// SPDX-License-Identifier: GPL-3.0-or-later
#include "SystemComponents.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QProcess>

#include <limits.h>
#include <unistd.h>

namespace il {
namespace {

// Copies the missing entries of the Data volume's Applications template into /Applications:
// the Safari.app link and its folder. Existing entries are never replaced.
void seedApplications(const QString& root) {
  const QString tmpl = root + QStringLiteral("/System/Library/Templates/Data/Applications");
  const QString apps = root + QStringLiteral("/Applications");
  if (!QFileInfo(tmpl).isDir()) return;
  QDir().mkpath(apps);
  const QFileInfoList entries = QDir(tmpl).entryInfoList(QDir::AllEntries | QDir::Hidden | QDir::System |
                                                             QDir::NoDotAndDotDot);
  for (const QFileInfo& src : entries) {
    const QString dst = apps + QLatin1Char('/') + src.fileName();
    if (QFileInfo::exists(dst) || QFileInfo(dst).isSymLink()) continue;
    if (src.isSymLink()) {
      // Keep the template's relative target: it is relative to the guest's /Applications,
      // not to the template folder inside the host's merged root.
      char buf[PATH_MAX];
      const QByteArray from = QFile::encodeName(src.filePath());
      const ssize_t n = ::readlink(from.constData(), buf, sizeof buf - 1);
      const QString target = n > 0 ? QString::fromLocal8Bit(buf, static_cast<int>(n)) : src.symLinkTarget();
      QFile::link(target, dst);
    } else if (src.isDir()) {
      QDir().mkpath(dst);
    } else {
      QFile::copy(src.absoluteFilePath(), dst);
    }
  }
}

}  // namespace

bool ensureAppComponents(const QString& root, const QString& installerPath, const QString& fwprepPath,
                         QString* note) {
  if (root.isEmpty() || !QFileInfo(root + QStringLiteral("/sbin/launchd")).isFile()) return true;
  const QString safari = root + QStringLiteral("/System/Cryptexes/App/System/Applications/Safari.app/Contents/Info.plist");
  if (!QFileInfo::exists(safari)) {
    if (installerPath.isEmpty() || !QFileInfo(installerPath).isFile() || fwprepPath.isEmpty()) {
      if (note) *note = QStringLiteral("未找到系统包或 fwprep，跳过应用组件补全");
      return true;
    }
    const QString dest = root + QStringLiteral("/System/Volumes/Preboot/Cryptexes/App");
    QDir().mkpath(dest);
    QProcess proc;
    proc.setProgram(fwprepPath);
    proc.setArguments({QStringLiteral("intel"), QStringLiteral("-cryptex"), dest, QStringLiteral("-patch"),
                       QStringLiteral("payloadv2/image_patches/cryptex-app"), installerPath});
    proc.setProcessChannelMode(QProcess::MergedChannels);
    proc.start();
    if (!proc.waitForFinished(300000) || proc.exitStatus() != QProcess::NormalExit || proc.exitCode() != 0) {
      if (note) *note = QStringLiteral("App cryptex 解包失败");
      return false;
    }
  }
  seedApplications(root);
  // Default Dock icons for the newly available apps (Apps and Safari) when missing, the
  // on-demand AppSSO/PlatformSSO agent that Users & Groups needs (older pruned roots
  // dropped it), and the data-volume fixes that older roots lack (loginwindow preferences
  // file, ABC input source, non-SecureToken local user). All helpers preserve existing
  // content and are idempotent.
  if (!fwprepPath.isEmpty() && QFileInfo(fwprepPath).isExecutable()) {
    QProcess fix;
    fix.start(fwprepPath, {QStringLiteral("intel"), QStringLiteral("-fix"), root});
    fix.waitForFinished(20000);
    QProcess dock;
    dock.start(fwprepPath, {QStringLiteral("intel"), QStringLiteral("-dock"), root});
    dock.waitForFinished(20000);
    if (!QFileInfo::exists(root + QStringLiteral("/System/Library/LaunchAgents/com.apple.AppSSOAgent.plist"))) {
      QProcess ld;
      ld.start(fwprepPath, {QStringLiteral("intel"), QStringLiteral("-launchd"), root});
      ld.waitForFinished(60000);
    }
  }
  return true;
}

}  // namespace il
