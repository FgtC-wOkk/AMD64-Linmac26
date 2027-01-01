// SPDX-License-Identifier: GPL-3.0-or-later
// Firmware worker: parallel HTTP Range download with per-chunk resume (pause/resume/cancel)
// and import of a local InstallAssistant.pkg (copied into the app's own data directory and
// checked against the expected SHA-256). Network callbacks run on the Qt GUI thread; large
// file copies run on background threads that touch only shared state.

#pragma once
#include <QMap>
#include <QNetworkAccessManager>
#include <QObject>
#include <QSet>
#include <QString>
#include <QVector>
#include <atomic>
#include <memory>

class QNetworkReply;
class QTimer;

class FirmwareWorker : public QObject {
  Q_OBJECT
 public:
  enum class Mode { None, Download, ImportLocal };
  enum class State { Idle, Running, Paused, Finished, Failed };

  explicit FirmwareWorker(QObject* parent = nullptr);
  ~FirmwareWorker() override;

  State state() const { return state_; }
  Mode mode() const { return mode_; }
  bool merging() const { return merging_; }
  qint64 doneBytes() const { return done_->load(); }
  qint64 totalBytes() const { return total_; }
  double speedBps() const { return speed_; }

  bool startDownload(const QString& url, const QString& outPkg, qint64 expectedSize, int connections, int chunks = 80);
  bool importLocalFile(const QString& srcFile, const QString& outPkg,
                       const QString& expectedSha256 = QString());
  void pause();
  void resume();
  void cancel();
  void abortOnly();

 signals:
  void progressed(qint64 done, qint64 total, double bytesPerSecond);
  void stateChanged();
  void statusMessage(const QString& text);
  void finished(bool ok, const QString& errorOrMessage);

 private:
  struct Bound { qint64 start; qint64 end; };

  void scheduleDownload();
  void startChunk(int index);
  qint64 partSize(int index) const;
  QString partPath(int index) const;
  void fail(const QString& error);
  void beginAssembleDownloaded();
  void startTimer();
  void stopTimer();

  QNetworkAccessManager* net_;
  Mode mode_ = Mode::None;
  State state_ = State::Idle;
  QString url_;
  QString outPkg_;
  qint64 total_ = 0;
  int connections_ = 6;
  QVector<Bound> bounds_;
  QVector<int> tries_;
  QSet<int> inFlight_;
  QMap<QNetworkReply*, int> replyChunks_;
  bool merging_ = false;
  double speed_ = 0.0;
  QString chunkDir_;
  quint64 gen_ = 0;
  std::shared_ptr<std::atomic<qint64>> done_ = std::make_shared<std::atomic<qint64>>(0);
  std::shared_ptr<std::atomic<bool>> importAbort_ = std::make_shared<std::atomic<bool>>(false);
  qint64 lastDone_ = 0;
  qint64 lastTickMs_ = 0;
  QTimer* timer_ = nullptr;
};
