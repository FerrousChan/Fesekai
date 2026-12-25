package com.minori.pjskborder;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/** 显示时间统一带时区：按区服本地时间（CN UTC+8 / JP UTC+9 / EN 美西 UTC-8|-7） */
public class Tz {
    public static TimeZone tzFor(String region) {
        String r = region == null ? "" : region.toLowerCase();
        if (r.equals("jp")) return TimeZone.getTimeZone("GMT+9");
        if (r.equals("en")) return TimeZone.getTimeZone("America/Los_Angeles");
        return TimeZone.getTimeZone("GMT+8");
    }

    public static String labelFor(String region) {
        String r = region == null ? "" : region.toLowerCase();
        if (r.equals("cn")) return "UTC+8";
        if (r.equals("jp")) return "UTC+9";
        if (r.equals("en")) {
            int off = tzFor("en").getOffset(System.currentTimeMillis()) / 3600000;
            return "UTC" + (off >= 0 ? "+" : "") + off;
        }
        return "UTC+8";
    }

    public static String deviceLabel() {
        int off = TimeZone.getDefault().getOffset(System.currentTimeMillis()) / 3600000;
        return "UTC" + (off >= 0 ? "+" : "") + off;
    }

    /** 按区服时区格式化时间（不带后缀） */
    public static String fmt(String region, long ms, String pattern) {
        SimpleDateFormat f = new SimpleDateFormat(pattern, Locale.getDefault());
        f.setTimeZone(tzFor(region));
        return f.format(new Date(ms));
    }
}
