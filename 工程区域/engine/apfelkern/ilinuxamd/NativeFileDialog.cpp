// SPDX-License-Identifier: GPL-3.0-or-later
#include "NativeFileDialog.h"

#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusObjectPath>
#include <QEventLoop>
#include <QFileDialog>
#include <QGuiApplication>
#include <QRandomGenerator>
#include <QTimer>
#include <QUrl>
#include <QWidget>

namespace il {

QString pickFileNative(QWidget* parent, const QString& title, const QString& filterLabel,
                       const QStringList& patterns, const QString& startDir) {
  auto fallback = [&]() -> QString {
    QString filter;
    if (!filterLabel.isEmpty() && !patterns.isEmpty()) {
      filter = filterLabel + QLatin1String(" (") + patterns.join(QLatin1Char(' ')) + QLatin1String(");;");
    }
    filter += QStringLiteral("All files (*)");
    return QFileDialog::getOpenFileName(parent, title, startDir, filter);
  };

  QDBusConnection bus = QDBusConnection::sessionBus();
  if (!bus.isConnected()) return fallback();
  QDBusConnectionInterface* iface = bus.interface();
  if (!iface || !iface->isServiceRegistered(QStringLiteral("org.freedesktop.portal.Desktop"))) return fallback();

  // The portal names the request object after the caller's unique bus name and our handle_token.
  QString sender = bus.baseService();
  if (sender.startsWith(QLatin1Char(':'))) sender.remove(0, 1);
  sender.replace(QLatin1Char('.'), QLatin1Char('_'));
  const QString token = QStringLiteral("ilinuxamd_%1_%2")
                            .arg(QCoreApplication::applicationPid())
                            .arg(QRandomGenerator::global()->generate());
  const QString expectedPath =
      QStringLiteral("/org/freedesktop/portal/desktop/request/%1/%2").arg(sender, token);

  QStringList uris;
  uint responseCode = 2;
  bool got = false;
  QEventLoop loop;
  QTimer timer;
  timer.setSingleShot(true);
  PortalResponseReceiver receiver;
  receiver.cb = [&](uint response, QVariantMap results) {
    responseCode = response;
    uris = results.value(QStringLiteral("uris")).toStringList();
    got = true;
    loop.quit();
  };

  const QString kService = QStringLiteral("org.freedesktop.portal.Desktop");
  const QString kIface = QStringLiteral("org.freedesktop.portal.Request");
  const char* kSlot = SLOT(handle(uint,QVariantMap));
  bus.connect(kService, expectedPath, kIface, QStringLiteral("Response"), &receiver, kSlot);
  bool subscribedReturned = false;

  QString parentWindow;
  if (QGuiApplication::platformName().startsWith(QLatin1String("xcb")) && parent) {
    parentWindow = QStringLiteral("x11:%1").arg(static_cast<qulonglong>(parent->winId()), 0, 16);
  }
  QVariantMap opts;
  opts.insert(QStringLiteral("handle_token"), token);
  opts.insert(QStringLiteral("multiple"), false);
  opts.insert(QStringLiteral("directory"), false);
  QDBusMessage msg = QDBusMessage::createMethodCall(
      QStringLiteral("org.freedesktop.portal.Desktop"), QStringLiteral("/org/freedesktop/portal/desktop"),
      QStringLiteral("org.freedesktop.portal.FileChooser"), QStringLiteral("OpenFile"));
  msg << parentWindow << title << opts;
  const QDBusMessage reply = bus.call(msg, QDBus::Block, 15000);
  if (reply.type() != QDBusMessage::ReplyMessage || reply.arguments().isEmpty()) {
    bus.disconnect(kService, expectedPath, kIface, QStringLiteral("Response"), &receiver, kSlot);
    return fallback();
  }
  const QString handle = reply.arguments().constFirst().value<QDBusObjectPath>().path();
  if (handle.isEmpty()) {
    bus.disconnect(kService, expectedPath, kIface, QStringLiteral("Response"), &receiver, kSlot);
    return fallback();
  }
  if (handle != expectedPath) {
    bus.connect(kService, handle, kIface, QStringLiteral("Response"), &receiver, kSlot);
    subscribedReturned = true;
  }
  if (!got) {
    QObject::connect(&timer, &QTimer::timeout, &loop, &QEventLoop::quit);
    timer.start(300000);
    loop.exec();
    timer.stop();
  }
  bus.disconnect(kService, expectedPath, kIface, QStringLiteral("Response"), &receiver, kSlot);
  if (subscribedReturned)
    bus.disconnect(kService, handle, kIface, QStringLiteral("Response"), &receiver, kSlot);
  if (!got) return QString();
  if (responseCode == 1 || uris.isEmpty()) return QString();  // cancelled
  if (responseCode != 0) return fallback();
  return QUrl(uris.constFirst()).toLocalFile();
}

}  // namespace il
