package com.kaufsync.app;

import android.content.Context;
import android.util.Log;
import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;
import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import org.json.JSONObject;

public class KaufpilotFirebaseMessagingService extends FirebaseMessagingService {
    private static final String TAG = "KaufpilotFCM";
    private static final int HTTP_TIMEOUT_MS = 5000;

    @Override
    public void onNewToken(String token) {
        super.onNewToken(token);
        if (token == null || token.trim().isEmpty()) {
            return;
        }
        String cleanToken = token.trim();
        Context ctx = getApplicationContext();
        PushPrefs.saveFcmToken(ctx, cleanToken);
        KaufpilotPushPlugin.notifyTokenRefreshed(cleanToken);

        String authToken = PushPrefs.getAuthToken(ctx);
        if (!authToken.isEmpty() && PushPrefs.isNotificationsEnabled(ctx)) {
            syncRefreshedTokenToBackend(ctx, authToken, cleanToken);
        }
    }

    @Override
    public void onMessageReceived(RemoteMessage remoteMessage) {
        super.onMessageReceived(remoteMessage);
        if (remoteMessage == null) {
            return;
        }
        Map<String, String> data = remoteMessage.getData();
        if (data == null || data.isEmpty()) {
            return;
        }

        String msgType = data.get("type");
        if (!"wakeup".equals(msgType)) {
            return;
        }

        Context ctx = getApplicationContext();
        if (!PushPrefs.isNotificationsEnabled(ctx)) {
            return;
        }

        String authToken = PushPrefs.getAuthToken(ctx);
        if (authToken.isEmpty()) {
            return;
        }

        if (!PushPrefs.hasPostNotificationsPermission(ctx)) {
            return;
        }

        String notificationId = data.get("notification_id");
        if (notificationId != null && !notificationId.trim().isEmpty()) {
            if (!PushPrefs.tryClaimNotificationId(ctx, notificationId)) {
                return;
            }
            FetchOutcome outcome = fetchNotificationDetail(
                PushPrefs.getApiBaseUrl(ctx),
                authToken,
                notificationId.trim()
            );
            if (outcome.abortSilently) {
                return;
            }
            if (outcome.success) {
                KaufpilotNotificationHelper.showNotification(
                    ctx,
                    notificationId,
                    outcome.title,
                    outcome.body,
                    outcome.deepLinkPath
                );
                return;
            }
        }

        // Privacy-safe neutral fallback on transient network error/timeout
        KaufpilotNotificationHelper.showNotification(
            ctx,
            notificationId,
            "Kaufpilot",
            "Neue Mitteilung verfügbar",
            "/"
        );
    }

    private void syncRefreshedTokenToBackend(Context ctx, String authToken, String fcmToken) {
        HttpURLConnection conn = null;
        try {
            String baseUrl = PushPrefs.getApiBaseUrl(ctx);
            URL url = new URL(baseUrl + "/api/push/fcm/register");
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(HTTP_TIMEOUT_MS);
            conn.setReadTimeout(HTTP_TIMEOUT_MS);
            conn.setDoOutput(true);
            conn.setRequestProperty("Authorization", "Bearer " + authToken);
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("Accept", "application/json");

            JSONObject body = new JSONObject();
            body.put("token", fcmToken);
            body.put("platform", "android");
            byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
            try (OutputStream os = conn.getOutputStream()) {
                os.write(bytes);
            }
            int code = conn.getResponseCode();
            Log.d(TAG, "FCM onNewToken backend sync status=" + code);
        } catch (Exception e) {
            Log.w(TAG, "Failed to sync refreshed FCM token to backend: " + e.getMessage());
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    private FetchOutcome fetchNotificationDetail(String baseUrl, String authToken, String notificationId) {
        HttpURLConnection conn = null;
        try {
            String encodedId = URLEncoder.encode(notificationId, "UTF-8");
            URL url = new URL(baseUrl + "/api/notifications/" + encodedId);
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(HTTP_TIMEOUT_MS);
            conn.setReadTimeout(HTTP_TIMEOUT_MS);
            conn.setRequestProperty("Authorization", "Bearer " + authToken);
            conn.setRequestProperty("Accept", "application/json");

            int code = conn.getResponseCode();
            if (code == 401 || code == 403 || code == 404) {
                return FetchOutcome.abort();
            }
            if (code < 200 || code >= 300) {
                return FetchOutcome.transientError();
            }

            InputStream is = conn.getInputStream();
            StringBuilder sb = new StringBuilder();
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    sb.append(line);
                }
            }
            JSONObject json = new JSONObject(sb.toString());
            String title = json.optString("title", "Kaufpilot");
            String body = json.optString("body", "Neue Mitteilung verfügbar");
            String deepLinkPath = json.optString("deep_link_path", "/");
            return FetchOutcome.ok(title, body, deepLinkPath);
        } catch (Exception e) {
            Log.w(TAG, "Failed to fetch notification detail: " + e.getMessage());
            return FetchOutcome.transientError();
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    private static final class FetchOutcome {
        final boolean success;
        final boolean abortSilently;
        final String title;
        final String body;
        final String deepLinkPath;

        private FetchOutcome(
            boolean success,
            boolean abortSilently,
            String title,
            String body,
            String deepLinkPath
        ) {
            this.success = success;
            this.abortSilently = abortSilently;
            this.title = title;
            this.body = body;
            this.deepLinkPath = deepLinkPath;
        }

        static FetchOutcome ok(String title, String body, String deepLinkPath) {
            return new FetchOutcome(true, false, title, body, deepLinkPath);
        }

        static FetchOutcome abort() {
            return new FetchOutcome(false, true, null, null, null);
        }

        static FetchOutcome transientError() {
            return new FetchOutcome(false, false, null, null, null);
        }
    }
}
