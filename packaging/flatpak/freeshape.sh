#!/bin/sh
# Starts FreeShape inside the Flatpak (as the AppImage's AppRun does). X11 (XWayland on Wayland desktops) is
# preferred, since FreeShape's OpenGL calls go through GLX; native Wayland (EGL) is the fallback.
if [ -z "${QT_QPA_PLATFORM:-}" ]; then
  if [ -n "${DISPLAY:-}" ]; then
    export QT_QPA_PLATFORM=xcb
    export PYOPENGL_PLATFORM="${PYOPENGL_PLATFORM:-glx}"
  elif [ -n "${WAYLAND_DISPLAY:-}" ]; then
    export QT_QPA_PLATFORM=wayland
    export PYOPENGL_PLATFORM="${PYOPENGL_PLATFORM:-egl}"
  fi
fi
exec /app/lib/freeshape/FreeShape "$@"
