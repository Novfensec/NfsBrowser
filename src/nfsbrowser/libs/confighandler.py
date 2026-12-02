import os
import json

from kivy.utils import platform as _platform
from nfsbrowser.root import ROOT


def _get_default_config_path():
    if _platform == "android":
        from kivy.app import App

        running_app = App.get_running_app()
        if running_app is not None and running_app.user_data_dir:
            data_dir = running_app.user_data_dir
        else:
            data_dir = ""
            try:
                from jnius import autoclass, cast

                python_activity = autoclass("org.kivy.android.PythonActivity")
                activity = python_activity.mActivity
                if activity is not None:
                    context = cast("android.content.Context", activity)
                    file_p = cast("java.io.File", context.getFilesDir())
                    data_dir = file_p.getAbsolutePath()
            except Exception:
                data_dir = ""
            if not data_dir:
                data_dir = os.environ.get("ANDROID_PRIVATE") or os.path.join(
                    ROOT, "data"
                )
        return os.path.join(data_dir, "config.json")
    return os.path.join(ROOT, "data", "config.json")


class ConfigHandler:
    def __init__(self, filepath=None):
        """Initializes the handler with a file path."""
        self.filepath = filepath or _get_default_config_path()
        self._ensure_file_exists()

    def set_filepath(self, filepath):
        """Updates the target config file path and ensures it exists."""
        self.filepath = filepath
        self._ensure_file_exists()

    def _ensure_file_exists(self):
        """Creates an empty JSON file if one does not already exist."""
        parent = os.path.dirname(self.filepath)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if not os.path.exists(self.filepath):
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump({}, f)

    def load(self):
        """Loads and returns the current configuration as a dictionary."""
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, FileNotFoundError):
            return {}

    def save(self, data):
        """Saves the provided dictionary to the JSON file."""
        parent = os.path.dirname(self.filepath)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)

    def get(self, key=None, default=None):
        """
        Retrieves a specific key's value.
        If no key is provided, returns the entire configuration dictionary.
        """
        config = self.load()
        if key is None:
            return config
        return config.get(key, default)

    def update(self, new_data):
        """
        Updates the configuration with a dictionary and saves the changes.
        """
        if not isinstance(new_data, dict):
            raise ValueError("Data passed to update() must be a dictionary.")

        config = self.load()
        config.update(new_data)
        self.save(config)


config_handler = ConfigHandler()
