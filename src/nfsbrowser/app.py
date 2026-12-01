import os
import sys

if sys.platform == "android":
    os.environ["KIVY_GL_BACKEND"] = "gl"

# from kivy.config import Config
# Config.set("graphics", "maxfps", "0")

from kivy.resources import resource_add_path

sys.path.insert(0, os.path.dirname(__file__))
resource_add_path(os.path.dirname(__file__))

if sys.platform == "android":
    from libs.android.loading import create_loader, remove_loader, _ACTIVE_LOADERS
    from libs.android.permission import (
        is_permission_granted,
        request_android_permissions,
        required_permissions,
    )
    from libs.android.service_manager import service_manager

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
from kivy.properties import ObjectProperty, DictProperty, StringProperty
from kivy.resources import resource_add_path

from View.base_screen import BanLayout, LoadingLayout
from View.components.AgreementLayout import AgreementLayout
from View.components.ContextMenuModal import ContextMenuModal
from View.components.DownloadRequestModal import DownloadRequestModal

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

    def __init__(self, *args, **kwargs):
        self.defaults = False
        self.theme = config_handler.get("theme", "White")
        super(NfsBrowser, self).__init__(*args, **kwargs)
        self.load_all_kv_files(os.path.join(self.directory, "View"))
        self.manager_screens = UI()
        self.loading_layout = None
        self.notification = None
        self.ban_layout = None
        self.view_model = ApplicationLayerModel()
        self.download_modal = DownloadRequestModal()
        self.context_menu_modal = ContextMenuModal()
        self._active_downloads = set()
        self._completed_downloads = set()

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
        accepted_path = os.path.join(self.directory, ".accepted")
        if not os.path.isfile(accepted_path):
            lt = AgreementLayout()
            Window.add_widget(lt)
        elif not config_handler.get("permissions_requested", False):
            Clock.schedule_once(self.request_initial_permissions, 0.2)

        self.generate_application_screens()
        self.main_screen.ids.main_layout.add_widget(self.manager_screens)
        self._running = True
        self.loading_state(False)

    def on_resume(self):
        if self.current_webview:
            self.current_webview.resume_webview()
        return super().on_resume()

    def on_pause(self, *args) -> None:
        if self.current_webview:
            self.current_webview.pause_webview()
        return True

    def on_stop(self, *args) -> None:
        self._running = False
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
        with open(
            os.path.join(self.directory, ".accepted"), "w", encoding="utf-8"
        ) as agreement_file:
            agreement_file.write("")
        Clock.schedule_once(self.request_initial_permissions, 0.2)

    def request_initial_permissions(self, *args) -> None:
        if sys.platform != "android":
            return
        config_handler.update({"permissions_requested": True})
        if not is_permission_granted(required_permissions):
            self.request_permissions(
                required_permissions, callback=self._on_permissions_result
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
        else:
            Logger.info("NfsBrowser: All requested permissions granted.")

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
