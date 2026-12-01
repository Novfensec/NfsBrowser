from kivy.animation import Animation
from kivy.metrics import dp
from kivy.properties import NumericProperty, StringProperty

from View.base_screen import BaseScreenView

from carbonkivy.uix.divider import CDivider

from nfswebview import NfsWebviewWidget


class ProgressDivider(CDivider):

    progressive_width = NumericProperty()

    def __init__(self, **kwargs):
        super(ProgressDivider, self).__init__(**kwargs)
        self.animation = Animation()

    def update_progressive(self, progress, *args) -> None:
        self.animation.cancel_all(self)
        self.animation = Animation(progressive_width=progress, d=0.15)
        self.animation.start(self)


class WebviewScreen(BaseScreenView):

    url = StringProperty()

    icon = StringProperty()

    progress = NumericProperty()

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.generate_webview()

    def generate_webview(self, *args) -> None:
        default_webview = NfsWebviewWidget(url="about:blank")
        self.app.current_webview = default_webview
        self.app.tabs.update({len(self.app.tabs.keys()) + 1: default_webview})

    def on_kv_post(self, base_widget):
        super().on_kv_post(base_widget)
        self.attach_webview()

    def attach_webview(self, *args) -> None:
        webview = self.app.current_webview
        if not webview:
            return
        if webview.parent is None:
            self.ids.webview_layout.add_widget(webview)
        webview.bind(
            on_url_changed=self.setter("url"),
            on_icon_changed=self.setter("icon"),
            on_progress=self._on_webview_progress,
            on_download_request=self._on_download_request,
            on_download_progress=self._on_download_progress,
            on_new_tab_request=self._on_new_tab_request,
            on_fullscreen_enter=self._on_fullscreen_enter,
            on_fullscreen_exit=self._on_fullscreen_exit,
            on_context_menu=self._on_context_menu,
            on_permission_request=self._on_permission_request,
            on_permission_result=self._on_permission_result,
            on_permission_request_canceled=self._on_permission_request_canceled,
        )

    def _on_webview_progress(self, instance, progress: int) -> None:
        self.progress = progress
        divider = self.ids.get("progress_divider")
        if divider is not None:
            ratio = max(0.0, min(1.0, float(progress) / 100.0))
            divider.update_progressive(ratio * divider.width)

    def _on_download_request(
        self,
        instance,
        url: str,
        user_agent: str,
        content_disposition: str,
        mimetype: str,
    ) -> None:
        self.app.open_download_modal(
            url=url,
            user_agent=user_agent,
            content_disposition=content_disposition,
            mimetype=mimetype,
        )

    def _on_download_progress(self, instance, file_name: str, progress: int) -> None:
        self.app.handle_download_progress(file_name, progress)

    def _on_new_tab_request(self, instance, url: str) -> None:
        if not url:
            return
        self.app.current_webview.load_url(url)
        if self.manager_screens and self.manager_screens.current != "webview":
            self.manager_screens.current = "webview"

    def _on_fullscreen_enter(self, instance) -> None:
        entrypoint = self.app.manager_screens.get_screen("entrypoint screen")
        if entrypoint and hasattr(entrypoint, "set_fullscreen_mode"):
            entrypoint.set_fullscreen_mode(True)

    def _on_fullscreen_exit(self, instance) -> None:
        entrypoint = self.app.manager_screens.get_screen("entrypoint screen")
        if entrypoint and hasattr(entrypoint, "set_fullscreen_mode"):
            entrypoint.set_fullscreen_mode(False)

    def _on_context_menu(self, instance, hit_type: int, extra: str) -> None:
        self.app.open_context_menu(hit_type, extra)

    def _on_permission_request(
        self, instance, request_id: int, origin: str, resources: list[str]
    ) -> None:
        self.app.open_permission_modal(request_id, origin, resources)

    def _on_permission_result(
        self,
        instance,
        request_id: int,
        origin: str,
        granted_resources: list[str],
        denied_resources: list[str],
    ) -> None:
        self.app.handle_permission_result(
            request_id, origin, granted_resources, denied_resources
        )

    def _on_permission_request_canceled(self, instance, request_id: int) -> None:
        self.app.cancel_permission_request(request_id)

    def on_url(self, *args) -> None:
        if self.url == "about:blank":
            self.manager_screens.current = "home"
