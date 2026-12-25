package com.minori.pjskborder;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.Build;

public class Device {
    public static boolean isWifi(Context c) {
        try {
            ConnectivityManager cm = (ConnectivityManager) c.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return true;
            Network n = cm.getActiveNetwork();
            if (n == null) return false;
            NetworkCapabilities nc = cm.getNetworkCapabilities(n);
            return nc != null && nc.hasTransport(NetworkCapabilities.TRANSPORT_WIFI);
        } catch (Throwable t) {
            return true;
        }
    }

    /** 设置开了「仅 Wi-Fi 下抓取」且当前不是 Wi-Fi → 应该跳过采集 */
    public static boolean wifiOnlyBlocked(Context c) {
        try {
            boolean wifiOnly = c.getSharedPreferences("settings", Context.MODE_PRIVATE).getBoolean("wifi", false);
            return wifiOnly && !isWifi(c);
        } catch (Throwable t) {
            return false;
        }
    }

    public static boolean isHuawei() {
        try {
            String m = (Build.MANUFACTURER + " " + Build.BRAND).toUpperCase();
            return m.contains("HUAWEI") || m.contains("HONOR");
        } catch (Throwable t) {
            return false;
        }
    }
}
