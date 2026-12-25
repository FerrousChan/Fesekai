package com.minori.pjskborder;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.pm.PackageInfo;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.List;

/** 更新日志：assets/changelog(. / _ja / _en).txt，每行 版本|日期|要点1|要点2... */
public class Changelog {
    public static class Entry {
        public String ver, date;
        public List<String> notes = new ArrayList<>();
    }

    public static int localVersionCode(Context c) {
        try {
            PackageInfo pi = c.getPackageManager().getPackageInfo(c.getPackageName(), 0);
            return (int) (pi.getLongVersionCode() & 0xFFFFFFFFL);
        } catch (Throwable t) { return 0; }
    }

    public static String localVersionName(Context c) {
        try {
            return c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName;
        } catch (Throwable t) { return ""; }
    }

    public static List<Entry> load(Context c) {
        List<Entry> out = new ArrayList<>();
        String f = "zh".equals(I18n.lang) ? "changelog.txt"
                : ("ja".equals(I18n.lang) ? "changelog_ja.txt" : "changelog_en.txt");
        try (InputStream in = c.getAssets().open(f)) {
            BufferedReader br = new BufferedReader(new InputStreamReader(in, "UTF-8"));
            String ln;
            while ((ln = br.readLine()) != null) {
                ln = ln.trim();
                if (ln.isEmpty() || ln.startsWith("#")) continue;
                String[] p = ln.split("\\|");
                if (p.length < 3) continue;
                Entry e = new Entry();
                e.ver = p[0].trim();
                e.date = p[1].trim();
                for (int i = 2; i < p.length; i++) {
                    String n = p[i].trim();
                    if (!n.isEmpty()) e.notes.add(n);
                }
                out.add(e);
            }
            br.close();
        } catch (Throwable ignored) { }
        return out;
    }

    public static String format(Context c, List<Entry> es) {
        String cur = localVersionName(c);
        StringBuilder sb = new StringBuilder();
        for (Entry e : es) {
            sb.append("v").append(e.ver).append("    ").append(e.date);
            if (e.ver.equals(cur)) sb.append("    ").append(I18n.t("当前"));
            sb.append("\n");
            for (String n : e.notes) sb.append("  · ").append(n).append("\n");
            sb.append("\n");
        }
        return sb.toString().trim();
    }

    public static void showAll(Activity a) {
        String txt = format(a, load(a));
        if (txt.isEmpty()) txt = I18n.t("（暂无）");
        showDialog(a, I18n.t("更新日志"), txt);
    }

    public static void showFor(Activity a, String ver, String title) {
        List<Entry> sel = new ArrayList<>();
        for (Entry e : load(a)) if (ver != null && e.ver.equals(ver)) sel.add(e);
        if (sel.isEmpty()) return;
        showDialog(a, title, format(a, sel));
    }

    private static void showDialog(Activity a, String title, String text) {
        TextView tv = new TextView(a);
        tv.setText(text);
        tv.setTextSize(14);
        tv.setTextColor(0xFFE6EDF7);
        tv.setTextIsSelectable(true);
        tv.setLineSpacing(6f, 1.1f);
        int pad = (int) (16 * a.getResources().getDisplayMetrics().density + 0.5f);
        tv.setPadding(pad, pad / 2, pad, pad / 2);
        ScrollView sv = new ScrollView(a);
        sv.addView(tv);
        new AlertDialog.Builder(a).setTitle(title).setView(sv)
                .setPositiveButton(I18n.t("关闭"), null).show();
    }
}
