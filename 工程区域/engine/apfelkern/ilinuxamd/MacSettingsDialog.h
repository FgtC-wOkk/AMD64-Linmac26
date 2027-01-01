// SPDX-License-Identifier: GPL-3.0-or-later
// iDroid-style Settings dialog: search bar, flat category rows (monochrome labels, red only
// for shutdown), version subtitle, and pages adapted to the macOS 26 desktop engine.

#pragma once
#include <QDialog>
#include <QStringList>
#include <QVariant>
#include <QPair>
#include <functional>

#include "HostConfig.h"

class QFrame;
class QLabel;
class QLineEdit;
class QPushButton;
class QScrollArea;
class QTimer;
class QVBoxLayout;
class QStackedWidget;
class QPlainTextEdit;
class QListWidget;

class MacSettingsDialog : public QDialog {
  Q_OBJECT
 public:
  enum Page { PageDevice = 0, PageDisplay, PageControls, PageApps, PageStorage, PageLanguage, PageHardware, PageSupport, PageAbout, PageCount };

  explicit MacSettingsDialog(HostConfig& config, QWidget* parent = nullptr);
  ~MacSettingsDialog() override;

  // Actions supplied by the main window
  std::function<void()> restartSystem;     // stop kernel and boot again
  std::function<void()> powerOffToHome;    // stop kernel and show host home page
  std::function<void()> shutdownAndQuit;   // stop kernel and close app
  std::function<void()> reopenSetup;       // open setup guide
  std::function<void()> openFirmwareSetup; // open setup guide at the firmware page
  std::function<void(const QString&)> installImage;  // install .dmg/.xip
  std::function<bool()> isSystemRunning;
  std::function<QString()> runningSummary;
  std::function<QStringList()> guestProcessSummary;
  std::function<QString()> kernelLogTail;

  void openPage(Page p);

 signals:
  void settingsChanged();  // HostConfig was modified & saved

 private:
  struct SearchItem { QString title; QString summary; Page page; };

  void buildChrome();
  void renderCategoryButtons();
  void renderRight();
  void renderCategory(Page p);
  void renderSearch(const QString& query);
  void refreshStyles();
  QList<SearchItem> searchIndex() const;

  QFrame* group(const QString& title = QString());
  QLabel* addInfoRow(QFrame* g, const QString& title, const QString& detail);
  void addButtonRow(QFrame* g, const QString& title, const QString& detail, const std::function<void()>& cb, bool red = false);
  void addSwitchRow(QFrame* g, const QString& title, const QString& detail, bool value,
                    const std::function<void(bool)>& cb);
  void addComboRow(QFrame* g, const QString& title, const QString& detail,
                   const QList<QPair<QString, QVariant>>& options, const QVariant& current,
                   const std::function<void(const QVariant&)>& cb);
  void addFooter(QFrame* g, const QString& text);

  void saveAndNotify();

  HostConfig& config_;
  Page currentPage_ = PageDevice;
  QLineEdit* search_ = nullptr;
  QLabel* catTitle_ = nullptr;
  QStackedWidget* stack_ = nullptr;
  QWidget* homeWidget_ = nullptr;
  QWidget* pageWidget_ = nullptr;
  QVBoxLayout* pageLayout_ = nullptr;
  QListWidget* processList_ = nullptr;
  QPlainTextEdit* logView_ = nullptr;
  QTimer* refreshTimer_ = nullptr;
};
