// SPDX-License-Identifier: GPL-3.0-or-later
#include "Md3.h"

#include <QGuiApplication>
#include <QPainter>
#include <QStyleHints>

#include "HostConfig.h"

namespace md3 {

QString hex(const QColor& c) { return c.name(QColor::HexRgb); }

QString rgba(const QColor& c, qreal alpha) {
  return QStringLiteral("rgba(%1,%2,%3,%4)").arg(c.red()).arg(c.green()).arg(c.blue()).arg(alpha, 0, 'f', 3);
}

Scheme scheme(bool dark) {
  Scheme s;
  s.dark = dark;
  if (dark) {
    s.primary = QColor(0x70, 0xDB, 0xA8);
    s.onPrimary = QColor(0x00, 0x38, 0x26);
    s.primaryContainer = QColor(0x00, 0x51, 0x38);
    s.onPrimaryContainer = QColor(0x8C, 0xF8, 0xC2);
    s.secondary = QColor(0xB4, 0xCC, 0xC0);
    s.onSecondary = QColor(0x1F, 0x35, 0x2C);
    s.secondaryContainer = QColor(0x35, 0x4B, 0x41);
    s.onSecondaryContainer = QColor(0xD0, 0xE8, 0xDB);
    s.tertiary = QColor(0xA1, 0xCD, 0xD8);
    s.onTertiary = QColor(0x00, 0x36, 0x3F);
    s.tertiaryContainer = QColor(0x1F, 0x4D, 0x57);
    s.onTertiaryContainer = QColor(0xBD, 0xE9, 0xF4);
    s.error = QColor(0xFF, 0xB4, 0xAB);
    s.onError = QColor(0x69, 0x00, 0x05);
    s.errorContainer = QColor(0x93, 0x00, 0x0A);
    s.onErrorContainer = QColor(0xFF, 0xDA, 0xD6);
    s.background = QColor(0x0F, 0x15, 0x12);
    s.onBackground = QColor(0xDE, 0xE4, 0xDF);
    s.surface = QColor(0x0F, 0x15, 0x12);
    s.onSurface = QColor(0xDE, 0xE4, 0xDF);
    s.surfaceVariant = QColor(0x3F, 0x49, 0x44);
    s.onSurfaceVariant = QColor(0xBE, 0xC9, 0xC3);
    s.surfaceContainerLowest = QColor(0x0A, 0x0F, 0x0C);
    s.surfaceContainerLow = QColor(0x17, 0x1D, 0x1A);
    s.surfaceContainer = QColor(0x1B, 0x21, 0x1E);
    s.surfaceContainerHigh = QColor(0x25, 0x2B, 0x28);
    s.surfaceContainerHighest = QColor(0x30, 0x36, 0x33);
    s.outline = QColor(0x89, 0x93, 0x8D);
    s.outlineVariant = QColor(0x3F, 0x49, 0x44);
    s.inverseSurface = QColor(0xDE, 0xE4, 0xDF);
    s.inverseOnSurface = QColor(0x2B, 0x32, 0x2F);
    s.scrim = QColor(0x00, 0x00, 0x00);
  } else {
    s.primary = QColor(0x00, 0x6C, 0x4C);
    s.onPrimary = QColor(0xFF, 0xFF, 0xFF);
    s.primaryContainer = QColor(0x8C, 0xF8, 0xC2);
    s.onPrimaryContainer = QColor(0x00, 0x21, 0x15);
    s.secondary = QColor(0x4B, 0x63, 0x58);
    s.onSecondary = QColor(0xFF, 0xFF, 0xFF);
    s.secondaryContainer = QColor(0xCE, 0xE9, 0xDA);
    s.onSecondaryContainer = QColor(0x08, 0x20, 0x17);
    s.tertiary = QColor(0x38, 0x65, 0x6F);
    s.onTertiary = QColor(0xFF, 0xFF, 0xFF);
    s.tertiaryContainer = QColor(0xBC, 0xE9, 0xF4);
    s.onTertiaryContainer = QColor(0x00, 0x1F, 0x25);
    s.error = QColor(0xBA, 0x1A, 0x1A);
    s.onError = QColor(0xFF, 0xFF, 0xFF);
    s.errorContainer = QColor(0xFF, 0xDA, 0xD6);
    s.onErrorContainer = QColor(0x41, 0x00, 0x02);
    s.background = QColor(0xF5, 0xFB, 0xF6);
    s.onBackground = QColor(0x17, 0x1D, 0x1A);
    s.surface = QColor(0xF5, 0xFB, 0xF6);
    s.onSurface = QColor(0x17, 0x1D, 0x1A);
    s.surfaceVariant = QColor(0xDC, 0xE5, 0xDF);
    s.onSurfaceVariant = QColor(0x40, 0x49, 0x44);
    s.surfaceContainerLowest = QColor(0xFF, 0xFF, 0xFF);
    s.surfaceContainerLow = QColor(0xEF, 0xF5, 0xF0);
    s.surfaceContainer = QColor(0xE9, 0xEF, 0xEA);
    s.surfaceContainerHigh = QColor(0xE3, 0xEA, 0xE4);
    s.surfaceContainerHighest = QColor(0xDD, 0xE4, 0xDF);
    s.outline = QColor(0x70, 0x79, 0x73);
    s.outlineVariant = QColor(0xBF, 0xC9, 0xC2);
    s.inverseSurface = QColor(0x2B, 0x32, 0x2F);
    s.inverseOnSurface = QColor(0xEF, 0xF1, 0xEE);
    s.scrim = QColor(0x00, 0x00, 0x00);
  }
  return s;
}

bool darkFor(const HostConfig& cfg) {
  if (cfg.theme == QLatin1String("dark")) return true;
  if (cfg.theme == QLatin1String("light")) return false;
  // "Follow system": Qt 6.5 exposes the platform colour scheme; on older Qt releases the
  // palette's window colour decides, which covers the Qt 6.4 based distributions.
#if QT_VERSION >= QT_VERSION_CHECK(6, 5, 0)
  if (QGuiApplication::styleHints()) {
    return QGuiApplication::styleHints()->colorScheme() != Qt::ColorScheme::Light;
  }
#endif
  if (QGuiApplication::instance()) {
    const QPalette pal = QGuiApplication::palette();
    return pal.color(QPalette::Window).lightness() < 128;
  }
  return true;
}

QString baseRules(const Scheme& s) {
  return QStringLiteral(
             "QWidget { color: %1; font-family: \"Noto Sans CJK SC\", \"Noto Sans\", \"Cantarell\", sans-serif; font-size: 14px; }"
             "QToolTip { background: %2; color: %3; border: 1px solid %4; border-radius: 8px; padding: 6px 10px; font-size: 12px; }"
             "QLineEdit, QComboBox { background: %5; color: %1; border: 1px solid %4; border-radius: 10px; padding: 7px 12px;"
             " selection-background-color: %6; selection-color: %7; }"
             "QLineEdit:focus, QComboBox:focus { border: 2px solid %6; padding: 6px 11px; }"
             "QComboBox::drop-down { border: none; width: 26px; }"
             "QComboBox QAbstractItemView { background: %5; color: %1; border: 1px solid %4; border-radius: 12px; padding: 4px;"
             " selection-background-color: %8; selection-color: %9; outline: 0; }"
             "QProgressBar { background: %10; border: none; border-radius: 4px; min-height: 8px; max-height: 8px; color: transparent; text-align: center; }"
             "QProgressBar::chunk { background: %6; border-radius: 4px; }"
             "QCheckBox { color: %1; spacing: 10px; font-size: 14px; }"
             "QCheckBox::indicator { width: 40px; height: 22px; border-radius: 11px; background: %10; border: 2px solid %11; }"
             "QCheckBox::indicator:checked { background: %6; border-color: %6; }"
             "QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }"
             "QScrollBar::handle:vertical { background: %11; border-radius: 4px; min-height: 32px; }"
             "QScrollBar::handle:vertical:hover { background: %12; }"
             "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
             "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }"
             "QScrollBar:horizontal { height: 0; }"
             "QPlainTextEdit, QListWidget { background: %13; color: %14; border: 1px solid %4; border-radius: 14px; padding: 6px; }"
             "QPlainTextEdit { font-family: \"DejaVu Sans Mono\", monospace; font-size: 12px; }"
             "QMessageBox, QInputDialog { background: %14; }"
             "QMessageBox QLabel, QInputDialog QLabel { color: %1; font-size: 14px; }"
             "QMessageBox QPushButton, QInputDialog QPushButton { background: %5; color: %7; border: none;"
             " border-radius: 20px; padding: 8px 22px; font-weight: 700; margin: 6px; }"
             "QPushButton { font-size: 14px; }")
      .arg(hex(s.onSurface), hex(s.surfaceContainerHigh), hex(s.onSurface), hex(s.outlineVariant),
           hex(s.surfaceContainerHigh), hex(s.primary), hex(s.onPrimary), hex(s.secondaryContainer),
           hex(s.onSecondaryContainer), hex(s.surfaceContainerHighest), hex(s.outline),
           hex(s.onSurfaceVariant), hex(s.surfaceContainerLowest), hex(s.onSurfaceVariant),
           hex(s.surfaceContainerHigh));
}

}  // namespace md3

Md3Switch::Md3Switch(QWidget* parent) : QCheckBox(parent) {
  setCursor(Qt::PointingHandCursor);
  setFixedSize(54, 32);
  connect(this, &QCheckBox::toggled, this, [this] { update(); });
}

QSize Md3Switch::sizeHint() const { return QSize(54, 32); }

void Md3Switch::paintEvent(QPaintEvent*) {
  QPainter p(this);
  p.setRenderHint(QPainter::Antialiasing);
  const md3::Scheme s = md3::scheme(dark_);
  const bool on = isChecked();
  if (!isEnabled()) p.setOpacity(0.42);
  const QRectF track(1.0, 3.0, 52.0, 26.0);
  if (on) {
    p.setPen(Qt::NoPen);
    p.setBrush(s.primary);
    p.drawRoundedRect(track, 13, 13);
    const QRectF thumb(track.right() - 4.0 - 24.0, 4.0, 24.0, 24.0);
    p.setBrush(s.onPrimary);
    p.drawEllipse(thumb);
  } else {
    p.setPen(QPen(s.outline, 2.0));
    p.setBrush(s.surfaceContainerHighest);
    p.drawRoundedRect(track, 13, 13);
    const QRectF thumb(track.left() + 7.0, 4.0 + 4.0, 16.0, 16.0);
    p.setPen(Qt::NoPen);
    p.setBrush(s.onSurfaceVariant);
    p.drawEllipse(thumb);
  }
}
