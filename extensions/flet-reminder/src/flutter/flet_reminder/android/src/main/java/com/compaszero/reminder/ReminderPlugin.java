package com.compaszero.reminder;

import android.app.Activity;
import android.app.NotificationManager;
import android.content.Context;
import android.content.pm.PackageManager;
import android.os.Build;

import androidx.annotation.NonNull;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.List;
import java.util.Map;

import io.flutter.embedding.engine.plugins.FlutterPlugin;
import io.flutter.embedding.engine.plugins.activity.ActivityAware;
import io.flutter.embedding.engine.plugins.activity.ActivityPluginBinding;
import io.flutter.plugin.common.MethodCall;
import io.flutter.plugin.common.MethodChannel;
import io.flutter.plugin.common.PluginRegistry;

public class ReminderPlugin implements FlutterPlugin, MethodChannel.MethodCallHandler, ActivityAware,
        PluginRegistry.RequestPermissionsResultListener {
    private static final int REQ = 4243;
    private MethodChannel channel;
    private Context ctx;
    private Activity activity;
    private ActivityPluginBinding binding;
    private MethodChannel.Result pendingPermission;

    @Override
    public void onAttachedToEngine(@NonNull FlutterPluginBinding b) {
        ctx = b.getApplicationContext();
        channel = new MethodChannel(b.getBinaryMessenger(), "compaszero/reminder");
        channel.setMethodCallHandler(this);
    }

    @Override
    public void onDetachedFromEngine(@NonNull FlutterPluginBinding b) {
        channel.setMethodCallHandler(null);
    }

    private boolean enabled() {
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        return Build.VERSION.SDK_INT < 24 || nm.areNotificationsEnabled();
    }

    @Override
    public void onMethodCall(@NonNull MethodCall call, @NonNull MethodChannel.Result result) {
        try {
            switch (call.method) {
                case "enabled":
                    result.success(enabled());
                    return;
                case "request_permission":
                    if (Build.VERSION.SDK_INT >= 33 && activity != null
                            && activity.checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                            != PackageManager.PERMISSION_GRANTED) {
                        if (pendingPermission != null) pendingPermission.success(enabled());
                        pendingPermission = result;
                        activity.requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, REQ);
                    } else {
                        result.success(enabled());
                    }
                    return;
                case "open_app":
                    result.success(openApp(call.argument("package"), call.argument("url")));
                    return;
                case "cancel_all":
                    Store.cancelAll(ctx);
                    Store.save(ctx, new JSONArray());
                    result.success(null);
                    return;
                case "schedule":
                    JSONArray arr = new JSONArray();
                    Object raw = call.argument("items");
                    if (raw instanceof List) {
                        for (Object o : (List<?>) raw) {
                            if (!(o instanceof Map)) continue;
                            Map<?, ?> m = (Map<?, ?>) o;
                            JSONObject it = new JSONObject();
                            it.put("at", ((Number) m.get("at")).longValue());
                            it.put("title", String.valueOf(m.get("title")));
                            it.put("body", String.valueOf(m.get("body")));
                            arr.put(it);
                        }
                    }
                    Store.cancelAll(ctx);
                    Store.save(ctx, arr);
                    Store.arm(ctx);
                    result.success(arr.length());
                    return;
                default:
                    result.notImplemented();
            }
        } catch (Exception e) {
            result.error("reminder", e.getMessage(), null);
        }
    }

    /** Abre otra app: 1) su pantalla de inicio, 2) cualquier actividad de inicio del paquete, 3) su enlace web
     *  dentro de esa app. Devuelve "ok:..." o "no:<motivo>". */
    private String openApp(String pkg, String url) {
        if (pkg == null) return "no:sin paquete";
        android.content.pm.PackageManager pm = ctx.getPackageManager();
        Context base = activity != null ? activity : ctx;
        try {
            android.content.Intent launch = pm.getLaunchIntentForPackage(pkg);
            if (launch != null) {
                launch.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
                base.startActivity(launch);
                return "ok:launcher";
            }
            android.content.Intent main = new android.content.Intent(android.content.Intent.ACTION_MAIN);
            main.setPackage(pkg);
            java.util.List<android.content.pm.ResolveInfo> acts = pm.queryIntentActivities(main, 0);
            if (!acts.isEmpty()) {
                android.content.pm.ActivityInfo ai = acts.get(0).activityInfo;
                main.setClassName(ai.packageName, ai.name);
                main.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
                base.startActivity(main);
                return "ok:main";
            }
            if (url != null) {
                android.content.Intent view = new android.content.Intent(android.content.Intent.ACTION_VIEW,
                        android.net.Uri.parse(url));
                view.setPackage(pkg);
                view.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
                if (view.resolveActivity(pm) != null) {
                    base.startActivity(view);
                    return "ok:link";
                }
            }
            try {
                pm.getPackageInfo(pkg, 0);
                return "no:instalada pero sin pantalla para abrir";
            } catch (android.content.pm.PackageManager.NameNotFoundException e) {
                return "no:no instalada (o Android no la deja ver)";
            }
        } catch (Exception e) {
            return "no:" + e.getMessage();
        }
    }

    @Override
    public boolean onRequestPermissionsResult(int code, @NonNull String[] perms, @NonNull int[] grants) {
        if (code != REQ) return false;
        if (pendingPermission != null) {
            pendingPermission.success(enabled());
            pendingPermission = null;
        }
        return true;
    }

    @Override
    public void onAttachedToActivity(@NonNull ActivityPluginBinding b) {
        binding = b;
        activity = b.getActivity();
        b.addRequestPermissionsResultListener(this);
    }

    @Override
    public void onDetachedFromActivityForConfigChanges() {
        onDetachedFromActivity();
    }

    @Override
    public void onReattachedToActivityForConfigChanges(@NonNull ActivityPluginBinding b) {
        onAttachedToActivity(b);
    }

    @Override
    public void onDetachedFromActivity() {
        if (binding != null) binding.removeRequestPermissionsResultListener(this);
        binding = null;
        activity = null;
    }
}
