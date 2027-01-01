// SPDX-License-Identifier: GPL-3.0-or-later
#include "MacSettingsDialog.h"

#include <QCheckBox>
#include <QColor>
#include <QIcon>
#include <QPixmap>
#include <QTextStream>
#include <QStringConverter>
#include <QComboBox>
#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileDialog>
#include <QFrame>
#include <QHBoxLayout>
#include <QInputDialog>
#include <QLabel>
#include <QLineEdit>
#include <QListWidget>
#include <QMessageBox>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QPainter>
#include <QImage>
#include <QRegularExpression>
#include <QScrollArea>
#include <QStorageInfo>
#include <QScrollBar>
#include <QStyle>
#include <QTimer>
#include <QUrl>
#include <QVBoxLayout>

#include <gnu/libc-version.h>

#include "Edition.h"
#include "GuestLocale.h"
#include "NetworkCheck.h"
#include "panel_modes.h"
#include "FirmwareInfo.h"
#include "Md3.h"

#include <QPointer>
#include <memory>
#include <filesystem>
#include <thread>

namespace {

QIcon monoIcon(const QIcon& src) {
  if (src.isNull()) return src;
  QPixmap pm = src.pixmap(22, 22);
  QImage img = pm.toImage().convertToFormat(QImage::Format_Grayscale8);
  QPainter painter(&img);
  painter.end();
  return QIcon(QPixmap::fromImage(img));
}

QString fmtSize(qint64 b) {
  if (b <= 0) return QStringLiteral("0 MB");
  const double gb = b / 1e9;
  if (gb >= 1.0) return QString::number(gb, 'f', 1) + QStringLiteral(" GB");
  return QString::number(b / 1e6, 'f', 0) + QStringLiteral(" MB");
}

void asyncDirSize(const QString& path, QObject* context, const std::function<void(bool ok, qint64 bytes)>& cb) {
  QPointer<QObject> guard(context);
  std::thread([path, cb, guard, context] {
    namespace fs = std::filesystem;
    qint64 total = 0;
    bool ok = true;
    std::error_code ec;
    const fs::path top(path.toStdString());
    if (!fs::exists(top, ec)) {
      total = 0;
    } else if (fs::is_regular_file(top, ec)) {
      total = static_cast<qint64>(fs::file_size(top, ec));
    } else {
      for (auto it = fs::recursive_directory_iterator(top, fs::directory_options::skip_permission_denied, ec);
           !ec && it != fs::recursive_directory_iterator(); it.increment(ec)) {
        std::error_code ignored;
        if (it->is_regular_file(ignored)) total += static_cast<qint64>(it->file_size(ignored));
      }
      ok = !ec;
    }
    if (context && cb) {
      QMetaObject::invokeMethod(context, [cb, ok, total, guard] {
        if (!guard || !cb) return;
        cb(ok, total);
      }, Qt::QueuedConnection);
    }
  }).detach();
}

void removePathAsync(const QString& path, QObject* context, const std::function<void()>& after) {
  QPointer<QObject> guard(context);
  std::thread([path, after, guard, context] {
    namespace fs = std::filesystem;
    std::error_code ec;
    fs::remove_all(fs::path(path.toStdString()), ec);
    if (context && after) {
      QMetaObject::invokeMethod(context, [after, guard] {
        if (!guard || !after) return;
        after();
      }, Qt::QueuedConnection);
    }
  }).detach();
}

class RowFrame : public QFrame {
 public:
  RowFrame(std::function<void()> cb, bool red, QWidget* parent = nullptr)
      : QFrame(parent), cb_(std::move(cb)) {
    setProperty("redrow", red);
    if (cb_) setCursor(Qt::PointingHandCursor);
  }
 protected:
  void mouseReleaseEvent(QMouseEvent* e) override {
    if (cb_ && rect().contains(e->pos()) && e->button() == Qt::LeftButton) cb_();
    QFrame::mouseReleaseEvent(e);
  }
 private:
  std::function<void()> cb_;
};

}  // namespace

MacSettingsDialog::MacSettingsDialog(HostConfig& config, QWidget* parent)
    : QDialog(parent), config_(config) {
  setWindowTitle(ILTR("设置", "Settings"));
  setMinimumSize(820, 580);
  resize(860, 620);
  setModal(true);

  buildChrome();
  refreshStyles();
  renderCategoryButtons();
  renderCategory(PageDevice);

  refreshTimer_ = new QTimer(this);
  refreshTimer_->setInterval(2000);
  connect(refreshTimer_, &QTimer::timeout, this, [this] {
    if (!isVisible() || currentPage_ != PageSupport || !search_->text().isEmpty()) return;
    if (processList_ && guestProcessSummary) {
      const int scrollVal = processList_->verticalScrollBar()->value();
      processList_->clear();
      const QStringList items = guestProcessSummary();
      processList_->addItems(items.isEmpty() ? QStringList{ILTR("（macOS 当前未运行）")} : items);
      processList_->verticalScrollBar()->setValue(scrollVal);
    }
    if (logView_ && kernelLogTail) {
      const int pos = logView_->verticalScrollBar()->value();
      logView_->setPlainText(kernelLogTail().right(40000));
      logView_->verticalScrollBar()->setValue(pos);
    }
  });
  refreshTimer_->start();
}

MacSettingsDialog::~MacSettingsDialog() = default;

void MacSettingsDialog::buildChrome() {
  auto* root = new QHBoxLayout(this);
  root->setContentsMargins(0, 0, 0, 0);
  root->setSpacing(0);

  // Left column: search bar + category list + version
  auto* side = new QWidget(this);
  side->setObjectName(QStringLiteral("sidePane"));
  side->setFixedWidth(236);
  auto* sideLay = new QVBoxLayout(side);
  sideLay->setContentsMargins(14, 16, 14, 14);
  sideLay->setSpacing(10);

  search_ = new QLineEdit(side);
  search_->setPlaceholderText(ILTR("搜索设置项", "Search settings"));
  search_->setClearButtonEnabled(true);
  search_->setFixedHeight(34);
  connect(search_, &QLineEdit::textChanged, this, [this](const QString&) { renderCategoryButtons(); renderRight(); });
  sideLay->addWidget(search_);

  auto* catBox = new QFrame(side);
  catBox->setObjectName(QStringLiteral("catBox"));
  auto* catLay = new QVBoxLayout(catBox);
  catLay->setContentsMargins(6, 6, 6, 6);
  catLay->setSpacing(2);
  catLay->setProperty("catLay", true);

  struct CatInfo { QString name; const char* icon; Page page; };
  const QVector<CatInfo> cats = {
      {ILTR("设备", "Device"), "SP_DesktopIcon", PageDevice},
      {ILTR("显示与图形", "Display and graphics"), "SP_ComputerIcon", PageDisplay},
      {ILTR("导航与输入", "Navigation and input"), "SP_ArrowUp", PageControls},
      {ILTR("应用与文件", "Apps and files"), "SP_DirOpenIcon", PageApps},
      {ILTR("存储与数据", "Storage and data"), "SP_DriveHDIcon", PageStorage},
      {ILTR("语言", "Language"), "SP_FileDialogInfoView", PageLanguage},
      {ILTR("硬件与权限", "Hardware and permissions"), "SP_VistaShield", PageHardware},
      {ILTR("反馈与诊断", "Feedback and diagnostics"), "SP_FileDialogDetailedView", PageSupport},
      {ILTR("关于与更新", "About and updates"), "SP_MessageBoxInformation", PageAbout},
  };
  for (const auto& c : cats) {
    auto* b = new QPushButton(c.name, catBox);
    b->setProperty("pageIdx", static_cast<int>(c.page));
    b->setObjectName(QStringLiteral("catBtn"));
    b->setCursor(Qt::PointingHandCursor);
    // Monochrome standard icons
    QStyle::StandardPixmap pix = QStyle::SP_FileIcon;
    if (c.page == PageDevice) pix = QStyle::SP_ComputerIcon;
    else if (c.page == PageDisplay) pix = QStyle::SP_DesktopIcon;
    else if (c.page == PageControls) pix = QStyle::SP_ArrowRight;
    else if (c.page == PageApps) pix = QStyle::SP_DirIcon;
    else if (c.page == PageStorage) pix = QStyle::SP_DriveHDIcon;
    else if (c.page == PageLanguage) pix = QStyle::SP_FileDialogInfoView;
    else if (c.page == PageHardware) pix = QStyle::SP_FileDialogContentsView;
    else if (c.page == PageSupport) pix = QStyle::SP_FileDialogDetailedView;
    else if (c.page == PageAbout) pix = QStyle::SP_MessageBoxInformation;
    b->setIcon(monoIcon(style()->standardIcon(pix)));
    connect(b, &QPushButton::clicked, this, [this, c] {
      search_->blockSignals(true);
      search_->clear();
      search_->blockSignals(false);
      renderCategory(c.page);
    });
    catLay->addWidget(b);
  }
  sideLay->addWidget(catBox);
  sideLay->addStretch(1);

  auto* ver = new QLabel(ILTR("版本 v%1", "Version v%1").arg(il::kVersion), side);
  ver->setObjectName(QStringLiteral("sub"));
  sideLay->addWidget(ver);
  root->addWidget(side);

  // Right pane: single scrolling column
  auto* right = new QScrollArea(this);
  right->setWidgetResizable(true);
  right->setFrameShape(QFrame::NoFrame);
  right->setObjectName(QStringLiteral("rightScroll"));
  auto* content = new QWidget(right);
  content->setObjectName(QStringLiteral("rightContent"));
  auto* outer = new QVBoxLayout(content);
  outer->setContentsMargins(26, 20, 26, 26);
  outer->setSpacing(12);
  catTitle_ = new QLabel(content);
  catTitle_->setObjectName(QStringLiteral("pageTitle"));
  outer->addWidget(catTitle_);
  auto* pageHolder = new QWidget(content);
  pageLayout_ = new QVBoxLayout(pageHolder);
  pageLayout_->setContentsMargins(0, 0, 0, 0);
  pageLayout_->setSpacing(10);
  outer->addWidget(pageHolder);
  outer->addStretch(1);
  right->setWidget(content);
  root->addWidget(right, 1);
}

void MacSettingsDialog::refreshStyles() {
  const bool dark = md3::darkFor(config_);
  const md3::Scheme s = md3::scheme(dark);
  setStyleSheet(md3::baseRules(s) + QStringLiteral(
      "QDialog { background: %1; color: %2; }"
      "QWidget#sidePane { background: %3; border-right: 1px solid %4; }"
      "QScrollArea#rightScroll, QWidget#rightContent { background: %1; }"
      "QFrame#catBox { background: %5; border-radius: 20px; border: 1px solid %4; }"
      "QPushButton#catBtn { text-align: left; padding: 10px 12px; border-radius: 18px; border: none; background: transparent; color: %2; font-size: 14px; }"
      "QPushButton#catBtn:hover { background: %4; }"
      "QPushButton#catBtn[active=\"true\"] { background: %6; color: %7; font-weight: 700; }"
      "QLabel#pageTitle { font-size: 24px; font-weight: 700; padding-bottom: 4px; }"
      "QLabel#sub { color: %8; font-size: 12px; }"
      "QLabel#groupTitle { color: %8; font-size: 12px; font-weight: 600; padding-top: 4px; }"
      "QFrame#groupBox { background: %5; border: 1px solid %4; border-radius: 20px; }"
      "QFrame#rowFrame { background: transparent; border-radius: 14px; }"
      "QFrame#rowFrame[clickable=\"true\"]:hover { background: %4; }"
      "QPushButton#actBtn { background: %9; color: %2; border: 1px solid %4; border-radius: 14px; padding: 8px 14px; text-align: left; }"
      "QPushButton#actBtn:hover { border-color: %6; }")
      .arg(md3::hex(s.background), md3::hex(s.onSurface), md3::hex(s.surfaceContainer), md3::hex(s.surfaceContainerHigh),
           md3::hex(s.surfaceContainerLow), md3::hex(s.secondaryContainer), md3::hex(s.onSecondaryContainer),
           md3::hex(s.onSurfaceVariant), md3::hex(s.surfaceContainerHighest)));
}

void MacSettingsDialog::renderCategoryButtons() {
  const QString q = search_->text().trimmed().toLower();
  const QList<SearchItem> index = searchIndex();
  for (QPushButton* b : findChildren<QPushButton*>(QStringLiteral("catBtn"))) {
    const Page p = static_cast<Page>(b->property("pageIdx").toInt());
    b->setProperty("active", (p == currentPage_ && q.isEmpty()) ? QStringLiteral("true") : QStringLiteral("false"));
    b->style()->unpolish(b);
    b->style()->polish(b);
  }
}

void MacSettingsDialog::openPage(Page p) {
  search_->blockSignals(true);
  search_->clear();
  search_->blockSignals(false);
  renderCategory(p);
}

void MacSettingsDialog::renderRight() {
  const QString q = search_->text().trimmed();
  if (!q.isEmpty()) renderSearch(q);
  else renderCategory(currentPage_);
}

void MacSettingsDialog::renderCategory(Page p) {
  currentPage_ = p;
  processList_ = nullptr;
  logView_ = nullptr;
  renderCategoryButtons();

  while (QLayoutItem* it = pageLayout_->takeAt(0)) {
    if (QWidget* w = it->widget()) {
      w->hide();
      w->deleteLater();
    }
    delete it;
  }

  const QString titles[] = {
      ILTR("设备", "Device"), ILTR("显示与图形", "Display and graphics"), ILTR("导航与输入", "Navigation and input"),
      ILTR("应用与文件", "Apps and files"), ILTR("存储与数据", "Storage and data"),
      ILTR("语言", "Language"), ILTR("硬件与权限", "Hardware and permissions"),
      ILTR("反馈与诊断", "Feedback and diagnostics"), ILTR("关于与更新", "About and updates")};
  catTitle_->setText(titles[static_cast<int>(p)]);

  if (p == PageDevice) {
    QFrame* g = group(ILTR("当前系统", "System"));
    const bool running = isSystemRunning && isSystemRunning();
    const bool inst = QFileInfo(config_.effectiveRoot() + QStringLiteral("/sbin/launchd")).isFile();
    addInfoRow(g, QStringLiteral("macOS 26.7.3"),
               ILTR("MacBook Air（x86_64 桌面版） · %1").arg(running ? ILTR("正在运行") : (inst ? ILTR("已安装，当前未运行") : ILTR("尚未安装"))));
    addInfoRow(g, ILTR("系统目录", "System folder"), config_.effectiveRoot());
    addInfoRow(g, ILTR("运行摘要", "Status"), runningSummary ? runningSummary() : QString());

    QFrame* power = group(ILTR("电源", "Power"));
    addButtonRow(power, ILTR("重新启动 macOS", "Restart macOS"), ILTR("结束当前会话并立即重新启动内核（相当于访客的重启）。"),
                 [this] { if (restartSystem) restartSystem(); }, false);
    addButtonRow(power, ILTR("关机并回到启动页", "Shut down to launcher"), ILTR("停止 macOS 并关闭它的后台进程，保留已安装的系统与文件。"),
                 [this] { if (powerOffToHome) powerOffToHome(); }, true);

    QFrame* setup = group(ILTR("初始设置", "Setup"));
    addButtonRow(setup, ILTR("重新运行首次设置向导…", "Run first-run setup again…"),
                 ILTR("查看或重新执行欢迎、设备检查、固件与首次启动步骤（已安装的系统不会自动删除）。"),
                 [this] { if (reopenSetup) { accept(); reopenSetup(); } });
    addFooter(setup, ILTR("按发行范围，本版只实现 macOS 26；iOS、iPadOS、watchOS、tvOS 没有实现，不能在设置里切换。"));
  } else if (p == PageDisplay) {
    QFrame* appear = group(ILTR("外观", "Appearance"));
    addComboRow(appear, ILTR("主题模式", "Theme"), ILTR("外壳与设置窗口的外观，不影响 macOS 内部的外观设置。"),
                {{ILTR("跟随系统", "Follow system"), QStringLiteral("system")},
                 {ILTR("浅色", "Light"), QStringLiteral("light")},
                 {ILTR("深色", "Dark"), QStringLiteral("dark")}},
                config_.theme, [this](const QVariant& v) { config_.theme = v.toString(); saveAndNotify(); refreshStyles(); renderCategory(PageDisplay); });

    QFrame* scr = group(ILTR("分辨率与宽高比", "Resolution and aspect ratio"));
    QString curPanel = config_.panel;
    QString curDetail = curPanel + ILTR(" · 当前选择");
    QList<QPair<QString, QVariant>> panelChoices;
    bool haveCurrent = false;
    for (size_t i = 0; i < kPanelModePresetCount; ++i) {
      const QString value = QStringLiteral("%1x%2").arg(kPanelModePresets[i].width).arg(kPanelModePresets[i].height);
      panelChoices.append({QStringLiteral("%1×%2").arg(kPanelModePresets[i].width).arg(kPanelModePresets[i].height),
                           QVariant(value)});
      if (value == curPanel) haveCurrent = true;
    }
    if (!haveCurrent) {
      const QStringList wh = curPanel.split(QLatin1Char('x'));
      const QString label = wh.size() == 2 ? QStringLiteral("%1×%2").arg(wh.at(0), wh.at(1)) : curPanel;
      panelChoices.append({label, QVariant(curPanel)});
    }
    addComboRow(scr, ILTR("分辨率", "Resolution"),
                ILTR("起始分辨率；macOS 启动后也可在“系统设置 → 显示器”中实时切换模式。",
                     "Starting resolution; macOS can also switch modes live in System Settings > Displays."),
                panelChoices, curPanel, [this](const QVariant& v) {
                  config_.panel = v.toString();
                  saveAndNotify();
                  renderCategory(PageDisplay);
                });
    addButtonRow(scr, ILTR("自定义分辨率…", "Custom resolution…"), ILTR("宽 320–8192、高 320–8192，格式如 1680x1050。"), [this] {
      bool ok = false;
      const QString v = QInputDialog::getText(this, ILTR("自定义分辨率"), ILTR("输入分辨率（宽x高）"), QLineEdit::Normal, config_.panel, &ok).trimmed();
      if (!ok) return;
      const QRegularExpression rx(QStringLiteral("^(\\d{3,4})x(\\d{3,4})$"));
      const auto m = rx.match(v);
      if (!m.hasMatch() || m.captured(1).toInt() < 320 || m.captured(1).toInt() > 8192 ||
          m.captured(2).toInt() < 320 || m.captured(2).toInt() > 8192) {
        QMessageBox::warning(this, windowTitle(), ILTR("分辨率格式不正确，请输入 320–8192 之间的宽x高，例如 1440x900。"));
        return;
      }
      config_.panel = v;
      saveAndNotify();
      renderCategory(PageDisplay);
    });
    addFooter(scr, ILTR("更改在下次启动 macOS 时生效；正在运行时可用下方按钮立即重启。"));

    QFrame* adv = group();
    addComboRow(adv, ILTR("刷新率", "Refresh rate"), ILTR("访客显示刷新率（30 / 60 / 120 Hz）；默认 120 Hz，配合宿主机 GPU 合成可获得更流畅的窗口与指针动画。"),
                {{QStringLiteral("30 Hz"), 30}, {QStringLiteral("60 Hz"), 60}, {QStringLiteral("120 Hz"), 120}},
                config_.refresh, [this](const QVariant& v) { config_.refresh = v.toInt(); saveAndNotify(); });
    addSwitchRow(adv, ILTR("显示顶部快捷拉柄", "Top shortcut handle"), ILTR("在 macOS 画面顶部中央显示可展开 Mac 控制栏的小拉柄。"),
                 config_.topHandle, [this](bool on) { config_.topHandle = on; saveAndNotify(); });
    addSwitchRow(adv, ILTR("GPU 加速（Metal 合成 / Liquid Glass）", "GPU acceleration (Metal compositor / Liquid Glass)"),
                 ILTR("通过宿主机的 GPU 加速进程（reims-vgpu + metal2vulkan，经系统 Vulkan 驱动）运行访客的 Metal 图形插件，菜单栏与程序坞的液态玻璃效果正常显示。关闭后改用软件绘制（仍可使用，但玻璃效果退化为平色）；更改在下次启动 macOS 时生效。",
                      "Runs the guest Metal plugin through the host's GPU process (Vulkan): Liquid Glass renders correctly. Turn off for software rendering (still usable, flat colours); applies on the next macOS start."),
                 config_.gpu, [this](bool on) { config_.gpu = on; saveAndNotify(); renderCategory(PageDisplay); });
    if (isSystemRunning && isSystemRunning()) {
      addButtonRow(adv, ILTR("现在重启 macOS 以应用显示设置", "Restart macOS now to apply"), ILTR("立即重启内核，使分辨率、刷新率与 GPU 加速开关生效。"),
                   [this] { if (restartSystem) restartSystem(); });
    }
  } else if (p == PageControls) {
    QFrame* g = group(ILTR("键盘与指针", "Keyboard and pointer"));
    addSwitchRow(g, ILTR("交换 Alt ↔ Cmd", "Swap Alt ↔ Cmd"),
                 config_.swapAltCmd ? ILTR("Alt 作为 Command (⌘)，Meta/Win 作为 Option (⌥) — 适合 Windows/Linux 键盘")
                                    : ILTR("标准映射：Alt → Option (⌥)，Meta/Win/Cmd → Command (⌘)"),
                 config_.swapAltCmd, [this](bool on) {
                   config_.swapAltCmd = on;
                   saveAndNotify();
                   renderCategory(PageControls);
                 });
    addSwitchRow(g, ILTR("自然滚动", "Natural scrolling"),
                 config_.naturalScroll ? ILTR("滚动方向与触控板手指滑动方向一致") : ILTR("标准电脑鼠标滚轮方向"),
                 config_.naturalScroll, [this](bool on) {
                   config_.naturalScroll = on;
                   saveAndNotify();
                   renderCategory(PageControls);
                 });
    addSwitchRow(g, ILTR("共享剪贴板", "Shared clipboard"), ILTR("在 Linux 与 macOS 之间同步纯文本剪贴板（访客侧由会话组件实现）。"),
                 config_.clipboard, [this](bool on) { config_.clipboard = on; saveAndNotify(); });
    addFooter(g, ILTR("提示：若 Super/Win 键被 GNOME 用来打开活动概览，可打开“交换 Alt ↔ Cmd”后直接用 Alt 按 Command 快捷键。更改在下次启动或立即作用于指针/键盘。"));
  } else if (p == PageApps) {
    QFrame* g = group(ILTR("共享文件夹", "Shared folder"));
    addInfoRow(g, ILTR("Linux 文件夹", "Linux folder"),
               config_.share.isEmpty() ? ILTR("未共享（macOS 桌面上不会出现 Shared 文件夹）") : config_.share);
    addButtonRow(g, ILTR("选择共享文件夹…", "Choose folder…"), ILTR("该文件夹在下次启动 macOS 时挂载到桌面的 Shared 位置（访客可读写）。"), [this] {
      const QString dir = QFileDialog::getExistingDirectory(this, ILTR("选择要共享给 macOS 的文件夹"), config_.share);
      if (dir.isEmpty()) return;
      config_.share = dir;
      saveAndNotify();
      renderCategory(PageApps);
    });
    addButtonRow(g, ILTR("停止共享", "Stop sharing"), ILTR("取消共享文件夹映射（下次启动生效）。"), [this] {
      config_.share.clear();
      saveAndNotify();
      renderCategory(PageApps);
    });
    addFooter(g, ILTR("与 iDroid 的“共享 Android 文件夹”理念一致；此处使用引擎原生支持的双向共享（可读写），请分享你放心的目录。"));

    QFrame* app = group(ILTR("安装应用与传文件", "Install apps & send files"));
    addButtonRow(app, ILTR("安装 .dmg 或 .xip…", "Install .dmg or .xip…"), ILTR("从磁盘镜像或归档中提取应用并放进 macOS 的 Applications 文件夹。"),
                 [this] {
                   const QString f = QFileDialog::getOpenFileName(this, ILTR("选择镜像或归档"), QString(), QStringLiteral("Images (*.dmg *.xip)"));
                   if (!f.isEmpty() && installImage) { installImage(f); accept(); }
                 });
    addInfoRow(app, ILTR("拖放安装与传文件", "Drag and drop"), ILTR("直接把文件拖到窗口会复制到 darwin 的桌面；拖入 .dmg/.xip 会自动尝试安装应用（未加密的 .app 可运行）。"));
  } else if (p == PageStorage) {
    QFrame* paths = group(ILTR("存储位置", "Storage locations"));
    addInfoRow(paths, ILTR("应用数据目录", "App data folder"), HostConfig::dataDir());
    addButtonRow(paths, ILTR("打开应用数据目录", "Open app data folder"), ILTR("系统包、已准备的 macOS 系统与日志都保存在这里。"),
                 [this] {
                   QDir().mkpath(HostConfig::dataDir());
                   QDesktopServices::openUrl(QUrl::fromLocalFile(HostConfig::dataDir()));
                 });
    addInfoRow(paths, ILTR("配置文件", "Settings file"), HostConfig::settingsPath());
    addButtonRow(paths, ILTR("打开配置目录", "Open config folder"), ILTR("窗口设置与向导状态保存在这个文件里。"), [this] {
      const QString dir = QFileInfo(HostConfig::settingsPath()).absolutePath();
      QDir().mkpath(dir);
      QDesktopServices::openUrl(QUrl::fromLocalFile(dir));
    });
    addFooter(paths, ILTR("两个发行版的数据目录完全分开（标准版 ~/.local/share/ilinuxamd，自带系统包版 ~/.local/share/ilinuxamd-full）。卸载应用不会自动删除这些个人数据，可在这里清理。",
                          "The two editions keep separate data folders (standard ~/.local/share/ilinuxamd, full ~/.local/share/ilinuxamd-full). Uninstalling the app does not remove them; manage them here."));

    const QString pkg = config_.installerPath();
    const QFileInfo pkgInfo(pkg);
    const bool hasPkg = pkgInfo.isFile();
    QFrame* fw = group(ILTR("macOS 26 系统包", "macOS 26 system package"));
    addInfoRow(fw, ILTR("系统包文件", "Package file"),
               hasPkg ? ILTR("%1\n大小 %2 · 已就绪", "%1\nSize %2 · ready").arg(pkg, fmtSize(pkgInfo.size()))
                      : ILTR("尚未下载或导入\n请在“macOS 26 固件”页选择从 Apple 下载，或导入本机的 InstallAssistant.pkg。",
                             "Not downloaded or imported yet\nUse the macOS 26 firmware page to download it from Apple or import a local InstallAssistant.pkg."));
    addButtonRow(fw, ILTR("导入或更换系统包…", "Import or replace system package…"),
                 ILTR("打开首次设置向导的“macOS 26 固件”页：可调起系统文件选择器选择任意位置的 InstallAssistant.pkg（约 18.4 GB），应用会校验并复制到数据目录。",
                      "Opens the firmware page of the setup guide, where the system file chooser picks an InstallAssistant.pkg from anywhere; the app verifies and copies it."),
                 [this] {
                   if (openFirmwareSetup) { accept(); openFirmwareSetup(); }
                 });
    if (hasPkg) {
      addButtonRow(fw, ILTR("打开系统包所在目录", "Open package folder"), pkg, [this, pkg] {
        QDesktopServices::openUrl(QUrl::fromLocalFile(QFileInfo(pkg).absolutePath()));
      });
      addButtonRow(fw, ILTR("删除系统包并释放约 18.4 GB", "Delete system package (free ~18.4 GB)"),
                   ILTR("再次准备系统时需要重新下载或导入系统包；已准备的 macOS 系统不受影响。", "You will need to download or import it again; the prepared system stays."),
                   [this, pkg] {
                     const auto r = QMessageBox::question(this, windowTitle(),
                         ILTR("删除已保存的系统包文件（约 18.4 GB）？\n\n已经准备好的 macOS 系统和里面的数据不会被删除。再次准备系统时需要重新下载或导入系统包。",
                              "Delete the saved system package (about 18.4 GB)? The prepared macOS system is kept."));
                     if (r != QMessageBox::Yes) return;
                     removePathAsync(pkg, this, [this, pkg] {
                       QFile::remove(pkg + QStringLiteral(".part"));
                       QFile::remove(pkg + QStringLiteral(".assembling"));
                       QMessageBox::information(this, windowTitle(), ILTR("系统包已删除。", "System package deleted."));
                       renderCategory(PageStorage);
                     });
                   }, true);
    }

    const QString root = config_.effectiveRoot();
    const bool inst = QFileInfo(root + QStringLiteral("/sbin/launchd")).isFile();
    const bool running = isSystemRunning && isSystemRunning();
    QFrame* sys = group(ILTR("已准备的 macOS 系统", "Prepared macOS system"));
    QLabel* rootLabel = addInfoRow(sys, ILTR("系统目录", "System folder"),
                                   inst ? (root + QStringLiteral("\n") + ILTR("正在计算占用空间…", "Calculating size…"))
                                        : (root + QStringLiteral("\n") + ILTR("尚未准备", "Not prepared yet")));
    if (inst) {
      QPointer<QLabel> labelGuard(rootLabel);
      asyncDirSize(root, this, [labelGuard, root](bool, qint64 bytes) {
        if (labelGuard) labelGuard->setText(root + QStringLiteral("\n") + ILTR("占用 %1", "Using %1").arg(fmtSize(bytes)));
      });
    }
    if (inst) {
      addButtonRow(sys, ILTR("打开系统目录", "Open system folder"), root,
                   [root] { QDesktopServices::openUrl(QUrl::fromLocalFile(root)); });
    }
    addButtonRow(sys, ILTR("删除系统", "Delete system"),
                 ILTR("释放已安装系统占用的存储空间。系统包文件会保留，之后可以重新准备。",
                      "Frees the storage the installed system takes. The package file is kept, so it can be prepared again."),
                 [this, root, inst, running] {
                   if (!inst) {
                     QMessageBox::information(this, windowTitle(), ILTR("还没有准备 macOS 系统。", "No macOS system is prepared yet."));
                     return;
                   }
                   if (running) {
                     QMessageBox::warning(this, windowTitle(), ILTR("macOS 正在运行。请先在 Mac 控制栏或“设备”页关机，再删除已准备系统。",
                                                                    "macOS is running. Shut it down first (Mac bar or Device page), then delete the system."));
                     return;
                   }
                   const auto r = QMessageBox::question(this, windowTitle(),
                       ILTR("删除已安装的 macOS 系统（约 27 GB）？\n\n里面的应用和数据会一起删除，无法恢复。要再用 macOS 26，需要重新下载并准备固件。",
                            "Delete the installed macOS system (about 27 GB)? Apps and data inside it are removed for good; to use macOS 26 again you have to download and prepare the firmware again."));
                   if (r != QMessageBox::Yes) return;
                   removePathAsync(root, this, [this, root] {
                     removePathAsync(root + QStringLiteral(".part"), this, [this] {
                       config_.setupDone = false;
                       config_.save();
                       emit settingsChanged();
                       QMessageBox::information(this, windowTitle(), ILTR("已删除已准备系统，空间已释放。下次启动会在向导里重新准备。",
                                                                          "Prepared system deleted. Setup will prepare it again next time."));
                       renderCategory(PageStorage);
                     });
                   });
                 }, true);
    addFooter(sys, ILTR("系统包（约 18.4 GB）和已准备系统（约 27 GB）都存放在应用数据目录；删除任意一项都不会影响另两个版本（标准版 / 自带系统包版）的数据。",
                        "The package (~18.4 GB) and prepared system (~27 GB) live in this edition's data folder; the other edition is unaffected."));

    QFrame* temp = group(ILTR("临时文件与未完成的安装", "Temporary files & unfinished installs"));
    const QStringList tempInstall = {root + QStringLiteral(".part"), root + QStringLiteral(".installing")};
    const QStringList tempCopy = {pkg + QStringLiteral(".part"), pkg + QStringLiteral(".assembling")};
    const QString chunksDir = pkg + QStringLiteral(".chunks");
    QLabel* tmpInstallLabel = addInfoRow(temp, ILTR("未完成的解包临时文件", "Unfinished unpack files"), ILTR("正在计算…", "Calculating…"));
    QLabel* tmpCopyLabel = addInfoRow(temp, ILTR("未完成的下载/导入临时文件", "Unfinished download/import files"), ILTR("正在计算…", "Calculating…"));
    QLabel* chunksLabel = addInfoRow(temp, ILTR("下载断点缓存", "Download resume data"), ILTR("正在计算…", "Calculating…"));
    auto sumPaths = [this](const QStringList& paths, QPointer<QLabel> label) {
      auto total = std::make_shared<qint64>(0);
      auto pending = std::make_shared<int>(static_cast<int>(paths.size()));
      if (paths.isEmpty()) { label->setText(fmtSize(0)); return; }
      for (const QString& path : paths) {
        asyncDirSize(path, this, [label, total, pending](bool, qint64 bytes) {
          *total += bytes;
          if (--(*pending) == 0 && label) label->setText(fmtSize(*total));
        });
      }
    };
    sumPaths(tempInstall, tmpInstallLabel);
    sumPaths(tempCopy, tmpCopyLabel);
    sumPaths({chunksDir}, chunksLabel);
    addButtonRow(temp, ILTR("清理未完成的安装", "Clean unfinished installs"),
                 ILTR("只删除解包未完成的临时文件与半成品复制文件；保留下载进度、系统包、已准备系统和 macOS 里的数据。",
                      "Only removes half-finished unpack/copy files; download progress, the package, the prepared system and macOS data stay."),
                 [this, tempInstall, tempCopy] {
                   const auto r = QMessageBox::question(this, windowTitle(),
                       ILTR("清理未完成的安装临时文件？\n\n下载断点、系统包、已准备系统和 macOS 里的数据都会保留。",
                            "Clean unfinished install temporary files? Download progress, the package, prepared system and macOS data stay."));
                   if (r != QMessageBox::Yes) return;
                   for (const QString& path : tempInstall + tempCopy) {
                     std::error_code ec;
                     std::filesystem::remove_all(std::filesystem::path(path.toStdString()), ec);
                   }
                   QMessageBox::information(this, windowTitle(), ILTR("已清理未完成的安装临时文件。", "Unfinished install files cleaned."));
                   renderCategory(PageStorage);
                 });
    if (QDir(chunksDir).exists()) {
      addButtonRow(temp, ILTR("删除下载断点缓存", "Delete download resume data"),
                   ILTR("已下载的分段会被删除，下次从 Apple 下载需要从头开始。", "Downloaded ranges will be discarded; the next download starts over."),
                   [this, chunksDir] {
                     const auto r = QMessageBox::question(this, windowTitle(), ILTR("删除下载断点缓存？下次下载需要从头开始。"));
                     if (r != QMessageBox::Yes) return;
                     removePathAsync(chunksDir, this, [this] { renderCategory(PageStorage); });
                   });
    }

    QFrame* disk = group(ILTR("磁盘空间", "Disk space"));
    addInfoRow(disk, ILTR("应用数据目录占用", "App data folder usage"),
               HostConfig::dataDir() + QStringLiteral("\n") + ILTR("正在计算…", "Calculating…"));
    {
      // Fill the asynchronous total on the last row of this group.
      QWidget* lastRow = disk->layout()->itemAt(disk->layout()->count() - 1)->widget();
      QLabel* detailLabel = nullptr;
      if (lastRow) {
        const auto labels = lastRow->findChildren<QLabel*>();
        for (QLabel* l : labels) if (l->objectName() == QLatin1String("sub")) detailLabel = l;
      }
      if (detailLabel) {
        QPointer<QLabel> lg(detailLabel);
        asyncDirSize(HostConfig::dataDir(), this, [lg](bool, qint64 bytes) {
          if (lg) lg->setText(HostConfig::dataDir() + QStringLiteral("\n") + ILTR("占用 %1", "Using %1").arg(fmtSize(bytes)));
        });
      }
    }
    const QStorageInfo storage(HostConfig::dataDir());
    addInfoRow(disk, ILTR("磁盘可用空间", "Free disk space"),
               storage.isValid() ? ILTR("%1（共 %2）", "%1 free (of %2)").arg(fmtSize(storage.bytesAvailable()), fmtSize(storage.bytesTotal()))
                                 : ILTR("无法读取", "Unavailable"));
    addFooter(disk, ILTR("完整准备需要约 28 GB 可用空间：系统包约 18.4 GB，解包后的系统约 27 GB；准备完成后系统包可删除以节省空间（删除后再次准备需重新导入）。",
                        "A full setup needs about 28 GB free: the package (~18.4 GB) and the unpacked system (~27 GB). You may delete the package afterwards to save space."));

  } else if (p == PageLanguage) {
    QFrame* appLang = group(ILTR("应用语言", "App language"));
    addComboRow(appLang, ILTR("iLinuxAMD 界面语言", "iLinuxAMD interface language"),
                ILTR("iDroid 界面使用此语言。", "The interface language of iLinuxAMD."),
                {{ILTR("跟随系统", "Follow the system"), QStringLiteral("auto")},
                 {ILTR("简体中文", "Simplified Chinese"), QStringLiteral("zh")},
                 {ILTR("English", "English"), QStringLiteral("en")}},
                config_.lang, [this](const QVariant& v) {
                  config_.lang = v.toString();
                  config_.save();
                  il::setUiLang(config_.resolvedLang());
                  renderCategory(PageLanguage);
                });

    QFrame* guestLang = group(ILTR("客体系统语言", "Guest system language"));
    addComboRow(guestLang, ILTR("macOS 语言偏好", "macOS language preference"),
                ILTR("写入系统与用户的语言偏好。macOS 26 的界面语言仍以安装/首次设置时的选择为准，可在访客的系统设置里修改。",
                     "Writes the language preference for the system and the user. The macOS 26 interface language still follows the choice made during setup; change it inside the guest's System Settings."),
                {{ILTR("跟随宿主", "Follow the host"), QStringLiteral("auto")},
                 {ILTR("简体中文", "Simplified Chinese"), QStringLiteral("zh")},
                 {ILTR("English", "English"), QStringLiteral("en")}},
                config_.guestLocale, [this](const QVariant& v) {
                  config_.guestLocale = v.toString();
                  saveAndNotify();
                  renderCategory(PageLanguage);
                });
    const QString root = config_.effectiveRoot();
    const QString current = il::guestLocaleInRoot(root);
    addInfoRow(guestLang, ILTR("当前系统语言", "Current system language"),
               root.isEmpty() || !QFileInfo(root + QStringLiteral("/sbin/launchd")).isFile()
                   ? ILTR("尚未准备系统。", "No prepared system yet.")
                   : (current.isEmpty() ? ILTR("未设置（使用系统默认语言）", "Not set (system default)")
                                        : (current == QStringLiteral("zh") ? ILTR("简体中文", "Simplified Chinese")
                                                                          : ILTR("English", "English"))));
    addButtonRow(guestLang, ILTR("立即写入已准备的系统", "Write to the prepared system now"),
                 ILTR("把语言偏好写进系统目录与访客用户目录；重启 macOS 后由系统读取。", "Writes the language preference into the system and the guest user's folders; macOS reads it on the next start."),
                 [this] {
                   const QString root = config_.effectiveRoot();
                   if (!QFileInfo(root + QStringLiteral("/sbin/launchd")).isFile()) {
                     QMessageBox::information(this, windowTitle(), ILTR("还没有准备好的 macOS 系统。", "No prepared macOS system yet."));
                     return;
                   }
                   QString code = config_.guestLocale;
                   if (code == QStringLiteral("auto")) code = il::isChinese() ? QStringLiteral("zh") : QStringLiteral("en");
                   QString err;
                   if (!il::applyGuestLocale(root, code, &err)) {
                     QMessageBox::warning(this, windowTitle(), ILTR("写入系统语言失败：%1", "Cannot write the system language: %1").arg(err));
                     return;
                   }
                   QMessageBox::information(this, windowTitle(),
                                            ILTR("已写入系统语言偏好，重启 macOS 后生效。", "Language preferences written; restart macOS to apply."));
                 });
    addFooter(guestLang, ILTR("对应 iDroid 的“客体系统语言”设置项（写入访客语言偏好，不影响 iLinuxAMD 界面语言）。完全切换 macOS 界面语言需要访客系统设置或安装阶段的语言选择。",
                              "Mirrors iDroid's guest system language item (writes the guest preference, leaves the iLinuxAMD interface language alone). Switching the macOS interface language itself still happens in the guest's System Settings or at setup time."));

  } else if (p == PageHardware) {
    QFrame* g = group();
    addInfoRow(g, ILTR("处理器与运行方式", "Processor"), ILTR("macOS x86_64 代码由宿主机处理器原生执行（无指令翻译、无虚拟机监控器）；ikernel 通过 Linux 的 syscall user dispatch 回答系统调用。"));
    addInfoRow(g, ILTR("文件与沙盒", "Files & sandbox"), ILTR("每个访客进程都是本用户下的 Linux 进程，只能看到 root 目录映射后的路径；它们不拥有 Linux root 权限。"));
    addInfoRow(g, ILTR("网络", "Network"), ILTR("macOS 应用共享宿主机的对外网络连接；内部监听服务由内核隔离在本机回环。"));
    addInfoRow(g, ILTR("图形加速", "Graphics acceleration"), ILTR("通过宿主机的 gpu-host（reims-vgpu + metal2vulkan）与宿主机 Vulkan 驱动运行访客的 Metal 图形插件，支持真实 Metal 合成与 Liquid Glass；没有可用 Vulkan 设备时自动退回软件绘制。"));
    addInfoRow(g, ILTR("已知硬件限制", "Known hardware limits"), ILTR("音频播放、摄像头与 Spotlight 暂未接入；桌面、访达、系统设置、终端等主要系统功能和 Metal 绘图程序可用。"));
  } else if (p == PageSupport) {
    QFrame* g = group(ILTR("访客进程", "Guest processes"));
    processList_ = new QListWidget(g);
    processList_->setFixedHeight(130);
    processList_->addItems(guestProcessSummary ? guestProcessSummary() : QStringList{ILTR("（macOS 当前未运行）")});
    g->layout()->addWidget(processList_);

    QFrame* l = group(ILTR("内核日志", "Kernel log"));
    logView_ = new QPlainTextEdit(l);
    logView_->setReadOnly(true);
    logView_->setFixedHeight(170);
    logView_->setPlainText(kernelLogTail ? kernelLogTail().right(40000) : QString());
    l->layout()->addWidget(logView_);
    addButtonRow(l, ILTR("打开日志目录", "Open log folder"), HostConfig::dataDir() + QStringLiteral("/logs"), [this] {
      const QString dir = HostConfig::dataDir() + QStringLiteral("/logs");
      QDir().mkpath(dir);
      QDesktopServices::openUrl(QUrl::fromLocalFile(dir));
    });
    addButtonRow(g, ILTR("网络诊断…", "Network check…"),
                 ILTR("检查网络接口、解析 example.com，并向 https://example.com/ 发送 HTTPS HEAD 请求（不携带 Cookie、凭据或文件）。",
                      "Checks the network interfaces, resolves example.com and sends one HTTPS HEAD request to https://example.com/ (no cookies, credentials or files)."),
                 [this] {
                   const auto r = QMessageBox::question(
                       this, windowTitle(),
                       ILTR("要现在运行网络诊断吗？\n\n将检查宿主机的网络接口、解析 example.com，并向 https://example.com/ 发送一次 HTTPS HEAD 请求。请求不携带 Cookie、凭据或文件，网站能看到你的公网 IP 地址。",
                            "Run the network check now?\n\nIt inspects the host's interfaces, resolves example.com and sends one HTTPS HEAD request to https://example.com/. No cookies, credentials or files are sent; the site sees your public IP."));
                   if (r != QMessageBox::Yes) return;
                   auto* box = new QMessageBox(QMessageBox::Information, windowTitle(),
                                               ILTR("正在检查网络…", "Checking the network…"), QMessageBox::Ok, this);
                   box->setAttribute(Qt::WA_DeleteOnClose);
                   box->show();
                   QPointer<MacSettingsDialog> guard(this);
                   std::thread([guard, box] {
                     const il::NetworkCheckResult res = il::runNetworkCheck();
                     QMetaObject::invokeMethod(box, [box, guard, res] {
                       box->setText(il::formatNetworkReport(res));
                       if (guard) guard->renderCategory(PageSupport);
                     }, Qt::QueuedConnection);
                   }).detach();
                 });
    addButtonRow(g, ILTR("导出诊断报告…", "Export diagnostic report…"), ILTR("保存一份含环境、设置摘要与最新日志的文本文件，方便反馈问题。"), [this] {
      const QString dest = QFileDialog::getSaveFileName(this, ILTR("保存诊断报告"), QStringLiteral("%1-diagnostics.txt").arg(il::kPackageName),
                                                       QStringLiteral("Text (*.txt)"));
      if (dest.isEmpty()) return;
      QFile f(dest);
      if (f.open(QIODevice::WriteOnly | QIODevice::Text)) {
        QTextStream ts(&f);
        ts.setEncoding(QStringConverter::Utf8);
        const QString guestLang = config_.guestLocale == QStringLiteral("auto")
                                      ? ILTR("跟随宿主", "follow host")
                                      : (config_.guestLocale == QStringLiteral("zh") ? ILTR("简体中文", "Simplified Chinese")
                                                                                 : ILTR("English", "English"));
        ts << "iLinuxAMD diagnostics\nVersion: " << il::kVersion
           << "\nInterface language: " << il::uiLang()
           << "\nGuest system language: " << guestLang
           << "\nGPU acceleration: " << (config_.gpu ? ILTR("enabled", "enabled") : ILTR("disabled", "disabled"))
           << "\nConfig: " << HostConfig::settingsPath() << "\nData: " << HostConfig::dataDir()
           << "\nRoot: " << config_.effectiveRoot()
           << "\nSystem package: " << config_.installerPath()
           << "\nPanel: " << config_.panel << "\nPort: " << config_.effectivePort()
           << "\nHost: Qt " << qVersion() << ", glibc " << gnu_get_libc_version()
           << "\n--- Kernel log ---\n" << (kernelLogTail ? kernelLogTail() : QString());
        QMessageBox::information(this, windowTitle(), ILTR("诊断报告已保存到：\n") + dest);
      }
    });
  } else if (p == PageAbout) {
    QFrame* g = group();
    auto* brandRow = new QHBoxLayout();
    auto* logo = new QLabel(g);
    logo->setFixedSize(52, 52);
    const QString iconPath = QCoreApplication::applicationDirPath() + QStringLiteral("/../share/icons/hicolor/scalable/apps/") + il::kIconName + QStringLiteral(".svg");
    if (QFileInfo(iconPath).isFile()) logo->setPixmap(QIcon(iconPath).pixmap(52, 52));
    else logo->setText(QStringLiteral("iL"));
    logo->setAlignment(Qt::AlignCenter);
    brandRow->addWidget(logo);
    auto* bv = new QVBoxLayout();
    auto* n = new QLabel(il::kProductName, g);
    n->setStyleSheet(QStringLiteral("font-size:19px;font-weight:bold;"));
    auto* v = new QLabel(ILTR("版本 %1", "Version %1").arg(il::kVersion), g);
    v->setObjectName(QStringLiteral("sub"));
    bv->addWidget(n);
    bv->addWidget(v);
    brandRow->addLayout(bv, 1);
    g->layout()->addItem(brandRow);

    addButtonRow(g, ILTR("检查更新", "Check for updates"), ILTR("本包通过系统的软件包管理器更新；当前版本已是 v%1。").arg(il::kVersion), [this] {
      QMessageBox::information(this, windowTitle(), ILTR("iLinuxAMD v%1\n后续升级请安装新版本的 DEB 包（系统软件包管理器会完成替换）。").arg(il::kVersion));
    });
    addInfoRow(g, ILTR("版本规则", "Versioning"), ILTR("格式 XX.XX：小数位是修复优化等小幅更新；整数位是大变化性质的升级。最终 v01.00 将对齐 iDroid 13 与 macOS 27 的成熟度。"));
    addButtonRow(g, ILTR("开源许可与致谢", "Licenses & acknowledgements"), ILTR("基于 iDroid / Apfelkern（GPL-3.0）与 Qt（LGPL）构建，说明详见此页。"), [this] {
      QMessageBox::information(this, ILTR("开源许可", "Licenses"),
          ILTR("iLinuxAMD 基于 GPL-3.0 开源项目构建：\n• Apfelkern（ikernel 的 x86_64 移植、Qt 窗口链路、fwprep）\n• iDroid（ikernel 原版与流程文案，GPL-3.0）\n• Qt 6（LGPL）\n\n图标为原创设计（Linux 企鹅怀抱苹果）。\nmacOS 与固件归 Apple 所有；请遵守 Apple 软件许可协议。"));
    });
    addFooter(g, ILTR("macOS 26 运行的是 Apple 的系统用户态；本软件包不内置系统包。系统包（InstallAssistant.pkg）在首次设置向导里从 Apple 下载，或从本机单独的系统包文件中导入（例如“系统包”文件夹里的文件）。"));

    addButtonRow(g, ILTR("关机并退出 iLinuxAMD", "Shut down and quit"), ILTR("结束正在运行的 macOS 会话并关闭窗口。"), [this] {
      const auto r = QMessageBox::question(this, ILTR("关机"), ILTR("确定要结束 macOS 会话并退出吗？"));
      if (r == QMessageBox::Yes) { if (shutdownAndQuit) shutdownAndQuit(); accept(); }
    }, true);
  }

  pageLayout_->addStretch(0);
}

QFrame* MacSettingsDialog::group(const QString& title) {
  if (!title.isEmpty()) {
    auto* t = new QLabel(title);
    t->setObjectName(QStringLiteral("groupTitle"));
    pageLayout_->addWidget(t);
  }
  auto* g = new QFrame();
  g->setObjectName(QStringLiteral("groupBox"));
  auto* lay = new QVBoxLayout(g);
  lay->setContentsMargins(14, 8, 14, 8);
  lay->setSpacing(2);
  pageLayout_->addWidget(g);
  return g;
}

QLabel* MacSettingsDialog::addInfoRow(QFrame* g, const QString& title, const QString& detail) {
  auto* w = new QWidget(g);
  auto* lay = new QVBoxLayout(w);
  lay->setContentsMargins(0, 7, 0, 7);
  lay->setSpacing(2);
  auto* t = new QLabel(title, w);
  t->setStyleSheet(QStringLiteral("font-weight:600;"));
  lay->addWidget(t);
  QLabel* d = nullptr;
  if (!detail.isEmpty()) {
    d = new QLabel(detail, w);
    d->setWordWrap(true);
    d->setObjectName(QStringLiteral("sub"));
    d->setTextInteractionFlags(Qt::TextSelectableByMouse);
    lay->addWidget(d);
  }
  g->layout()->addWidget(w);
  return d;
}

void MacSettingsDialog::addButtonRow(QFrame* g, const QString& title, const QString& detail,
                                     const std::function<void()>& cb, bool red) {
  auto* f = new RowFrame(cb, red, g);
  f->setObjectName(QStringLiteral("rowFrame"));
  f->setProperty("clickable", true);
  auto* lay = new QVBoxLayout(f);
  lay->setContentsMargins(6, 7, 6, 7);
  lay->setSpacing(2);
  auto* t = new QLabel(title, f);
  t->setStyleSheet(QStringLiteral("font-weight:600;%1").arg(red ? "color:#ff5c57;" : ""));
  lay->addWidget(t);
  if (!detail.isEmpty()) {
    auto* d = new QLabel(detail, f);
    d->setWordWrap(true);
    d->setObjectName(QStringLiteral("sub"));
    lay->addWidget(d);
  }
  g->layout()->addWidget(f);
}

void MacSettingsDialog::addSwitchRow(QFrame* g, const QString& title, const QString& detail, bool value,
                                     const std::function<void(bool)>& cb) {
  auto* w = new QWidget(g);
  auto* h = new QHBoxLayout(w);
  h->setContentsMargins(0, 7, 0, 7);
  auto* v = new QVBoxLayout();
  auto* t = new QLabel(title, w);
  t->setStyleSheet(QStringLiteral("font-weight:600;"));
  v->addWidget(t);
  if (!detail.isEmpty()) {
    auto* d = new QLabel(detail, w);
    d->setWordWrap(true);
    d->setObjectName(QStringLiteral("sub"));
    v->addWidget(d);
  }
  h->addLayout(v, 1);
  auto* sw = new Md3Switch(w);
  sw->setDark(md3::darkFor(config_));
  sw->setChecked(value);
  connect(sw, &QCheckBox::toggled, this, [cb](bool on) { if (cb) cb(on); });
  h->addWidget(sw, 0, Qt::AlignVCenter);
  g->layout()->addWidget(w);
}

void MacSettingsDialog::addComboRow(QFrame* g, const QString& title, const QString& detail,
                                    const QList<QPair<QString, QVariant>>& options, const QVariant& current,
                                    const std::function<void(const QVariant&)>& cb) {
  auto* w = new QWidget(g);
  auto* h = new QHBoxLayout(w);
  h->setContentsMargins(0, 7, 0, 7);
  auto* v = new QVBoxLayout();
  auto* t = new QLabel(title, w);
  t->setStyleSheet(QStringLiteral("font-weight:600;"));
  v->addWidget(t);
  if (!detail.isEmpty()) {
    auto* d = new QLabel(detail, w);
    d->setWordWrap(true);
    d->setObjectName(QStringLiteral("sub"));
    v->addWidget(d);
  }
  h->addLayout(v, 1);
  auto* cbBox = new QComboBox(w);
  int idx = 0;
  for (int i = 0; i < options.size(); ++i) {
    cbBox->addItem(options[i].first, options[i].second);
    if (options[i].second == current) idx = i;
  }
  cbBox->setCurrentIndex(idx);
  connect(cbBox, QOverload<int>::of(&QComboBox::currentIndexChanged), this, [cb, cbBox](int i) {
    if (i >= 0 && cb) cb(cbBox->itemData(i));
  });
  h->addWidget(cbBox);
  g->layout()->addWidget(w);
}

void MacSettingsDialog::addFooter(QFrame* g, const QString& text) {
  auto* l = new QLabel(text, g);
  l->setWordWrap(true);
  l->setObjectName(QStringLiteral("sub"));
  l->setStyleSheet(QStringLiteral("padding: 6px 0 4px 0;"));
  g->layout()->addWidget(l);
}

QList<MacSettingsDialog::SearchItem> MacSettingsDialog::searchIndex() const {
  QList<SearchItem> out = {
      {ILTR("当前系统与状态", "Current system & status"), ILTR("设备"), PageDevice},
      {ILTR("重新运行首次设置向导", "Run setup again"), ILTR("设备"), PageDevice},
      {ILTR("关机", "Shut down"), ILTR("设备"), PageDevice},
      {ILTR("主题模式", "Theme"), ILTR("显示与图形"), PageDisplay},
      {ILTR("分辨率与宽高比", "Resolution"), ILTR("显示与图形"), PageDisplay},
      {ILTR("刷新率", "Refresh rate"), ILTR("显示与图形"), PageDisplay},
      {ILTR("显示顶部快捷拉柄", "Top handle"), ILTR("显示与图形"), PageDisplay},
      {ILTR("交换 Alt ↔ Cmd", "Swap Alt and Cmd"), ILTR("导航与输入"), PageControls},
      {ILTR("自然滚动", "Natural scrolling"), ILTR("导航与输入"), PageControls},
      {ILTR("共享剪贴板", "Clipboard"), ILTR("导航与输入"), PageControls},
      {ILTR("共享文件夹", "Shared folder"), ILTR("应用与文件"), PageApps},
      {ILTR("安装 .dmg 或 .xip", "Install disk image"), ILTR("应用与文件"), PageApps},
      {ILTR("存储位置与数据目录", "Storage locations"), ILTR("存储与数据"), PageStorage},
      {ILTR("系统包文件与导入", "System package file"), ILTR("存储与数据"), PageStorage},
      {ILTR("删除已准备系统", "Delete prepared system"), ILTR("存储与数据"), PageStorage},
      {ILTR("清理未完成的安装", "Clean unfinished installs"), ILTR("存储与数据"), PageStorage},
      {ILTR("GPU 加速与 Liquid Glass", "GPU acceleration"), ILTR("显示与图形"), PageDisplay},
      {ILTR("网络与沙盒", "Network & sandbox"), ILTR("硬件与权限"), PageHardware},
      {ILTR("访客进程与内核日志", "Processes and kernel log"), ILTR("反馈与诊断"), PageSupport},
      {ILTR("版本与开源许可", "Version and licenses"), ILTR("关于与更新"), PageAbout},
  };
  return out;
}

void MacSettingsDialog::renderSearch(const QString& query) {
  processList_ = nullptr;
  logView_ = nullptr;
  while (QLayoutItem* it = pageLayout_->takeAt(0)) {
    if (QWidget* w = it->widget()) {
      w->hide();
      w->deleteLater();
    }
    delete it;
  }
  catTitle_->setText(ILTR("搜索：“%1”", "Search: “%1”").arg(query));
  const QString ql = query.toLower();
  int count = 0;
  for (const auto& s : searchIndex()) {
    if (s.title.toLower().contains(ql) || s.summary.toLower().contains(ql)) {
      QFrame* g = group();
      const Page page = s.page;
      addButtonRow(g, s.title, s.summary, [this, page] { openPage(page); });
      ++count;
    }
  }
  if (!count) {
    QFrame* g = group();
    addInfoRow(g, ILTR("没有匹配的设置项", "No matching settings"), QString());
  }
}

void MacSettingsDialog::saveAndNotify() {
  config_.save();
  emit settingsChanged();
}
