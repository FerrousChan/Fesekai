package com.minori.pjskborder;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.nio.charset.StandardCharsets;

public class BorderActivity extends Activity {
    private String myLang;
    String region, curRank = "100";
    JSONObject cache;
    ChartView chart;
    LinearLayout tbl;
    TextView rankBtn;
    java.util.List<Integer> allRanks = new java.util.ArrayList<>();
    TextView updated, title, titleArrow;
    LinearLayout histList;
    String archiveFile = null;       // null = 当前活动；否则 = data/archive 里的文件名
    int rowIdx = 0;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_border);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        region = getIntent().getStringExtra("region");
        if (region == null) region = getSharedPreferences("settings", MODE_PRIVATE).getString("region", "cn");
        chart = findViewById(R.id.b_chart);
        try { chart.setRegionTz(region); } catch (Throwable ignored) { }
        rankBtn = findViewById(R.id.b_rank);
        rankBtn.setOnClickListener(v -> pickRank());
        Fx.press(rankBtn);
        tbl = findViewById(R.id.b_tbl);
        updated = findViewById(R.id.b_updated);
        title = findViewById(R.id.b_title);
        findViewById(R.id.b_refresh).setOnClickListener(v -> reload());
        findViewById(R.id.b_fs).setOnClickListener(v -> toggleFs());
        findViewById(R.id.b_import).setOnClickListener(v -> CacheImport.showDialog(this));
        histList = findViewById(R.id.b_hist_list);
        titleArrow = findViewById(R.id.b_title_arrow);
        android.view.View titleBox = findViewById(R.id.b_title_box);
        android.view.View.OnClickListener toggleHist = v -> {
            if (histList.getVisibility() == android.view.View.VISIBLE) {
                histList.setVisibility(android.view.View.GONE);
                if (titleArrow != null) titleArrow.setText("▾");
            } else {
                loadArchiveList();
                histList.setVisibility(android.view.View.VISIBLE);
                if (titleArrow != null) titleArrow.setText("▴");
            }
        };
        if (titleBox != null) titleBox.setOnClickListener(toggleHist);
        title.setOnClickListener(toggleHist);
        if (titleArrow != null) titleArrow.setOnClickListener(toggleHist);
        loadFile();
        if (getResources().getConfiguration().orientation == android.content.res.Configuration.ORIENTATION_LANDSCAPE) {
            try {
                LinearLayout.LayoutParams lp = (LinearLayout.LayoutParams) chart.getLayoutParams();
                lp.height = 0; lp.weight = 1;
                chart.setLayoutParams(lp);
                android.view.View sv = (android.view.View) tbl.getParent();
                sv.setVisibility(android.view.View.GONE);
                android.view.View hd = findViewById(R.id.b_tbl_head);
                if (hd != null) hd.setVisibility(android.view.View.GONE);
                android.view.View hl = findViewById(R.id.b_hist_list);
                if (hl != null) hl.setVisibility(android.view.View.GONE);
                android.view.View u = findViewById(R.id.b_updated);
                if (u != null) u.setVisibility(android.view.View.GONE);
                android.view.View pr = findViewById(R.id.b_prog);
                if (pr != null) pr.setVisibility(android.view.View.GONE);
            } catch (Throwable ignored) { }
        }
    }

    private void reload() {
        if (archiveFile != null) {          // 往期只读：刷新 → 回当前活动
            archiveFile = null;
            loadFile();
            return;
        }
        updated.setText(I18n.t("抓取中…"));
        new Thread(() -> {
            try {
                Python.getInstance().getModule("app_main").callAttr("collect", region);
            } catch (Throwable ignored) { }
            loadFile();
        }).start();
    }

    private static String readFile(File f) throws Exception {
        FileInputStream in = new FileInputStream(f);
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[65536];
        int n;
        while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
        in.close();
        return new String(bos.toByteArray(), StandardCharsets.UTF_8);
    }

    private void loadArchiveList() {
        histList.removeAllViews();
        new Thread(() -> {
            try {
                String js = Python.getInstance().getModule("app_main")
                        .callAttr("archive_list", region).toString();
                JSONObject res = new JSONObject(js);
                JSONObject curO = res.optJSONObject("current");
                JSONArray arr0 = res.optJSONArray("list");
                final JSONArray arr = arr0 == null ? new JSONArray() : arr0;
                runOnUiThread(() -> {
                    histList.removeAllViews();
                    if (curO != null && curO.optInt("event_id", 0) > 0) {
                        final int ceid = curO.optInt("event_id");
                        String cname = curO.optString("name");
                        TextView cur = new TextView(this);
                        cur.setText(region.toUpperCase() + " #" + ceid + " · " + cname
                                + " · " + I18n.t("进行中"));
                        cur.setTextColor(archiveFile == null ? 0xFF8FD18F : 0xFFCFDCF5);
                        cur.setTextSize(13);
                        cur.setSingleLine(true);
                        cur.setPadding(dp(8), dp(8), dp(8), dp(8));
                        cur.setOnClickListener(v -> {
                            histList.setVisibility(android.view.View.GONE);
                            if (titleArrow != null) titleArrow.setText("▾");
                            if (archiveFile != null) {
                                archiveFile = null;
                                loadFile();
                            }
                        });
                        histList.addView(cur);
                    }
                    if (arr.length() == 0) {
                        TextView none = new TextView(this);
                        none.setText(I18n.t("（暂无往期数据，活动结束后自动归档）"));
                        none.setTextColor(0xFF8A95A8);
                        none.setTextSize(12);
                        none.setPadding(dp(8), dp(6), dp(8), dp(6));
                        histList.addView(none);
                        return;
                    }
                    for (int i = 0; i < arr.length(); i++) {
                        JSONObject o = arr.optJSONObject(i);
                        if (o == null) continue;
                        if (curO != null && o.optInt("event_id") == curO.optInt("event_id")) continue;
                        final String fn = o.optString("file");
                        long end = o.optLong("end_at", 0);
                        String ds = end > 0 ? new java.text.SimpleDateFormat("yyyy-MM-dd",
                                java.util.Locale.getDefault()).format(new java.util.Date(end)) : "";
                        String label = region.toUpperCase() + " #" + o.optInt("event_id")
                                + " · " + o.optString("name") + (ds.isEmpty() ? "" : " · " + ds);
                        TextView tv = new TextView(this);
                        tv.setText(label);
                        tv.setTextColor(fn.equals(archiveFile) ? 0xFF8FD18F : 0xFFCFDCF5);
                        tv.setTextSize(13);
                        tv.setPadding(dp(8), dp(8), dp(8), dp(8));
                        tv.setSingleLine(true);
                        tv.setOnClickListener(v -> {
                            histList.setVisibility(android.view.View.GONE);
                            if (titleArrow != null) titleArrow.setText("▾");
                            archiveFile = fn;
                            loadArchive(fn);
                        });
                        histList.addView(tv);
                    }
                });
            } catch (Throwable t) { }
        }).start();
    }

    private void loadArchive(final String fname) {
        updated.setText(I18n.t("加载往期…"));
        new Thread(() -> {
            try {
                String js = Python.getInstance().getModule("app_main")
                        .callAttr("archive_view", region, fname).toString();
                JSONObject c = new JSONObject(js);
                runOnUiThread(() -> {
                    cache = c;
                    render();
                });
            } catch (Throwable t) {
                runOnUiThread(() -> updated.setText(I18n.t("读取失败: ") + t));
            }
        }).start();
    }

    private void loadFile() {
        try {
            File f = new File(getFilesDir(), "pjsk/cache_" + region + ".json");
            if (!f.exists()) {
                runOnUiThread(() -> updated.setText(I18n.t("暂无数据 —— 点「刷新」抓取")));
                return;
            }
            cache = new JSONObject(readFile(f));
            runOnUiThread(this::render);
        } catch (Throwable t) {
            runOnUiThread(() -> updated.setText(I18n.t("读取失败: ") + t));
        }
    }

    private void render() {
        rowIdx = 0;
        try {
            title.setText(region.toUpperCase() + " · " + cache.optString("name"));
            updated.setText(I18n.t("更新 ") + cache.optString("updated") + " (" + Tz.labelFor(region) + ")" + I18n.t("  ·  点击/滑动曲线看数值") + I18n.t(" · 单指滑值 · 双指缩放/平移 · 双击时间轴"));
            ProgressBar pb = findViewById(R.id.b_prog);
            pb.setProgress((int) Math.round(cache.optDouble("progress", 0) * 100));

            JSONArray items = cache.optJSONArray("items");
            JSONArray samples = cache.optJSONArray("samples");

            // 档位（可折叠选择器）
            allRanks.clear();
            if (items != null) for (int i = 0; i < items.length(); i++)
                allRanks.add(items.optJSONObject(i).optInt("rank"));
            if (!allRanks.contains(Integer.parseInt(curRank)) && !allRanks.isEmpty())
                curRank = String.valueOf(allRanks.get(0));
            rankBtn.setText(I18n.t("档位 #") + curRank + " ▾");

            drawChart(samples);
            renderTable(items);
        } catch (Throwable t) {
            updated.setText("渲染失败: " + t);
        }
    }

    @Override protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (CacheImport.handle(this, req, res, data)) loadFile();
    }

    private void toggleFs() {
        boolean land = getResources().getConfiguration().orientation
                == android.content.res.Configuration.ORIENTATION_LANDSCAPE;
        setRequestedOrientation(land
                ? android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
                : android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
    }

    private void pickRank() {
        if (allRanks.isEmpty()) return;
        RankPicker.show(this, allRanks, rk -> { curRank = String.valueOf(rk); render(); }, null);
    }

    private void drawChart(JSONArray samples) {
        if (samples == null) { chart.setData(new float[0], new float[0]); return; }
        java.util.List<Float> x = new java.util.ArrayList<>(), y = new java.util.ArrayList<>();
        java.util.List<Long> tl = new java.util.ArrayList<>();
        for (int i = 0; i < samples.length(); i++) {
            JSONObject s = samples.optJSONObject(i);
            JSONObject ss = s.optJSONObject("s");
            if (ss == null || !ss.has(curRank)) continue;
            x.add((float) s.optDouble("p", 0));
            y.add((float) ss.optDouble(curRank, 0));
            tl.add(s.optLong("ts", 0));
        }
        float[] xs = new float[x.size()], ys = new float[y.size()];
        long[] ts = new long[tl.size()];
        for (int i = 0; i < x.size(); i++) { xs[i] = x.get(i); ys[i] = y.get(i); ts[i] = tl.get(i); }
        chart.setData(xs, ys, ts);
    }

    private void renderTable(JSONArray items) {
        tbl.removeAllViews();
        if (items == null) return;
        addTableHeader();
        for (int i = 0; i < items.length(); i++) {
            JSONObject it = items.optJSONObject(i);
            String rk = String.valueOf(it.optInt("rank"));
            double sc = it.optDouble("score", 0);
            boolean spNull = !it.has("speed") || it.isNull("speed");
            double sp = it.optDouble("speed", 0);
            double pd = it.optDouble("prediction", 0);
            addTableRow(rk, ChartView.fmt(sc),
                    spNull ? I18n.t("数据不足") : (sp > 0 ? ChartView.fmt(sp) : "—"),
                    pd > 0 ? ChartView.fmt(pd) : "—");
        }
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private void addTableHeader() {
        LinearLayout host = findViewById(R.id.b_tbl_head);
        if (host == null) host = tbl;
        host.removeAllViews();
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(14), dp(2), dp(14), dp(8));
        addCell(row, I18n.t("名次"), 0.6f, 0xFF8A95A8, 12, Gravity.CENTER);
        addCell(row, I18n.t("分数"), 1.75f, 0xFF8A95A8, 12, Gravity.END);
        addCell(row, I18n.t("时速"), 1.45f, 0xFF8A95A8, 12, Gravity.END);
        addCell(row, I18n.t("预测"), 1.45f, 0xFF8A95A8, 12, Gravity.END);
        host.addView(row);
        android.view.View div = new android.view.View(this);
        LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, Math.max(1, dp(1)));
        dlp.bottomMargin = dp(6);
        div.setLayoutParams(dlp);
        div.setBackgroundColor(0xFF26364F);
        host.addView(div);
    }

    private void addTableRow(String a, String b, String c, String d) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(14), dp(13), dp(14), dp(13));
        android.graphics.drawable.GradientDrawable g = new android.graphics.drawable.GradientDrawable();
        g.setColor((rowIdx++ % 2 == 0) ? 0xFF141D2E : 0xFF18243A);
        g.setCornerRadius(dp(10));
        row.setBackground(g);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(6);
        row.setLayoutParams(lp);
        addCell(row, a, 0.6f, 0xFF9FC4FF, 14, Gravity.CENTER);
        addCell(row, b, 1.75f, 0xFFEEF3FF, 15, Gravity.END);
        addCell(row, c, 1.45f, 0xFF8FD18F, 14, Gravity.END);
        addCell(row, d, 1.45f, 0xFFC9A7FF, 14, Gravity.END);
        tbl.addView(row);
    }

    private void addCell(LinearLayout row, String t, float w, int color, float sizeSp, int gravity) {
        TextView tv = new TextView(this);
        tv.setText(t);
        tv.setTextColor(color);
        tv.setTextSize(sizeSp);
        tv.setGravity(gravity | Gravity.CENTER_VERTICAL);
        tv.setSingleLine(true);
        try { tv.setFontFeatureSettings("tnum"); } catch (Throwable ignored) { }   // 等宽数字，列对齐
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, w);
        if (gravity == Gravity.END) lp.setMargins(dp(6), 0, 0, 0);
        tv.setLayoutParams(lp);
        row.addView(tv);
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
