package com.minori.pjskborder;

import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

public class MemoryActivity extends Activity {
    private String myLang;
    private TextView tvSub, tvStats, btnStart;
    private LinearLayout grid;
    private final TextView[][] cells = new TextView[3][6];
    private int[][] vals = new int[3][6];
    private int[][] st = new int[3][6];
    private boolean active = false, over = false, cleared = false;
    private int errors = 0, gained = 0, dev = 0;
    private final Handler h = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_memory);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        tvSub = findViewById(R.id.mem_sub);
        tvStats = findViewById(R.id.mem_stats);
        btnStart = findViewById(R.id.mem_start);
        grid = findViewById(R.id.mem_grid);
        btnStart.setOnClickListener(v -> newGame());
        Fx.press(btnStart);
        tvSub.setText(I18n.t("翻开两张相同金额即可得分（错误 2 次结束）"));
        buildGrid();
        tvStats.setText("");
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private GradientDrawable bg(int fill, int stroke) {
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(10));
        g.setColor(fill);
        if (stroke != 0) g.setStroke(dp(1), stroke);
        return g;
    }

    private void buildGrid() {
        grid.removeAllViews();
        for (int r = 0; r < 3; r++) {
            LinearLayout row = new LinearLayout(this);
            row.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            rlp.topMargin = dp(6);
            row.setLayoutParams(rlp);
            for (int c = 0; c < 6; c++) {
                final int rr = r, cc = c;
                TextView t = new TextView(this);
                t.setText("?");
                t.setTextSize(16);
                t.setGravity(Gravity.CENTER);
                t.setTextColor(0xFF9FB0C8);
                t.setBackground(bg(0xFF1B2740, 0));
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(56), 1);
                lp.leftMargin = dp(2); lp.rightMargin = dp(2);
                t.setLayoutParams(lp);
                t.setOnClickListener(v -> tap(rr, cc));
                cells[r][c] = t;
                row.addView(t);
            }
            grid.addView(row);
        }
    }

    private void paint(int r, int c, String text, int fill, int stroke, int color) {
        TextView t = cells[r][c];
        t.setText(text);
        t.setTextColor(color);
        t.setBackground(bg(fill, stroke));
    }

    private void flipTo(final int r, final int c) {
        final TextView t = cells[r][c];
        t.animate().rotationY(90).setDuration(110).withEndAction(() -> {
            applyCell(r, c, false);
            t.setRotationY(-90);
            t.animate().rotationY(0).setDuration(110).start();
        }).start();
    }

    private void applyCell(int r, int c, boolean animate) {
        int s = st[r][c];
        if (s == 0) paint(r, c, "?", 0xFF1B2740, 0, 0xFF9FB0C8);
        else if (s == 1) paint(r, c, String.valueOf(vals[r][c]), 0xFF2F4A7A, 0xFF6F9BFF, 0xFFEEF3FF);
        else paint(r, c, String.valueOf(vals[r][c]), 0xFF14532D, 0xFF2EC27E, 0xFFD7FFE0);
    }

    private void applyState(JSONObject o, boolean animate) {
        try {
            active = o.optBoolean("active", false);
            if (!active) return;
            JSONArray va = o.optJSONArray("vals"), sa = o.optJSONArray("state");
            for (int r = 0; r < 3; r++) {
                JSONArray vr = va.optJSONArray(r), sr = sa.optJSONArray(r);
                for (int c = 0; c < 6; c++) {
                    vals[r][c] = vr.optInt(c);
                    int ns = sr.optInt(c);
                    boolean chg = ns != st[r][c];
                    st[r][c] = ns;
                    if (chg && animate) flipTo(r, c);
                    else applyCell(r, c, false);
                }
            }
            errors = o.optInt("errors", 0);
            gained = o.optInt("gained", 0);
            dev = o.optInt("dev", 0);
            over = o.optBoolean("over", false);
            cleared = o.optBoolean("cleared", false);
            tvStats.setText(I18n.t("错误 ") + errors + "/2  ·  " + I18n.t("已得 ") + gained
                    + "  ·  " + I18n.t("剩余 ") + left() + I18n.t(" 张"));
            if (over || cleared) endDialog();
        } catch (Throwable t) {
            tvStats.setText(I18n.t("读取失败: ") + t);
        }
    }

    private int left() {
        int n = 0;
        for (int r = 0; r < 3; r++) for (int c = 0; c < 6; c++) if (st[r][c] != 2) n++;
        return n;
    }

    private JSONObject py(String fn, Object... args) throws Exception {
        return new JSONObject(Python.getInstance().getModule("ent").callAttr(fn, args).toString());
    }

    private void newGame() {
        try {
            for (int r = 0; r < 3; r++) for (int c = 0; c < 6; c++) st[r][c] = 0;
            for (int r = 0; r < 3; r++) for (int c = 0; c < 6; c++) paint(r, c, "?", 0xFF1B2740, 0, 0xFF9FB0C8);
            over = cleared = false;
            applyState(py("memory_new"), true);
        } catch (Throwable t) {
            tvStats.setText(I18n.t("读取失败: ") + t);
        }
    }

    private void tap(int r, int c) {
        if (!active || over || cleared) return;
        if (st[r][c] != 0) return;
        try {
            int prevErr = errors;
            JSONObject o = py("memory_flip", r, c);
            applyState(o, true);
            if (over || cleared) return;
            if (errors > prevErr) {
                h.postDelayed(() -> {
                    try { applyState(py("memory_unflip"), true); } catch (Throwable ignored) { }
                }, 800);
            }
        } catch (Throwable t) {
            tvStats.setText(I18n.t("读取失败: ") + t);
        }
    }

    private void endDialog() {
        StringBuilder sb = new StringBuilder();
        if (cleared) sb.append(I18n.t("ALL CLEARED！")).append("\n");
        else sb.append(I18n.t("GAME OVER")).append("\n");
        sb.append(I18n.t("共得 ")).append(gained).append(I18n.t(" 分 · Dev ")).append(dev);
        new android.app.AlertDialog.Builder(this)
                .setTitle(cleared ? I18n.t("ALL CLEARED！") : I18n.t("GAME OVER"))
                .setMessage(sb.toString())
                .setPositiveButton(I18n.t("再来一局"), (d, w) -> newGame())
                .setNegativeButton(I18n.t("关闭"), null).show();
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
