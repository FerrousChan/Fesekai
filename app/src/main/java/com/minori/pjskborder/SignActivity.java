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

import java.util.Calendar;
import java.util.HashSet;

public class SignActivity extends Activity {
    private String myLang;
    private LinearLayout cal;
    private TextView title, sub, points, reward, btn;
    private JSONObject st;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_sign);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        cal = findViewById(R.id.sign_cal);
        title = findViewById(R.id.sign_title);
        sub = findViewById(R.id.sign_sub);
        points = findViewById(R.id.sign_points);
        reward = findViewById(R.id.sign_reward);
        btn = findViewById(R.id.sign_btn);
        btn.setOnClickListener(v -> doSign());
        refresh();
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private void refresh() {
        try {
            String js = Python.getInstance().getModule("ent").callAttr("status").toString();
            st = new JSONObject(js);
            int streak = st.optInt("consecutive");
            int n = st.optJSONArray("signed") == null ? 0 : st.optJSONArray("signed").length();
            sub.setText(I18n.t("连续 ") + streak + I18n.t(" 天 · 本月已签 ") + n + I18n.t(" 天"));
            points.setText(I18n.t("积分 ") + st.optInt("points") + "  ·  Dev " + st.optInt("ep")
                    + "  ·  " + I18n.t("应援值 ") + st.optDouble("bond", 0.0)
                    + "  (" + st.optString("tier") + " " + st.optInt("sub") + ")");
            boolean signed = st.optBoolean("signed_today");
            btn.setText(signed ? I18n.t("今日已签到") : I18n.t("立即签到"));
            btn.setAlpha(signed ? 0.5f : 1f);
            reward.setText(I18n.t("今日 +") + st.optInt("base") + " + " + I18n.t("连续奖励 ")
                    + st.optInt("extra") + I18n.t("（应援值 +0.5~1.0）"));
            buildCalendar();
        } catch (Throwable t) {
            sub.setText(I18n.t("读取失败: ") + t);
        }
    }

    private void buildCalendar() {
        if (st == null) return;
        cal.removeAllViews();
        String today = st.optString("today");
        String[] p = today.split("-");
        int y = Integer.parseInt(p[0]), m = Integer.parseInt(p[1]);
        HashSet<String> signed = new HashSet<>();
        JSONArray arr = st.optJSONArray("signed");
        if (arr != null) for (int i = 0; i < arr.length(); i++) signed.add(arr.optString(i));

        Calendar c = Calendar.getInstance();
        c.set(y, m - 1, 1);
        int dow = c.get(Calendar.DAY_OF_WEEK);          // 1=Sun..7=Sat
        int firstCol = (dow + 5) % 7;                    // Monday=0
        int dim = c.getActualMaximum(Calendar.DAY_OF_MONTH);

        String[] wd = {"一", "二", "三", "四", "五", "六", "日"};
        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.HORIZONTAL);
        for (String w : wd) {
            TextView tv = new TextView(this);
            tv.setText(w); tv.setTextColor(0xFF8A95A8); tv.setTextSize(11);
            tv.setGravity(Gravity.CENTER);
            tv.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
            head.addView(tv);
        }
        cal.addView(head);

        int day = 1;
        int total = firstCol + dim;
        int rows = (total + 6) / 7;
        for (int r = 0; r < rows; r++) {
            LinearLayout row = new LinearLayout(this);
            row.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            rlp.topMargin = dp(6);
            row.setLayoutParams(rlp);
            for (int col = 0; col < 7; col++) {
                int idx = r * 7 + col;
                TextView tv = new TextView(this);
                tv.setGravity(Gravity.CENTER);
                tv.setTextSize(12);
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(34), 1);
                lp.leftMargin = dp(2); lp.rightMargin = dp(2);
                tv.setLayoutParams(lp);
                if (idx < firstCol || day > dim) {
                    tv.setText("");
                    row.addView(tv); continue;
                }
                String iso = String.format("%04d-%02d-%02d", y, m, day);
                tv.setText(String.valueOf(day));
                GradientDrawable g = new GradientDrawable();
                g.setCornerRadius(dp(8));
                boolean isToday = iso.equals(today);
                if (signed.contains(iso)) {
                    g.setColor(0xFF3F7BFF);
                    tv.setTextColor(0xFFFFFFFF);
                    tv.setTextColor(0xFFFFFFFF);
                    tv.setText(day + "✓");
                    tv.setTextSize(11);
                } else {
                    g.setColor(0xFF101827);
                    tv.setTextColor(isToday ? 0xFFEEF3FF : 0xFF7A869E);
                }
                if (isToday) g.setStroke(dp(1), 0xFF6F9BFF);
                tv.setBackground(g);
                row.addView(tv);
                day++;
            }
            cal.addView(row);
        }
    }

    private void doSign() {
        try {
            if (st != null && st.optBoolean("signed_today")) {
                Toast.makeText(this, I18n.t("今日已签到"), Toast.LENGTH_SHORT).show();
                return;
            }
            String js = Python.getInstance().getModule("ent").callAttr("do_sign").toString();
            JSONObject r = new JSONObject(js);
            if (r.optBoolean("ok")) {
                String msg = I18n.t("签到成功：+") + r.optInt("gain") + I18n.t(" 积分")
                        + "（" + I18n.t("连续 ") + r.optInt("consecutive") + I18n.t(" 天")
                        + "，奖励 " + r.optInt("extra") + "）  Dev +" + r.optInt("ep_gain")
                        + "  应援值 +" + r.optDouble("bond_gain", 0.0);
                if (r.optDouble("deducted", 0) > 0) msg += I18n.t("（期间淡忘 -") + r.optDouble("deducted") + "）";
                Toast.makeText(this, msg, Toast.LENGTH_LONG).show();
            }
            refresh();
        } catch (Throwable t) {
            Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_LONG).show();
        }
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
