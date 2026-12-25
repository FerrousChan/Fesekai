package com.minori.pjskborder;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.drawable.GradientDrawable;
import android.content.Intent;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

public class SkActivity extends Activity {
    private String myLang;
    LinearLayout tbl;
    ChartView chart, barChart;
    TextView title, sub;
    JSONObject j;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_sk);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        tbl = findViewById(R.id.sk_tbl);
        chart = findViewById(R.id.sk_chart);
        title = findViewById(R.id.sk_title);
        sub = findViewById(R.id.sk_sub);
        findViewById(R.id.sk_import).setOnClickListener(v -> CacheImport.showDialog(this));
        try {
            j = new JSONObject(getIntent().getStringExtra("json"));
            render();
        } catch (Throwable t) {
            title.setText(I18n.t("玩家名片"));
            sub.setText(I18n.t("数据解析失败: ") + t);
        }
    }

    @Override protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        CacheImport.handle(this, req, res, data);
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private GradientDrawable bg(int fill, int stroke, int rDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        if (stroke != 0) g.setStroke(dp(1), stroke);
        g.setCornerRadius(dp(rDp));
        return g;
    }

    private void render() {
        String region = j.optString("region", "cn").toUpperCase();
        try { chart.setRegionTz(region); } catch (Throwable ignored) { }
        String name = j.optString("name", "");
        title.setText(I18n.t("玩家名片 #") + j.optInt("rank") + " · " + region + " · " + name);
        sub.setText("ID " + j.optString("userId") + I18n.t(" · 单指滑值 · 双指缩放/平移 · 双击时间轴"));

        boolean hasChurn = j.has("growth_1h");
        LinearLayout chips = new LinearLayout(this);
        chips.setOrientation(LinearLayout.HORIZONTAL);
        if (hasChurn) {
            chips.addView(chip(I18n.t("分数"), ChartView.fmt(j.optDouble("score", 0)), 0xFF6F9BFF, "score"));
            chips.addView(chip(I18n.t("1h速"), fmtd("growth_1h"), 0xFF8FD18F, "speed"));
            chips.addView(chip(I18n.t("1h周回"), fmtd("churn_1h"), 0xFF5EEAD4, "c1h"));
            chips.addView(chip(I18n.t("48h周回"), fmtd("churn_48h"), 0xFFC9A7FF, "c48h"));
        } else {
            JSONObject ln = j.optJSONObject("line");
            chips.addView(chip(I18n.t("分数"), ChartView.fmt(j.optDouble("score", 0)), 0xFF6F9BFF, null));
            boolean lnSpeedNull = ln == null || !ln.has("speed") || ln.isNull("speed");
            chips.addView(chip(I18n.t("15min×4时速"), lnSpeedNull ? I18n.t("数据不足")
                    : ChartView.fmt(ln.optDouble("speed", 0)), 0xFF8AB4FF, null));
            chips.addView(chip(I18n.t("1h增量"), ln == null ? "—" : ChartView.fmt(ln.optDouble("d1h", 0)), 0xFF5EEAD4, null));
            chips.addView(chip(I18n.t("24h增量"), ln == null ? "—" : ChartView.fmt(ln.optDouble("d24h", 0)), 0xFFDFE6F2, null));
        }
        tbl.addView(chips);

        // 小时周回曲线
        JSONArray hourly = j.optJSONArray("hourly");
        if (hourly != null && hourly.length() > 1) {
            float[] xs = new float[hourly.length()], ys = new float[hourly.length()];
            long[] ht = new long[hourly.length()];
            for (int i = 0; i < hourly.length(); i++) {
                JSONObject h = hourly.optJSONObject(i);
                xs[i] = i / (float) (hourly.length() - 1);
                ys[i] = (float) h.optDouble("c", 0);
                ht[i] = h.optLong("t", 0);
            }
            chart.setData(xs, ys, ht);
        } else {
            chart.setVisibility(View.GONE);
        }

        // 信息卡
        LinearLayout info = card();
        addInfo(info, I18n.t("玩家"), name);
        addInfo(info, I18n.t("签名"), j.optString("word", "—"));
        String lv = "Lv." + j.optInt("level", 0);
        if (j.optInt("masterRank", 0) > 0) lv += I18n.t(" · 大师 ") + j.optInt("masterRank", 0);
        addInfo(info, I18n.t("等级"), lv);
        addInfo(info, I18n.t("称号"), j.optInt("honors", 0) + I18n.t(" 个"));
        if (j.has("parking")) addInfo(info, I18n.t("暂停次数"), j.optInt("parking") + I18n.t(" 次"));
        tbl.addView(info);

        // 全周回网格
        JSONObject weeks = j.optJSONObject("weeks");
        if (weeks != null && weeks.optJSONArray("counts") != null) {
            JSONArray cs = weeks.optJSONArray("counts");
            LinearLayout box = card();
            TextView hd = new TextView(this);
            hd.setText(I18n.t("全周回  ·  ") + weeks.optInt("n") + I18n.t(" 小时 · 合计 ") + weeks.optInt("total")
                    + I18n.t(" · 峰值 ") + weeks.optInt("peak"));
            hd.setTextColor(0xFFDFE6F2); hd.setTextSize(13);
            box.addView(hd);
            int max = Math.max(1, weeks.optInt("peak"));
            int COLS = 12;
            LinearLayout row = null;
            for (int i = 0; i < cs.length(); i++) {
                if (i % COLS == 0) {
                    row = new LinearLayout(this);
                    row.setOrientation(LinearLayout.HORIZONTAL);
                    LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
                    rlp.topMargin = dp(4);
                    box.addView(row, rlp);
                }
                int v = cs.optInt(i);
                TextView cell = new TextView(this);
                cell.setText(String.valueOf(v));
                cell.setGravity(Gravity.CENTER);
                cell.setTextSize(10);
                cell.setPadding(0, dp(3), 0, dp(3));
                double t = v / (double) max;
                int col = t > 0.66 ? 0xFF7C3AED : (t > 0.33 ? 0xFF2563EB : (v > 0 ? 0xFF1E40AF : 0xFF152040));
                cell.setBackground(bg(col, 0, 4));
                cell.setTextColor(v > 0 ? 0xFFFFFFFF : 0xFF6C788C);
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
                lp.rightMargin = dp(2);
                row.addView(cell, lp);
            }
            tbl.addView(box);
        }

        // 近 1 小时（按分钟分桶）柱状
        JSONArray buckets = j.optJSONArray("buckets");
        if (buckets != null && buckets.length() > 1) {
            LinearLayout box = card();
            TextView hd = new TextView(this);
            hd.setText(I18n.t("最近分数变化（近 1 小时） · ") + j.optInt("rsc_n") + " 次 · "
                    + ChartView.fmt(j.optDouble("rsc_sum", 0)));
            hd.setTextColor(0xFFDFE6F2); hd.setTextSize(13);
            box.addView(hd);
            barChart = new ChartView(this);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, dp(150));
            lp.topMargin = dp(6);
            barChart.setLayoutParams(lp);
            float[] xs = new float[buckets.length()], ys = new float[buckets.length()];
            long[] ts = new long[buckets.length()];
            long t0 = j.optLong("t0", System.currentTimeMillis() - 3600000L);
            for (int i = 0; i < buckets.length(); i++) {
                xs[i] = i / (float) (buckets.length() - 1);
                ys[i] = (float) buckets.optDouble(i, 0);
                ts[i] = (t0 + i * 60000L) / 1000L;
            }
            box.addView(barChart);
            barChart.setData(xs, ys, ts);
            tbl.addView(box);
        }

        // 最近变化列表
        JSONArray recent = j.optJSONArray("recent");
        if (recent != null && recent.length() > 0) {
            LinearLayout box = card();
            TextView hd = new TextView(this);
            hd.setText(I18n.t("最近得分变化"));
            hd.setTextColor(0xFF8A95A8); hd.setTextSize(12);
            box.addView(hd);
            SimpleDateFormat fmt = new SimpleDateFormat("HH:mm", Locale.getDefault());
            int start = Math.max(0, recent.length() - 8);
            for (int i = recent.length() - 1; i >= start; i--) {
                JSONObject r = recent.optJSONObject(i);
                LinearLayout row = new LinearLayout(this);
                row.setOrientation(LinearLayout.HORIZONTAL);
                row.setPadding(0, dp(4), 0, dp(4));
                TextView t1 = new TextView(this);
                t1.setText(fmt.format(new Date(r.optLong("t", 0))));
                t1.setTextColor(0xFF8A95A8); t1.setTextSize(12);
                t1.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
                row.addView(t1);
                TextView t2 = new TextView(this);
                t2.setText("+" + ChartView.fmt(r.optDouble("d", 0)));
                t2.setTextColor(0xFF8FD18F); t2.setTextSize(12);
                row.addView(t2);
                box.addView(row);
            }
            tbl.addView(box);
        }
    }

    private LinearLayout card() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(16), dp(10), dp(16), dp(10));
        box.setBackground(bg(0xFF141D2E, 0xFF26364F, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(12);
        box.setLayoutParams(lp);
        return box;
    }

    private String fmtd(String key) {
        if (!j.has(key) || j.isNull(key)) return "—";
        return ChartView.fmt(j.optDouble(key, 0));
    }

    private LinearLayout chip(String k, String v, int color, final String key) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(8), dp(8), dp(8), dp(8));
        box.setBackground(bg(0xFF141D2E, 0xFF26364F, 14));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
        lp.rightMargin = dp(6);
        box.setLayoutParams(lp);
        TextView tk = new TextView(this);
        tk.setText(k); tk.setTextColor(0xFF8A95A8); tk.setTextSize(10);
        box.addView(tk);
        TextView tv = new TextView(this);
        tv.setText(v); tv.setTextColor(color); tv.setTextSize(14);
        tv.setPadding(0, dp(2), 0, 0);
        box.addView(tv);
        if (key != null) box.setOnClickListener(vw -> showChart(key, k));
        return box;
    }

    /** 点数据框 → 弹对应曲线 */
    private void showChart(String key, String label) {
        try {
            float[] xs, ys; long[] ts = null;
            JSONArray buckets = j.optJSONArray("buckets");
            JSONArray hourly = j.optJSONArray("hourly");
            if ("score".equals(key) && buckets != null) {
                xs = new float[buckets.length()]; ys = new float[buckets.length()]; ts = new long[buckets.length()];
                long t0 = j.optLong("t0", System.currentTimeMillis() - 3600000L);
                double cum = 0;
                for (int i = 0; i < buckets.length(); i++) {
                    cum += buckets.optDouble(i, 0);
                    xs[i] = i / (float) (buckets.length() - 1);
                    ys[i] = (float) cum;
                    ts[i] = (t0 + i * 60000L) / 1000L;
                }
            } else if ("speed".equals(key) && buckets != null) {
                xs = new float[buckets.length()]; ys = new float[buckets.length()]; ts = new long[buckets.length()];
                long t0 = j.optLong("t0", System.currentTimeMillis() - 3600000L);
                for (int i = 0; i < buckets.length(); i++) {
                    xs[i] = i / (float) (buckets.length() - 1);
                    ys[i] = (float) buckets.optDouble(i, 0);
                    ts[i] = (t0 + i * 60000L) / 1000L;
                }
            } else if (("c1h".equals(key) || "c48h".equals(key)) && hourly != null) {
                int n = "c1h".equals(key) ? Math.min(24, hourly.length()) : hourly.length();
                int off = hourly.length() - n;
                xs = new float[n]; ys = new float[n]; ts = new long[n];
                for (int i = 0; i < n; i++) {
                    JSONObject h = hourly.optJSONObject(off + i);
                    xs[i] = n > 1 ? i / (float) (n - 1) : 0;
                    ys[i] = (float) h.optDouble("c", 0);
                    ts[i] = h.optLong("t", 0);
                }
            } else {
                Toast.makeText(this, I18n.t("这项没有历史序列～"), Toast.LENGTH_SHORT).show();
                return;
            }
            ChartView cv = new ChartView(this);
            cv.setData(xs, ys, ts);
            LinearLayout wrap = new LinearLayout(this);
            wrap.setOrientation(LinearLayout.VERTICAL);
            wrap.setPadding(dp(12), dp(10), dp(12), dp(10));
            wrap.setBackgroundColor(0xFF101827);
            wrap.addView(cv, new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, dp(260)));
            new AlertDialog.Builder(this).setTitle(label).setView(wrap)
                    .setPositiveButton(I18n.t("关闭"), null).show();
        } catch (Throwable t) {
            Toast.makeText(this, I18n.t("出图失败: ") + t, Toast.LENGTH_SHORT).show();
        }
    }

    private void addInfo(LinearLayout parent, String k, String v) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(6), 0, dp(6));
        TextView tk = new TextView(this);
        tk.setText(k); tk.setTextColor(0xFF8A95A8); tk.setTextSize(12);
        tk.setLayoutParams(new LinearLayout.LayoutParams(dp(70), LinearLayout.LayoutParams.WRAP_CONTENT));
        row.addView(tk);
        TextView tv = new TextView(this);
        tv.setText(v); tv.setTextColor(0xFFDFE6F2); tv.setTextSize(12);
        tv.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        row.addView(tv);
        parent.addView(row);
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
