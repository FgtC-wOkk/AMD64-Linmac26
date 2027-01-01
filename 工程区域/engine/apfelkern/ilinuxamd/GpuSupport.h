// SPDX-License-Identifier: GPL-3.0-or-later
// GPU acceleration for the guest: reims-vgpu's guest Metal bundle in the prepared macOS root,
// and the host's gpu-host process (Vulkan through the system's driver) that ikernel talks to
// through --gpu. Without them the guest still runs, on its CPU frame buffer path.

#pragma once
#include <QCoreApplication>
#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QFileInfo>
#include <QString>
#include <QStringList>

#include <sys/xattr.h>
#include <unistd.h>

#include "Edition.h"
#include "EnginePaths.h"

namespace il {

// Where this edition's guest Metal plugin bundle lives: the installed private tree
// (<pkg>/gpu/reims-graphics.bundle), the build tree during development, or the path named by
// ILINUXAMD_GPU_BUNDLE.
inline QString gpuBundleSource() {
  const QByteArray env = qgetenv("ILINUXAMD_GPU_BUNDLE");
  if (!env.isEmpty()) {
    const QString b = QString::fromLocal8Bit(env);
    if (QFileInfo(b + QStringLiteral("/Contents/Info.plist")).isFile()) return b;
  }
  const QString appDir = QCoreApplication::applicationDirPath();
  const QString libexec = ilLibexecDir();
  const QStringList dirs = {
      libexec + QStringLiteral("/../gpu"),
      libexec + QStringLiteral("/gpu"),
      appDir + QStringLiteral("/../lib/") + kPackageName + QStringLiteral("/gpu"),
      QStringLiteral("/usr/lib/") + kPackageName + QStringLiteral("/gpu"),
      appDir + QStringLiteral("/../../../gpu-bundle"),
      appDir + QStringLiteral("/../gpu-bundle"),
  };
  for (const QString& d : dirs) {
    const QString b = QDir(d).filePath(QStringLiteral("reims-graphics.bundle"));
    if (QFileInfo(b + QStringLiteral("/Contents/Info.plist")).isFile()) return QDir(b).absolutePath();
  }
  return QString();
}

inline void setRootlessXattr(const QString& path) {
  static const char kValue[] = "KernelExtensionManagement";
  ::setxattr(path.toLocal8Bit().constData(), "user.com.apple.rootless", kValue, sizeof(kValue) - 1, 0);
}

// Installs the bundle into the prepared macOS root at Library/GPUBundles (the class of the
// frame buffer service names its vendor so CoreDisplay enables IOPresentment and WindowServer's
// Metal compositor; Metal loads the bundle from there). macOS marks system extensions as
// rootless; each file carries the same user.com.apple.rootless xattr the sealed volume has.
// Fast when already installed. True when the root now has the bundle.
inline bool ensureGpuBundle(const QString& root) {
  if (root.isEmpty() || !QFileInfo(root + QStringLiteral("/sbin/launchd")).isFile()) return false;
  const QString dst = root + QStringLiteral("/Library/GPUBundles/reims-graphics.bundle");
  const QString src = gpuBundleSource();
  if (!src.isEmpty()) {
    bool same = QFileInfo(dst + QStringLiteral("/Contents/MacOS/reims-graphics")).isFile();
    if (same) {
      const QString srcPrefix = src + QLatin1Char('/');
      QDirIterator it(src, QDir::Files | QDir::NoDotAndDotDot, QDirIterator::Subdirectories);
      while (it.hasNext() && same) {
        const QString from = it.next();
        const QString to = dst + QLatin1Char('/') + from.mid(srcPrefix.size());
        same = QFileInfo(to).isFile() && QFileInfo(to).size() == QFileInfo(from).size();
      }
    }
    if (!same) {
      QDir(dst).removeRecursively();
      const QString srcPrefix = src + QLatin1Char('/');
      QDirIterator it(src, QDir::Files | QDir::NoDotAndDotDot, QDirIterator::Subdirectories);
      while (it.hasNext()) {
        const QString from = it.next();
        const QString rel = from.mid(srcPrefix.size());
        const QString to = dst + QLatin1Char('/') + rel;
        QDir().mkpath(QFileInfo(to).absolutePath());
        if (!QFile::copy(from, to)) return false;
        QFile::setPermissions(to, QFile::permissions(from));
      }
    }
  }
  if (!QFileInfo(dst + QStringLiteral("/Contents/MacOS/reims-graphics")).isFile()) return false;
  // Every entry carries the rootless xattr, the bundle's folders as well as its files: macOS
  // checks it on the bundle directory itself, and without it Metal refuses the plugin.
  if (::getxattr(dst.toLocal8Bit().constData(), "user.com.apple.rootless", nullptr, 0) < 0)
    setRootlessXattr(dst);
  QDirIterator it(dst, QDir::AllEntries | QDir::NoDotAndDotDot, QDirIterator::Subdirectories);
  while (it.hasNext()) {
    const QString f = it.next();
    if (::getxattr(f.toLocal8Bit().constData(), "user.com.apple.rootless", nullptr, 0) < 0)
      setRootlessXattr(f);
  }
  return true;
}

}  // namespace il
