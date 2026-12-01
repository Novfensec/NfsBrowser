package com.novfensec.nfsbrowser;

import android.media.session.MediaSession;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.webkit.ValueCallback;
import android.webkit.WebView;
import java.lang.reflect.Field;

public class MediaSessionBridge {
    private static final String TAG = "MediaSessionBridge";

    public interface MediaActionListener {
        void onMediaAction(String action, long value);
    }

    public interface JsResultListener {
        void onJsResult(String result);
    }

    public static void attachCallback(MediaSession session, final MediaActionListener listener) {
        if (session == null || listener == null) {
            return;
        }
        MediaSession.Callback callback = new MediaSession.Callback() {
            @Override
            public void onPlay() {
                listener.onMediaAction("play", -1L);
            }

            @Override
            public void onPause() {
                listener.onMediaAction("pause", -1L);
            }

            @Override
            public void onSkipToNext() {
                listener.onMediaAction("next", -1L);
            }

            @Override
            public void onSkipToPrevious() {
                listener.onMediaAction("prev", -1L);
            }

            @Override
            public void onStop() {
                listener.onMediaAction("stop", -1L);
            }

            @Override
            public void onSeekTo(long pos) {
                listener.onMediaAction("seek", pos);
            }
        };
        session.setCallback(callback, new Handler(Looper.getMainLooper()));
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
        try {
            Field field = target.getClass().getDeclaredField("webView");
            field.setAccessible(true);
            Object value = field.get(target);
            if (value instanceof WebView) {
                return (WebView) value;
            }
        } catch (Exception e) {
            Log.w(TAG, "Unable to resolve WebView field: " + e.getMessage());
        }
        return null;
    }
}
