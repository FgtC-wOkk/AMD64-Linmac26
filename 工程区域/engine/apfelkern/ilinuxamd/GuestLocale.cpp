// SPDX-License-Identifier: GPL-3.0-or-later
#include "GuestLocale.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QMap>
#include <QSaveFile>
#include <QStringList>
#include <QVector>
#include <QXmlStreamReader>
#include <functional>
#include <cstring>

namespace il {

namespace {

// ---------------------------------------------------------------------------
// A small property-list reader/writer.
//
// macOS keeps its preferences as binary plists (bplist00), and the interface language comes
// from the user domain (/Users/<user>/Library/Preferences/.GlobalPreferences.plist). The file
// is therefore read, the language keys changed and the remaining settings written back.
// ---------------------------------------------------------------------------
struct PlistValue {
  enum Kind { Null, Bool, Int, Real, Str, Data, Array, Dict };
  Kind kind = Null;
  bool b = false;
  long long i = 0;
  double d = 0.0;
  QString s;
  QByteArray data;
  QVector<PlistValue> array;
  QVector<QPair<QString, PlistValue>> dict;

  const PlistValue* find(const QString& key) const {
    for (const auto& kv : dict)
      if (kv.first == key) return &kv.second;
    return nullptr;
  }
  void set(const QString& key, const PlistValue& v) {
    for (auto& kv : dict)
      if (kv.first == key) { kv.second = v; return; }
    dict.append({key, v});
  }
};

PlistValue makeStr(const QString& v) { PlistValue p; p.kind = PlistValue::Str; p.s = v; return p; }
PlistValue makeBool(bool v) { PlistValue p; p.kind = PlistValue::Bool; p.b = v; return p; }
PlistValue makeInt(long long v) { PlistValue p; p.kind = PlistValue::Int; p.i = v; return p; }

// ---- binary plist (bplist00) reader ----
class BinaryPlist {
 public:
  bool parse(const QByteArray& blob, PlistValue& out) {
    blob_ = blob;
    if (blob_.size() < 40 || !blob_.startsWith("bplist00")) return false;
    const int trailer = blob_.size() - 32;
    offsetSize_ = static_cast<quint8>(blob_.at(trailer + 6));
    objectRefSize_ = static_cast<quint8>(blob_.at(trailer + 7));
    numObjects_ = readBigEndian(trailer + 8, 8);
    topObject_ = readBigEndian(trailer + 16, 8);
    const quint64 tableOffset = readBigEndian(trailer + 24, 8);
    if (offsetSize_ == 0 || objectRefSize_ == 0 || tableOffset == 0) return false;
    offsets_.reserve(static_cast<int>(numObjects_));
    for (quint64 i = 0; i < numObjects_; ++i)
      offsets_.append(static_cast<quint32>(readBigEndian(static_cast<quint64>(tableOffset) + i * offsetSize_, offsetSize_)));
    out = readObject(topObject_, 0);
    return true;
  }

 private:
  QByteArray blob_;
  QVector<quint32> offsets_;
  quint64 numObjects_ = 0, topObject_ = 0;
  quint8 offsetSize_ = 0, objectRefSize_ = 0;

  quint64 readBigEndian(quint64 pos, quint64 width) const {
    quint64 v = 0;
    for (quint64 i = 0; i < width && pos + i < static_cast<quint64>(blob_.size()); ++i)
      v = (v << 8) | static_cast<quint8>(blob_.at(static_cast<qsizetype>(pos + i)));
    return v;
  }
  quint32 readRef(quint64 pos) const {
    return static_cast<quint32>(readBigEndian(pos, objectRefSize_));
  }

  PlistValue readObject(quint32 index, int depth) {
    PlistValue out;
    if (depth > 32 || index >= offsets_.size()) return out;
    const quint64 base = offsets_.at(index);
    if (base >= static_cast<quint64>(blob_.size())) return out;
    const quint8 marker = static_cast<quint8>(blob_.at(static_cast<qsizetype>(base)));
    const quint8 high = marker & 0xF0, low = marker & 0x0F;
    switch (high) {
      case 0x00:
        if (low == 0x08) { out.kind = PlistValue::Bool; out.b = false; }
        else if (low == 0x09) { out.kind = PlistValue::Bool; out.b = true; }
        else out.kind = PlistValue::Null;
        return out;
      case 0x10: {  // integer, 2^low bytes
        const int width = 1 << low;
        out.kind = PlistValue::Int;
        out.i = static_cast<long long>(readBigEndian(base + 1, width));
        return out;
      }
      case 0x20: {  // real
        const int width = 1 << low;
        quint64 bits = readBigEndian(base + 1, width);
        if (width == 4) {
          const float f = static_cast<float>(bits);
          out.d = f;
        } else {
          out.d = 0.0;
          memcpy(&out.d, &bits, 8);
        }
        out.kind = PlistValue::Real;
        return out;
      }
      case 0x40: {  // array
        const quint64 count = low;
        out.kind = PlistValue::Array;
        for (quint64 i = 0; i < count; ++i) out.array.append(readObject(readRef(base + 1 + i * objectRefSize_), depth + 1));
        return out;
      }
      case 0x50: {  // dictionary
        const quint64 count = low;
        out.kind = PlistValue::Dict;
        for (quint64 i = 0; i < count; ++i) {
          const quint64 kv = base + 1 + i * objectRefSize_ * 2;
          const QString key = readObject(readRef(kv), depth + 1).s;
          const PlistValue value = readObject(readRef(kv + objectRefSize_), depth + 1);
          out.dict.append({key, value});
        }
        return out;
      }
      case 0x60: {  // ASCII string
        const quint64 len = low;
        out.kind = PlistValue::Str;
        out.s = QString::fromLatin1(blob_.mid(static_cast<qsizetype>(base + 1), static_cast<qsizetype>(len)));
        return out;
      }
      case 0x80: {  // UID
        out.kind = PlistValue::Int;
        out.i = static_cast<long long>(low) + 1;
        return out;
      }
      case 0xA0: {  // data
        const quint64 len = low;
        out.kind = PlistValue::Data;
        out.data = blob_.mid(static_cast<qsizetype>(base + 1), static_cast<qsizetype>(len));
        return out;
      }
      case 0xC0: {  // UTF-16BE string
        const quint64 len = low;
        out.kind = PlistValue::Str;
        QString s;
        for (quint64 i = 0; i < len; ++i) {
          const quint64 unit = readBigEndian(base + 1 + i * 2, 2);
          if (unit >= 0xD800 && unit <= 0xDBFF && i + 1 < len) {
            const quint64 low = readBigEndian(base + 1 + (i + 1) * 2, 2);
            ++i;
            const char32_t cp = static_cast<char32_t>(0x10000 + ((unit - 0xD800) << 10) + (low - 0xDC00));
            s.append(QString::fromUcs4(&cp, 1));
          } else {
            s.append(QChar(static_cast<char16_t>(unit)));
          }
        }
        out.s = s;
        return out;
      }
      default:
        out.kind = PlistValue::Null;
        return out;
    }
  }
};

void appendValue(QVector<PlistValue>& stack, const QString& key, const PlistValue& v) {
  if (stack.isEmpty()) return;
  PlistValue& top = stack.last();
  if (top.kind == PlistValue::Array) {
    top.array.append(v);
  } else if (top.kind == PlistValue::Dict) {
    if (!key.isEmpty()) top.set(key, v);
  }
}

// ---- XML plist reader (for files we wrote earlier) ----
bool parseXmlPlist(const QByteArray& blob, PlistValue& out) {
  QXmlStreamReader xml(blob);
  QVector<PlistValue> stack;
  QString pendingKey;
  while (!xml.atEnd()) {
    xml.readNext();
    if (xml.isStartElement()) {
      const QString n = xml.name().toString();
      if (n == QLatin1String("key")) {
        pendingKey = xml.readElementText();
      } else if (n == QLatin1String("dict")) {
        PlistValue v; v.kind = PlistValue::Dict;
        stack.append(v);
      } else if (n == QLatin1String("array")) {
        PlistValue v; v.kind = PlistValue::Array;
        stack.append(v);
      } else if (n == QLatin1String("string")) {
        PlistValue v = makeStr(xml.readElementText());
        appendValue(stack, pendingKey, v); pendingKey.clear();
      } else if (n == QLatin1String("true") || n == QLatin1String("false")) {
        PlistValue v = makeBool(n == QLatin1String("true"));
        appendValue(stack, pendingKey, v); pendingKey.clear();
      } else if (n == QLatin1String("integer")) {
        PlistValue v = makeInt(xml.readElementText().toLongLong());
        appendValue(stack, pendingKey, v); pendingKey.clear();
      } else if (n == QLatin1String("real")) {
        PlistValue v; v.kind = PlistValue::Real; v.d = xml.readElementText().toDouble();
        appendValue(stack, pendingKey, v); pendingKey.clear();
      } else if (n == QLatin1String("data")) {
        PlistValue v; v.kind = PlistValue::Data;
        v.data = QByteArray::fromBase64(xml.readElementText().toLatin1());
        appendValue(stack, pendingKey, v); pendingKey.clear();
      }
    } else if (xml.isEndElement()) {
      const QString n = xml.name().toString();
      if (n == QLatin1String("dict") || n == QLatin1String("array")) {
        if (!stack.isEmpty()) {
          const PlistValue v = stack.takeLast();
          appendValue(stack, pendingKey, v);
          pendingKey.clear();
        }
      }
    }
  }
  if (stack.isEmpty()) return false;
  out = stack.first();
  return true;
}

}  // namespace

QString xmlEscape(const QString& s) {
  QString out = s;
  out.replace(QLatin1Char('&'), QLatin1String("&amp;"));
  out.replace(QLatin1Char('<'), QLatin1String("&lt;"));
  out.replace(QLatin1Char('>'), QLatin1String("&gt;"));
  return out;
}

QString plistXml(const PlistValue& root) {
  QString out;
  out += QStringLiteral("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n");
  out += QStringLiteral("<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" "
                        "\"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n");
  out += QStringLiteral("<plist version=\"1.0\">\n");
  std::function<void(const PlistValue&, int)> write = [&](const PlistValue& v, int indent) {
    const QString pad(indent, QLatin1Char('\t'));
    switch (v.kind) {
      case PlistValue::Dict:
        out += pad + QStringLiteral("<dict>\n");
        for (const auto& kv : v.dict) {
          out += pad + QStringLiteral("\t<key>%1</key>\n").arg(xmlEscape(kv.first));
          write(kv.second, indent + 1);
        }
        out += pad + QStringLiteral("</dict>\n");
        break;
      case PlistValue::Array:
        out += pad + QStringLiteral("<array>\n");
        for (const PlistValue& e : v.array) write(e, indent + 1);
        out += pad + QStringLiteral("</array>\n");
        break;
      case PlistValue::Str:
        out += pad + QStringLiteral("<string>%1</string>\n").arg(xmlEscape(v.s));
        break;
      case PlistValue::Bool:
        out += pad + QStringLiteral("<%1/>\n").arg(v.b ? "true" : "false");
        break;
      case PlistValue::Int:
        out += pad + QStringLiteral("<integer>%1</integer>\n").arg(v.i);
        break;
      case PlistValue::Real:
        out += pad + QStringLiteral("<real>%1</real>\n").arg(v.d);
        break;
      case PlistValue::Data:
        out += pad + QStringLiteral("<data>%1</data>\n").arg(QString::fromLatin1(v.data.toBase64()));
        break;
      default:
        out += pad + QStringLiteral("<string></string>\n");
        break;
    }
  };
  write(root, 0);
  out += QStringLiteral("</plist>\n");
  return out;
}

bool loadPlist(const QString& path, PlistValue& out) {
  QFile f(path);
  if (!f.open(QIODevice::ReadOnly)) return false;
  const QByteArray blob = f.readAll();
  if (blob.startsWith("bplist")) {
    BinaryPlist bp;
    return bp.parse(blob, out);
  }
  return parseXmlPlist(blob, out);
}

bool applyGuestLocale(const QString& root, const QString& code, QString* error) {
  if (root.isEmpty() || !QFileInfo(root).isDir()) {
    if (error) *error = QObject::tr("系统目录不存在。");
    return false;
  }
  QStringList languages;
  QString locale;
  if (code == QStringLiteral("zh")) {
    languages = {QStringLiteral("zh-Hans"), QStringLiteral("zh-Hans-001"), QStringLiteral("en-US")};
    locale = QStringLiteral("zh_CN");
  } else if (code == QStringLiteral("en")) {
    languages = {QStringLiteral("en-US"), QStringLiteral("en-GB")};
    locale = QStringLiteral("en_US");
  } else {
    languages = {QStringLiteral("zh-Hans"), QStringLiteral("zh-Hans-001"), QStringLiteral("en-US")};
    locale = QStringLiteral("zh_CN");
  }

  // The system-wide domain and the guest user's own domain both carry the language; macOS
  // reads the user domain, so both files are written.
  const QStringList paths = {
      root + QStringLiteral("/Library/Preferences/.GlobalPreferences.plist"),
      root + QStringLiteral("/Users/darwin/Library/Preferences/.GlobalPreferences.plist"),
  };
  for (const QString& path : paths) {
    PlistValue prefs;
    if (!loadPlist(path, prefs) || prefs.kind != PlistValue::Dict) {
      prefs = PlistValue();
      prefs.kind = PlistValue::Dict;
    }
    PlistValue langs;
    langs.kind = PlistValue::Array;
    for (const QString& l : languages) langs.array.append(makeStr(l));
    prefs.set(QStringLiteral("AppleLanguages"), langs);
    prefs.set(QStringLiteral("AppleLocale"), makeStr(locale));
    if (!prefs.find(QStringLiteral("AppleTextDirection"))) prefs.set(QStringLiteral("AppleTextDirection"), makeBool(false));
    if (!prefs.find(QStringLiteral("CADeviceUseCIF10"))) prefs.set(QStringLiteral("CADeviceUseCIF10"), makeBool(false));
    if (!prefs.find(QStringLiteral("CAUseSWCursor"))) prefs.set(QStringLiteral("CAUseSWCursor"), makeBool(true));
    if (!prefs.find(QStringLiteral("CAEnableDeepFramebuffer"))) prefs.set(QStringLiteral("CAEnableDeepFramebuffer"), makeBool(false));

    QDir().mkpath(QFileInfo(path).absolutePath());
    QSaveFile out(path);
    if (!out.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
      if (error) *error = out.errorString();
      return false;
    }
    out.write(plistXml(prefs).toUtf8());
    if (!out.commit()) {
      if (error) *error = out.errorString();
      return false;
    }
    QFile::setPermissions(path, QFile::ReadOwner | QFile::WriteOwner | QFile::ReadGroup | QFile::ReadOther);
  }
  return true;
}

QString guestLocaleInRoot(const QString& root) {
  const QString path = root + QStringLiteral("/Users/darwin/Library/Preferences/.GlobalPreferences.plist");
  if (!QFileInfo(path).isFile()) return QString();
  PlistValue prefs;
  if (!loadPlist(path, prefs) || prefs.kind != PlistValue::Dict) return QString();
  const PlistValue* loc = prefs.find(QStringLiteral("AppleLocale"));
  if (!loc || loc->kind != PlistValue::Str) return QString();
  if (loc->s.startsWith(QStringLiteral("zh"))) return QStringLiteral("zh");
  if (loc->s.startsWith(QStringLiteral("en"))) return QStringLiteral("en");
  return QString();
}

}  // namespace il
