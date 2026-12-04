package com.kaufsync.app;

import android.Manifest;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import androidx.core.content.ContextCompat;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;

public final class NotificationPrefs {
    private static final String PREFS_NAME = "kaufsync_notif_prefs";
    private static final String KEY_API_BASE_URL = "api_base_url";
    private static final String KEY_AUTH_TOKEN = "auth_token";
    private static final String KEY_USER_ID = "user_id";
    private static final String KEY_ENABLED = "notifications_enabled";
    private static final String KEY_DELIVERED_IDS = "delivered_ids";
    private static final String DEFAULT_API_BASE = "https://einkaufsliste.kotrini.de";
    private static final int MAX_DELIVERED_IDS = 100;

    private NotificationPrefs() {}

    private static SharedPreferences prefs(Context ctx) {
        return ctx.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public static synchronized void saveConfig(
        Context ctx,
        String apiBaseUrl,
        String token,
        String userId,
        boolean enabled
    ) {
        String cleanBase = (apiBaseUrl != null && !apiBaseUrl.trim().isEmpty())
            ? apiBaseUrl.trim().replaceAll("/+$", "")
            : DEFAULT_API_BASE;
        prefs(ctx).edit()
            .putString(KEY_API_BASE_URL, cleanBase)
            .putString(KEY_AUTH_TOKEN, token != null ? token.trim() : "")
            .putString(KEY_USER_ID, userId != null ? userId.trim() : "")
            .putBoolean(KEY_ENABLED, enabled)
            .apply();
    }

    public static synchronized void clearSession(Context ctx) {
        prefs(ctx).edit()
            .remove(KEY_AUTH_TOKEN)
            .remove(KEY_USER_ID)
            .apply();
    }

    public static String getApiBaseUrl(Context ctx) {
        String val = prefs(ctx).getString(KEY_API_BASE_URL, DEFAULT_API_BASE);
        return (val != null && !val.trim().isEmpty()) ? val : DEFAULT_API_BASE;
    }

    public static String getAuthToken(Context ctx) {
        return prefs(ctx).getString(KEY_AUTH_TOKEN, "");
    }

    public static String getUserId(Context ctx) {
        return prefs(ctx).getString(KEY_USER_ID, "");
    }

    public static boolean isNotificationsEnabled(Context ctx) {
        return prefs(ctx).getBoolean(KEY_ENABLED, true);
    }

    public static boolean hasNotificationPermission(Context ctx) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            return ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS)
                == PackageManager.PERMISSION_GRANTED;
        }
        return true;
    }

    public static boolean hasValidSession(Context ctx) {
        if (!isNotificationsEnabled(ctx)) return false;
        String token = getAuthToken(ctx);
        String userId = getUserId(ctx);
        return token != null && !token.isEmpty() && userId != null && !userId.isEmpty();
    }

    public static synchronized boolean tryClaimNotificationId(Context ctx, String notificationId) {
        if (notificationId == null || notificationId.trim().isEmpty()) {
            return true;
        }
        String key = notificationId.trim();
        SharedPreferences p = prefs(ctx);
        String raw = p.getString(KEY_DELIVERED_IDS, "[]");
        List<String> list = new ArrayList<>();
        try {
            JSONArray arr = new JSONArray(raw);
            for (int i = 0; i < arr.length(); i++) {
                String val = arr.optString(i, "");
                if (!val.isEmpty()) {
                    if (val.equals(key)) {
                        return false;
                    }
                    list.add(val);
                }
            }
        } catch (Exception ignored) {}

        list.add(key);
        if (list.size() > MAX_DELIVERED_IDS) {
            list = list.subList(list.size() - MAX_DELIVERED_IDS, list.size());
        }
        JSONArray next = new JSONArray();
        for (String item : list) {
            next.put(item);
        }
        p.edit().putString(KEY_DELIVERED_IDS, next.toString()).apply();
        return true;
    }
}
