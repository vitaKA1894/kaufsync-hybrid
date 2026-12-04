package com.kaufsync.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.app.NotificationCompat;
import androidx.core.app.ServiceCompat;
import androidx.core.content.ContextCompat;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;
import org.json.JSONArray;
import org.json.JSONObject;

public class KaufSyncNotificationService extends Service {
    public static final String STATUS_CHANNEL_ID = "kaufsync_status_channel";
    public static final String ALERTS_CHANNEL_ID = "kaufsync_alerts_channel";
    public static final int STATUS_NOTIFICATION_ID = 1001;
    public static final String EXTRA_NOTIFICATION_URL = "extra_notification_url";

    private static volatile boolean running = false;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private OkHttpClient httpClient;
    private WebSocket activeWebSocket;
    private ConnectivityManager connectivityManager;
    private ConnectivityManager.NetworkCallback networkCallback;

    private volatile boolean isDestroyed = false;
    private volatile boolean isConnecting = false;
    private int retryAttempt = 0;

    private final Runnable reconnectRunnable = new Runnable() {
        @Override
        public void run() {
            if (!isDestroyed) {
                connectWebSocket();
            }
        }
    };

    public static boolean isRunning() {
        return running;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        running = true;
        httpClient = new OkHttpClient.Builder()
            .pingInterval(25, TimeUnit.SECONDS)
            .connectTimeout(12, TimeUnit.SECONDS)
            .readTimeout(0, TimeUnit.MILLISECONDS)
            .build();
        createNotificationChannels();
        registerNetworkMonitor();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (!NotificationPrefs.hasValidSession(this) || !NotificationPrefs.hasNotificationPermission(this)) {
            stopGracefully();
            return START_NOT_STICKY;
        }

        Notification statusNotif = buildStatusNotification();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ServiceCompat.startForeground(
                this,
                STATUS_NOTIFICATION_ID,
                statusNotif,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
            );
        } else {
            startForeground(STATUS_NOTIFICATION_ID, statusNotif);
        }

        connectWebSocket();
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        isDestroyed = true;
        running = false;
        mainHandler.removeCallbacks(reconnectRunnable);
        unregisterNetworkMonitor();
        closeWebSocket();
        executor.shutdownNow();
        super.onDestroy();
    }

    @Nullable
    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private void stopGracefully() {
        mainHandler.removeCallbacks(reconnectRunnable);
        closeWebSocket();
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE);
        stopSelf();
    }

    private void createNotificationChannels() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return;
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm == null) return;

        NotificationChannel statusChannel = new NotificationChannel(
            STATUS_CHANNEL_ID,
            "Hintergrund-Verbindung",
            NotificationManager.IMPORTANCE_MIN
        );
        statusChannel.setDescription("Dauerhafte Verbindung für Echtzeit-Mitteilungen");
        statusChannel.setSound(null, null);
        statusChannel.enableVibration(false);
        statusChannel.setShowBadge(false);
        statusChannel.setLockscreenVisibility(Notification.VISIBILITY_SECRET);
        nm.createNotificationChannel(statusChannel);

        NotificationChannel alertsChannel = new NotificationChannel(
            ALERTS_CHANNEL_ID,
            "KaufSync Mitteilungen",
            NotificationManager.IMPORTANCE_HIGH
        );
        alertsChannel.setDescription("Einkaufs-Erinnerungen, neue Artikel und Beitrittsanfragen");
        alertsChannel.enableVibration(true);
        alertsChannel.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        nm.createNotificationChannel(alertsChannel);
    }

    private Notification buildStatusNotification() {
        Intent launchIntent = new Intent(this, MainActivity.class);
        launchIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent pi = PendingIntent.getActivity(
            this,
            STATUS_NOTIFICATION_ID,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        return new NotificationCompat.Builder(this, STATUS_CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_kaufsync)
            .setColor(ContextCompat.getColor(this, R.color.notification_accent))
            .setContentTitle("KaufSync")
            .setContentText("Verbunden für Echtzeit-Mitteilungen")
            .setOngoing(true)
            .setSilent(true)
            .setPriority(NotificationCompat.PRIORITY_MIN)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setContentIntent(pi)
            .build();
    }

    private synchronized void closeWebSocket() {
        isConnecting = false;
        if (activeWebSocket != null) {
            try {
                activeWebSocket.close(1000, "Service stopped");
            } catch (Exception ignored) {}
            activeWebSocket = null;
        }
    }

    private synchronized void connectWebSocket() {
        if (isDestroyed || isConnecting || activeWebSocket != null) return;
        if (!NotificationPrefs.hasValidSession(this) || !NotificationPrefs.hasNotificationPermission(this)) {
            mainHandler.post(this::stopGracefully);
            return;
        }
        if (!isNetworkConnected()) {
            return;
        }

        String baseUrl = NotificationPrefs.getApiBaseUrl(this);
        String token = NotificationPrefs.getAuthToken(this);
        String userId = NotificationPrefs.getUserId(this);

        String wsBase = baseUrl
            .replaceFirst("^https://", "wss://")
            .replaceFirst("^http://", "ws://");
        String encodedToken;
        try {
            encodedToken = URLEncoder.encode(token, StandardCharsets.UTF_8.name());
        } catch (Exception e) {
            encodedToken = token;
        }

        String wsUrl = wsBase + "/ws/user/" + userId + "?token=" + encodedToken;
        isConnecting = true;

        Request req = new Request.Builder().url(wsUrl).build();
        activeWebSocket = httpClient.newWebSocket(req, new WebSocketListener() {
            @Override
            public void onOpen(@NonNull WebSocket webSocket, @NonNull Response response) {
                synchronized (KaufSyncNotificationService.this) {
                    isConnecting = false;
                    retryAttempt = 0;
                }
                triggerCatchUpPoll();
            }

            @Override
            public void onMessage(@NonNull WebSocket webSocket, @NonNull String text) {
                handleSocketMessage(text);
            }

            @Override
            public void onClosed(@NonNull WebSocket webSocket, int code, @NonNull String reason) {
                synchronized (KaufSyncNotificationService.this) {
                    isConnecting = false;
                    if (activeWebSocket == webSocket) {
                        activeWebSocket = null;
                    }
                }
                if (code == 1008 || code == 4401) {
                    handleUnauthorizedShutdown();
                } else {
                    scheduleReconnect();
                }
            }

            @Override
            public void onFailure(@NonNull WebSocket webSocket, @NonNull Throwable t, @Nullable Response response) {
                synchronized (KaufSyncNotificationService.this) {
                    isConnecting = false;
                    if (activeWebSocket == webSocket) {
                        activeWebSocket = null;
                    }
                }
                if (response != null && response.code() == 401) {
                    handleUnauthorizedShutdown();
                } else {
                    scheduleReconnect();
                }
            }
        });
    }

    private void handleUnauthorizedShutdown() {
        NotificationPrefs.clearSession(this);
        mainHandler.post(this::stopGracefully);
    }

    private void scheduleReconnect() {
        if (isDestroyed || !NotificationPrefs.hasValidSession(this) || !isNetworkConnected()) {
            return;
        }
        mainHandler.removeCallbacks(reconnectRunnable);
        long delayMs = Math.min(60_000L, 2_000L * (1L << Math.min(retryAttempt, 5)));
        retryAttempt++;
        mainHandler.postDelayed(reconnectRunnable, delayMs);
    }

    private void triggerCatchUpPoll() {
        if (isDestroyed || executor.isShutdown()) return;
        executor.execute(() -> {
            if (!NotificationPrefs.hasValidSession(this) || !isNetworkConnected()) return;
            String baseUrl = NotificationPrefs.getApiBaseUrl(this);
            String token = NotificationPrefs.getAuthToken(this);
            Request req = new Request.Builder()
                .url(baseUrl + "/api/notifications?unread_only=true")
                .header("Authorization", "Bearer " + token)
                .get()
                .build();
            try (Response resp = httpClient.newCall(req).execute()) {
                if (resp.code() == 401) {
                    handleUnauthorizedShutdown();
                    return;
                }
                if (!resp.isSuccessful() || resp.body() == null) return;
                String raw = resp.body().string();
                JSONArray arr = new JSONArray(raw);
                // Process oldest-to-newest up to 5 entries
                for (int i = arr.length() - 1; i >= 0; i--) {
                    JSONObject obj = arr.optJSONObject(i);
                    if (obj == null) continue;
                    String notifId = obj.optString("id", "");
                    String title = obj.optString("title", "KaufSync");
                    String body = obj.optString("body", "");
                    String url = obj.optString("action_url", "/");
                    dispatchOsNotification(notifId, title, body, url);
                }
            } catch (Exception ignored) {}
        });
    }

    private void handleSocketMessage(String raw) {
        try {
            JSONObject msg = new JSONObject(raw);
            String event = msg.optString("event", "");
            if (
                !"NEW_NOTIFICATION".equals(event) &&
                !"JOIN_REQUEST_RECEIVED".equals(event) &&
                !"INVITATION_RECEIVED".equals(event) &&
                !"SHOPPING_STARTED".equals(event)
            ) {
                return;
            }
            JSONObject payload = msg.optJSONObject("payload");
            if (payload == null) return;
            if (!payload.optBoolean("push_enabled", true)) return;

            String notifId = payload.optString("notification_id", payload.optString("id", ""));
            String title = payload.optString("title", "KaufSync");
            String body = payload.optString("body", "");
            String url = payload.optString("url", "");
            if (url.isEmpty()) {
                String listId = payload.optString("list_id", "");
                url = !listId.isEmpty() ? ("/list/" + listId) : "/";
            }
            dispatchOsNotification(notifId, title, body, url);
        } catch (Exception ignored) {}
    }

    private void dispatchOsNotification(String notifId, String title, String body, String url) {
        if (!NotificationPrefs.hasNotificationPermission(this)) return;
        if (!NotificationPrefs.tryClaimNotificationId(this, notifId)) {
            return;
        }

        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm == null) return;

        Intent tapIntent = new Intent(this, MainActivity.class);
        tapIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        tapIntent.putExtra(EXTRA_NOTIFICATION_URL, (url != null && !url.isEmpty()) ? url : "/");

        int osNotifId = (notifId != null && !notifId.isEmpty())
            ? ((notifId.hashCode() & 0x7FFFFFFF) + 2000)
            : (int) (System.currentTimeMillis() & 0x7FFFFFFF);

        PendingIntent pi = PendingIntent.getActivity(
            this,
            osNotifId,
            tapIntent,
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        Bitmap largeIcon = BitmapFactory.decodeResource(getResources(), R.drawable.ic_kaufsync_logo);

        NotificationCompat.Builder builder = new NotificationCompat.Builder(this, ALERTS_CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_kaufsync)
            .setColor(ContextCompat.getColor(this, R.color.notification_accent))
            .setLargeIcon(largeIcon)
            .setContentTitle(title != null && !title.isEmpty() ? title : "KaufSync")
            .setContentText(body != null ? body : "")
            .setStyle(new NotificationCompat.BigTextStyle().bigText(body != null ? body : ""))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(pi);

        nm.notify(osNotifId, builder.build());
    }

    private boolean isNetworkConnected() {
        if (connectivityManager == null) return true;
        try {
            Network active = connectivityManager.getActiveNetwork();
            if (active == null) return false;
            NetworkCapabilities caps = connectivityManager.getNetworkCapabilities(active);
            return caps != null && caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET);
        } catch (Exception e) {
            return true;
        }
    }

    private void registerNetworkMonitor() {
        try {
            connectivityManager = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            if (connectivityManager == null) return;
            networkCallback = new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(@NonNull Network network) {
                    retryAttempt = 0;
                    mainHandler.removeCallbacks(reconnectRunnable);
                    mainHandler.post(() -> connectWebSocket());
                }

                @Override
                public void onLost(@NonNull Network network) {
                    mainHandler.removeCallbacks(reconnectRunnable);
                }
            };
            NetworkRequest req = new NetworkRequest.Builder()
                .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                .build();
            connectivityManager.registerNetworkCallback(req, networkCallback);
        } catch (Exception ignored) {}
    }

    private void unregisterNetworkMonitor() {
        if (connectivityManager != null && networkCallback != null) {
            try {
                connectivityManager.unregisterNetworkCallback(networkCallback);
            } catch (Exception ignored) {}
            networkCallback = null;
        }
    }
}
