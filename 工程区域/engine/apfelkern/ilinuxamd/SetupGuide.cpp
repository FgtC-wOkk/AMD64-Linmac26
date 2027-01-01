// SPDX-License-Identifier: GPL-3.0-or-later
#include "SetupGuide.h"

#include <QComboBox>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QFrame>
#include <QHBoxLayout>
#include <QLabel>
#include <QMessageBox>
#include <QPlainTextEdit>
#include <QProgressBar>
#include <QPushButton>
#include <QScrollArea>
#include <QScrollBar>
#include <QStorageInfo>
#include <QTimer>
#include <QUrl>
#include <QVBoxLayout>
#include <sys/resource.h>
#include <sys/utsname.h>

#include <filesystem>
#include <thread>

#include "Edition.h"
#include "EnginePaths.h"
#include "FirmwareInfo.h"
#include "GpuSupport.h"
#include "Md3.h"
#include "NativeFileDialog.h"

namespace {

md3::Scheme g_scheme = md3::scheme(true);

QColor cPrimary() { return g_scheme.primary; }
QColor cError() { return g_scheme.error; }
QColor cTertiary() { return g_scheme.tertiary; }
QColor cOnSurface() { return g_scheme.onSurface; }
QColor cOnSurfaceVariant() { return g_scheme.onSurfaceVariant; }

QString fmtSize(qint64 b) {
  if (b <= 0) return QStringLiteral("0 GB");
  const double gb = b / 1e9;
  if (gb >= 1.0) return QString::number(gb, 'f', 1) + QStringLiteral(" GB");
  return QString::number(b / 1e6, 'f', 0) + QStringLiteral(" MB");
}

QString durationText(qint64 seconds) {
  if (seconds < 0) seconds = 0;
  if (seconds >= 3600) return ILTR("约 %1 小时 %2 分钟").arg(seconds / 3600).arg(seconds % 3600 / 60);
  if (seconds >= 90) return ILTR("约 %1 分钟").arg(seconds / 60 + 1);
  return ILTR("约 %1 秒").arg(seconds + 1);
}

void removeTreeAsync(const QString& path, QObject* context = nullptr, const std::function<void()>& after = nullptr) {
  auto cb = std::make_shared<std::function<void()>>(after);
  QPointer<QObject> guard(context);
  std::thread([path, cb, guard, context] {
    namespace fs = std::filesystem;
    std::error_code ec;
    const fs::path top(path.toStdString());
    if (fs::exists(fs::symlink_status(top, ec))) {
      if (fs::is_directory(fs::symlink_status(top, ec))) {
        fs::permissions(top, fs::perms::owner_all, fs::perm_options::add, ec);
        for (auto it = fs::recursive_directory_iterator(top, fs::directory_options::skip_permission_denied, ec);
             !ec && it != fs::recursive_directory_iterator(); it.increment(ec)) {
          std::error_code ignored;
          if (it->is_directory(ignored) && !it->is_symlink(ignored))
            fs::permissions(it->path(), fs::perms::owner_all, fs::perm_options::add, ignored);
        }
      }
      fs::remove_all(top, ec);
    }
    if (context && cb && *cb) {
      // Deliver on GUI thread if context is still alive
      QMetaObject::invokeMethod(context, [cb, guard] {
        if (!guard || !cb || !*cb) return;
        (*cb)();
      }, Qt::QueuedConnection);
    }
  }).detach();
}

QString prepStepText(const QString& step) {
  if (step == QLatin1String("system")) return ILTR("正在解包系统", "Unpacking the system");
  if (step == QLatin1String("links")) return ILTR("正在建立系统链接", "Making the links of the system");
  if (step == QLatin1String("cryptex")) return ILTR("正在解包系统组件", "Unpacking the system components");
  if (step == QLatin1String("cache")) return ILTR("正在准备共享缓存", "Preparing the shared cache");
  if (step == QLatin1String("registry")) return ILTR("正在生成硬件描述", "Generating the hardware description");
  if (step == QLatin1String("data")) return ILTR("正在建立数据卷", "Making the data volume");
  if (step == QLatin1String("session")) return ILTR("正在安装会话组件", "Installing the session component");
  return ILTR("正在收尾…", "Finishing…");
}

}  // namespace

SetupGuide::SetupGuide(HostConfig& config, QWidget* parent) : QWidget(parent), config_(config) {
  fw_ = new FirmwareWorker(this);
  prepClock_ = new QElapsedTimer();
  tickTimer_ = new QTimer(this);
  tickTimer_->setInterval(500);

  auto* rootLayout = new QVBoxLayout(this);
  rootLayout->setContentsMargins(0, 0, 0, 0);
  rootLayout->setSpacing(0);

  auto* topBar = new QWidget(this);
  topBar->setObjectName(QStringLiteral("topBar"));
  topBar->setFixedHeight(50);
  auto* topLay = new QHBoxLayout(topBar);
  topLay->setContentsMargins(14, 4, 20, 0);
  backBtn_ = new QPushButton(ILTR("上一步", "Back"), topBar);
  backBtn_->setObjectName(QStringLiteral("linkBtn"));
  backBtn_->setCursor(Qt::PointingHandCursor);
  topLay->addWidget(backBtn_);
  topLay->addStretch(1);
  stepLabel_ = new QLabel(topBar);
  stepLabel_->setObjectName(QStringLiteral("stepLabel"));
  topLay->addWidget(stepLabel_);
  rootLayout->addWidget(topBar);

  scroll_ = new QScrollArea(this);
  scroll_->setObjectName(QStringLiteral("guideScroll"));
  scroll_->setWidgetResizable(true);
  scroll_->setFrameShape(QFrame::NoFrame);
  scroll_->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
  auto* inner = new QWidget(scroll_);
  inner->setObjectName(QStringLiteral("guideInner"));
  auto* outer = new QHBoxLayout(inner);
  outer->setContentsMargins(0, 0, 0, 0);
  auto* column = new QWidget(inner);
  column->setMinimumWidth(480);
  column->setMaximumWidth(760);
  auto* colLay = new QVBoxLayout(column);
  colLay->setContentsMargins(26, 14, 26, 24);
  colLay->setSpacing(10);
  titleLabel_ = new QLabel(column);
  titleLabel_->setObjectName(QStringLiteral("h1"));
  colLay->addWidget(titleLabel_);
  bodyLayout_ = new QVBoxLayout();
  bodyLayout_->setSpacing(10);
  colLay->addLayout(bodyLayout_);
  colLay->addStretch(1);
  outer->addStretch(1);
  outer->addWidget(column, 8);
  outer->addStretch(1);
  scroll_->setWidget(inner);
  rootLayout->addWidget(scroll_, 1);

  auto* bottomBar = new QWidget(this);
  bottomBar->setObjectName(QStringLiteral("bottomBar"));
  bottomBar->setFixedHeight(68);
  auto* botLay = new QHBoxLayout(bottomBar);
  botLay->setContentsMargins(20, 8, 24, 8);
  statusHint_ = new QLabel(bottomBar);
  statusHint_->setObjectName(QStringLiteral("sub"));
  botLay->addWidget(statusHint_, 1);
  nextBtn_ = new QPushButton(bottomBar);
  nextBtn_->setObjectName(QStringLiteral("primaryBtn"));
  nextBtn_->setMinimumWidth(132);
  nextBtn_->setMinimumHeight(42);
  nextBtn_->setCursor(Qt::PointingHandCursor);
  botLay->addWidget(nextBtn_, 0, Qt::AlignRight);
  rootLayout->addWidget(bottomBar);

  connect(nextBtn_, &QPushButton::clicked, this, [this] {
    if (!nextBtn_->isEnabled()) return;
    if (step_ == FIRST_BOOT) {
      config_.setupDone = true;
      config_.save();
      emit launchRequested();
      return;
    }
    const QVector<Step> s = steps();
    const int idx = s.indexOf(step_);
    if (idx >= 0 && idx + 1 < s.size()) goToStep(static_cast<int>(s[idx + 1]));
  });
  connect(backBtn_, &QPushButton::clicked, this, [this] {
    const QVector<Step> s = steps();
    const int idx = s.indexOf(step_);
    if (idx > 0 && backBtn_->isEnabled()) goToStep(static_cast<int>(s[idx - 1]));
  });

  connect(fw_, &FirmwareWorker::stateChanged, this, [this] { if (step_ == FIRMWARE) render(); });
  connect(fw_, &FirmwareWorker::progressed, this, [](qint64, qint64, double) {});
  connect(fw_, &FirmwareWorker::finished, this, [this](bool ok, const QString& msg) {
    if (!ok) installError_ = msg;
    if (step_ == FIRMWARE) render();
  });

  connect(tickTimer_, &QTimer::timeout, this, [this] {
    if (step_ == DEVICE && probe_ && progressDetail_) {
      progressDetail_->setText(ILTR("正在运行处理器与系统能力探针（p0probe）…"));
    }
    if (step_ != FIRMWARE) return;
    if (installing_) {
      if (progressDetail_ && prepClock_->isValid()) {
        const qint64 sec = prepClock_->elapsed() / 1000;
        const QString elapsed = sec >= 60 ? ILTR("已用时 %1 分 %2 秒").arg(sec / 60).arg(sec % 60) : ILTR("已用时 %1 秒").arg(sec);
        progressDetail_->setText(installDetail_.isEmpty() ? elapsed : installDetail_ + QStringLiteral(" · ") + elapsed);
      }
      return;
    }
    const bool dlActive = (fw_->mode() == FirmwareWorker::Mode::Download &&
                           (fw_->state() == FirmwareWorker::State::Running || fw_->state() == FirmwareWorker::State::Paused)) ||
                          fw_->state() == FirmwareWorker::State::Running;
    if (!dlActive || !progress_) return;
    const qint64 d = fw_->doneBytes(), t = fw_->totalBytes();
    if (t > 0) { progress_->setRange(0, 1000); progress_->setValue(static_cast<int>(d * 1000 / t)); }
    else progress_->setRange(0, 0);
    if (progressText_) progressText_->setText(QStringLiteral("%1 / %2").arg(fmtSize(d), fmtSize(t)));
    if (progressDetail_) {
      if (fw_->state() == FirmwareWorker::State::Paused) progressDetail_->setText(ILTR("已暂停", "Paused"));
      else if (fw_->mode() == FirmwareWorker::Mode::ImportLocal) progressDetail_->setText(ILTR("正在校验并复制到应用数据目录…", "Verifying and copying into the app's data folder…"));
      else if (fw_->merging()) progressDetail_->setText(ILTR("正在整理并校验安装包…"));
      else if (fw_->speedBps() > 0) {
        QString s = ILTR("%1/s · 剩余 %2").arg(QStringLiteral("%1 MB").arg(fw_->speedBps() / 1e6, 0, 'f', 1))
                        .arg(t > d ? durationText(static_cast<qint64>((t - d) / fw_->speedBps())) : QStringLiteral("…"));
        progressDetail_->setText(s);
      } else progressDetail_->setText(ILTR("正在连接 Apple…", "Connecting to Apple…"));
    }
  });
  tickTimer_->start();
}

SetupGuide::~SetupGuide() {
  fw_->abortOnly();
  if (prep_ && prep_->state() != QProcess::NotRunning) {
    prep_->kill();
    prep_->waitForFinished(2000);
  }
  if (prepLogFile_) { prepLogFile_->close(); delete prepLogFile_; prepLogFile_ = nullptr; }
}

QVector<SetupGuide::Step> SetupGuide::steps() const {
  return {WELCOME, DEVICE, GPU, BACKGROUND, FIRMWARE, FIRST_BOOT};
}

bool SetupGuide::installed() const {
  return QFileInfo::exists(config_.effectiveRoot() + QStringLiteral("/sbin/launchd"));
}

bool SetupGuide::storageOk(qint64& freeBytes) const {
  QString at = config_.dataDir();
  while (!at.isEmpty() && !QFileInfo(at).isDir()) {
    const QString parent = QFileInfo(at).path();
    if (parent == at) break;
    at = parent;
  }
  freeBytes = at.isEmpty() ? -1 : QStorageInfo(at).bytesAvailable();
  return installed() || freeBytes < 0 || freeBytes >= 28LL * 1000 * 1000 * 1000;
}

void SetupGuide::jumpToFirmware() {
  if (installing_) return;
  step_ = FIRMWARE;
  installError_.clear();
  render();
  if (scroll_) scroll_->verticalScrollBar()->setValue(0);
}

QString SetupGuide::partialChunksDir() const {
  return config_.installerPath() + QStringLiteral(".chunks");
}

void SetupGuide::startFlow(bool resumeFromBeginning) {
  if (resumeFromBeginning) step_ = WELCOME;
  installError_.clear();
  render();
}

void SetupGuide::goToStep(int index) {
  const QVector<Step> s = steps();
  if (index < 0 || index >= s.size() || installing_) return;
  step_ = s[index];
  installError_.clear();
  render();
  scroll_->verticalScrollBar()->setValue(0);
}

void SetupGuide::refreshStyles() {
  const bool dark = md3::darkFor(config_);
  g_scheme = md3::scheme(dark);
  const md3::Scheme& s = g_scheme;
  setStyleSheet(md3::baseRules(s) + QStringLiteral(
      "QScrollArea#guideScroll, QWidget#guideInner { background: %1; }"
      "QLabel { background: transparent; }"
      "QWidget#topBar { background: %1; border-bottom: 1px solid %2; }"
      "QWidget#bottomBar { background: %1; border-top: 1px solid %2; }"
      "QFrame#card, QFrame#dimCard { background: %3; border-radius: 20px; border: 1px solid %2; }"
      "QFrame#selCard { background: %4; border: 2px solid %5; border-radius: 20px; }"
      "QLabel#h1 { font-size: 26px; font-weight: 700; padding-bottom: 2px; }"
      "QLabel#sub, QLabel#stepLabel { color: %6; font-size: 13px; }"
      "QLabel#groupTitle { color: %6; font-size: 12px; font-weight: 600; padding-top: 4px; }"
      "QLabel#rowTitle { font-size: 16px; font-weight: 600; }"
      "QLabel#rowDetail { font-size: 13px; }"
      "QPushButton { font-size: 14px; }"
      "QPushButton#primaryBtn { background: %5; color: %7; border-radius: 20px; padding: 10px 26px; font-weight: 700; font-size: 15px; border: none; min-height: 22px; }"
      "QPushButton#primaryBtn:hover { background: %8; }"
      "QPushButton#primaryBtn:disabled { background: %9; color: %6; }"
      "QPushButton#bodyPrimary { background: %5; color: %7; border-radius: 20px; padding: 12px 20px; font-weight: 700; font-size: 15px; border: none; text-align: left; }"
      "QPushButton#bodyPrimary:hover { background: %8; }"
      "QPushButton#bodyPrimary:disabled { background: %9; color: %6; }"
      "QPushButton#bodyTonal { background: %4; color: %10; border-radius: 20px; padding: 12px 20px; font-weight: 600; font-size: 15px; border: none; text-align: left; }"
      "QPushButton#bodyTonal:hover { background: %2; }"
      "QPushButton#bodyTonal:disabled { background: %9; color: %6; }"
      "QPushButton#secondaryBtn { background: transparent; color: %11; border-radius: 20px; padding: 11px 18px; font-size: 14px; font-weight: 600; border: 1px solid %12; text-align: left; }"
      "QPushButton#secondaryBtn:hover { background: %4; }"
      "QPushButton#secondaryBtn:disabled { color: %6; border-color: %2; }"
      "QPushButton#dangerBtn { background: transparent; color: %13; border-radius: 20px; padding: 11px 18px; font-size: 14px; font-weight: 600; border: 1px solid %2; text-align: left; }"
      "QPushButton#dangerBtn:hover { background: %14; }"
      "QPushButton#linkBtn { background: transparent; color: %5; font-size: 14px; font-weight: 600; border: none; padding: 6px 10px; border-radius: 16px; }"
      "QPushButton#linkBtn:hover { background: %4; }"
      "QPushButton#linkBtn:disabled { color: %6; }")
      .arg(md3::hex(s.background), md3::hex(s.outlineVariant), md3::hex(s.surfaceContainerLow),
           md3::hex(s.surfaceContainerHigh), md3::hex(s.primary), md3::hex(s.onSurfaceVariant),
           md3::hex(s.onPrimary), md3::hex(s.primaryContainer), md3::hex(s.surfaceContainerHighest),
           md3::hex(s.onSecondaryContainer), md3::hex(s.onSurface), md3::hex(s.outline),
           md3::hex(s.error), md3::hex(s.errorContainer)));
  setAutoFillBackground(true);
  QPalette pal = palette();
  pal.setColor(QPalette::Window, s.background);
  pal.setColor(QPalette::WindowText, s.onSurface);
  setPalette(pal);
  if (scroll_ && scroll_->viewport()) {
    scroll_->viewport()->setAutoFillBackground(true);
    scroll_->viewport()->setPalette(pal);
  }
}

void SetupGuide::render() {
  titleLabel_->setText(
      step_ == WELCOME     ? ILTR("欢迎使用 iLinuxAMD", "Welcome to iLinuxAMD")
      : step_ == DEVICE    ? ILTR("设备检查", "This device")
      : step_ == GPU       ? ILTR("图形", "Graphics")
      : step_ == BACKGROUND? ILTR("后台运行", "Background")
      : step_ == FIRMWARE  ? ILTR("macOS 26 固件", "macOS 26 firmware")
                           : ILTR("首次启动", "The first start"));

  stepLabel_->setText(step_ == WELCOME ? QString() : ILTR("第 %1 步，共 %2 步").arg(steps().indexOf(step_)).arg(steps().size() - 1));
  stepLabel_->setVisible(step_ != WELCOME);
  backBtn_->setVisible(step_ != WELCOME);
  statusHint_->clear();
  progress_ = nullptr;
  progressText_ = nullptr;
  progressDetail_ = nullptr;
  logView_ = nullptr;

  while (QLayoutItem* item = bodyLayout_->takeAt(0)) {
    if (QWidget* w = item->widget()) w->deleteLater();
    delete item;
  }
  switch (step_) {
    case WELCOME: buildWelcome(bodyLayout_); break;
    case DEVICE: buildDevice(bodyLayout_); break;
    case GPU: buildGpu(bodyLayout_); break;
    case BACKGROUND: buildBackground(bodyLayout_); break;
    case FIRMWARE: buildFirmware(bodyLayout_); break;
    case FIRST_BOOT: buildFirstBoot(bodyLayout_); break;
  }
  updateChrome();
  refreshStyles();
}

void SetupGuide::updateChrome() {
  nextBtn_->setEnabled(true);
  nextBtn_->setText(ILTR("下一步", "Next"));
  if (step_ == WELCOME) nextBtn_->setText(ILTR("开始", "Start"));
  else if (step_ == FIRST_BOOT) {
    nextBtn_->setText(ILTR("启动 macOS", "Start macOS"));
    if (!installed()) { nextBtn_->setEnabled(false); statusHint_->setText(ILTR("固件还没有安装。", "Firmware is not installed yet.")); }
  } else if (step_ == FIRMWARE) {
    nextBtn_->setEnabled(installed());
    if (installed()) statusHint_->setText(ILTR("固件已安装，可以继续启动。", "Firmware is installed and ready to boot."));
  } else if (step_ == DEVICE) {
    qint64 freeB = 0;
    nextBtn_->setEnabled(probeDone_ && probePassed_ && storageOk(freeB));
    if (!probeDone_) statusHint_->setText(ILTR("正在完成处理器能力探针…"));
  }
  backBtn_->setEnabled(!installing_ && !(fw_->state() == FirmwareWorker::State::Running));
}

QFrame* SetupGuide::makeCard(const QString& groupTitle) {
  if (!groupTitle.isEmpty()) {
    auto* g = new QLabel(groupTitle, scroll_->widget());
    g->setObjectName(QStringLiteral("groupTitle"));
    bodyLayout_->addWidget(g);
  }
  auto* f = new QFrame();
  f->setObjectName(QStringLiteral("card"));
  auto* lay = new QVBoxLayout(f);
  lay->setContentsMargins(16, 6, 16, 6);
  lay->setSpacing(0);
  bodyLayout_->addWidget(f);
  return f;
}

QWidget* SetupGuide::addRowToCard(QFrame* card, const QString& title, const QString& detail, const QColor& color) {
  auto* w = new QWidget(card);
  auto* lay = new QVBoxLayout(w);
  lay->setContentsMargins(0, 9, 0, 9);
  lay->setSpacing(3);
  auto* t = new QLabel(title, w);
  t->setObjectName(QStringLiteral("rowTitle"));
  lay->addWidget(t);
  if (!detail.isEmpty()) {
    auto* d = new QLabel(detail, w);
    d->setObjectName(QStringLiteral("rowDetail"));
    d->setWordWrap(true);
    d->setStyleSheet(QStringLiteral("color: %1;").arg(color.name()));
    lay->addWidget(d);
  }
  card->layout()->addWidget(w);
  return w;
}

QWidget* SetupGuide::rowCard(const QString& title, const QString& detail, const QColor& color) {
  QFrame* c = makeCard();
  addRowToCard(c, title, detail, color);
  return c;
}

QLabel* SetupGuide::textBlock(QVBoxLayout* parent, const QString& text, int size, const QColor& color, bool bold) {
  auto* l = new QLabel(text);
  l->setWordWrap(true);
  l->setStyleSheet(QStringLiteral("color: %1; font-size: %2px;%3")
                       .arg(color.name()).arg(size).arg(bold ? "font-weight:600;" : ""));
  parent->addWidget(l);
  return l;
}

QPushButton* SetupGuide::bodyButton(const QString& text, bool primary, const std::function<void()>& onClick) {
  auto* b = new QPushButton(text);
  b->setObjectName(primary ? QStringLiteral("bodyPrimary") : QStringLiteral("secondaryBtn"));
  b->setMinimumHeight(44);
  b->setCursor(Qt::PointingHandCursor);
  connect(b, &QPushButton::clicked, this, [onClick] { if (onClick) onClick(); });
  bodyLayout_->addWidget(b);
  return b;
}

QPushButton* SetupGuide::cardButton(QFrame* card, const QString& text, const QString& role,
                                    const std::function<void()>& onClick) {
  auto* b = new QPushButton(text, card);
  b->setObjectName(role);
  b->setMinimumHeight(44);
  b->setCursor(Qt::PointingHandCursor);
  connect(b, &QPushButton::clicked, this, [onClick] { if (onClick) onClick(); });
  auto* lay = qobject_cast<QVBoxLayout*>(card->layout());
  if (lay) {
    auto* wrap = new QWidget(card);
    auto* wl = new QVBoxLayout(wrap);
    wl->setContentsMargins(0, 6, 0, 8);
    wl->setSpacing(0);
    wl->addWidget(b);
    lay->addWidget(wrap);
  }
  return b;
}

// ---------------------------------------------------------------------------
// Steps
// ---------------------------------------------------------------------------
void SetupGuide::buildWelcome(QVBoxLayout* col) {
  textBlock(col, ILTR("iLinuxAMD 在这个窗口里运行 Mac 的系统 macOS 26。",
                      "iLinuxAMD runs the Mac operating system macOS 26 inside this window."), 15, cOnSurface());
  textBlock(col, ILTR("选择要运行的系统。本发行版实现 macOS 26；其他系统在此版本中没有实现。",
                      "Choose a system to run. This release implements macOS 26; other systems are not implemented here."),
            13, cOnSurfaceVariant());

  const QString macDetail = (config_.setupDone && installed())
                                ? ILTR("MacBook Air（x86_64 桌面版） · 已安装")
                                : ILTR("MacBook Air（x86_64 桌面版） · 下载或导入系统包（约 18.4 GB）");
  auto addDev = [&](const QString& name, const QString& detail, bool chosen, bool available) {
    auto* f = new QFrame();
    f->setObjectName(chosen ? QStringLiteral("selCard") : QStringLiteral("dimCard"));
    f->setCursor(available ? Qt::ArrowCursor : Qt::ForbiddenCursor);
    auto* h = new QHBoxLayout(f);
    h->setContentsMargins(16, 12, 16, 12);
    auto* v = new QVBoxLayout();
    auto* nl = new QLabel(name, f);
    nl->setObjectName(QStringLiteral("rowTitle"));
    auto* dl = new QLabel(detail, f);
    dl->setObjectName(QStringLiteral("rowDetail"));
    dl->setWordWrap(true);
    dl->setStyleSheet(QStringLiteral("color: %1;").arg(QString(available ? "#9aa6b4" : "#6b7480").toUtf8().constData()));
    v->addWidget(nl);
    v->addWidget(dl);
    h->addLayout(v, 1);
    auto* mark = new QLabel(chosen ? QStringLiteral("✓") : QStringLiteral("—"), f);
    mark->setStyleSheet(QStringLiteral("color: %1; font-size: 18px; font-weight: bold;")
                            .arg(chosen ? "#3ddc84" : "#6b7480"));
    h->addWidget(mark);
    if (!available) {
      f->setObjectName(QStringLiteral("dimCard"));
      f->setProperty("dim", true);
    }
    bodyLayout_->addWidget(f);
  };

  addDev(QStringLiteral("macOS 26.7.3"), macDetail, true, true);
  addDev(QStringLiteral("iOS 27.2.1"), ILTR("iPhone 14 · 需下载 11 GB（本版未实现）"), false, false);
  addDev(QStringLiteral("iPadOS 27.2.1"), ILTR("iPad mini (第 6 代) · 本版未实现"), false, false);
  addDev(QStringLiteral("watchOS 27.2"), ILTR("Apple Watch Series 9 · 本版未实现"), false, false);
  addDev(QStringLiteral("tvOS 27.3"), ILTR("Apple TV 4K · 本版未实现"), false, false);

  textBlock(col, ILTR("系统包（macOS 26 的 InstallAssistant.pkg，约 18.4 GB）与软件包分开保存（放在“系统包”文件夹里）。在“macOS 26 固件”页可以点“导入系统包文件…”选择它（文件位置任意），也可以从 Apple 在线下载；只需获取一次，期间可以离开窗口做别的事。固件是 Apple 的软件，下载或使用即表示你同意按 Apple 的许可协议使用它。",
                      "The system package (macOS 26 InstallAssistant.pkg, about 18.4 GB) is kept separate from the app package. On the firmware page import a local InstallAssistant.pkg from anywhere or download it from Apple; only needed once. Firmware is Apple software subject to Apple's license."),
            13, cOnSurfaceVariant());

  QFrame* card = makeCard(ILTR("应用语言", "App language"));
  auto* w = new QWidget(card);
  auto* h = new QHBoxLayout(w);
  h->setContentsMargins(0, 8, 0, 8);
  auto* lbl = new QLabel(ILTR("iDroid 界面使用此语言；此处对应 iLinuxAMD 外壳的语言。", "Interface language of iLinuxAMD."), w);
  lbl->setObjectName(QStringLiteral("rowDetail"));
  lbl->setWordWrap(true);
  auto* combo = new QComboBox(w);
  combo->addItem(ILTR("跟随系统", "System default"), QStringLiteral("auto"));
  combo->addItem(QStringLiteral("中文"), QStringLiteral("zh"));
  combo->addItem(QStringLiteral("English"), QStringLiteral("en"));
  combo->setCurrentIndex(qMax(0, combo->findData(config_.lang)));
  connect(combo, QOverload<int>::of(&QComboBox::currentIndexChanged), this, [this, combo](int) {
    config_.lang = combo->currentData().toString();
    config_.save();
    il::setUiLang(config_.resolvedLang());
    render();
  });
  h->addWidget(lbl, 1);
  h->addWidget(combo);
  card->layout()->addWidget(w);
}

void SetupGuide::buildDevice(QVBoxLayout* col) {
  textBlock(col, ILTR("macOS 26 直接在这台设备的处理器上运行（x86_64 用户态，不做 CPU 模拟），它需要：",
                      "macOS 26 runs directly on this processor (x86_64 user space, no CPU emulation). It needs:"),
            15, cOnSurface());
  runDeviceChecks();

  const QString cpuDetail = !probeDone_
                                ? ILTR("正在检测…")
                                : (probePassed_ ? ILTR("64 位 x86_64，支持 iLinuxAMD 所需的指令与系统调用拦截\n")
                                                        + probeDetail_
                                                : ILTR("不满足运行条件：\n") + probeDetail_);
  rowCard(ILTR("处理器", "Processor"), cpuDetail,
          !probeDone_ ? cOnSurfaceVariant() : (probePassed_ ? cPrimary() : cError()));

  struct utsname un {};
  uname(&un);
  rowCard(ILTR("Linux 内核", "Linux kernel"), QString::fromLocal8Bit(un.release), cOnSurface());

  double totalGb = 0;
  QFile mf(QStringLiteral("/proc/meminfo"));
  if (mf.open(QIODevice::ReadOnly)) {
    for (const QByteArray& line : mf.readAll().split('\n')) {
      if (line.startsWith("MemTotal:")) { totalGb = line.simplified().split(' ').value(1).toDouble() / 1048576.0; break; }
    }
  }
  rowCard(ILTR("内存", "Memory"),
          totalGb >= 6 ? ILTR("支持 %1 GB，推荐 8 GB。").arg(totalGb, 0, 'f', 1)
                       : ILTR("%1 GB：建议 8 GB，内存不足时 macOS 可能较慢或被系统结束。").arg(totalGb, 0, 'f', 1),
          totalGb >= 6 ? cOnSurface() : cTertiary());

  qint64 freeB = 0;
  const bool stOk = storageOk(freeB);
  rowCard(ILTR("可用存储", "Free storage"),
          freeB >= 0 ? (installed() ? ILTR("可用 %1（固件已安装）").arg(fmtSize(freeB)) : ILTR("可用 %1（准备需要约 28 GB）").arg(fmtSize(freeB)))
                     : ILTR("无法读取可用空间"),
          stOk ? cOnSurface() : cError());

  bodyButton(ILTR("重新检测", "Check again"), false, [this] {
    if (probe_ && probe_->state() == QProcess::Running) { probe_->kill(); probe_->waitForFinished(500); probe_->deleteLater(); probe_ = nullptr; }
    probeDone_ = false;
    probePassed_ = false;
    render();
  });
}

void SetupGuide::runDeviceChecks() {
  if (probeDone_ || probe_ != nullptr) return;
  const QString p0 = ilHelper(QStringLiteral("p0probe"),
                              {QCoreApplication::applicationDirPath() + QStringLiteral("/../kernel")});
  if (p0.isEmpty()) {
    QFile f(QStringLiteral("/proc/cpuinfo"));
    const QString cpu = f.open(QIODevice::ReadOnly) ? QString::fromLatin1(f.read(32768)) : QString();
    probePassed_ = cpu.contains(QLatin1String("avx2")) && QSysInfo::currentCpuArchitecture().contains(QLatin1String("x86_64"));
    probeDetail_ = probePassed_ ? ILTR("CPU 指令集检测通过（未附 p0probe，跳过内核探针）") : ILTR("缺少 AVX2 或非 x86_64 架构");
    probeDone_ = true;
    return;
  }
  probe_ = new QProcess(this);
  auto buf = std::make_shared<QString>();
  connect(probe_, &QProcess::readyReadStandardOutput, this, [probe = probe_, buf] {
    buf->append(QString::fromLocal8Bit(probe->readAllStandardOutput()));
  });
  connect(probe_, &QProcess::errorOccurred, this, [this](QProcess::ProcessError) {
    if (probe_ && probe_->error() == QProcess::FailedToStart) {
      probeDone_ = true; probePassed_ = false; probeDetail_ = ILTR("无法启动能力探针。");
      if (step_ == DEVICE) render();
    }
  });
  QPointer<QProcess> proc(probe_);
  connect(proc.data(), QOverload<int, QProcess::ExitStatus>::of(&QProcess::finished), this,
          [this, proc, buf](int code, QProcess::ExitStatus how) {
            if (!proc) return;
            proc->deleteLater();
            probe_ = nullptr;
            probeDone_ = true;
            probePassed_ = (how == QProcess::NormalExit && code == 0);
            probeDetail_ = probePassed_
                               ? ILTR("系统能力探针全部通过（syscall user dispatch、高地址区映射、fork 等）")
                               : ILTR("探针报告部分项目未通过，macOS 可能无法启动。");
            if (!probePassed_) {
              for (const QString& line : buf->split('\n'))
                if (line.contains(QStringLiteral("fail"), Qt::CaseInsensitive) || line.contains(QStringLiteral("no"))) {
                  probeDetail_ += QStringLiteral("\n") + line.left(120);
                  if (probeDetail_.size() > 320) break;
                }
            }
            if (step_ == DEVICE) render();
          });
  proc->start(p0, {});
  QTimer::singleShot(25000, this, [this, proc] {
    if (proc && proc->state() == QProcess::Running) proc->kill();
  });
}

void SetupGuide::buildGpu(QVBoxLayout* col) {
  textBlock(col, ILTR("macOS 26 的窗口合成走真实的 Metal 合成器（通过宿主机 GPU 加速进程与系统 Vulkan 驱动），菜单栏与程序坞的 Liquid Glass 液态玻璃效果可以正常显示。",
                      "macOS 26 composites with its real Metal compositor (through the host's GPU acceleration process and the system Vulkan driver), so Liquid Glass renders correctly."),
            15, cOnSurface());
  rowCard(ILTR("绘制模式", "Rendering"), ILTR("Metal 合成 · GPU 加速（Liquid Glass）· 没有可用 Vulkan 设备时自动退回软件绘制", "Metal compositor · GPU accelerated (Liquid Glass) · falls back to software rendering when no Vulkan device is available"), cPrimary());
  QSize scr = QGuiApplication::primaryScreen() ? QGuiApplication::primaryScreen()->size() : QSize();
  rowCard(ILTR("显示屏幕", "Display"), ILTR("本机屏幕 %1 × %2 · 访客面板 %3").arg(scr.width()).arg(scr.height()).arg(config_.panel), cOnSurface());
  textBlock(col, ILTR("说明：可在 Mac 控制栏或 设置 → 显示与图形 里关闭 GPU 加速（关闭后回到软件绘制，玻璃效果会退化为平色）；图形性能取决于电脑的 Vulkan 驱动。",
                      "You can turn GPU acceleration off later in the Mac bar or Settings → Display and graphics; rendering then falls back to software and Liquid Glass loses its blur."),
            13, cOnSurfaceVariant());
}

void SetupGuide::buildBackground(QVBoxLayout* col) {
  textBlock(col, ILTR("macOS 由一百多个进程组成。iDroid 在 Android 上需要解除“幽灵进程”限制；Linux 桌面没有这个限制，但仍检查系统进程与文件句柄额度。",
                      "macOS runs more than a hundred processes. Linux has no Android phantom-process limit; we still check process and file limits."),
            15, cOnSurface());
  rlimit nproc {}, nofile {};
  getrlimit(RLIMIT_NPROC, &nproc);
  getrlimit(RLIMIT_NOFILE, &nofile);
  rowCard(ILTR("子进程数限制", "Process limit"),
          ILTR("当前软限制：%1。没有 Android 的 32 个子进程上限。")
              .arg(nproc.rlim_cur == RLIM_INFINITY ? ILTR("无限制") : QString::number(nproc.rlim_cur)), cPrimary());
  rowCard(ILTR("文件句柄限制", "Open-file limit"),
          ILTR("当前软限制：%1").arg(nofile.rlim_cur == RLIM_INFINITY ? ILTR("无限制") : QString::number(nofile.rlim_cur)),
          nofile.rlim_cur >= 1024 ? cOnSurface() : cTertiary());
  rowCard(ILTR("后台保持", "Background"), ILTR("切到其它应用时 macOS 继续运行；关闭本窗口时所有访客进程会被干净地结束，不留在后台。"), cOnSurface());
}

void SetupGuide::buildFirmware(QVBoxLayout* col) {
  const QString pkg = config_.installerPath();
  const qint64 pkgSize = QFileInfo(pkg).isFile() ? QFileInfo(pkg).size() : 0;
  const bool fwActive = fw_->state() == FirmwareWorker::State::Running || fw_->state() == FirmwareWorker::State::Paused;
  const bool importing = fwActive && fw_->mode() == FirmwareWorker::Mode::ImportLocal;

  if (installed()) {
    QFrame* done = makeCard(ILTR("系统已就绪", "System ready"));
    addRowToCard(done, ILTR("macOS 26 已在这台设备上准备完成", "macOS 26 is prepared on this device"),
                 ILTR("点右下角“下一步”进入首次启动，然后就可以启动 macOS。", "Choose Next to reach the first start, then start macOS."), cPrimary());
    addRowToCard(done, ILTR("系统目录", "System folder"), config_.effectiveRoot(), cOnSurfaceVariant());
    textBlock(col, ILTR("系统文件占用约 27 GB；可在 设置 → 存储与数据 中查看各目录占用、清理未完成的安装或删除已准备系统。",
                        "The prepared system takes about 27 GB; manage it in Settings → Storage and data."),
              13, cOnSurfaceVariant());
    return;
  }

  if (installError_.size()) {
    textBlock(col, ILTR("准备失败：%1", "Preparation failed: %1").arg(installError_), 14, cError(), true);
  }

  if (installing_) {
    // Preparing root on this device (iDroid's FirmwareInstall stage on the FIRMWARE page)
    QFrame* c = makeCard();
    addRowToCard(c, ILTR("正在准备 macOS 26 系统", "Preparing the macOS 26 system"),
                 ILTR("系统包已就绪，接下来在这台设备上解包并准备，需要几分钟。期间不要关闭窗口。",
                      "The package is ready; unpacking and preparing it on this device takes a few minutes. Keep this window open."),
                 cPrimary());
    progress_ = new QProgressBar();
    progress_->setRange(0, 0);
    progress_->setMinimumHeight(10);
    progress_->setTextVisible(false);
    bodyLayout_->addWidget(progress_);
    progressText_ = new QLabel(cleaningPartRoot_ ? ILTR("正在清理未完成的准备文件…") : installStep_);
    progressText_->setStyleSheet(QStringLiteral("font-size:15px;font-weight:600;"));
    bodyLayout_->addWidget(progressText_);
    progressDetail_ = new QLabel(ILTR("正在估算剩余时间…"));
    progressDetail_->setStyleSheet(QStringLiteral("color:%1;font-size:13px;").arg(md3::hex(cOnSurfaceVariant())));
    bodyLayout_->addWidget(progressDetail_);
    bodyButton(ILTR("停止准备", "Stop preparing"), false, [this] {
      const auto r = QMessageBox::question(this, windowTitle(), ILTR("确定要停止准备吗？未解包完成的部分会被清理，下次可以重新开始。"));
      if (r == QMessageBox::Yes) stopPrepare();
    });
    logView_ = new QPlainTextEdit();
    logView_->setReadOnly(true);
    logView_->setMaximumBlockCount(2000);
    logView_->setFixedHeight(130);
    if (!installLogCached_.isEmpty()) logView_->setPlainText(installLogCached_);
    bodyLayout_->addWidget(logView_);
    return;
  }

  if (fwActive) {
    QFrame* c = makeCard();
    if (importing) {
      addRowToCard(c, ILTR("正在导入系统包", "Importing system package"),
                   ILTR("系统会先核对大小与 SHA-256，再复制到应用自己的数据目录：%1").arg(pkg),
                   cOnSurfaceVariant());
    } else {
      addRowToCard(c, ILTR("正在从 Apple 下载系统包", "Downloading system package from Apple"),
                   ILTR("支持暂停与断点续传；已下载部分会在下次继续使用。", "Pause and resume are supported."),
                   cOnSurfaceVariant());
    }
    progress_ = new QProgressBar();
    progress_->setMinimumHeight(10);
    progress_->setTextVisible(false);
    bodyLayout_->addWidget(progress_);
    progressText_ = new QLabel();
    progressText_->setStyleSheet(QStringLiteral("font-size:15px;font-weight:600;"));
    bodyLayout_->addWidget(progressText_);
    progressDetail_ = new QLabel();
    progressDetail_->setStyleSheet(QStringLiteral("color:%1;font-size:13px;").arg(md3::hex(cOnSurfaceVariant())));
    bodyLayout_->addWidget(progressDetail_);
    progress_->setRange(0, fw_->totalBytes() > 0 ? 1000 : 0);
    if (fw_->totalBytes() > 0) progress_->setValue(static_cast<int>(fw_->doneBytes() * 1000 / fw_->totalBytes()));
    progressText_->setText(QStringLiteral("%1 / %2").arg(fmtSize(fw_->doneBytes()), fmtSize(fw_->totalBytes())));
    progressDetail_->setText(importing ? ILTR("正在校验并复制到应用数据目录…")
                                       : (fw_->state() == FirmwareWorker::State::Paused ? ILTR("已暂停") : ILTR("正在从 Apple 下载…")));

    if (importing) {
      bodyButton(ILTR("取消导入", "Cancel import"), false, [this] {
        const auto r = QMessageBox::question(this, windowTitle(), ILTR("取消导入？已复制的临时文件会被删除。"));
        if (r == QMessageBox::Yes) { fw_->cancel(); render(); }
      });
      return;
    }

    QFrame* settingsCard = makeCard(ILTR("下载设置", "Download"));
    auto* w = new QWidget(settingsCard);
    auto* h = new QHBoxLayout(w);
    h->setContentsMargins(0, 6, 0, 6);
    auto* lbl = new QLabel(ILTR("固件下载连接数", "Firmware download connections"));
    lbl->setObjectName(QStringLiteral("rowDetail"));
    auto* cb = new QComboBox(w);
    for (int n : {1, 2, 4, 6, 8, 12, 16}) cb->addItem(QString::number(n) + ILTR(" 个连接", " connections"), n);
    cb->setCurrentIndex(qMax(0, cb->findData(config_.downloadConnections)));
    cb->setEnabled(fw_->state() != FirmwareWorker::State::Running);
    connect(cb, QOverload<int>::of(&QComboBox::currentIndexChanged), this, [this, cb](int) {
      config_.downloadConnections = cb->currentData().toInt();
      config_.save();
    });
    h->addWidget(lbl, 1);
    h->addWidget(cb);
    settingsCard->layout()->addWidget(w);
    textBlock(col, ILTR("Apple 的服务器会给每个连接限速，因此同时下载多个范围；连接少更省带宽。此设置下次下载时生效。",
                        "Apple's servers limit each connection, so several ranges are fetched at once."), 13, cOnSurfaceVariant());

    if (fw_->state() == FirmwareWorker::State::Paused) {
      bodyButton(ILTR("继续下载", "Resume download"), true, [this] { fw_->resume(); render(); });
      bodyButton(ILTR("取消下载", "Cancel download"), false, [this] {
        const auto r = QMessageBox::question(this, windowTitle(), ILTR("取消下载？已下载的部分会被删除，下次从头开始。"));
        if (r == QMessageBox::Yes) { fw_->cancel(); render(); }
      });
    } else {
      bodyButton(ILTR("暂停", "Pause"), true, [this] { fw_->pause(); render(); });
    }
    return;
  }

  if (pkgSize > 0) {
    QFrame* c = makeCard(ILTR("系统包已就绪", "System package ready"));
    addRowToCard(c, ILTR("macOS 26.7.3（25G342）系统包", "macOS 26.7.3 (25G342) package"),
                 ILTR("已校验并保存在应用数据目录。", "Verified and stored in the app's data folder."), cPrimary());
    addRowToCard(c, ILTR("文件位置", "File"), pkg, cOnSurfaceVariant());
    addRowToCard(c, ILTR("占用空间", "Size"),
                 ILTR("%1 · 准备系统还需要约 28 GB 可用空间", "%1 · preparing needs about 28 GB free").arg(fmtSize(pkgSize)),
                 cOnSurfaceVariant());
    cardButton(c, ILTR("开始准备 macOS 26", "Prepare macOS 26"), QStringLiteral("bodyPrimary"), [this] { startPrepare(); });
    bodyButton(ILTR("导入其它系统包…", "Import another system package…"), false, [this] { startLocalImport(); });
    bodyButton(ILTR("删除系统包", "Delete system package"), false, [this] { deleteInstaller(); });
    textBlock(col, ILTR("系统包文件会保留在应用数据目录，方便以后重新准备；可在 设置 → 存储与数据 中查看占用或删除。",
                        "The package stays in the app's data folder for later; manage or remove it in Settings → Storage and data."),
              13, cOnSurfaceVariant());
    return;
  }

  // Nothing stored yet: explain the two ways to get the system package.
  textBlock(col, ILTR("适用于%1的 macOS %2（%3）。系统包是 Apple 的 InstallAssistant.pkg，共约 18.4 GB，只需获取一次：",
                      "macOS %2 (%3) for %1. The system package is Apple's InstallAssistant.pkg, about 18.4 GB, needed once:")
                     .arg(QString::fromUtf8(il::kMacOSDevice), QString::fromUtf8(il::kMacOSVersion),
                          QString::fromUtf8(il::kMacOSBuild)),
            15, cOnSurface());

  QFrame* hint = makeCard(ILTR("系统包文件与软件包分开", "System package is a separate file"));
  addRowToCard(hint, ILTR("已有 InstallAssistant.pkg？", "Already have InstallAssistant.pkg?"),
               ILTR("配套的 InstallAssistant.pkg 放在交付目录的“系统包”文件夹里（或电脑其它位置）。选下面的方式二导入即可，文件放在任何位置都可以。",
                    "The matching InstallAssistant.pkg sits in the 系统包 folder of the delivery folder (or anywhere on your computer). Choose Option 2 below — it may live anywhere."),
               cPrimary());

  // Option 1: download from Apple
  QFrame* dl = makeCard(ILTR("方式一：从 Apple 下载", "Option 1: download from Apple"));
  qint64 partial = 0;
  const QDir cd(partialChunksDir());
  for (const QString& name : cd.entryList(QStringList{QStringLiteral("part_*.bin")}, QDir::Files))
    partial += QFileInfo(cd.filePath(name)).size();
  addRowToCard(dl, ILTR("从 Apple 服务器下载系统包", "Download the system package from Apple"),
               partial > 0 ? ILTR("上次已下载 %1，可以继续。需要联网，支持暂停与断点续传。",
                                  "Downloaded %1 so far; you can resume. Needs internet; pause and resume supported.").arg(fmtSize(partial))
                           : ILTR("约 18.4 GB · 需要联网 · 支持暂停与断点续传。", "About 18.4 GB · needs internet · pause and resume supported."),
               cOnSurfaceVariant());
  {
    auto* w = new QWidget(dl);
    auto* h = new QHBoxLayout(w);
    h->setContentsMargins(0, 4, 0, 8);
    auto* lbl = new QLabel(ILTR("下载连接数", "Connections"), w);
    lbl->setObjectName(QStringLiteral("rowDetail"));
    auto* cb = new QComboBox(w);
    for (int n : {1, 2, 4, 6, 8, 12, 16}) cb->addItem(QString::number(n) + ILTR(" 个连接", " connections"), n);
    cb->setCurrentIndex(qMax(0, cb->findData(config_.downloadConnections)));
    connect(cb, QOverload<int>::of(&QComboBox::currentIndexChanged), this, [this, cb](int) {
      config_.downloadConnections = cb->currentData().toInt();
      config_.save();
    });
    h->addWidget(lbl, 1);
    h->addWidget(cb);
    dl->layout()->addWidget(w);
  }
  cardButton(dl, partial > 0 ? ILTR("继续下载（约 18.4 GB）", "Resume download (about 18.4 GB)")
                             : ILTR("从 Apple 下载（约 18.4 GB）", "Download from Apple (about 18.4 GB)"),
             QStringLiteral("bodyTonal"), [this] { startDownload(); });

  // Option 2: import a local file through the system file chooser
  QFrame* imp = makeCard(ILTR("方式二：导入系统包文件", "Option 2: import a system package"));
  addRowToCard(imp, ILTR("选择已有的 InstallAssistant.pkg", "Choose an existing InstallAssistant.pkg"),
               ILTR("会打开系统的文件选择窗口，文件放在任何位置都可以；应用先核对大小与 SHA-256，再复制一份到自己的数据目录（约 18.4 GB）。",
                    "Opens the desktop's file chooser; the file may be anywhere. Its size and SHA-256 are verified before it is copied into the app's own data folder."),
               cOnSurfaceVariant());
  cardButton(imp, ILTR("导入系统包文件…", "Import system package…"),
             QStringLiteral("bodyPrimary"), [this] { startLocalImport(); });

  // Storage location and free space
  QFrame* st = makeCard(ILTR("存储位置", "Storage"));
  addRowToCard(st, ILTR("系统包保存位置", "Package location"), config_.installerPath(), cOnSurfaceVariant());
  qint64 freeB = 0;
  const bool enough = storageOk(freeB);
  addRowToCard(st, ILTR("可用空间", "Free space"),
               freeB >= 0 ? (enough ? ILTR("可用 %1 · 准备系统需要约 28 GB", "%1 available · preparing needs about 28 GB").arg(fmtSize(freeB))
                                    : ILTR("可用 %1 · 空间不足，需要约 28 GB，请先清理磁盘", "%1 available · not enough, about 28 GB needed").arg(fmtSize(freeB)))
                          : ILTR("无法获取可用空间", "Cannot read free space"),
               enough ? cOnSurfaceVariant() : cError());
  textBlock(col, ILTR("固件是 Apple 的软件；下载、导入或使用即表示你同意按 Apple 的许可协议使用它。",
                      "Firmware is Apple software; downloading, importing or using it means you agree to use it under Apple's license."),
            13, cOnSurfaceVariant());
}

void SetupGuide::buildFirstBoot(QVBoxLayout* col) {
  textBlock(col,
            ILTR("macOS 的首次启动会进入桌面会话并初始化桌面环境，<b>大约需要一到几分钟</b>，以后启动会更快。"
                 "<br><br>• 启动时先看到 Apple 标志与进度条，随后直接进入 macOS 桌面（访达、程序坞、菜单栏）。"
                 "<br>• 本发行版由会话组件直接打开 <b>darwin</b> 用户的桌面会话，不经过加密登录窗口；macOS 内如弹出“钥匙串”或管理员授权密码框，密码是 <b>darwin</b>。"
                 "<br>• 屏幕顶部中央的<b>拉柄</b>可展开 Mac 控制栏：调整分辨率、交换 Alt ↔ Cmd、自然滚动与全屏。"
                 "<br>• 键盘 Meta/Win 键默认作为 Command (⌘)、Alt 作为 Option (⌥)；如按键被 GNOME 快捷键占用，可在 Mac 控制栏开启“交换 Alt ↔ Cmd”。"
                 "<br>• 拖入文件到窗口会复制到访达桌面；拖入 .dmg / .xip 会尝试自动安装其中的应用。"
                 "<br>• 保持 iLinuxAMD 窗口打开；切到其它窗口时 macOS 仍在后台运行。",
                 "The first start of macOS opens the desktop session. The account darwin is signed in automatically; the password for keychain or admin prompts is <b>darwin</b>. "
                 "Use the top handle for Mac bar settings and shortcuts."),
            14, cOnSurface());
  if (QLabel* l = qobject_cast<QLabel*>(col->itemAt(0)->widget())) l->setTextFormat(Qt::RichText);
}

// ---------------------------------------------------------------------------
// Actions
// ---------------------------------------------------------------------------
void SetupGuide::startDownload() {
  installError_.clear();
  installLogCached_.clear();
  qint64 freeB = 0;
  if (!storageOk(freeB)) {
    installError_ = ILTR("可用存储空间不足：准备系统需要约 28 GB，当前仅剩 %1。请清理空间后再试。",
                         "Not enough free storage: preparing needs about 28 GB, only %1 left.").arg(fmtSize(freeB));
    render();
    return;
  }
  QDir().mkpath(config_.effectiveFirmwareFolder());
  fw_->startDownload(il::kInstallerUrl, config_.installerPath(), il::kInstallerSize, config_.downloadConnections, 80);
  render();
}

void SetupGuide::startLocalImport() {
  const QString f = il::pickFileNative(this, ILTR("选择 macOS 26 系统包（InstallAssistant.pkg）",
                                                   "Choose the macOS 26 system package (InstallAssistant.pkg)"),
                                       QStringLiteral("InstallAssistant"), {QStringLiteral("*.pkg")});
  if (f.isEmpty()) return;
  installError_.clear();
  installLogCached_.clear();
  const QFileInfo fi(f);
  if (!fi.isFile()) {
    installError_ = ILTR("选择的文件不存在或无法读取。", "The selected file does not exist or cannot be read.");
    render();
    return;
  }
  if (fi.size() != il::kInstallerSize) {
    installError_ = ILTR("所选文件是“%1”（%2），大小与 macOS %3 系统包 InstallAssistant.pkg（%4）不一致。请选择正确的系统包文件。",
                         "The selected file “%1” (%2) does not match the macOS %3 InstallAssistant.pkg (%4). Choose the right package file.")
                        .arg(fi.fileName(), fmtSize(fi.size()), QString::fromUtf8(il::kMacOSVersionText),
                             fmtSize(il::kInstallerSize));
    render();
    return;
  }
  qint64 freeB = 0;
  if (!storageOk(freeB)) {
    installError_ = ILTR("可用存储空间不足：复制系统包并准备系统需要约 28 GB，当前仅剩 %1。请清理空间后再试。",
                         "Not enough free storage: importing and preparing needs about 28 GB, only %1 left.").arg(fmtSize(freeB));
    render();
    return;
  }
  QDir().mkpath(config_.effectiveFirmwareFolder());
  fw_->importLocalFile(f, config_.installerPath(), QString::fromLatin1(il::kInstallerSha256));
  render();
}

void SetupGuide::deleteInstaller() {
  const auto r = QMessageBox::question(this, windowTitle(),
                                       ILTR("删除已保存的系统包以释放约 18.4 GB 空间？再次准备时需要重新下载或导入系统包。",
                                            "Delete the saved system package to free about 18.4 GB? You will need to download or import it again."));
  if (r != QMessageBox::Yes) return;
  const QString pkg = config_.installerPath();
  fw_->abortOnly();
  std::thread([pkg] {
    QFile::remove(pkg);
    QFile::remove(pkg + QStringLiteral(".part"));
    QFile::remove(pkg + QStringLiteral(".assembling"));
  }).detach();
  installError_.clear();
  if (step_ == FIRMWARE) render();
}

void SetupGuide::startPrepare() {
  if (installing_ || prep_ != nullptr) return;
  const QString pkg = config_.installerPath();
  if (!QFileInfo(pkg).isFile()) {
    installError_ = ILTR("固件安装包不存在，请先下载或选择本地安装包。");
    render();
    return;
  }
  const QString fwprep = ilHelper(QStringLiteral("fwprep"), {QCoreApplication::applicationDirPath() + QStringLiteral("/../host")});
  const QString session = ilHelper(QStringLiteral("apfelkern-session"),
                                   {QCoreApplication::applicationDirPath() + QStringLiteral("/../guest-session")});
  if (fwprep.isEmpty() || session.isEmpty()) {
    installError_ = ILTR("缺少准备工具（fwprep 或会话程序）。请确认安装包完整。");
    render();
    return;
  }

  const QString partRoot = config_.effectiveRoot() + QStringLiteral(".part");
  installing_ = true;
  cleaningPartRoot_ = true;
  installError_.clear();
  installLogCached_.clear();
  installStageKey_.clear();
  installStep_ = ILTR("正在准备…");
  installDetail_.clear();
  render();

  QPointer<SetupGuide> guard(this);
  std::thread([guard, partRoot, fwprep, session, pkg] {
    namespace fs = std::filesystem;
    std::error_code ec;
    const fs::path top(partRoot.toStdString());
    if (fs::exists(fs::symlink_status(top, ec))) fs::remove_all(top, ec);
    if (!guard) return;
    QMetaObject::invokeMethod(guard.data(), [guard, partRoot, fwprep, session, pkg] {
      if (!guard || !guard->installing_) return;
      guard->cleaningPartRoot_ = false;
      QDir().mkpath(QFileInfo(partRoot).absolutePath());
      QDir().mkpath(guard->config_.dataDir() + QStringLiteral("/logs"));
      guard->prepLogFile_ = new QFile(guard->config_.dataDir() + QStringLiteral("/logs/prepare.log"));
      if (guard->prepLogFile_->open(QIODevice::WriteOnly | QIODevice::Append)) {
        guard->prepLogFile_->write(QStringLiteral("=== %1 fwprep intel ===\n")
                                       .arg(QDateTime::currentDateTime().toString(Qt::ISODate)).toUtf8());
      }
      guard->prepErrors_.clear();
      guard->prepLine_.clear();
      guard->prepClock_->start();
      guard->prep_ = new QProcess(guard);
      guard->prep_->setProcessChannelMode(QProcess::SeparateChannels);

      connect(guard->prep_, &QProcess::readyReadStandardOutput, guard.data(), [guard] {
        if (!guard || !guard->prep_) return;
        guard->prepLine_ += guard->prep_->readAllStandardOutput();
        for (;;) {
          const int nl = guard->prepLine_.indexOf('\n');
          if (nl < 0) break;
          const QString line = QString::fromLocal8Bit(guard->prepLine_.left(nl)).trimmed();
          guard->prepLine_.remove(0, nl + 1);
          const QStringList w = line.split(' ', Qt::SkipEmptyParts);
          if (w.size() == 2 && w[0] == QLatin1String("step")) {
            guard->installStageKey_ = w[1];
            guard->installStep_ = prepStepText(w[1]);
            guard->installDetail_.clear();
            if (guard->progress_) guard->progress_->setRange(0, 0);
          } else if (w.size() == 3 && w[0] == QLatin1String("progress")) {
            const qint64 a = w[1].toLongLong(), b = w[2].toLongLong();
            if (guard->installStageKey_ == QLatin1String("system") || b <= 0) {
              guard->installDetail_ = ILTR("已处理 %1（%2 个文件）").arg(fmtSize(a)).arg(b);
              if (guard->progress_) { guard->progress_->setRange(0, 0); }
            } else {
              guard->installDetail_ = ILTR("%1 / %2").arg(fmtSize(a), fmtSize(b));
              if (guard->progress_) {
                guard->progress_->setRange(0, 1000);
                guard->progress_->setValue(static_cast<int>(qBound(qint64(0), a * 1000 / b, qint64(1000))));
              }
            }
          } else if (!line.isEmpty()) {
            guard->installDetail_ = line.left(160);
          }
          if (guard->progressText_) guard->progressText_->setText(guard->installStep_);
        }
      });
      connect(guard->prep_, &QProcess::readyReadStandardError, guard.data(), [guard] {
        if (!guard || !guard->prep_) return;
        const QByteArray data = guard->prep_->readAllStandardError();
        guard->prepErrors_ = (guard->prepErrors_ + QString::fromLocal8Bit(data)).right(4000);
        if (guard->prepLogFile_ && guard->prepLogFile_->isOpen()) guard->prepLogFile_->write(data);
        guard->installLogCached_ = (guard->installLogCached_ + QString::fromLocal8Bit(data)).right(16000);
        if (guard->logView_) guard->logView_->appendPlainText(QString::fromLocal8Bit(data).trimmed());
      });
      connect(guard->prep_, QOverload<int, QProcess::ExitStatus>::of(&QProcess::finished), guard.data(),
              [guard, partRoot](int code, QProcess::ExitStatus how) {
                if (guard) guard->finishPrepTool(code, how, partRoot);
              });
      guard->prep_->start(fwprep, {QStringLiteral("intel"), QStringLiteral("-root"), partRoot,
                                   QStringLiteral("-session"), session, pkg});
    }, Qt::QueuedConnection);
  }).detach();
}

void SetupGuide::finishPrepTool(int code, QProcess::ExitStatus how, const QString& partRoot) {
  installing_ = false;
  cleaningPartRoot_ = false;
  if (prepLogFile_) { prepLogFile_->close(); delete prepLogFile_; prepLogFile_ = nullptr; }
  QProcess* p = prep_;
  prep_ = nullptr;
  if (p) { p->disconnect(this); p->deleteLater(); }

  const QString rootFinal = config_.effectiveRoot();
  if (how == QProcess::NormalExit && code == 0 && !QFileInfo(rootFinal).exists()) {
    QDir().mkpath(QFileInfo(rootFinal).absolutePath());
    if (QFile::rename(partRoot, rootFinal) || QDir().rename(partRoot, rootFinal)) {
      installError_.clear();
      il::ensureGpuBundle(rootFinal);  // the guest's Metal plugin, for true GPU compositing
    } else {
      installError_ = ILTR("无法把准备好的系统目录移动到目标位置（请检查磁盘空间和文件权限）。");
    }
  } else if (!QFileInfo(rootFinal).exists()) {
    const QString why = prepErrors_.trimmed().isEmpty() ? ILTR("fwprep 异常退出。") : prepErrors_.trimmed().right(500);
    installError_ = why;
    removeTreeAsync(partRoot);
  }
  render();
}

void SetupGuide::stopPrepare() {
  if (prep_ && prep_->state() != QProcess::NotRunning) {
    prep_->disconnect(this);
    prep_->kill();
    prep_->waitForFinished(3000);
    prep_->deleteLater();
  }
  prep_ = nullptr;
  installing_ = false;
  cleaningPartRoot_ = false;
  if (prepLogFile_) { prepLogFile_->close(); delete prepLogFile_; prepLogFile_ = nullptr; }
  removeTreeAsync(config_.effectiveRoot() + QStringLiteral(".part"));
  render();
}
