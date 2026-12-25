package com.minori.pjskborder;

import android.animation.ObjectAnimator;
import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.widget.TextView;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

public class GachaActivity extends Activity {
    private String myLang;
    private TextView wallet, egg, result, cd, b1, b10, b50;
    private boolean busy = false;
    private int cdLeft = 0;
    private final Handler h = new Handler(Looper.getMainLooper());
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (cdLeft > 0) { cdLeft--; paintCd(); }
            if (cdLeft > 0) h.postDelayed(this, 1000);
            else refresh();
        }
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_gacha);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        wallet = findViewById(R.id.gacha_wallet);
        egg = findViewById(R.id.gacha_egg);
        result = findViewById(R.id.gacha_result);
        cd = findViewById(R.id.gacha_cd);
        b1 = findViewById(R.id.gacha_1);
        b10 = findViewById(R.id.gacha_10);
        b50 = findViewById(R.id.gacha_50);
        b1.setOnClickListener(v -> spin(1));
        b10.setOnClickListener(v -> spin(10));
        b50.setOnClickListener(v -> spin(50));
        Fx.press(b1); Fx.press(b10); Fx.press(b50);
        refresh();
    }

    private JSONObject py(String fn, Object... args) throws Exception {
        return new JSONObject(Python.getInstance().getModule("ent").callAttr(fn, args).toString());
    }

    private void refresh() {
        try {
            JSONObject st = py("gacha_status");
            wallet.setText(I18n.t("积分 ") + st.optInt("points") + "  ·  "
                    + I18n.t("今日剩余 ") + st.optInt("remain") + "  ·  "
                    + I18n.t("每次 ") + st.optInt("price") + I18n.t(" 积分"));
            cdLeft = st.optInt("cd", 0);
            paintCd();
            if (cdLeft > 0) { h.removeCallbacks(tick); h.postDelayed(tick, 1000); }
        } catch (Throwable t) {
            wallet.setText(I18n.t("读取失败: ") + t);
        }
    }

    private void paintCd() {
        boolean blocked = cdLeft > 0 || busy;
        float a = blocked ? 0.45f : 1f;
        b1.setAlpha(a); b10.setAlpha(a); b50.setAlpha(a);
        if (cdLeft > 0) cd.setText(I18n.t("冷却中 ") + cdLeft + I18n.t(" 秒"));
        else cd.setText(busy ? I18n.t("扭蛋中…") : "");
    }

    private void spin(int n) {
        if (busy) return;
        if (cdLeft > 0) return;
        try {
            JSONObject r = py("gacha", n);
            if (!r.optBoolean("ok")) {
                String reason = r.optString("reason");
                String m;
                if ("cd".equals(reason)) { cdLeft = r.optInt("wait", 30); paintCd(); h.postDelayed(tick, 1000); return; }
                else if ("points".equals(reason)) m = I18n.t("积分不足");
                else if ("daily".equals(reason)) m = I18n.t("今日次数不足");
                else if ("remain".equals(reason)) m = I18n.t("今日次数不足") + " (" + r.optInt("remain") + ")";
                else m = I18n.t("读取失败: ") + reason;
                result.setText(m);
                return;
            }
            busy = true;
            paintCd();
            result.setText("");
            ObjectAnimator.ofFloat(egg, "translationX", 0f, 10f, -10f, 8f, -8f, 5f, 0f)
                    .setDuration(520).start();
            ObjectAnimator.ofFloat(egg, "rotation", 0f, 8f, -8f, 5f, -5f, 0f).setDuration(520).start();
            final JSONObject res = r;
            h.postDelayed(() -> {
                busy = false;
                showResult(res);
                refresh();
                paintCd();
            }, 560);
        } catch (Throwable t) {
            result.setText(I18n.t("读取失败: ") + t);
        }
    }

    private void showResult(JSONObject r) {
        try {
            StringBuilder sb = new StringBuilder();
            int count = r.optInt("count", 1);
            if (count == 1 && r.has("single")) {
                JSONObject s = r.optJSONObject("single");
                sb.append(s.optString("label"));
                int p = s.optInt("prize", 0);
                sb.append("  +").append(p).append(I18n.t(" 积分"));
                if (r.optInt("dev", 0) > 0) sb.append("  Dev +").append(r.optInt("dev", 0));
            } else {
                JSONArray arr = r.optJSONArray("results");
                if (arr != null) for (int i = 0; i < arr.length(); i++) {
                    JSONObject o = arr.optJSONObject(i);
                    sb.append("▸ ").append(o.optString("label")).append(" ×").append(o.optInt("n")).append("\n");
                }
                sb.append(I18n.t("消耗 ")).append(r.optInt("cost", 0)).append("P  →  ")
                  .append(I18n.t("获得 ")).append(r.optInt("total", 0)).append("P / Dev ")
                  .append(r.optInt("dev", 0));
            }
            result.setText(sb.toString());
        } catch (Throwable t) {
            result.setText(I18n.t("读取失败: ") + t);
        }
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
        refresh();
    }

    @Override protected void onPause() {
        super.onPause();
        h.removeCallbacks(tick);
    }
}
