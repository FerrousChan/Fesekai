package com.minori.pjskborder;

import android.app.Activity;
import android.content.SharedPreferences;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** 单档时速 / 预测曲线（同 bot 的 /sks <rank> 与 /skp <rank> 单档画像） */
public class RankCurveActivity extends Activity {
    private String myLang;
    String region = "cn", mode = "speed";
    int rank = 100;
    TextView title, sub, tip;
    LinearLayout chips, targetBox;
    ChartView chart;
    double curScore = Double.NaN;
    String curEventId = "";
    boolean dataReady = false;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_rank_curve);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        region = getIntent().getStringExtra("region"); if (region == null) region = "cn";
        mode = getIntent().getStringExtra("mode"); if (mode == null) mode = "speed";
        rank = getIntent().getIntExtra("rank", 100);
        title = findViewById(R.id.rc_title);
        sub = findViewById(R.id.rc_sub);
        chips = findViewById(R.id.rc_chips);
        chart = findViewById(R.id.rc_chart);
        targetBox = findViewById(R.id.rc_target);
        try { chart.setRegionTz(region); } catch (Throwable ignored) { }
        tip = findViewById(R.id.rc_tip);
        tip.setText(I18n.t(" · 单指滑值 · 双指缩放/平移 · 双击时间轴"));
        android.view.View fs = findViewById(R.id.rc_fs);
        if (fs != null) {
            fs.setOnClickListener(v -> toggleLandscape());
            Fx.press(fs);
        }
        if (getResources().getConfiguration().orientation
                == android.content.res.Configuration.ORIENTATION_LANDSCAPE) {
            try {
                LinearLayout.LayoutParams lp = (LinearLayout.LayoutParams) chart.getLayoutParams();
                lp.height = 0; lp.weight = 1;
                chart.setLayoutParams(lp);
                chips.setVisibility(View.GONE);
                tip.setVisibility(View.GONE);
                sub.setVisibility(View.GONE);
                if (targetBox != null) targetBox.setVisibility(View.GONE);
            } catch (Throwable ignored) { }
        }
        title.setText("#" + rank + " · " + I18n.t("predict".equals(mode) ? "预测曲线" : "时速曲线")
                + " · " + region.toUpperCase());
        sub.setText(I18n.t("加载中…"));
        new Thread(this::load).start();
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private GradientDrawable bg(int fill, int stroke, int rDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        if (stroke != 0) g.setStroke(dp(1), stroke);
        g.setCornerRadius(dp(rDp));
        return g;
    }

    private void toggleLandscape() {
        boolean land = getResources().getConfiguration().orientation
                == android.content.res.Configuration.ORIENTATION_LANDSCAPE;
        setRequestedOrientation(land
                ? android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
                : android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
    }

    private void load() {
        try {
            String js = Python.getInstance().getModule("app_main")
                    .callAttr("single_curve", region, rank, mode).toString();
            JSONObject j = new JSONObject(js);
            runOnUiThread(() -> render(j));
        } catch (Throwable t) {
            runOnUiThread(() -> sub.setText(I18n.t("读取失败: ") + t));
        }
    }

    private String rowText(org.json.JSONObject row, String key) {
        if (row == null || !row.has(key) || row.isNull(key)) return I18n.t("数据不足");
        return fmt(row.optDouble(key, Double.NaN));
    }

    private static String fmt(double v) {
        if (Double.isNaN(v) || Double.isInfinite(v)) return "—";
        return ChartView.fmt(v);
    }

    private void addChips(java.util.List<LinearLayout> items, int perRow) {
        chips.removeAllViews();
        for (int i = 0; i < items.size(); i += perRow) {
            LinearLayout row = new LinearLayout(this);
            row.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            if (i > 0) rlp.topMargin = dp(5);
            row.setLayoutParams(rlp);
            for (int j = 0; j < perRow; j++) {
                if (i + j < items.size()) {
                    row.addView(items.get(i + j));
                } else {
                    View sp = new View(this);
                    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, 1, 1);
                    lp.rightMargin = dp(5);
                    sp.setLayoutParams(lp);
                    row.addView(sp);
                }
            }
            chips.addView(row);
        }
    }

    private LinearLayout chip(String k, String v, int color) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(7), dp(8), dp(7), dp(8));
        box.setBackground(bg(0xFF141D2E, 0xFF26364F, 14));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
        lp.rightMargin = dp(5);
        box.setLayoutParams(lp);
        TextView tk = new TextView(this);
        tk.setText(k); tk.setTextColor(0xFF8A95A8); tk.setTextSize(10);
        tk.setSingleLine(true);
        box.addView(tk);
        TextView tv = new TextView(this);
        tv.setText(v); tv.setTextColor(color); tv.setTextSize(13);
        tv.setPadding(0, dp(2), 0, 0);
        tv.setSingleLine(true);
        box.addView(tv);
        return box;
    }

    private void render(JSONObject j) {
        try {
            boolean pred = "predict".equals(mode);
            title.setText("#" + rank + " · " + I18n.t(pred ? "预测曲线" : "时速曲线") + " · " + region.toUpperCase());
            String ev = j.optString("event", "");
            String upd = j.optString("updated", "");
            double prog = j.optDouble("progress", 0);
            sub.setText((ev.isEmpty() ? "" : ev + " · ") + I18n.t("更新 ") + upd
                    + " (" + Tz.labelFor(region) + ")"
                    + " · " + String.format(java.util.Locale.US, "%.1f%%", prog * 100));

            chips.removeAllViews();
            JSONObject row = j.optJSONObject("row");
            if (row != null) {
                List<LinearLayout> cs = new ArrayList<>();
                if (pred) {
                    double err = row.optDouble("err", Double.NaN);
                    boolean hasErr = row.has("err") && !row.isNull("err");
                    int ec = 0xFFDFE6F2;
                    if (hasErr) ec = Math.abs(err) < 10 ? 0xFFFFD166 : 0xFFF08F8F;
                    cs.add(chip(I18n.t("当前榜线"), fmt(row.optDouble("cur", Double.NaN)), 0xFFDFE6F2));
                    cs.add(chip(I18n.t("本地预测"), fmt(row.optDouble("loc", Double.NaN)), 0xFF8AB4FF));
                    cs.add(chip(I18n.t("MoeSekai"), fmt(row.optDouble("offi", Double.NaN)), 0xFF5EEAD4));
                    cs.add(chip(I18n.t("偏差"), hasErr ? String.format(java.util.Locale.US, "%+.1f%%", err) : "—", ec));
                    addChips(cs, 2);
                } else {
                    cs.add(chip(I18n.t("当前榜线"), fmt(row.optDouble("cur", Double.NaN)), 0xFFDFE6F2));
                    String spTxt = (!row.has("speed") || row.isNull("speed")) ? I18n.t("数据不足")
                            : fmt(row.optDouble("speed", Double.NaN));
                    cs.add(chip(I18n.t("时速"), spTxt, 0xFF8AB4FF));
                    cs.add(chip(I18n.t("1h增量"), rowText(row, "d1h"), 0xFF5EEAD4));
                    cs.add(chip(I18n.t("24h增量"), rowText(row, "d24h"), 0xFFDFE6F2));
                    cs.add(chip(I18n.t("日速"), rowText(row, "speed24"), 0xFFDFE6F2));
                    addChips(cs, 3);
                }
            }

            long start = j.optLong("start", 0), end = j.optLong("end", 0);
            JSONArray series = j.optJSONArray("series");
            ChartView.Line ln = toLine(series, start, end, 0xFF7FB0FF, "#" + rank);
            if (ln == null || ln.xs.length < 2) {
                chart.clearLines();
                chart.setEmptyText(I18n.t("暂无数据"));
                chart.invalidate();
                return;
            }
            if (pred) {
                JSONArray moe = j.optJSONArray("moe");
                ChartView.Line ml = toLine(moe, start, end, 0xFF5EEAD4, "MoeSekai");
                List<ChartView.Line> ls = new ArrayList<>();
                ls.add(ln);
                if (ml != null && ml.xs.length >= 2) ls.add(ml);
                if (ls.size() == 1) chart.setData(ln.xs, ln.ys, ln.ts);
                else chart.setLines(ls);
            } else {
                chart.setData(ln.xs, ln.ys, ln.ts);
            }
            curEventId = String.valueOf(j.optString("event_id", ""));
            curScore = row != null ? row.optDouble("cur", Double.NaN) : Double.NaN;
            dataReady = true;
            renderTargetBox();
        } catch (Throwable t) {
            sub.setText(I18n.t("读取失败: ") + t);
        }
    }

    // ==================== 目标提醒（入口在底部空白区） ====================
    private org.json.JSONObject targetsRoot() {
        try {
            SharedPreferences sp = getSharedPreferences("settings", MODE_PRIVATE);
            String js = sp.getString("targets_" + region, "");
            if (js == null || js.isEmpty()) js = "{}";
            org.json.JSONObject root = new org.json.JSONObject(js);
            if (!curEventId.isEmpty() && !curEventId.equals(root.optString("event_id", ""))) {
                root = new org.json.JSONObject();
                root.put("event_id", curEventId);
                root.put("map", new org.json.JSONObject());
            }
            if (!root.has("map")) root.put("map", new org.json.JSONObject());
            return root;
        } catch (Throwable t) {
            try {
                org.json.JSONObject root = new org.json.JSONObject();
                root.put("event_id", curEventId);
                root.put("map", new org.json.JSONObject());
                return root;
            } catch (Throwable t2) { return new org.json.JSONObject(); }
        }
    }

    private org.json.JSONObject myTarget() {
        try {
            org.json.JSONObject m = targetsRoot().optJSONObject("map");
            if (m == null) return null;
            org.json.JSONObject t = m.optJSONObject(String.valueOf(rank));
            if (t == null) return null;
            if (t.optDouble("score", 0) <= 0) return null;
            return t;
        } catch (Throwable ignored) { return null; }
    }

    private void saveTarget(double score, double warn) {
        try {
            org.json.JSONObject root = targetsRoot();
            org.json.JSONObject m = root.optJSONObject("map");
            if (m == null) { m = new org.json.JSONObject(); root.put("map", m); }
            org.json.JSONObject t = new org.json.JSONObject();
            t.put("score", score);
            t.put("warn", warn);   // 每次保存新建节点 → notifiedWarn / notifiedReached 自然重置
            m.put(String.valueOf(rank), t);
            getSharedPreferences("settings", MODE_PRIVATE).edit()
                    .putString("targets_" + region, root.toString()).apply();
        } catch (Throwable ignored) { }
    }

    private void clearTarget() {
        try {
            org.json.JSONObject root = targetsRoot();
            org.json.JSONObject m = root.optJSONObject("map");
            if (m != null) m.remove(String.valueOf(rank));
            getSharedPreferences("settings", MODE_PRIVATE).edit()
                    .putString("targets_" + region, root.toString()).apply();
        } catch (Throwable ignored) { }
    }

    private void renderTargetBox() {
        if (targetBox == null) return;
        targetBox.removeAllViews();
        targetBox.setBackground(bg(0xFF141D2E, 0xFF26364F, 14));
        org.json.JSONObject t = myTarget();
        TextView tt = new TextView(this);
        tt.setText("◎ " + I18n.t("目标提醒"));
        tt.setTextColor(0xFF9FC4FF);
        tt.setTextSize(14);
        targetBox.addView(tt);
        TextView td = new TextView(this);
        td.setTextSize(12);
        td.setPadding(0, dp(4), 0, 0);
        if (t == null) {
            td.setText(I18n.t("设一个目标分，差多少时提醒你 ▸"));
            td.setTextColor(0xFF8A95A8);
        } else {
            double sc = t.optDouble("score", 0), wn = t.optDouble("warn", 0);
            String txt = I18n.t("目标 ") + fmt(sc)
                    + (wn > 0 ? I18n.t(" · 提前 ") + fmt(wn) : I18n.t(" · 达到时提醒"));
            if (!Double.isNaN(curScore) && curScore > 0) {
                double left = sc - curScore;
                txt += left > 0 ? I18n.t(" · 还差 ") + fmt(left) : I18n.t(" · 已达成");
            }
            td.setText(txt + " ▸");
            td.setTextColor(0xFF8FD18F);
        }
        targetBox.addView(td);
        targetBox.setOnClickListener(v -> showTargetDialog());
    }

    private static String trimNum(double v) {
        if (v == Math.floor(v)) return String.format(java.util.Locale.US, "%.0f", v);
        return String.format(java.util.Locale.US, "%.2f", v);
    }

    private void showTargetDialog() {
        final float d = getResources().getDisplayMetrics().density;
        org.json.JSONObject t = myTarget();
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding((int) (20 * d), (int) (12 * d), (int) (20 * d), (int) (6 * d));

        TextView usage = new TextView(this);
        usage.setText(I18n.t("用法：给该名次设一个目标分（单位：万）。\n后台抓取时会比较当前分：\n · 设了「提前通知分差」→ 还差 ≤ 该分差时提醒\n · 到达/超过目标分也会提醒"));
        usage.setTextColor(0xFF8A95A8);
        usage.setTextSize(12);
        box.addView(usage);

        TextView cur = new TextView(this);
        cur.setText(I18n.t("当前分：") + (Double.isNaN(curScore) ? "—" : fmt(curScore))
                + (curEventId.isEmpty() ? "" : "  (#" + rank + " · " + region.toUpperCase() + ")"));
        cur.setTextColor(0xFFDFE6F2);
        cur.setTextSize(13);
        cur.setPadding(0, (int) (10 * d), 0, (int) (10 * d));
        box.addView(cur);

        TextView l1 = new TextView(this);
        l1.setText(I18n.t("目标分（万）"));
        l1.setTextColor(0xFF8A95A8); l1.setTextSize(12);
        box.addView(l1);
        final android.widget.EditText etScore = new android.widget.EditText(this);
        etScore.setInputType(android.text.InputType.TYPE_CLASS_NUMBER | android.text.InputType.TYPE_NUMBER_FLAG_DECIMAL);
        etScore.setHint("e.g. 21000");
        etScore.setTextColor(0xFFDFE6F2);
        if (t != null) etScore.setText(trimNum(t.optDouble("score", 0) / 10000.0));
        box.addView(etScore);

        TextView l2 = new TextView(this);
        l2.setText(I18n.t("提前通知分差（万，可留空）"));
        l2.setTextColor(0xFF8A95A8); l2.setTextSize(12);
        l2.setPadding(0, (int) (8 * d), 0, 0);
        box.addView(l2);
        final android.widget.EditText etWarn = new android.widget.EditText(this);
        etWarn.setInputType(android.text.InputType.TYPE_CLASS_NUMBER | android.text.InputType.TYPE_NUMBER_FLAG_DECIMAL);
        etWarn.setHint("e.g. 10");
        etWarn.setTextColor(0xFFDFE6F2);
        if (t != null && t.optDouble("warn", 0) > 0) etWarn.setText(trimNum(t.optDouble("warn", 0) / 10000.0));
        box.addView(etWarn);

        android.app.AlertDialog.Builder b = new android.app.AlertDialog.Builder(this)
                .setTitle(I18n.t("目标提醒") + " · #" + rank)
                .setView(box)
                .setPositiveButton(I18n.t("保存"), (dg, w) -> {
                    try {
                        double sc = Double.parseDouble(etScore.getText().toString().trim()) * 10000.0;
                        double wn = 0;
                        String ws = etWarn.getText().toString().trim();
                        if (!ws.isEmpty()) wn = Double.parseDouble(ws) * 10000.0;
                        if (sc <= 0) return;
                        saveTarget(sc, Math.max(0, wn));
                        final String rg = region;
                        new Thread(() -> { try { TargetNotifier.check(RankCurveActivity.this, rg); } catch (Throwable ignored) { } }).start();
                        android.widget.Toast.makeText(this, I18n.t("已保存目标"),
                                android.widget.Toast.LENGTH_SHORT).show();
                        renderTargetBox();
                    } catch (Throwable ignored) { }
                })
                .setNegativeButton(I18n.t("取消"), null);
        if (t != null) {
            b.setNeutralButton(I18n.t("清除"), (dg, w) -> {
                clearTarget();
                renderTargetBox();
            });
        }
        b.show();
    }

    /** [[ts,v],...] → ChartView.Line；x 轴按活动进度归一化（0~1） */
    private ChartView.Line toLine(JSONArray arr, long start, long end, int color, String label) {
        if (arr == null || arr.length() == 0) return null;
        int n = arr.length();
        float[] xs = new float[n], ys = new float[n];
        long[] ts = new long[n];
        double span = Math.max(1, end - start);
        int k = 0;
        for (int i = 0; i < n; i++) {
            JSONArray p = arr.optJSONArray(i);
            if (p == null || p.length() < 2) continue;
            long t = p.optLong(0, 0);
            double v = p.optDouble(1, 0);
            if (t <= 0) continue;
            float x;
            if (end > start && start > 0) x = (float) ((t - start) / span);
            else x = n <= 1 ? 0f : i / (float) (n - 1);
            if (x < 0) x = 0; if (x > 1) x = 1;
            xs[k] = x; ys[k] = (float) v; ts[k] = t; k++;
        }
        if (k == 0) return null;
        if (k < n) {
            float[] x2 = new float[k], y2 = new float[k]; long[] t2 = new long[k];
            System.arraycopy(xs, 0, x2, 0, k); System.arraycopy(ys, 0, y2, 0, k); System.arraycopy(ts, 0, t2, 0, k);
            xs = x2; ys = y2; ts = t2;
        }
        return new ChartView.Line(xs, ys, ts, color, label);
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); }
    }
}
