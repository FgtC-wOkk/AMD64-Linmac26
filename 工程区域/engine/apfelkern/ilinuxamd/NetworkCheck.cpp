// SPDX-License-Identifier: GPL-3.0-or-later
#include "NetworkCheck.h"

#include <QHostAddress>
#include <QCoreApplication>
#include <QEventLoop>
#include <QHostInfo>
#include <QNetworkAccessManager>
#include <QNetworkAddressEntry>
#include <QNetworkInterface>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QTimer>

namespace il {

NetworkCheckResult runNetworkCheck() {
  NetworkCheckResult r;

  QStringList ifaces;
  for (const QNetworkInterface& i : QNetworkInterface::allInterfaces()) {
    if (i.flags().testFlag(QNetworkInterface::IsLoopBack)) continue;
    QStringList addrs;
    for (const QNetworkAddressEntry& e : i.addressEntries()) {
      const QHostAddress ip = e.ip();
      if (ip.isNull()) continue;
      const QString text = ip.toString();
      if (!text.contains(QLatin1Char(':'))) addrs << text;  // IPv4 only
    }
    if (!addrs.isEmpty())
      ifaces << QStringLiteral("%1 (%2)").arg(i.humanReadableName(), addrs.join(QStringLiteral(", ")));
  }
  r.interfaces = ifaces.isEmpty()
                     ? QCoreApplication::translate("il", "（未找到处于活动状态的网卡）", "No active interface found")
                     : ifaces.join(QStringLiteral(" · "));

  // DNS: iDroid reports a name-resolution failure separately from a connection failure.
  const QHostInfo info = QHostInfo::fromName(QStringLiteral("example.com"));
  const QList<QHostAddress> addresses = info.addresses();
  if (info.error() == QHostInfo::NoError && !addresses.isEmpty()) {
    r.dnsOk = true;
    QStringList ips;
    for (const QHostAddress& a : addresses) ips << a.toString();
    r.dnsDetail = QStringLiteral("example.com → %1").arg(ips.join(QStringLiteral(", ")));
  } else {
    const QString why = info.error() == QHostInfo::NoError
                            ? QCoreApplication::translate("il", "没有返回地址", "no address returned")
                            : info.errorString();
    r.dnsDetail = QCoreApplication::translate("il", "解析失败：%1", "Lookup failed: %1").arg(why);
  }

  // HTTPS: one HEAD request, no cookies, credentials or files.
  QNetworkAccessManager nam;
  QNetworkRequest req(QUrl(QStringLiteral("https://example.com/")));
  req.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::NoLessSafeRedirectPolicy);
  req.setTransferTimeout(8000);
  QNetworkReply* reply = nam.head(req);
  QEventLoop loop;
  QObject::connect(reply, &QNetworkReply::finished, &loop, &QEventLoop::quit);
  QTimer::singleShot(9000, &loop, &QEventLoop::quit);
  loop.exec();
  if (reply->isFinished()) {
    r.httpsStatus = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    r.httpsOk = reply->error() == QNetworkReply::NoError && r.httpsStatus >= 200 && r.httpsStatus < 300;
    r.httpsDetail = QStringLiteral("https://example.com/ → %1")
                        .arg(r.httpsOk ? QString::number(r.httpsStatus) : reply->errorString());
  } else {
    r.httpsDetail = QCoreApplication::translate("il", "超时", "Timed out");
  }
  reply->deleteLater();
  return r;
}

QString formatNetworkReport(const NetworkCheckResult& r) {
  const QString ok = QCoreApplication::translate("il", "通过", "passed");
  const QString bad = QCoreApplication::translate("il", "失败", "failed");
  QString out;
  out += QCoreApplication::translate("il", "网络接口 · %1", "Interfaces · %1").arg(r.interfaces) + QLatin1Char('\n');
  out += QCoreApplication::translate("il", "DNS · %1", "DNS · %1").arg(r.dnsOk ? ok : bad) +
         QStringLiteral(" — ") + r.dnsDetail + QLatin1Char('\n');
  out += QCoreApplication::translate("il", "HTTPS · %1", "HTTPS · %1").arg(r.httpsOk ? ok : bad) +
         QStringLiteral(" — ") + r.httpsDetail;
  return out;
}

}  // namespace il
