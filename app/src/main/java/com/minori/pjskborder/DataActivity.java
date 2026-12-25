package com.minori.pjskborder;

import android.app.Activity;
import android.content.SharedPreferences;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.res.Configuration;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

public class DataActivity extends Activity {
    private String myLang;
    String mode = "predict", region = "cn";
    int rank = 100;
    ChartView chart;
    LinearLayout tbl;
    TextView title, sub, btnReset, btnFs;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_data);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        mode = getIntent().getStringExtra("mode");
        if (mode == null) mode = "predict";
        region = getIntent().getStringExtra("region");
        if (region == null) region = "cn";
        rank = getIntent().getIntExtra("rank", 100);
        chart = findViewById(R.id.d_chart);
        chartBox = findViewById(R.id.d_chart_box);
        try { chart.setRegionTz(region); } catch (Throwable ignored) { }
        tbl = findViewById(R.id.d_tbl);
        title = findViewById(R.id.d_title);
        sub = findViewById(R.id.d_sub);
        btnReset = findViewById(R.id.d_reset);
        btnFs = findViewById(R.id.d_fs);
        if (getResources().getConfiguration().orientation == Configuration.ORIENTATION_LANDSCAPE) {
            try {
                android.view.View chartBox = (android.view.View) chart.getParent();
                LinearLayout.LayoutParams lp = (LinearLayout.LayoutParams) chartBox.getLayoutParams();
                lp.height = 0;
                lp.weight = 1;
                chartBox.setLayoutParams(lp);
                if (tbl.getParent() instanceof android.view.View) {
                    ((android.view.View) tbl.getParent()).setVisibility(View.GONE);
                }
            } catch (Throwable ignored) { }
        }
        btnReset.setOnClickListener(v -> chart.resetZoom());
        findViewById(R.id.d_import).setOnClickListener(v -> CacheImport.showDialog(this));
        btnFs.setOnClickListener(v -> toggleLandscape());
        Fx.press(btnReset);
        Fx.press(btnFs);
        if ("track".equals(mode)) {
            sp = getSharedPreferences("settings", MODE_PRIVATE);
            loadTrackPrefs();
            int r0 = getIntent().getIntExtra("rank", 0);
            if (r0 > 0 && !tracked.contains(r0)) {
                tracked.add(r0);
                trackCols.add((tracked.size() - 1) % PALETTE.length);
                saveTrackPrefs();
            }
            TextView add = findViewById(R.id.d_add);
            add.setVisibility(View.VISIBLE);
            add.setText(I18n.t("＋ 新建"));
            add.setOnClickListener(v -> openTrackPicker());
            chart.onEmptyClick = () -> { if (tracked.isEmpty()) openTrackPicker(); };
            histBtn = findViewById(R.id.d_hist);
            histList = findViewById(R.id.d_hist_list);
            histBtn.setVisibility(View.VISIBLE);
            histBtn.setText(I18n.t("往期 ▾"));
            histBtn.setOnClickListener(v -> {
                if (histList.getVisibility() == View.VISIBLE) histList.setVisibility(View.GONE);
                else { loadTrackArchiveList(); histList.setVisibility(View.VISIBLE); }
            });
            diffBtn = findViewById(R.id.d_diff);
            if (diffBtn != null) {
                diffBtn.setVisibility(View.VISIBLE);
                diffBtn.setText(I18n.t("差值 □"));
                diffBtn.setOnClickListener(v -> {
                    diffMode = !diffMode;
                    diffBtn.setText(I18n.t(diffMode ? "差值 ☑" : "差值 □"));
                    applyTrackChart(false);
                });
            }
            View sortRow = findViewById(R.id.d_sort_row);
            sortBtn = findViewById(R.id.d_sort);
            if (sortRow != null) sortRow.setVisibility(View.VISIBLE);
            if (sortBtn != null) {
                sortBtn.setText(I18n.t("□ 排序"));
                sortBtn.setOnClickListener(v -> {
                    sortMode = !sortMode;
                    sortSel = -1;
                    sortBtn.setText(I18n.t(sortMode ? "☑ 排序" : "□ 排序"));
                    refreshSortUI();
                });
            }
        }
        load();
    }

    @Override protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (CacheImport.handle(this, req, res, data)) load();
    }

    private void toggleLandscape() {
        boolean land = getResources().getConfiguration().orientation == Configuration.ORIENTATION_LANDSCAPE;
        setRequestedOrientation(land ? ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
                : ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
    }

    android.view.View chartBox;

    private void setChartVisible(boolean v) {
        chart.setVisibility(v ? View.VISIBLE : View.GONE);
        if (chartBox != null) chartBox.setVisibility(v ? View.VISIBLE : View.GONE);
    }

    private String fieldText(JSONObject o, String key) {
        if (o == null || !o.has(key) || o.isNull(key)) return I18n.t("数据不足");
        return ChartView.fmt(o.optDouble(key, 0));
    }

    private String deltaText(double v) {
        return Double.isNaN(v) ? I18n.t("数据不足") : ChartView.fmt(v);
    }

    /** 时速展示：speed 为 null → 数据不足 */
    private String speedText(JSONObject it) {
        if (it == null || !it.has("speed") || it.isNull("speed")) return I18n.t("数据不足");
        double v = it.optDouble("speed", 0);
        return v > 0 ? ChartView.fmt(v) : "—";
    }

    private String speedBigText(JSONObject it) {
        if (it == null || !it.has("speed") || it.isNull("speed")) return I18n.t("数据不足");
        return ChartView.fmt(it.optDouble("speed", 0));
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private GradientDrawable bg(int fill, int stroke, int rDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        if (stroke != 0) g.setStroke(dp(1), stroke);
        g.setCornerRadius(dp(rDp));
        return g;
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

    private void load() {
        String R = region.toUpperCase();
        title.setText(titleFor(R));
        try {
            File f = new File(getFilesDir(), "pjsk/cache_" + region + ".json");
            if (!f.exists()) {
                if ("track".equals(mode)) {
                    btnReset.setVisibility(View.VISIBLE);
                    btnFs.setVisibility(View.VISIBLE);
                    sub.setText(I18n.t("暂无数据 —— 先去榜线点刷新"));
                    renderTrack(new JSONObject());
                    return;
                }
                sub.setText(I18n.t("暂无数据 —— 先去榜线点刷新")); btnReset.setVisibility(View.GONE); btnFs.setVisibility(View.GONE); return;
            }
            JSONObject c = new JSONObject(readFile(f));
            sub.setText(I18n.t("更新 ") + c.optString("updated") + " (" + Tz.labelFor(region) + ")");
            btnReset.setVisibility("track".equals(mode) ? View.VISIBLE : View.GONE);
            btnFs.setVisibility("track".equals(mode) ? View.VISIBLE : View.GONE);
            if ("track".equals(mode)) { renderTrack(c); return; }
            if ("speed".equals(mode) || "day".equals(mode)) { renderSpeed(c); return; }

            setChartVisible(false);
            JSONArray items = c.optJSONArray("items");
            JSONObject lp = c.optJSONObject("last_predictions");
            JSONObject local = lp != null ? lp.optJSONObject("local") : null;
            JSONObject moe = lp != null ? lp.optJSONObject("moe") : null;
            if (items == null) return;
            if ("predict".equals(mode)) {
                renderPredict(items, local, moe);
            } else {
                tbl.removeAllViews();
                for (int i = 0; i < items.length(); i++) {
                    JSONObject it = items.optJSONObject(i);
                    int rk = it.optInt("rank");
                    String score = ChartView.fmt(it.optDouble("score", 0));
                    String speed = speedBigText(it);
                    tbl.addView(addCard(rk, speed, "#8fd18f", "当前分 " + score, "", rk, 0xFF9fb0c8, 0xFF9fb0c8, "speed"));
                }
            }
        } catch (Throwable t) {
            sub.setText(I18n.t("读取失败: ") + t);
        }
    }

    private String titleFor(String R) {
        if ("track".equals(mode)) return I18n.t("追踪 · ") + R;
        if ("speed".equals(mode)) return I18n.t("时速 · ") + R;
        if ("day".equals(mode)) return I18n.t("日速") + " · " + R;
        return I18n.t("预测 · ") + R;
    }

    // ==================== 档位分组折叠（预测 / 时速 / 日速 共用；分组同 RankPicker） ====================
    private static final int[][] PRED_GROUPS = {{1, 10}, {11, 20}, {21, 30}, {31, 40}, {41, 50}, {51, 100}};
    private static final int PRED_GRP_REST = 101;

    private static int predGroupIdOf(int rk) {
        for (int[] g : PRED_GROUPS) if (rk >= g[0] && rk <= g[1]) return g[0];
        return PRED_GRP_REST;
    }

    private static String predGroupLabel(int id) {
        if (id == PRED_GRP_REST) return I18n.t("100 以后");
        for (int[] g : PRED_GROUPS) if (g[0] == id) return g[0] + " ~ " + g[1];
        return String.valueOf(id);
    }

    /** 读取某模块上次的展开组（pref: predict / speed / day）；首次默认只展开 1~10 */
    private java.util.HashSet<Integer> loadGroupOpen(String pref) {
        java.util.HashSet<Integer> set = new java.util.HashSet<>();
        try {
            SharedPreferences sp2 = getSharedPreferences("settings", MODE_PRIVATE);
            String key = pref + "_open_" + region;
            if (!sp2.contains(key)) { set.add(1); return set; }
            for (String x : sp2.getString(key, "").split(",")) {
                x = x.trim();
                if (x.isEmpty()) continue;
                try { set.add(Integer.parseInt(x)); } catch (Exception ignored) { }
            }
        } catch (Throwable ignored) { }
        return set;
    }

    private void saveGroupOpen(String pref, java.util.HashSet<Integer> set) {
        try {
            java.util.ArrayList<Integer> ls = new java.util.ArrayList<>(set);
            java.util.Collections.sort(ls);
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < ls.size(); i++) { if (i > 0) sb.append(","); sb.append(ls.get(i)); }
            getSharedPreferences("settings", MODE_PRIVATE).edit()
                    .putString(pref + "_open_" + region, sb.toString()).apply();
        } catch (Throwable ignored) { }
    }

    /** 通用分组折叠渲染：arr 里每项要有 rank；maker 生成卡片 */
    private void renderGrouped(JSONArray arr, String pref,
                               java.util.function.Function<JSONObject, LinearLayout> maker) {
        tbl.removeAllViews();
        java.util.TreeMap<Integer, java.util.List<JSONObject>> buckets = new java.util.TreeMap<>();
        for (int i = 0; i < arr.length(); i++) {
            JSONObject it = arr.optJSONObject(i);
            if (it == null) continue;
            int gid = predGroupIdOf(it.optInt("rank"));
            java.util.List<JSONObject> ls = buckets.get(gid);
            if (ls == null) { ls = new java.util.ArrayList<>(); buckets.put(gid, ls); }
            ls.add(it);
        }
        final java.util.HashSet<Integer> open = loadGroupOpen(pref);
        for (final int gid : buckets.keySet()) {
            final LinearLayout children = new LinearLayout(this);
            children.setOrientation(LinearLayout.VERTICAL);
            for (JSONObject it : buckets.get(gid)) {
                LinearLayout card = maker.apply(it);
                if (card != null) children.addView(card);
            }
            boolean isOpen = open.contains(gid);
            children.setVisibility(isOpen ? View.VISIBLE : View.GONE);

            final TextView head = new TextView(this);
            final String base = predGroupLabel(gid);
            head.setText(base + "   " + (isOpen ? "▾" : "▸"));
            head.setTextColor(0xFF9FC4FF);
            head.setTextSize(15);
            head.setPadding(dp(6), dp(20), dp(6), dp(20));
            head.setOnClickListener(v -> {
                boolean nowOpen = children.getVisibility() != View.VISIBLE;
                children.setVisibility(nowOpen ? View.VISIBLE : View.GONE);
                head.setText(base + "   " + (nowOpen ? "▾" : "▸"));
                if (nowOpen) open.add(gid); else open.remove(gid);
                saveGroupOpen(pref, open);
            });
            tbl.addView(head);
            tbl.addView(children);
        }
    }

    private void renderPredict(JSONArray items, final JSONObject local, final JSONObject moe) {
        renderGrouped(items, "predict", it -> {
            int rk = it.optInt("rank");
            String score = ChartView.fmt(it.optDouble("score", 0));
            String speed = speedBigText(it);
            double lv = local != null ? local.optDouble(String.valueOf(rk), 0) : 0;
            double mv = it.optDouble("prediction", 0);
            if (mv == 0 && moe != null) mv = moe.optDouble(String.valueOf(rk), 0);
            return addCard(rk, score, "#eef3ff", I18n.t("时速 ") + speed,
                    I18n.t("预测 ") + ChartView.fmt(lv) + "  ·  " + ChartView.fmt(mv), rk,
                    0xFF8fd18f, 0xFFc9a7ff, "predict");
        });
    }

    /** 时速（15min×4 + 1h增量）/ 日速（1h×24 + 24h增量）——数据由 Python speed_rows 计算（全部档位，和榜线一致） */
    private void renderSpeed(JSONObject c) {
        setChartVisible(false);
        tbl.removeAllViews();
        new Thread(() -> {
            try {
                String js = com.chaquo.python.Python.getInstance().getModule("app_main")
                        .callAttr("speed_rows", region, mode).toString();
                JSONArray arr = new JSONArray(js);
                final boolean day = "day".equals(mode);
                runOnUiThread(() -> renderGrouped(arr, day ? "day" : "speed", r -> {
                    int rk = r.optInt("rank");
                    boolean na = !day && (!r.has("speed") || r.isNull("speed"));
                    String big = day ? fieldText(r, "speed24") : speedBigText(r);
                    String cur = ChartView.fmt(r.optDouble("cur", 0));
                    String d = fieldText(r, day ? "d24h" : "d1h");
                    String l1 = I18n.t("当前分 ") + cur;
                    String l2 = I18n.t(day ? "24h增量" : "1h增量") + " " + d;
                    return addCard(rk, big, na ? "#9FB0C8" : "#8fd18f", l1, l2, rk, 0xFF9fb0c8, 0xFF8fd18f, "speed");
                }));
            } catch (Throwable t) {
                runOnUiThread(() -> sub.setText(I18n.t("读取失败: ") + t));
            }
        }).start();
    }

    /** 卡片：左列（名次徽章 + 大字），右列（两行彩字），最右 › —— 返回卡片，由调用方 addView */
    private LinearLayout addCard(int rank, String big, String bigColor, String line1, String line2, int rankClick,
                                 int c1, int c2, String curveMode) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.HORIZONTAL);
        card.setPadding(dp(14), dp(12), dp(10), dp(12));
        card.setBackground(bg(0xFF141D2E, 0xFF26364F, 18));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(10);
        card.setLayoutParams(lp);

        LinearLayout left = new LinearLayout(this);
        left.setOrientation(LinearLayout.VERTICAL);
        left.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));

        TextView badge = new TextView(this);
        badge.setText("#" + rank);
        badge.setTextColor(0xFF9FC4FF);
        badge.setTextSize(12);
        badge.setGravity(Gravity.CENTER);
        badge.setPadding(dp(10), dp(3), dp(10), dp(3));
        badge.setBackground(bg(0xFF1D3557, 0, 10));
        left.addView(badge);

        TextView tvBig = new TextView(this);
        tvBig.setText(big);
        tvBig.setTextColor(android.graphics.Color.parseColor(bigColor));
        tvBig.setTextSize(19);
        tvBig.setPadding(0, dp(6), 0, 0);
        left.addView(tvBig);
        card.addView(left);

        LinearLayout right = new LinearLayout(this);
        right.setOrientation(LinearLayout.VERTICAL);
        right.setGravity(Gravity.END);
        TextView l1 = new TextView(this);
        l1.setText(line1); l1.setTextColor(c1); l1.setTextSize(12);
        right.addView(l1);
        if (line2 != null && !line2.isEmpty()) {
            TextView l2 = new TextView(this);
            l2.setText(line2); l2.setTextColor(c2); l2.setTextSize(12);
            l2.setPadding(0, dp(6), 0, 0);
            right.addView(l2);
        }
        card.addView(right);

        TextView chev = new TextView(this);
        chev.setText("›");
        chev.setTextColor(0xFF5D6F8C);
        chev.setTextSize(20);
        chev.setPadding(dp(8), 0, 0, 0);
        chev.setGravity(Gravity.CENTER_VERTICAL);
        card.addView(chev);

        card.setOnClickListener(v -> {
            Intent it = new Intent(this, RankCurveActivity.class);
            it.putExtra("region", region);
            it.putExtra("rank", rankClick);
            it.putExtra("mode", curveMode);
            startActivity(it);
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        return card;
    }

    // ==================== 追踪页（多线对比） ====================
    private SharedPreferences sp;
    private final java.util.ArrayList<Integer> tracked = new java.util.ArrayList<>();
    private final java.util.ArrayList<Integer> trackCols = new java.util.ArrayList<>();
    private static final int[] PALETTE = {0xFF6F9BFF, 0xFF8FD18F, 0xFFC9A7FF, 0xFFFFB86B, 0xFFFF7B9C};
    private static final int MAX_TRACK = 5;
    private int highlightIdx = -1;
    private JSONObject trackCache;
    String trackArchiveFile = null;   // null = 当前活动；否则 = data/archive 文件名
    TextView histBtn;
    LinearLayout histList;
    boolean sortMode = false;         // 排序模式：点两张卡片交换顺序
    int sortSel = -1;                 // 排序模式下已选中的卡片下标
    TextView sortBtn;
    boolean diffMode = false;         // 差值视图：曲线 = 该档 − 首位
    TextView diffBtn;
    final java.util.HashSet<Integer> expandedRanks = new java.util.HashSet<>();
    private final java.util.ArrayList<LinearLayout> trackCards = new java.util.ArrayList<>();
    private final java.util.ArrayList<TextView> trackDots = new java.util.ArrayList<>();

    private void loadTrackArchiveList() {
        histList.removeAllViews();
        new Thread(() -> {
            try {
                String js = com.chaquo.python.Python.getInstance().getModule("app_main")
                        .callAttr("archive_list", region).toString();
                JSONObject res = new JSONObject(js);
                JSONObject curO = res.optJSONObject("current");
                JSONArray arr0 = res.optJSONArray("list");
                final JSONArray arr = arr0 == null ? new JSONArray() : arr0;
                runOnUiThread(() -> {
                    histList.removeAllViews();
                    if (curO != null && curO.optInt("event_id", 0) > 0) {
                        final int ceid = curO.optInt("event_id");
                        TextView cur = new TextView(this);
                        cur.setText(region.toUpperCase() + " #" + ceid + " · " + curO.optString("name")
                                + " · " + I18n.t("进行中"));
                        cur.setTextColor(trackArchiveFile == null ? 0xFF8FD18F : 0xFFCFDCF5);
                        cur.setTextSize(13);
                        cur.setSingleLine(true);
                        cur.setPadding(dp(8), dp(8), dp(8), dp(8));
                        cur.setOnClickListener(v -> {
                            histList.setVisibility(View.GONE);
                            if (trackArchiveFile != null) {
                                trackArchiveFile = null;
                                load();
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
                        tv.setTextColor(fn.equals(trackArchiveFile) ? 0xFF8FD18F : 0xFFCFDCF5);
                        tv.setTextSize(13);
                        tv.setSingleLine(true);
                        tv.setPadding(dp(8), dp(8), dp(8), dp(8));
                        tv.setOnClickListener(v -> {
                            histList.setVisibility(View.GONE);
                            trackArchiveFile = fn;
                            loadTrackArchive(fn);
                        });
                        histList.addView(tv);
                    }
                });
            } catch (Throwable t) { }
        }).start();
    }

    private void loadTrackArchive(final String fname) {
        sub.setText(I18n.t("加载往期…"));
        new Thread(() -> {
            try {
                String js = com.chaquo.python.Python.getInstance().getModule("app_main")
                        .callAttr("archive_view", region, fname).toString();
                final JSONObject c = new JSONObject(js);
                runOnUiThread(() -> {
                    title.setText(titleFor(region.toUpperCase()) + " · " + I18n.t("往期"));
                    renderTrack(c);
                });
            } catch (Throwable t) {
                runOnUiThread(() -> sub.setText(I18n.t("读取失败: ") + t));
            }
        }).start();
    }

    private void loadTrackPrefs() {
        try {
            tracked.clear(); trackCols.clear();
            String a = sp.getString("track_ranks_" + region, "");
            String b = sp.getString("track_cols_" + region, "");
            String[] as = a.split(","), bs = b.split(",");
            for (int i = 0; i < as.length; i++) {
                String x = as[i].trim();
                if (x.isEmpty()) continue;
                int rk = Integer.parseInt(x);
                if (rk > 0 && !tracked.contains(rk)) {
                    tracked.add(rk);
                    trackCols.add(i < bs.length && !bs[i].trim().isEmpty()
                            ? (Integer.parseInt(bs[i].trim()) % PALETTE.length) : (tracked.size() - 1) % PALETTE.length);
                }
            }
        } catch (Throwable ignored) { }
    }

    private void saveTrackPrefs() {
        try {
            StringBuilder a = new StringBuilder(), b = new StringBuilder();
            for (int i = 0; i < tracked.size(); i++) {
                if (i > 0) { a.append(","); b.append(","); }
                a.append(tracked.get(i));
                b.append(i < trackCols.size() ? trackCols.get(i) : 0);
            }
            sp.edit().putString("track_ranks_" + region, a.toString())
                    .putString("track_cols_" + region, b.toString()).apply();
        } catch (Throwable ignored) { }
    }

    private int colorOf(int i) {
        int c = (i >= 0 && i < trackCols.size()) ? trackCols.get(i) : i;
        return PALETTE[Math.abs(c) % PALETTE.length];
    }

    private void openTrackPicker() {
        java.util.List<Integer> rs = new java.util.ArrayList<>();
        for (int r = 1; r <= 100; r++) rs.add(r);
        for (int t : new int[]{200, 300, 400, 500, 1000, 1500, 2000, 3000, 4000, 5000, 10000, 30000, 100000})
            rs.add(t);
        RankPicker.show(this, rs, rk -> addTracked(rk), z -> askTrackRank());
    }

    private void askTrackRank() {
        android.widget.EditText et = new android.widget.EditText(this);
        et.setHint(I18n.t("输入名次（1~100000）"));
        new android.app.AlertDialog.Builder(this).setTitle(I18n.t("追踪 · 自定义档位")).setView(et)
                .setPositiveButton(I18n.t("确定"), (d, w) -> {
                    try { addTracked(Integer.parseInt(et.getText().toString().trim())); } catch (Exception ignored) { }
                }).setNegativeButton(I18n.t("取消"), null).show();
    }

    private void addTracked(int rk) {
        if (rk <= 0) return;
        if (tracked.contains(rk)) {
            android.widget.Toast.makeText(this, I18n.t("已添加"), android.widget.Toast.LENGTH_SHORT).show();
            return;
        }
        if (tracked.size() >= MAX_TRACK) {
            android.widget.Toast.makeText(this, I18n.t("最多 ") + MAX_TRACK + I18n.t(" 个"), android.widget.Toast.LENGTH_SHORT).show();
            return;
        }
        tracked.add(rk);
        trackCols.add((tracked.size() - 1) % PALETTE.length);
        sortSel = -1;
        saveTrackPrefs();
        renderTrack(trackCache != null ? trackCache : new JSONObject());
    }

    private void deleteTracked(int i) {
        if (i < 0 || i >= tracked.size()) return;
        sortSel = -1;
        tracked.remove(i);
        if (i < trackCols.size()) trackCols.remove(i);
        if (highlightIdx == i) highlightIdx = -1;
        else if (highlightIdx > i) highlightIdx--;
        saveTrackPrefs();
        applyTrackChart(false);
        rebuildCards();
    }

    private void cycleColor(int i) {
        if (i < 0 || i >= tracked.size()) return;
        while (trackCols.size() <= i) trackCols.add(0);
        trackCols.set(i, (trackCols.get(i) + 1) % PALETTE.length);
        saveTrackPrefs();
        // 只改颜色，不重建
        int c = colorOf(i);
        chart.setLineColor(i, c);
        if (i < trackDots.size()) trackDots.get(i).setTextColor(c);
        if (i < trackCards.size())
            trackCards.get(i).setBackground(bg(0xFF141D2E, highlightIdx == i ? c : 0xFF26364F, 16));
    }

    private static JSONObject itemOf(JSONArray items, int rk) {
        if (items == null) return null;
        for (int i = 0; i < items.length(); i++) {
            JSONObject it = items.optJSONObject(i);
            if (it != null && it.optInt("rank") == rk) return it;
        }
        return null;
    }

    private String fmtTs(long t) {
        if (t <= 0) return "—";
        long ms = t < 100000000000L ? t * 1000L : t;
        return Tz.fmt(region, ms, "MM-dd HH:mm") + " (" + Tz.labelFor(region) + ")";
    }

    private void renderTrack(JSONObject c) {
        if (c == null) c = new JSONObject();
        trackCache = c;
        setChartVisible(true);
        sub.setText(I18n.t("更新 ") + c.optString("updated") + " (" + Tz.labelFor(region) + ")"
                + I18n.t(" · 单指滑值 · 双指缩放/平移 · 双击时间轴"));
        applyTrackChart(true);
        rebuildCards();
    }

    /** 把 tracked/trackCols 应用到 ChartView（animate=false 时不播动画） */
    private void applyTrackChart(boolean animate) {
        JSONObject c = trackCache != null ? trackCache : new JSONObject();
        JSONArray samples = c.optJSONArray("samples");
        java.util.List<ChartView.Line> ls = new java.util.ArrayList<>();
        String baseKey = tracked.isEmpty() ? null : String.valueOf(tracked.get(0));
        for (int i = 0; i < tracked.size(); i++) {
            int rk = tracked.get(i);
            String key = String.valueOf(rk);
            java.util.List<Float> xx = new java.util.ArrayList<>(), yy = new java.util.ArrayList<>();
            java.util.List<Long> tt = new java.util.ArrayList<>();
            if (samples != null) for (int j = 0; j < samples.length(); j++) {
                JSONObject s = samples.optJSONObject(j);
                JSONObject ss = s == null ? null : s.optJSONObject("s");
                if (ss == null || !ss.has(key)) continue;
                double yv;
                if (diffMode && baseKey != null) {
                    if (!ss.has(baseKey)) continue;
                    yv = ss.optDouble(key, 0) - ss.optDouble(baseKey, 0);
                } else {
                    yv = ss.optDouble(key, 0);
                }
                xx.add((float) s.optDouble("p", 0));
                yy.add((float) yv);
                tt.add(s.optLong("ts", 0));
            }
            float[] xs = new float[xx.size()], ys = new float[yy.size()];
            long[] ts = new long[tt.size()];
            for (int j = 0; j < xs.length; j++) { xs[j] = xx.get(j); ys[j] = yy.get(j); ts[j] = tt.get(j); }
            ls.add(new ChartView.Line(xs, ys, ts, colorOf(i), "#" + rk));
        }
        chart.setEmptyText(tracked.isEmpty() ? I18n.t("暂无排名，点击此处添加一个吧～") : null);
        if (ls.isEmpty()) chart.clearLines(); else chart.setLines(ls, animate);
        chart.setHighlight(highlightIdx);
    }

    /** 重建底部卡片（按 tracked 顺序） */
    private void rebuildCards() {
        JSONObject c = trackCache != null ? trackCache : new JSONObject();
        JSONArray samples = c.optJSONArray("samples");
        JSONArray items = c.optJSONArray("items");
        tbl.removeAllViews();
        trackCards.clear();
        trackDots.clear();
        double baseScore = 0; int baseRank = 0;
        if (!tracked.isEmpty()) {
            baseRank = tracked.get(0);
            baseScore = lastScoreOf(samples, baseRank);
            if (baseScore <= 0) {
                JSONObject it0 = itemOf(items, baseRank);
                if (it0 != null) baseScore = it0.optDouble("score", 0);
            }
        }
        for (int i = 0; i < tracked.size(); i++)
            addTrackCard(i, samples, items, baseScore, baseRank);
        if (sortMode) refreshSortUI();
    }

    private double lastScoreOf(JSONArray samples, int rk) {
        double last = 0;
        String key = String.valueOf(rk);
        if (samples != null) for (int j = 0; j < samples.length(); j++) {
            JSONObject s = samples.optJSONObject(j);
            JSONObject ss = s == null ? null : s.optJSONObject("s");
            if (ss != null && ss.has(key)) last = ss.optDouble(key, 0);
        }
        return last;
    }

    private long lastTsOf(JSONArray samples, int rk) {
        long ts = 0;
        String key = String.valueOf(rk);
        if (samples != null) for (int j = 0; j < samples.length(); j++) {
            JSONObject s = samples.optJSONObject(j);
            JSONObject ss = s == null ? null : s.optJSONObject("s");
            if (ss != null && ss.has(key)) ts = s.optLong("ts", 0);
        }
        return ts;
    }

    /** 近 N 小时的实际增量（按实际跨度折算；数据不足/缺口过大 → NaN） */
    private double deltaHours(JSONArray samples, int rk, double hours) {
        if (samples == null) return Double.NaN;
        String key = String.valueOf(rk);
        long nowTs = 0; double nowV = 0;
        for (int j = samples.length() - 1; j >= 0; j--) {
            JSONObject s = samples.optJSONObject(j);
            JSONObject ss = s == null ? null : s.optJSONObject("s");
            if (ss == null || !ss.has(key)) continue;
            double v = ss.optDouble(key, 0);
            if (v > 0) { nowTs = s.optLong("ts", 0); nowV = v; break; }
        }
        if (nowTs <= 0) return Double.NaN;
        long window = (long) (hours * 3600);
        long cut = nowTs - window;
        for (int j = samples.length() - 1; j >= 0; j--) {
            JSONObject s = samples.optJSONObject(j);
            long ts = s == null ? 0 : s.optLong("ts", 0);
            if (ts > cut) continue;
            JSONObject ss = s == null ? null : s.optJSONObject("s");
            if (ss == null || !ss.has(key)) continue;
            double v = ss.optDouble(key, 0);
            if (v > 0) {
                long span = nowTs - ts;
                if (span <= 0 || span > window * 2) return Double.NaN;
                return (nowV - v) * window / (double) span;
            }
        }
        return Double.NaN;
    }

    private void copyTrackCard(int rk, double last, String speedTxt, double pred,
                               JSONArray samples, long lastTs, double baseScore, int baseRank) {
        try {
            StringBuilder sb = new StringBuilder();
            sb.append("Fesekai 追踪 #").append(rk).append("\n");
            sb.append(I18n.t("当前分")).append(": ").append(ChartView.fmt(last)).append("\n");
            sb.append(I18n.t("时速")).append(": ").append(speedTxt).append("\n");
            sb.append(I18n.t("预测")).append(": ").append(pred > 0 ? ChartView.fmt(pred) : "—").append("\n");
            sb.append(I18n.t("1h增量")).append(": ").append(deltaText(deltaHours(samples, rk, 1))).append("\n");
            sb.append(I18n.t("24h增量")).append(": ").append(deltaText(deltaHours(samples, rk, 24))).append("\n");
            sb.append(I18n.t("较首位 ") + "#" + baseRank).append(": ").append(ChartView.fmt(last - baseScore)).append("\n");
            sb.append(I18n.t("上次更新")).append(": ").append(fmtTs(lastTs));
            android.content.ClipboardManager cm = (android.content.ClipboardManager)
                    getSystemService(CLIPBOARD_SERVICE);
            if (cm != null) {
                cm.setPrimaryClip(android.content.ClipData.newPlainText("Fesekai", sb.toString()));
                android.widget.Toast.makeText(this, I18n.t("已复制 ") + "#" + rk,
                        android.widget.Toast.LENGTH_SHORT).show();
            }
        } catch (Throwable ignored) { }
    }

    private void addTrackCard(final int i, JSONArray samples, JSONArray items,
                              double baseScore, int baseRank) {
        final int rk = tracked.get(i);
        double last = lastScoreOf(samples, rk);
        long lastTs = lastTsOf(samples, rk);
        JSONObject it = itemOf(items, rk);
        final double speed = it != null ? it.optDouble("speed", 0) : 0;
        final double pred = it != null ? it.optDouble("prediction", 0) : 0;
        if (last <= 0 && it != null) last = it.optDouble("score", 0);
        final double lastF = last;

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(14), dp(10), dp(12), dp(10));
        boolean hl = (highlightIdx == i);
        card.setBackground(bg(0xFF141D2E, hl ? colorOf(i) : 0xFF26364F, 16));
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        clp.bottomMargin = dp(10);
        card.setLayoutParams(clp);

        // 顶行：● 名次 ▾ ×
        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.CENTER_VERTICAL);
        TextView dot = new TextView(this);
        dot.setText("●");
        dot.setTextColor(colorOf(i));
        dot.setTextSize(18);
        dot.setPadding(0, 0, dp(8), 0);
        dot.setOnClickListener(v -> cycleColor(i));
        trackDots.add(dot);
        top.addView(dot);
        TextView name = new TextView(this);
        name.setText(I18n.t("第 ") + rk + I18n.t(" 名"));
        name.setTextColor(0xFFDFE6F2);
        name.setTextSize(15);
        name.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        name.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        top.addView(name);
        final boolean exp = expandedRanks.contains(rk);
        TextView arr = new TextView(this);
        arr.setText(exp ? I18n.t("收起 ▴") : I18n.t("展开 ▾"));
        arr.setTextColor(0xFF9FC4FF);
        arr.setTextSize(12);
        arr.setPadding(dp(14), dp(5), dp(14), dp(5));
        arr.setBackground(bg(0xFF1B2740, 0, 10));
        arr.setOnClickListener(v -> {
            if (expandedRanks.contains(rk)) expandedRanks.remove(rk);
            else expandedRanks.add(rk);
            rebuildCards();
        });
        top.addView(arr);
        TextView del = new TextView(this);
        del.setText("×");
        del.setTextColor(0xFF8A95A8);
        del.setTextSize(18);
        del.setPadding(dp(16), 0, dp(4), 0);
        del.setOnClickListener(v -> deleteTracked(i));
        top.addView(del);
        card.addView(top);

        addTrackRow(card, I18n.t("当前分"), ChartView.fmt(last), 0xFFDFE6F2);
        addTrackRow(card, I18n.t("时速(15min×4)"), speedText(it), 0xFF8FD18F);
        addTrackRow(card, I18n.t("预测"), pred > 0 ? ChartView.fmt(pred) : "—", 0xFFC9A7FF);
        if (i == 0) {
            addTrackRow(card, I18n.t("较首位 ") + "#" + baseRank, "—", 0xFF8A95A8);
        } else {
            double ds = last - baseScore;
            int dr = rk - baseRank;
            String d = (ds >= 0 ? "+" : "") + ChartView.fmt(ds) + I18n.t(" 分 · 差 ")
                    + (dr >= 0 ? "+" : "") + dr + I18n.t(" 名");
            addTrackRow(card, I18n.t("较首位 ") + "#" + baseRank, d,
                    ds >= 0 ? 0xFF8FD18F : 0xFFFF8A80);
        }
        if (exp) {
            addTrackRow(card, I18n.t("1h增量"), deltaText(deltaHours(samples, rk, 1)), 0xFF5EEAD4);
            addTrackRow(card, I18n.t("24h增量"), deltaText(deltaHours(samples, rk, 24)), 0xFFDFE6F2);
            addTrackRow(card, I18n.t("上次更新"), fmtTs(lastTs), 0xFF8A95A8);
        }

        card.setOnClickListener(v -> onCardClick(i));
        card.setOnLongClickListener(v -> {
            copyTrackCard(rk, lastF, speedText(it), pred, samples, lastTs, baseScore, baseRank);
            return true;
        });
        trackCards.add(card);
        tbl.addView(card);
    }

    private void onCardClick(int i) {
        if (!sortMode) {
            setHighlight(i, i == highlightIdx ? -1 : i);
            return;
        }
        if (sortSel < 0) { sortSel = i; refreshSortUI(); return; }
        if (sortSel == i) { sortSel = -1; refreshSortUI(); return; }   // 再点同一张 → 取消选中（排序仍开着）
        int a = sortSel, b = i;
        sortSel = -1;
        swapTracked(a, b);
    }

    /** 排序模式下的卡片描边：选中者金色；否则沿用高亮色/普通色 */
    private void refreshSortUI() {
        for (int k = 0; k < trackCards.size(); k++) {
            int stroke;
            if (sortSel == k) stroke = 0xFFFFD166;
            else if (highlightIdx == k) stroke = colorOf(k);
            else stroke = 0xFF26364F;
            trackCards.get(k).setBackground(bg(0xFF141D2E, stroke, 16));
        }
    }

    private void swapTracked(int a, int b) {
        if (a < 0 || b < 0 || a >= tracked.size() || b >= tracked.size() || a == b) return;
        while (trackCols.size() < tracked.size()) trackCols.add(0);
        java.util.Collections.swap(tracked, a, b);
        java.util.Collections.swap(trackCols, a, b);   // 颜色跟卡片走
        highlightIdx = -1;
        saveTrackPrefs();
        applyTrackChart(false);
        rebuildCards();
        refreshSortUI();
    }

    /** 只改高亮状态：不重建列表、不重设曲线数据（避免重绘动画造成卡顿） */
    private void setHighlight(int clicked, int next) {
        highlightIdx = next;
        chart.setHighlight(highlightIdx);
        for (int k = 0; k < trackCards.size(); k++) {
            boolean hl = (highlightIdx == k);
            trackCards.get(k).setBackground(bg(0xFF141D2E, hl ? colorOf(k) : 0xFF26364F, 16));
        }
    }

    private void addTrackRow(LinearLayout parent, String k, String v, int color) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(4), 0, 0);
        TextView tk = new TextView(this);
        tk.setText(k); tk.setTextColor(0xFF8A95A8); tk.setTextSize(12);
        tk.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        row.addView(tk);
        TextView tv = new TextView(this);
        tv.setText(v); tv.setTextColor(color); tv.setTextSize(12);
        row.addView(tv);
        parent.addView(row);
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
