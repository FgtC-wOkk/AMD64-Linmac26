# SPDX-License-Identifier: GPL-3.0-or-later

cmake_minimum_required(VERSION 3.22)
project(apfelkern LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin)
add_compile_options(-Wall -Wextra -Wno-unused-parameter)

# The kernel side (kernel/CMakeLists.txt) is its own project, built with the Android NDK
# by scripts/build-kernel.sh: static programs with all their code below 4 GiB.

# The stand-in for ikernel until the x86_64 port runs guest code (PLAN.md, phase 2).
add_executable(ikernel-stub kernel/stub/ikernel_stub.cpp)
target_include_directories(ikernel-stub PRIVATE link)

# The shipped iLinuxAMD host is the PySide6 interface in ilinuxamd_py/ (pure Python:
# no compilation step).  The old C++/Qt shell (shell/, ilinuxamd/) is kept as a
# reference build and is off by default, so configuring this project does not
# require the Qt 6 development packages.
option(BUILD_LEGACY_APFELKERN "Build the legacy C++/Qt desktop shell" OFF)
option(BUILD_ILINUXAMD "Build the legacy native C++ iLinuxAMD host" OFF)

if(BUILD_LEGACY_APFELKERN OR BUILD_ILINUXAMD)
  set(CMAKE_AUTOMOC ON)
  find_package(Qt6 REQUIRED COMPONENTS Widgets Network DBus)
endif()

if(BUILD_LEGACY_APFELKERN)
  add_executable(apfelkern
    shell/main.cpp
    shell/MainWindow.cpp
    shell/ClipboardShare.cpp
    shell/Configuration.cpp
    shell/ConfigurationDialog.cpp
    shell/PanelLink.cpp
    shell/PanelView.cpp
    shell/SetupAssistant.cpp
  )
  target_include_directories(apfelkern PRIVATE link)
  target_link_libraries(apfelkern PRIVATE Qt6::Widgets Qt6::Network)
endif()

if(BUILD_ILINUXAMD)
  add_subdirectory(ilinuxamd)
endif()
