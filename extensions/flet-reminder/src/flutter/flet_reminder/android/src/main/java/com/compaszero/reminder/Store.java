package com.compaszero.reminder;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

/** Guarda los avisos programados y los registra en AlarmManager (también tras reiniciar el teléfono). */
final class Store {
    private static final String PREFS = "cz_reminder";
    static final int MAX = 64;

    static void save(Context ctx, JSONArray items) {
        prefs(ctx).edit().putString("items", items.toString()).apply();
    }

    static JSONArray load(Context ctx) {
        try {
            return new JSONArray(prefs(ctx).getString("items", "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    static void cancelAll(Context ctx) {
        AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
        for (int i = 0; i < MAX; i++) {
            am.cancel(pending(ctx, i, null, null));
        }
    }

    static void arm(Context ctx) {
        cancelAll(ctx);
        AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
        JSONArray items = load(ctx);
        long now = System.currentTimeMillis();
        for (int i = 0; i < Math.min(items.length(), MAX); i++) {
            JSONObject it = items.optJSONObject(i);
            if (it == null) continue;
            long at = it.optLong("at");
            if (at <= now) continue;
            PendingIntent pi = pending(ctx, i, it.optString("title"), it.optString("body"));
            if (Build.VERSION.SDK_INT >= 23) {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi);
            } else {
                am.set(AlarmManager.RTC_WAKEUP, at, pi);
            }
        }
    }

    private static PendingIntent pending(Context ctx, int i, String title, String body) {
        Intent intent = new Intent(ctx, ReminderReceiver.class);
        intent.setAction("com.compaszero.reminder.ALARM_" + i);
        if (title != null) intent.putExtra("title", title);
        if (body != null) intent.putExtra("body", body);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= 23) flags |= PendingIntent.FLAG_IMMUTABLE;
        return PendingIntent.getBroadcast(ctx, 7000 + i, intent, flags);
    }

    private static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }
}
