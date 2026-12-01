package com.novfensec.nfsbrowser;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.util.Log;

public class MediaPlaybackService extends Service {
    private static final String TAG = "MediaPlaybackService";
    private static final String FALLBACK_CHANNEL_ID = "background_media";
    private static final int DEFAULT_NOTIFICATION_ID = 2;

    private static volatile Notification activeNotification = null;
    private static volatile int activeNotificationId = DEFAULT_NOTIFICATION_ID;
    private static volatile boolean running = false;

    public static boolean isRunning() {
        return running;
    }

    public static void startWithNotification(Context context, int notificationId, Notification notification) {
        if (context == null || notification == null) {
            return;
        }
        activeNotificationId = notificationId;
        activeNotification = notification;

        Context appContext = context.getApplicationContext();
        Intent intent = new Intent(appContext, MediaPlaybackService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            appContext.startForegroundService(intent);
        } else {
            appContext.startService(intent);
        }
    }

    public static void detachForeground(Context context) {
        activeNotification = null;
        if (context == null) {
            return;
        }
        Context appContext = context.getApplicationContext();
        appContext.stopService(new Intent(appContext, MediaPlaybackService.class));
    }

    public static void stopServiceSafe(Context context) {
        activeNotification = null;
        if (context == null) {
            return;
        }
        Context appContext = context.getApplicationContext();
        appContext.stopService(new Intent(appContext, MediaPlaybackService.class));
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        Notification notification = activeNotification;
        int notifId = activeNotificationId;

        if (notification == null) {
            // Android 12+ requires startForeground() shortly after startForegroundService()
            // even if a stop arrived before onStartCommand executed.
            notification = buildFallbackNotification();
            promoteToForeground(notifId, notification);
            stopForegroundCompat(true);
            stopSelf();
            running = false;
            return START_NOT_STICKY;
        }

        promoteToForeground(notifId, notification);
        running = true;
        return START_NOT_STICKY;
    }

    private void promoteToForeground(int notificationId, Notification notification) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(notificationId, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
            } else {
                startForeground(notificationId, notification);
            }
        } catch (Exception e) {
            Log.e(TAG, "startForeground failed: " + e.getMessage());
        }
    }

    private void stopForegroundCompat(boolean removeNotification) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                stopForeground(removeNotification ? STOP_FOREGROUND_REMOVE : STOP_FOREGROUND_DETACH);
            } else {
                stopForeground(removeNotification);
            }
        } catch (Exception e) {
            Log.e(TAG, "stopForeground failed: " + e.getMessage());
        }
    }

    private Notification buildFallbackNotification() {
        Notification.Builder builder;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null && nm.getNotificationChannel(FALLBACK_CHANNEL_ID) == null) {
                NotificationChannel channel = new NotificationChannel(
                        FALLBACK_CHANNEL_ID, "Media Playback", NotificationManager.IMPORTANCE_LOW);
                nm.createNotificationChannel(channel);
            }
            builder = new Notification.Builder(this, FALLBACK_CHANNEL_ID);
        } else {
            builder = new Notification.Builder(this);
        }
        builder.setSmallIcon(getApplicationInfo().icon);
        builder.setContentTitle("Nfs Browser");
        builder.setContentText("Media playback");
        return builder.build();
    }

    @Override
    public void onTaskRemoved(Intent rootIntent) {
        stopForegroundCompat(true);
        stopSelf();
        super.onTaskRemoved(rootIntent);
    }

    @Override
    public void onDestroy() {
        running = false;
        activeNotification = null;
        super.onDestroy();
    }
}
