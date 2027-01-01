// SPDX-License-Identifier: GPL-3.0-or-later

#include "PanelLink.h"

#include <QtEndian>
#include <cstring>

#include "panel_link.h"

PanelLink::PanelLink(QObject* parent) : QObject(parent) {
  retry_.setInterval(250);
  connect(&retry_, &QTimer::timeout, this, [this] {
    if (wanted_ && socket_.state() == QAbstractSocket::UnconnectedState)
      socket_.connectToHost(QStringLiteral("127.0.0.1"), port_);
  });
  connect(&socket_, &QTcpSocket::connected, this, [this] {
    socket_.setSocketOption(QAbstractSocket::LowDelayOption, 1);
    buffer_.clear();
    emit connectedChanged(true);
  });
  connect(&socket_, &QTcpSocket::disconnected, this, [this] { emit connectedChanged(false); });
  connect(&socket_, &QTcpSocket::readyRead, this, &PanelLink::read);
}

void PanelLink::start(quint16 port) {
  port_ = port;
  wanted_ = true;
  retry_.start();
}

void PanelLink::stop() {
  wanted_ = false;
  retry_.stop();
  socket_.abort();
  buffer_.clear();
}

void PanelLink::read() {
  buffer_ += socket_.readAll();
  const char* data = buffer_.constData();
  const qsizetype size = buffer_.size();
  qsizetype pos = 0;
  // If the window is behind, only the newest complete frame is worth drawing; older frames
  // in the same read are skipped instead of copied and repainted.
  qsizetype frameAt = -1;
  quint32 frameW = 0, frameH = 0, frameSeq = 0;
  while (size - pos >= kPanelServerHeader) {
    quint32 h[4];
    memcpy(h, data + pos, sizeof h);
    for (quint32& v : h) v = qFromLittleEndian(v);
    qsizetype body = 0;
    if (h[0] == kPanelFrame) {
      if (h[1] == 0 || h[2] == 0 || h[1] > 16384 || h[2] > 16384) {  // the stream is lost
        socket_.abort();
        buffer_.clear();
        return;
      }
      body = static_cast<qsizetype>(h[1]) * h[2] * 4;
    }
    if (size - pos < kPanelServerHeader + body) break;
    if (h[0] == kPanelFrame) {
      frameAt = pos + kPanelServerHeader;
      frameW = h[1];
      frameH = h[2];
      frameSeq = h[3];
    } else if (h[0] == kPanelPower) {
      emit power(h[1] != 0, h[2]);
    }  // other messages (sensor rates) have a header only and need no answer here
    pos += kPanelServerHeader + body;
  }
  QImage image;
  if (frameAt >= 0) {
    image = QImage(static_cast<int>(frameW), static_cast<int>(frameH), QImage::Format_RGBX8888);
    const char* src = data + frameAt;
    const qsizetype rowBytes = static_cast<qsizetype>(frameW) * 4;
    if (image.bytesPerLine() == rowBytes) {
      memcpy(image.bits(), src, static_cast<size_t>(rowBytes * frameH));
    } else {
      for (int y = 0; y < image.height(); ++y)
        memcpy(image.scanLine(y), src + static_cast<qsizetype>(y) * rowBytes, static_cast<size_t>(rowBytes));
    }
  }
  if (pos > 0) buffer_.remove(0, pos);
  if (!image.isNull()) emit frame(image, frameSeq);
}

void PanelLink::send(const quint32 words[5]) {
  if (!connected()) return;
  quint32 le[5];
  for (int i = 0; i < 5; ++i) le[i] = qToLittleEndian(words[i]);
  socket_.write(reinterpret_cast<const char*>(le), sizeof le);
}

void PanelLink::sendTouch(quint32 finger, quint32 phase, float x, float y) {
  quint32 m[5] = {kPanelTouch, finger, phase, 0, 0};
  memcpy(&m[3], &x, 4);
  memcpy(&m[4], &y, 4);
  send(m);
}

void PanelLink::sendPointer(float x, float y, quint32 buttons) {
  quint32 m[5] = {kPanelPointer, 0, 0, buttons, 0};
  memcpy(&m[1], &x, 4);
  memcpy(&m[2], &y, 4);
  send(m);
}

void PanelLink::sendKey(quint32 page, quint32 usage, bool down) {
  const quint32 m[5] = {kPanelKey, page, usage, down ? 1u : 0u, 0};
  send(m);
}

void PanelLink::sendWheel(float distance) {
  quint32 m[5] = {kPanelWheel, 0, 0, 0, 0};
  memcpy(&m[1], &distance, 4);
  send(m);
}
