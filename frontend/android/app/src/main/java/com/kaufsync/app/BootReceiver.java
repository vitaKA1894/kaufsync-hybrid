package com.kaufsync.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import androidx.core.content.ContextCompat;

public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null) return;
        String action = intent.getAction();
        if (
            Intent.ACTION_BOOT_COMPLETED.equals(action) ||
            Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)
        ) {
            if (NotificationPrefs.hasValidSession(context) && NotificationPrefs.hasNotificationPermission(context)) {
                Intent svcIntent = new Intent(context, KaufSyncNotificationService.class);
                try {
                    ContextCompat.startForegroundService(context, svcIntent);
                } catch (Exception ignored) {}
            }
        }
    }
}
