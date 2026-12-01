import sys
from typing import Callable

from kivy.clock import Clock
from kivy.logger import Logger

if sys.platform == "android":
    from android.permissions import (  # type: ignore
        Permission,
        check_permission,
        request_permissions,
    )
    from android.runnable import run_on_ui_thread  # type: ignore
    from jnius import autoclass

    Build_VERSION = autoclass("android.os.Build$VERSION")
    sdk_int = Build_VERSION.SDK_INT

    required_permissions = [
        Permission.ACCESS_COARSE_LOCATION,
        Permission.ACCESS_FINE_LOCATION,
        Permission.CAMERA,
        Permission.RECORD_AUDIO,
    ]

    if sdk_int >= 33:
        required_permissions.extend(
            [
                Permission.POST_NOTIFICATIONS,
                Permission.READ_MEDIA_IMAGES,
                Permission.READ_MEDIA_VIDEO,
                Permission.READ_MEDIA_AUDIO,
            ]
        )
    else:
        required_permissions.extend(
            [
                Permission.READ_EXTERNAL_STORAGE,
                Permission.WRITE_EXTERNAL_STORAGE,
            ]
        )
else:
    sdk_int = 0
    required_permissions = []

    def run_on_ui_thread(func):
        return func


def _deduplicate_permissions(permissions: list[str]) -> list[str]:
    """Return unique permissions while preserving their original order."""
    return list(dict.fromkeys(permissions))


def get_storage_permissions() -> list[str]:
    """Return runtime storage permissions needed for writing downloads on older Android APIs."""
    if sys.platform != "android":
        return []
    if sdk_int < 29:
        return [Permission.WRITE_EXTERNAL_STORAGE]
    return []


def get_missing_permissions(permissions: list[str] | None = None) -> list[str]:
    """Return the subset of permissions that are not currently granted."""
    target_permissions = _deduplicate_permissions(
        required_permissions if permissions is None else permissions
    )
    if sys.platform != "android":
        return []
    return [perm for perm in target_permissions if not check_permission(perm)]


def is_permission_granted(permissions: list[str] | None = None) -> bool:
    """
    Check if all given Android permissions are granted.

    Args:
        permissions (list[str] | None): List of Android permission strings.
            Defaults to `required_permissions`.

    Returns:
        bool: True if ALL are granted, False otherwise.
    """
    return len(get_missing_permissions(permissions)) == 0


@run_on_ui_thread
def _request_permissions_native(
    missing_permissions: list[str],
    target_permissions: list[str],
    callback: Callable[[list[str], list[bool]], None] | None = None,
) -> None:
    def _on_result(permissions, results):
        result_map = dict(zip(permissions, results))
        granted_permissions = [perm for perm, res in zip(permissions, results) if res]
        denied_permissions = [
            perm for perm, res in zip(permissions, results) if not res
        ]

        if granted_permissions:
            Logger.info(f"Permissions: Granted {granted_permissions}")
        if denied_permissions:
            Logger.warning(f"Permissions: Denied {denied_permissions}")
        if not granted_permissions and not denied_permissions:
            Logger.warning("Permissions: Request interrupted with empty results.")

        if callback is not None:
            combined_results = [
                bool(result_map.get(perm, check_permission(perm)))
                for perm in target_permissions
            ]
            Clock.schedule_once(
                lambda dt: callback(target_permissions, combined_results), 0
            )

    request_permissions(missing_permissions, _on_result)


def request_android_permissions(
    requested_permissions: list[str] | None = None,
    callback: Callable[[list[str], list[bool]], None] | None = None,
) -> None:
    """Request any ungranted Android runtime permissions and optionally notify a callback."""
    target_permissions = _deduplicate_permissions(
        required_permissions if requested_permissions is None else requested_permissions
    )

    if sys.platform != "android":
        if callback is not None:
            Clock.schedule_once(
                lambda dt: callback(target_permissions, [True] * len(target_permissions)),
                0,
            )
        return

    missing_permissions = get_missing_permissions(target_permissions)
    if not missing_permissions:
        Logger.info("Permissions: All requested permissions already granted.")
        if callback is not None:
            Clock.schedule_once(
                lambda dt: callback(target_permissions, [True] * len(target_permissions)),
                0,
            )
        return

    Logger.info(f"Permissions: Requesting {missing_permissions}")
    _request_permissions_native(missing_permissions, target_permissions, callback)
