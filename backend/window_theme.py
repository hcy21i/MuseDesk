from ctypes import byref, c_int, c_uint32, c_void_p, sizeof, windll
import sys
import winreg

DARK_BG = "#0f1116"
LIGHT_BG = "#f7f8fa"
DARK_BORDER = "#252a35"
LIGHT_BORDER = "#e6e9ef"
DARK_TEXT = "#eceff4"
LIGHT_TEXT = "#111827"
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1 = 19
_DWMWA_BORDER_COLOR = 34
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36
_WM_NCACTIVATE = 0x0086
_SWP_FRAMECHANGED_FLAGS = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020


def _colorref(hex_color: str) -> int:
    value = hex_color.lstrip("#")
    r, g, b = int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
    return r | (g << 8) | (b << 16)


def system_prefers_dark() -> bool:
    """Read Windows app light/dark preference from the current user's Personalize registry key."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except (OSError, ValueError, TypeError):
        return False


def resolve_dark_mode(theme: str | None) -> bool:
    """Resolve explicit or system theme preference into a dark-mode boolean."""
    if theme == "dark":
        return True
    if theme == "light":
        return False
    return system_prefers_dark()


def apply_native_dark_titlebar(hwnd: int, dark: bool) -> bool:
    """Enable or disable Windows immersive dark title bar and matching frame colors."""
    if not hwnd:
        return False
    try:
        handle = c_void_p(int(hwnd))
        enabled = c_int(1 if dark else 0)
        dwm = windll.dwmapi
        applied = False
        for attr in (_DWMWA_USE_IMMERSIVE_DARK_MODE, _DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1):
            if dwm.DwmSetWindowAttribute(handle, attr, byref(enabled), sizeof(enabled)) == 0:
                applied = True
                break
        if sys.getwindowsversion().build >= 22000:
            # Windows 11 supports custom caption, border, and title text colors.
            caption = c_uint32(_colorref(DARK_BG if dark else LIGHT_BG))
            border = c_uint32(_colorref(DARK_BORDER if dark else LIGHT_BORDER))
            text = c_uint32(_colorref(DARK_TEXT if dark else LIGHT_TEXT))
            for attr, color in (
                (_DWMWA_CAPTION_COLOR, caption),
                (_DWMWA_BORDER_COLOR, border),
                (_DWMWA_TEXT_COLOR, text),
            ):
                dwm.DwmSetWindowAttribute(handle, attr, byref(color), sizeof(color))
        if applied:
            user = windll.user32
            user.SetWindowPos(handle, c_void_p(0), 0, 0, 0, 0, _SWP_FRAMECHANGED_FLAGS)
            # Windows 10 requires a non-client reactivation message to repaint the caption bar.
            active = 1 if user.GetForegroundWindow() == hwnd else 0
            user.SendMessageW(handle, _WM_NCACTIVATE, 0, 0)
            user.SendMessageW(handle, _WM_NCACTIVATE, active, 0)
            return True
    except (OSError, ValueError, TypeError, AttributeError):
        return False
    return False


def apply_form_theme(form, dark: bool) -> bool:
    """Apply dark or light background color and native title bar theme to a WinForms form."""
    if form is None or getattr(form, "IsDisposed", False):
        return False
    from System.Drawing import ColorTranslator

    form.BackColor = ColorTranslator.FromHtml(DARK_BG if dark else LIGHT_BG)
    handle = form.Handle
    hwnd = handle.ToInt64() if hasattr(handle, "ToInt64") else int(handle)
    return apply_native_dark_titlebar(hwnd, dark)
