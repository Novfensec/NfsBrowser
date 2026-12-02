import os
import sys
import traceback
from typing import Callable

from kivy.logger import Logger

DEFAULT_CHANNEL_ID = "ch1"
MUSIC_CHANNEL_ID = "background_media"
DEFAULT_NOTIFICATION_ID = 1
MUSIC_NOTIFICATION_ID = 2

ACTION_MEDIA_PREV = "com.novfensec.nfsbrowser.ACTION_MEDIA_PREV"
ACTION_MEDIA_PLAY = "com.novfensec.nfsbrowser.ACTION_MEDIA_PLAY"
ACTION_MEDIA_PAUSE = "com.novfensec.nfsbrowser.ACTION_MEDIA_PAUSE"
ACTION_MEDIA_NEXT = "com.novfensec.nfsbrowser.ACTION_MEDIA_NEXT"
ACTION_MEDIA_STOP = "com.novfensec.nfsbrowser.ACTION_MEDIA_STOP"
ACTION_MEDIA_BUTTON = "com.novfensec.nfsbrowser.ACTION_MEDIA_BUTTON"

_media_session = None
_media_session_callback = None
_media_receiver = None
_media_receiver_callback = None
_media_action_handler: Callable[[str, int], None] | None = None
_pending_js_callbacks = set()

if sys.platform == "android":
    from jnius import PythonJavaClass, autoclass, cast, java_method

    AndroidRDrawable = autoclass("android.R$drawable")
    BitmapFactory = autoclass("android.graphics.BitmapFactory")
    Build_VERSION = autoclass("android.os.Build$VERSION")
    Context = autoclass("android.content.Context")
    GenericBroadcastReceiver = autoclass("org.kivy.android.GenericBroadcastReceiver")
    Icon = autoclass("android.graphics.drawable.Icon")
    Intent = autoclass("android.content.Intent")
    IntentFilter = autoclass("android.content.IntentFilter")
    JavaClass = autoclass("java.lang.Class")
    JavaString = autoclass("java.lang.String")
    KeyEvent = autoclass("android.view.KeyEvent")
    MediaMetadata = autoclass("android.media.MediaMetadata")
    MediaMetadataBuilder = autoclass("android.media.MediaMetadata$Builder")
    MediaSession = autoclass("android.media.session.MediaSession")
    Notification = autoclass("android.app.Notification")
    NotificationActionBuilder = autoclass("android.app.Notification$Action$Builder")
    NotificationBigPictureStyle = autoclass("android.app.Notification$BigPictureStyle")
    NotificationBuilder = autoclass("android.app.Notification$Builder")
    NotificationChannel = autoclass("android.app.NotificationChannel")
    NotificationManager = autoclass("android.app.NotificationManager")
    NotificationMediaStyle = autoclass("android.app.Notification$MediaStyle")
    PendingIntent = autoclass("android.app.PendingIntent")
    PlaybackState = autoclass("android.media.session.PlaybackState")
    PlaybackStateBuilder = autoclass("android.media.session.PlaybackState$Builder")
    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    PythonService = autoclass("org.kivy.android.PythonService")
    try:
        MediaPlaybackService = autoclass("com.novfensec.nfsbrowser.MediaPlaybackService")
    except Exception:
        MediaPlaybackService = None
    try:
        MediaSessionBridge = autoclass("com.novfensec.nfsbrowser.MediaSessionBridge")
    except Exception:
        MediaSessionBridge = None

    service = PythonService.mService
    if service is None:
        service = PythonActivity.mActivity

    class _MediaSessionCallback(PythonJavaClass):
        __javainterfaces__ = ["com/novfensec/nfsbrowser/MediaSessionBridge$MediaActionListener"]
        __javacontext__ = "app"

        def __init__(self, handler):
            super().__init__()
            self.handler = handler

        @java_method("(Ljava/lang/String;J)V")
        def onMediaAction(self, action, value):
            act = str(action) if action else ""
            val = int(value)
            if act and self.handler is not None:
                self.handler(act, val)

    class _JsResultCallback(PythonJavaClass):
        __javainterfaces__ = ["com/novfensec/nfsbrowser/MediaSessionBridge$JsResultListener"]
        __javacontext__ = "app"

        def __init__(self, callback):
            super().__init__()
            self.callback = callback

        @java_method("(Ljava/lang/String;)V")
        def onJsResult(self, result):
            _pending_js_callbacks.discard(self)
            if self.callback is not None:
                self.callback(result)

    class _MediaReceiverCallback(PythonJavaClass):
        __javainterfaces__ = ["org/kivy/android/GenericBroadcastReceiverCallback"]
        __javacontext__ = "app"

        def __init__(self, handler):
            super().__init__()
            self.handler = handler

        @java_method("(Landroid/content/Context;Landroid/content/Intent;)V")
        def onReceive(self, context, intent):
            if intent is None:
                return
            action = intent.getAction()
            if action == ACTION_MEDIA_BUTTON:
                key_event = intent.getParcelableExtra(Intent.EXTRA_KEY_EVENT)
                if key_event is None or key_event.getAction() != KeyEvent.ACTION_DOWN:
                    return
                code = key_event.getKeyCode()
                if code == KeyEvent.KEYCODE_MEDIA_PLAY:
                    mapped = "play"
                elif code == KeyEvent.KEYCODE_MEDIA_PAUSE:
                    mapped = "pause"
                elif code == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE:
                    mapped = "toggle"
                elif code == KeyEvent.KEYCODE_MEDIA_NEXT:
                    mapped = "next"
                elif code == KeyEvent.KEYCODE_MEDIA_PREVIOUS:
                    mapped = "prev"
                elif code == KeyEvent.KEYCODE_MEDIA_STOP:
                    mapped = "stop"
                else:
                    return
                if MediaSessionBridge is not None:
                    MediaSessionBridge.handleAction(mapped, -1)
                elif self.handler is not None:
                    self.handler(mapped, -1)
                return

            action_map = {
                ACTION_MEDIA_PREV: "prev",
                ACTION_MEDIA_PLAY: "play",
                ACTION_MEDIA_PAUSE: "pause",
                ACTION_MEDIA_NEXT: "next",
                ACTION_MEDIA_STOP: "stop",
            }
            mapped = action_map.get(action)
            if mapped:
                if MediaSessionBridge is not None:
                    MediaSessionBridge.handleAction(mapped, -1)
                elif self.handler is not None:
                    self.handler(mapped, -1)

else:
    service = None


def _get_notification_manager():
    if sys.platform != "android" or service is None:
        return None
    return cast(
        NotificationManager, service.getSystemService(Context.NOTIFICATION_SERVICE)
    )


def _get_small_icon_id() -> int:
    icon_id = service.getResources().getIdentifier(
        "ic_launcher", "mipmap", service.getPackageName()
    )
    if icon_id == 0:
        icon_id = service.getApplicationInfo().icon
    return icon_id


def _to_char_sequence(text: str):
    return cast("java.lang.CharSequence", JavaString(text or ""))


def _pending_intent_flags() -> int:
    flags = PendingIntent.FLAG_UPDATE_CURRENT
    if Build_VERSION.SDK_INT >= 23:
        flags |= PendingIntent.FLAG_IMMUTABLE
    return flags


def _create_launch_pending_intent():
    activity_name = os.environ.get(
        "APP_ACTIVITY", f"{service.getPackageName()}.MainActivity"
    )
    activity_cls = JavaClass.forName(activity_name)
    intent = Intent(service, activity_cls)
    intent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP)
    return PendingIntent.getActivity(service, 0, intent, _pending_intent_flags())


def _create_broadcast_pending_intent(action: str, request_code: int):
    intent = Intent(action)
    intent.setPackage(service.getPackageName())
    return PendingIntent.getBroadcast(
        service, request_code, intent, _pending_intent_flags()
    )


def _dispatch_media_action(action: str, value: int = -1) -> None:
    if _media_action_handler is not None:
        _media_action_handler(action, value)


def set_media_action_handler(handler: Callable[[str, int], None] | None) -> None:
    """Register a Python callback receiving (action, value) for media controls and seek."""
    global _media_action_handler
    _media_action_handler = handler


def eval_webview_js_with_result(
    native_webview, script: str, callback: Callable[[str | None], None]
) -> None:
    """Evaluate JavaScript in NfsWebview and invoke callback(result) on Kivy's main thread."""
    if sys.platform != "android" or MediaSessionBridge is None or native_webview is None:
        return
    js_cb = _JsResultCallback(callback)
    _pending_js_callbacks.add(js_cb)
    try:
        MediaSessionBridge.evalJsWithResult(native_webview, script, js_cb)
    except Exception as e:
        _pending_js_callbacks.discard(js_cb)
        Logger.warning(f"Notification: evalJsWithResult failed: {e}")


def _ensure_media_receiver() -> None:
    global _media_receiver, _media_receiver_callback
    if sys.platform != "android" or service is None or _media_receiver is not None:
        return

    _media_receiver_callback = _MediaReceiverCallback(_dispatch_media_action)
    _media_receiver = GenericBroadcastReceiver(_media_receiver_callback)

    intent_filter = IntentFilter()
    for action in (
        ACTION_MEDIA_PREV,
        ACTION_MEDIA_PLAY,
        ACTION_MEDIA_PAUSE,
        ACTION_MEDIA_NEXT,
        ACTION_MEDIA_STOP,
        ACTION_MEDIA_BUTTON,
    ):
        intent_filter.addAction(action)

    if Build_VERSION.SDK_INT >= 33:
        service.registerReceiver(
            _media_receiver, intent_filter, Context.RECEIVER_NOT_EXPORTED
        )
    else:
        service.registerReceiver(_media_receiver, intent_filter)


def unregister_media_receiver() -> None:
    global _media_receiver, _media_receiver_callback
    if sys.platform != "android" or service is None or _media_receiver is None:
        return
    try:
        service.unregisterReceiver(_media_receiver)
    except Exception as e:
        Logger.warning(f"Notification: Failed to unregister media receiver: {e}")
    _media_receiver = None
    _media_receiver_callback = None


def _ensure_media_session():
    global _media_session, _media_session_callback
    if sys.platform != "android" or service is None:
        return None
    if _media_session is None:
        _media_session = MediaSession(service, "NfsBrowserMediaSession")
        _media_session.setFlags(
            MediaSession.FLAG_HANDLES_MEDIA_BUTTONS
            | MediaSession.FLAG_HANDLES_TRANSPORT_CONTROLS
        )
        _media_session.setMediaButtonReceiver(
            _create_broadcast_pending_intent(ACTION_MEDIA_BUTTON, 100)
        )
        if MediaSessionBridge is not None:
            _media_session_callback = _MediaSessionCallback(_dispatch_media_action)
            MediaSessionBridge.attachCallback(_media_session, _media_session_callback)
    return _media_session


def _release_media_session() -> None:
    global _media_session, _media_session_callback
    if sys.platform != "android" or _media_session is None:
        return
    try:
        _media_session.setCallback(None)
        _media_session.setActive(False)
        _media_session.release()
    except Exception as e:
        Logger.warning(f"Notification: Failed to release MediaSession: {e}")
    _media_session = None
    _media_session_callback = None


def create_notification_channel() -> None:
    if sys.platform != "android" or service is None:
        return
    if Build_VERSION.SDK_INT < 26:
        return

    manager = _get_notification_manager()
    if manager is None:
        return

    default_channel = NotificationChannel(
        DEFAULT_CHANNEL_ID, "Messages", NotificationManager.IMPORTANCE_HIGH
    )
    default_channel.setDescription("Notifications for browser updates")
    default_channel.enableVibration(True)
    default_channel.setShowBadge(True)
    manager.createNotificationChannel(default_channel)

    music_channel = NotificationChannel(
        MUSIC_CHANNEL_ID, "Media Playback", NotificationManager.IMPORTANCE_LOW
    )
    music_channel.setDescription("Media playback controls for active websites")
    music_channel.enableVibration(False)
    music_channel.setSound(None, None)
    music_channel.setShowBadge(False)
    manager.createNotificationChannel(music_channel)


def _build_notification(
    title: str,
    body: str,
    channel_id: str,
    ongoing: bool = False,
    img_path: str | None = None,
):
    if Build_VERSION.SDK_INT >= 26:
        builder = NotificationBuilder(service, channel_id)
    else:
        builder = NotificationBuilder(service)

    builder.setSmallIcon(_get_small_icon_id())
    builder.setContentTitle(title)
    builder.setContentText(body)
    builder.setOngoing(bool(ongoing))
    builder.setAutoCancel(not ongoing)
    builder.setOnlyAlertOnce(True)
    builder.setContentIntent(_create_launch_pending_intent())

    if img_path not in [None, "", "None"]:
        bitmap = BitmapFactory.decodeFile(img_path)
        if bitmap is not None:
            style = NotificationBigPictureStyle().bigPicture(bitmap)
            builder.setStyle(style)

    return builder.build()


def send_notification(title: str, body: str, img_path: str | None = None) -> None:
    if sys.platform != "android" or service is None:
        return
    try:
        create_notification_channel()
        notification = _build_notification(
            title, body, DEFAULT_CHANNEL_ID, ongoing=False, img_path=img_path
        )
        manager = _get_notification_manager()
        if manager is not None:
            manager.notify(DEFAULT_NOTIFICATION_ID, notification)
    except Exception as e:
        Logger.warning(f"Notification: Failed to send notification: {e}")


def _media_playback_actions() -> int:
    return (
        PlaybackState.ACTION_PLAY
        | PlaybackState.ACTION_PAUSE
        | PlaybackState.ACTION_PLAY_PAUSE
        | PlaybackState.ACTION_SKIP_TO_PREVIOUS
        | PlaybackState.ACTION_SKIP_TO_NEXT
        | PlaybackState.ACTION_STOP
        | PlaybackState.ACTION_SEEK_TO
    )


def _apply_playback_state(session, position_ms: int, is_playing: bool) -> None:
    state_code = (
        PlaybackState.STATE_PLAYING if is_playing else PlaybackState.STATE_PAUSED
    )
    speed = 1.0 if is_playing else 0.0
    pos = max(0, int(position_ms or 0))
    state_builder = PlaybackStateBuilder()
    state_builder.setActions(_media_playback_actions())
    state_builder.setState(state_code, pos, speed)
    session.setPlaybackState(state_builder.build())


def update_media_playback_state(
    position_ms: int = 0,
    duration_ms: int = -1,
    is_playing: bool = True,
    title: str | None = None,
    artist: str | None = None,
    icon_path: str | None = None,
) -> None:
    """Update live playback position/duration/metadata on the active MediaSession."""
    if sys.platform != "android" or service is None or _media_session is None:
        return
    try:
        if title is not None or artist is not None or duration_ms > 0:
            meta_builder = MediaMetadataBuilder()
            if title is not None:
                meta_builder.putString(
                    MediaMetadata.METADATA_KEY_TITLE, title or "Playing media"
                )
            if artist is not None:
                meta_builder.putString(
                    MediaMetadata.METADATA_KEY_ARTIST, artist or "Nfs Browser"
                )
            meta_builder.putLong(
                MediaMetadata.METADATA_KEY_DURATION,
                int(duration_ms) if duration_ms and duration_ms > 0 else -1,
            )
            artwork = _load_artwork(icon_path)
            if artwork is not None:
                meta_builder.putBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART, artwork)
                meta_builder.putBitmap(MediaMetadata.METADATA_KEY_DISPLAY_ICON, artwork)
            _media_session.setMetadata(meta_builder.build())

        _apply_playback_state(_media_session, position_ms, is_playing)
    except Exception as e:
        Logger.warning(f"Notification: Failed to update playback state: {e}")


def _load_artwork(icon_path: str | None):
    artwork = None
    if icon_path not in [None, "", "None"]:
        artwork = BitmapFactory.decodeFile(icon_path)
    if artwork is None:
        app_icon_id = _get_small_icon_id()
        if app_icon_id != 0:
            artwork = BitmapFactory.decodeResource(
                service.getResources(), app_icon_id
            )
    return artwork


def show_music_notification(
    title: str = "Playing media",
    artist: str = "Nfs Browser",
    icon_path: str | None = None,
    is_playing: bool = True,
    position_ms: int = 0,
    duration_ms: int = -1,
    native_webview=None,
) -> None:
    """Display or update a Chrome-style MediaStyle notification backed by MediaSession."""
    if sys.platform != "android" or service is None:
        return
    try:
        create_notification_channel()
        _ensure_media_receiver()
        session = _ensure_media_session()
        if session is None:
            return

        artwork = _load_artwork(icon_path)

        if MediaSessionBridge is not None:
            global _media_session_callback
            _media_session_callback = _MediaSessionCallback(_dispatch_media_action)
            MediaSessionBridge.startTracking(
                service,
                session,
                native_webview,
                title or "Playing media",
                artist or "Nfs Browser",
                artwork,
                _get_small_icon_id(),
                bool(is_playing),
                _media_session_callback,
            )
            return

        meta_builder = MediaMetadataBuilder()
        meta_builder.putString(MediaMetadata.METADATA_KEY_TITLE, title or "Playing media")
        meta_builder.putString(MediaMetadata.METADATA_KEY_ARTIST, artist or "Nfs Browser")
        meta_builder.putLong(
            MediaMetadata.METADATA_KEY_DURATION,
            int(duration_ms) if duration_ms and duration_ms > 0 else -1,
        )
        if artwork is not None:
            meta_builder.putBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART, artwork)
            meta_builder.putBitmap(MediaMetadata.METADATA_KEY_DISPLAY_ICON, artwork)
        session.setMetadata(meta_builder.build())

        _apply_playback_state(session, position_ms, is_playing)
        session.setActive(True)

        builder = (
            NotificationBuilder(service, MUSIC_CHANNEL_ID)
            if Build_VERSION.SDK_INT >= 26
            else NotificationBuilder(service)
        )
        builder.setSmallIcon(_get_small_icon_id())
        builder.setContentTitle(title or "Playing media")
        builder.setContentText(artist or "Nfs Browser")
        if artwork is not None:
            builder.setLargeIcon(artwork)
        builder.setOngoing(bool(is_playing))
        builder.setAutoCancel(False)
        builder.setOnlyAlertOnce(True)
        builder.setCategory(Notification.CATEGORY_TRANSPORT)
        builder.setVisibility(Notification.VISIBILITY_PUBLIC)
        builder.setContentIntent(_create_launch_pending_intent())
        builder.setDeleteIntent(_create_broadcast_pending_intent(ACTION_MEDIA_STOP, 104))

        prev_action = NotificationActionBuilder(
            Icon.createWithResource("android", AndroidRDrawable.ic_media_previous),
            _to_char_sequence("Previous"),
            _create_broadcast_pending_intent(ACTION_MEDIA_PREV, 101),
        ).build()
        toggle_icon = (
            AndroidRDrawable.ic_media_pause
            if is_playing
            else AndroidRDrawable.ic_media_play
        )
        toggle_label = "Pause" if is_playing else "Play"
        toggle_action_name = ACTION_MEDIA_PAUSE if is_playing else ACTION_MEDIA_PLAY
        toggle_action = NotificationActionBuilder(
            Icon.createWithResource("android", toggle_icon),
            _to_char_sequence(toggle_label),
            _create_broadcast_pending_intent(toggle_action_name, 102),
        ).build()
        next_action = NotificationActionBuilder(
            Icon.createWithResource("android", AndroidRDrawable.ic_media_next),
            _to_char_sequence("Next"),
            _create_broadcast_pending_intent(ACTION_MEDIA_NEXT, 103),
        ).build()

        builder.addAction(prev_action)
        builder.addAction(toggle_action)
        builder.addAction(next_action)

        media_style = NotificationMediaStyle()
        media_style.setMediaSession(session.getSessionToken())
        media_style.setShowActionsInCompactView(0, 1, 2)
        builder.setStyle(media_style)

        built_notification = builder.build()
        manager = _get_notification_manager()

        if is_playing and MediaPlaybackService is not None:
            MediaPlaybackService.startWithNotification(
                service, MUSIC_NOTIFICATION_ID, built_notification
            )
        else:
            if MediaPlaybackService is not None:
                MediaPlaybackService.stopServiceSafe(service)
            if manager is not None:
                manager.notify(MUSIC_NOTIFICATION_ID, built_notification)
    except Exception as e:
        Logger.warning(
            f"Notification: Failed to show media notification: {e}\n{traceback.format_exc()}"
        )


def cancel_music_notification() -> None:
    if sys.platform != "android" or service is None:
        return
    try:
        if MediaSessionBridge is not None:
            MediaSessionBridge.stopTracking()
        if MediaPlaybackService is not None:
            MediaPlaybackService.stopServiceSafe(service)
        manager = _get_notification_manager()
        if manager is not None:
            manager.cancel(MUSIC_NOTIFICATION_ID)
    except Exception as e:
        Logger.warning(f"Notification: Failed to cancel media notification: {e}")
    _release_media_session()
