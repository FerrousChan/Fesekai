package com.minori.pjskborder;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.PopupWindow;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;

public class MainActivity extends Activity {
    private String myLang;
    TextView tvStatus, btnRegion;
    android.widget.ProgressBar pb;
    Python py;
    volatile boolean ready = false;
    volatile String region = "cn";

    private final String[] RANKS = {"1", "10", "20", "30", "40", "50", "100", "200", "300", "400", "500",
            "1000", "1500", "2000", "3000", "4000", "5000", "10000", "30000", "100000", I18n.t("自定义…")};

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        final Thread.UncaughtExceptionHandler _def = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {
            try {
                java.io.FileWriter fw = new java.io.FileWriter(new File(getFilesDir(), "crash.txt"));
                fw.write(android.util.Log.getStackTraceString(e));
                fw.close();
            } catch (Throwable ignored) { }
            if (_def != null) _def.uncaughtException(t, e);
        });
        setContentView(R.layout.activity_main);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);

        // 气泡背景层（覆盖在最上，不拦截触摸）
        try {
            android.view.ViewGroup content = findViewById(android.R.id.content);
            BubbleView bub = new BubbleView(this);
            BubbleView bub2 = bub;
            content.addView(bub2, new android.view.ViewGroup.LayoutParams(
                    android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                    android.view.ViewGroup.LayoutParams.MATCH_PARENT));
        } catch (Throwable ignored) { }

        View bannerV = findViewById(R.id.banner);
        if (bannerV != null) {
            bannerV.setOnClickListener(v -> onBannerClick());
        }
        // Android 13+ 通知权限
        try {
            if (android.os.Build.VERSION.SDK_INT >= 33 &&
                    checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                            != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 1001);
            }
        } catch (Throwable ignored) { }
        // 首次打开：自动抓取要求说明（只弹一次）
        try {
            SharedPreferences spO = getSharedPreferences("settings", MODE_PRIVATE);
            if (!spO.getBoolean("onboard", false)) {
                spO.edit().putBoolean("onboard", true).apply();
                new AlertDialog.Builder(this).setTitle(I18n.t("自动抓取"))
                        .setMessage(I18n.t("自动抓取需要：① 允许通知 ② 忽略电池优化 ③ 允许自启动/后台活动（部分机型如华为后台仍会被冻结，可在设置里开「不自动抓取」改为仅前台抓取）") + "\n\n" + I18n.t("部分机型（如华为）后台可能被系统冻结，可开「不自动抓取」改为仅前台抓取。") + "\n\n" + I18n.t("首次使用可在「设置→导入数据」或榜线页顶栏的「导入数据」里，导入群里 bot 发来的 cache_*.json 数据文件（App 预装的数据可能已落后）。"))
                        .setPositiveButton(I18n.t("去设置"), (d, w) -> showSettings())
                        .setNegativeButton(I18n.t("知道了"), null).show();
            }
        } catch (Throwable ignored) { }
        checkBanner();

        tvStatus = findViewById(R.id.tv_status);
        pb = findViewById(R.id.pb_loading);
        if (pb != null) pb.setVisibility(View.VISIBLE);
        btnRegion = findViewById(R.id.btn_region);
        btnRegion.setOnClickListener(v -> showRegionPopup());

        findViewById(R.id.btn_border).setOnClickListener(v -> openWebUi());
        findViewById(R.id.btn_predict).setOnClickListener(v -> doPredict());
        findViewById(R.id.btn_speed).setOnClickListener(v -> openData("speed", 0));
        findViewById(R.id.btn_track).setOnClickListener(v -> openData("track", 0));
        findViewById(R.id.btn_sk).setOnClickListener(v -> doSk());
        findViewById(R.id.btn_day).setOnClickListener(v -> openData("day", 0));
        findViewById(R.id.tools_plan).setOnClickListener(v -> doPlan());
        findViewById(R.id.tools_station).setOnClickListener(v ->
                new AlertDialog.Builder(this).setTitle(I18n.t("车站"))
                        .setItems(new String[]{"CN", "JP"}, (d, i) ->
                                openUrl(i == 0 ? "https://preview-pjsk-zh.mid.red/#/" : "https://pjsk.mid.red/#/"))
                        .show());
        findViewById(R.id.tools_haruki).setOnClickListener(v -> openUrl("https://haruki.seiunx.com/"));
        Fx.press(findViewById(R.id.tools_station));
        Fx.press(findViewById(R.id.tools_haruki));
        findViewById(R.id.tools_sign).setOnClickListener(v -> {
            startActivity(new Intent(this, SignActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        Fx.press(findViewById(R.id.tools_sign));
        findViewById(R.id.tools_profile).setOnClickListener(v -> {
            startActivity(new Intent(this, ProfileActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        Fx.press(findViewById(R.id.tools_profile));
        findViewById(R.id.tools_redeem).setOnClickListener(v -> showRedeem());
        Fx.press(findViewById(R.id.tools_redeem));
        findViewById(R.id.tools_24).setOnClickListener(v -> {
            startActivity(new Intent(this, Game24Activity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        Fx.press(findViewById(R.id.tools_24));
        findViewById(R.id.tools_memory).setOnClickListener(v -> {
            startActivity(new Intent(this, MemoryActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        Fx.press(findViewById(R.id.tools_memory));
        findViewById(R.id.tools_gacha).setOnClickListener(v -> {
            startActivity(new Intent(this, GachaActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        Fx.press(findViewById(R.id.tools_gacha));
        findViewById(R.id.tools_shop).setOnClickListener(v -> {
            startActivity(new Intent(this, ShopActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        Fx.press(findViewById(R.id.tools_shop));
        findViewById(R.id.tools_scratch).setOnClickListener(v -> {
            startActivity(new Intent(this, LotteryHubActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        Fx.press(findViewById(R.id.tools_scratch));
        Fx.press(findViewById(R.id.tools_plan));
        findViewById(R.id.btn_settings).setOnClickListener(v -> showSettings());

        // 底部栏 tab
        final View pageHome = findViewById(R.id.page_home);
        final View pageTools = findViewById(R.id.page_tools);
        final android.widget.ImageView icoHome = findViewById(R.id.ico_home);
        final android.widget.ImageView icoTools = findViewById(R.id.ico_tools);
        final TextView lblHome = findViewById(R.id.lbl_home);
        final TextView lblTools = findViewById(R.id.lbl_tools);
        View.OnClickListener tabClick = v -> {
            boolean home = v.getId() == R.id.tab_home;
            if (home) {
                pageTools.setVisibility(View.GONE);
                slideInView(pageHome, false);
            } else {
                pageHome.setVisibility(View.GONE);
                resetTools();
                View pt = pageTools;
                float d = getResources().getDisplayMetrics().density;
                pt.animate().cancel();
                pt.setVisibility(View.VISIBLE);
                pt.setAlpha(0f);
                pt.setTranslationX(28f * d);
                pt.animate().alpha(1f).translationX(0f).setDuration(200)
                        .setInterpolator(new android.view.animation.DecelerateInterpolator()).start();
            }
            int on = 0xFFEEF3FF, off = 0xFF7A869E;
            lblHome.setTextColor(home ? on : off);
            lblTools.setTextColor(home ? off : on);
            icoHome.setColorFilter(home ? on : off);
            icoTools.setColorFilter(home ? off : on);
        };
        findViewById(R.id.tab_home).setOnClickListener(tabClick);
        findViewById(R.id.tab_tools).setOnClickListener(tabClick);
        Fx.press(findViewById(R.id.tab_home));
        Fx.press(findViewById(R.id.tab_tools));
        // 工具箱两级：PJSK / 娱乐
        final View toolsRoot = findViewById(R.id.tools_root);
        final View toolsPjsk = findViewById(R.id.tools_pjsk_scroll);
        final View toolsEnt = findViewById(R.id.tools_ent_scroll);
        final View toolsOther = findViewById(R.id.tools_other_scroll);
        View.OnClickListener showSub = v -> {
            int id = v.getId();
            toolsRoot.setVisibility(View.GONE);
            toolsPjsk.setVisibility(View.GONE);
            toolsEnt.setVisibility(View.GONE);
            toolsOther.setVisibility(View.GONE);
            View target = id == R.id.tools_group_pjsk ? toolsPjsk
                    : (id == R.id.tools_group_ent ? toolsEnt : toolsOther);
            slideInView(target, true);
        };
        findViewById(R.id.tools_group_pjsk).setOnClickListener(showSub);
        findViewById(R.id.tools_group_ent).setOnClickListener(showSub);
        findViewById(R.id.tools_group_other).setOnClickListener(showSub);
        Fx.press(findViewById(R.id.tools_group_pjsk));
        Fx.press(findViewById(R.id.tools_group_ent));
        Fx.press(findViewById(R.id.tools_group_other));
        View.OnClickListener backTools = v -> {
            toolsPjsk.setVisibility(View.GONE);
            toolsEnt.setVisibility(View.GONE);
            toolsOther.setVisibility(View.GONE);
            slideInView(toolsRoot, false);
        };
        findViewById(R.id.tools_back_pjsk).setOnClickListener(backTools);
        findViewById(R.id.tools_back_ent).setOnClickListener(backTools);
        findViewById(R.id.tools_back_other).setOnClickListener(backTools);
        findViewById(R.id.tools_rhythm).setOnClickListener(v -> {
            startActivity(new Intent(this, RhythmActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        Fx.press(findViewById(R.id.tools_rhythm));
        findViewById(R.id.tools_mine).setOnClickListener(v -> {
            startActivity(new Intent(this, MineActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        Fx.press(findViewById(R.id.tools_mine));

        String r0 = getSharedPreferences("settings", MODE_PRIVATE).getString("region", "cn");
        setRegion(r0);

        try {
            File cf = new File(getFilesDir(), "crash.txt");
            if (cf.exists()) {
                java.io.FileInputStream in = new java.io.FileInputStream(cf);
                java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
                byte[] bb = new byte[4096]; int n;
                while ((n = in.read(bb)) > 0) bo.write(bb, 0, n);
                in.close();
                String cs = new String(bo.toByteArray(), "UTF-8");
                if (cs.length() > 500) cs = cs.substring(0, 500);
                tvStatus.setText(I18n.t("上次崩溃:\n") + cs);
                cf.delete();
            }
        } catch (Throwable ignored) { }

        // 入场动画 + 按压缩放
        int[] btns = {R.id.btn_border, R.id.btn_predict, R.id.btn_speed,
                R.id.btn_track, R.id.btn_sk, R.id.btn_day};
        for (int i = 0; i < btns.length; i++) {
            final View v = findViewById(btns[i]);
            v.setAlpha(0f);
            v.setTranslationY(40f);
            v.animate().alpha(1f).translationY(0f).setStartDelay(70L * i).setDuration(280).start();
            v.setOnTouchListener((vw, e) -> {
                int act = e.getActionMasked();
                if (act == MotionEvent.ACTION_DOWN) vw.animate().scaleX(0.94f).scaleY(0.94f).setDuration(70).start();
                else if (act == MotionEvent.ACTION_UP || act == MotionEvent.ACTION_CANCEL)
                    vw.animate().scaleX(1f).scaleY(1f).setDuration(90).start();
                return false;
            });
        }


        py = Python.getInstance();
        new Thread(this::initPython).start();
    

        // 更新后首次启动：弹出「本次更新内容」（每个版本只弹一次；全新安装不弹）
        try {
            android.content.SharedPreferences sp = getSharedPreferences("settings", MODE_PRIVATE);
            int curVer = Changelog.localVersionCode(this);
            if (!sp.getBoolean("shown_" + curVer, false)) {
                Changelog.showFor(this, Changelog.localVersionName(this), I18n.t("本次更新内容"));
                sp.edit().putBoolean("shown_" + curVer, true).apply();
            }
        } catch (Throwable ignored) { }

        // 启动时静默检查更新（蓝奏云）
        try {
            UpdateChecker.check(this, (latest, size, time, err) -> {
                if (isFinishing() || isDestroyed()) return;
                if (latest != null && UpdateChecker.cmp(latest, UpdateChecker.localVersion(this)) > 0)
                    UpdateChecker.showUpdateDialog(this, latest, size, time);
            });
        } catch (Throwable ignored) { }
    }

    // ---------- 区服下拉（原地向下展开） ----------
    private void showRegionPopup() {
        final String[] codes = {"CN", "JP", "EN"};
        final String[] vals = {"cn", "jp", "en"};
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(0xFF16233A);
        box.setPadding(6, 6, 6, 6);
        final PopupWindow[] pw = new PopupWindow[1];
        for (int i = 0; i < 3; i++) {
            final String rv = vals[i];
            boolean on = rv.equals(region);
            TextView tv = new TextView(this);
            tv.setText(codes[i]);
            tv.setTextSize(14);
            tv.setGravity(Gravity.CENTER);
            tv.setPadding(0, 18, 0, 18);
            GradientDrawable g = new GradientDrawable();
            g.setCornerRadius(24f);
            g.setColor(on ? 0xFF3F7BFF : 0x00000000);
            tv.setBackground(g);
            tv.setTextColor(on ? 0xFFFFFFFF : 0xFF9FB0C8);
            tv.setOnClickListener(v -> {
                setRegion(rv);
                if (pw[0] != null) pw[0].dismiss();
            });
            box.addView(tv, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        }
        pw[0] = new PopupWindow(box, Math.max(btnRegion.getWidth(), 200),
                ViewGroup.LayoutParams.WRAP_CONTENT, true);
        pw[0].setBackgroundDrawable(new GradientDrawable());
        pw[0].showAsDropDown(btnRegion, 0, 4);
    }

    private void setRegion(String r) {
        region = r;
        getSharedPreferences("settings", MODE_PRIVATE).edit().putString("region", r).apply();
        btnRegion.setText(r.toUpperCase() + " ▾");
        if (ready && !Device.wifiOnlyBlocked(this)) new Thread(() -> {
            try {
                String res = py.getModule("app_main").callAttr("collect", r).toString();
                try { com.minori.pjskborder.CollectService.markCollected(MainActivity.this, r); } catch (Throwable ignored) { }
                try { TargetNotifier.check(MainActivity.this, r); } catch (Throwable ignored) { }
                runOnUiThread(() -> { noteCollectOk(); tvStatus.setText(I18n.t("已抓取：") + res); });
            } catch (Throwable t) { }
        }).start();
    }

    private void initPython() {
        try {
            File data = new File(getFilesDir(), "pjsk");
            data.mkdirs();
            // 预装榜线数据（assets/pjsk_data/cache_*.json）：
            //   本地没有 → 复制；本地是别的活动(event_id 不同) → 用预装数据覆盖；
            //   同一期但预装数据更新 → 覆盖；否则保留本地（之后自动抓取/换期都会照常覆盖，不写死）
            for (String cn : new String[]{"cache_cn.json", "cache_jp.json", "cache_en.json"}) {
                File cf = new File(data, cn);
                boolean copy = !cf.exists();
                if (!copy) {
                    try {
                        String aj = readAsset("pjsk_data/" + cn);
                        String lj = readText(cf);
                        org.json.JSONObject a = new org.json.JSONObject(aj);
                        org.json.JSONObject l = new org.json.JSONObject(lj);
                        int ae = a.optInt("event_id", -1), le = l.optInt("event_id", -1);
                        if (ae != le) copy = true;                       // 新一期活动
                        else if (ae > 0 && a.optString("updated", "").compareTo(l.optString("updated", "")) > 0)
                            copy = true;                                 // 同一期、预装更新
                    } catch (Throwable ignored) { }
                }
                if (copy) {
                    try { copyAsset("pjsk_data/" + cn, cf); } catch (Throwable ignored) { }
                }
            }
            for (String dn : new String[]{"xi_icons", "xi_icons_line"}) {
                try { copyAssetDir(dn, new File(data, dn)); } catch (Throwable ignored) { }
            }
            py.getModule("app_main").callAttr("setup",
                    data.getAbsolutePath(), "", "", "");
            ready = true;
            runOnUiThread(() -> { if (pb != null) pb.setVisibility(View.GONE); tvStatus.setText(I18n.t("就绪")); });
            applyBgSetting();

            new Thread(() -> {
                if (Device.wifiOnlyBlocked(MainActivity.this)) return;
                if (!CollectService.tryStart()) return;
                try {
                    // D：先抓当前区服（快，界面先有数据）
                    String r0 = py.getModule("app_main").callAttr("collect", region).toString();
                    CollectService.markCollected(MainActivity.this, region);
                    try { TargetNotifier.check(MainActivity.this, region); } catch (Throwable ignored) { }
                    runOnUiThread(() -> { if (pb != null) pb.setVisibility(View.GONE); noteCollectOk(); tvStatus.setText(I18n.t("已抓取：") + r0); });
                    // C：其它勾选区服按需（15 分钟内抓过的跳过）；延迟一下再后台抓
                    String others = CollectService.otherDueRegionsCsv(MainActivity.this, region);
                    if (others != null && !others.isEmpty()) {
                        try { Thread.sleep(1500); } catch (InterruptedException ignored) { }
                        String ro = py.getModule("app_main").callAttr("collect_multi", others).toString();
                        CollectService.markCollected(MainActivity.this, others);
                        try { TargetNotifier.check(MainActivity.this, others); } catch (Throwable ignored) { }
                        runOnUiThread(() -> tvStatus.setText(I18n.t("已抓取：") + ro));
                    }
                } catch (Throwable t) {
                    runOnUiThread(() -> tvStatus.setText(I18n.t("抓取失败: ") + shortErr(t)));
                } finally {
                    CollectService.finish();
                }
            }).start();
        } catch (Throwable t) {
            runOnUiThread(() -> { if (pb != null) pb.setVisibility(View.GONE); tvStatus.setText(I18n.t("初始化失败: ") + shortErr(t)); });
        }
    }

    private String readAsset(String name) throws Exception {
        java.io.InputStream in = getAssets().open(name);
        java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream();
        byte[] buf = new byte[65536];
        int n;
        while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
        in.close();
        return new String(bos.toByteArray(), "UTF-8");
    }

    private static String readText(File f) throws Exception {
        java.io.FileInputStream in = new java.io.FileInputStream(f);
        java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream();
        byte[] buf = new byte[65536];
        int n;
        while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
        in.close();
        return new String(bos.toByteArray(), "UTF-8");
    }

    private static String shortErr(Throwable t) {
        String s = Log.getStackTraceString(t);
        return s.length() > 300 ? s.substring(0, 300) : s;
    }

    // ---------- 功能 ----------
    private void openWebUi() {
        Intent i = new Intent(this, BorderActivity.class);
        i.putExtra("region", region);
        startActivity(i);
        overridePendingTransition(R.anim.act_in, R.anim.act_out);
    }

    private int dpM(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private android.widget.EditText codeBox(int len) {
        android.widget.EditText e = new android.widget.EditText(this);
        e.setSingleLine(true);
        e.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
                | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        e.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(len)});
        e.setTextSize(17);
        e.setTextColor(0xFFEEF3FF);
        e.setGravity(Gravity.CENTER);
        e.setBackgroundColor(0xFF141D2E);
        e.setPadding(dpM(4), dpM(10), dpM(4), dpM(10));
        e.setLayoutParams(new LinearLayout.LayoutParams(dpM(len * 24 + 12), LinearLayout.LayoutParams.WRAP_CONTENT));
        return e;
    }

    private android.widget.TextView dashV() {
        android.widget.TextView t = new android.widget.TextView(this);
        t.setText("-");
        t.setTextColor(0xFF9FB0C8);
        t.setTextSize(20);
        t.setPadding(dpM(4), 0, dpM(4), 0);
        return t;
    }

    private void linkBox(final android.widget.EditText cur, final android.widget.EditText next,
                         final int max, final android.widget.EditText prev) {
        cur.setTag(prev);
        cur.addTextChangedListener(new android.text.TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                if (s.length() == max && next != null && !next.hasFocus()) next.requestFocus();
                else if (s.length() == 0 && before > 0 && prev != null) {
                    prev.requestFocus();
                    prev.setSelection(prev.getText().length());
                }
            }
            public void afterTextChanged(android.text.Editable s) { }
        });
    }

    private void showRedeem() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.HORIZONTAL);
        box.setGravity(Gravity.CENTER);
        box.setPadding(dpM(16), dpM(16), dpM(16), dpM(4));
        final android.widget.EditText e1 = codeBox(3);
        final android.widget.EditText e2 = codeBox(4);
        final android.widget.EditText e3 = codeBox(3);
        linkBox(e1, e2, 3, null);
        linkBox(e2, e3, 4, e1);
        linkBox(e3, null, 3, e2);
        box.addView(e1);
        box.addView(dashV());
        box.addView(e2);
        box.addView(dashV());
        box.addView(e3);

        new AlertDialog.Builder(this).setTitle(I18n.t("兑换码")).setView(box)
                .setPositiveButton(I18n.t("兑换"), (d, w) -> {
                    try {
                        String code = (e1.getText().toString() + e2.getText().toString()
                                + e3.getText().toString()).trim();
                        String js = py.getModule("ent").callAttr("redeem", code).toString();
                        org.json.JSONObject r = new org.json.JSONObject(js);
                        if (r.optBoolean("ok")) {
                            Toast.makeText(this, I18n.t("兑换成功 ") + r.optInt("gain") + I18n.t(" 积分"),
                                    Toast.LENGTH_LONG).show();
                        } else {
                            String reason = r.optString("reason");
                            if ("used".equals(reason)) Toast.makeText(this, I18n.t("已兑换过"), Toast.LENGTH_SHORT).show();
                            else Toast.makeText(this, I18n.t("兑换码无效"), Toast.LENGTH_SHORT).show();
                        }
                    } catch (Throwable t) {
                        Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_LONG).show();
                    }
                })
                .setNegativeButton(I18n.t("取消"), null).show();
    }

    private void openUrl(String url) {
        Intent i = new Intent(this, WebActivity.class);
        i.putExtra("url", url);
        startActivity(i);
        overridePendingTransition(R.anim.act_in, R.anim.act_out);
    }

    private void openData(String mode, int rank) {
        Intent i = new Intent(this, DataActivity.class);
        i.putExtra("mode", mode);
        i.putExtra("region", region);
        i.putExtra("rank", rank);
        startActivity(i);
        overridePendingTransition(R.anim.act_in, R.anim.act_out);
    }

    private void doPredict() { openData("predict", 0); }

    private AlertDialog rankDlg;

    private void chooseTrack() {
        java.util.List<Integer> rs = new java.util.ArrayList<>();
        for (int r = 1; r <= 100; r++) rs.add(r);
        for (int t : new int[]{200, 300, 400, 500, 1000, 1500, 2000, 3000, 4000, 5000, 10000, 30000, 100000})
            rs.add(t);
        rankDlg = RankPicker.show(this, rs,
                rk -> openData("track", rk),
                z -> askRank(rank -> openData("track", rank)));
    }

    // ==================== 前台定时抓取（只在 App 打开时） ====================
    private final android.os.Handler fgHandler = new android.os.Handler(android.os.Looper.getMainLooper());
    private final Runnable fgTick = new Runnable() {
        @Override public void run() {
            if (ready && Device.wifiOnlyBlocked(MainActivity.this)) {
                tvStatus.setText(I18n.t("仅 Wi-Fi 下抓取：当前不是 Wi-Fi，已跳过"));
            }
            if (ready && !Device.wifiOnlyBlocked(MainActivity.this) && CollectService.tryStart()) {
                runOnUiThread(() -> { if (pb != null) pb.setVisibility(View.VISIBLE); });
                new Thread(() -> {
                    String csv = CollectService.dueRegionsCsv(MainActivity.this);
                    try {
                        String r = py.getModule("app_main").callAttr("collect_multi", csv).toString();
                        if (r != null && r.contains("samples=")) {
                            CollectService.markCollected(MainActivity.this, csv);
                            try { TargetNotifier.check(MainActivity.this, csv); } catch (Throwable ignored) { }
                        }
                        runOnUiThread(() -> { if (pb != null) pb.setVisibility(View.GONE); if (r != null && r.contains("samples=")) noteCollectOk(); tvStatus.setText(I18n.t("已抓取：") + r); });
                    } catch (Throwable t) {
                        runOnUiThread(() -> tvStatus.setText(I18n.t("抓取失败: ") + shortErr(t)));
                    } finally {
                        CollectService.finish();
                    }
                }).start();
            }
            long mins = Math.max(1, getSharedPreferences("settings", MODE_PRIVATE).getInt("interval", 5));
            fgHandler.postDelayed(this, mins * 60_000L);
        }
    };

    @Override protected void onResume() {
        super.onResume();
        applyBgSetting();
        checkBanner();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
        fgHandler.removeCallbacks(fgTick);
        fgHandler.postDelayed(fgTick, 60_000L);
    }

    @Override protected void onPause() {
        super.onPause();
        fgHandler.removeCallbacks(fgTick);
    }

    /** 内部视图切换轻动画：fromRight=true 右滑入（进入下一层）；false 左滑入（返回上一层） */
    private void slideInView(View v, boolean fromRight) {
        if (v == null) return;
        try {
            float d = getResources().getDisplayMetrics().density;
            v.animate().cancel();
            v.setVisibility(View.VISIBLE);
            v.setAlpha(0f);
            v.setTranslationX((fromRight ? 1f : -1f) * 28f * d);
            v.animate().alpha(1f).translationX(0f).setDuration(200)
                    .setInterpolator(new android.view.animation.DecelerateInterpolator()).start();
        } catch (Throwable ignored) { }
    }

    private void resetTools() {
        try {
            View r = findViewById(R.id.tools_root);
            View pj = findViewById(R.id.tools_pjsk_scroll);
            View en = findViewById(R.id.tools_ent_scroll);
            View ot = findViewById(R.id.tools_other_scroll);
            if (r != null) r.setVisibility(View.VISIBLE);
            if (pj != null) pj.setVisibility(View.GONE);
            if (en != null) en.setVisibility(View.GONE);
            if (ot != null) ot.setVisibility(View.GONE);
        } catch (Throwable ignored) { }
    }

    private void onBannerClick() {
        if (Device.isHuawei()) {
            new AlertDialog.Builder(this).setTitle(I18n.t("不自动抓取"))
                    .setMessage(I18n.t("部分机型（如华为）后台可能被系统冻结，可开「不自动抓取」改为仅前台抓取。"))
                    .setPositiveButton(I18n.t("直接开启"), (d, w) -> {
                        getSharedPreferences("settings", MODE_PRIVATE).edit().putBoolean("noauto", true).apply();
                        applyBgSetting();
                        checkBanner();
                    })
                    .setNeutralButton(I18n.t("去设置"), (d, w) -> showSettings())
                    .setNegativeButton(I18n.t("取消"), null).show();
        } else {
            showSettings();
        }
    }

    private void noteCollectOk() {
        try {
            getSharedPreferences("settings", MODE_PRIVATE).edit()
                    .putLong("last_ok", System.currentTimeMillis()).apply();
        } catch (Throwable ignored) { }
        checkBanner();
    }

    private void checkBanner() {
        try {
            TextView b = findViewById(R.id.banner);
            if (b == null) return;
            b.setText(I18n.t("后台抓取可能被系统限制 → 点此查看设置"));
            if (Device.isHuawei()) b.setText(I18n.t("华为设备后台可能被冻结 → 点此改为仅前台抓取"));
            SharedPreferences sp = getSharedPreferences("settings", MODE_PRIVATE);
            boolean bgOn = !sp.getBoolean("noauto", false);
            long lastOk = sp.getLong("last_ok", 0);
            long gap = sp.getInt("interval", 5) * 60000L * 3 + 120000L;
            boolean noExact = bgOn && !CollectService.canExact(this);
            boolean stale = bgOn && ready && (lastOk == 0 || System.currentTimeMillis() - lastOk > gap);
            if (noExact) b.setText(I18n.t("需要「闹钟和提醒」权限 → 点此开启"));
            b.setVisibility((noExact || stale) ? View.VISIBLE : View.GONE);
        } catch (Throwable ignored) { }
    }

    private void applyBgSetting() {
        try {
            boolean bgOn = !getSharedPreferences("settings", MODE_PRIVATE).getBoolean("noauto", false);
            if (bgOn) {
                if (!CollectService.running) {
                    Intent si = new Intent(this, CollectService.class);
                    if (android.os.Build.VERSION.SDK_INT >= 26) startForegroundService(si);
                    else startService(si);
                }
            } else {
                stopService(new Intent(this, CollectService.class));
                android.app.AlarmManager am = (android.app.AlarmManager) getSystemService(ALARM_SERVICE);
                android.app.PendingIntent pi = android.app.PendingIntent.getBroadcast(this, 42,
                        new Intent(this, CollectReceiver.class).setAction(CollectService.ACTION_TICK),
                        android.app.PendingIntent.FLAG_UPDATE_CURRENT | android.app.PendingIntent.FLAG_IMMUTABLE);
                am.cancel(pi);
                pi.cancel();
            }
        } catch (Throwable ignored) { }
    }

    private interface IntCb { void onInt(int v); }

    private void askRank(IntCb cb) {
        EditText et = new EditText(this);
        et.setHint(I18n.t("输入名次（1~100000）"));
        new AlertDialog.Builder(this).setTitle(I18n.t("追踪 · 自定义档位")).setView(et)
                .setPositiveButton(I18n.t("确定"), (d, w) -> {
                    try { cb.onInt(Integer.parseInt(et.getText().toString().trim())); } catch (Exception ignored) {}
                }).setNegativeButton(I18n.t("取消"), null).show();
    }

    private AlertDialog loadDlg;
    private TextView loadMsg;
    private int loadSeq = 0;
    private final android.os.Handler loadH = new android.os.Handler(android.os.Looper.getMainLooper());
    private Runnable loadTimeoutR;

    private void showLoading(String msg) {
        hideLoading();
        try {
            LinearLayout box = new LinearLayout(this);
            box.setOrientation(LinearLayout.HORIZONTAL);
            box.setGravity(Gravity.CENTER_VERTICAL);
            box.setPadding(dpM(22), dpM(18), dpM(22), dpM(18));
            android.widget.ProgressBar pb = new android.widget.ProgressBar(this);
            box.addView(pb, new LinearLayout.LayoutParams(dpM(28), dpM(28)));
            TextView tv = new TextView(this);
            tv.setText(msg);
            tv.setTextColor(0xFFEEF3FF);
            tv.setTextSize(14);
            tv.setPadding(dpM(14), 0, 0, 0);
            box.addView(tv);
            loadMsg = tv;
            loadSeq++;
            loadDlg = new AlertDialog.Builder(this).setView(box).setCancelable(false).show();
        } catch (Throwable ignored) { }
    }

    private void hideLoading() {
        try {
            loadSeq++;
            if (loadTimeoutR != null) { loadH.removeCallbacks(loadTimeoutR); loadTimeoutR = null; }
            if (loadDlg != null) { loadDlg.dismiss(); loadDlg = null; }
            loadMsg = null;
        } catch (Throwable ignored) { }
    }

    private void loadStep(final String text, long delayMs) {
        final int seq = loadSeq;
        loadH.postDelayed(() -> {
            if (seq == loadSeq && loadMsg != null) loadMsg.setText(text);
        }, delayMs);
    }

    private void loadTimeout(long ms) {
        final int seq = loadSeq;
        Runnable r = () -> {
            if (seq == loadSeq && loadDlg != null) {
                hideLoading();
                Toast.makeText(this, I18n.t("获取超时，请重试"), Toast.LENGTH_LONG).show();
            }
        };
        loadTimeoutR = r;
        loadH.postDelayed(r, ms);
    }

    private void doSk() {
        EditText et = new EditText(this);
        et.setHint(I18n.t("输入名次（1~100 或整档）"));
        new AlertDialog.Builder(this).setTitle(I18n.t("玩家名片")).setView(et)
                .setPositiveButton(I18n.t("确定"), (d, w) -> {
                    try {
                        final int rk = Integer.parseInt(et.getText().toString().trim());
                        showLoading(I18n.t("正在拉取榜线数据…"));
                        loadStep(I18n.t("正在拉取每小时周回…"), 3000);
                        loadStep(I18n.t("正在生成名片…"), 8000);
                        loadTimeout(30000);
                        runBg(I18n.t("玩家名片"), () -> {
                            String js = py.getModule("app_main").callAttr("sk_data", region, rk).toString();
                            Intent it = new Intent(this, SkActivity.class);
                            it.putExtra("json", js);
                            runOnUiThread(() -> {
                                hideLoading();
                                startActivity(it);
                                overridePendingTransition(R.anim.act_in, R.anim.act_out);
                            });
                        });
                    } catch (Exception ignored) { }
                })
                .setNegativeButton(I18n.t("取消"), null).show();
    }


    private void doPlan() {
        showLoading(I18n.t("正在生成冲榜规划…"));
        runBg(I18n.t("冲榜规划"), () -> {
            String html = py.getModule("app_main").callAttr("plan_html", region).toString();
            Intent i = new Intent(this, WebActivity.class);
            i.putExtra("html", html);
            runOnUiThread(() -> { hideLoading(); startActivity(i); overridePendingTransition(R.anim.act_in, R.anim.act_out); });
        });
    }

    private void showSettings() {
        startActivity(new Intent(this, SettingsActivity.class));
        overridePendingTransition(R.anim.act_in, R.anim.act_out);
    }

    // ---------- 基础 ----------
    private interface Call { void run() throws Throwable; }

    private void runBg(String name, Call c) {
        if (!ready) { tvStatus.setText(I18n.t("还在初始化 Python，稍等…")); return; }
        new Thread(() -> {
            try {
                c.run();
            } catch (Throwable t) {
                runOnUiThread(() -> { hideLoading(); tvStatus.setText(name + I18n.t(" 出错: ") + shortErr(t)); });
            }
        }).start();
    }

    private void copyAssetDir(String name, File outDir) throws Exception {
        outDir.mkdirs();
        String[] fs = getAssets().list(name);
        if (fs == null) return;
        for (String n : fs) {
            File out = new File(outDir, n);
            if (!out.exists()) copyAsset(name + "/" + n, out);
        }
    }

    private void copyAsset(String name, File out) throws Exception {
        try (InputStream in = getAssets().open(name); OutputStream os = new FileOutputStream(out)) {
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
        }
    }

    @Override
    public void onBackPressed() {
        try {
            android.view.View pageTools = findViewById(R.id.page_tools);
            if (pageTools != null && pageTools.getVisibility() == android.view.View.VISIBLE) {
                android.view.View pjsk = findViewById(R.id.tools_pjsk_scroll);
                android.view.View ent = findViewById(R.id.tools_ent_scroll);
                android.view.View other = findViewById(R.id.tools_other_scroll);
                boolean sub = (pjsk != null && pjsk.getVisibility() == android.view.View.VISIBLE)
                        || (ent != null && ent.getVisibility() == android.view.View.VISIBLE)
                        || (other != null && other.getVisibility() == android.view.View.VISIBLE);
                if (sub) {
                    android.view.View b = findViewById(R.id.tools_back_pjsk);
                    if (b != null) b.performClick();
                    return;
                }
                android.view.View home = findViewById(R.id.tab_home);
                if (home != null) { home.performClick(); return; }
            }
        } catch (Throwable ignored) { }
        super.onBackPressed();
    }
}
