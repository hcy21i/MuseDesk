"""Screen geometry and process-tree metrics for the desktop workbench."""
from time import perf_counter

import psutil


def performance_mode(ui):
    mode = ui.get("performanceMode")
    if mode in ("eco", "balanced", "performance"):
        return mode
    return "eco" if ui.get("singleAccountMode") is True else "balanced"


def fit(bounds, area):
    x, y, width, height = bounds
    left, top, available_width, available_height = area
    width = min(available_width, max(300, width))
    height = min(available_height, max(200, height))
    return (min(max(x, left), left + available_width - width),
            min(max(y, top), top + available_height - height), width, height)


def tiles(area, count):
    if count not in (2, 4):
        raise ValueError("请选择两个或四个账号。")
    left, top, width, height = area
    rows = count // 2
    return [(left + col * width // 2, top + row * height // rows,
             (col + 1) * width // 2 - col * width // 2,
             (row + 1) * height // rows - row * height // rows)
            for row in range(rows) for col in range(2)]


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
