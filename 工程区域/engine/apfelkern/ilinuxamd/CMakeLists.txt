# SPDX-License-Identifier: GPL-3.0-or-later
# iLinuxAMD native host: a single application executable.

set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)
set(CMAKE_AUTOUIC ON)

set(ILINUXAMD_SOURCES
  HostConfig.cpp
  FirmwareWorker.cpp
  GuestLocale.cpp
  NetworkCheck.cpp
  MacPanelView.cpp
  SetupGuide.cpp
  MacSettingsDialog.cpp
  HostWindow.cpp
  SystemComponents.cpp
  Md3.cpp
  NativeFileDialog.cpp
  main.cpp
  ../shell/PanelLink.cpp
  ../shell/PanelView.cpp
  ../shell/ClipboardShare.cpp
  assets/icons.qrc
)

add_executable(ilinuxamd ${ILINUXAMD_SOURCES})
target_include_directories(ilinuxamd PRIVATE
  ${CMAKE_CURRENT_SOURCE_DIR}
  ${CMAKE_CURRENT_SOURCE_DIR}/../shell
  ${CMAKE_SOURCE_DIR}/link
)
target_link_libraries(ilinuxamd PRIVATE Qt6::Widgets Qt6::Network Qt6::DBus)
install(TARGETS ilinuxamd RUNTIME DESTINATION bin)
