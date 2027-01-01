// SPDX-License-Identifier: GPL-3.0-or-later
// iDroid-style first-run setup guide embedded inside the main window.
// Mirrors SetupActivity: WELCOME, DEVICE, GPU, BACKGROUND, FIRMWARE, FIRST_BOOT.

#pragma once
#include <QColor>
#include <QPointer>
#include <QElapsedTimer>
#include <QProcess>
#include <QVector>
#include <QWidget>
#include <functional>

#include "FirmwareWorker.h"
#include "HostConfig.h"

class QFile;
class QFrame;
class QLabel;
class QProgressBar;
class QPushButton;
class QPlainTextEdit;
class QScrollArea;
class QTimer;
class QVBoxLayout;

class SetupGuide : public QWidget {
  Q_OBJECT
 public:
  explicit SetupGuide(HostConfig& config, QWidget* parent = nullptr);
  ~SetupGuide() override;

  void startFlow(bool resumeFromBeginning = true);
  void goToStep(int index);
  void jumpToFirmware();
  bool isPreparing() const { return installing_; }

 signals:
  void launchRequested();

 private:
  enum Step { WELCOME, DEVICE, GPU, BACKGROUND, FIRMWARE, FIRST_BOOT };
  QVector<Step> steps() const;
  bool installed() const;
  bool storageOk(qint64& freeBytes) const;

  void render();
  void updateChrome();
  void refreshStyles();

  void buildWelcome(QVBoxLayout* col);
  void buildDevice(QVBoxLayout* col);
  void buildGpu(QVBoxLayout* col);
  void buildBackground(QVBoxLayout* col);
  void buildFirmware(QVBoxLayout* col);
  void buildFirstBoot(QVBoxLayout* col);

  QFrame* makeCard(const QString& groupTitle = QString());
  QWidget* addRowToCard(QFrame* card, const QString& title, const QString& detail, const QColor& color);
  QWidget* rowCard(const QString& title, const QString& detail, const QColor& color);
  QPushButton* bodyButton(const QString& text, bool primary, const std::function<void()>& onClick);
  QPushButton* cardButton(QFrame* card, const QString& text, const QString& role,
                          const std::function<void()>& onClick);
  QLabel* textBlock(QVBoxLayout* parent, const QString& text, int size, const QColor& color, bool bold = false);

  void runDeviceChecks();
  void startDownload();
  void startLocalImport();
  void startPrepare();
  void stopPrepare();
  void finishPrepTool(int code, QProcess::ExitStatus how, const QString& partRoot);
  void deleteInstaller();

  QString partialChunksDir() const;

  HostConfig& config_;
  Step step_ = WELCOME;
  FirmwareWorker* fw_ = nullptr;
  QProcess* prep_ = nullptr;
  QProcess* probe_ = nullptr;
  QFile* prepLogFile_ = nullptr;
  QByteArray prepLine_;
  QString prepErrors_;
  bool probeDone_ = false;
  bool probePassed_ = false;
  QString probeDetail_;
  bool installing_ = false;
  bool cleaningPartRoot_ = false;
  QString installStep_;
  QString installDetail_;
  QString installLogCached_;
  QString installStageKey_;
  QString installError_;

  QLabel* titleLabel_ = nullptr;
  QLabel* stepLabel_ = nullptr;
  QLabel* statusHint_ = nullptr;
  QPushButton* backBtn_ = nullptr;
  QPushButton* nextBtn_ = nullptr;
  QScrollArea* scroll_ = nullptr;
  QVBoxLayout* bodyLayout_ = nullptr;

  QProgressBar* progress_ = nullptr;
  QLabel* progressText_ = nullptr;
  QLabel* progressDetail_ = nullptr;
  QPlainTextEdit* logView_ = nullptr;
  QTimer* tickTimer_ = nullptr;
  QElapsedTimer* prepClock_ = nullptr;
};
