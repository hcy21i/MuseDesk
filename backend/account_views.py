from contextlib import nullcontext
import html
import json
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep
from urllib.parse import urlsplit

from backend.browser import MUSE_URL
from backend.desktop import capture_region
from backend.store import read_json, write_json
from backend.continuity import log
from backend.window_layout import screens, tiles, fit, window_title, pane_bounds
from backend.clash import SharedMihomo
from backend.proxy import proxy_port
from backend.quota_parser import CLOSE_SETTINGS_JS, QUOTA_PROBE_JS
from backend.window_theme import DARK_BG, LIGHT_BG, apply_form_theme, resolve_dark_mode


IDLE_SECONDS = 30
MAX_WARM_SESSIONS = 2
EVICT_IDLE_SECONDS = 90
TOP_PANEL_HEIGHT = 192
TOP_BAR_HEIGHT = 42

REPLY_JS = r"""(() => {
  if (location.protocol !== "https:" || !/^(?:www\.)?muse\.ai$/.test(location.hostname)) return null;
  const buttons = [...document.querySelectorAll('button, [role="button"]')];
  const running = buttons.some(el => el.getClientRects().length &&
    /^(stop generating|stop response|停止生成|停止回复|停止回答)$/i.test((el.getAttribute('aria-label') || el.title || el.innerText || '').trim()));
  if (!running) {
    const last = [...document.querySelectorAll('[data-message-role="user"]')].at(-1);
    const badges = last?.querySelectorAll('[role="status"],[role="alert"],[aria-live]') || [];
    for (const badge of badges) {
      const status = badge.textContent.trim() || (badge.getAttribute('aria-label') || '').trim();
      if (/^(仍在发送中|正在发送|发送中|still sending|sending)[.…。]*$/i.test(status)) return "sending";
    }
  }
  return running ? "generating" : document.querySelector('textarea, [contenteditable="true"]') ? "idle" : null;
})()"""

PASTE_IMAGE_JS = r"""
if (location.protocol !== 'https:' || !/^(?:www\.)?muse\.ai$/.test(location.hostname)) return 'unavailable';
const input = [...document.querySelectorAll('textarea, [contenteditable="true"]')].find(el =>
  el.getClientRects().length && !el.disabled && !el.readOnly && el.getAttribute('role') !== 'searchbox' &&
  !el.closest('[role="dialog"], [aria-hidden="true"]'));
if (!input) return 'unavailable';
input.focus();
const bytes = Uint8Array.from(atob(png), c => c.charCodeAt(0));
const data = new DataTransfer();
data.items.add(new File([bytes], 'screenshot.png', {type:'image/png'}));
const paste = new ClipboardEvent('paste', {clipboardData:data, bubbles:true, cancelable:true});
return input.dispatchEvent(paste) ? 'unconfirmed' : 'accepted';
"""


def track_reply(session, state):
    if state == "sending":
        session["sending"] = True
        return False
    if state in ("generating", "idle"):
        session.pop("sending", None)
    if state == "generating":
        session["generating"] = True
    elif state == "idle":
        return session.pop("generating", False)
    return False


UNSENT_WORK_JS = r"""(() => {
    if (!/^(?:www\.)?muse\.ai$/.test(location.hostname)) return false;
    return [...document.querySelectorAll('textarea, [contenteditable="true"], button')].some(el => {
        if (!el.getClientRects().length) return false;
        if (el.tagName !== 'BUTTON') return !!(el.value ?? el.innerText ?? '').trim();
        const label = el.getAttribute('aria-label') || el.title || '';
        return /^(stop generating|stop response|停止生成|停止回复)$/i.test(label.trim());
    });
})()"""

DRAFT_IN_MUSE_JS = r"""
if (!/^(?:www\.)?muse\.ai$/.test(location.hostname)) return "waiting";
const editors = [...document.querySelectorAll('textarea, [contenteditable="true"]')].filter((editor) => {
  const rect = editor.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0 && !editor.disabled && !editor.readOnly && editor.getAttribute("role") !== "searchbox"
    && !editor.closest('[role="dialog"], [aria-hidden="true"]') && getComputedStyle(editor).visibility === "visible";
});
if (editors.length !== 1) return "waiting";
const editor = editors[0];
const read = () => (editor.value ?? editor.innerText ?? "").trim();
if (read()) return "occupied";
editor.focus();
if (document.activeElement !== editor) return "waiting";
document.execCommand("insertText", false, draft);
// Chromium can represent pasted blank lines with extra block separators in innerText.
const words = (text) => text.trim().replace(/\s+/g, " ");
return words(read()) === words(draft) ? "filled" : "unsupported";
"""


class AccountViews:
    """Host each account in its own WebView2 environment, separate from the local UI."""

    def __init__(self, window, data_dir):
        self.window = window
        self.data_dir = data_dir
        self.sessions = {}
        self.active = None
        self.locked = False
        self.notify = None
        self.panel = None
        self.probe_host = None
        self.rail_collapsed = True
        self.single_account_mode = False
        self.performance_mode = "balanced"
        self.layout_path = Path(data_dir) / "window-layout.json" if data_dir else None
        try:
            self.positions = read_json(self.layout_path, {}) if self.layout_path else {}
        except ValueError:
            self.positions = {}
        if not isinstance(self.positions, dict):
            self.positions = {}
        self.previous_active = self.positions.pop("_active", None)
        self.positions = {key: item for key, item in self.positions.items()
                          if isinstance(item, dict) and isinstance(item.get("bounds"), list)
                          and len(item["bounds"]) == 4 and all(type(i) is int for i in item["bounds"])}
        self.previous_windows = [key for key, item in self.positions.items() if item.get("open")]
        self.previous_layout = self.positions.copy()
        self.staging = set()
        self._main_low = None
        self.dark = False
        self.mihomo = SharedMihomo()

    def set_theme(self, theme):
        self.dark = resolve_dark_mode(theme)
        if self.window is not None and getattr(self.window, "native", None) is not None:
            def apply():
                apply_form_theme(self.window.native, self.dark)
                for key, session in self.sessions.items():
                    if floating := session.get("window"):
                        apply_form_theme(floating, self.dark)
                    if group := session.get("groupForm"):
                        group["paint"](key)
                    for popup in session.get("popups", ()):
                        apply_form_theme(popup, self.dark)

            self._invoke(apply)

    def set_rail_collapsed(self, collapsed):
        self.rail_collapsed = bool(collapsed)
        if self.window is not None and self.panel is not None and self.active is not None:
            self._invoke(self._layout)

    def set_single_account_mode(self, enabled):
        self.set_performance_mode("eco" if enabled else "balanced")

    def set_performance_mode(self, mode):
        def apply():
            self.performance_mode = mode
            self.single_account_mode = mode == "eco"
            self._suspend_background()
        self._invoke(apply)

    def _invoke(self, function):
        from System import Action

        self.window.native.Invoke(Action(function))

    def _layout(self, *_):
        from System.Windows.Forms import DockStyle

        if self.panel is None:
            return
        form = self.window.native
        control = form.webview
        if self.active is None:
            self.panel.Hide()
            control.Dock = DockStyle.Fill
            return
        width, height = form.ClientSize.Width, form.ClientSize.Height
        bar_height = TOP_BAR_HEIGHT if self.rail_collapsed else TOP_PANEL_HEIGHT
        bar = min(height, int(bar_height * form.DeviceDpi / 96))
        control.Dock = getattr(DockStyle, "None")
        control.SetBounds(0, 0, width, bar)
        self.panel.SetBounds(0, bar, width, height - bar)
        self.panel.Show()
        self.panel.BringToFront()

    def _init_panel(self):
        from System.Windows.Forms import Panel, Timer

        if self.panel is not None:
            return
        form = self.window.native
        self.panel = Panel()
        self.panel.Hide()
        form.Controls.Add(self.panel)
        form.ClientSizeChanged += self._layout
        self.timer = Timer()
        self.timer.Interval = 10_000
        self.timer.Tick += self._suspend_idle
        self.timer.Start()
        self.reply_timer = Timer()
        self.reply_timer.Interval = 1200
        self.reply_timer.Tick += self._poll_replies
        self.reply_timer.Start()

    def _poll_replies(self, *_):
        for identifier, session in list(self.sessions.items()):
            if session.get("suspended") or session.get("quota_probe"):
                continue
            core = session["view"].CoreWebView2
            if core is None:
                continue
            task = session.get("reply_task")
            if task is not None:
                if not task.IsCompleted:
                    continue
                session.pop("reply_task", None)
                if not task.IsFaulted and not task.IsCanceled:
                    try:
                        parsed = json.loads(task.Result)
                        finished = track_reply(session, parsed)
                    except (ValueError, TypeError):
                        log.warning("reply poll parse failed")
                        finished = False
                    if finished:
                        session["unread"] = identifier != self.active
                        if self.notify:
                            self.notify("Muse 回复已结束，打开工作台查看。")
                        self.dispatch_command("status")
            if identifier == self.active or session.get("window") or session.get("generating") or session.get("sending"):
                session["reply_task"] = core.ExecuteScriptAsync(REPLY_JS)


    def _suspend_idle(self, *_):
        return self._suspend_background()

    def sleep_others(self):
        self._invoke(lambda: self._suspend_background(force=True))

    def _suspend_background(self, force=False):
        now = monotonic()
        fast = self.performance_mode == "performance"
        threshold = now - (180 if fast else IDLE_SECONDS)
        evict_threshold = now - (900 if fast else EVICT_IDLE_SECONDS)
        recent = sorted(
            ((identifier, session) for identifier, session in self.sessions.items() if identifier != self.active and not session.get("window")),
            key=lambda item: item[1]["last_shown"], reverse=True,
        )
        keep = 0 if self.single_account_mode else (5 if fast else MAX_WARM_SESSIONS - 1)
        evicted_routes = []
        for index, (identifier, session) in enumerate(recent):
            if (session.get("quota_probe") or session.get("generating") or session.get("sending")
                    or identifier in self.staging or (session.get("collected") and not force)
                    or session.get("reply_task") is not None or session["popups"] or self._has_unsent_work(session)):
                continue
            view = session["view"]
            core = view.CoreWebView2
            if core is not None:
                session["suspended"] = bool(core.IsSuspended)
            if view.Visible:
                continue
            if (
                not force
                and session.get("route") is not None
                and (index >= keep or session.get("hidden_at", now) <= evict_threshold)
            ):
                route = self._dispose_view_only(identifier)
                if route is not None:
                    evicted_routes.append(route)
                continue
            pending = session.get("suspend_task")
            if (force or index >= keep or session["hidden_at"] <= threshold) and (
                core is not None and not core.IsSuspended and (pending is None or pending.IsCompleted)
            ):
                session["suspend_task"] = core.TrySuspendAsync()
        if evicted_routes:
            def exit_routes(routes):
                for route in routes:
                    try:
                        route.__exit__(None, None, None)
                    except Exception:
                        pass

            Thread(target=exit_routes, args=(evicted_routes,), daemon=True).start()

    @staticmethod
    def _has_unsent_work(session):
        task = session.get("unsent_work_check")
        if task is None:
            return session.get("unsent_work", False)
        if not task.IsCompleted:
            return True
        session.pop("unsent_work_check", None)
        try:
            session["unsent_work"] = json.loads(task.Result) is not False
        except Exception:
            session["unsent_work"] = True
        return session["unsent_work"]

    def _dispose_view_only(self, identifier):
        session = self.sessions.pop(identifier, None)
        if session is None:
            return None
        for popup in list(session["popups"]):
            popup.Close()
        session["view"].Dispose()
        if floating := session.get("window"):
            self._remember(identifier, floating, False)
            self._release_form(identifier, session)
        return session.get("route")

    def close_others(self):
        routes = []

        def dispose_all():
            for identifier in list(self.sessions):
                if identifier == self.active or self.sessions[identifier].get("window"):
                    continue
                session = self.sessions[identifier]
                if session.get("popups") or session.get("quota_probe"):
                    continue
                route = self._dispose_view_only(identifier)
                if route is not None:
                    routes.append(route)

        self._invoke(dispose_all)
        for route in routes:
            route.__exit__(None, None, None)

    def _set_memory_target(self, core, low):
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
        from System import NotImplementedException
        from System.Runtime.InteropServices import COMException

        try:
            core.MemoryUsageTargetLevel = Level.Low if low else Level.Normal
        except (NotImplementedException, COMException):
            # Older runtimes can still use the existing suspend/resume path.
            pass

    def _remember(self, identifier, form, opened=True, *, flush=True):
        from System.Windows.Forms import Screen, FormWindowState
        rect = form.Bounds if form.WindowState == FormWindowState.Normal else form.RestoreBounds
        entry = {"bounds": [rect.X, rect.Y, rect.Width, rect.Height],
                 "screen": str(Screen.FromRectangle(rect).DeviceName),
                 "top": bool(form.TopMost), "open": opened}
        group = self.sessions.get(identifier, {}).get("groupForm")
        if group and opened:
            entry.update(members=list(group["cells"]), columns=group["columns"])
        if self.positions.get(identifier) != entry:
            self.positions[identifier] = entry
            if flush:
                self._save_positions()
            return True
        return False

    def _save_positions(self):
        if self.layout_path:
            try:
                write_json(self.layout_path, {**self.positions, "_active": self.active})
            except OSError:
                log.warning("window layout write failed")

    def arrange(self, ids, positions):
        def apply():
            from System.Windows.Forms import FormWindowState
            for key, bounds in zip(ids, positions):
                form = self.sessions[key]["window"]
                form.WindowState = FormWindowState.Normal
                form.SetBounds(*bounds)
                form.BringToFront()
                self._remember(key, form)
        self._invoke(apply)

    def combine(self, accounts, bounds, columns, pinned=False):
        from System.Windows.Forms import Form, FormStartPosition, Panel, Label, DockStyle, CloseReason, Cursors
        from System.Drawing import ColorTranslator, ContentAlignment, Size

        def apply():
            form = Form()
            form.StartPosition = FormStartPosition.Manual
            form.Icon = self.window.native.Icon
            form.MinimumSize = Size(min(bounds[2], 600), min(bounds[3], 380))
            form.SetBounds(*bounds)
            form.TopMost = pinned
            cells = {}
            group = {"cells": cells, "columns": columns, "form": form}

            def paint(key, active=None):
                panel, label = cells[key]
                if active is None:
                    active = panel.ContainsFocus
                if active:
                    background, text = ("#203964", "#c2dbff") if self.dark else ("#dfebff", "#154eb1")
                else:
                    background, text = ("#171c28", "#b8c4dc") if self.dark else ("#f4f6fb", "#46546a")
                label.BackColor = ColorTranslator.FromHtml(background)
                label.ForeColor = ColorTranslator.FromHtml(text)

            def layout(*_):
                if not cells or form.ClientSize.Width < 1 or form.ClientSize.Height < 1:
                    return
                area = (0, 0, form.ClientSize.Width, form.ClientSize.Height)
                rects = pane_bounds(area, len(cells), columns)
                for (panel, _label), rect in zip(cells.values(), rects):
                    panel.SetBounds(*rect)
                form.Text = f"Muse Desk  ·  {len(cells)} 个账号"

            def remember(*_):
                changed = [self._remember(key, form, flush=False) for key in cells]
                if any(changed):
                    self._save_positions()

            def closing(_, event):
                if event.CloseReason == CloseReason.UserClosing:
                    event.Cancel = True
                    if not self.locked:
                        for key in list(cells):
                            self._collect(key, self.sessions[key])
                            self.sessions[key]["collected"] = True
                        self.dispatch_command("status")

            group.update(layout=layout, remember=remember, paint=paint)
            form.ClientSizeChanged += layout
            form.ResizeEnd += remember
            form.FormClosing += closing
            for account in accounts:
                key = account["id"]
                session = self.sessions[key]
                view = session["view"]
                panel = Panel()
                label = Label()
                label.Dock = DockStyle.Top
                label.Height = round(30 * form.DeviceDpi / 96)
                label.TextAlign = ContentAlignment.MiddleLeft
                label.UseMnemonic = False
                label.AutoEllipsis = True
                label.Text = "   " + window_title(account).removesuffix(" · Muse Desk")
                label.Cursor = Cursors.Hand
                form.Controls.Add(panel)
                panel.Controls.Add(view)
                panel.Controls.Add(label)
                view.BringToFront()
                if session.get("window"):
                    self._release_form(key, session)
                cells[key] = (panel, label)
                session.update(window=form, groupForm=group, suspended=False)
                paint(key)
                panel.Enter += lambda sender, event, k=key: paint(k, True)
                panel.Leave += lambda sender, event, k=key: paint(k, False)
                label.Click += lambda sender, event, page=view: page.Focus()
                session.pop("collected", None)
                if view.CoreWebView2.IsSuspended:
                    view.CoreWebView2.Resume()
                self._set_memory_target(view.CoreWebView2, low=False)
                view.Show()
                if self.active == key:
                    self.active = None
            self._layout()
            self._update_main_memory_target()
            layout()
            form.Show()
            apply_form_theme(form, self.dark)
            remember()
        self._invoke(apply)

    def _release_form(self, key, session):
        form = session.pop("window")
        group = session.pop("groupForm", None)
        if group:
            panel, _ = group["cells"][key]
            panel.Dispose()
            group["cells"].pop(key)
            if group["cells"]:
                group["layout"]()
                group["remember"]()
                return
        form.Dispose()

    def pin_window(self, identifier, enabled):
        def apply():
            form = self.sessions[identifier]["window"]
            form.TopMost = enabled
            if group := self.sessions[identifier].get("groupForm"):
                group["remember"]()
            else:
                self._remember(identifier, form)
        self._invoke(apply)

    def refresh_titles(self, accounts):
        def apply():
            for key, session in self.sessions.items():
                if key in accounts and session.get("window"):
                    if group := session.get("groupForm"):
                        group["cells"][key][1].Text = "   " + window_title(accounts[key]).removesuffix(" · Muse Desk")
                    else:
                        session["window"].Text = window_title(accounts[key])
        self._invoke(apply)

    def detach(self, identifier, title, size="standard"):
        from System.Windows.Forms import Form, CloseReason, FormWindowState, FormStartPosition

        def move():
            session = self.sessions[identifier]
            if floating := session.get("window"):
                if floating.WindowState == FormWindowState.Minimized:
                    floating.WindowState = FormWindowState.Normal
                floating.Activate()
                session["view"].Focus()
                return
            self._show(identifier)
            floating = Form()
            floating.Text = title
            saved = self.positions.get(identifier, {})
            available = screens()
            screen = next((s for s in available if s["id"] == saved.get("screen")), available[0])
            default = tiles(screen["area"], 1, size=size)[0]
            floating.StartPosition = FormStartPosition.Manual
            floating.SetBounds(*fit(saved.get("bounds", default), screen["area"]))
            floating.TopMost = bool(saved.get("top"))
            floating.Icon = self.window.native.Icon

            def closing(_, event):
                if event.CloseReason == CloseReason.UserClosing and session.get("window"):
                    event.Cancel = True
                    if not self.locked:
                        self._collect(identifier, session)
                        self.dispatch_command("status")

            floating.FormClosing += closing
            floating.ResizeEnd += lambda *_: self._remember(identifier, floating)
            floating.Controls.Add(session["view"])
            session["window"] = floating
            self.active = None
            self._layout()
            self._update_main_memory_target()
            floating.Show()
            self._remember(identifier, floating)
            apply_form_theme(floating, self.dark)
        self._invoke(move)

    def _dock(self, key, session):
        if session.get("window"):
            self.panel.Controls.Add(session["view"])
            self._release_form(key, session)

    def _collect(self, key, session):
        self._remember(key, session["window"], False)
        self._dock(key, session)
        core = session["view"].CoreWebView2
        try:
            session["unsent_work_check"] = core.ExecuteScriptAsync(UNSENT_WORK_JS)
            session["reply_task"] = core.ExecuteScriptAsync(REPLY_JS)
        except Exception:
            session["unsent_work"] = True
        session["view"].Hide()
        session["hidden_at"] = monotonic()

    def collect_all(self):
        def apply():
            for key, session in list(self.sessions.items()):
                if session.get("window"):
                    self._collect(key, session)
                    # Keep the same live page until the user opens it again.
                    session["collected"] = True
        self._invoke(apply)

    def set_locked(self, locked):
        def apply():
            self.locked = locked
            if locked and self.active:
                self._show(None)
            for session in self.sessions.values():
                for form in [session.get("window"), *session["popups"]]:
                    if form is not None:
                        form.Hide() if locked else form.Show()
        self._invoke(apply)

    def _show(self, identifier):
        if identifier is not None:
            if floating := self.sessions[identifier].get("window"):
                self._remember(identifier, floating, False)
                self._dock(identifier, self.sessions[identifier])
        previous = self.active
        self.active = identifier
        if identifier is not None:
            self.sessions[identifier]["unread"] = False
            self.sessions[identifier].pop("collected", None)
        now = monotonic()
        if previous is not None and previous != identifier:
            session = self.sessions[previous]
            core = session["view"].CoreWebView2
            try:
                session["unsent_work_check"] = core.ExecuteScriptAsync(UNSENT_WORK_JS)
                session["reply_task"] = core.ExecuteScriptAsync(REPLY_JS)
            except Exception:
                session["unsent_work"] = True
            session["view"].Hide()
            session["hidden_at"] = now
            if not session["popups"] and not session["view"].CoreWebView2.IsSuspended:
                self._set_memory_target(session["view"].CoreWebView2, low=True)
        self._layout()
        self._update_main_memory_target()
        if identifier is not None:
            session = self.sessions[identifier]
            session["last_shown"] = now
            view = session["view"]
            if view.CoreWebView2.IsSuspended:
                view.CoreWebView2.Resume()
            self._set_memory_target(view.CoreWebView2, low=False)
            session["suspended"] = False
            view.Show()
            view.BringToFront()
        self._suspend_idle()

    def _update_main_memory_target(self, *_):
        form = getattr(self.window, "native", None)
        core = getattr(getattr(form, "webview", None), "CoreWebView2", None)
        if core is not None:
            low = self.active is not None or not form.Visible or str(form.WindowState) == "Minimized"
            if low != self._main_low:
                self._set_memory_target(core, low=low)
                self._main_low = low

    def _shortcut_key(self, _, event):
        from System.Windows.Forms import Keys

        if not event.Control or event.Alt or event.Shift:
            return
        code = int(event.KeyCode)
        if code not in (int(Keys.B), int(Keys.K), int(Keys.Oemtilde)) and not int(Keys.D1) <= code <= int(Keys.D9):
            return
        event.Handled = True
        key = "previous" if code == int(Keys.Oemtilde) else chr(code).lower()
        self.dispatch_command(key)

    def dispatch_command(self, key):
        from System import Action
        form = self.window.native

        def dispatch():
            if key == "k":
                form.Activate()
                form.webview.Focus()
            form.webview.CoreWebView2.ExecuteScriptAsync(
                f"window.dispatchEvent(new CustomEvent('musedeskshortcut', {{detail: {json.dumps(key)}}}))"
            )

        form.BeginInvoke(Action(dispatch))

    def bind_main_shortcuts(self):
        def bind():
            form = self.window.native
            form.webview.KeyDown += self._shortcut_key
            form.VisibleChanged += self._update_main_memory_target
            form.Resize += self._update_main_memory_target

        self._invoke(bind)

    def open(self, account, proxy, clash, verify_port=None):
        identifier = account["id"]
        shown = False

        def show_existing():
            nonlocal shown
            if identifier in self.sessions:
                self._show(identifier)
                shown = True

        self._invoke(show_existing)
        if shown:
            return

        if proxy and proxy.get("unavailable"):
            raise ValueError("此账号绑定的节点不可用，请重新选择。")
        if proxy and proxy["scheme"] == "clash":
            route = self.mihomo.port(proxy, clash)
        else:
            route = proxy_port(proxy, clash) if proxy else nullcontext()
        port = route.__enter__()
        language = account.get("language") or ""
        state = {"route": route, "popups": [], "success": False, "suspended": False}
        def show():
            self.sessions[identifier] = state
            if identifier in self.staging:
                state["last_shown"] = state["hidden_at"] = monotonic()
            else:
                self._show(identifier)

        try:
            if verify_port is not None:
                verify_port(port)
            ready = Event()
            profile = (self.data_dir / "profiles" / identifier / "webview2").resolve()
            profile.mkdir(parents=True, exist_ok=True)
            self._invoke(lambda: self._create(profile, port, language, state, ready))
            if not ready.wait(18) or not state["success"]:
                raise ValueError("内嵌浏览器未能启动，请检查 WebView2 Runtime 或使用外部浏览器打开。")
            self._invoke(show)
        except BaseException:
            def discard():
                self.sessions.pop(identifier, None)
                if self.active == identifier:
                    self.active = None
                    self._layout()
                state["view"].Dispose()

            try:
                if "view" in state:
                    self._invoke(discard)
            finally:
                route.__exit__(None, None, None)
            raise

    def _eval_js(self, get_core, script, timeout_ms=5000):
        task = None

        def kick():
            nonlocal task
            core = get_core()
            if core is not None:
                task = core.ExecuteScriptAsync(script)

        self._invoke(kick)
        if task is None:
            return None
        try:
            if not task.Wait(timeout_ms):
                return None
            return json.loads(task.Result)
        except Exception:
            return None

    def inspect_quota(self, account, proxy, clash, verify_port=None, cancel_event=None, timeout=35.0):
        identifier = account["id"]

        def check_cancel():
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError("cancelled")

        def pause(seconds):
            if cancel_event is not None:
                if cancel_event.wait(seconds):
                    raise InterruptedError("cancelled")
            else:
                sleep(seconds)

        def poll_usage(get_core, opened=None, allow_nav_retry=False):
            started = monotonic()
            deadline = started + timeout
            stage = "loading"
            last_url = ""
            last_clicked = []
            last_opened = False
            retried_nav = False
            while monotonic() < deadline:
                check_cancel()
                res = self._eval_js(get_core, QUOTA_PROBE_JS)
                if isinstance(res, dict):
                    stage = res.get("stage", "loading")
                    last_url = res.get("url") or last_url
                    if isinstance(res.get("clicked"), list):
                        last_clicked = res["clicked"]
                    if res.get("openedSettings"):
                        last_opened = True
                        if opened is not None:
                            opened[0] = True
                    if res.get("status") in {"ok", "needsLogin"}:
                        return res
                # A partially hydrated settings dialog can lack the Usage tab entirely.
                # Only restart the disposable probe, never a user's existing conversation.
                elapsed = monotonic() - started
                blank = not last_url or last_url.startswith(("about:", "chrome-error://", "edge-error://"))
                if allow_nav_retry and not retried_nav and (
                    (blank and elapsed >= 10.0) or elapsed >= 18.0
                ):
                    retried_nav = True

                    def retry_nav():
                        core = get_core()
                        if core is not None:
                            core.Navigate(MUSE_URL)

                    try:
                        self._invoke(retry_nav)
                    except Exception:
                        pass
                pause(0.45)
            return {
                "status": "noUsage", "stage": stage,
                "url": last_url,
                "openedSettings": opened[0] if opened is not None else last_opened,
                "clicked": last_clicked,
            }

        session = None

        def claim_session():
            nonlocal session
            session = self.sessions.get(identifier)
            if session is not None:
                session["quota_probe"] = True

        self._invoke(claim_session)
        if session is not None:
            get_core = lambda: session["view"].CoreWebView2
            was_suspended = False
            reset_probe = "try { delete window.__mdProbe; } catch (_) {} true;"
            opened = [False]

            def resume():
                nonlocal was_suspended
                core = get_core()
                if core is not None and core.IsSuspended:
                    was_suspended = True
                    core.Resume()
                    session["suspended"] = False
                if core is not None:
                    self._set_memory_target(core, low=False)

            def restore():
                session.pop("quota_probe", None)
                view = session["view"]
                core = get_core()
                if core is not None and not view.Visible and not session["popups"]:
                    self._set_memory_target(core, low=True)
                    if was_suspended and not core.IsSuspended:
                        session["suspend_task"] = core.TrySuspendAsync()

            try:
                pending = session.get("suspend_task")
                if pending is not None and not pending.IsCompleted and not pending.Wait(5000):
                    raise ValueError("内嵌页面仍在进入休眠，请稍后重试。")
                check_cancel()
                self._invoke(resume)
                try:
                    self._eval_js(get_core, reset_probe)
                    return poll_usage(get_core, opened)
                finally:
                    self._eval_js(get_core, CLOSE_SETTINGS_JS if opened[0] else reset_probe)
            finally:
                self._invoke(restore)

        if proxy and proxy.get("unavailable"):
            raise ValueError("此账号绑定的节点不可用，请重新选择。")
        if proxy and proxy["scheme"] == "clash":
            route = self.mihomo.port(proxy, clash)
        else:
            route = proxy_port(proxy, clash) if proxy else nullcontext()
        port = route.__enter__()
        language = account.get("language") or ""
        probe_state = {"success": False}
        ready = Event()
        try:
            if verify_port is not None:
                verify_port(port)
            check_cancel()
            profile = (self.data_dir / "profiles" / identifier / "webview2").resolve()
            profile.mkdir(parents=True, exist_ok=True)
            self._invoke(lambda: self._create_probe(profile, port, language, probe_state, ready))
            init_deadline = monotonic() + 18.0
            while not ready.is_set() and monotonic() < init_deadline:
                check_cancel()
                ready.wait(0.2)
            if not ready.is_set() or not probe_state["success"]:
                raise ValueError("内嵌浏览器未能启动，请检查 WebView2 Runtime 或使用外部浏览器打开。")
            return poll_usage(
                lambda: probe_state["view"].CoreWebView2 if probe_state.get("view") is not None else None,
                allow_nav_retry=True,
            )
        finally:
            def cleanup():
                try:
                    view = probe_state.get("view")
                    if view is not None:
                        if self.probe_host is not None:
                            self.probe_host.Controls.Remove(view)
                        view.Dispose()
                except Exception:
                    pass

            try:
                if "view" in probe_state:
                    self._invoke(cleanup)
            finally:
                route.__exit__(None, None, None)

    def _create_probe(self, profile, port, language, state, ready):
        from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2
        from System.Windows.Forms import DockStyle, Panel

        if self.probe_host is None:
            host = Panel()
            host.SetBounds(16000, 16000, 1200, 800)
            self.window.native.Controls.Add(host)
            host.SendToBack()
            self.probe_host = host

        view = WebView2()
        state["view"] = view
        props = CoreWebView2CreationProperties()
        props.UserDataFolder = str(profile)
        if language:
            props.Language = language
        props.AdditionalBrowserArguments = (
            f"--proxy-server=http://127.0.0.1:{port} --disable-quic "
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"
            if port is not None else "--no-proxy-server"
        )
        view.CreationProperties = props
        view.Dock = DockStyle.Fill
        self.probe_host.Controls.Add(view)

        def initialized(_, args):
            try:
                if not args.IsSuccess or Path(view.CoreWebView2.Environment.UserDataFolder).resolve() != profile:
                    return
                core = view.CoreWebView2
                core.Settings.AreHostObjectsAllowed = False
                core.Settings.IsWebMessageEnabled = False

                def navigate(_, nav_args):
                    if urlsplit(str(nav_args.Uri)).scheme not in {"https", "http", "about"}:
                        nav_args.Cancel = True

                core.NavigationStarting += navigate
                core.NewWindowRequested += lambda _, popup_args: setattr(popup_args, "Handled", True)
                core.Navigate(MUSE_URL)
                state["success"] = True
            finally:
                ready.set()

        view.CoreWebView2InitializationCompleted += initialized
        view.EnsureCoreWebView2Async(None)

    def copy_file(self, path):
        from System.Collections.Specialized import StringCollection
        from System.Windows.Forms import Clipboard
        def copy():
            paths = StringCollection()
            paths.Add(path)
            Clipboard.SetFileDropList(paths)
        self._invoke(copy)

    def bookmark(self):
        identifier = self.active
        if not identifier:
            raise ValueError("请先打开对话。")
        result = self._eval_js(lambda: self.sessions[identifier]["view"].CoreWebView2,
                               "({url: location.href, title: document.title})")
        if not result or self.active != identifier:
            raise ValueError("未能读取当前对话。")
        return result

    def has_draft(self, identifier):
        def core():
            view = self.sessions.get(identifier, {}).get("view")
            if view is not None:
                return view.CoreWebView2
            return None
        return self._eval_js(core, UNSENT_WORK_JS) is not False

    def visit_bookmark(self, identifier, url):
        def visit():
            if self.active == identifier:
                self.sessions[identifier]["view"].CoreWebView2.Navigate(url)
        self._invoke(visit)

    def selected_text(self):
        task = None

        def capture():
            nonlocal task
            if self.active is not None:
                core = self.sessions[self.active]["view"].CoreWebView2
                task = core.ExecuteScriptAsync("window.getSelection()?.toString() || ''")

        self._invoke(capture)
        if task is None:
            return ""
        if not task.Wait(5000):
            raise ValueError("读取选中文字超时，请重试。")
        text = json.loads(task.Result)
        return text if isinstance(text, str) else ""

    def screenshot(self, identifier):
        if self.active != identifier or identifier not in self.sessions:
            raise ValueError("请先打开目标账号。")
        image = []
        self._invoke(lambda: image.append(capture_region()))
        if not image or not image[0]:
            return ""
        session = self.sessions.get(identifier)
        def core():
            if session and self.active == identifier and self.sessions.get(identifier) is session:
                return session["view"].CoreWebView2
            return None
        script = "(() => {const png=" + json.dumps(image[0]) + ";" + PASTE_IMAGE_JS + "})()"
        result = self._eval_js(core, script)
        if result == "accepted":
            return "截图已交给输入框，请检查附件后再发送。"
        if result == "unconfirmed":
            raise ValueError("页面未确认接收图片，请检查输入框，必要时手动粘贴。")
        raise ValueError("未找到当前账号的对话输入框，请打开对话后重试。")

    def fill_skill_draft(self, identifier, text):
        def get_core():
            session = self.sessions.get(identifier)
            if session is not None and self.active == identifier:
                return session["view"].CoreWebView2
            return None

        script = f"(() => {{ const draft = {json.dumps(text)}; {DRAFT_IN_MUSE_JS}\n}})()"
        deadline = monotonic() + 8.0
        while monotonic() < deadline:
            status = self._eval_js(get_core, script, timeout_ms=1500)
            if status in {"filled", "occupied", "unsupported"}:
                return status
            sleep(0.3)
        return "unavailable"

    def _create(self, profile, port, language, state, ready):
        from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2
        from System.Windows.Forms import DockStyle

        self._init_panel()
        view = WebView2()
        state["view"] = view
        props = CoreWebView2CreationProperties()
        props.UserDataFolder = str(profile)
        if language:
            props.Language = language
        props.AdditionalBrowserArguments = (
            f"--proxy-server=http://127.0.0.1:{port} --disable-quic "
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"
            if port is not None else "--no-proxy-server"
        )
        view.CreationProperties = props
        view.Dock = DockStyle.Fill
        self.panel.Controls.Add(view)
        view.Hide()

        def initialized(_, args):
            try:
                if not args.IsSuccess or Path(view.CoreWebView2.Environment.UserDataFolder).resolve() != profile:
                    return
                core = view.CoreWebView2
                self._configure(core, state)
                view.KeyDown += self._shortcut_key
                core.Navigate(MUSE_URL)
                state["success"] = True
            finally:
                ready.set()

        view.CoreWebView2InitializationCompleted += initialized
        view.EnsureCoreWebView2Async(None)

    def _render_error_page(self, core, title, detail, target_url=MUSE_URL):
        parsed = urlsplit(str(target_url or ""))
        retry_url = str(target_url) if parsed.scheme in {"https", "http"} else MUSE_URL
        bg, fg, muted, border, btn = (
            (DARK_BG, "#eceff4", "#939cad", "#252a35", "#2f72e8")
            if self.dark
            else (LIGHT_BG, "#111827", "#5f6878", "#e6e9ef", "#2563eb")
        )
        safe_title = html.escape(title)
        safe_detail = html.escape(detail)
        safe_url = html.escape(retry_url, quote=True)
        markup = (
            "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
            f"<title>{safe_title}</title><style>"
            f"body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
            f"background:{bg};color:{fg};font-family:'Segoe UI','Microsoft YaHei UI',sans-serif;padding:24px;box-sizing:border-box}}"
            f".card{{max-width:460px;width:100%;border:1px solid {border};border-radius:14px;padding:24px;box-sizing:border-box}}"
            f"h1{{margin:0 0 10px;font-size:18px}}p{{margin:0 0 18px;font-size:13px;line-height:1.6;color:{muted};word-break:break-word}}"
            f"a{{display:inline-block;padding:8px 16px;border-radius:8px;background:{btn};color:#fff;text-decoration:none;font-size:13px}}"
            "</style></head><body><main class='card'>"
            f"<h1>{safe_title}</h1><p>{safe_detail}</p>"
            f"<a href='{safe_url}'>重新加载</a>"
            "</main></body></html>"
        )
        try:
            core.NavigateToString(markup)
        except Exception:
            log.warning("webview error page render failed")

    def _configure(self, core, state):
        core.Settings.AreHostObjectsAllowed = False
        core.Settings.IsWebMessageEnabled = False

        def navigate(_, args):
            uri = str(args.Uri)
            scheme = urlsplit(uri).scheme
            if scheme not in {"https", "http", "about"}:
                args.Cancel = True
            elif scheme in {"https", "http"}:
                state["last_url"] = uri
                state["error_page_active"] = False

        def reset_reply(*_):
            state.pop("reply_task", None)
            state.pop("generating", None)
            state.pop("sending", None)

        def nav_completed(sender, args):
            if getattr(args, "IsSuccess", True):
                return
            status = str(getattr(args, "WebErrorStatus", "Unknown"))
            if status in {"OperationCanceled"} or state.get("error_page_active"):
                return
            log.warning("webview navigation failed status=%s", status)
            state["error_page_active"] = True
            source = str(getattr(sender, "Source", "") or "")
            target = source if urlsplit(source).scheme in {"https", "http"} else state.get("last_url") or MUSE_URL
            self._render_error_page(
                sender,
                "页面加载失败",
                f"无法打开目标页面（{status}）。请检查代理节点、网络连接或稍后重试。",
                target,
            )

        def process_failed(sender, args):
            kind = str(getattr(args, "ProcessFailedKind", "Unknown"))
            log.warning("webview process failed kind=%s", kind)
            if self.notify:
                self.notify("内嵌浏览器页面异常，请刷新或重新打开账号。")
            if kind == "BrowserProcessExited":
                return
            state["error_page_active"] = True
            source = str(getattr(sender, "Source", "") or "")
            target = source if urlsplit(source).scheme in {"https", "http"} else state.get("last_url") or MUSE_URL
            self._render_error_page(
                sender,
                "内嵌页面已中断",
                f"浏览器渲染进程发生异常（{kind}）。点击下方按钮重新加载页面。",
                target,
            )

        core.NavigationStarting += reset_reply
        core.NavigationStarting += navigate
        core.NavigationCompleted += nav_completed
        core.ProcessFailed += process_failed
        core.NewWindowRequested += lambda sender, args: self._popup(sender, args, state)

    def _popup(self, sender, args, state):
        from Microsoft.Web.WebView2.WinForms import WebView2
        from System.Windows.Forms import DockStyle, Form, FormStartPosition

        if urlsplit(str(args.Uri)).scheme not in {"https", "http", "about", ""}:
            args.Handled = True
            return
        if self.locked:
            args.Handled = True
            return
        deferred = args.GetDeferral()
        args.Handled = True
        dialog = Form()
        dialog.Text = "Muse Desk"
        if self.window and getattr(self.window, "native", None) and getattr(self.window.native, "Icon", None) is not None:
            dialog.Icon = self.window.native.Icon
        dialog.Width = 680
        dialog.Height = 720
        dialog.StartPosition = FormStartPosition.CenterParent
        view = WebView2()
        view.Dock = DockStyle.Fill
        dialog.Controls.Add(view)
        state["popups"].append(dialog)
        completed = False

        def complete():
            nonlocal completed
            if not completed:
                completed = True
                deferred.Complete()

        def closed(*_):
            if dialog in state["popups"]:
                state["popups"].remove(dialog)
            complete()

        def initialized(_, result):
            try:
                if result.IsSuccess and not dialog.IsDisposed:
                    self._configure(view.CoreWebView2, state)
                    view.CoreWebView2.WindowCloseRequested += lambda *_: dialog.Close()
                    args.NewWindow = view.CoreWebView2
                else:
                    dialog.Close()
            finally:
                complete()

        dialog.FormClosed += closed
        view.CoreWebView2InitializationCompleted += initialized
        try:
            dialog.Show(self.window.native)
            apply_form_theme(dialog, self.dark)
            view.EnsureCoreWebView2Async(sender.Environment)
        except Exception:
            dialog.Close()
            complete()

    def leave(self):
        if self.active is not None:
            self._invoke(lambda: self._show(None))

    def close(self, identifier):
        route = None

        def dispose():
            nonlocal route
            session = self.sessions.get(identifier)
            if session is None:
                return
            if session.get("quota_probe"):
                raise ValueError("请等待该账号的额度更新结束后再关闭。")
            if self.active == identifier:
                self._show(None)
            route = self._dispose_view_only(identifier)

        self._invoke(dispose)
        if route is not None:
            route.__exit__(None, None, None)

    def navigate(self, action):
        if self.active is None or action not in {"back", "forward", "reload", "home"}:
            return

        def apply():
            core = self.sessions[self.active]["view"].CoreWebView2
            if action == "reload":
                core.Reload()
            elif action == "home":
                core.Navigate(MUSE_URL)
            elif action == "back" and core.CanGoBack:
                core.GoBack()
            elif action == "forward" and core.CanGoForward:
                core.GoForward()

        self._invoke(apply)

    def shutdown(self):
        # The WinForms message loop has exited and already disposed the controls.
        if self.positions or self.active or self.previous_active:
            self._save_positions()
        for timer in (getattr(self, "timer", None), getattr(self, "reply_timer", None)):
            if timer is not None:
                timer.Dispose()
        for session in self.sessions.values():
            session["route"].__exit__(None, None, None)
        self.sessions.clear()

