package com.minori.pjskborder;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;

import com.chaquo.python.Python;

import org.json.JSONObject;

import java.util.Iterator;

/** 目标提醒：抓取完成后比较目标分，还差 ≤ 分差 或 达到时发通知（每个目标各一次） */
public class TargetNotifier {
    private static boolean inited = false;

    private static void ensureChannel(Context c) {
        if (inited) return;
        inited = true;
        try {
            if (Build.VERSION.SDK_INT >= 26) {
                NotificationManager nm = c.getSystemService(NotificationManager.class);
                NotificationChannel ch = new NotificationChannel(
                        "target", I18n.t("目标提醒"), NotificationManager.IMPORTANCE_DEFAULT);
                nm.createNotificationChannel(ch);
            }
        } catch (Throwable ignored) { }
    }

    /** 对已抓取的区服列表检查目标（后台线程调用；内部会调 Python） */
    public static void check(Context ctx, String regionsCsv) {
        if (ctx == null || regionsCsv == null) return;
        ensureChannel(ctx);
        for (String region : regionsCsv.split(",")) {
            region = region.trim().toLowerCase();
            if (!(region.equals("cn") || region.equals("jp") || region.equals("en"))) continue;
            try { checkRegion(ctx, region); } catch (Throwable e) {
                android.util.Log.w("FeChan", "target check err (" + region + "): " + e);
            }
        }
    }

    private static void checkRegion(Context ctx, String region) throws Exception {
        SharedPreferences sp = ctx.getSharedPreferences("settings", Context.MODE_PRIVATE);
        String js = sp.getString("targets_" + region, "");
        if (js == null || js.isEmpty()) return;
        JSONObject root = new JSONObject(js);
        JSONObject map = root.optJSONObject("map");
        if (map == null || map.length() == 0) return;
        StringBuilder ranks = new StringBuilder();
        Iterator<String> it = map.keys();
        while (it.hasNext()) {
            String rk = it.next();
            if (ranks.length() > 0) ranks.append(",");
            ranks.append(rk);
        }
        String res = Python.getInstance().getModule("app_main")
                .callAttr("target_scores", region, ranks.toString()).toString();
        JSONObject data = new JSONObject(res);
        String curEvent = data.optString("event_id", "");
        String savedEvent = root.optString("event_id", "");
        if (!curEvent.isEmpty() && !savedEvent.isEmpty() && !curEvent.equals(savedEvent)) {
            android.util.Log.i("FeChan", "target: event mismatch saved=" + savedEvent + " cur=" + curEvent);
            return; // 新一期：旧目标失效
        }
        if (!curEvent.isEmpty() && savedEvent.isEmpty()) {
            root.put("event_id", curEvent);   // 兼容旧数据（之前没存 event_id）
        }
        JSONObject scores = data.optJSONObject("scores");
        if (scores == null) return;
        boolean changed = false;
        for (Iterator<String> rkIt = map.keys(); rkIt.hasNext(); ) {
            String rk = rkIt.next();
            JSONObject t = map.optJSONObject(rk);
            if (t == null) continue;
            double target = t.optDouble("score", 0);
            double cur = scores.optDouble(rk, 0);
            if (target <= 0 || cur <= 0) continue;
            double warn = t.optDouble("warn", 0);
            double diff = target - cur;
            boolean reached = diff <= 0;
            boolean hitWarn = !reached && warn > 0 && diff <= warn;
            boolean doneR = t.optBoolean("notifiedReached", false);
            boolean doneW = t.optBoolean("notifiedWarn", false);
            if (reached && !doneR) {
                String msg = "#" + rk + " " + I18n.t("已达成目标 ") + ChartView.fmt(target)
                        + I18n.t("（当前 ") + ChartView.fmt(cur) + "）";
                notify(ctx, region, rk, I18n.t("目标达成"), msg, 2000 + Math.abs((region + rk).hashCode() % 1000));
                t.put("notifiedReached", true);
                changed = true;
            } else if (hitWarn && !doneW) {
                String msg = "#" + rk + " " + I18n.t("还差 ") + ChartView.fmt(diff)
                        + I18n.t(" 达目标 ") + ChartView.fmt(target)
                        + I18n.t("（当前 ") + ChartView.fmt(cur) + "）";
                notify(ctx, region, rk, I18n.t("接近目标"), msg, 1000 + Math.abs((region + rk).hashCode() % 1000));
                t.put("notifiedWarn", true);
                changed = true;
            }
        }
        if (changed) {
            root.put("map", map);
            sp.edit().putString("targets_" + region, root.toString()).apply();
        }
    }

    private static void notify(Context ctx, String region, String rk, String title, String text, int id) {
        try {
            Notification.Builder nb;
            if (Build.VERSION.SDK_INT >= 26) nb = new Notification.Builder(ctx, "target");
            else nb = new Notification.Builder(ctx);
            Intent it = new Intent(ctx, MainActivity.class);
            it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent pi = PendingIntent.getActivity(ctx, id, it,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            nb.setContentTitle(title).setContentText(text)
                    .setSmallIcon(R.mipmap.ic_launcher)
                    .setAutoCancel(true)
                    .setContentIntent(pi);
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.notify(id, nb.build());
        } catch (Throwable ignored) { }
    }
}
