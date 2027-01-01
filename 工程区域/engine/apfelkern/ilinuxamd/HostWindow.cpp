// SPDX-License-Identifier: GPL-3.0-or-later
#include "HostWindow.h"

#include <QApplication>
#include <QCheckBox>
#include <QCloseEvent>
#include <QComboBox>
#include <QDateTime>
#include <QHostAddress>
#include <QPointer>
#include <algorithm>
#include <QCoreApplication>
#include <QDir>
#include <QFileDialog>
#include <QFileInfo>
#include <QFrame>
#include <QGridLayout>
#include <QHBoxLayout>
#include <QIcon>
#include <QLabel>
#include <QMessageBox>
#include <QMouseEvent>
#include <QPainter>
#include <QPlainTextEdit>
#include <QProgressBar>
#include <QScreen>
#include <QGuiApplication>
#include <QPushButton>
#include <QShortcut>
#include <QStackedWidget>
#include <QStyle>
#include <QTcpServer>
#include <QThread>
#include <QUrl>
#include <QVBoxLayout>

#include <filesystem>
#include <signal.h>
#include <unistd.h>

#include "ClipboardShare.h"
#include "Edition.h"
#include "EnginePaths.h"
#include "GpuSupport.h"
#include "SystemComponents.h"
#include "GuestLocale.h"
#include "Md3.h"
#include "MacPanelView.h"
#include "MacSettingsDialog.h"
#include "PanelLink.h"

namespace {

const char* kSharePlace = "/Users/darwin/Desktop/Shared";

QString freeName(const QString& folder, const QString& name) {
  if (!QFileInfo::exists(folder + QLatin1Char('/') + name)) return name;
  const int dot = name.lastIndexOf(QLatin1Char('.'));
  const QString base = dot > 0 ? name.left(dot) : name, ext = dot > 0 ? name.mid(dot) : QString();
  for (int n = 2;; ++n) {
    const QString next = QStringLiteral("%1 %2%3").arg(base).arg(n).arg(ext);
    if (!QFileInfo::exists(folder + QLatin1Char('/') + next)) return next;
  }
}

int copyTree(const QString& from, const QString& to) {
  const QFileInfo info(from);
  if (info.isSymLink()) {
    std::error_code error;
    const auto target = std::filesystem::read_symlink(std::filesystem::path(from.toStdString()), error);
    if (error) return 1;
    std::filesystem::create_symlink(target, std::filesystem::path(to.toStdString()), error);
    return error ? 1 : 0;
  }
  if (!info.isDir()) return QFile::copy(from, to) ? 0 : 1;
  if (!QDir().mkpath(to)) return 1;
  int failed = 0;
  const QStringList names = QDir(from).entryList(QDir::AllEntries | QDir::Hidden | QDir::System | QDir::NoDotAndDotDot);
  for (const QString& name : names) failed += copyTree(from + QLatin1Char('/') + name, to + QLatin1Char('/') + name);
  return failed;
}

QString darkPanelQss() {
  const md3::Scheme s = md3::scheme(true);
  return QStringLiteral(
             "QFrame#barCard { background: %1; border: 1px solid %2; border-radius: 24px; }"
             "QLabel { color: %3; font-size: 13px; }"
             "QLabel#barTitle { font-size: 16px; font-weight: 700; }"
             "QPushButton { background: %4; color: %3; border: 1px solid %2; border-radius: 16px; padding: 8px 12px; font-size: 13px; }"
             "QPushButton:hover { background: %5; color: %6; }"
             "QPushButton#redBtn { color: %7; }"
             "QCheckBox { color: %3; spacing: 8px; }"
             "QCheckBox::indicator { width: 40px; height: 22px; border-radius: 11px; background: %8; border: 2px solid %9; }"
             "QCheckBox::indicator:checked { background: %10; border-color: %10; }"
             "QComboBox { background: %4; color: %3; border-radius: 12px; padding: 5px 10px; border: 1px solid %2; }"
             "QComboBox QAbstractItemView { background: %11; color: %3; border: 1px solid %2; selection-background-color: %5; selection-color: %6; }")
      .arg(md3::rgba(s.surfaceContainerHigh, 0.97), md3::hex(s.outlineVariant), md3::hex(s.onSurface),
           md3::hex(s.surfaceContainerHighest), md3::hex(s.secondaryContainer), md3::hex(s.onSecondaryContainer),
           md3::hex(s.error), md3::hex(s.surfaceContainerHighest), md3::hex(s.outline), md3::hex(s.primary),
           md3::hex(s.surfaceContainerHigh));
}

}  // namespace

HostWindow::HostWindow(HostConfig& config, const HostLaunchOptions& opts)
    : QMainWindow(nullptr), config_(config), opts_(opts) {
  setWindowTitle(il::kProductName);
  setWindowIcon(QIcon(QStringLiteral(":/icons/") + il::kIconName + QStringLiteral(".png")));
  resize(1200, 820);

  buildUi();
  updateViewInputOptions();

  // Kernel signals
  kernelProc_.setChildProcessModifier([] { setpgid(0, 0); });
  kernelProc_.setProcessChannelMode(QProcess::MergedChannels);
  connect(&kernelProc_, &QProcess::started, this, [this] {
    appendLog(ILTR("宿主：已启动内核 %1（pid %2），面板端口 %3")
                  .arg(kernelProc_.program()).arg(kernelProc_.processId()).arg(activePort_));
    link_->start(activePort_);
    pollTimer_->start();
    const QString root = config_.effectiveRoot();
    if (config_.clipboard && QFileInfo(root).isDir()) clipboard_->start(ClipboardShare::folderIn(root));
    showToast(ILTR("正在启动 macOS 26…"), 3500);
  });
  connect(&kernelProc_, &QProcess::readyReadStandardOutput, this, [this] {
    const QString text = QString::fromUtf8(kernelProc_.readAllStandardOutput());
    for (const QString& line : text.split(QLatin1Char('\n'), Qt::SkipEmptyParts))
      appendLog(QStringLiteral("ikernel: ") + line.trimmed());
  });
  connect(&kernelProc_, &QProcess::errorOccurred, this, [this](QProcess::ProcessError e) {
    appendLog(ILTR("宿主：内核进程错误 %1").arg(static_cast<int>(e)));
    if (e == QProcess::FailedToStart) {
      homeStateLabel_->setText(ILTR("无法启动内核程序，请检查安装。"));
      stack_->setCurrentWidget(homePage_);
      updateViewInputOptions();
    }
  });
  connect(&kernelProc_, QOverload<int, QProcess::ExitStatus>::of(&QProcess::finished), this,
          [this](int code, QProcess::ExitStatus status) {
            const bool shutDown = status == QProcess::NormalExit && code == QLatin1Char('H');
            const bool restart = status == QProcess::NormalExit && code == QLatin1Char('R');
            const bool signalled = status == QProcess::CrashExit;
            appendLog(shutDown ? ILTR("宿主：macOS 已关机")
                               : restart ? ILTR("宿主：macOS 正在重启")
                                         : signalled ? ILTR("宿主：内核被信号 %1 终止").arg(code)
                                                     : ILTR("宿主：内核退出（状态 %1，类型 %2）").arg(code).arg(static_cast<int>(status)));
            link_->stop();
            clipboard_->stop();
            view_->clear();
            pollTimer_->stop();
            stopGpuHost();
            killGuests();
            if (kernelLogFile_.isOpen()) kernelLogFile_.close();
            if (closing_) return;
            if (restart) {
              QTimer::singleShot(150, this, &HostWindow::startSystem);
            } else {
              homeStateLabel_->setText(shutDown ? ILTR("macOS 已关机 · 随时可以重新启动")
                                                : signalled ? ILTR("macOS 被信号 %1 终止 · 可重新启动").arg(code)
                                                            : ILTR("macOS 已停止（退出码 %1）· 可重新启动").arg(code));
              stack_->setCurrentWidget(homePage_);
              updateViewInputOptions();
            }
          });
  connect(link_, &PanelLink::frame, this, [this](const QImage& image, quint32) {
    if (image.size() != lastFrameSize_) {
      lastFrameSize_ = image.size();
      adaptWindowToFrame(image.size());
    }
    view_->setFrame(image);
    if (opts_.guideStep >= 0) return; // screenshot of guide page takes precedence
    if (!grabbed_ && !opts_.grabFile.isEmpty()) {
      grabbed_ = true;
      QTimer::singleShot(qMax(50, opts_.grabDelayMs), this, [this] {
        grab().save(opts_.grabFile);
        close();
        QCoreApplication::quit();
      });
    }
  });
  connect(link_, &PanelLink::power, this, [this](bool on, quint32) { view_->setPower(on); });
  connect(link_, &PanelLink::connectedChanged, this, [this](bool connected) {
    if (connected) appendLog(ILTR("宿主：已连接到 macOS 屏幕链路"));
  });

  // Initial flow
  const bool hasRoot = QFileInfo::exists(config_.effectiveRoot() + QStringLiteral("/sbin/launchd"));
  if (opts_.guideStep >= 0) {
    guide_->startFlow(true);
    guide_->goToStep(opts_.guideStep);
    stack_->setCurrentWidget(guide_);
    updateViewInputOptions();
  } else if (config_.setupDone && hasRoot && !opts_.noStart) {
    startSystem();  // like iDroid: opening the app boots the installed system directly
  } else if (!opts_.kernelOverride.isEmpty() && !opts_.noStart) {
    startSystem();  // test/demo with ikernel-stub
  } else if (opts_.noStart && hasRoot) {
    stack_->setCurrentWidget(homePage_);
    homeStateLabel_->setText(ILTR("系统已就绪 · 点“启动 macOS”进入桌面"));
    updateViewInputOptions();
  } else {
    showSetupGuide();
  }

  if (opts_.openSettings) QTimer::singleShot(300, this, &HostWindow::openSettings);

  // Screenshot for non-running pages
  if (!opts_.grabFile.isEmpty() && stack_->currentWidget() != view_) {
    QTimer::singleShot(qMax(150, opts_.grabDelayMs), this, [this] {
      if (closing_ || QApplication::activeModalWidget()) return;
      grab().save(opts_.grabFile);
      close();
      QCoreApplication::quit();
    });
  }
  // Safety net so automated --grab never hangs forever
  if (!opts_.grabFile.isEmpty()) {
    QTimer::singleShot(qMax(opts_.grabDelayMs + 8000, 10000), this, [this] {
      if (!closing_ && !QApplication::activeModalWidget()) { grab().save(opts_.grabFile); close(); QCoreApplication::quit(); }
    });
  }
}

HostWindow::~HostWindow() { stopKernel(); }

void HostWindow::buildUi() {
  stack_ = new QStackedWidget(this);
  setCentralWidget(stack_);

  guide_ = new SetupGuide(config_, stack_);
  connect(guide_, &SetupGuide::launchRequested, this, [this] { startSystem(); });
  stack_->addWidget(guide_);

  link_ = new PanelLink(this);
  clipboard_ = new ClipboardShare(this);
  view_ = new MacPanelView(link_, stack_);
  view_->installEventFilter(this);
  connect(view_, &PanelView::filesDropped, this, &HostWindow::dropFiles);
  stack_->addWidget(view_);

  buildHomePage();

  handleBtn_ = new QPushButton(QStringLiteral("⌄  Mac"), view_);
  handleBtn_->setCursor(Qt::PointingHandCursor);
  handleBtn_->setToolTip(ILTR("展开 Mac 控制栏", "Open the Mac bar"));
  {
    const md3::Scheme s = md3::scheme(true);
    handleBtn_->setStyleSheet(QStringLiteral(
        "QPushButton { background: %1; color: %2; border: 1px solid %3;"
        "border-top: none; border-radius: 0 0 14px 14px; font-size: 11px; font-weight: 600; padding-bottom: 2px; }"
        "QPushButton:hover { background: %4; color: %5; }")
        .arg(md3::rgba(s.surfaceContainerHigh, 0.68), md3::hex(s.onSurface), md3::hex(s.outlineVariant),
             md3::rgba(s.surfaceContainerHigh, 0.96), md3::hex(s.primary)));
  }
  handleBtn_->setFocusPolicy(Qt::NoFocus);
  handleBtn_->resize(92, 22);
  connect(handleBtn_, &QPushButton::clicked, this, &HostWindow::openMacBar);

  toastLabel_ = new QLabel(view_);
  toastLabel_->setAttribute(Qt::WA_TransparentForMouseEvents);
  toastLabel_->setAlignment(Qt::AlignCenter);
  toastLabel_->setWordWrap(true);
  {
    const md3::Scheme s = md3::scheme(true);
    toastLabel_->setStyleSheet(QStringLiteral(
        "QLabel { background: %1; color: %2; border: 1px solid %3;"
        "border-radius: 18px; padding: 8px 18px; font-size: 13px; }")
        .arg(md3::rgba(s.inverseSurface, 0.94), md3::hex(s.inverseOnSurface), md3::rgba(s.primary, 0.35)));
  }
  toastLabel_->hide();

  // Host shortcuts that do not conflict with macOS system shortcuts
  auto* scMacBar = new QShortcut(QKeySequence(QStringLiteral("Ctrl+Alt+M")), this);
  connect(scMacBar, &QShortcut::activated, this, &HostWindow::openMacBar);
  auto* scSettings = new QShortcut(QKeySequence(QStringLiteral("Ctrl+Alt+,")), this);
  connect(scSettings, &QShortcut::activated, this, &HostWindow::openSettings);
  auto* scFull = new QShortcut(QKeySequence(QStringLiteral("Ctrl+Alt+F")), this);
  connect(scFull, &QShortcut::activated, this, [this] { if (isFullScreen()) showNormal(); else showFullScreen(); });

  pollTimer_ = new QTimer(this);
  pollTimer_->setInterval(1000);
  connect(pollTimer_, &QTimer::timeout, this, &HostWindow::pollProcesses);
}

void HostWindow::buildHomePage() {
  const md3::Scheme s = md3::scheme(md3::darkFor(config_));
  const QColor hover = s.dark ? s.primary.lighter(112) : s.primary.darker(110);
  homePage_ = new QWidget(stack_);
  homePage_->setStyleSheet(QStringLiteral("background:%1; color:%2;").arg(md3::hex(s.background), md3::hex(s.onSurface)));
  auto* v = new QVBoxLayout(homePage_);
  v->setContentsMargins(30, 30, 30, 30);
  v->addStretch(2);

  auto* logo = new QLabel(homePage_);
  logo->setAlignment(Qt::AlignCenter);
  const QString res = QStringLiteral(":/icons/") + il::kIconName + QStringLiteral(".png");
  logo->setPixmap(QIcon(res).pixmap(96, 96));
  v->addWidget(logo);

  auto* name = new QLabel(il::kProductName, homePage_);
  name->setAlignment(Qt::AlignCenter);
  name->setStyleSheet(QStringLiteral("font-size:30px;font-weight:800;"));
  v->addWidget(name);

  auto* sub = new QLabel(QStringLiteral("macOS 26"), homePage_);
  sub->setAlignment(Qt::AlignCenter);
  sub->setStyleSheet(QStringLiteral("color:%1;font-size:14px;").arg(md3::hex(s.onSurfaceVariant)));
  v->addWidget(sub);

  homeStateLabel_ = new QLabel(ILTR("已关机 · 随时可以启动", "Shut down · Ready to start"), homePage_);
  homeStateLabel_->setAlignment(Qt::AlignCenter);
  homeStateLabel_->setStyleSheet(QStringLiteral("color:%1;font-size:13px;margin-top:10px;").arg(md3::hex(s.onSurfaceVariant)));
  v->addWidget(homeStateLabel_);
  v->addSpacing(20);

  auto* start = new QPushButton(ILTR("启动 macOS", "Start macOS"), homePage_);
  start->setCursor(Qt::PointingHandCursor);
  start->setFixedSize(240, 46);
  start->setStyleSheet(QStringLiteral(
      "QPushButton { background:%1;color:%2;font-weight:700;font-size:15px;border-radius:23px;border:none; }"
      "QPushButton:hover { background:%3; }")
      .arg(md3::hex(s.primary), md3::hex(s.onPrimary), md3::hex(hover)));
  connect(start, &QPushButton::clicked, this, &HostWindow::startSystem);

  auto* settingsBtn = new QPushButton(ILTR("iLinuxAMD 设置", "iLinuxAMD settings"), homePage_);
  settingsBtn->setCursor(Qt::PointingHandCursor);
  settingsBtn->setFixedSize(240, 42);
  settingsBtn->setStyleSheet(QStringLiteral(
      "QPushButton { background:%1;color:%2;border:1px solid %3;border-radius:21px;font-weight:600; }"
      "QPushButton:hover { background:%4; }")
      .arg(md3::hex(s.surfaceContainerHigh), md3::hex(s.onSurface), md3::hex(s.outlineVariant),
           md3::hex(s.surfaceContainerHighest)));
  connect(settingsBtn, &QPushButton::clicked, this, &HostWindow::openSettings);

  auto* centerBtns = new QVBoxLayout();
  centerBtns->setAlignment(Qt::AlignHCenter);
  centerBtns->addWidget(start, 0, Qt::AlignHCenter);
  centerBtns->addSpacing(10);
  centerBtns->addWidget(settingsBtn, 0, Qt::AlignHCenter);
  v->addLayout(centerBtns);

  v->addSpacing(24);
  auto* foot = new QLabel(ILTR("版本 v%1 · 普通窗口运行于本机 Linux 桌面", "Version v%1 · Ordinary window on your Linux desktop").arg(il::kVersion), homePage_);
  foot->setAlignment(Qt::AlignCenter);
  foot->setStyleSheet(QStringLiteral("color:%1;font-size:12px;").arg(md3::hex(s.onSurfaceVariant)));
  v->addWidget(foot);
  v->addStretch(3);
  stack_->addWidget(homePage_);
}

void HostWindow::updateViewInputOptions() {
  view_->setSwapAltCmd(config_.swapAltCmd);
  view_->setNaturalScroll(config_.naturalScroll);
  view_->setPlaceholder(kernelProc_.state() == QProcess::NotRunning ? ILTR("macOS 未在运行", "macOS is not running") : ILTR("正在启动 macOS 26…"));
  const bool onScreen = (stack_->currentWidget() == view_);
  handleBtn_->setVisible(onScreen && config_.topHandle);
  positionOverlayWidgets();
}

// Gives the picture the room of its own pixels when the screen can hold it, so drawing is a
// 1:1 copy; a mode larger than the screen keeps its aspect ratio and fits the work area.
void HostWindow::adaptWindowToFrame(const QSize& frame) {
  if (!frame.isValid() || frame.isEmpty() || isFullScreen() || isMaximized()) return;
  QScreen* scr = screen();
  if (!scr) scr = QGuiApplication::primaryScreen();
  if (!scr) return;
  const QRect avail = scr->availableGeometry();
  QSize target = frame;
  if (target.width() > avail.width() || target.height() > avail.height()) {
    target = target.scaled((avail.size() * 94) / 100, Qt::KeepAspectRatio);
  }
  target = target.expandedTo(minimumSizeHint());
  if (size() != target) resize(target);
  if (!windowFitted_) {
    windowFitted_ = true;
    const QRect g = geometry();
    move(avail.x() + (avail.width() - g.width()) / 2, avail.y() + (avail.height() - g.height()) / 2);
  }
}

void HostWindow::positionOverlayWidgets() {
  if (handleBtn_) {
    const int w = handleBtn_->width();
    handleBtn_->move((view_->width() - w) / 2, 0);
    handleBtn_->raise();
  }
  if (toastLabel_ && toastLabel_->isVisible()) {
    toastLabel_->adjustSize();
    toastLabel_->move((view_->width() - toastLabel_->width()) / 2, 34);
    toastLabel_->raise();
  }
}

bool HostWindow::eventFilter(QObject* watched, QEvent* event) {
  if (watched == view_ && event->type() == QEvent::Resize) positionOverlayWidgets();
  return QMainWindow::eventFilter(watched, event);
}

void HostWindow::startSystem() {
  if (guide_->isPreparing()) {
    showToast(ILTR("正在准备固件，请等待完成后再启动。"));
    return;
  }
  const QString kernel = opts_.kernelOverride.isEmpty()
                             ? ilHelper(QStringLiteral("ikernel"), {QCoreApplication::applicationDirPath() + QStringLiteral("/../kernel")})
                             : opts_.kernelOverride;
  if (kernel.isEmpty() || !QFileInfo(kernel).isExecutable()) {
    QMessageBox::warning(this, windowTitle(), ILTR("找不到可执行的内核 ikernel，请检查安装包或重新安装。"));
    return;
  }
  const QString root = config_.effectiveRoot();
  const bool isStub = kernel.endsWith(QStringLiteral("ikernel-stub"));
  if (!isStub && !QFileInfo::exists(root + QStringLiteral("/sbin/launchd"))) {
    showSetupGuide();
    return;
  }

  if (kernelProc_.state() != QProcess::NotRunning) stopKernel();
  killGuests();

  // Prepared roots from earlier versions may lack the App cryptex (Safari and the apps that
  // live in it) and its /Applications links. Unpack it once from the installer; harmless when
  // everything is already there.
  if (!isStub) {
    QString compNote;
    const QString fwprep = ilHelper(QStringLiteral("fwprep"), {QCoreApplication::applicationDirPath() + QStringLiteral("/../host")});
    if (!il::ensureAppComponents(root, config_.installerPath(), fwprep, &compNote) || !compNote.isEmpty())
      appendLog(ILTR("宿主：应用组件补全：%1", "Host: app components: %1").arg(compNote));
  }

  // Guest system language (iDroid parity): write the language preferences into the prepared
  // system before booting, so macOS starts in the chosen language.
  {
    QString code = config_.guestLocale;
    if (code == QStringLiteral("auto")) code = il::isChinese() ? QStringLiteral("zh") : QStringLiteral("en");
    QString err;
    if (!il::applyGuestLocale(root, code, &err))
      appendLog(ILTR("宿主：写入系统语言偏好失败（%1），继续使用系统默认语言",
                     "Cannot write the guest language preferences (%1); keeping the system default").arg(err));
  }

  // Clean scratch folder for a fresh boot (this edition's own scratch only)
  const QString scratch = HostConfig::dataDir() + QStringLiteral("/boot");
  QDir(scratch).removeRecursively();
  QDir().mkpath(scratch);

  activePort_ = chooseFreePort();
  QStringList args;
  args << QStringLiteral("--scratch") << scratch
       << QStringLiteral("--root") << root
       << QStringLiteral("--panel-port") << QString::number(activePort_)
       << QStringLiteral("--panel") << config_.panel;
  if (config_.refresh > 0) args << QStringLiteral("--refresh") << QString::number(config_.refresh);
  if (!config_.logCats.isEmpty()) args << QStringLiteral("--log") << config_.logCats.join(QLatin1Char(','));

  if (!root.isEmpty() && QFileInfo(root).isDir()) {
    if (!config_.share.isEmpty() && QFileInfo(config_.share).isDir()) {
      args << QStringLiteral("--share") << config_.share << QString::fromLatin1(kSharePlace);
    } else {
      // Remove an empty placeholder left by an earlier run (never removes non-empty folders).
      QDir().rmdir(root + QString::fromLatin1(kSharePlace));
    }
  }
  args << QStringLiteral("/sbin/launchd");

  frames_ = 0;
  grabbed_ = false;
  lastFrameSize_ = QSize();
  windowFitted_ = false;
  view_->clear();
  view_->setPlaceholder(ILTR("正在启动 macOS 26…\n首次启动可能需要一两分钟，请稍候。"));
  QDir().mkpath(HostConfig::dataDir() + QStringLiteral("/logs"));
  kernelLogFile_.close();
  kernelLogFile_.setFileName(HostConfig::dataDir() + QStringLiteral("/logs/kernel-boot.log"));
  if (kernelLogFile_.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
    kernelLogFile_.write(QStringLiteral("iLinuxAMD %1 start kernel: %2 %3\n")
                             .arg(il::kVersion, kernel, args.join(' ')).toUtf8());
  }

  stack_->setCurrentWidget(view_);
  updateViewInputOptions();
  // GPU acceleration: the guest's Metal plugin in the root, and the host's Vulkan process the
  // kernel reaches through --gpu (true Metal compositing / Liquid Glass). Without them the
  // guest still boots on the software frame buffer path.
  if (!isStub) {
    if (!config_.gpu) {
      appendLog(ILTR("宿主：设置中已关闭 GPU 加速，使用软件显示路径"));
    } else if (il::ensureGpuBundle(root)) {
      QString gpuSocket;
      if (startGpuHost(&gpuSocket)) {
        args.insert(args.size() - 1, QStringLiteral("--gpu"));
        args.insert(args.size() - 1, gpuSocket);
      }
    } else {
      appendLog(ILTR("宿主：未找到 GPU 加速组件，使用软件显示路径"));
    }
  }
  kernelProc_.setProgram(kernel);
  kernelProc_.setArguments(args);
  appendLog(ILTR("宿主：执行 %1 %2").arg(kernel, args.join(' ')));
  kernelProc_.start(QIODevice::ReadOnly);
  view_->setFocus();
}

void HostWindow::stopKernel() {
  link_->stop();
  clipboard_->stop();
  pollTimer_->stop();
  if (macBarPopup_) { macBarPopup_->close(); macBarPopup_->deleteLater(); macBarPopup_ = nullptr; }
  if (kernelProc_.state() != QProcess::NotRunning) {
    const pid_t group = static_cast<pid_t>(kernelProc_.processId());
    if (group > 1) ::kill(-group, SIGTERM);
    if (!kernelProc_.waitForFinished(2000)) {
      if (group > 1) ::kill(-group, SIGKILL);
      kernelProc_.waitForFinished(2000);
    }
  }
  stopGpuHost();
  killGuests();
  if (kernelLogFile_.isOpen()) kernelLogFile_.close();
  if (view_) view_->clear();
}

bool HostWindow::startGpuHost(QString* socketOut) {
  stopGpuHost();
  const QString helper = ilHelper(QStringLiteral("gpu-host"),
                                  {QCoreApplication::applicationDirPath() + QStringLiteral("/../../../gpu-host/bin")});
  if (helper.isEmpty()) {
    appendLog(ILTR("宿主：找不到 gpu-host，跳过 GPU 加速"));
    return false;
  }
  // An abstract socket unique to this launch; short enough for sockaddr_un.
  const QString socket = QStringLiteral("@ilinuxamd-gpu-%1").arg(QCoreApplication::applicationPid());
  gpuProc_.setProgram(helper);
  gpuProc_.setArguments({socket});
  gpuProc_.setProcessChannelMode(QProcess::MergedChannels);
  gpuProc_.setChildProcessModifier([] { setpgid(0, 0); });
  connect(&gpuProc_, &QProcess::readyReadStandardOutput, this, [this] {
    const QString text = QString::fromLocal8Bit(gpuProc_.readAllStandardOutput());
    for (const QString& line : text.split(QLatin1Char('\n'), Qt::SkipEmptyParts))
      appendLog(QStringLiteral("GPU: ") + line.trimmed());
  });
  connect(&gpuProc_, QOverload<int, QProcess::ExitStatus>::of(&QProcess::finished), this,
          [this](int code, QProcess::ExitStatus status) {
            if (!closing_)
              appendLog(ILTR("宿主：GPU 进程退出（状态 %1，类型 %2）").arg(code).arg(static_cast<int>(status)));
          });
  appendLog(ILTR("宿主：启动 GPU 加速进程 %1 %2").arg(helper, socket));
  gpuProc_.start(QIODevice::ReadOnly);
  if (!gpuProc_.waitForStarted(3000)) {
    appendLog(ILTR("宿主：GPU 进程未能启动"));
    stopGpuHost();
    return false;
  }
  // Wait for the host's listening socket to appear; give up early if the process ends (no
  // Vulkan device and the like), so the guest falls back to its CPU frame buffer path.
  const QByteArray needle = QByteArrayLiteral("@") + socket.mid(1).toLatin1();
  bool up = false;
  for (int i = 0; i < 200; ++i) {
    if (gpuProc_.state() == QProcess::NotRunning) break;
    QFile unixList(QStringLiteral("/proc/net/unix"));
    if (unixList.open(QIODevice::ReadOnly)) {
      // procfs files report size 0, so readLine/atEnd would stop at once: read to EOF.
      if (unixList.readAll().contains(needle)) up = true;
    }
    if (up) break;
    QThread::msleep(50);
  }
  if (!up) {
    appendLog(ILTR("宿主：GPU 加速没有就绪（没有可用的 Vulkan 设备），使用软件显示路径"));
    stopGpuHost();
    return false;
  }
  gpuSocket_ = socket;
  if (socketOut) *socketOut = socket;
  return true;
}

void HostWindow::stopGpuHost() {
  if (gpuProc_.state() != QProcess::NotRunning) {
    const pid_t pid = static_cast<pid_t>(gpuProc_.processId());
    gpuProc_.disconnect(this);
    if (pid > 1) ::kill(-pid, SIGTERM);
    if (!gpuProc_.waitForFinished(2000)) {
      if (pid > 1) ::kill(-pid, SIGKILL);
      gpuProc_.waitForFinished(1500);
    }
  }
  gpuProc_.disconnect(this);
  gpuSocket_.clear();
}

void HostWindow::restartSystem() {
  if (guide_->isPreparing()) { showToast(ILTR("正在准备固件，暂时不能重启。")); return; }
  stopKernel();
  startSystem();
}

void HostWindow::shutdownToHome() {
  stopKernel();
  homeStateLabel_->setText(ILTR("已关机 · 随时可以启动"));
  stack_->setCurrentWidget(homePage_);
  updateViewInputOptions();
}

void HostWindow::shutdownAndQuit() {
  closing_ = true;
  stopKernel();
  close();
  QCoreApplication::quit();
}

void HostWindow::showSetupGuide() {
  stack_->setCurrentWidget(guide_);
  guide_->startFlow(true);
  updateViewInputOptions();
}

quint16 HostWindow::chooseFreePort() const {
  const quint16 base = config_.effectivePort();
  for (int delta = 0; delta < 30; ++delta) {
    const quint16 p = static_cast<quint16>(base + delta);
    QTcpServer probe;
    if (probe.listen(QHostAddress::LocalHost, p)) {
      probe.close();
      return p;
    }
  }
  return base;
}

QList<qint64> HostWindow::guestPids() const {
  QList<qint64> found;
  const QString kernel = QFileInfo(kernelProc_.program().isEmpty()
                                       ? (opts_.kernelOverride.isEmpty() ? ilHelper(QStringLiteral("ikernel")) : opts_.kernelOverride)
                                       : kernelProc_.program()).canonicalFilePath();
  if (kernel.isEmpty()) return found;
  const QStringList entries = QDir(QStringLiteral("/proc")).entryList(QDir::Dirs | QDir::NoDotAndDotDot);
  for (const QString& name : entries) {
    bool number = false;
    const qint64 pid = name.toLongLong(&number);
    if (!number || pid <= 1 || pid == QCoreApplication::applicationPid()) continue;
    QString exe = QFile::symLinkTarget(QStringLiteral("/proc/%1/exe").arg(pid));
    if (exe.endsWith(QStringLiteral(" (deleted)"))) exe.chop(11);
    if (exe == kernel) found << pid;
  }
  return found;
}

void HostWindow::killGuests() {
  for (int round = 0; round < 3; ++round) {
    const QList<qint64> pids = guestPids();
    if (pids.isEmpty()) return;
    for (qint64 pid : pids) ::kill(static_cast<pid_t>(pid), SIGKILL);
    QThread::msleep(150);
  }
}

void HostWindow::pollProcesses() {
  guestCount_ = static_cast<int>(guestPids().size());
}

void HostWindow::appendLog(const QString& line) {
  const QString stamped = QDateTime::currentDateTime().toString(QStringLiteral("HH:mm:ss")) + QLatin1Char(' ') + line;
  logLines_.append(stamped);
  while (logLines_.size() > 5000) logLines_.removeFirst();
  if (kernelLogFile_.isOpen()) {
    kernelLogFile_.write((stamped + QLatin1Char('\n')).toUtf8());
    kernelLogFile_.flush();
  }
}

QString HostWindow::kernelLogText() const {
  return logLines_.join(QLatin1Char('\n'));
}

void HostWindow::openSettings() {
  if (macBarPopup_) { macBarPopup_->close(); macBarPopup_ = nullptr; }
  MacSettingsDialog dlg(config_, this);
  dlg.restartSystem = [this] { restartSystem(); };
  dlg.powerOffToHome = [&dlg, this] { dlg.accept(); shutdownToHome(); };
  dlg.shutdownAndQuit = [this] { shutdownAndQuit(); };
  dlg.reopenSetup = [this] { showSetupGuide(); };
  dlg.openFirmwareSetup = [this] { showSetupGuide(); guide_->jumpToFirmware(); };
  dlg.installImage = [this](const QString& image) { installImage(image); };
  dlg.isSystemRunning = [this] { return kernelProc_.state() != QProcess::NotRunning; };
  dlg.runningSummary = [this] {
    const bool running = kernelProc_.state() != QProcess::NotRunning;
    return running ? ILTR("已运行 %1 个访客进程 · 收到 %2 帧画面 · 面板端口 %3 · %4")
                         .arg(guestCount_).arg(frames_).arg(activePort_)
                         .arg(link_->connected() ? ILTR("屏幕链路已连接") : ILTR("正在连接屏幕"))
                   : ILTR("macOS 当前未运行");
  };
  dlg.guestProcessSummary = [this] {
    QMap<QString, int> counts;
    for (qint64 pid : guestPids()) {
      QFile c(QStringLiteral("/proc/%1/comm").arg(pid));
      if (c.open(QIODevice::ReadOnly)) ++counts[QString::fromLocal8Bit(c.readAll()).trimmed()];
    }
    QStringList out;
    for (auto it = counts.begin(); it != counts.end(); ++it)
      out << (it.value() > 1 ? QStringLiteral("%1（%2 个）").arg(it.key()).arg(it.value()) : it.key());
    std::sort(out.begin(), out.end());
    return out;
  };
  dlg.kernelLogTail = [this] { return kernelLogText(); };
  connect(&dlg, &MacSettingsDialog::settingsChanged, this, [this] {
    updateViewInputOptions();
    guide_->startFlow(false); // refresh wizard colours/labels if theme or language changed
  });
  if (!opts_.grabFile.isEmpty()) {
    QTimer::singleShot(qMax(150, opts_.grabDelayMs), &dlg, [&dlg, this] {
      dlg.grab().save(opts_.grabFile);
    });
    QTimer::singleShot(qMax(350, opts_.grabDelayMs + 200), &dlg, [&dlg, this] {
      dlg.accept();
      close();
      QCoreApplication::quit();
    });
  }
  const int wantPage = qBound(0, opts_.settingsPage, static_cast<int>(MacSettingsDialog::PageCount) - 1);
  dlg.openPage(static_cast<MacSettingsDialog::Page>(wantPage));  // render once callbacks are wired
  dlg.exec();
}

void HostWindow::openMacBar() {
  if (macBarPopup_) { macBarPopup_->close(); macBarPopup_ = nullptr; return; }
  macBarPopup_ = new QWidget(this, Qt::Popup | Qt::FramelessWindowHint);
  macBarPopup_->setAttribute(Qt::WA_DeleteOnClose);
  macBarPopup_->setAttribute(Qt::WA_TranslucentBackground);
  connect(macBarPopup_, &QObject::destroyed, this, [this] { macBarPopup_ = nullptr; });

  auto* outer = new QVBoxLayout(macBarPopup_);
  outer->setContentsMargins(0, 0, 0, 0);
  auto* card = new QFrame(macBarPopup_);
  card->setObjectName(QStringLiteral("barCard"));
  card->setStyleSheet(darkPanelQss());
  auto* lay = new QVBoxLayout(card);
  lay->setContentsMargins(16, 12, 16, 14);
  lay->setSpacing(9);
  outer->addWidget(card);

  auto* head = new QHBoxLayout();
  auto* title = new QLabel(ILTR("Mac 控制栏"), card);
  title->setObjectName(QStringLiteral("barTitle"));
  head->addWidget(title);
  head->addStretch(1);
  auto* closeBtn = new QPushButton(QStringLiteral("×"), card);
  closeBtn->setFixedSize(26, 26);
  connect(closeBtn, &QPushButton::clicked, macBarPopup_, &QWidget::close);
  head->addWidget(closeBtn);
  lay->addLayout(head);

  auto addSwitch = [&](const QString& label, bool initial, std::function<void(bool)> cb) {
    auto* h = new QHBoxLayout();
    auto* l = new QLabel(label, card);
    auto* sw = new Md3Switch(card);
    sw->setDark(true);
    sw->setChecked(initial);
    connect(sw, &QCheckBox::toggled, this, [cb](bool on) { cb(on); });
    h->addWidget(l, 1);
    h->addWidget(sw);
    lay->addLayout(h);
  };
  addSwitch(ILTR("交换 Alt ↔ Command"), config_.swapAltCmd, [this](bool on) {
    config_.swapAltCmd = on; config_.save(); updateViewInputOptions();
  });
  addSwitch(ILTR("自然滚动"), config_.naturalScroll, [this](bool on) {
    config_.naturalScroll = on; config_.save(); updateViewInputOptions();
  });

  // Panel size row
  auto* row = new QHBoxLayout();
  row->addWidget(new QLabel(ILTR("分辨率", "Resolution"), card));
  auto* combo = new QComboBox(card);
  for (const char* r : {"1280x800", "1440x900", "1600x1000", "1920x1200", "1920x1080"}) {
    QString s = QString::fromLatin1(r);
    combo->addItem(s.replace(QLatin1Char('x'), QLatin1String("×")), r);
  }
  combo->setCurrentIndex(qMax(0, combo->findData(config_.panel)));
  connect(combo, QOverload<int>::of(&QComboBox::currentIndexChanged), this, [this, combo](int) {
    const QString val = combo->currentData().toString();
    if (val == config_.panel) return;
    config_.panel = val;
    config_.save();
    showToast(ILTR("分辨率已保存，重启 macOS 后生效。"), 2500);
  });
  row->addWidget(combo, 1);
  lay->addLayout(row);

  auto* grid = new QGridLayout();
  grid->setSpacing(7);
  auto mkBtn = [&](const QString& text, const std::function<void()>& fn, bool red = false) {
    auto* b = new QPushButton(text, card);
    if (red) b->setObjectName(QStringLiteral("redBtn"));
    connect(b, &QPushButton::clicked, this, [this, fn] {
      if (macBarPopup_) macBarPopup_->close();
      if (fn) fn();
    });
    return b;
  };
  grid->addWidget(mkBtn(ILTR("全屏 / 窗口", "Full screen"), [this] { if (isFullScreen()) showNormal(); else showFullScreen(); }), 0, 0);
  grid->addWidget(mkBtn(ILTR("设置…", "Settings…"), [this] { openSettings(); }), 0, 1);
  grid->addWidget(mkBtn(ILTR("重新启动 macOS", "Restart macOS"), [this] { restartSystem(); }), 1, 0);
  grid->addWidget(mkBtn(ILTR("关机", "Shut down"), [this] { shutdownToHome(); }, true), 1, 1);
  lay->addLayout(grid);

  card->adjustSize();
  macBarPopup_->resize(350, card->sizeHint().height());
  QPoint globalPos = handleBtn_->mapToGlobal(QPoint(handleBtn_->width() / 2 - macBarPopup_->width() / 2, handleBtn_->height() + 2));
  const QRect screen = QApplication::screenAt(globalPos) ? QApplication::screenAt(globalPos)->availableGeometry() : QApplication::primaryScreen()->availableGeometry();
  globalPos.setX(qBound(screen.left(), globalPos.x(), screen.right() - macBarPopup_->width()));
  macBarPopup_->move(globalPos);
  macBarPopup_->show();
}

void HostWindow::showToast(const QString& text, int ms) {
  if (!toastLabel_) return;
  toastLabel_->setText(text);
  toastLabel_->setMaximumWidth(qMax(260, view_->width() - 120));
  toastLabel_->show();
  positionOverlayWidgets();
  QTimer::singleShot(ms, toastLabel_, [this] { if (toastLabel_) toastLabel_->hide(); });
}

void HostWindow::installImage(const QString& image) {
  if (kernelProc_.state() == QProcess::NotRunning || config_.effectiveRoot().isEmpty()) {
    QMessageBox::information(this, windowTitle(), ILTR("请先启动 macOS，再安装应用镜像。"));
    return;
  }
  const QString fwprep = ilHelper(QStringLiteral("fwprep"), {QCoreApplication::applicationDirPath() + QStringLiteral("/../host")});
  if (fwprep.isEmpty()) {
    showToast(ILTR("缺少 fwprep，文件将复制到桌面。"));
    dropFiles({image});
    return;
  }
  const QString name = QFileInfo(image).fileName();
  showToast(ILTR("正在安装 %1…").arg(name), 600000);
  auto* tool = new QProcess(this);
  auto results = std::make_shared<QStringList>();
  auto read = [tool, results, this, name] {
    while (tool->canReadLine()) {
      const QString line = QString::fromLocal8Bit(tool->readLine()).trimmed();
      if (line.startsWith(QStringLiteral("percent "))) {
        showToast(ILTR("正在安装 %1… %2%").arg(name).arg(line.mid(8)), 600000);
      } else if (!line.isEmpty()) results->append(line);
    }
  };
  connect(tool, &QProcess::readyReadStandardOutput, this, read);
  connect(tool, QOverload<int, QProcess::ExitStatus>::of(&QProcess::finished), this,
          [this, tool, image, name, read, results](int status, QProcess::ExitStatus how) {
            read();
            const QString errors = QString::fromLocal8Bit(tool->readAllStandardError()).trimmed();
            tool->deleteLater();
            if (how == QProcess::NormalExit && status == 0) {
              for (const QString& l : *results) appendLog(QStringLiteral("shell: ") + l);
              showToast(ILTR("%1 已安装到 macOS 的应用程序中。").arg(name), 6000);
              return;
            }
            appendLog(ILTR("镜像安装失败，改复制到桌面：%1").arg(errors));
            showToast(ILTR("%1 未能直接安装，已尝试放到桌面。").arg(name), 5000);
            dropFiles({image});
          });
  tool->start(fwprep, {QStringLiteral("app"), QStringLiteral("-root"), config_.effectiveRoot(), image});
}

void HostWindow::dropFiles(const QStringList& paths) {
  if (config_.effectiveRoot().isEmpty() || kernelProc_.state() == QProcess::NotRunning) {
    showToast(ILTR("请先启动 macOS 再拖入文件。"));
    return;
  }
  QStringList files;
  for (const QString& path : paths) {
    const bool image = path.endsWith(QStringLiteral(".dmg"), Qt::CaseInsensitive) || path.endsWith(QStringLiteral(".xip"), Qt::CaseInsensitive);
    if (image && QFileInfo(path).isFile()) installImage(path);
    else files.append(path);
  }
  if (files.isEmpty()) return;
  const QString desktop = config_.effectiveRoot() + QStringLiteral("/Users/darwin/Desktop");
  if (!QFileInfo(desktop).isDir()) { showToast(ILTR("系统中还没有桌面目录，稍后再试。")); return; }
  showToast(ILTR("正在把 %1 个文件复制到 macOS 桌面…").arg(files.size()), 5000);
  std::thread([this, files, desktop] {
    int failed = 0;
    for (const QString& path : files) {
      const QString name = freeName(desktop, QFileInfo(path).fileName());
      failed += copyTree(path, desktop + QLatin1Char('/') + name);
    }
    QMetaObject::invokeMethod(this, [this, failed] {
      showToast(failed ? ILTR("部分文件复制失败（%1 个）").arg(failed) : ILTR("文件已放到 macOS 的桌面上。"), 4500);
    }, Qt::QueuedConnection);
  }).detach();
}

void HostWindow::closeEvent(QCloseEvent* e) {
  closing_ = true;
  stopKernel();
  QMainWindow::closeEvent(e);
}
