from View.base_screen import BaseScreenView


class SettingsScreen(BaseScreenView):

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

    def on_pre_enter(self, *args) -> None:
        toggle = self.ids.get("notifications_toggle")
        if toggle is not None and self.app is not None:
            toggle.active = self.app.sync_notifications_state()
