"""Screen geometry and process-tree metrics for the desktop workbench."""
from math import ceil, sqrt
from time import perf_counter

import psutil


# Single-window preferred size and fraction left as a margin on each edge.
SIZES = {"compact": (720, 560, 12), "standard": (900, 720, 5), "wide": (1160, 820, 2)}


def window_title(account):
    group = account.get("group")
    return account["name"] + (f" · {group}" if group else "") + " · Muse Desk"


def performance_mode(ui):
    mode = ui.get("performanceMode")
    if mode in ("eco", "balanced", "performance"):
        return mode
    return "eco" if ui.get("singleAccountMode") is True else "balanced"


def windowed_area(area, size="standard"):
    left, top, width, height = area
    margin = SIZES[size][2]
    dx, dy = width * margin // 100, height * margin // 100
    return left + dx, top + dy, width - 2 * dx, height - 2 * dy


def centered(area, width, height, size="standard"):
    left, top, available_width, available_height = windowed_area(area, size)
    width, height = min(width, available_width), min(height, available_height)
    return left + (available_width - width) // 2, top + (available_height - height) // 2, width, height


def place_workbench(form):
    from System.Drawing import Size
    from System.Windows.Forms import FormStartPosition, Screen
    area = Screen.PrimaryScreen.WorkingArea
    bounds = centered((area.X, area.Y, area.Width, area.Height), form.Width, form.Height)
    form.StartPosition = FormStartPosition.Manual
    form.MinimumSize = Size(min(form.MinimumSize.Width, bounds[2]), min(form.MinimumSize.Height, bounds[3]))
    form.SetBounds(*bounds)


def fit(bounds, area):
    x, y, width, height = bounds
    left, top, available_width, available_height = area
    # Migrate the old edge-to-edge layouts without moving hand-placed windows.
    for count in (2, 4):
        old = _grid(area, count, 0)
        if tuple(bounds) in old:
            return _grid(windowed_area(area), count, _gap(area))[old.index(tuple(bounds))]
    if width >= available_width or height >= available_height:
        return centered(area, width, height)
    width = min(available_width, max(300, width))
    height = min(available_height, max(200, height))
    return (min(max(x, left), left + available_width - width),
            min(max(y, top), top + available_height - height), width, height)


def _gap(area):
    return min(16, min(area[2:]) // 80)


def tiles(area, count, columns=None, size="standard"):
    if count < 1 or size not in SIZES:
        raise ValueError("请选择账号和有效的窗口尺寸。")
    if columns is not None and (type(columns) is not int or not 1 <= columns <= count):
        raise ValueError("每行窗口数必须在 1 和所选账号数之间。")
    if count == 1:
        return [centered(area, *SIZES[size][:2], size)]
    target = windowed_area(area, size)
    result = pane_bounds(target, count, columns, _gap(area))
    if any(w < 300 or h < 200 for _, _, w, h in result):
        raise ValueError("窗口过小，请调整每行数量、选择宽松尺寸或减少账号。")
    return result


def pane_bounds(target, count, columns, gap=4):
    if count == 3 and columns is None:
        left, right = _grid(target, 2, gap)
        return [left, *_grid(right, 2, gap, 1)]
    return _grid(target, count, gap, min(count, columns or ceil(sqrt(count))))


def _grid(area, count, gap, columns=2):
    left, top, width, height = area
    rows = ceil(count / columns)
    width -= gap * (columns - 1)
    height -= gap * (rows - 1)
    return [(left + col * width // columns + col * gap, top + row * height // rows + row * gap,
             (col + 1) * width // columns - col * width // columns,
             (row + 1) * height // rows - row * height // rows)
            for row, col in (divmod(i, columns) for i in range(count))]


def screens():
    from System.Windows.Forms import Screen
    result = []
    for screen in Screen.AllScreens:
        area = screen.WorkingArea
        result.append({"id": str(screen.DeviceName), "primary": bool(screen.Primary),
                       "area": [area.X, area.Y, area.Width, area.Height]})
    return sorted(result, key=lambda item: not item["primary"])


class ResourceMeter:
    def __init__(self):
        self.parent = psutil.Process()
        self.last = {}
        self.sampled = None

    def sample(self):
        now = perf_counter()
        current = {}
        rss = 0
        delta = 0
        for proc in [self.parent, *self.parent.children(recursive=True)]:
            try:
                with proc.oneshot():
                    key = (proc.pid, proc.create_time())
                    cpu = proc.cpu_times()
                    memory = proc.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            current[key] = cpu.user + cpu.system
            delta += max(0, current[key] - self.last.get(key, current[key]))
            rss += memory
        percent = None
        if self.sampled is not None and now > self.sampled:
            percent = round(min(100, delta * 100 / (now - self.sampled) / (psutil.cpu_count() or 1)), 1)
        self.last, self.sampled = current, now
        return {"memory": rss, "cpu": percent, "processes": len(current)}
