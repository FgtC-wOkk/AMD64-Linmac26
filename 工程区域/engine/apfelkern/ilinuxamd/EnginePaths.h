// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QCoreApplication>
#include <QDir>
#include <QFileInfo>
#include <QString>
#include <QStringList>

#include "Edition.h"

// Locates the private helper binaries of one edition. Order:
//   1. ILINUXAMD_LIBEXEC environment variable (tests / dev runs)
//   2. <appDir>/../lib/<pkg>/libexec/<name>   (installed layout)
//   3. /usr/lib/<pkg>/libexec/<name>         (standard package layout)
//   4. <appDir>/libexec/<name>              (portable bundle layout)
// Also checks dev build locations as a fallback.
inline QString ilLibexecDir() {
  const QByteArray env = qgetenv("ILINUXAMD_LIBEXEC");
  if (!env.isEmpty() && QDir(QString::fromLocal8Bit(env)).exists()) return QString::fromLocal8Bit(env);
  const QString appDir = QCoreApplication::applicationDirPath();
  for (const QString& d : {appDir + QStringLiteral("/../lib/") + il::kPackageName + QStringLiteral("/libexec"),
                           QStringLiteral("/usr/lib/") + il::kPackageName + QStringLiteral("/libexec"),
                           appDir + QStringLiteral("/libexec"),
                           appDir}) {
    if (QDir(d).exists()) {
      // Prefer a directory that actually has helpers; appDir fallback is allowed for dev binaries.
      return QDir(d).absolutePath();
    }
  }
  return appDir;
}

inline QString ilHelper(const QString& name, const QStringList& devFallbacks = {}) {
  const QByteArray env = qgetenv("ILINUXAMD_LIBEXEC");
  QStringList dirs;
  if (!env.isEmpty()) dirs << QString::fromLocal8Bit(env);
  const QString appDir = QCoreApplication::applicationDirPath();
  dirs << appDir + QStringLiteral("/../lib/") + il::kPackageName + QStringLiteral("/libexec")
       << QStringLiteral("/usr/lib/") + il::kPackageName + QStringLiteral("/libexec")
       << appDir + QStringLiteral("/libexec")
       << appDir
       << devFallbacks;
  for (const QString& d : dirs) {
    const QString p = QDir(d).filePath(name);
    if (QFileInfo(p).isExecutable()) return QDir(d).absoluteFilePath(name);
  }
  return QString();
}
