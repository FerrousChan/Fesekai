package com.minori.pjskborder;

import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

public class Game24Activity extends Activity {
    private String myLang;
    private TextView tvNums, tvExpr, tvMsg, btnSubmit, btnSkip;
    private LinearLayout rowNums, rowOps, rowMisc;
    private int[] nums = new int[4];
    private final boolean[] used = new boolean[4];
    private final List<String> tokens = new ArrayList<>();
    private final TextView[] numTiles = new TextView[4];
    private boolean solved = false;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_24);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);

        tvNums = findViewById(R.id.tv24_nums);
        tvExpr = findViewById(R.id.tv24_expr);
        tvMsg = findViewById(R.id.tv24_msg);
        btnSubmit = findViewById(R.id.btn24_submit);
        btnSkip = findViewById(R.id.btn24_skip);
        rowNums = findViewById(R.id.row24_nums);
        rowOps = findViewById(R.id.row24_ops);
        rowMisc = findViewById(R.id.row24_misc);

        buildOps();
        btnSubmit.setOnClickListener(v -> submit());
        btnSkip.setOnClickListener(v -> newPuzzle());
        Fx.press(btnSubmit);
        newPuzzle();
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private GradientDrawable bg(int fill) {
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(10));
        g.setColor(fill);
        return g;
    }

    private TextView tile(String text, int fill, View.OnClickListener click) {
        TextView t = new TextView(this);
        t.setText(text);
        t.setTextColor(0xFFEEF3FF);
        t.setTextSize(19);
        t.setGravity(Gravity.CENTER);
        t.setBackground(bg(fill));
        t.setPadding(0, dp(12), 0, dp(12));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
        lp.leftMargin = dp(2); lp.rightMargin = dp(2);
        t.setLayoutParams(lp);
        t.setOnClickListener(click);
        Fx.press(t);
        return t;
    }

    private void buildOps() {
        String[] ops = {"+", "−", "×", "÷"};
        rowOps.removeAllViews();
        for (String o : ops) rowOps.addView(tile(o, 0xFF1D3557, v -> appendOp(o)));
        String[] misc = {"(", ")", "⌫", "清空"};
        rowMisc.removeAllViews();
        for (String m : misc) {
            rowMisc.addView(tile(m, 0xFF1D3557, v -> {
                if (m.equals("(") || m.equals(")")) appendToken(m);
                else if (m.equals("⌫")) backspace();
                else clearAll();
            }));
        }
    }

    private void newPuzzle() {
        try {
            String js = Python.getInstance().getModule("ent").callAttr("new_24").toString();
            JSONArray a = new JSONObject(js).optJSONArray("nums");
            for (int i = 0; i < 4; i++) nums[i] = a.optInt(i);
            solved = false;
            clearAll();
            tvNums.setText(I18n.t("用这四个数字算出 24"));
            rowNums.removeAllViews();
            for (int i = 0; i < 4; i++) {
                final int idx = i;
                numTiles[i] = tile(String.valueOf(nums[i]), 0xFF14532D, v -> tapNum(idx));
                rowNums.addView(numTiles[i]);
            }
            btnSubmit.setText(I18n.t("提交"));
            refreshExpr();
        } catch (Throwable t) {
            tvMsg.setText(I18n.t("读取失败: ") + t);
        }
    }

    private void tapNum(int i) {
        if (solved || used[i]) return;
        used[i] = true;
        numTiles[i].setAlpha(0.25f);
        tokens.add(String.valueOf(nums[i]));
        refreshExpr();
    }

    private void appendOp(String o) { if (!solved) { tokens.add(o); refreshExpr(); } }

    private void appendToken(String s) { if (!solved) { tokens.add(s); refreshExpr(); } }

    private void backspace() {
        if (solved || tokens.isEmpty()) return;
        String last = tokens.remove(tokens.size() - 1);
        if (last.matches("\\d+")) {
            for (int i = 0; i < 4; i++) {
                if (used[i] && String.valueOf(nums[i]).equals(last)) {
                    used[i] = false; numTiles[i].setAlpha(1f); break;
                }
            }
        }
        refreshExpr();
    }

    private void clearAll() {
        for (int i = 0; i < 4; i++) {
            used[i] = false;
            if (numTiles[i] != null) numTiles[i].setAlpha(1f);
        }
        tokens.clear();
        refreshExpr();
    }

    private void refreshExpr() {
        StringBuilder sb = new StringBuilder();
        for (String t : tokens) sb.append(t).append(' ');
        tvExpr.setText(sb.length() == 0 ? "" : sb.toString().trim());
    }

    private String exprForPython() {
        StringBuilder sb = new StringBuilder();
        for (String t : tokens) sb.append(t);
        return sb.toString().replace("×", "*").replace("÷", "/").replace("−", "-");
    }

    private void submit() {
        if (solved) { newPuzzle(); return; }
        try {
            JSONArray nj = new JSONArray();
            for (int n : nums) nj.put(n);
            String js = Python.getInstance().getModule("ent")
                    .callAttr("submit_24", nj.toString(), exprForPython()).toString();
            JSONObject r = new JSONObject(js);
            if (r.optBoolean("ok")) {
                solved = true;
                int gain = r.optInt("gain", 0);
                String msg = I18n.t("答案正确！") + " +" + gain + I18n.t(" 积分")
                        + "  Dev +" + r.optInt("ep_gain", 0);
                tvMsg.setText(msg);
                btnSubmit.setText(I18n.t("下一题"));
            } else {
                String reason = r.optString("reason");
                if ("wrong".equals(reason)) tvMsg.setText(I18n.t("结果不是 24"));
                else if ("numbers".equals(reason)) tvMsg.setText(I18n.t("要把 4 个数字都用上"));
                else if ("chars".equals(reason)) tvMsg.setText(I18n.t("算式不合法"));
                else tvMsg.setText(I18n.t("算式不合法") + " " + r.optString("msg"));
            }
        } catch (Throwable t) {
            tvMsg.setText(I18n.t("读取失败: ") + t);
        }
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
