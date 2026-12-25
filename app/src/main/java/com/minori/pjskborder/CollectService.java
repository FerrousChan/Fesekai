package com.minori.pjskborder;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;

import com.chaquo.python.Python;

public class CollectService extends Service {
    public static final String ACTION_TICK = "com.minori.pjskborder.TICK";
    public static volatile boolean running = false;

    /** 勾选的抓取区服（settings: collect_regions，默认 cn,jp,en） */
    public static java.util.List<String> collectRegions(Context c) {
        String s = c.getSharedPreferences("settings", Context.MODE_PRIVATE)
                .getString("collect_regions", "cn,jp,en");
        java.util.List<String> out = new java.util.ArrayList<>();
        for (String x : String.valueOf(s).split(",")) {
            x = x.trim().toLowerCase();
            if (x.equals("cn") || x.equals("jp") || x.equals("en")) {
                if (!out.contains(x)) out.add(x);
            }
        }
        if (out.isEmpty()) out.add(c.getSharedPreferences("settings", Context.MODE_PRIVATE)
                .getString("region", "cn"));
        return out;
    }

    public static String collectRegionsCsv(Context c) {
        StringBuilder sb = new StringBuilder();
        for (String r : collectRegions(c)) { if (sb.length() > 0) sb.append(","); sb.append(r); }
        return sb.toString();
    }

    /** 非当前区服的最小抓取间隔（分级调度） */
    public static final long COOL_MS = 15 * 60_000L;

    /** 按需抓取列表：当前区服每次都要；其它勾选区服 15 分钟内抓过就跳过 */
    public static String dueRegionsCsv(Context c) {
        SharedPreferences sp = c.getSharedPreferences("settings", Context.MODE_PRIVATE);
        String cur = sp.getString("region", "cn");
        long now = System.currentTimeMillis();
        StringBuilder sb = new StringBuilder();
        for (String r : collectRegions(c)) {
            boolean due = r.equals(cur);
            if (!due) {
                long last = sp.getLong("last_collect_" + r, 0L);
                if (last <= 0L || now - last >= COOL_MS) due = true;
            }
            if (due) { if (sb.length() > 0) sb.append(","); sb.append(r); }
        }
        if (sb.length() == 0) sb.append(cur);
        return sb.toString();
    }

    /** 除当前区服外的按需列表（用于启动时“先当前后其它”） */
    public static String otherDueRegionsCsv(Context c, String current) {
        SharedPreferences sp = c.getSharedPreferences("settings", Context.MODE_PRIVATE);
        long now = System.currentTimeMillis();
        StringBuilder sb = new StringBuilder();
        for (String r : collectRegions(c)) {
            if (r.equals(current)) continue;
            long last = sp.getLong("last_collect_" + r, 0L);
            if (last <= 0L || now - last >= COOL_MS) {
                if (sb.length() > 0) sb.append(",");
                sb.append(r);
            }
        }
        return sb.toString();
    }

    public static void markCollected(Context c, String csv) {
        long now = System.currentTimeMillis();
        SharedPreferences.Editor e = c.getSharedPreferences("settings", Context.MODE_PRIVATE).edit();
        for (String r : String.valueOf(csv).split(",")) {
            r = r.trim().toLowerCase();
            if (r.equals("cn") || r.equals("jp") || r.equals("en")) e.putLong("last_collect_" + r, now);
        }
        e.apply();
    }

    public static boolean tryStart() { return collecting.compareAndSet(false, true); }

    public static void finish() { collecting.set(false); }

    public static boolean canExact(Context c) {
        try {
            if (Build.VERSION.SDK_INT >= 31) {
                android.app.AlarmManager am = (android.app.AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
                return am == null || am.canScheduleExactAlarms();
            }
        } catch (Throwable ignored) { }
        return true;
    }
    public static volatile String lastOk = null;
    private PowerManager.WakeLock holdLock;
    private static final java.util.concurrent.atomic.AtomicBoolean collecting =
            new java.util.concurrent.atomic.AtomicBoolean(false);

    @Override public void onCreate() {
        super.onCreate();
        running = true;
        SLog.log(this, "service onCreate");
        I18n.init(this);

        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager nm = getSystemService(NotificationManager.class);
            NotificationChannel ch = new NotificationChannel(
                    "collect", I18n.t("榜线后台抓取"), NotificationManager.IMPORTANCE_MIN);
            nm.createNotificationChannel(ch);
        }
        startForeground(1, buildNotif(I18n.t("后台抓取中…")));
    }

    private Notification buildNotif(String text) {
        Notification.Builder nb = (Build.VERSION.SDK_INT >= 26)
                ? new Notification.Builder(this, "collect") : new Notification.Builder(this);
        nb.setContentTitle(I18n.t("Fesekai · 榜线抓取")).setContentText(text)
                .setSmallIcon(R.mipmap.ic_launcher).setOngoing(true);
        return nb.build();
    }

    private void updateNotif(String text) {
        try {
            NotificationManager nm = getSystemService(NotificationManager.class);
            nm.notify(1, buildNotif(text));
        } catch (Throwable ignored) { }
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        SLog.log(this, "onStartCommand action=" + (intent == null ? "null" : intent.getAction()));
        if (intent != null && ACTION_TICK.equals(intent.getAction())) collectNow();
        scheduleNext();
        return START_STICKY;
    }

    private void collectNow() {
        if (Device.wifiOnlyBlocked(this)) {
            SLog.log(this, "skip: wifi only");
            return;
        }
        if (!tryStart()) {
            SLog.log(this, "skip: previous collect still running");
            return;
        }
        final SharedPreferences sp = getSharedPreferences("settings", MODE_PRIVATE);
        final String regionsCsv = dueRegionsCsv(this);
        new Thread(() -> {
            PowerManager.WakeLock wl = null;
            try {
                PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
                wl = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "pjskt:collect");
                wl.acquire(600000);
                SLog.log(this, "collect start regions=" + regionsCsv);
                String res = String.valueOf(Python.getInstance().getModule("app_main").callAttr("collect_multi", regionsCsv));
                SLog.log(this, "collect ok: " + res);
                if (res.contains("samples=")) {
                    markCollected(this, regionsCsv);
                    try { TargetNotifier.check(this, regionsCsv); } catch (Throwable ignored) { }
                    String hh = new java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.getDefault())
                            .format(new java.util.Date());
                    hh = hh + " (" + Tz.deviceLabel() + ")";
                    lastOk = hh;
                    try { sp.edit().putLong("last_ok", System.currentTimeMillis()).apply(); } catch (Throwable ignored) { }
                    updateNotif(I18n.t("上次成功 ") + hh);
                } else {
                    updateNotif(I18n.t("上次尝试 ") + new java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.getDefault())
                            .format(new java.util.Date()) + I18n.t(" · 失败"));
                }
            } catch (Throwable t) {
                SLog.log(this, "collect FAIL: " + t);
            } finally {
                finish();
                try { if (wl != null) wl.release(); } catch (Throwable ignored) { }
            }
        }).start();
    }

    private void scheduleNext() {
        SharedPreferences sp = getSharedPreferences("settings", MODE_PRIVATE);
        long mins = Math.max(1, sp.getInt("interval", 5));
        long step = mins * 60_000L;
        long nowMs = System.currentTimeMillis();
        long at = (nowMs / step + 1) * step;   // 对齐到整 5 / 整 10 分（每分钟档即下一分钟）
        AlarmManager am = (AlarmManager) getSystemService(ALARM_SERVICE);
        PendingIntent pi = PendingIntent.getBroadcast(this, 42,
                new Intent(this, CollectReceiver.class).setAction(ACTION_TICK),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        boolean ign = false;
        try {
            android.os.PowerManager pm = (android.os.PowerManager) getSystemService(POWER_SERVICE);
            ign = pm != null && pm.isIgnoringBatteryOptimizations(getPackageName());
        } catch (Throwable ignored) { }
        try {
            // setAlarmClock：用户可见闹钟，Doze / 后台也准点唤醒（状态栏会有 ⏰ 图标）
            PendingIntent show = PendingIntent.getActivity(this, 43,
                    new Intent(this, MainActivity.class),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            am.setAlarmClock(new AlarmManager.AlarmClockInfo(at, show), pi);
            SLog.log(this, "schedule next in " + mins + " min (alarmClock, ignBatOpt=" + ign + ")");
        } catch (Throwable t) {
            SLog.log(this, "setAlarmClock failed: " + t + " (ignBatOpt=" + ign + ")");
            try {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi);
            } catch (Throwable t2) {
                am.set(AlarmManager.RTC_WAKEUP, at, pi);
            }
        }
    }

    @Override public void onTimeout(int startId, int fgsType) {
        SLog.log(this, "service onTimeout (fgs limit) -> stopSelf");
        stopSelf();
    }

    @Override public IBinder onBind(Intent i) { return null; }
    @Override public void onDestroy() {
        running = false;
        try { if (holdLock != null && holdLock.isHeld()) holdLock.release(); } catch (Throwable ignored) { }
        SLog.log(this, "service onDestroy (wakelock released)");
        super.onDestroy();
    }
}
