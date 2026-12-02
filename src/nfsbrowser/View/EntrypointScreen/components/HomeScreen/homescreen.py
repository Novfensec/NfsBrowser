from kivy.clock import Clock
from kivy.properties import StringProperty
from kivy.uix.behaviors import ButtonBehavior

from carbonkivy.behaviors import SelectableBehavior, SelectionBehavior
from carbonkivy.uix.dropdown import CDropdown
from carbonkivy.uix.boxlayout import CBoxLayout

from View.components.RoundedBoxLayout import RoundedBoxLayout
from View.base_screen import BaseScreenView

from libs.confighandler import config_handler


class SEDropdown(SelectionBehavior, CDropdown):

    def __init__(self, **kwargs):
        super(SEDropdown, self).__init__(**kwargs)

    def on_selected_items(self, *args) -> None:
        self.visibility = False


class SEOption(ButtonBehavior, RoundedBoxLayout, SelectableBehavior):

    title = StringProperty()

    source = StringProperty()

    def __init__(self, **kwargs):
        super(SEOption, self).__init__(**kwargs)

    def on_kv_post(self, base_widget):
        super().on_kv_post(base_widget)
        self.selected = self.title.lower() == config_handler.get("search_engine")

    def on_selected(self, *args) -> None:
        if self.selected:
            config_handler.update({"search_engine": self.title.lower()})


class HomeScreen(BaseScreenView):

    current_se = StringProperty()

    se_source = StringProperty()

    def __init__(self, *args, **kwargs) -> None:
        super(HomeScreen, self).__init__(*args, **kwargs)
        self.se_dropdown = SEDropdown()
        self.current_se = config_handler.get("search_engine", "google")
        self.app.current_se = config_handler.get("search_engine", "google")

    def on_kv_post(self, base_widget):
        self.se_dropdown.master = self.ids.engine_icon
        return super().on_kv_post(base_widget)
