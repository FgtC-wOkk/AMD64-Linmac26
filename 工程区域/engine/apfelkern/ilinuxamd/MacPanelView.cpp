// SPDX-License-Identifier: GPL-3.0-or-later
#include "MacPanelView.h"

#include <QKeyEvent>
#include <QPainter>
#include <QWheelEvent>

MacPanelView::MacPanelView(PanelLink* link, QWidget* parent) : PanelView(link, parent) {
  setPlaceholder(QStringLiteral("Starting macOS…"));
}

void MacPanelView::setFrame(const QImage& image) {
  hasFrame_ = true;
  PanelView::setFrame(image);
}

void MacPanelView::clear() {
  hasFrame_ = false;
  PanelView::clear();
  update();
}

void MacPanelView::paintEvent(QPaintEvent* e) {
  if (hasFrame_) {
    PanelView::paintEvent(e);
    return;
  }
  QPainter p(this);
  p.fillRect(rect(), Qt::black);
  p.setPen(QColor(200, 205, 212));
  p.drawText(rect(), Qt::AlignCenter, placeholder_);
}

void MacPanelView::wheelEvent(QWheelEvent* e) {
  if (naturalScroll_) {
    PanelView::wheelEvent(e);
    return;
  }
  QWheelEvent inv(e->position(), e->globalPosition(), e->pixelDelta(), -e->angleDelta(), e->buttons(),
                  e->modifiers(), e->phase(), e->inverted(), e->source());
  PanelView::wheelEvent(&inv);
}

void MacPanelView::keyPressEvent(QKeyEvent* e) {
  if (!swapAltCmd_) { PanelView::keyPressEvent(e); return; }
  QKeyEvent copy(e->type(), e->key() == Qt::Key_Alt ? Qt::Key_Meta : (e->key() == Qt::Key_Meta ? Qt::Key_Alt : e->key()),
                 Qt::NoModifier, e->text(), e->isAutoRepeat(), e->count());
  PanelView::keyPressEvent(&copy);
}

void MacPanelView::keyReleaseEvent(QKeyEvent* e) {
  if (!swapAltCmd_) { PanelView::keyReleaseEvent(e); return; }
  QKeyEvent copy(e->type(), e->key() == Qt::Key_Alt ? Qt::Key_Meta : (e->key() == Qt::Key_Meta ? Qt::Key_Alt : e->key()),
                 Qt::NoModifier, e->text(), e->isAutoRepeat(), e->count());
  PanelView::keyReleaseEvent(&copy);
}
