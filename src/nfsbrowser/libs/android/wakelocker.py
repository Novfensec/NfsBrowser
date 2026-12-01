import logging
from jnius import autoclass, cast
from kivy.utils import platform

logger = logging.getLogger("WakeLocker")

if platform == "android":
    Build_VERSION = autoclass("android.os.Build$VERSION")
    Context = autoclass("android.content.Context")
    PowerManager = autoclass("android.os.PowerManager")
    WifiManager = autoclass("android.net.wifi.WifiManager")

    PythonService = autoclass("org.kivy.android.PythonService")
    app_context = PythonService.mService
    if app_context is None:
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        app_context = PythonActivity.mActivity
else:
    Build_VERSION = None
    WifiManager = None
    app_context = None


class WakeLocker:
    """
    An isolated API to manage Android WakeLocks.
    Default lock level is PARTIAL_WAKE_LOCK (keeps CPU running, allows screen to turn off).
    """

    def __init__(self, tag="AwferDriver::WakeLock", level="partial"):
        self.tag = tag
        self.wake_lock = None

        if platform != "android" or app_context is None:
            logger.warning("Not on Android or context is missing; WakeLock disabled.")
            return

        power_manager = cast(
            PowerManager, app_context.getSystemService(Context.POWER_SERVICE)
        )

        # Determine the lock level
        # PARTIAL_WAKE_LOCK = 1
        # ACQUIRE_CAUSES_WAKEUP = 268435456 (0x10000000)
        # SCREEN_BRIGHT_WAKE_LOCK = 10 (Deprecated in API 17, but still works for forced screen wakes)

        if level == "screen_bright":
            flags = (
                PowerManager.SCREEN_BRIGHT_WAKE_LOCK
                | PowerManager.ACQUIRE_CAUSES_WAKEUP
            )
        else:
            flags = PowerManager.PARTIAL_WAKE_LOCK

        self.wake_lock = power_manager.newWakeLock(flags, self.tag)

    def acquire(self, timeout_ms=None):
        """
        Acquire the wake lock.
        :param timeout_ms: Optional. If provided, the lock releases automatically after X milliseconds.
        """
        if self.wake_lock:
            try:
                if timeout_ms:
                    self.wake_lock.acquire(timeout_ms)
                    logger.debug(f"WakeLock '{self.tag}' acquired for {timeout_ms}ms.")
                else:
                    self.wake_lock.acquire()
                    logger.debug(f"WakeLock '{self.tag}' acquired indefinitely.")
            except Exception as e:
                logger.error(f"Failed to acquire WakeLock '{self.tag}': {e}")

    def release(self):
        """Release the wake lock safely."""
        if self.wake_lock and self.wake_lock.isHeld():
            try:
                self.wake_lock.release()
                logger.debug(f"WakeLock '{self.tag}' released.")
            except Exception as e:
                logger.error(f"Failed to release WakeLock '{self.tag}': {e}")

    def is_held(self):
        """Check if the lock is currently active."""
        if self.wake_lock:
            return self.wake_lock.isHeld()
        return False

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()


class WifiLocker:
    """
    Manages an Android WifiLock so Wi-Fi stays active while streaming in background.
    """

    def __init__(self, tag="NfsBrowser::WifiLock"):
        self.tag = tag
        self.wifi_lock = None

        if platform != "android" or app_context is None or WifiManager is None:
            logger.warning("Not on Android or context is missing; WifiLock disabled.")
            return

        try:
            wifi_manager = cast(
                WifiManager,
                app_context.getApplicationContext().getSystemService(
                    Context.WIFI_SERVICE
                ),
            )
            if wifi_manager is None:
                return

            if Build_VERSION is not None and Build_VERSION.SDK_INT >= 29:
                mode = getattr(
                    WifiManager,
                    "WIFI_MODE_FULL_LOW_LATENCY",
                    WifiManager.WIFI_MODE_FULL_HIGH_PERF,
                )
            else:
                mode = WifiManager.WIFI_MODE_FULL_HIGH_PERF

            self.wifi_lock = wifi_manager.createWifiLock(mode, self.tag)
            self.wifi_lock.setReferenceCounted(False)
        except Exception as e:
            logger.error(f"Failed to initialize WifiLock '{self.tag}': {e}")
            self.wifi_lock = None

    def acquire(self):
        if self.wifi_lock and not self.wifi_lock.isHeld():
            try:
                self.wifi_lock.acquire()
                logger.debug(f"WifiLock '{self.tag}' acquired.")
            except Exception as e:
                logger.error(f"Failed to acquire WifiLock '{self.tag}': {e}")

    def release(self):
        if self.wifi_lock and self.wifi_lock.isHeld():
            try:
                self.wifi_lock.release()
                logger.debug(f"WifiLock '{self.tag}' released.")
            except Exception as e:
                logger.error(f"Failed to release WifiLock '{self.tag}': {e}")

    def is_held(self):
        if self.wifi_lock:
            return bool(self.wifi_lock.isHeld())
        return False

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()
