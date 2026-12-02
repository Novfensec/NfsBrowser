import weakref

from kivy.clock import Clock
from kivy.logger import Logger
from kivy.properties import NumericProperty
from kivy.utils import platform as _platform

from carbonkivy.uix.textinput import CTextInput

if _platform == "android":
    _jnius_available = False
    try:
        from jnius import PythonJavaClass, autoclass, java_method

        _jnius_available = True
    except ImportError:
        Logger.warning(
            "NativeTextInput: jnius not available; falling back to SDL keyboard."
        )

    if _jnius_available:
        _PythonActivity = autoclass("org.kivy.android.PythonActivity")
        _KeyboardProxy = autoclass("org.novfensec.android.KeyboardProxy")

        _proxy_instance = None

        def _get_proxy():
            global _proxy_instance
            if _proxy_instance is None:
                activity = _PythonActivity.mActivity
                _proxy_instance = _KeyboardProxy(activity)
            return _proxy_instance

        class _PyListener(PythonJavaClass):
            __javainterfaces__ = [
                "org/novfensec/android/KeyboardProxy$TextInputListener"
            ]
            __javacontext__ = "app"

            def __init__(self, widget):
                super().__init__()
                self._widget_ref = weakref.ref(widget)

            def _get_widget(self):
                return self._widget_ref()

            @java_method("(Ljava/lang/String;)V")
            def onText(self, text):
                w = self._get_widget()
                if w is not None:
                    Clock.schedule_once(lambda dt: w._proxy_on_text(text), 0)

            @java_method("(Ljava/lang/String;I)V")
            def onComposing(self, composing, delete_back):
                w = self._get_widget()
                if w is not None:
                    Clock.schedule_once(
                        lambda dt: w._proxy_on_composing(composing, delete_back), 0
                    )

            @java_method("(Ljava/lang/String;)V")
            def onAction(self, action):
                w = self._get_widget()
                if w is not None:
                    Clock.schedule_once(lambda dt: w._proxy_on_action(action), 0)

            @java_method("(II)V")
            def onDeleteSurrounding(self, before_length, after_length):
                w = self._get_widget()
                if w is not None:
                    Clock.schedule_once(
                        lambda dt: w._proxy_on_delete_surrounding(
                            before_length, after_length
                        ),
                        0,
                    )

            @java_method("()V")
            def onHide(self):
                w = self._get_widget()
                if w is not None:
                    Clock.schedule_once(lambda dt: w._proxy_on_hide(), 0)

        class AndroidKeyboardProxy:
            """
            Mixin that replaces SDL keyboard handling with the native Android
            IME proxy for any FocusBehavior/TextInput-derived widget.

            Mix in *before* TextInput/CTextInput in the MRO.
            """

            _proxy_keyboard_active = False

            def _bind_keyboard(self):
                """Replace SDL request_keyboard with our Java proxy."""
                super()._bind_keyboard()
                self._start_proxy_keyboard()
                self.bind(
                    cursor=self._proxy_update_selection,
                    selection_text=self._proxy_update_selection,
                    text=self._proxy_update_selection,
                )

            def _unbind_keyboard(self):
                """Stop the proxy and let FocusBehavior clean up."""
                self.unbind(
                    cursor=self._proxy_update_selection,
                    selection_text=self._proxy_update_selection,
                    text=self._proxy_update_selection,
                )
                self._stop_proxy_keyboard()
                super()._unbind_keyboard()

            def _proxy_update_selection(self, *largs):
                if not getattr(self, "_proxy_keyboard_active", False):
                    return
                if self._selection:
                    sel_start = min(self._selection_from, self._selection_to)
                    sel_end = max(self._selection_from, self._selection_to)
                else:
                    sel_start = self.cursor_index()
                    sel_end = sel_start

                notify_imm = not getattr(self, "_proxy_ime_updating", False)
                _get_proxy().updateState(sel_start, sel_end, self.text, notify_imm)

            def _start_proxy_keyboard(self):
                if not _jnius_available:
                    return
                proxy = _get_proxy()
                listener = _PyListener(self)
                self._proxy_listener = listener
                proxy.setListener(listener)
                input_type = getattr(self, "input_type", "text") or "text"
                suggestions = getattr(self, "keyboard_suggestions", True)
                multiline = getattr(self, "multiline", False)

                from kivy.core.window import Window

                softinput_mode = Window.softinput_mode or ""

                _, wy = Window.system_size
                x, y = self.to_window(self.x, self.y)
                w, h = self.width, self.height

                android_y = wy - (y + h)

                proxy.show(
                    input_type,
                    suggestions,
                    multiline,
                    softinput_mode,
                    int(x),
                    int(android_y),
                    int(w),
                    int(h),
                )
                self._proxy_keyboard_active = True
                Logger.debug(
                    "KeyboardProxy: started for %r (input_type=%s)", self, input_type
                )

            def _stop_proxy_keyboard(self):
                if not _jnius_available:
                    return
                if self._proxy_keyboard_active:
                    _get_proxy().hide()
                    self._proxy_keyboard_active = False
                    self._proxy_listener = None
                    Logger.debug("KeyboardProxy: stopped for %r", self)

            def _proxy_on_text(self, text):
                """Plain committed text from the IME."""
                self._proxy_ime_updating = True
                if self._selection:
                    self.delete_selection()
                self.insert_text(text, False)
                self._proxy_ime_updating = False

            def _proxy_on_composing(self, composing, delete_back):
                """
                Composing text update: first delete delete_back chars
                then insert composing (which may be empty to just delete).
                """
                self._proxy_ime_updating = True
                if delete_back > 0:
                    ci = self.cursor_index()
                    self._selection_from = max(0, ci - delete_back)
                    self._selection_to = ci
                    self._selection = True
                    self.delete_selection()
                elif self._selection:
                    self.delete_selection()

                if composing:
                    self.insert_text(composing, False)
                self._proxy_ime_updating = False

            def _proxy_on_action(self, action):
                """Special-key action from the IME or physical keyboard."""
                _action_map = {
                    "backspace": "backspace",
                    "del": "del",
                    "enter": "enter",
                    "escape": "escape",
                    "left": "cursor_left",
                    "right": "cursor_right",
                    "up": "cursor_up",
                    "down": "cursor_down",
                    "home": "cursor_home",
                    "end": "cursor_end",
                    "pageup": "cursor_pgup",
                    "pagedown": "cursor_pgdn",
                }
                kivy_action = _action_map.get(action)
                if kivy_action is None:
                    return

                key_tuple = (None, None, kivy_action, 1)
                self._key_down(key_tuple)

            def _proxy_on_delete_surrounding(self, before_length, after_length):
                """Batch deletion from the IME (e.g. long-press delete / one-tap clear)."""
                self._proxy_ime_updating = True

                if self._selection:
                    sel_start = min(self._selection_from, self._selection_to)
                    sel_end = max(self._selection_from, self._selection_to)
                else:
                    sel_start = sel_end = self.cursor_index()

                keep_start = max(0, sel_start - before_length)
                keep_end = min(len(self.text), sel_end + after_length)

                if after_length > 0 and keep_end > sel_end:
                    self._selection_from = sel_end
                    self._selection_to = keep_end
                    self._selection = True
                    self.delete_selection()

                if before_length > 0 and sel_start > keep_start:
                    self._selection_from = keep_start
                    self._selection_to = sel_start
                    self._selection = True
                    self.delete_selection()

                self._proxy_ime_updating = False

            def _proxy_on_hide(self):
                """IME dismissed (back button or Done)."""
                if self.focus:
                    self.focus = False

    else:

        class AndroidKeyboardProxy:
            pass

else:

    class AndroidKeyboardProxy:
        pass


class NativeTextInput(AndroidKeyboardProxy, CTextInput):
    """
    Drop-in replacement for FixedTextInput / CTextInput.
    On Android uses KeyboardProxy.java for IME; on other platforms behaves like CTextInput.
    """

    max_length = NumericProperty(0)

    def insert_text(self, substring, from_undo=False):
        if self.max_length > 0 and substring:
            selected_len = (
                abs(self._selection_to - self._selection_from)
                if self._selection
                else 0
            )
            remaining = max(0, int(self.max_length) - (len(self.text) - selected_len))
            substring = substring[:remaining]
            if not substring:
                return None
        return super().insert_text(substring, from_undo=from_undo)

    def on_text(self, instance, value):
        if self.max_length > 0 and len(value) > int(self.max_length):
            self.text = value[: int(self.max_length)]
            return
        if not self.focus:
            Clock.schedule_once(self._reset_cursor_to_start, 0)

    def _reset_cursor_to_start(self, dt):
        if not self.focus:
            self.cursor = (0, 0)
            self.scroll_x = 0
