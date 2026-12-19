cmake_minimum_required(VERSION 3.24)
project(AstraNotesDesktop LANGUAGES CXX)
if(NOT WIN32 OR NOT MSVC OR NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "The desktop host currently targets MSVC Windows x64")
endif()
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
add_compile_definitions(NOMINMAX WIN32_LEAN_AND_MEAN)
add_compile_options(/utf-8 /bigobj /permissive- /Zc:__cplusplus)
set(SDK "${CMAKE_CURRENT_SOURCE_DIR}/../.local/desktop-sdk" CACHE PATH "Dependency source directory")
set(MIA "${SDK}/MiaCode-2.0.1")
set(WV "${SDK}/webview2-1.0.4402.50/build/native")
set(MIACODE_BUILD_APP OFF CACHE BOOL "" FORCE)
set(MIACODE_PREVIEW_MULTIMEDIA ON CACHE BOOL "" FORCE)
find_package(Qt6 6.10.2 REQUIRED COMPONENTS Core Gui Widgets Qml Quick QuickPrivate Multimedia ShaderTools)
add_subdirectory("${MIA}" mia EXCLUDE_FROM_ALL)

# The upstream preview-only build leaves audio to its host. Reuse the desktop
# backend directly, without the editor UI or the video export workers.
file(GLOB AUDIO_SOURCES CONFIGURE_DEPENDS "${MIA}/src/audio/bass/*.cpp" "${MIA}/src/audio/*.cpp")
add_library(astra_audio STATIC ${AUDIO_SOURCES})
target_include_directories(astra_audio PUBLIC "${MIA}/third_party/bass/include")
target_link_libraries(astra_audio PUBLIC miacode_scene Qt6::Multimedia
    "${MIA}/third_party/bass/lib/win64/bass.lib"
    "${MIA}/third_party/bass/lib/win64/bassmix.lib" ole32 avrt)

add_executable(AstraNotes WIN32 main.cpp stage.cpp)
target_include_directories(AstraNotes PRIVATE "${WV}/include")
target_link_libraries(AstraNotes PRIVATE miacode_preview_quick astra_audio
    Qt6::Widgets Qt6::Multimedia "${WV}/x64/WebView2LoaderStatic.lib"
    user32 ole32 shell32 shlwapi version delayimp)
target_link_options(AstraNotes PRIVATE /DELAYLOAD:bass.dll /DELAYLOAD:bassmix.dll)
