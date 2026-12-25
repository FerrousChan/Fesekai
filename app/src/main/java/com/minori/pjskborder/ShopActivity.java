package com.minori.pjskborder;

import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

public class ShopActivity extends Activity {
    private String myLang;
    private TextView wallet;
    private LinearLayout list;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_shop);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        wallet = findViewById(R.id.shop_wallet);
        list = findViewById(R.id.shop_list);
        refresh();
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private GradientDrawable bg(int fill) {
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(10));
        g.setColor(fill);
        return g;
    }

    private JSONObject py(String fn, Object... args) throws Exception {
        return new JSONObject(Python.getInstance().getModule("ent").callAttr(fn, args).toString());
    }

    private void refresh() {
        try {
            JSONObject st = py("shop_status");
            wallet.setText(I18n.t("积分 ") + st.optInt("points") + "  ·  " + I18n.t("应援值 ")
                    + st.optDouble("bond", 0.0) + "（" + st.optString("tier") + " " + st.optInt("sub") + "）");
            JSONArray arr = st.optJSONArray("items");
            list.removeAllViews();
            if (arr == null) return;
            for (int i = 0; i < arr.length(); i++) {
                JSONObject it = arr.optJSONObject(i);
                list.addView(row(it));
            }
        } catch (Throwable t) {
            wallet.setText(I18n.t("读取失败: ") + t);
        }
    }

    private View row(JSONObject it) {
        final String code = it.optString("code");
        LinearLayout r = new LinearLayout(this);
        r.setOrientation(LinearLayout.HORIZONTAL);
        r.setGravity(Gravity.CENTER_VERTICAL);
        r.setPadding(dp(14), dp(12), dp(14), dp(12));
        r.setBackground(bg(0xFF141D2E));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(8);
        r.setLayoutParams(lp);

        TextView tv = new TextView(this);
        tv.setText(it.optString("icon") + " " + I18n.t(it.optString("name"))
                + "\n" + it.optInt("price") + I18n.t(" 积分") + " · " + I18n.t("应援值 +")
                + it.optDouble("bond", 0.0) + " · " + I18n.t("持有 ") + it.optInt("own"));
        tv.setTextColor(0xFFDFE6F2);
        tv.setTextSize(13);
        tv.setLineSpacing(4, 1f);
        tv.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        r.addView(tv);

        TextView buy = btn(I18n.t("购买"), 0xFF3F7BFF, v -> doBuy(code));
        r.addView(buy);
        TextView use = btn(I18n.t("使用"), 0xFF1D3557, v -> doUse(code));
        LinearLayout.LayoutParams ulp = (LinearLayout.LayoutParams) use.getLayoutParams();
        ulp.leftMargin = dp(6);
        r.addView(use);
        return r;
    }

    private TextView btn(String s, int fill, View.OnClickListener c) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextColor(0xFFFFFFFF);
        t.setTextSize(13);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(12), dp(8), dp(12), dp(8));
        t.setBackground(bg(fill));
        t.setLayoutParams(new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        t.setOnClickListener(c);
        Fx.press(t);
        return t;
    }

    private void doBuy(String code) {
        try {
            JSONObject r = py("buy_support", code);
            if (r.optBoolean("ok")) Toast.makeText(this, I18n.t("已购买 ") + I18n.t(r.optString("name")), Toast.LENGTH_SHORT).show();
            else if ("points".equals(r.optString("reason"))) Toast.makeText(this, I18n.t("积分不足"), Toast.LENGTH_SHORT).show();
            refresh();
        } catch (Throwable t) { Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_SHORT).show(); }
    }

    private void doUse(String code) {
        try {
            JSONObject r = py("use_support", code);
            if (r.optBoolean("ok")) {
                Toast.makeText(this, I18n.t("已使用 ") + I18n.t(r.optString("name")) + "  "
                        + I18n.t("应援值 +") + r.optDouble("gain", 0.0) + " → " + r.optDouble("bond", 0.0)
                        + "（" + r.optString("tier") + " " + r.optInt("sub") + "）", Toast.LENGTH_LONG).show();
            } else if ("none".equals(r.optString("reason"))) {
                Toast.makeText(this, I18n.t("背包里没有这个物品"), Toast.LENGTH_SHORT).show();
            }
            refresh();
        } catch (Throwable t) { Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_SHORT).show(); }
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
