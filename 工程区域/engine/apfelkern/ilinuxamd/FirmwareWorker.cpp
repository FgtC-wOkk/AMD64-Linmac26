// SPDX-License-Identifier: GPL-3.0-or-later
#include "FirmwareWorker.h"

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QCryptographicHash>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QPointer>
#include <QTimer>
#include <QUrl>

#include <thread>

#include "Edition.h"
#include "HostConfig.h"

namespace {
constexpr qint64 kIoBuf = 4 * 1024 * 1024;
}  // namespace

FirmwareWorker::FirmwareWorker(QObject* parent) : QObject(parent), net_(new QNetworkAccessManager(this)) {
  timer_ = new QTimer(this);
  timer_->setInterval(500);
  connect(timer_, &QTimer::timeout, this, [this] {
    qint64 done = done_->load();
    if (mode_ == Mode::Download && !merging_) {
      done = 0;
      for (int i = 0; i < bounds_.size(); ++i) done += partSize(i);
      done_->store(done);
    }
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    const double dt = qMax<qint64>(1, now - lastTickMs_) / 1000.0;
    const double inst = (done - lastDone_) / dt;
    speed_ = speed_ > 0 ? speed_ * 0.6 + inst * 0.4 : qMax(0.0, inst);
    lastDone_ = done;
    lastTickMs_ = now;
    emit progressed(done, total_, speed_);
  });
}

FirmwareWorker::~FirmwareWorker() { abortOnly(); }

QString FirmwareWorker::partPath(int index) const {
  return chunkDir_ + QStringLiteral("/part_") + QString::number(index).rightJustified(4, QLatin1Char('0')) + QStringLiteral(".bin");
}

qint64 FirmwareWorker::partSize(int index) const {
  if (index < 0 || index >= bounds_.size()) return 0;
  const qint64 s = QFileInfo(partPath(index)).size();
  return s > 0 ? s : 0;
}

void FirmwareWorker::startTimer() {
  lastDone_ = done_->load();
  lastTickMs_ = QDateTime::currentMSecsSinceEpoch();
  speed_ = 0.0;
  if (!timer_->isActive()) timer_->start();
}

void FirmwareWorker::stopTimer() { timer_->stop(); }

bool FirmwareWorker::startDownload(const QString& url, const QString& outPkg, qint64 expectedSize,
                                   int connections, int chunks) {
  abortOnly();
  if (chunks < 1) chunks = 1;
  if (chunks > 512) chunks = 512;
  connections = qBound(1, connections, 16);
  outPkg_ = outPkg;
  total_ = expectedSize;
  connections_ = connections;
  url_ = url;
  chunkDir_ = outPkg + QStringLiteral(".chunks");
  if (!QDir().mkpath(chunkDir_)) {
    fail(ILTR("无法创建临时下载目录：", "Cannot create the temporary download folder: ") + chunkDir_);
    return false;
  }
  bounds_.clear();
  bounds_.reserve(chunks);
  const qint64 base = expectedSize / chunks;
  qint64 pos = 0;
  for (int i = 0; i < chunks; ++i) {
    const qint64 end = (i == chunks - 1) ? expectedSize : pos + base;
    bounds_.append({pos, end});
    pos = end;
  }
  tries_.fill(0, chunks);
  inFlight_.clear();
  mode_ = Mode::Download;
  state_ = State::Running;
  merging_ = false;
  done_->store(0);
  emit statusMessage(ILTR("正在连接 Apple…", "Connecting to Apple…"));
  emit stateChanged();
  startTimer();
  scheduleDownload();
  return true;
}

void FirmwareWorker::scheduleDownload() {
  if (mode_ != Mode::Download || state_ != State::Running || merging_) return;
  for (int i = 0; i < bounds_.size() && inFlight_.size() < connections_; ++i) {
    if (inFlight_.contains(i)) continue;
    const qint64 len = bounds_[i].end - bounds_[i].start;
    if (partSize(i) >= len) continue;
    startChunk(i);
  }
  if (state_ != State::Running) return;
  bool allDone = !bounds_.isEmpty() && inFlight_.isEmpty();
  if (allDone) {
    for (int i = 0; i < bounds_.size(); ++i)
      if (partSize(i) < bounds_[i].end - bounds_[i].start) { allDone = false; break; }
    if (allDone) beginAssembleDownloaded();
  }
}

void FirmwareWorker::startChunk(int index) {
  if (state_ != State::Running || mode_ != Mode::Download || index < 0 || index >= bounds_.size()) return;
  if (inFlight_.contains(index)) return;
  inFlight_.insert(index);
  const quint64 gen = gen_;
  const qint64 start = bounds_[index].start;
  const qint64 end = bounds_[index].end;
  const qint64 length = end - start;
  qint64 have = partSize(index);
  if (have > length) {
    QFile f(partPath(index));
    if (f.open(QIODevice::WriteOnly | QIODevice::Truncate)) f.resize(0);
    have = 0;
  }

  const QString path = partPath(index);
  auto file = std::make_shared<QFile>(path);
  if (!file->open(QIODevice::WriteOnly | QIODevice::Append)) {
    inFlight_.remove(index);
    fail(ILTR("无法写入下载文件：", "Cannot write the download file: ") + file->errorString());
    return;
  }
  const qint64 resumePos = start + have;
  QNetworkRequest request{QUrl(url_)};
  request.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::NoLessSafeRedirectPolicy);
  request.setRawHeader("Range", "bytes=" + QByteArray::number(resumePos) + "-" + QByteArray::number(end - 1));
  request.setRawHeader("User-Agent", "iLinuxAMD/" + il::kVersion.toUtf8());

  QNetworkReply* reply = net_->get(request);
  replyChunks_[reply] = index;
  reply->setProperty("chunkChecked", false);

  QPointer<FirmwareWorker> guard(this);
  connect(reply, &QNetworkReply::readyRead, this, [guard, reply, file, resumePos, path, index]() {
    if (!guard || reply->property("bad").toBool()) return;
    if (!reply->property("chunkChecked").toBool()) {
      reply->setProperty("chunkChecked", true);
      const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
      const QByteArray cr = reply->rawHeader("Content-Range");
      if (status != 206 || !cr.startsWith("bytes " + QByteArray::number(resumePos) + "-")) {
        reply->setProperty("bad", true);
        reply->abort();
        return;
      }
    }
    const QByteArray data = reply->readAll();
    if (data.isEmpty()) return;
    if (file->write(data) != data.size()) {
      reply->setProperty("bad", true);
      const QString err = file->errorString();
      reply->abort();
      if (guard) guard->fail(ILTR("写入安装包失败（请检查磁盘空间）：", "Failed to write the installer package (check free disk space): ") + err);
      return;
    }
    (void)path;
    (void)index;
  });

  connect(reply, &QNetworkReply::finished, this, [guard, reply, file, index, gen, length]() {
    file->close();
    reply->deleteLater();
    if (!guard) return;
    // Remove from active table even when generation changed (pause already cleared them).
    guard->replyChunks_.remove(reply);
    guard->inFlight_.remove(index);
    if (guard->gen_ != gen || guard->state_ != State::Running || guard->merging_) return;

    if (guard->partSize(index) >= length) {
      guard->scheduleDownload();
      return;
    }
    if (++guard->tries_[index] > 50) {
      guard->fail(ILTR("下载失败：多次重连仍无法完成分块 %1。", "Download failed: chunk %1 could not be completed.").arg(index + 1));
      return;
    }
    emit guard->statusMessage(ILTR("连接中断，3 秒后重试…", "Connection lost. Retrying in 3 s…"));
    QTimer::singleShot(3000, guard.data(), [guard, index, gen] {
      if (guard && guard->gen_ == gen && guard->state_ == State::Running && guard->mode_ == Mode::Download)
        guard->startChunk(index);
    });
  });
}

void FirmwareWorker::beginAssembleDownloaded() {
  stopTimer();
  merging_ = true;
  done_->store(0);
  emit statusMessage(ILTR("正在合并下载的分块…", "Assembling the downloaded parts…"));
  emit stateChanged();

  const QString chunkDir = chunkDir_;
  const QString outPkg = outPkg_;
  const qint64 expected = total_;
  const quint64 gen = gen_;
  auto done = done_;
  QPointer<FirmwareWorker> guard(this);

  std::thread([guard, chunkDir, outPkg, expected, gen, done] {
    auto err = std::make_shared<QString>();
    const QString tmp = outPkg + QStringLiteral(".assembling");
    {
      QFile out(tmp);
      if (!out.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        *err = out.errorString();
      } else {
        QByteArray buf(static_cast<qsizetype>(kIoBuf), Qt::Uninitialized);
        for (int i = 0; i < 10000 && err->isEmpty(); ++i) {
          const QString p = chunkDir + QStringLiteral("/part_") + QString::number(i).rightJustified(4, QLatin1Char('0')) + QStringLiteral(".bin");
          if (!QFileInfo::exists(p)) break;
          QFile in(p);
          if (!in.open(QIODevice::ReadOnly)) { *err = in.errorString(); break; }
          while (!in.atEnd() && err->isEmpty()) {
            const qint64 got = in.read(buf.data(), buf.size());
            if (got < 0) { *err = in.errorString(); break; }
            if (got == 0) break;
            if (out.write(buf.constData(), got) != got) { *err = out.errorString(); break; }
            done->fetch_add(got);
          }
          in.close();
        }
        out.flush();
        out.close();
      }
    }
    if (err->isEmpty() && QFileInfo(tmp).size() != expected) {
      *err = ILTR("合并后的安装包大小与预期不符。", "The assembled installer has an unexpected size.");
    }
    if (err->isEmpty()) {
      QFile::remove(outPkg);
      if (!QFile::rename(tmp, outPkg)) *err = ILTR("无法保存安装包文件。", "Cannot rename the installer file.");
    }
    if (err->isEmpty()) QDir(chunkDir).removeRecursively();

    if (!guard) return;
    QMetaObject::invokeMethod(guard.data(), [guard, err, gen]() {
      if (!guard || guard->gen_ != gen) return;
      guard->merging_ = false;
      guard->stopTimer();
      if (err->isEmpty()) {
        guard->state_ = State::Finished;
        guard->done_->store(guard->total_);
        guard->emit finished(true, ILTR("固件已下载并校验。", "The installer has been downloaded."));
      } else {
        guard->fail(*err);
      }
      emit guard->stateChanged();
    }, Qt::QueuedConnection);
  }).detach();
}

bool FirmwareWorker::importLocalFile(const QString& srcFile, const QString& outPkg,
                                     const QString& expectedSha256) {
  abortOnly();
  const QFileInfo info(srcFile);
  if (!info.isFile() || info.size() <= 0) {
    fail(ILTR("选择的文件不存在或为空。", "The selected file does not exist or is empty."));
    return false;
  }
  auto abortFlag = std::make_shared<std::atomic<bool>>(false);
  importAbort_ = abortFlag;
  outPkg_ = outPkg;
  mode_ = Mode::ImportLocal;
  state_ = State::Running;
  total_ = info.size();
  auto done = done_;
  done_->store(0);
  const quint64 gen = gen_;
  QPointer<FirmwareWorker> guard(this);
  emit statusMessage(ILTR("正在校验并复制系统包到应用数据目录…",
                          "Verifying and copying the system package into the app's data folder…"));
  emit stateChanged();
  startTimer();

  std::thread([guard, srcFile, outPkg, gen, done, expectedSha256, abortFlag] {
    auto err = std::make_shared<QString>();
    const QString tmp = outPkg + QStringLiteral(".part");
    QCryptographicHash hash(QCryptographicHash::Sha256);
    {
      QFile in(srcFile), out(tmp);
      if (!in.open(QIODevice::ReadOnly) || !out.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        *err = in.errorString() + out.errorString();
      } else {
        QByteArray buf(static_cast<qsizetype>(kIoBuf * 2), Qt::Uninitialized);
        while (!in.atEnd() && err->isEmpty()) {
          if (abortFlag->load()) { *err = ILTR("已取消导入。", "Import cancelled."); break; }
          const qint64 got = in.read(buf.data(), buf.size());
          if (got < 0) { *err = in.errorString(); break; }
          if (got == 0) break;
          hash.addData(QByteArrayView(buf.constData(), got));
          if (out.write(buf.constData(), got) != got) { *err = out.errorString(); break; }
          done->fetch_add(got);
        }
        out.flush();
        out.close();
      }
    }
    if (err->isEmpty() && !expectedSha256.isEmpty() &&
        QString::fromLatin1(hash.result().toHex()) != expectedSha256.toLower()) {
      *err = ILTR("所选文件校验未通过：它不是 macOS 26.7.3（25G342）的原始 InstallAssistant.pkg，或文件已损坏。",
                  "The selected file failed verification: it is not the original macOS 26.7.3 (25G342) InstallAssistant.pkg, or it is damaged.");
    }
    if (err->isEmpty()) {
      QFile::remove(outPkg);
      if (!QFile::rename(tmp, outPkg)) *err = ILTR("无法保存系统包文件。", "Cannot save the system package file.");
    } else {
      QFile::remove(tmp);
    }
    if (!guard) return;
    QMetaObject::invokeMethod(guard.data(), [guard, err, gen]() {
      if (!guard || guard->gen_ != gen) return;
      guard->stopTimer();
      if (err->isEmpty()) {
        guard->state_ = State::Finished;
        guard->emit finished(true, ILTR("系统包已校验并保存到应用数据目录。",
                                       "The system package was verified and saved in the app's data folder."));
      } else {
        guard->fail(*err);
      }
      emit guard->stateChanged();
    }, Qt::QueuedConnection);
  }).detach();
  return true;
}

void FirmwareWorker::pause() {
  if (mode_ != Mode::Download || state_ != State::Running || merging_) return;
  state_ = State::Paused;
  ++gen_;
  const auto replies = replyChunks_.keys();
  for (QNetworkReply* r : replies) {
    r->disconnect(this);
    r->abort();
    r->deleteLater();
  }
  replyChunks_.clear();
  inFlight_.clear();
  stopTimer();
  emit statusMessage(ILTR("已暂停", "Paused"));
  emit stateChanged();
}

void FirmwareWorker::resume() {
  if (mode_ != Mode::Download || state_ != State::Paused) return;
  state_ = State::Running;
  ++gen_;
  emit stateChanged();
  emit statusMessage(ILTR("正在继续下载…", "Continuing download…"));
  startTimer();
  scheduleDownload();
}

void FirmwareWorker::abortOnly() {
  ++gen_;
  if (importAbort_) importAbort_->store(true);
  const auto replies = replyChunks_.keys();
  for (QNetworkReply* r : replies) {
    r->disconnect(this);
    r->abort();
    r->deleteLater();
  }
  replyChunks_.clear();
  inFlight_.clear();
  stopTimer();
}

void FirmwareWorker::cancel() {
  const QString chunkDir = chunkDir_;
  const QString tmpOut = outPkg_ + QStringLiteral(".assembling");
  const QString partOut = outPkg_ + QStringLiteral(".part");
  abortOnly();
  state_ = State::Idle;
  merging_ = false;
  emit statusMessage(ILTR("已取消。", "Cancelled."));
  emit stateChanged();
  std::thread([chunkDir, tmpOut, partOut] {
    QDir(chunkDir).removeRecursively();
    QFile::remove(tmpOut);
    QFile::remove(partOut);
  }).detach();
}

void FirmwareWorker::fail(const QString& error) {
  abortOnly();
  state_ = State::Failed;
  merging_ = false;
  stopTimer();
  emit statusMessage(ILTR("下载或准备出错", "Failed"));
  emit stateChanged();
  emit finished(false, error);
}
