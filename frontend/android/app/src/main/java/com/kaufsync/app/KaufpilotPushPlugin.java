package com.kaufsync.app;

import android.Manifest;
import android.content.Context;
import android.os.Build;
import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;
import com.google.firebase.FirebaseApp;
import com.google.firebase.messaging.FirebaseMessaging;

@CapacitorPlugin(
    name = "KaufpilotPush",
    permissions = {
        @Permission(
            strings = { Manifest.permission.POST_NOTIFICATIONS },
            alias = "notifications"
        )
    }
)
public class KaufpilotPushPlugin extends Plugin {
    private static volatile KaufpilotPushPlugin activeInstance = null;

    @Override
    public void load() {
        super.load();
        activeInstance = this;
        KaufpilotNotificationHelper.ensureNotificationChannel(getContext());
    }

    @Override
    protected void handleOnDestroy() {
        if (activeInstance == this) {
            activeInstance = null;
        }
        super.handleOnDestroy();
    }

    public static void notifyTokenRefreshed(String token) {
        KaufpilotPushPlugin instance = activeInstance;
        if (instance != null && token != null && !token.trim().isEmpty()) {
            JSObject data = new JSObject();
            data.put("token", token.trim());
            instance.notifyListeners("fcmTokenRefreshed", data);
        }
    }

    @PluginMethod
    public void checkPermission(PluginCall call) {
        JSObject ret = new JSObject();
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            ret.put("receive", "granted");
            ret.put("granted", true);
            call.resolve(ret);
            return;
        }
        boolean osGranted = PushPrefs.hasPostNotificationsPermission(getContext());
        if (osGranted) {
            ret.put("receive", "granted");
            ret.put("granted", true);
            call.resolve(ret);
            return;
        }
        PermissionState state = getPermissionState("notifications");
        String receive = state != null ? state.toString() : "prompt";
        ret.put("receive", receive);
        ret.put("granted", false);
        call.resolve(ret);
    }

    @PluginMethod
    public void requestPermission(PluginCall call) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU || PushPrefs.hasPostNotificationsPermission(getContext())) {
            JSObject ret = new JSObject();
            ret.put("receive", "granted");
            ret.put("granted", true);
            call.resolve(ret);
            return;
        }
        requestPermissionForAlias("notifications", call, "notificationsPermissionCallback");
    }

    @PermissionCallback
    private void notificationsPermissionCallback(PluginCall call) {
        boolean granted = getPermissionState("notifications") == PermissionState.GRANTED
            || PushPrefs.hasPostNotificationsPermission(getContext());
        JSObject ret = new JSObject();
        ret.put("receive", granted ? "granted" : "denied");
        ret.put("granted", granted);
        call.resolve(ret);
    }

    @PluginMethod
    public void setupChannel(PluginCall call) {
        KaufpilotNotificationHelper.ensureNotificationChannel(getContext());
        JSObject ret = new JSObject();
        ret.put("channelId", KaufpilotNotificationHelper.CHANNEL_ID);
        call.resolve(ret);
    }

    @PluginMethod
    public void syncPushState(PluginCall call) {
        String authToken = call.getString("authToken", "");
        String apiBaseUrl = call.getString("apiBaseUrl", "https://einkaufsliste.kotrini.de");
        String userId = call.getString("userId", "");
        boolean enabled = Boolean.TRUE.equals(call.getBoolean("enabled", true));
        PushPrefs.savePushState(getContext(), authToken, apiBaseUrl, userId, enabled);
        KaufpilotNotificationHelper.ensureNotificationChannel(getContext());
        JSObject ret = new JSObject();
        ret.put("status", "ok");
        call.resolve(ret);
    }

    @PluginMethod
    public void clearPushState(PluginCall call) {
        PushPrefs.clearAuthState(getContext());
        JSObject ret = new JSObject();
        ret.put("status", "ok");
        call.resolve(ret);
    }

    @PluginMethod
    public void getFcmToken(PluginCall call) {
        Context ctx = getContext();
        try {
            if (FirebaseApp.getApps(ctx).isEmpty()) {
                JSObject ret = new JSObject();
                ret.put("token", PushPrefs.getFcmToken(ctx));
                ret.put("configured", false);
                call.resolve(ret);
                return;
            }
            FirebaseMessaging.getInstance().getToken().addOnCompleteListener(task -> {
                JSObject ret = new JSObject();
                if (task.isSuccessful() && task.getResult() != null && !task.getResult().isEmpty()) {
                    String token = task.getResult().trim();
                    PushPrefs.saveFcmToken(ctx, token);
                    ret.put("token", token);
                    ret.put("configured", true);
                } else {
                    ret.put("token", PushPrefs.getFcmToken(ctx));
                    ret.put("configured", false);
                    if (task.getException() != null) {
                        ret.put("error", task.getException().getMessage());
                    }
                }
                call.resolve(ret);
            });
        } catch (Throwable t) {
            JSObject ret = new JSObject();
            ret.put("token", PushPrefs.getFcmToken(ctx));
            ret.put("configured", false);
            ret.put("error", t.getMessage());
            call.resolve(ret);
        }
    }
}
