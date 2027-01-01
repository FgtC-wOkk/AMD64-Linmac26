// SPDX-License-Identifier: GPL-3.0-or-later
// macOS 26 guest screen view: reuses Apfelkern's PanelView, with Linux keyboard mapping
// options (Swap Alt <-> Cmd, Natural scrolling) and a localized placeholder.

#pragma once
#include "PanelView.h"

class MacPanelView : public PanelView {
 public:
  explicit MacPanelView(PanelLink* link, QWidget* parent = nullptr);

  void setSwapAltCmd(bool on) { swapAltCmd_ = on; }
  void setNaturalScroll(bool on) { naturalScroll_ = on; }
  void setPlaceholder(const QString& text) { placeholder_ = text; update(); }

  void setFrame(const QImage& image);
  void clear();

 protected:
  void paintEvent(QPaintEvent* e) override;
  void wheelEvent(QWheelEvent* e) override;
  void keyPressEvent(QKeyEvent* e) override;
  void keyReleaseEvent(QKeyEvent* e) override;

 private:
  void remapModifiers(QKeyEvent* e) const;

  bool hasFrame_ = false;
  bool swapAltCmd_ = false;
  bool naturalScroll_ = true;
  QString placeholder_;
};
