import os
import sys

from kivy.utils import platform as _platform

if _platform == "android":
    os.environ["KIVY_GL_BACKEND"] = "gl"

    def _patch_window_sdl():
        try:
            from kivy.core.window.window_sdl2 import WindowSDL

            _orig_request = WindowSDL.request_keyboard
            _orig_release = WindowSDL.release_keyboard

            def _patched_request(
                self, callback, target, input_type="text", keyboard_suggestions=True
            ):
                # Call the WindowBase layer (builds the Keyboard object)
                # but NOT the SDL show_keyboard call.
                from kivy.core.window import WindowBase

                kb = WindowBase.request_keyboard(
                    self, callback, target, input_type, keyboard_suggestions
                )
                self._sdl_keyboard = kb
                return kb

            def _patched_release(self, *largs):
                from kivy.core.window import WindowBase

                WindowBase.release_keyboard(self, *largs)
                self._sdl_keyboard = None
                return True

            WindowSDL.request_keyboard = _patched_request
            WindowSDL.release_keyboard = _patched_release
        except Exception as e:
            import logging

            logging.warning("NativeTextInput: SDL patch failed: %s", e)

    _patch_window_sdl()

from kivy.config import Config
Config.set("graphics", "maxfps", "0")

from kivy.resources import resource_add_path

sys.path.insert(0, os.path.dirname(__file__))
resource_add_path(os.path.dirname(__file__))

if sys.platform == "android":
    from jnius import autoclass, cast
    from libs.android.loading import create_loader, remove_loader, _ACTIVE_LOADERS
    from libs.android.notification import (
        cancel_music_notification,
        create_notification_channel,
        set_media_action_handler,
        show_music_notification,
        unregister_media_receiver,
    )
    from libs.android.permission import (
        is_permission_granted,
        request_android_permissions,
        startup_permissions,
    )
    from libs.android.service_manager import service_manager
    from libs.android.wakelocker import WakeLocker, WifiLocker

    AndroidAudioManager = autoclass("android.media.AudioManager")
    AndroidContext = autoclass("android.content.Context")
    AndroidPythonActivity = autoclass("org.kivy.android.PythonActivity")

    create_loader()

import registers

os.environ["devicetype"] = "mobile"

import weakref
import webbrowser
import re
from urllib.parse import urlparse, urlencode, quote_plus

from carbonkivy.app import CarbonApp
from carbonkivy.uix.screen import CScreen
from carbonkivy.uix.screenmanager import CScreenManager
from carbonkivy.uix.notification import CNotificationToast
from carbonkivy.utils import update_system_ui
from kivy.clock import Clock, mainthread
from kivy.core.window import Window
from kivy.logger import Logger
from kivy.properties import BooleanProperty, ObjectProperty, DictProperty, StringProperty
from kivy.resources import resource_add_path

from View.base_screen import BanLayout, LoadingLayout
from View.components.AgreementLayout import AgreementLayout
from View.components.ContextMenuModal import ContextMenuModal
from View.components.DownloadRequestModal import DownloadRequestModal
from View.components.PermissionRequestModal import PermissionRequestModal
from View.components.PermissionRequestModal.permissionrequestmodal import (
    format_resource_names,
)

from Model.application_layer_model import ApplicationLayerModel

from libs.confighandler import config_handler
from libs import REFS

Clock.max_iteration = 60


def set_softinput(*args) -> None:
    Window.keyboard_anim_args = {"d": 0.2, "t": "in_out_expo"}
    Window.softinput_mode = "below_target"


Window.on_restore(Clock.schedule_once(set_softinput, 0.1))


SQueries = {
    "google": "https://www.google.com/search?q=",
    "bing": "https://www.bing.com/search?q=",
}


class UI(CScreenManager):
    def __init__(self, *args, **kwargs):
        super(UI, self).__init__(*args, **kwargs)


class MainScreen(CScreen):

    def __init__(self, **kwargs) -> None:
        super(MainScreen, self).__init__(**kwargs)

class NfsBrowser(CarbonApp):

    current_webview = ObjectProperty()

    tabs = DictProperty()

    current_se = StringProperty()

    se_source = StringProperty()

    notifications_enabled = BooleanProperty(True)

    def __init__(self, *args, **kwargs):
        self.defaults = False
        self.theme = config_handler.get("theme", "White")
        self.notifications_enabled = bool(
            config_handler.get("notifications_enabled", True)
        )
        super(NfsBrowser, self).__init__(*args, **kwargs)
        self.load_all_kv_files(os.path.join(self.directory, "View"))
        self.manager_screens = UI()
        self.loading_layout = None
        self.notification = None
        self.ban_layout = None
        self.view_model = ApplicationLayerModel()
        self.download_modal = DownloadRequestModal()
        self.context_menu_modal = ContextMenuModal()
        self.permission_modal = PermissionRequestModal()
        self._active_downloads = set()
        self._completed_downloads = set()
        self._permission_queue = []
        self._permission_modal_active = False
        self._user_allowed_permission_requests = set()
        self._background_playback_active = False
        self._background_media_playing = False
        self._texture_updates_paused = False
        self._wake_locker = (
            WakeLocker(tag="NfsBrowser::MusicWakeLock", level="partial")
            if sys.platform == "android"
            else None
        )
        self._wifi_locker = (
            WifiLocker(tag="NfsBrowser::MusicWifiLock")
            if sys.platform == "android"
            else None
        )
        if sys.platform == "android":
            create_notification_channel()
            set_media_action_handler(self._on_media_notification_action)
        Window.bind(on_restore=self._on_window_restore)
        if _platform == "android":
            config_handler.set_filepath(os.path.join(self.user_data_dir, "config.json"))
            self.notifications_enabled = bool(
                config_handler.get("notifications_enabled", True)
            )

    def _get_accepted_path(self) -> str:
        base_dir = self.user_data_dir if _platform == "android" else self.directory
        return os.path.join(base_dir, ".accepted")

    def on_current_se(self, *args) -> None:
        self.se_source = REFS.get(self.current_se, "")

    def on_theme(self, *args) -> None:
        config_handler.update({"theme": self.theme})
        super(CarbonApp, self).on_theme(*args)
        self.apply_styles()

    def apply_styles(self, *args) -> None:
        Window.clearcolor = self.background
        icon_style = "Dark" if self.theme in ["White", "Gray10"] else "Light"
        update_system_ui(
            self.background, self.background, icon_style=icon_style, pad_nav=True
        )

    def _init_ui_elements(self):
        if self.loading_layout is None:
            self.loading_layout = LoadingLayout()
        if self.notification is None:
            self.notification = CNotificationToast()
        if self.ban_layout is None:
            self.ban_layout = BanLayout()

    def build(self) -> UI:
        self._init_ui_elements()
        self.main_screen = MainScreen(name="main screen")
        self.apply_styles()
        return self.main_screen

    def build_app(self) -> UI:
        self._init_ui_elements()
        self.main_screen = MainScreen(name="main screen")
        self.apply_styles()
        return self.main_screen

    def generate_application_screens(self, *args) -> None:
        # adds different screen widgets to the screen manager
        import View.screens

        screens = View.screens.screens

        for i, name_screen in enumerate(screens.keys()):
            model = screens[name_screen]["view_model"]()
            view = screens[name_screen]["object"](view_model=model)
            model.add_observer(view)
            view.manager_screens = self.manager_screens
            view.name = name_screen

            self.manager_screens.add_widget(view)

    def on_start(self):
        accepted_path = self._get_accepted_path()
        if not os.path.isfile(accepted_path):
            lt = AgreementLayout()
            Window.add_widget(lt)
        elif not config_handler.get("permissions_requested", False):
            Clock.schedule_once(self.request_initial_permissions, 0.2)

        self.generate_application_screens()
        self.main_screen.ids.main_layout.add_widget(self.manager_screens)
        self._running = True
        self.loading_state(False)

    def _is_music_playing(self) -> bool:
        if not self.current_webview:
            return False
        current_url = self.current_webview.url
        if not current_url or current_url == "about:blank":
            return False
        if sys.platform != "android":
            return False
        try:
            activity = AndroidPythonActivity.mActivity
            audio_manager = cast(
                AndroidAudioManager,
                activity.getSystemService(AndroidContext.AUDIO_SERVICE),
            )
            if audio_manager is not None:
                return bool(audio_manager.isMusicActive())
        except Exception as e:
            Logger.warning(f"NfsBrowser: Failed to query AudioManager: {e}")
        return False

    def _force_webview_redraw(self, webview=None) -> None:
        target = webview or self.current_webview
        if not target or self._texture_updates_paused:
            return
        if sys.platform == "android" and getattr(target, "native_webview", None):
            try:
                target.update_gl_surface()
            except Exception as e:
                Logger.warning(f"NfsBrowser: update_gl_surface failed on resume: {e}")
            if hasattr(target, "_rebind_texture"):
                target._rebind_texture(0)
        for attr in ("oes_binder", "fbo", "canvas"):
            obj = getattr(target, attr, None)
            if obj is not None:
                obj.ask_update()

    def _on_window_restore(self, *args) -> None:
        if not self._texture_updates_paused and self.current_webview:
            self._force_webview_redraw(self.current_webview)

    def _set_webview_texture_updates(self, enabled: bool) -> None:
        webview = self.current_webview
        if not webview:
            return
        self._texture_updates_paused = not enabled
        frame_listener = getattr(webview, "_java_frame_listener", None)
        if frame_listener is not None and not getattr(
            webview, "_nfs_frame_gate_installed", False
        ):
            orig_update = webview.update_gl_surface

            def _gated_frame_callback(dt=None):
                if not self._texture_updates_paused:
                    orig_update(dt)

            webview.update_gl_surface = _gated_frame_callback
            frame_listener.callback = _gated_frame_callback
            frame_listener._trigger = Clock.create_trigger(_gated_frame_callback, -1)
            webview._nfs_frame_gate_installed = True

        if sys.platform != "android" or not getattr(webview, "native_webview", None):
            return

        if enabled:
            if frame_listener is not None:
                webview.native_webview.setOnFrameReadyListener(frame_listener)
            if hasattr(webview.native_webview, "refreshAfterResume"):
                webview.native_webview.refreshAfterResume()
            for delay in (0, 0.05, 0.25):
                Clock.schedule_once(
                    lambda dt, wv=webview: self._force_webview_redraw(wv), delay
                )
        else:
            if frame_listener is not None:
                if getattr(frame_listener, "_trigger", None) is not None:
                    Clock.unschedule(frame_listener._trigger)
                Clock.unschedule(frame_listener.callback)
            Clock.unschedule(webview.update_gl_surface)
            webview.native_webview.setOnFrameReadyListener(None)

    def _set_background_locks(self, active: bool) -> None:
        if active:
            if self._wake_locker and not self._wake_locker.is_held():
                self._wake_locker.acquire()
            if self._wifi_locker and not self._wifi_locker.is_held():
                self._wifi_locker.acquire()
        else:
            if self._wake_locker and self._wake_locker.is_held():
                self._wake_locker.release()
            if self._wifi_locker and self._wifi_locker.is_held():
                self._wifi_locker.release()

    def _release_background_playback_resources(self) -> None:
        self._set_background_locks(False)
        if sys.platform == "android":
            cancel_music_notification()

    def _get_media_notification_info(self) -> tuple[str, str, str | None]:
        url = self.current_webview.url if self.current_webview else ""
        host = urlparse(url or "").netloc or "Nfs Browser"
        clean_host = host.lower()
        for prefix in ("www.", "m.", "music."):
            if clean_host.startswith(prefix):
                clean_host = clean_host[len(prefix) :]
        site_label = clean_host.split(".")[0].capitalize() if "." in clean_host else host
        title = f"{site_label} is playing media" if site_label else "Playing media"
        artist = host

        icon_path = None
        try:
            entrypoint = self.manager_screens.get_screen("entrypoint screen")
            webview_screen = entrypoint.ids.manager_screens.get_screen("webview")
            if webview_screen and webview_screen.icon:
                icon_path = webview_screen.icon
        except Exception:
            icon_path = None

        return title, artist, icon_path

    def _refresh_music_notification(self) -> None:
        if sys.platform != "android" or not self.notifications_enabled:
            return
        title, artist, icon_path = self._get_media_notification_info()
        native_wv = (
            getattr(self.current_webview, "native_webview", None)
            if self.current_webview
            else None
        )
        show_music_notification(
            title=title,
            artist=artist,
            icon_path=icon_path,
            is_playing=self._background_media_playing,
            native_webview=native_wv,
        )

    def _on_media_notification_action(self, action: str, value: int = -1) -> None:
        if action in ("play", "sync_playing"):
            self._background_media_playing = True
            self._set_background_locks(True)
        elif action in ("pause", "sync_paused"):
            self._background_media_playing = False
            self._set_background_locks(False)
        elif action == "stop":
            self._background_media_playing = False
            self._background_playback_active = False
            self._set_background_locks(False)

    def on_resume(self):
        was_bg_playback = self._background_playback_active
        self._background_playback_active = False
        self._background_media_playing = False
        self._release_background_playback_resources()
        self._set_webview_texture_updates(True)
        if not was_bg_playback and self.current_webview:
            self.current_webview.resume_webview()
        return super().on_resume()

    def on_pause(self, *args) -> None:
        if self._is_music_playing():
            self._background_playback_active = True
            self._background_media_playing = True
            self._set_webview_texture_updates(False)
            self._set_background_locks(True)
            self._refresh_music_notification()
        else:
            self._background_playback_active = False
            self._background_media_playing = False
            if self.current_webview:
                self.current_webview.pause_webview()
        return True

    def on_stop(self, *args) -> None:
        self._running = False
        self._background_playback_active = False
        self._background_media_playing = False
        self._release_background_playback_resources()
        if sys.platform == "android":
            unregister_media_receiver()
        destroyed = set()
        for webview in list(self.tabs.values()) + (
            [self.current_webview] if self.current_webview else []
        ):
            if webview and id(webview) not in destroyed:
                destroyed.add(id(webview))
                webview.destroy_webview()
        if sys.platform == "android":
            service_manager.terminate_pool()

    def open_download_modal(
        self,
        url: str,
        user_agent: str = "",
        content_disposition: str = "",
        mimetype: str = "",
    ) -> None:
        self.download_modal.configure(
            url=url,
            user_agent=user_agent,
            content_disposition=content_disposition,
            mime_type=mimetype,
        )
        self.download_modal.open()

    def open_context_menu(self, hit_type: int, url: str) -> None:
        if not url:
            return
        self.context_menu_modal.configure(hit_type=hit_type, url=url)
        self.context_menu_modal.open()

    def open_permission_modal(
        self, request_id: int, origin: str, resources: list[str]
    ) -> None:
        if self._permission_modal_active or self.permission_modal.request_id >= 0:
            self._permission_queue.append((int(request_id), origin, list(resources or [])))
            return
        self._permission_modal_active = True
        self.permission_modal.configure(
            request_id=request_id,
            origin=origin,
            resources=resources,
            on_finish=self._on_permission_modal_closed,
        )
        self.permission_modal.open()

    def _on_permission_modal_closed(self) -> None:
        self._permission_modal_active = False
        if self._permission_queue:
            req_id, origin, resources = self._permission_queue.pop(0)
            Clock.schedule_once(
                lambda dt: self.open_permission_modal(req_id, origin, resources), 0
            )

    def cancel_permission_request(self, request_id: int) -> None:
        req_id = int(request_id)
        self._permission_queue = [
            item for item in self._permission_queue if item[0] != req_id
        ]
        self._user_allowed_permission_requests.discard(req_id)
        if self.permission_modal.request_id == req_id:
            self.permission_modal.cancel_from_native()

    def mark_permission_allowed(self, request_id: int) -> None:
        self._user_allowed_permission_requests.add(int(request_id))

    def handle_permission_result(
        self,
        request_id: int,
        origin: str,
        granted_resources: list[str],
        denied_resources: list[str],
    ) -> None:
        req_id = int(request_id)
        was_allowed = req_id in self._user_allowed_permission_requests
        self._user_allowed_permission_requests.discard(req_id)
        if was_allowed and denied_resources:
            denied_labels = ", ".join(format_resource_names(denied_resources))
            self.notify(
                title="Permission denied",
                subtitle=denied_labels or "Required device permission was denied.",
                status="Warning",
            )

    def handle_download_progress(self, file_name: str, progress: int) -> None:
        if not file_name:
            return
        if progress < 100:
            self._active_downloads.add(file_name)
            self._completed_downloads.discard(file_name)
        elif file_name not in self._completed_downloads:
            self._active_downloads.discard(file_name)
            self._completed_downloads.add(file_name)
            self.notify(
                title="Download complete",
                subtitle=file_name,
                status="Success",
            )

    def accept_agreement(self, *args) -> None:
        accepted_path = self._get_accepted_path()
        os.makedirs(os.path.dirname(accepted_path), exist_ok=True)
        with open(accepted_path, "w", encoding="utf-8") as agreement_file:
            agreement_file.write("")
        Clock.schedule_once(self.request_initial_permissions, 0.2)

    def request_initial_permissions(self, *args) -> None:
        if sys.platform != "android":
            return
        config_handler.update({"permissions_requested": True})
        if startup_permissions and not is_permission_granted(startup_permissions):
            self.request_permissions(
                startup_permissions, callback=self._on_permissions_result
            )

    def request_permissions(self, permissions=None, callback=None) -> None:
        if sys.platform == "android":
            request_android_permissions(permissions, callback=callback)
        elif callback is not None:
            target = permissions or []
            Clock.schedule_once(
                lambda dt: callback(target, [True] * len(target)), 0
            )

    def _on_permissions_result(self, permissions, results) -> None:
        denied = [perm for perm, granted in zip(permissions, results) if not granted]
        if denied:
            Logger.warning(f"NfsBrowser: Denied permissions: {denied}")
            if any("POST_NOTIFICATIONS" in perm for perm in denied):
                self.notifications_enabled = False
                config_handler.update({"notifications_enabled": False})
        else:
            Logger.info("NfsBrowser: All requested permissions granted.")

    def sync_notifications_state(self) -> bool:
        enabled = bool(config_handler.get("notifications_enabled", True))
        if sys.platform == "android" and startup_permissions:
            if not is_permission_granted(startup_permissions):
                enabled = False
        self.notifications_enabled = enabled
        return enabled

    def set_notifications_enabled(self, enabled: bool, toggle=None) -> None:
        target_state = bool(enabled)
        if not target_state:
            self.notifications_enabled = False
            config_handler.update({"notifications_enabled": False})
            if sys.platform == "android":
                cancel_music_notification()
            if toggle is not None:
                toggle.active = False
            return

        if (
            sys.platform == "android"
            and startup_permissions
            and not is_permission_granted(startup_permissions)
        ):
            def _after_notif_permission(_perms, results):
                granted = bool(results) and all(results)
                self.notifications_enabled = granted
                config_handler.update({"notifications_enabled": granted})
                if toggle is not None:
                    toggle.active = granted
                if not granted:
                    self.notify(
                        title="Notifications disabled",
                        subtitle="Allow notification permission in system settings.",
                        status="Warning",
                    )

            self.request_permissions(startup_permissions, callback=_after_notif_permission)
            return

        self.notifications_enabled = True
        config_handler.update({"notifications_enabled": True})
        if toggle is not None:
            toggle.active = True

    def referrer(self, destination: str = None) -> None:
        if self.manager_screens.current != destination:
            self.manager_screens.current = destination
        # try:
        #         # if not destination in self.manager_screens.upstream_views:
        #         #     self.manager_screens.switch(destination)
        #         # else:
        #         #     self.manager_screens.current = destination
        # except Exception as e:
        #     print(e)

    def notify(
        self,
        title: str = "",
        subtitle: str = "",
        status: str = "Info",
        time_caption_enabled: bool = True,
        *args,
    ) -> None:
        self.notification.title = title
        self.notification.subtitle = subtitle
        self.notification.status = status
        self.notification.time_caption_enabled = time_caption_enabled
        self.notification.open()

    def web_open(self, url: str) -> None:
        webbrowser.open_new_tab(url)

    @mainthread
    def ban_state(self, state: bool = False, master: object = Window, *args) -> None:
        try:
            if state and not (
                hasattr(master, "ban_layout") and master.ban_layout != None
            ):
                master.ban_layout = BanLayout()
                _layout_ref = weakref.ref(master.ban_layout)
                master.add_widget(master.ban_layout)
                _layout_ref = None
            else:
                master.remove_widget(master.ban_layout)
                master.ban_layout = None
        except:
            return None

    @mainthread
    def loading_state(
        self, state: bool = False, master: object = Window, *args
    ) -> None:
        if sys.platform == "android":
            if not _ACTIVE_LOADERS.get("default", None) and state:
                create_loader()
            else:
                remove_loader()
            return
        try:
            if state and not (
                hasattr(master, "loading_layout") and master.loading_layout != None
            ):
                master.loading_layout = LoadingLayout()
                _layout_ref = weakref.ref(master.loading_layout)
                master.add_widget(master.loading_layout)
                _layout_ref = None
            else:
                master.remove_widget(master.loading_layout)
                master.loading_layout = None
        except Exception as e:
            Logger.error(f"NfsBrowser: Loading State Error {e}")
            return None

    #### SEARCH #######

    def search(self, text, *args) -> None:
        if not text or not isinstance(text, str) or not text.strip():
            self._handle_empty_input()
            return

        query = text.strip()

        if len(query) > 2048:
            self._handle_error("Query exceeds maximum allowed length.")
            return

        if self._is_url(query):
            self._navigate_to_url(query)
            return

        if '"' in query or "site:" in query or "OR" in query:
            self._execute_advanced_search(query)
            return

        self._execute_standard_search(query)

    def _is_url(self, text: str) -> bool:
        """
        Determines if a string is a likely URL.
        Catches explicit (http://) and implicit (example.com) URLs.
        """
        parsed = urlparse(text)
        if parsed.scheme and parsed.netloc:
            return True

        url_pattern = re.compile(
            r"^(www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{2,6}\b([-a-zA-Z0-9()@:%_\+.~#?&//=]*)$"
        )
        return bool(url_pattern.match(text))

    def _navigate_to_url(self, url: str) -> None:
        if not url.startswith(("http://", "https://", "file://", "ftp://")):
            url = f"https://{url}"
        if self.current_webview:
            Clock.schedule_once(lambda dt: self.current_webview.load_url(url), 0.15)
        print(f"[ACTION] Navigating directly to URL: {url}")

    def _execute_standard_search(self, query: str) -> None:
        url = f"{SQueries[self.current_se]}{quote_plus(query)}"
        if self.current_webview:
            Clock.schedule_once(lambda dt: self.current_webview.load_url(url), 0.15)
        print(f"[ACTION] Executing standard text search for: '{query}'")

    def _execute_advanced_search(self, query: str) -> None:
        url = f"{SQueries[self.current_se]}{quote_plus(query)}"
        if self.current_webview:
            Clock.schedule_once(lambda dt: self.current_webview.load_url(url), 0.15)
        print(f"[ACTION] Executing advanced text search for: '{query}'")

    def _handle_empty_input(self) -> None:
        print("[ACTION] Ignored: Input is empty or invalid.")

    def _handle_error(self, message: str) -> None:
        print(f"[ERROR] {message}")


def main(*args) -> None:
    app = NfsBrowser()
    app.run()


if __name__ == "__main__":
    main()
