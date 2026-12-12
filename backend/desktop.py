"""Windows-only desktop integration for Muse Desk."""
import base64
import ctypes
from ctypes import wintypes
from io import BytesIO
from threading import Event, Thread

from PIL import ImageGrab


def register_launcher(launch):
    """Own the hotkey on a dedicated message queue, never on a WebView thread."""
    ready = Event()
    thread_id = []

    def listen():
        user = ctypes.windll.user32
        if not user.RegisterHotKey(None, 1, 0x4003, ord("K")):  # no repeat, Ctrl+Alt
            ready.set()
            return
        thread_id.append(ctypes.windll.kernel32.GetCurrentThreadId())
        ready.set()
        msg = wintypes.MSG()
        try:
            while user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312:
                    launch()
        finally:
            user.UnregisterHotKey(None, 1)

    Thread(target=listen, daemon=True).start()
    ready.wait(2)
    if thread_id:
        return lambda: ctypes.windll.user32.PostThreadMessageW(thread_id[0], 0x0012, 0, 0)
    return None


def capture_region():
    """Select a rectangle on a frozen virtual desktop. Keep the image in memory."""
    from System import Array, Byte
    from System.Drawing import Bitmap, Color, Pen, Rectangle
    from System.IO import MemoryStream
    from System.Windows.Forms import (Cursors, DialogResult, Form, FormBorderStyle,
                                      FormStartPosition, Keys, MouseButtons, SystemInformation)

    screen = SystemInformation.VirtualScreen
    image = ImageGrab.grab(all_screens=True)
    raw = BytesIO()
    image.save(raw, format="BMP")
    stream = MemoryStream(Array[Byte](raw.getvalue()))
    bitmap = Bitmap(stream)
    overlay = Form()
    overlay.FormBorderStyle = getattr(FormBorderStyle, "None")
    overlay.StartPosition = FormStartPosition.Manual
    overlay.Bounds = screen
    overlay.TopMost = True
    overlay.ShowInTaskbar = False
    overlay.Cursor = Cursors.Cross
    start = selection = None
    pen = Pen(Color.DodgerBlue, 3)

    def down(_, e):
        nonlocal start
        if e.Button == MouseButtons.Right:
            overlay.DialogResult = DialogResult.Cancel
        else:
            start = e.Location

    def move(_, e):
        nonlocal selection
        if start is not None:
            selection = Rectangle(min(start.X, e.X), min(start.Y, e.Y),
                                  abs(e.X - start.X), abs(e.Y - start.Y))
            overlay.Invalidate()

    def paint(_, e):
        e.Graphics.DrawImage(bitmap, overlay.ClientRectangle)
        if selection is not None:
            e.Graphics.DrawRectangle(pen, selection)

    def up(_, e):
        move(_, e)
        if selection is not None and selection.Width > 3 and selection.Height > 3:
            overlay.DialogResult = DialogResult.OK
        else:
            overlay.DialogResult = DialogResult.Cancel

    def key(_, e):
        if e.KeyCode == Keys.Escape:
            overlay.DialogResult = DialogResult.Cancel

    overlay.MouseDown += down
    overlay.MouseMove += move
    overlay.MouseUp += up
    overlay.Paint += paint
    overlay.KeyDown += key
    try:
        if overlay.ShowDialog() != DialogResult.OK:
            return None
        sx, sy = image.width / overlay.ClientSize.Width, image.height / overlay.ClientSize.Height
        box = (round(selection.Left * sx), round(selection.Top * sy),
               round(selection.Right * sx), round(selection.Bottom * sy))
        crop = image.crop(box)
        output = BytesIO()
        crop.save(output, format="PNG")
        return base64.b64encode(output.getvalue()).decode("ascii")
    finally:
        overlay.Dispose()
        pen.Dispose()
        bitmap.Dispose()
        stream.Dispose()
        image.close()
