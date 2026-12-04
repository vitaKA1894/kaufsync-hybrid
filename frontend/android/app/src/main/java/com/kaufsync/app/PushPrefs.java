package com.kaufsync.app;

import android.Manifest;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import androidx.core.content.ContextCompat;
import org.json.JSONArray;

public final class PushPrefs {
    private static final String PREFS_NAME = "KaufpilotPushPrefs";
    private static final String DEFAULT_API_BASE_URL = "https://einkaufsliste.kotrini.de";
    private static final String KEY_AUTH_TOKEN = "auth_token";
    private static final String KEY_API_BASE_URL = "api_base_url";
    private static final String KEY_USER_ID = "user_id";
    private static final String KEY_NOTIFICATIONS_ENABLED = "notifications_enabled";
    private static final String KEY_FCM_TOKEN = "fcm_token";
    private static final String KEY_DELIVERED_IDS = "delivered_notif_ids_json";
    private static final String KEY_LAST_VERSION_CODE = "last_launched_version_code";
    public static final int MAX_DEDUP_IDS = 100;

    private static final Object LOCK = new Object();

    private PushPrefs() {}

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public static String normalizeApiBaseUrl(String rawUrl) {
        if (rawUrl == null) {
            return DEFAULT_API_BASE_URL;
        }
        String trimmed = rawUrl.trim();
        while (trimmed.endsWith("/")) {
            trimmed = trimmed.substring(0, trimmed.length() - 1);
        }
        if (trimmed.isEmpty() || !trimmed.startsWith("http")) {
            return DEFAULT_API_BASE_URL;
        }
        return trimmed;
    }

    public static void savePushState(
        Context context,
        String authToken,
        String apiBaseUrl,
        String userId,
        boolean enabled
    ) {
        synchronized (LOCK) {
            String cleanToken = authToken != null ? authToken.trim() : "";
            if ("undefined".equals(cleanToken) || "null".equals(cleanToken)) {
                cleanToken = "";
            }
            String cleanUserId = userId != null ? userId.trim() : "";
            String cleanBase = normalizeApiBaseUrl(apiBaseUrl);
            prefs(context).edit()
                .putString(KEY_AUTH_TOKEN, cleanToken)
                .putString(KEY_API_BASE_URL, cleanBase)
                .putString(KEY_USER_ID, cleanUserId)
                .putBoolean(KEY_NOTIFICATIONS_ENABLED, enabled)
                .apply();
        }
    }

    public static void clearAuthState(Context context) {
        synchronized (LOCK) {
            prefs(context).edit()
                .remove(KEY_AUTH_TOKEN)
                .remove(KEY_USER_ID)
                .remove(KEY_DELIVERED_IDS)
                .putBoolean(KEY_NOTIFICATIONS_ENABLED, false)
                .apply();
        }
    }

    public static String getAuthToken(Context context) {
        synchronized (LOCK) {
            String token = prefs(context).getString(KEY_AUTH_TOKEN, "");
            return token != null ? token.trim() : "";
        }
    }

    public static String getApiBaseUrl(Context context) {
        synchronized (LOCK) {
            return normalizeApiBaseUrl(prefs(context).getString(KEY_API_BASE_URL, DEFAULT_API_BASE_URL));
        }
    }

    public static String getUserId(Context context) {
        synchronized (LOCK) {
            String uid = prefs(context).getString(KEY_USER_ID, "");
            return uid != null ? uid.trim() : "";
        }
    }

    public static boolean isNotificationsEnabled(Context context) {
        synchronized (LOCK) {
            return prefs(context).getBoolean(KEY_NOTIFICATIONS_ENABLED, true);
        }
    }

    public static void saveFcmToken(Context context, String fcmToken) {
        if (fcmToken == null || fcmToken.trim().isEmpty()) {
            return;
        }
        synchronized (LOCK) {
            prefs(context).edit().putString(KEY_FCM_TOKEN, fcmToken.trim()).apply();
        }
    }

    public static String getFcmToken(Context context) {
        synchronized (LOCK) {
            String token = prefs(context).getString(KEY_FCM_TOKEN, "");
            return token != null ? token.trim() : "";
        }
    }

    public static boolean tryClaimNotificationId(Context context, String notificationId) {
        if (notificationId == null || notificationId.trim().isEmpty()) {
            return true;
        }
        String key = notificationId.trim();
        synchronized (LOCK) {
            JSONArray existing;
            try {
                existing = new JSONArray(prefs(context).getString(KEY_DELIVERED_IDS, "[]"));
            } catch (Exception e) {
                existing = new JSONArray();
            }

            for (int i = 0; i < existing.length(); i++) {
                if (key.equals(existing.optString(i))) {
                    return false;
                }
            }

            JSONArray updated = new JSONArray();
            int startIndex = Math.max(0, existing.length() - (MAX_DEDUP_IDS - 1));
            for (int i = startIndex; i < existing.length(); i++) {
                String val = existing.optString(i, "");
                if (!val.isEmpty()) {
                    updated.put(val);
                }
            }
            updated.put(key);
            prefs(context).edit().putString(KEY_DELIVERED_IDS, updated.toString()).apply();
            return true;
        }
    }

    public static boolean hasPostNotificationsPermission(Context context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            return true;
        }
        return ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS)
            == PackageManager.PERMISSION_GRANTED;
    }

    public static long getLastLaunchedVersionCode(Context context) {
        synchronized (LOCK) {
            return prefs(context).getLong(KEY_LAST_VERSION_CODE, -1L);
        }
    }

    public static void setLastLaunchedVersionCode(Context context, long versionCode) {
        synchronized (LOCK) {
            prefs(context).edit().putLong(KEY_LAST_VERSION_CODE, versionCode).apply();
        }
    }
}
