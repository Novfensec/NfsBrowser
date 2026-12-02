package com.novfensec.nfsbrowser;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.drawable.Icon;
import android.media.MediaMetadata;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.webkit.ValueCallback;
import android.webkit.WebView;
import java.lang.reflect.Field;
import org.json.JSONObject;
import org.json.JSONTokener;

public class MediaSessionBridge {
    private static final String TAG = "MediaSessionBridge";
    private static final String MUSIC_CHANNEL_ID = "background_media";
    private static final int MUSIC_NOTIFICATION_ID = 2;
    private static final long SYNC_INTERVAL_MS = 1500L;

    private static final String ACTION_PREV = "com.novfensec.nfsbrowser.ACTION_MEDIA_PREV";
    private static final String ACTION_PLAY = "com.novfensec.nfsbrowser.ACTION_MEDIA_PLAY";
    private static final String ACTION_PAUSE = "com.novfensec.nfsbrowser.ACTION_MEDIA_PAUSE";
    private static final String ACTION_NEXT = "com.novfensec.nfsbrowser.ACTION_MEDIA_NEXT";
    private static final String ACTION_STOP = "com.novfensec.nfsbrowser.ACTION_MEDIA_STOP";

    private static final String MEDIA_STATE_JS =
            "(function(){"
                    + "var list=Array.from(document.querySelectorAll('video,audio'));"
                    + "var active=list.find(function(m){return !m.paused&&!m.ended;})"
                    + "||list.find(function(m){return (isFinite(m.duration)&&m.duration>0)||m.currentTime>0;})"
                    + "||list[0];"
                    + "var ms=(navigator.mediaSession&&navigator.mediaSession.metadata)?navigator.mediaSession.metadata:null;"
                    + "var title=(ms&&ms.title)?String(ms.title):(document.title||'');"
                    + "var artist=(ms&&ms.artist)?String(ms.artist):'';"
                    + "var pos=(active&&isFinite(active.currentTime))?Math.round(active.currentTime*1000):0;"
                    + "var dur=(active&&isFinite(active.duration)&&active.duration>0)?Math.round(active.duration*1000):-1;"
                    + "var playing=active?(!active.paused&&!active.ended):false;"
                    + "return JSON.stringify({title:title,artist:artist,pos:pos,dur:dur,playing:playing});"
                    + "})();";

    public interface MediaActionListener {
        void onMediaAction(String action, long value);
    }

    public interface JsResultListener {
        void onJsResult(String result);
    }

    private static final Handler mainHandler = new Handler(Looper.getMainLooper());
    private static volatile boolean trackingActive = false;
    private static volatile MediaSession activeSession = null;
    private static volatile Object activeNfsWebview = null;
    private static volatile Context activeContext = null;
    private static volatile MediaActionListener activeListener = null;
    private static volatile String currentTitle = "Playing media";
    private static volatile String currentArtist = "Nfs Browser";
    private static volatile Bitmap currentArtwork = null;
    private static volatile int currentSmallIconId = 0;
    private static volatile long currentPositionMs = 0L;
    private static volatile long currentDurationMs = -1L;
    private static volatile boolean currentPlaying = true;
    private static volatile String lastMetaKey = "";

    private static final Runnable syncRunnable = new Runnable() {
        @Override
        public void run() {
            if (!trackingActive || activeNfsWebview == null || activeSession == null) {
                return;
            }
            pollMediaStateOnce();
            if (trackingActive) {
                mainHandler.postDelayed(this, SYNC_INTERVAL_MS);
            }
        }
    };

    public static void attachCallback(MediaSession session, final MediaActionListener listener) {
        if (session == null) {
            return;
        }
        activeListener = listener;
        MediaSession.Callback callback = new MediaSession.Callback() {
            @Override
            public void onPlay() {
                handleAction("play", -1L);
            }

            @Override
            public void onPause() {
                handleAction("pause", -1L);
            }

            @Override
            public void onSkipToNext() {
                handleAction("next", -1L);
            }

            @Override
            public void onSkipToPrevious() {
                handleAction("prev", -1L);
            }

            @Override
            public void onStop() {
                handleAction("stop", -1L);
            }

            @Override
            public void onSeekTo(long pos) {
                handleAction("seek", pos);
            }
        };
        session.setCallback(callback, mainHandler);
    }

    public static void handleAction(String action, long value) {
        if (action == null) {
            return;
        }
        Log.d(TAG, "handleAction: " + action + " value=" + value);
        if ("toggle".equals(action)) {
            action = currentPlaying ? "pause" : "play";
        }

        if ("play".equals(action)) {
            currentPlaying = true;
            runControlJs("play", -1L);
            applySessionAndNotification(true);
            scheduleQuickSync(350L);
        } else if ("pause".equals(action)) {
            currentPlaying = false;
            runControlJs("pause", -1L);
            applySessionAndNotification(true);
        } else if ("next".equals(action) || "prev".equals(action)) {
            runControlJs(action, -1L);
            scheduleQuickSync(250L);
        } else if ("seek".equals(action) && value >= 0L) {
            currentPositionMs = value;
            runControlJs("seek", value);
            applyPlaybackStateOnly();
            scheduleQuickSync(350L);
        } else if ("stop".equals(action)) {
            currentPlaying = false;
            runControlJs("pause", -1L);
            Context ctx = activeContext;
            MediaSession sess = activeSession;
            stopTracking();
            if (ctx != null) {
                MediaPlaybackService.stopServiceSafe(ctx);
                NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
                if (nm != null) {
                    nm.cancel(MUSIC_NOTIFICATION_ID);
                }
            }
            if (sess != null) {
                try {
                    sess.setActive(false);
                } catch (Exception ignored) {
                }
            }
        }

        MediaActionListener listener = activeListener;
        if (listener != null) {
            try {
                listener.onMediaAction(action, value);
            } catch (Exception e) {
                Log.w(TAG, "Listener error: " + e.getMessage());
            }
        }
    }

    public static void startTracking(
            Context context,
            MediaSession session,
            Object nfsWebview,
            String title,
            String artist,
            Bitmap artwork,
            int smallIconId,
            boolean isPlaying,
            MediaActionListener listener) {
        if (context == null || session == null) {
            return;
        }
        activeContext = context.getApplicationContext();
        activeSession = session;
        activeNfsWebview = nfsWebview;
        currentTitle = (title != null && !title.isEmpty()) ? title : "Playing media";
        currentArtist = (artist != null && !artist.isEmpty()) ? artist : "Nfs Browser";
        currentArtwork = artwork;
        currentSmallIconId = smallIconId;
        currentPositionMs = 0L;
        currentDurationMs = -1L;
        currentPlaying = isPlaying;
        lastMetaKey = "";

        attachCallback(session, listener);
        applySessionAndNotification(true);

        mainHandler.removeCallbacksAndMessages(null);
        if (nfsWebview != null) {
            trackingActive = true;
            mainHandler.postDelayed(syncRunnable, 150L);
        }
    }

    public static void stopTracking() {
        trackingActive = false;
        mainHandler.removeCallbacksAndMessages(null);
        activeNfsWebview = null;
        activeSession = null;
        lastMetaKey = "";
    }

    private static void scheduleQuickSync(long delayMs) {
        if (!trackingActive || activeNfsWebview == null) {
            return;
        }
        mainHandler.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (trackingActive) {
                    pollMediaStateOnce();
                }
            }
        }, delayMs);
    }

    private static void pollMediaStateOnce() {
        evalJsWithResult(activeNfsWebview, MEDIA_STATE_JS, new JsResultListener() {
            @Override
            public void onJsResult(final String result) {
                mainHandler.post(new Runnable() {
                    @Override
                    public void run() {
                        handlePolledJson(result);
                    }
                });
            }
        });
    }

    private static void handlePolledJson(String raw) {
        if (!trackingActive || activeSession == null || raw == null || "null".equals(raw)) {
            return;
        }
        try {
            JSONObject obj;
            if (raw.startsWith("\"")) {
                String unescaped = String.valueOf(new JSONTokener(raw).nextValue());
                obj = new JSONObject(unescaped);
            } else {
                obj = new JSONObject(raw);
            }

            String newTitle = obj.optString("title", "").trim();
            String newArtist = obj.optString("artist", "").trim();
            long posMs = Math.max(0L, obj.optLong("pos", currentPositionMs));
            long durVal = obj.optLong("dur", -1L);
            long durMs = durVal > 0L ? durVal : -1L;
            boolean playing = obj.optBoolean("playing", currentPlaying);

            if (!newTitle.isEmpty()) {
                currentTitle = newTitle;
            }
            if (!newArtist.isEmpty()) {
                currentArtist = newArtist;
            }
            currentPositionMs = posMs;
            currentDurationMs = durMs;

            boolean playingChanged = (playing != currentPlaying);
            currentPlaying = playing;

            String metaKey = currentTitle + "|" + currentArtist + "|" + currentDurationMs + "|" + currentPlaying;
            if (!metaKey.equals(lastMetaKey)) {
                applySessionAndNotification(true);
            } else {
                applyPlaybackStateOnly();
            }

            if (playingChanged && activeListener != null) {
                activeListener.onMediaAction(currentPlaying ? "sync_playing" : "sync_paused", currentPositionMs);
            }
        } catch (Exception e) {
            Log.w(TAG, "Failed to parse media state JSON: " + e.getMessage());
        }
    }

    private static void applyPlaybackStateOnly() {
        MediaSession session = activeSession;
        if (session == null) {
            return;
        }
        long actions = PlaybackState.ACTION_PLAY
                | PlaybackState.ACTION_PAUSE
                | PlaybackState.ACTION_PLAY_PAUSE
                | PlaybackState.ACTION_SKIP_TO_PREVIOUS
                | PlaybackState.ACTION_SKIP_TO_NEXT
                | PlaybackState.ACTION_STOP
                | PlaybackState.ACTION_SEEK_TO;
        int state = currentPlaying ? PlaybackState.STATE_PLAYING : PlaybackState.STATE_PAUSED;
        float speed = currentPlaying ? 1.0f : 0.0f;

        PlaybackState.Builder pb = new PlaybackState.Builder();
        pb.setActions(actions);
        pb.setState(state, Math.max(0L, currentPositionMs), speed);
        session.setPlaybackState(pb.build());
    }

    private static void applySessionAndNotification(boolean updateNotification) {
        MediaSession session = activeSession;
        Context context = activeContext;
        if (session == null || context == null) {
            return;
        }

        MediaMetadata.Builder mb = new MediaMetadata.Builder();
        mb.putString(MediaMetadata.METADATA_KEY_TITLE, currentTitle);
        mb.putString(MediaMetadata.METADATA_KEY_ARTIST, currentArtist);
        mb.putLong(MediaMetadata.METADATA_KEY_DURATION, currentDurationMs > 0L ? currentDurationMs : -1L);
        if (currentArtwork != null) {
            mb.putBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART, currentArtwork);
            mb.putBitmap(MediaMetadata.METADATA_KEY_DISPLAY_ICON, currentArtwork);
        }
        session.setMetadata(mb.build());
        applyPlaybackStateOnly();
        session.setActive(true);

        lastMetaKey = currentTitle + "|" + currentArtist + "|" + currentDurationMs + "|" + currentPlaying;

        if (!updateNotification) {
            return;
        }

        Notification built = buildMediaNotification(context, session);
        if (built == null) {
            return;
        }
        NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (currentPlaying) {
            MediaPlaybackService.startWithNotification(context, MUSIC_NOTIFICATION_ID, built);
        } else {
            MediaPlaybackService.stopServiceSafe(context);
            if (nm != null) {
                nm.notify(MUSIC_NOTIFICATION_ID, built);
            }
        }
    }

    private static Notification buildMediaNotification(Context context, MediaSession session) {
        try {
            ensureChannel(context);
            int smallIcon = currentSmallIconId != 0 ? currentSmallIconId : context.getApplicationInfo().icon;

            Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                    ? new Notification.Builder(context, MUSIC_CHANNEL_ID)
                    : new Notification.Builder(context);

            builder.setSmallIcon(smallIcon);
            builder.setContentTitle(currentTitle);
            builder.setContentText(currentArtist);
            if (currentArtwork != null) {
                builder.setLargeIcon(currentArtwork);
            }
            builder.setOngoing(currentPlaying);
            builder.setAutoCancel(false);
            builder.setOnlyAlertOnce(true);
            builder.setCategory(Notification.CATEGORY_TRANSPORT);
            builder.setVisibility(Notification.VISIBILITY_PUBLIC);
            builder.setContentIntent(createLaunchIntent(context));
            builder.setDeleteIntent(createBroadcastIntent(context, ACTION_STOP, 104));

            Notification.Action prevAction = new Notification.Action.Builder(
                    Icon.createWithResource("android", android.R.drawable.ic_media_previous),
                    "Previous",
                    createBroadcastIntent(context, ACTION_PREV, 101)).build();
            int toggleRes = currentPlaying ? android.R.drawable.ic_media_pause : android.R.drawable.ic_media_play;
            String toggleLabel = currentPlaying ? "Pause" : "Play";
            String toggleAct = currentPlaying ? ACTION_PAUSE : ACTION_PLAY;
            Notification.Action toggleAction = new Notification.Action.Builder(
                    Icon.createWithResource("android", toggleRes),
                    toggleLabel,
                    createBroadcastIntent(context, toggleAct, 102)).build();
            Notification.Action nextAction = new Notification.Action.Builder(
                    Icon.createWithResource("android", android.R.drawable.ic_media_next),
                    "Next",
                    createBroadcastIntent(context, ACTION_NEXT, 103)).build();

            builder.addAction(prevAction);
            builder.addAction(toggleAction);
            builder.addAction(nextAction);

            Notification.MediaStyle style = new Notification.MediaStyle();
            style.setMediaSession(session.getSessionToken());
            style.setShowActionsInCompactView(0, 1, 2);
            builder.setStyle(style);

            return builder.build();
        } catch (Exception e) {
            Log.e(TAG, "Failed to build media notification: " + e.getMessage());
            return null;
        }
    }

    private static void ensureChannel(Context context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }
        NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null && nm.getNotificationChannel(MUSIC_CHANNEL_ID) == null) {
            NotificationChannel ch = new NotificationChannel(
                    MUSIC_CHANNEL_ID, "Media Playback", NotificationManager.IMPORTANCE_LOW);
            ch.setDescription("Media playback controls for active websites");
            ch.enableVibration(false);
            ch.setSound(null, null);
            ch.setShowBadge(false);
            nm.createNotificationChannel(ch);
        }
    }

    private static int pendingFlags() {
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            flags |= PendingIntent.FLAG_IMMUTABLE;
        }
        return flags;
    }

    private static PendingIntent createLaunchIntent(Context context) {
        Intent intent = null;
        try {
            Class<?> actCls = Class.forName(context.getPackageName() + ".MainActivity");
            intent = new Intent(context, actCls);
        } catch (Exception e) {
            intent = context.getPackageManager().getLaunchIntentForPackage(context.getPackageName());
        }
        if (intent == null) {
            intent = new Intent();
        }
        intent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        return PendingIntent.getActivity(context, 0, intent, pendingFlags());
    }

    private static PendingIntent createBroadcastIntent(Context context, String action, int requestCode) {
        Intent intent = new Intent(action);
        intent.setPackage(context.getPackageName());
        return PendingIntent.getBroadcast(context, requestCode, intent, pendingFlags());
    }

    private static void runControlJs(String command, long value) {
        Object target = activeNfsWebview;
        if (target == null) {
            return;
        }
        final String js;
        if ("play".equals(command)) {
            js = "(function(){document.querySelectorAll('video,audio').forEach(function(m){try{m.play();}catch(e){}});})();";
        } else if ("pause".equals(command)) {
            js = "(function(){document.querySelectorAll('video,audio').forEach(function(m){try{m.pause();}catch(e){}});})();";
        } else if ("seek".equals(command) && value >= 0L) {
            double sec = value / 1000.0;
            js = "(function(){var list=Array.from(document.querySelectorAll('video,audio'));"
                    + "var active=list.find(function(m){return !m.paused&&!m.ended;})||list[0];"
                    + "if(active){active.currentTime=" + sec + ";}})();";
        } else if ("next".equals(command)) {
            js = "(function(){"
                    + "var sel='#movie_player .ytp-next-button,.html5-video-player .ytp-next-button,"
                    + "button[aria-label=\"Next video\"],button[aria-label=\"Next track\"],"
                    + "button[aria-label=\"Next song\"],[data-testid=\"control-button-skip-forward\"]';"
                    + "var list=Array.from(document.querySelectorAll(sel));"
                    + "var b=list.find(function(el){"
                    + "var s=window.getComputedStyle(el);"
                    + "if(s.display==='none'||s.visibility==='hidden'||el.disabled||el.getAttribute('aria-disabled')==='true')return false;"
                    + "if(el.tagName==='A'&&!el.getAttribute('href'))return false;"
                    + "return true;"
                    + "});"
                    + "if(b){b.click();return;}"
                    + "var mList=Array.from(document.querySelectorAll('video,audio'));"
                    + "var active=mList.find(function(m){return !m.paused&&!m.ended;})||mList[0];"
                    + "if(active){"
                    + "if(isFinite(active.duration)){active.currentTime=Math.min(active.duration,active.currentTime+10);}"
                    + "else{active.currentTime+=10;}"
                    + "}"
                    + "})();";
        } else if ("prev".equals(command)) {
            js = "(function(){"
                    + "var sel='#movie_player .ytp-prev-button,.html5-video-player .ytp-prev-button,"
                    + "button[aria-label=\"Previous video\"],button[aria-label=\"Previous track\"],"
                    + "button[aria-label=\"Previous song\"],[data-testid=\"control-button-skip-back\"]';"
                    + "var list=Array.from(document.querySelectorAll(sel));"
                    + "var b=list.find(function(el){"
                    + "var s=window.getComputedStyle(el);"
                    + "if(s.display==='none'||s.visibility==='hidden'||el.disabled||el.getAttribute('aria-disabled')==='true')return false;"
                    + "if(el.tagName==='A'&&!el.getAttribute('href'))return false;"
                    + "return true;"
                    + "});"
                    + "if(b){b.click();return;}"
                    + "var mList=Array.from(document.querySelectorAll('video,audio'));"
                    + "var active=mList.find(function(m){return !m.paused&&!m.ended;})||mList[0];"
                    + "if(active){active.currentTime=Math.max(0,active.currentTime-10);}"
                    + "})();";
        } else {
            return;
        }

        final WebView webView = extractWebView(target);
        if (webView != null) {
            webView.post(new Runnable() {
                @Override
                public void run() {
                    webView.evaluateJavascript(js, null);
                }
            });
        }
    }

    public static void evalJsWithResult(Object target, final String script, final JsResultListener listener) {
        if (target == null || script == null || listener == null) {
            return;
        }
        final WebView webView = extractWebView(target);
        if (webView == null) {
            listener.onJsResult(null);
            return;
        }
        webView.post(new Runnable() {
            @Override
            public void run() {
                try {
                    webView.evaluateJavascript(script, new ValueCallback<String>() {
                        @Override
                        public void onReceiveValue(String value) {
                            listener.onJsResult(value);
                        }
                    });
                } catch (Exception e) {
                    Log.w(TAG, "evaluateJavascript failed: " + e.getMessage());
                    listener.onJsResult(null);
                }
            }
        });
    }

    private static WebView extractWebView(Object target) {
        if (target instanceof WebView) {
            return (WebView) target;
        }
        Class<?> cls = target.getClass();
        while (cls != null) {
            try {
                Field field = cls.getDeclaredField("webView");
                field.setAccessible(true);
                Object value = field.get(target);
                if (value instanceof WebView) {
                    return (WebView) value;
                }
                return null;
            } catch (NoSuchFieldException e) {
                cls = cls.getSuperclass();
            } catch (Exception e) {
                Log.w(TAG, "Unable to resolve WebView field: " + e.getMessage());
                return null;
            }
        }
        return null;
    }
}
