from PIL import Image, ImageDraw
import pystray

from backend.store import ASSETS


def start_tray(window, exit_app):
    icon_path = ASSETS / "assets" / "musedesk.png"
    if icon_path.is_file():
        with Image.open(icon_path) as source:
            image = source.convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
    else:
        image = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((2, 2, 61, 61), radius=15, fill="#504fd0")
        for offset in (22, 14, 6):
            draw.line(((15, 27 + offset), (32, 36 + offset), (49, 27 + offset)),
                      fill="#ffffff", width=3, joint="curve")
        draw.line(((15, 33), (32, 23), (49, 33)), fill="#ffffff", width=3, joint="curve")

    icon = pystray.Icon("MuseDesk", image, "Muse Desk", pystray.Menu(
        pystray.MenuItem("打开 Muse Desk", lambda: window.show(), default=True),
        pystray.MenuItem("退出", exit_app),
    ))
    icon.run_detached()
    return icon
