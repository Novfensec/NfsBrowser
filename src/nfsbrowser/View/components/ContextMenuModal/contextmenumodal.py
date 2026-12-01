from kivy.app import App
from kivy.core.clipboard import Clipboard
from kivy.properties import NumericProperty, StringProperty

from carbonkivy.uix.modal import CModal


HIT_IMAGE = 5
HIT_ANCHOR = 7
HIT_IMAGE_ANCHOR = 8


class ContextMenuModal(CModal):

    hit_type = NumericProperty(0)

    url = StringProperty()

    def configure(self, hit_type: int, url: str) -> None:
        self.hit_type = int(hit_type or 0)
        self.url = url or ""

    def open_link(self) -> None:
        url = self.url
        self.dismiss()
        app = App.get_running_app()
        if app and app.current_webview and url:
            app.current_webview.load_url(url)

    def copy_link(self) -> None:
        url = self.url
        self.dismiss()
        if not url:
            return
        Clipboard.copy(url)
        app = App.get_running_app()
        if app:
            app.notify(title="Copied to clipboard", subtitle=url, status="Info")

    def download_target(self) -> None:
        url = self.url
        self.dismiss()
        app = App.get_running_app()
        if app and url:
            app.open_download_modal(url=url)

    def open_external(self) -> None:
        url = self.url
        self.dismiss()
        app = App.get_running_app()
        if app and url:
            app.web_open(url)
