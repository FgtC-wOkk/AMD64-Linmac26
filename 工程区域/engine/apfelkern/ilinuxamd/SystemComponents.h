// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QString>

namespace il {

// Makes sure a prepared Intel root has the App cryptex (Safari and the apps that live in
// the cryptex) and the /Applications links that point into it. Prepared roots from older
// versions can miss both; the installer still holds the cryptex, so it is unpacked once.
// Missing installer or helpers leave the root as it is and are reported in `note`, not as
// a failure: the desktop still boots without Safari.
bool ensureAppComponents(const QString& root, const QString& installerPath, const QString& fwprepPath,
                         QString* note);

}  // namespace il
