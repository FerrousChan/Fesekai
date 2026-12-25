package com.minori.pjskborder;

import android.app.Activity;
import android.content.Intent;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import org.json.JSONObject;

public class RhythmActivity extends Activity {
    private String myLang;
    private final String[] GAMES = {"phi", "arc", "mai", "chu", "riz"};
    private final String[] NAMES = {"Phigros", "Arcaea", "maimai", "Chunithm", "Rizline"};
    private String game = "phi";
    private TextView[] chips = new TextView[5];
    private EditText etA, etB, etC;
    private TextView result, hint, btnCalc, btnOpen;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackground(getResources().getDrawable(R.drawable.bg_page));
        root.setPadding(dp(16), dp(16), dp(16), dp(16));

        TextView title = new TextView(this);
        title.setText(I18n.t("音游分数计算"));
        title.setTextColor(0xFFEEF3FF);
        title.setTextSize(22);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        root.addView(title);

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setLayoutParams(new LinearLayout.LayoutParams(-1, -2));
        row.setPadding(0, dp(10), 0, 0);
        for (int i = 0; i < 5; i++) {
            final int idx = i;
            TextView t = new TextView(this);
            t.setText(NAMES[i]);
            t.setTextSize(12);
            t.setGravity(Gravity.CENTER);
            t.setPadding(0, dp(8), 0, dp(8));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1);
            lp.leftMargin = dp(2); lp.rightMargin = dp(2);
            t.setLayoutParams(lp);
            t.setOnClickListener(v -> pick(idx));
            chips[i] = t;
            row.addView(t);
        }
        root.addView(row);

        etA = ed("定数", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        etB = ed("", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        etC = ed("", InputType.TYPE_CLASS_TEXT);
        root.addView(etA);
        root.addView(etB);
        root.addView(etC);

        hint = new TextView(this);
        hint.setTextColor(0xFF8A95A8);
        hint.setTextSize(12);
        hint.setPadding(0, dp(6), 0, 0);
        root.addView(hint);

        btnCalc = new TextView(this);
        btnCalc.setText(I18n.t("计算"));
        btnCalc.setTextColor(0xFFFFFFFF);
        btnCalc.setTextSize(16);
        btnCalc.setGravity(Gravity.CENTER);
        btnCalc.setPadding(0, dp(14), 0, dp(14));
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(10)); g.setColor(0xFF3F7BFF);
        btnCalc.setBackground(g);
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(-1, -2);
        blp.topMargin = dp(14);
        btnCalc.setLayoutParams(blp);
        btnCalc.setOnClickListener(v -> calc());
        Fx.press(btnCalc);
        root.addView(btnCalc);

        btnOpen = new TextView(this);
        btnOpen.setText(I18n.t("打开在线计算器"));
        btnOpen.setTextColor(0xFF6F9BFF);
        btnOpen.setTextSize(14);
        btnOpen.setGravity(Gravity.CENTER);
        btnOpen.setPadding(0, dp(12), 0, dp(12));
        btnOpen.setVisibility(View.GONE);
        btnOpen.setOnClickListener(v -> {
            Intent i = new Intent(this, WebActivity.class);
            i.putExtra("url", "https://dragonred.cn/rizrks/");
            startActivity(i);
        });
        root.addView(btnOpen);

        result = new TextView(this);
        result.setTextColor(0xFFEEF3FF);
        result.setTextSize(22);
        result.setGravity(Gravity.CENTER);
        result.setPadding(0, dp(20), 0, 0);
        root.addView(result);

        setContentView(root);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        pick(0);
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private EditText ed(String hint, int type) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setInputType(type);
        e.setTextColor(0xFFEEF3FF);
        e.setHintTextColor(0xFF6C788C);
        e.setTextSize(15);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(10);
        e.setLayoutParams(lp);
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(10)); g.setColor(0xFF141D2E);
        e.setBackground(g);
        e.setPadding(dp(12), dp(10), dp(12), dp(10));
        return e;
    }

    private void chipStyle(TextView t, boolean on) {
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(8));
        g.setColor(on ? 0xFF3F7BFF : 0xFF1B2740);
        t.setBackground(g);
        t.setTextColor(on ? 0xFFFFFFFF : 0xFF9FB0C8);
    }

    private void pick(int i) {
        game = GAMES[i];
        for (int k = 0; k < 5; k++) chipStyle(chips[k], k == i);
        result.setText("");
        boolean riz = "riz".equals(game);
        etA.setVisibility(riz ? View.GONE : View.VISIBLE);
        etB.setVisibility(riz ? View.GONE : View.VISIBLE);
        etC.setVisibility(riz ? View.GONE : View.VISIBLE);
        btnCalc.setVisibility(riz ? View.GONE : View.VISIBLE);
        btnOpen.setVisibility(riz ? View.VISIBLE : View.GONE);
        hint.setVisibility(riz ? View.GONE : View.VISIBLE);
        if (riz) { hint.setText(""); return; }
        if ("phi".equals(game)) {
            etA.setHint(I18n.t("谱面定数（例 15.0）"));
            etB.setHint(I18n.t("acc 百分比（例 99.8）"));
            etC.setVisibility(View.GONE);
            hint.setText(I18n.t("Phigros：rks = ((acc−55)/45)² × 定数；acc<70 时 0"));
        } else if ("arc".equals(game)) {
            etA.setHint(I18n.t("谱面定数（例 11.0）"));
            etB.setHint(I18n.t("分数（例 9900000）"));
            etC.setHint(I18n.t("状态 clear / lost（可空，默认 clear）"));
            hint.setText(I18n.t("Arcaea：按分数段算 ptt，clear 额外 +0.2"));
        } else if ("mai".equals(game)) {
            etA.setHint(I18n.t("谱面定数（例 14.0）"));
            etB.setHint(I18n.t("达成率（例 100.8）"));
            etC.setHint(I18n.t("AP 就填 ap，否则留空"));
            hint.setText(I18n.t("maimai：rating = floor(定数 × 达成率 × 乘数)（AP 再 +1）"));
        } else if ("chu".equals(game)) {
            etA.setHint(I18n.t("谱面定数（例 13.5）"));
            etB.setHint(I18n.t("分数（例 1009000）"));
            etC.setVisibility(View.GONE);
            hint.setText(I18n.t("Chunithm：按分数段对应的 rating 公式"));
        }
    }

    private void calc() {
        try {
            String js = Python.getInstance().getModule("rhythm")
                    .callAttr("calc", game, etA.getText().toString(), etB.getText().toString(),
                            etC.getText().toString()).toString();
            JSONObject r = new JSONObject(js);
            if (r.optBoolean("ok")) {
                result.setText(r.optString("label") + "\n" + r.optString("value")
                        + "\n" + r.optString("sub"));
                result.setTextSize(20);
            } else {
                result.setText(I18n.t("参数有误，请检查"));
            }
        } catch (Throwable t) {
            Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_SHORT).show();
        }
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
