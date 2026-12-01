from urllib.parse import urlparse

from kivy.app import App
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, StringProperty

from carbonkivy.uix.modal import CModal


RESOURCE_LABELS = {
    "camera": "Camera",
    "microphone": "Microphone",
    "geolocation": "Location",
    "protected_media": "Protected media playback",
    "midi": "MIDI devices",
}


def format_origin_label(origin: str) -> str:
    if not origin:
        return "This website"
    parsed = urlparse(origin)
    return parsed.netloc or origin


def format_resource_names(resources: list[str]) -> list[str]:
    formatted = []
    for res in resources or []:
        key = str(res).strip().lower()
        label = RESOURCE_LABELS.get(key, str(res).strip())
        if label and label not in formatted:
            formatted.append(label)
    return formatted


class PermissionRequestModal(CModal):

    request_id = NumericProperty(-1)

    origin = StringProperty()

    origin_label = StringProperty("This website")

    resources = ListProperty()

    resources_text = StringProperty()

    remember_choice = BooleanProperty(False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._resolved = True
        self._on_finish = None

    def configure(
        self,
        request_id: int,
        origin: str,
        resources: list[str],
        on_finish=None,
    ) -> None:
        self.request_id = int(request_id)
        self.origin = origin or ""
        self.origin_label = format_origin_label(self.origin)
        self.resources = list(resources or [])
        labels = format_resource_names(self.resources)
        self.resources_text = ", ".join(labels) if labels else "Device access"
        self.remember_choice = False
        if "remember_checkbox" in self.ids:
            self.ids.remember_checkbox.active = False
        self._resolved = False
        self._on_finish = on_finish

    def allow(self) -> None:
        if self._resolved or self.request_id < 0:
            self.dismiss()
            return
        self._resolved = True
        req_id = self.request_id
        resources = list(self.resources)
        retain = bool(
            self.ids.remember_checkbox.active
            if "remember_checkbox" in self.ids
            else self.remember_choice
        )
        self.dismiss()

        app = App.get_running_app()
        if app and app.current_webview:
            if hasattr(app, "mark_permission_allowed"):
                app.mark_permission_allowed(req_id)
            app.current_webview.grant_permission(
                req_id, resources=resources, retain=retain
            )

    def deny(self) -> None:
        if self._resolved or self.request_id < 0:
            self.dismiss()
            return
        self._resolved = True
        req_id = self.request_id
        retain = bool(
            self.ids.remember_checkbox.active
            if "remember_checkbox" in self.ids
            else self.remember_choice
        )
        self.dismiss()

        app = App.get_running_app()
        if app and app.current_webview:
            app.current_webview.deny_permission(req_id, retain=retain)

    def cancel_from_native(self) -> None:
        self._resolved = True
        self.request_id = -1
        self.dismiss()

    def on_dismiss(self):
        if not self._resolved and self.request_id >= 0:
            self._resolved = True
            app = App.get_running_app()
            if app and app.current_webview:
                app.current_webview.deny_permission(self.request_id, retain=False)
        self.request_id = -1
        finish_cb = self._on_finish
        self._on_finish = None
        if finish_cb is not None:
            finish_cb()
        return super().on_dismiss()
