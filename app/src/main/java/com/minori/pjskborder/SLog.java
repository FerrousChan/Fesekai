package com.minori.pjskborder;

import android.content.Context;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

public class SLog {
    public static synchronized void log(Context c, String msg) {
        try {
            File f = new File(c.getFilesDir(), "collect.log");
            String all = "";
            if (f.exists() && f.length() < 120_000) {
                FileInputStream in = new FileInputStream(f);
                byte[] b = new byte[(int) f.length()];
                int n = in.read(b);
                in.close();
                if (n > 0) all = new String(b, 0, n, StandardCharsets.UTF_8);
            }
            String line = new SimpleDateFormat("MM-dd HH:mm:ss", Locale.getDefault()).format(new Date())
                    + "  " + msg + "\n";
            all = all + line;
            if (all.length() > 60000) all = all.substring(all.length() - 60000);
            FileOutputStream out = new FileOutputStream(f, false);
            out.write(all.getBytes(StandardCharsets.UTF_8));
            out.close();
        } catch (Throwable ignored) { }
    }

    public static String read(Context c) {
        try {
            File f = new File(c.getFilesDir(), "collect.log");
            if (!f.exists()) return I18n.t("(暂无日志)");
            FileInputStream in = new FileInputStream(f);
            byte[] b = new byte[(int) f.length()];
            int n = in.read(b);
            in.close();
            return new String(b, 0, Math.max(0, n), StandardCharsets.UTF_8);
        } catch (Throwable t) {
            return I18n.t("读取失败: ") + t;
        }
    }
}
