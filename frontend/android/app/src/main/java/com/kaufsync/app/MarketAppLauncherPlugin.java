package com.kaufsync.app;

import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.text.TextUtils;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "MarketAppLauncher")
public class MarketAppLauncherPlugin extends Plugin {

    private boolean isPackageLaunchable(PackageManager pm, String packageId) {
        if (pm == null || TextUtils.isEmpty(packageId)) {
            return false;
        }
        try {
            ApplicationInfo appInfo = pm.getApplicationInfo(packageId, 0);
            if (appInfo == null || !appInfo.enabled) {
                return false;
            }
            Intent launchIntent = pm.getLaunchIntentForPackage(packageId);
            return launchIntent != null;
        } catch (Exception ignored) {
            return false;
        }
    }

    @PluginMethod
    public void getInstalledApps(PluginCall call) {
        JSArray installed = new JSArray();
        try {
            JSArray requested = call.getArray("packageIds");
            PackageManager pm = getContext().getPackageManager();
            if (requested != null && pm != null) {
                for (int i = 0; i < requested.length(); i++) {
                    String pkg = requested.optString(i, "").trim();
                    if (!pkg.isEmpty() && isPackageLaunchable(pm, pkg)) {
                        installed.put(pkg);
                    }
                }
            }
        } catch (Exception ignored) {}

        JSObject ret = new JSObject();
        ret.put("installed", installed);
        call.resolve(ret);
    }

    @PluginMethod
    public void launchApp(PluginCall call) {
        String packageId = call.getString("packageId", "").trim();
        if (packageId.isEmpty()) {
            JSObject ret = new JSObject();
            ret.put("launched", false);
            call.resolve(ret);
            return;
        }

        boolean launched = false;
        try {
            PackageManager pm = getContext().getPackageManager();
            if (isPackageLaunchable(pm, packageId)) {
                Intent launchIntent = pm.getLaunchIntentForPackage(packageId);
                if (launchIntent != null) {
                    launchIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
                    getContext().startActivity(launchIntent);
                    launched = true;
                }
            }
        } catch (Exception ignored) {
            launched = false;
        }

        JSObject ret = new JSObject();
        ret.put("launched", launched);
        call.resolve(ret);
    }
}
