package com.kaufsync.app;

import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Build;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;

public final class KaufpilotNotificationHelper {
    public static final String CHANNEL_ID = "kaufsync_alerts_channel";
    public static final String CHANNEL_NAME = "Kaufpilot Mitteilungen";
    public static final String EXTRA_NOTIFICATION_URL = "notification_url";
    public static final String EXTRA_NOTIFICATION_ID = "notification_id";

    private KaufpilotNotificationHelper() {}

    public static void ensureNotificationChannel(Context context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager manager = context.getSystemService(NotificationManager.class);
            if (manager == null) {
                return;
            }
            NotificationChannel existing = manager.getNotificationChannel(CHANNEL_ID);
            if (existing == null) {
                NotificationChannel channel = new NotificationChannel(
                    CHANNEL_ID,
                    CHANNEL_NAME,
                    NotificationManager.IMPORTANCE_HIGH
                );
                channel.setDescription("Mitteilungen zu geteilten Einkaufslisten, Artikeln und Einladungen");
                channel.enableVibration(true);
                channel.setShowBadge(true);
                manager.createNotificationChannel(channel);
            } else if (!CHANNEL_NAME.equals(existing.getName())) {
                existing.setName(CHANNEL_NAME);
                manager.createNotificationChannel(existing);
            }
        }
    }

    public static String sanitizeText(String raw) {
        if (raw == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder(raw.length());
        raw.codePoints().forEach(cp -> {
            if (
                (cp >= 0x1F300 && cp <= 0x1FAFF) ||
                (cp >= 0x2600 && cp <= 0x27BF) ||
                cp == 0xFE0E ||
                cp == 0xFE0F ||
                cp == 0x200D
            ) {
                return;
            }
            sb.appendCodePoint(cp);
        });
        String collapsed = sb.toString().replaceAll("\\s+", " ").trim();
        if ("KaufSync Test".equals(collapsed)) {
            return "Kaufpilot Test";
        }
        return collapsed;
    }

    private static String normalizeDeepLinkPath(String rawPath) {
        if (rawPath == null) {
            return "/";
        }
        String trimmed = rawPath.trim();
        if (trimmed.isEmpty()) {
            return "/";
        }
        if (trimmed.startsWith("/")) {
            return trimmed;
        }
        return "/" + trimmed;
    }

    private static int buildStableNotificationId(String notificationId, String title, String body) {
        String key = (notificationId != null && !notificationId.trim().isEmpty())
            ? notificationId.trim()
            : (title + "|" + body);
        return (key.hashCode() & 0x7FFFFFFF) + 1000;
    }

    public static void showNotification(
        Context context,
        String notificationId,
        String rawTitle,
        String rawBody,
        String rawDeepLinkPath
    ) {
        if (!PushPrefs.hasPostNotificationsPermission(context)) {
            return;
        }
        ensureNotificationChannel(context);

        String title = sanitizeText(rawTitle);
        if (title.isEmpty()) {
            title = "Kaufpilot";
        }
        String body = sanitizeText(rawBody);
        if (body.isEmpty()) {
            body = "Neue Mitteilung verfügbar";
        }
        String deepLinkPath = normalizeDeepLinkPath(rawDeepLinkPath);

        Intent intent = new Intent(context, MainActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        intent.putExtra(EXTRA_NOTIFICATION_URL, deepLinkPath);
        if (notificationId != null && !notificationId.trim().isEmpty()) {
            intent.putExtra(EXTRA_NOTIFICATION_ID, notificationId.trim());
        }

        int osNotificationId = buildStableNotificationId(notificationId, title, body);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            flags |= PendingIntent.FLAG_IMMUTABLE;
        }
        PendingIntent pendingIntent = PendingIntent.getActivity(context, osNotificationId, intent, flags);

        Bitmap largeIcon = BitmapFactory.decodeResource(context.getResources(), R.drawable.ic_kaufsync_logo);
        int accentColor = ContextCompat.getColor(context, R.color.notification_accent);

        NotificationCompat.Builder builder = new NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_kaufsync)
            .setColor(accentColor)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setAutoCancel(true)
            .setDefaults(NotificationCompat.DEFAULT_ALL)
            .setContentIntent(pendingIntent);

        if (largeIcon != null) {
            builder.setLargeIcon(largeIcon);
        }

        try {
            NotificationManagerCompat.from(context).notify(osNotificationId, builder.build());
        } catch (SecurityException ignored) {
        }
    }
}
