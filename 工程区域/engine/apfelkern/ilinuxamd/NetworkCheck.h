// SPDX-License-Identifier: GPL-3.0-or-later
// Host network diagnostics: interfaces, DNS resolution and HTTPS reachability. The guest
// uses the host's network stack, so the host's result applies to the guest as well.
#pragma once

#include <QString>

namespace il {

struct NetworkCheckResult {
  QString interfaces;   // e.g. "en0 (192.168.1.24), wlan0 (…)"
  bool dnsOk = false;
  QString dnsDetail;    // "example.com → 93.184.216.34" or the error
  bool httpsOk = false;
  QString httpsDetail; // "https://example.com/ → 200" or the error
  int httpsStatus = 0;
};

NetworkCheckResult runNetworkCheck();
QString formatNetworkReport(const NetworkCheckResult& r);

}  // namespace il
