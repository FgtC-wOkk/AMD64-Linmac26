// SPDX-License-Identifier: GPL-3.0-or-later
// Material Design 3 (Material You) design tokens for the iLinuxAMD host front end.
// A green-seeded M3 colour scheme (light + dark), shape and typography rules shared by the
// first-run guide, the settings dialog, the home page and the Mac control bar.
#pragma once

#include <QCheckBox>
#include <QColor>
#include <QSize>
#include <QString>

struct HostConfig;

namespace md3 {

struct Scheme {
  bool dark = true;
  QColor primary, onPrimary, primaryContainer, onPrimaryContainer;
  QColor secondary, onSecondary, secondaryContainer, onSecondaryContainer;
  QColor tertiary, onTertiary, tertiaryContainer, onTertiaryContainer;
  QColor error, onError, errorContainer, onErrorContainer;
  QColor background, onBackground;
  QColor surface, onSurface, surfaceVariant, onSurfaceVariant;
  QColor surfaceContainerLowest, surfaceContainerLow, surfaceContainer, surfaceContainerHigh, surfaceContainerHighest;
  QColor outline, outlineVariant;
  QColor inverseSurface, inverseOnSurface;
  QColor scrim;
};

Scheme scheme(bool dark);
bool darkFor(const HostConfig& cfg);
QString hex(const QColor& c);
QString rgba(const QColor& c, qreal alpha);

// Shared M3 rules: typography, inputs, switches, progress bars, scroll bars, tooltips.
QString baseRules(const Scheme& s);

}  // namespace md3

// Material 3 switch: a pill track with a round handle, drawn on top of the QCheckBox API.
class Md3Switch : public QCheckBox {
 public:
  explicit Md3Switch(QWidget* parent = nullptr);
  void setDark(bool dark) { dark_ = dark; update(); }
  QSize sizeHint() const override;

 protected:
  void paintEvent(QPaintEvent* e) override;

 private:
  bool dark_ = true;
};
