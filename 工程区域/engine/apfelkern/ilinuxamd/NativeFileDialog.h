// SPDX-License-Identifier: GPL-3.0-or-later
// Picks a local file through the desktop's system file chooser (xdg-desktop-portal
// FileChooser over D-Bus, i.e. GNOME Files / the desktop's own picker). Falls back to
// Qt's file dialog only when no portal is available.
#pragma once

#include <QObject>
#include <QVariantMap>
#include <QString>
#include <QStringList>
#include <functional>

class QWidget;

class PortalResponseReceiver : public QObject {
  Q_OBJECT
 public:
  std::function<void(uint, QVariantMap)> cb;
 public slots:
  void handle(uint response, QVariantMap results) {
    if (cb) cb(response, results);
  }
};

namespace il {

// Returns the chosen local file path, or an empty string when cancelled.
QString pickFileNative(QWidget* parent, const QString& title, const QString& filterLabel = QString(),
                       const QStringList& patterns = {}, const QString& startDir = QString());

}  // namespace il
