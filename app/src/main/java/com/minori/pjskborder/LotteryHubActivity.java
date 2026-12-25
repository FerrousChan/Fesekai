package com.minori.pjskborder;

import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

/** 彩票中心：刮刮乐 / 双色球 / 福彩3D（未开放） */
public class LotteryHubActivity extends Activity {
    private String myLang;
    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private GradientDrawable bg(int fill, int stroke, int rDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        if (stroke != 0) g.setStroke(dp(1), stroke);
        g.setCornerRadius(dp(rDp));
        return g;
    }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundResource(R.drawable.bg_page);
        root.setPadding(dp(12), dp(12), dp(12), dp(12));
        setContentView(root);
        Insets.apply(this);
        Back.attach(this);

        TextView title = new TextView(this);
        title.setText(I18n.t("彩票"));
        title.setTextColor(0xFFDFE6F2);
        title.setTextSize(20);
        title.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText(I18n.t("刮刮乐 · 双色球 · 福彩3D"));
        sub.setTextColor(0xFF8A95A8);
        sub.setTextSize(12);
        sub.setPadding(0, dp(2), 0, dp(10));
        root.addView(sub);

        addCard(root, I18n.t("刮刮乐"), I18n.t("刮开试试手气"), 0xFF9C7BFF, v -> {
            startActivity(new android.content.Intent(this, ScratchActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        addCard(root, I18n.t("双色球"), I18n.t("单式 / 复式 / 胆拖 · 定时开奖"), 0xFFE5484D, v -> {
            startActivity(new android.content.Intent(this, LotteryActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
        addCard(root, "3D", I18n.t("单选 / 组选 · 每日开奖"), 0xFF3F7BFF, v -> {
            startActivity(new android.content.Intent(this, Lottery3DActivity.class));
            overridePendingTransition(R.anim.act_in, R.anim.act_out);
        });
    }

    private void addCard(LinearLayout root, String name, String desc, int accent, View.OnClickListener l) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.HORIZONTAL);
        card.setGravity(Gravity.CENTER_VERTICAL);
        card.setPadding(dp(14), dp(14), dp(14), dp(14));
        card.setBackground(bg(0xFF141D2E, 0xFF26364F, 14));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(10);
        card.setLayoutParams(lp);
        View bar = new View(this);
        GradientDrawable bd = new GradientDrawable();
        bd.setColor(accent);
        bd.setCornerRadius(dp(3));
        bar.setBackground(bd);
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(dp(6), dp(40));
        blp.rightMargin = dp(12);
        bar.setLayoutParams(blp);
        card.addView(bar);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        TextView tvn = new TextView(this);
        tvn.setText(name); tvn.setTextColor(0xFFDFE6F2); tvn.setTextSize(16);
        tvn.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        col.addView(tvn);
        TextView tvd = new TextView(this);
        tvd.setText(desc); tvd.setTextColor(0xFF8A95A8); tvd.setTextSize(12);
        tvd.setPadding(0, dp(3), 0, 0);
        col.addView(tvd);
        card.addView(col);
        TextView arrow = new TextView(this);
        arrow.setText("›");
        arrow.setTextColor(0xFF5D6F8C);
        arrow.setTextSize(20);
        card.addView(arrow);
        card.setOnClickListener(l);
        Fx.press(card);
        root.addView(card);
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); }
    }
}
