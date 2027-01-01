// SPDX-License-Identifier: GPL-3.0-or-later
// Main iLinuxAMD window: an ordinary window on GNOME 51 that hosts macOS 26.
// Reuses Apfelkern's kernel-process model and PanelLink/PanelView/ClipboardShare, with
// an iDroid-style outer flow (setup guide when not installed, direct boot when installed,
// top pull-down Mac bar, iDroid-style settings, clean shutdown to launcher page).

#pragma once
#include <QFile>
#include <QList>
#include <QMainWindow>
#include <QProcess>
#include <QStringList>
#include <QTimer>
#include <functional>

#include "HostConfig.h"
#include "SetupGuide.h"

class QLabel;
class QPushButton;
class QStackedWidget;
class PanelLink;
class MacPanelView;
class ClipboardShare;
class MacSettingsDialog;

struct HostLaunchOptions {
  QString kernelOverride;   // --kernel (testing with ikernel-stub)
  QString grabFile;         // --grab screenshot and quit
  int grabDelayMs = 800;    // --grab-delay after first frame
  bool noStart = false;     // --no-start
  bool openSettings = false;// --open-settings
  int settingsPage = 0;     // --settings-page index for screenshot tests
  int guideStep = -1;       // --guide-step for screenshot tests
};

class HostWindow : public QMainWindow {
  Q_OBJECT
 public:
  explicit HostWindow(HostConfig& config, const HostLaunchOptions& opts = HostLaunchOptions());
  ~HostWindow() override;

  void startSystem();
  void stopKernel();
  void restartSystem();
  void shutdownToHome();
  void shutdownAndQuit();
  void showSetupGuide();
  void openSettings();
  void installImage(const QString& image);
  void dropFiles(const QStringList& paths);

 protected:
  void closeEvent(QCloseEvent* e) override;
  bool eventFilter(QObject* watched, QEvent* event) override;

 private:
  void buildUi();
  void buildHomePage();
  void openMacBar();
  void showToast(const QString& text, int ms = 4500);
  void updateViewInputOptions();
  QList<qint64> guestPids() const;
  void killGuests();
  void pollProcesses();
  QString kernelLogText() const;
  void appendLog(const QString& line);
  void positionOverlayWidgets();
  void adaptWindowToFrame(const QSize& frame);
  quint16 chooseFreePort() const;
  bool startGpuHost(QString* socketOut);
  void stopGpuHost();

  HostConfig& config_;
  HostLaunchOptions opts_;
  QStackedWidget* stack_ = nullptr;
  SetupGuide* guide_ = nullptr;
  MacPanelView* view_ = nullptr;
  QWidget* homePage_ = nullptr;
  QWidget* macBarPopup_ = nullptr;
  QPushButton* handleBtn_ = nullptr;
  QLabel* toastLabel_ = nullptr;
  QLabel* homeStateLabel_ = nullptr;

  PanelLink* link_ = nullptr;
  ClipboardShare* clipboard_ = nullptr;
  QProcess kernelProc_;
  QProcess gpuProc_;
  QString gpuSocket_;
  QFile kernelLogFile_;
  QStringList logLines_;
  QTimer* pollTimer_ = nullptr;
  quint32 frames_ = 0;
  int guestCount_ = 0;
  quint16 activePort_ = 0;
  int installs_ = 0;
  bool closing_ = false;
  bool grabbed_ = false;
  QSize lastFrameSize_;
  bool windowFitted_ = false;
};
