package com.minori.pjskborder;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;

public class SettingsActivity extends Activity {
    private String myLang;
    SharedPreferences sp;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        sp = getSharedPreferences("settings", MODE_PRIVATE);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(0xFF101a2b);
        root.setPadding(32, 32, 32, 32);

        TextView title = new TextView(this);
        title.setText(I18n.t("设置"));
        title.setTextColor(0xFFdfe6f2);
        title.setTextSize(24);
        root.addView(title);

        final String[] langCodes = {"zh", "ja", "en"};
        final String[] langNames = {"简体中文", "日本語", "English"};
        String curLang = sp.getString("lang", "zh");
        String curName = "简体中文";
        for (int i = 0; i < 3; i++) if (langCodes[i].equals(curLang)) curName = langNames[i];
        addRow(root, I18n.t("语言"), curName, v ->
                new AlertDialog.Builder(this).setTitle(I18n.t("语言"))
                        .setItems(langNames, (d, i) -> {
                            sp.edit().putString("lang", langCodes[i]).apply();
                            recreate();
                        }).show());

        // 默认区服
        addRow(root, I18n.t("默认区服"), sp.getString("region", "cn").toUpperCase(), v ->
                new AlertDialog.Builder(this).setTitle(I18n.t("默认区服"))
                        .setItems(new String[]{"CN", "JP", "EN"}, (d, i) -> {
                            String r = new String[]{"cn", "jp", "en"}[i];
                            sp.edit().putString("region", r).apply();
                            recreate();
                        }).show());


        // 抓取设置（合并：抓取区服 / 抓取间隔 / 不自动抓取 / 仅 Wi-Fi）
        {
            String cr = sp.getString("collect_regions", "cn,jp,en");
            StringBuilder cru = new StringBuilder();
            for (String x : cr.split(",")) {
                x = x.trim().toUpperCase();
                if (x.isEmpty()) continue;
                if (cru.length() > 0) cru.append("/");
                cru.append(x);
            }
            String sum = (cru.length() == 0 ? "CN" : cru.toString())
                    + " · " + sp.getInt("interval", 5) + I18n.t(" 分钟")
                    + (sp.getBoolean("wifi", false) ? " · Wi-Fi" : "")
                    + (sp.getBoolean("noauto", false) ? " · " + I18n.t("不自动抓取") : "");
            addRow(root, I18n.t("抓取设置"), sum, v -> showFetchSettingsDialog());
        }

        addRow(root, I18n.t("导入数据"), I18n.t("群里 /getjpcache 下载的 cache_jp.json → 在这里选它导入"), v -> {
            new AlertDialog.Builder(this).setTitle(I18n.t("导入数据 · 用法"))
                    .setMessage(I18n.t("1) 在含有 亚铁酱(1271880)的Minori Bot 的群里发送 /getjpcache（或 /getcncache、/getencache）\n")
                            + I18n.t("2) bot 会把 cache_jp.json 发到群里\n")
                            + I18n.t("3) 下载到手机后，回到这里 → 选择该文件 → 导入\n")
                            + I18n.t("（导入会覆盖本地该区服的数据；这三个指令只有该 bot 有）"))
                    .setPositiveButton(I18n.t("选择文件"), (d, w) -> {
                        try {
                            Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                            i.setType("*/*");
                            i.addCategory(Intent.CATEGORY_OPENABLE);
                            startActivityForResult(Intent.createChooser(i, I18n.t("选择 cache_*.json")), 501);
                        } catch (Throwable t) {
                            Toast.makeText(this, I18n.t("打不开文件选择器: ") + t, Toast.LENGTH_LONG).show();
                        }
                    })
                    .setNegativeButton(I18n.t("取消"), null).show();
        });

        addRow(root, I18n.t("清除本地数据"), I18n.t("图片 / 已结束活动的数据"), v -> showClearDialog());

        addRow(root, I18n.t("闹钟和提醒"), CollectService.canExact(this) ? I18n.t("已允许") : I18n.t("未允许（点此开启）"), v -> {
            try {
                if (android.os.Build.VERSION.SDK_INT >= 31) {
                    startActivity(new Intent(android.provider.Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,
                            android.net.Uri.parse("package:" + getPackageName())));
                } else {
                    Toast.makeText(this, "Android 12 以下无需设置", Toast.LENGTH_SHORT).show();
                }
            } catch (Throwable t) {
                try { startActivity(new Intent(android.provider.Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM)); }
                catch (Throwable ignored) { }
            }
        });

        addRow(root, I18n.t("忽略电池优化"), I18n.t("让后台抓取不被系统冻结"), v -> {
            try {
                Intent it = new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS);
                it.setData(android.net.Uri.parse("package:" + getPackageName()));
                startActivity(it);
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
            } catch (Throwable t) {
                try {
                    startActivity(new Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
                } catch (Throwable ignored) { }
            }
        });

        addRow(root, I18n.t("抓取日志"), I18n.t("看后台抓取记录（最近几百行）"), v -> {
            String txt = SLog.read(this);
            if (txt.length() > 4000) txt = txt.substring(txt.length() - 4000);
            android.widget.TextView tv = new android.widget.TextView(this);
            tv.setText(txt);
            tv.setTextSize(11);
            tv.setPadding(40, 30, 40, 30);
            android.widget.ScrollView sv = new android.widget.ScrollView(this);
            sv.addView(tv);
            new AlertDialog.Builder(this).setTitle(I18n.t("抓取日志")).setView(sv)
                    .setPositiveButton(I18n.t("好"), null).show();
        });

        addRow(root, I18n.t("帮助 FAQ"), I18n.t("常见问题 / 使用说明"), v -> {
            startActivity(new Intent(this, HelpActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });

        addRow(root, I18n.t("关于"), I18n.t("版本 · 开发者 · 数据源"), v -> {
            startActivity(new Intent(this, AboutActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });

        android.widget.ScrollView sc = new android.widget.ScrollView(this);
        sc.addView(root);
        setContentView(sc);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
    }

    interface Cb { void on(android.view.View v); }

    private void addRow(LinearLayout root, String k, String v, Cb cb) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.VERTICAL);
        row.setPadding(0, 22, 0, 22);
        TextView tv = new TextView(this);
        tv.setText(k);
        tv.setTextColor(0xFFdfe6f2);
        tv.setTextSize(16);
        row.addView(tv);
        TextView tv2 = new TextView(this);
        tv2.setText(v);
        tv2.setTextColor(0xFF8a95a8);
        tv2.setTextSize(13);
        tv2.setPadding(0, 4, 0, 0);
        row.addView(tv2);
        row.setOnClickListener(vw -> cb.on(vw));
        Fx.press(row);
        root.addView(row);
    }

    private void addSwitch(LinearLayout root, String k, String sub, String key, boolean def) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, 26, 0, 26);
        row.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        TextView tv = new TextView(this);
        tv.setText(k);
        tv.setTextColor(0xFFdfe6f2);
        tv.setTextSize(16);
        col.addView(tv);
        if (sub != null && !sub.isEmpty()) {
            TextView tv2 = new TextView(this);
            tv2.setText(sub);
            tv2.setTextColor(0xFF8a95a8);
            tv2.setTextSize(12);
            tv2.setPadding(0, 4, 0, 0);
            col.addView(tv2);
        }
        row.addView(col);
        Switch sw = new Switch(this);
        sw.setChecked(sp.getBoolean(key, def));
        sw.setOnCheckedChangeListener((btn, on) -> {
            sp.edit().putBoolean(key, on).apply();
            if ("noauto".equals(key) && !on && Device.isHuawei()) {
                Toast.makeText(this, I18n.t("部分机型（如华为）后台可能被系统冻结，可开「不自动抓取」改为仅前台抓取。"),
                        Toast.LENGTH_LONG).show();
            }
        });
        row.addView(sw);
        root.addView(row);
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req != 501 || res != RESULT_OK || data == null || data.getData() == null) return;
        try {
            java.io.InputStream in = getContentResolver().openInputStream(data.getData());
            java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
            byte[] b = new byte[65536];
            int n;
            while ((n = in.read(b)) > 0) bo.write(b, 0, n);
            in.close();
            String txt = new String(bo.toByteArray(), "UTF-8");
            org.json.JSONObject j = new org.json.JSONObject(txt);
            String rg = j.optString("region", "").toLowerCase();
            if (!rg.equals("cn") && !rg.equals("jp") && !rg.equals("en")) {
                String nm = String.valueOf(data.getData().getLastPathSegment());
                if (nm.contains("jp")) rg = "jp";
                else if (nm.contains("en")) rg = "en";
                else rg = "cn";
            }
            File dir = new File(getFilesDir(), "pjsk");
            dir.mkdirs();
            File out = new File(dir, "cache_" + rg + ".json");
            java.io.FileOutputStream fo = new java.io.FileOutputStream(out);
            fo.write(txt.getBytes("UTF-8"));
            fo.close();
            int ns = j.optJSONArray("samples") == null ? 0 : j.optJSONArray("samples").length();
            Toast.makeText(this, I18n.t("已导入 cache_") + rg + ".json（samples=" + ns + "）", Toast.LENGTH_LONG).show();
        } catch (Throwable t) {
            Toast.makeText(this, I18n.t("导入失败: ") + t, Toast.LENGTH_LONG).show();
        }
    }

    /** 只读文件头 n 字节（避免整份大 json 解析卡 UI） */
    private static String readHead(File f, int n) {
        try (java.io.FileInputStream in = new java.io.FileInputStream(f)) {
            byte[] buf = new byte[n];
            int got = in.read(buf);
            if (got <= 0) return "";
            return new String(buf, 0, got, "UTF-8");
        } catch (Throwable t) {
            return "";
        }
    }

    private static String headVal(String head, String key) {
        try {
            java.util.regex.Matcher m = java.util.regex.Pattern
                    .compile("\"" + key + "\"\\s*:\\s*\"?([^\",}\\s]+)\"?")
                    .matcher(head);
            if (m.find()) return m.group(1);
        } catch (Throwable ignored) { }
        return "";
    }

    /** name 可能含中文/空格/逗号：截取 "name":"..." */
    private static String headName(String head) {
        try {
            java.util.regex.Matcher m = java.util.regex.Pattern
                    .compile("\"name\"\\s*:\\s*\"([^\"]*)\"").matcher(head);
            if (m.find()) return m.group(1);
        } catch (Throwable ignored) { }
        return "";
    }

    private void showFetchSettingsDialog() {
        final float d = getResources().getDisplayMetrics().density;
        final SharedPreferences sp2 = getSharedPreferences("settings", MODE_PRIVATE);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding((int) (20 * d), (int) (10 * d), (int) (20 * d), (int) (6 * d));

        TextView lab1 = new TextView(this);
        lab1.setText(I18n.t("抓取区服"));
        lab1.setTextColor(0xFF8A95A8);
        lab1.setTextSize(12);
        box.addView(lab1);

        LinearLayout rowR = new LinearLayout(this);
        rowR.setOrientation(LinearLayout.HORIZONTAL);
        String[] codes = {"cn", "jp", "en"};
        final android.widget.CheckBox[] cbs = new android.widget.CheckBox[3];
        String curRegions = sp2.getString("collect_regions", "cn,jp,en");
        for (int i = 0; i < 3; i++) {
            android.widget.CheckBox cb = new android.widget.CheckBox(this);
            cb.setText(codes[i].toUpperCase());
            cb.setTextColor(0xFFDFE6F2);
            cb.setChecked(curRegions.contains(codes[i]));
            cbs[i] = cb;
            rowR.addView(cb, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        }
        box.addView(rowR);

        TextView lab2 = new TextView(this);
        lab2.setText(I18n.t("抓取间隔"));
        lab2.setTextColor(0xFF8A95A8);
        lab2.setTextSize(12);
        lab2.setPadding(0, (int) (10 * d), 0, 0);
        box.addView(lab2);

        android.widget.RadioGroup rg = new android.widget.RadioGroup(this);
        String[] minsLabel = {"1 分钟", "5 分钟", "10 分钟"};
        final int[] minsVal = {1, 5, 10};
        int curInt = sp2.getInt("interval", 5);
        for (int i = 0; i < 3; i++) {
            android.widget.RadioButton rb = new android.widget.RadioButton(this);
            rb.setText(I18n.t(minsLabel[i]));
            rb.setTextColor(0xFFDFE6F2);
            rb.setId(2000 + i);
            if (minsVal[i] == curInt) rb.setChecked(true);
            rg.addView(rb);
        }
        box.addView(rg);

        final android.widget.CheckBox cbNo = new android.widget.CheckBox(this);
        cbNo.setText(I18n.t("不自动抓取"));
        cbNo.setTextColor(0xFFDFE6F2);
        cbNo.setChecked(sp2.getBoolean("noauto", false));
        box.addView(cbNo);
        if (Device.isHuawei()) {
            TextView hintNo = new TextView(this);
            hintNo.setText(I18n.t("华为等机型后台可能被系统冻结 → 打开此项改为仅前台抓取"));
            hintNo.setTextColor(0xFF8A95A8);
            hintNo.setTextSize(11);
            hintNo.setPadding((int) (26 * d), 0, 0, (int) (6 * d));
            box.addView(hintNo);
        }

        final android.widget.CheckBox cbWifi = new android.widget.CheckBox(this);
        cbWifi.setText(I18n.t("仅 Wi-Fi 下抓取"));
        cbWifi.setTextColor(0xFFDFE6F2);
        cbWifi.setChecked(sp2.getBoolean("wifi", false));
        box.addView(cbWifi);

        android.widget.ScrollView sv = new android.widget.ScrollView(this);
        sv.addView(box);
        new AlertDialog.Builder(this).setTitle(I18n.t("抓取设置")).setView(sv)
                .setPositiveButton(I18n.t("保存"), (dg, w) -> {
                    StringBuilder sb = new StringBuilder();
                    for (int i = 0; i < 3; i++) {
                        if (cbs[i].isChecked()) { if (sb.length() > 0) sb.append(","); sb.append(codes[i]); }
                    }
                    if (sb.length() == 0) sb.append(sp2.getString("region", "cn"));
                    int iv = 5;
                    int cid = rg.getCheckedRadioButtonId();
                    for (int i = 0; i < 3; i++) if (cid == 2000 + i) iv = minsVal[i];
                    sp2.edit().putString("collect_regions", sb.toString())
                            .putInt("interval", iv)
                            .putBoolean("noauto", cbNo.isChecked())
                            .putBoolean("wifi", cbWifi.isChecked()).apply();
                    recreate();
                })
                .setNegativeButton(I18n.t("取消"), null).show();
    }

    private static String fmtSize(long bytes) {
        if (bytes >= 1024L * 1024 * 1024) return String.format(java.util.Locale.US, "%.2f GB", bytes / 1073741824.0);
        if (bytes >= 1024L * 1024) return String.format(java.util.Locale.US, "%.1f MB", bytes / 1048576.0);
        if (bytes >= 1024L) return String.format(java.util.Locale.US, "%.0f KB", bytes / 1024.0);
        return bytes + " B";
    }

    private void showClearDialog() {
        final float d = getResources().getDisplayMetrics().density;
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding((int) (20 * d), (int) (12 * d), (int) (20 * d), (int) (8 * d));

        final File pdir = new File(getFilesDir(), "pjsk");
        File[] pfs = pdir.listFiles();

        // 图片统计（只统计可删除的 *.png）
        int pngCnt = 0; long pngBytes = 0;
        if (pfs != null) {
            for (File f : pfs) {
                if (f.isFile() && f.getName().endsWith(".png")) { pngCnt++; pngBytes += f.length(); }
            }
        }
        android.widget.CheckBox cbImg = null;
        if (pngCnt > 0) {
            cbImg = new android.widget.CheckBox(this);
            cbImg.setText(I18n.t("图片 *.png") + "  (" + pngCnt + " · " + fmtSize(pngBytes) + ")");
            cbImg.setTextColor(0xFFDFE6F2);
            cbImg.setChecked(true);
            box.addView(cbImg);
        }

        final TextView head = new TextView(this);
        head.setTextColor(0xFF9FC4FF);
        head.setTextSize(14);
        head.setPadding(0, (int) (8 * d), 0, (int) (8 * d));
        box.addView(head);

        final LinearLayout list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        list.setVisibility(View.GONE);
        box.addView(list);

        final java.util.ArrayList<File> files = new java.util.ArrayList<>();
        final java.util.ArrayList<android.widget.CheckBox> cbs = new java.util.ArrayList<>();
        long dataBytes = 0;
        File adir = new File(getFilesDir(), "pjsk/archive");
        File[] afs = adir.listFiles();
        if (afs != null) {
            java.util.Arrays.sort(afs, (a, b) -> a.getName().compareTo(b.getName()));
            for (File f : afs) {
                if (!f.getName().endsWith(".json")) continue;
                String label = f.getName();
                try {
                    String hdTxt = readHead(f, 8192);
                    String rgName = headVal(hdTxt, "region");
                    String eid = headVal(hdTxt, "event_id");
                    String nm = headName(hdTxt);
                    String arch = headVal(hdTxt, "archived");
                    if (!eid.isEmpty() || !nm.isEmpty()) {
                        label = rgName.toUpperCase() + " #" + eid + " · " + nm
                                + (arch.isEmpty() ? "" : " · " + I18n.t("归档 ") + arch);
                    }
                } catch (Throwable ignored) { }
                label += "  (" + fmtSize(f.length()) + ")";
                android.widget.CheckBox cb = new android.widget.CheckBox(this);
                cb.setText(label); cb.setTextColor(0xFFCFDCF5); cb.setTextSize(13);
                files.add(f); cbs.add(cb); list.addView(cb);
                dataBytes += f.length();
            }
        }
        if (pfs != null) {
            for (File f : pfs) {
                String nm = f.getName();
                if (!(nm.startsWith("cache_") && nm.endsWith(".json"))) continue;
                try {
                    String hdTxt = readHead(f, 4096);
                    long endAt = 0;
                    String ev = headVal(hdTxt, "end_at");
                    if (!ev.isEmpty()) endAt = Long.parseLong(ev);
                    if (endAt > 0 && endAt < System.currentTimeMillis()) {
                        android.widget.CheckBox cb = new android.widget.CheckBox(this);
                        cb.setText(nm + " · " + I18n.t("已结束") + "  (" + fmtSize(f.length()) + ")");
                        cb.setTextColor(0xFFCFDCF5); cb.setTextSize(13);
                        files.add(f); cbs.add(cb); list.addView(cb);
                        dataBytes += f.length();
                    }
                } catch (Throwable ignored) { }
            }
        }
        final String headBase = I18n.t("已结束活动的数据")
                + (files.isEmpty() ? "（无）" : "  (" + files.size() + " · " + fmtSize(dataBytes) + ")");
        head.setText(headBase + "   ▸");
        if (files.isEmpty()) {
            TextView none = new TextView(this);
            none.setText(I18n.t("（暂无已结束活动的数据）"));
            none.setTextColor(0xFF8A95A8); none.setTextSize(12);
            list.addView(none);
        }
        final android.widget.CheckBox cbImgF = cbImg;
        final long[] imgBytesRef = {pngBytes};
        head.setOnClickListener(vw -> {
            boolean show = list.getVisibility() != View.VISIBLE;
            list.setVisibility(show ? View.VISIBLE : View.GONE);
            head.setText(headBase + (show ? "   ▾" : "   ▸"));
        });

        android.widget.ScrollView sv = new android.widget.ScrollView(this);
        sv.addView(box);
        new AlertDialog.Builder(this).setTitle(I18n.t("清除数据（不可删分数数据）"))
                .setView(sv)
                .setPositiveButton(I18n.t("删除"), (dg, w) -> {
                    int nImg = 0, nData = 0;
                    long delImg = 0, delData = 0;
                    if (cbImgF != null && cbImgF.isChecked() && pfs != null) {
                        for (File f : pfs) {
                            if (!f.getName().endsWith(".png")) continue;
                            long sz = f.length();
                            if (f.delete()) { nImg++; delImg += sz; }
                        }
                    }
                    for (int k = 0; k < files.size(); k++) {
                        File f = files.get(k);
                        long sz = f.length();
                        if (cbs.get(k).isChecked() && f.delete()) { nData++; delData += sz; }
                    }
                    Toast.makeText(this, I18n.t("已删除 ") + nImg + I18n.t(" 张图片")
                            + " (" + fmtSize(delImg) + ")  +  " + nData + " " + I18n.t("个已结束数据")
                            + " (" + fmtSize(delData) + ")", Toast.LENGTH_SHORT).show();
                })
                .setNegativeButton(I18n.t("取消"), null).show();
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
