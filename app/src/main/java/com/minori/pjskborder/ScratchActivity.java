package com.minori.pjskborder;

import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;

public class ScratchActivity extends Activity {
    private String myLang;
    private TextView tvTitle, btnBuy, tvBack;
    private LinearLayout list;
    private FrameLayout webWrap;
    private WebView web;
    private View block;
    private JSONArray games;
    private String game = null, gameName = null;
    private int face = 0, state = 0;
    private String xiIcons = "{}";
    private static final String BG1X1 = "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABALDA4MChAODQ4SERATGCgaGBYWGDEjJR0oOjM9PDkzODdASFxOQERXRTc4UG1RV19iZ2hnPk1xeXBkeFxlZ2P/2wBDARESEhgVGC8aGi9jQjhCY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2P/wAARCAABAAEDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDiKKKKoR//2Q==";

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_scratch);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        tvBack = findViewById(R.id.scr_back);
        tvTitle = findViewById(R.id.scr_title);
        list = findViewById(R.id.scr_list);
        webWrap = findViewById(R.id.scr_web_wrap);
        web = findViewById(R.id.scr_web);
        block = findViewById(R.id.scr_block);
        btnBuy = findViewById(R.id.scr_buy);
        tvBack.setOnClickListener(v -> stepBack());
        btnBuy.setOnClickListener(v -> doBuy());
        Fx.press(btnBuy);
        WebSettings ws = web.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        try (InputStream in = getAssets().open("scratch/xi_icons.json")) {
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] buf = new byte[8192]; int n;
            while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
            xiIcons = new String(bo.toByteArray(), "UTF-8");
        } catch (Throwable ignored) { }
        showGames();
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private GradientDrawable bg(int fill) {
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(10));
        g.setColor(fill);
        return g;
    }

    private JSONObject py(String mod, String fn, Object... args) throws Exception {
        return new JSONObject(Python.getInstance().getModule(mod).callAttr(fn, args).toString());
    }

    private String pyStr(String mod, String fn, Object... args) throws Exception {
        return String.valueOf(Python.getInstance().getModule(mod).callAttr(fn, args).toString());
    }

    private void showGames() {
        state = 0; game = null;
        tvTitle.setText(I18n.t("刮刮乐"));
        list.setVisibility(View.VISIBLE);
        webWrap.setVisibility(View.GONE);
        btnBuy.setVisibility(View.GONE);
        list.removeAllViews();
        try {
            games = new JSONArray(pyStr("scratch", "games_json"));
            for (int i = 0; i < games.length(); i++) {
                JSONObject g = games.optJSONObject(i);
                final String key = g.optString("key");
                final String name = g.optString("name");
                final JSONArray faces = g.optJSONArray("faces");
                list.addView(row(name, facesStr(faces), v -> showFaces(key, name, faces)));
            }
        } catch (Throwable t) {
            list.addView(row(I18n.t("读取失败: ") + t, "", null));
        }
    }

    private String facesStr(JSONArray faces) {
        StringBuilder sb = new StringBuilder();
        if (faces != null) for (int i = 0; i < faces.length(); i++) {
            if (i > 0) sb.append(" / ");
            sb.append(faces.optInt(i));
        }
        return sb.toString();
    }

    private void showFaces(String key, String name, JSONArray faces) {
        state = 1; game = key; gameName = name;
        tvTitle.setText(I18n.t(name));
        webWrap.setVisibility(View.GONE);
        btnBuy.setVisibility(View.GONE);
        list.setVisibility(View.VISIBLE);
        list.removeAllViews();
        if (faces == null) return;
        for (int i = 0; i < faces.length(); i++) {
            final int f = faces.optInt(i);
            list.addView(row(I18n.t("面值 ") + f, f + I18n.t(" 积分"), v -> showTicket(f)));
        }
    }

    private void showTicket(int f) {
        state = 2; face = f;
        tvTitle.setText(I18n.t(gameName) + " · " + f);
        list.setVisibility(View.GONE);
        webWrap.setVisibility(View.VISIBLE);
        btnBuy.setVisibility(View.VISIBLE);
        btnBuy.setText(I18n.t("购买 ") + f + I18n.t(" 积分"));
        try {
            JSONObject r = py("scratch", "gen", game, f);
            loadHtml(game, r.optJSONObject("ui").toString(), true);
        } catch (Throwable t) {
            Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_LONG).show();
        }
    }

    private void doBuy() {
        try {
            JSONObject r = py("ent", "scratch_buy", game, face);
            if (r.optBoolean("ok")) {
                loadHtml(game, r.optJSONObject("ui").toString(), false);
                Toast.makeText(this, I18n.t("已购买 ") + face + I18n.t(" 积分"), Toast.LENGTH_SHORT).show();
            } else {
                String reason = r.optString("reason");
                if ("cd".equals(reason)) Toast.makeText(this, I18n.t("冷却中 ") + r.optInt("wait", 30) + I18n.t(" 秒"), Toast.LENGTH_SHORT).show();
                else if ("points".equals(reason)) Toast.makeText(this, I18n.t("积分不足"), Toast.LENGTH_SHORT).show();
                else Toast.makeText(this, I18n.t("读取失败: ") + r.optString("msg"), Toast.LENGTH_LONG).show();
            }
        } catch (Throwable t) {
            Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_LONG).show();
        }
    }

    private void loadHtml(String game, String uiJson, boolean blockTouch) {
        try {
            String tplName = "scratch_template.html";
            if ("lumina".equals(game)) tplName = "scratch_lumina.html";
            else if ("xi".equals(game)) tplName = "scratch_xi.html";
            else if ("bida".equals(game)) tplName = "scratch_bida.html";
            else if ("anco".equals(game)) tplName = "scratch_anco.html";
            else if ("ganchang".equals(game)) tplName = "scratch_ganchang.html";
            try (InputStream in = getAssets().open("scratch/" + tplName)) {
                ByteArrayOutputStream bo = new ByteArrayOutputStream();
                byte[] buf = new byte[8192]; int n;
                while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
                String html = new String(bo.toByteArray(), "UTF-8");
                html = html.replace("__TICKETS_JSON__", "[" + uiJson + "]");
                html = html.replace("__INF_JSON__", "null");
                html = html.replace("/*__INF_GEN__*/", "");
                html = html.replace("__XI_ICONS__", xiIcons);
                html = html.replace("__BG_BASE64__", BG1X1);
                // 隐藏模板自带的「再来一张」按钮（下方 Java 的购买按钮已覆盖该功能）
                String hideCss = "<style>#againBtn{display:none !important;}</style>";
                if (html.contains("</head>")) html = html.replace("</head>", hideCss + "</head>");
                else html = html + hideCss;
                web.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
                block.setVisibility(blockTouch ? View.VISIBLE : View.GONE);
            }
        } catch (Throwable t) {
            Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_LONG).show();
        }
    }

    private View row(String title, String sub, View.OnClickListener c) {
        LinearLayout r = new LinearLayout(this);
        r.setOrientation(LinearLayout.VERTICAL);
        r.setPadding(dp(16), dp(12), dp(16), dp(12));
        r.setBackground(bg(0xFF141D2E));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(8);
        r.setLayoutParams(lp);
        TextView t1 = new TextView(this);
        t1.setText(title); t1.setTextColor(0xFFEEF3FF); t1.setTextSize(15);
        r.addView(t1);
        if (sub != null && !sub.isEmpty()) {
            TextView t2 = new TextView(this);
            t2.setText(sub); t2.setTextColor(0xFF8A95A8); t2.setTextSize(12);
            t2.setPadding(0, dp(2), 0, 0);
            r.addView(t2);
        }
        if (c != null) { r.setOnClickListener(c); Fx.press(r); }
        return r;
    }

    private void stepBack() {
        if (state == 2) {
            // 回到面值列表
            try {
                JSONArray gs = games;
                for (int i = 0; i < gs.length(); i++) {
                    JSONObject g = gs.optJSONObject(i);
                    if (g.optString("key").equals(game)) { showFaces(game, gameName, g.optJSONArray("faces")); return; }
                }
            } catch (Throwable ignored) { }
            showGames();
        } else if (state == 1) {
            showGames();
        } else {
            finish();
        }
    }

    @Override public void onBackPressed() {
        if (state > 0) { stepBack(); return; }
        super.onBackPressed();
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
