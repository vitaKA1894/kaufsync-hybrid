package com.kaufsync.app;

import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.PowerManager;
import android.provider.Settings;
import androidx.core.content.ContextCompat;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "KaufSyncNotifications")
public class KaufSyncNotificationPlugin extends Plugin {

    @PluginMethod
    public void syncAuthAndStart(PluginCall call) {
        Context ctx = getContext();
        String apiBaseUrl = call.getString("apiBaseUrl", "https://einkaufsliste.kotrini.de");
        String token = call.getString("token", "");
        String userId = call.getString("userId", "");
        boolean enabled = Boolean.TRUE.equals(call.getBoolean("enabled", true));

        NotificationPrefs.saveConfig(ctx, apiBaseUrl, token, userId, enabled);

        if (NotificationPrefs.hasValidSession(ctx) && NotificationPrefs.hasNotificationPermission(ctx)) {
            Intent svcIntent = new Intent(ctx, KaufSyncNotificationService.class);
            try {
                ContextCompat.startForegroundService(ctx, svcIntent);
            } catch (Exception ignored) {}
        } else {
            ctx.stopService(new Intent(ctx, KaufSyncNotificationService.class));
        }
        call.resolve();
    }

    @PluginMethod
    public void stopService(PluginCall call) {
        Context ctx = getContext();
        NotificationPrefs.clearSession(ctx);
        ctx.stopService(new Intent(ctx, KaufSyncNotificationService.class));
        call.resolve();
    }

    @PluginMethod
    public void getServiceStatus(PluginCall call) {
        Context ctx = getContext();
        boolean batteryIgnored = true;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            PowerManager pm = (PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
            if (pm != null) {
                batteryIgnored = pm.isIgnoringBatteryOptimizations(ctx.getPackageName());
            }
        }
        JSObject ret = new JSObject();
        ret.put("running", KaufSyncNotificationService.isRunning());
        ret.put("batteryOptimizationIgnored", batteryIgnored);
        ret.put("permissionGranted", NotificationPrefs.hasNotificationPermission(ctx));
        call.resolve(ret);
    }

    @PluginMethod
    public void openBatteryOptimizationSettings(PluginCall call) {
        Context ctx = getContext();
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                Intent intent = new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS);
                intent.setData(Uri.parse("package:" + ctx.getPackageName()));
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(intent);
                call.resolve();
                return;
            }
        } catch (Exception ignored) {}

        try {
            Intent fallback = new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS);
            fallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(fallback);
        } catch (Exception ignored) {}
        call.resolve();
    }
}
