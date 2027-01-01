// SPDX-License-Identifier: GPL-3.0-or-later
// iLinuxAMD entry point. Starts an ordinary desktop window on Linux (GNOME 51).
// Single application entry point: ilinuxamd (iLinuxAMD).

#include <QApplication>
#include <QCommandLineParser>
#include <QCoreApplication>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSocketNotifier>
#include <QTimer>

#include <signal.h>
#include <unistd.h>

#include "Edition.h"
#include "HostConfig.h"
#include "HostWindow.h"
#include "NetworkCheck.h"

int main(int argc, char** argv) {
  QApplication app(argc, argv);
  QApplication::setOrganizationName(QStringLiteral("iLinuxAMD"));
  QApplication::setApplicationName(il::kProductName);
  QApplication::setApplicationVersion(il::kVersion);
  QApplication::setDesktopFileName(il::kDesktopId);

  QCommandLineParser parser;
  parser.setApplicationDescription(QStringLiteral("iLinuxAMD: iDroid-style launcher and host settings for macOS 26 on Linux."));
  parser.addHelpOption();
  parser.addOptions({
      {QStringLiteral("libexec"), QStringLiteral("Folder of ikernel, fwprep, apfelkern-session, ikernel-stub."), QStringLiteral("dir")},
      {QStringLiteral("kernel"), QStringLiteral("Override kernel binary (e.g. ikernel-stub for testing)."), QStringLiteral("path")},
      {QStringLiteral("root"), QStringLiteral("Override guest root directory for this run."), QStringLiteral("dir")},
      {QStringLiteral("panel"), QStringLiteral("Guest screen size WxH for this run."), QStringLiteral("size")},
      {QStringLiteral("port"), QStringLiteral("Panel TCP port for this run."), QStringLiteral("port")},
      {QStringLiteral("stub-demo"), QStringLiteral("Run with ikernel-stub even without an installed system (test/demo).")},
      {QStringLiteral("no-start"), QStringLiteral("Do not start the kernel automatically.")},
      {QStringLiteral("open-settings"), QStringLiteral("Open the settings dialog after startup.")},
      {QStringLiteral("settings-page"), QStringLiteral("Test: settings page to open (device, display, controls, apps, storage, hardware, support, about)."), QStringLiteral("page")},
      {QStringLiteral("guide-step"), QStringLiteral("Open a specific setup guide step (0-5) for testing."), QStringLiteral("n")},
      {QStringLiteral("grab"), QStringLiteral("Test: save a screenshot of the window to this file and quit."), QStringLiteral("file")},
      {QStringLiteral("grab-delay"), QStringLiteral("Test: delay after first frame before saving --grab, ms."), QStringLiteral("ms")},
      {QStringLiteral("shot"), QStringLiteral("Test: save screenshot to file after N seconds (repeatable: file@sec)."), QStringLiteral("spec")},
      {QStringLiteral("quit-after"), QStringLiteral("Test: cleanly close window after N seconds."), QStringLiteral("sec")},
      {QStringLiteral("edition-info"), QStringLiteral("Print edition isolation parameters as JSON and exit.")},
      {QStringLiteral("network-check"), QStringLiteral("Print a network diagnostic report (interfaces, DNS, HTTPS) and exit.")},
  });
  parser.process(app);

  if (parser.isSet(QStringLiteral("libexec"))) qputenv("ILINUXAMD_LIBEXEC", parser.value(QStringLiteral("libexec")).toLocal8Bit());

  HostConfig config = HostConfig::load();

  if (parser.isSet(QStringLiteral("edition-info"))) {
    QJsonObject o;
    o.insert(QStringLiteral("productName"), il::kProductName);
    o.insert(QStringLiteral("packageName"), il::kPackageName);
    o.insert(QStringLiteral("fullEdition"), false);
    o.insert(QStringLiteral("desktopId"), il::kDesktopId);
    o.insert(QStringLiteral("iconName"), il::kIconName);
    o.insert(QStringLiteral("defaultPort"), static_cast<int>(il::kDefaultPort));
    o.insert(QStringLiteral("configPath"), HostConfig::settingsPath());
    o.insert(QStringLiteral("dataDir"), HostConfig::dataDir());
    o.insert(QStringLiteral("version"), il::kVersion);
    fprintf(stdout, "%s\n", QJsonDocument(o).toJson(QJsonDocument::Compact).constData());
    return 0;
  }

  if (parser.isSet(QStringLiteral("root"))) config.root = parser.value(QStringLiteral("root"));
  if (parser.isSet(QStringLiteral("panel"))) config.panel = parser.value(QStringLiteral("panel"));
  if (parser.isSet(QStringLiteral("port"))) config.port = static_cast<quint16>(parser.value(QStringLiteral("port")).toUInt());

  if (parser.isSet(QStringLiteral("network-check"))) {
    const il::NetworkCheckResult res = il::runNetworkCheck();
    printf("%s\n", il::formatNetworkReport(res).toUtf8().constData());
    return 0;
  }

  HostLaunchOptions opts;
  if (parser.isSet(QStringLiteral("kernel"))) opts.kernelOverride = parser.value(QStringLiteral("kernel"));
  if (parser.isSet(QStringLiteral("stub-demo"))) {
    // Find ikernel-stub beside the helpers
    const QString appDir = QCoreApplication::applicationDirPath();
    for (const QString& cand : {appDir + QStringLiteral("/libexec/ikernel-stub"), appDir + QStringLiteral("/../bin/ikernel-stub"),
                                il::kPackageName == QStringLiteral("ilinuxamd-full")
                                    ? QStringLiteral("/usr/lib/ilinuxamd-full/libexec/ikernel-stub")
                                    : QStringLiteral("/usr/lib/ilinuxamd/libexec/ikernel-stub"),
                                appDir + QStringLiteral("/ikernel-stub")}) {
      if (QFileInfo(cand).isExecutable()) { opts.kernelOverride = cand; break; }
    }
    if (opts.kernelOverride.isEmpty()) {
      const QByteArray env = qgetenv("ILINUXAMD_LIBEXEC");
      const QString p = (env.isEmpty() ? appDir : QString::fromLocal8Bit(env)) + QStringLiteral("/ikernel-stub");
      opts.kernelOverride = p;
    }
    if (config.root.isEmpty()) config.root = HostConfig::dataDir() + QStringLiteral("/system/root");
  }
  opts.noStart = parser.isSet(QStringLiteral("no-start"));
  opts.openSettings = parser.isSet(QStringLiteral("open-settings"));
  if (parser.isSet(QStringLiteral("settings-page"))) {
    const QString key = parser.value(QStringLiteral("settings-page")).toLower();
    static const QStringList names = {QStringLiteral("device"), QStringLiteral("display"), QStringLiteral("controls"),
                                      QStringLiteral("apps"), QStringLiteral("storage"), QStringLiteral("language"),
                                      QStringLiteral("hardware"),
                                      QStringLiteral("support"), QStringLiteral("about")};
    opts.settingsPage = qMax(0, names.indexOf(key));
  }
  opts.grabFile = parser.value(QStringLiteral("grab"));
  if (parser.isSet(QStringLiteral("grab-delay"))) opts.grabDelayMs = qMax(0, parser.value(QStringLiteral("grab-delay")).toInt());
  if (parser.isSet(QStringLiteral("guide-step"))) opts.guideStep = parser.value(QStringLiteral("guide-step")).toInt();

  // SIGINT / SIGTERM / SIGHUP close windows cleanly, which stops the kernel and guests.
  static int wake[2];
  if (pipe(wake) == 0) {
    auto* notifier = new QSocketNotifier(wake[0], QSocketNotifier::Read, &app);
    QObject::connect(notifier, &QSocketNotifier::activated, &app, [&app] {
      const auto wins = QApplication::topLevelWidgets();
      for (QWidget* w : wins) w->close();
      app.quit();
    });
    struct sigaction action = {};
    action.sa_handler = [](int) { char c = 1; (void)!write(wake[1], &c, 1); };
    for (int sig : {SIGINT, SIGTERM, SIGHUP}) sigaction(sig, &action, nullptr);
  }

  HostWindow window(config, opts);
  window.show();
  for (const QString& spec : parser.values(QStringLiteral("shot"))) {
    int at = spec.lastIndexOf(QLatin1Char('@'));
    QString path = spec;
    int secs = 10;
    if (at > 0) { path = spec.left(at); secs = spec.mid(at + 1).toInt(); }
    QTimer::singleShot(qMax(100, secs * 1000), &window, [&window, path] { window.grab().save(path); });
  }
  if (parser.isSet(QStringLiteral("quit-after"))) {
    const int secs = parser.value(QStringLiteral("quit-after")).toInt();
    QTimer::singleShot(qMax(1, secs) * 1000, &app, [&window] { window.close(); QCoreApplication::quit(); });
  }
  return app.exec();
}
