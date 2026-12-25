package com.minori.pjskborder;

import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/** 3D（单选 / 组选：百位 十位 个位 + 倍投；每日 20:30 停售 / 21:15 开奖） */
public class Lottery3DActivity extends Activity {
    private String myLang;
    private static final int MODE_SINGLE = 0, MODE_GROUP = 1;
    private int mode = MODE_SINGLE;
    private final int[] sel = {-1, -1, -1};   // 百 / 十 / 个
    private int multiple = 1;

    private LinearLayout root, posBox, resBox, betsBox;
    private TextView pointsTv, subTv, statsTv, tab0, tab1, clearBtn, buyBtn, typeHint;
    private LinearLayout selectedBox;
    private EditText multEt;
    private final Handler h = new Handler(Looper.getMainLooper());
    private long closeTs = 0, drawTs = 0;
    private String phase = "open", period = "";
    private boolean busyBuy = false;

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private GradientDrawable bg(int fill, int stroke, int rDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        if (stroke != 0) g.setStroke(dp(1), stroke);
        g.setCornerRadius(dp(rDp));
        return g;
    }

    private GradientDrawable oval(int fill, int stroke) {
        GradientDrawable g = new GradientDrawable();
        g.setShape(GradientDrawable.OVAL);
        g.setColor(fill);
        if (stroke != 0) g.setStroke(dp(1.5f), stroke);
        return g;
    }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        LinearLayout outer = new LinearLayout(this);
        outer.setOrientation(LinearLayout.VERTICAL);
        outer.setBackgroundResource(R.drawable.bg_page);
        setContentView(outer);
        Insets.apply(this);
        Back.attach(this);
        android.widget.ScrollView sv = new android.widget.ScrollView(this);
        sv.setFillViewport(true);
        sv.setLayoutParams(new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(12), 0, dp(12), dp(12));
        sv.addView(root);
        outer.addView(sv);

        LinearLayout tr = new LinearLayout(this);
        tr.setOrientation(LinearLayout.HORIZONTAL);
        tr.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = new TextView(this);
        title.setText("3D");
        title.setTextColor(0xFFDFE6F2);
        title.setTextSize(20);
        title.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        title.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        tr.addView(title);
        pointsTv = new TextView(this);
        pointsTv.setText(I18n.t("积分 ") + "—");
        pointsTv.setTextColor(0xFF9FC4FF);
        pointsTv.setTextSize(13);
        tr.addView(pointsTv);
        root.addView(tr);

        subTv = new TextView(this);
        subTv.setTextColor(0xFF8A95A8);
        subTv.setTextSize(12);
        root.addView(subTv);

        resBox = new LinearLayout(this);
        resBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(resBox);

        LinearLayout tabs = new LinearLayout(this);
        tabs.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams tl = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tl.topMargin = dp(8);
        tabs.setLayoutParams(tl);
        tab0 = makeTab(I18n.t("单选"), MODE_SINGLE);
        tab1 = makeTab(I18n.t("组选"), MODE_GROUP);
        tabs.addView(tab0); tabs.addView(tab1);
        root.addView(tabs);

        selectedBox = new LinearLayout(this);
        selectedBox.setOrientation(LinearLayout.VERTICAL);
        selectedBox.setPadding(0, dp(8), 0, dp(2));
        root.addView(selectedBox);

        posBox = new LinearLayout(this);
        posBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(posBox);

        statsTv = new TextView(this);
        statsTv.setTextColor(0xFFDFE6F2);
        statsTv.setTextSize(13);
        statsTv.setPadding(0, dp(8), 0, dp(4));
        root.addView(statsTv);

        LinearLayout btns = new LinearLayout(this);
        btns.setOrientation(LinearLayout.HORIZONTAL);
        btns.setGravity(Gravity.CENTER_VERTICAL);
        clearBtn = smallBtn(I18n.t("清空"), 0xFF9FB0C8);
        clearBtn.setOnClickListener(v -> { sel[0] = sel[1] = sel[2] = -1; rebuildPos(); refreshAll(); });
        buyBtn = new TextView(this);
        buyBtn.setText(I18n.t("确认购买"));
        buyBtn.setTextColor(0xFFFFFFFF);
        buyBtn.setTextSize(15);
        buyBtn.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        buyBtn.setGravity(Gravity.CENTER);
        buyBtn.setPadding(0, dp(10), 0, dp(10));
        buyBtn.setBackground(bg(0xFF3F7BFF, 0, 12));
        LinearLayout.LayoutParams bpl = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
        bpl.leftMargin = dp(8);
        buyBtn.setLayoutParams(bpl);
        buyBtn.setOnClickListener(v -> doBuy());
        btns.addView(clearBtn);
        btns.addView(buyBtn);
        root.addView(btns);

        betsBox = new LinearLayout(this);
        betsBox.setOrientation(LinearLayout.VERTICAL);
        betsBox.setPadding(0, dp(10), 0, 0);
        root.addView(betsBox);

        rebuildPos();
        refreshAll();
        loadState();
    }

    private TextView makeTab(String t, final int m) {
        TextView tv = new TextView(this);
        tv.setText(t);
        tv.setTextSize(14);
        tv.setGravity(Gravity.CENTER);
        tv.setPadding(0, dp(8), 0, dp(8));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
        lp.rightMargin = dp(6);
        tv.setLayoutParams(lp);
        tv.setOnClickListener(v -> {
            if (mode == m) return;
            mode = m;
            refreshTabs();
            refreshAll();
        });
        return tv;
    }

    private void refreshTabs() {
        int onFill = 0xFF1D3557, offFill = 0xFF141D2E;
        int onStroke = 0xFF6F9BFF, offStroke = 0xFF26364F;
        int onTxt = 0xFFEEF3FF, offTxt = 0xFF8A95A8;
        TextView[] ts = {tab0, tab1};
        for (int i = 0; i < 2; i++) {
            boolean on = (i == mode);
            ts[i].setBackground(bg(on ? onFill : offFill, on ? onStroke : offStroke, 12));
            ts[i].setTextColor(on ? onTxt : offTxt);
        }
    }

    private TextView smallBtn(String t, int color) {
        TextView tv = new TextView(this);
        tv.setText(t);
        tv.setTextColor(color);
        tv.setTextSize(12);
        tv.setPadding(dp(14), dp(8), dp(14), dp(8));
        tv.setBackground(bg(0xFF1B2740, 0xFF26364F, 10));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.rightMargin = dp(8);
        tv.setLayoutParams(lp);
        return tv;
    }

    private static String pad2(int n) { return String.format(Locale.US, "%02d", n); }

    private int colsForBalls() {
        float dpW = getResources().getDisplayMetrics().widthPixels
                / getResources().getDisplayMetrics().density;
        int avail = (int) (dpW - 24 - 4);
        int cols = avail / 43;      // 球 36 + 间距 6 = 42~43
        return Math.max(4, Math.min(12, cols));
    }

    private TextView makeBall(final int n, boolean selected, View.OnClickListener l) {
        TextView tv = new TextView(this);
        tv.setText(String.valueOf(n));
        tv.setTextSize(14);
        tv.setGravity(Gravity.CENTER);
        if (selected) {
            tv.setBackground(oval(0xFF6F9BFF, 0));
            tv.setTextColor(0xFFFFFFFF);
        } else {
            tv.setBackground(oval(0xFF1A2233, 0xFF6F9BFF));
            tv.setTextColor(0xFF9FC4FF);
        }
        int sz = dp(36);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(sz, sz);
        lp.rightMargin = dp(6);
        lp.bottomMargin = dp(6);
        tv.setLayoutParams(lp);
        tv.setOnClickListener(l);
        return tv;
    }

    private void rebuildPos() {
        posBox.removeAllViews();
        String[] labels = {I18n.t("百位"), I18n.t("十位"), I18n.t("个位")};
        for (int p = 0; p < 3; p++) {
            final int pos = p;
            LinearLayout box = new LinearLayout(this);
            box.setOrientation(LinearLayout.VERTICAL);
            box.setPadding(0, dp(4), 0, dp(2));
            TextView lab = new TextView(this);
            lab.setText(labels[p]);
            lab.setTextColor(0xFF9FC4FF);
            lab.setTextSize(12);
            box.addView(lab);
            LinearLayout row = null;
            int perRow = colsForBalls();
            for (int n = 0; n <= 9; n++) {
                if (n % perRow == 0) {
                    row = new LinearLayout(this);
                    row.setOrientation(LinearLayout.HORIZONTAL);
                    box.addView(row);
                }
                final int digit = n;
                row.addView(makeBall(digit, sel[pos] == digit, v -> {
                    sel[pos] = (sel[pos] == digit) ? -1 : digit;
                    rebuildPos();
                    refreshAll();
                }));
            }
            posBox.addView(box);
        }
        posBox.addView(buildMultiArea());
    }

    private View buildMultiArea() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(0, dp(6), 0, 0);
        TextView lab = new TextView(this);
        lab.setText(I18n.t("倍数"));
        lab.setTextColor(0xFF9FC4FF);
        lab.setTextSize(12);
        box.addView(lab);
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(6), 0, 0);
        TextView minus = new TextView(this);
        minus.setText("−");
        minus.setTextColor(0xFFDFE6F2);
        minus.setTextSize(18);
        minus.setGravity(Gravity.CENTER);
        minus.setBackground(bg(0xFF1B2740, 0xFF26364F, 10));
        minus.setLayoutParams(new LinearLayout.LayoutParams(dp(32), dp(34)));
        row.addView(minus);
        multEt = new EditText(this);
        multEt.setText("1");
        multEt.setTextColor(0xFFDFE6F2);
        multEt.setTextSize(14);
        multEt.setGravity(Gravity.CENTER);
        multEt.setSingleLine(true);
        multEt.setBackground(bg(0xFF141D2E, 0xFF26364F, 10));
        multEt.setInputType(InputType.TYPE_CLASS_NUMBER);
        LinearLayout.LayoutParams mlp = new LinearLayout.LayoutParams(dp(44), dp(34));
        mlp.leftMargin = dp(4); mlp.rightMargin = dp(4);
        multEt.setLayoutParams(mlp);
        row.addView(multEt);
        TextView plus = new TextView(this);
        plus.setText("+");
        plus.setTextColor(0xFFDFE6F2);
        plus.setTextSize(18);
        plus.setGravity(Gravity.CENTER);
        plus.setBackground(bg(0xFF1B2740, 0xFF26364F, 10));
        plus.setLayoutParams(new LinearLayout.LayoutParams(dp(32), dp(34)));
        row.addView(plus);
        box.addView(row);
        TextView hint = new TextView(this);
        hint.setText(I18n.t("1~99，可输入"));
        hint.setTextColor(0xFF8A95A8);
        hint.setTextSize(10);
        hint.setPadding(0, dp(4), 0, 0);
        box.addView(hint);
        minus.setOnClickListener(v -> setMultiple(multiple - 1));
        plus.setOnClickListener(v -> setMultiple(multiple + 1));
        multEt.setOnFocusChangeListener((v, has) -> { if (!has) parseMult(); });
        multEt.addTextChangedListener(new android.text.TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void afterTextChanged(android.text.Editable s) {
                if (multEt.hasFocus()) parseMult();
            }
        });
        return box;
    }

    private void parseMult() {
        try { setMultiple(Integer.parseInt(multEt.getText().toString().replaceAll("[^0-9]", ""))); }
        catch (Throwable ignored) { }
    }

    private void setMultiple(int v) {
        if (v < 1) v = 1;
        if (v > 99) v = 99;
        multiple = v;
        if (multEt != null) {
            String cur = multEt.getText().toString();
            if (!String.valueOf(multiple).equals(cur)) {
                multEt.setText(String.valueOf(multiple));
                multEt.setSelection(multEt.getText().length());
            }
        }
        refreshAll();
    }

    private TextView plainBall(int n, int szDp, int txtSp) {
        TextView tv = new TextView(this);
        tv.setText(String.valueOf(n));
        tv.setTextSize(txtSp);
        tv.setGravity(Gravity.CENTER);
        tv.setBackground(oval(0xFF6F9BFF, 0));
        tv.setTextColor(0xFFFFFFFF);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(szDp), dp(szDp));
        lp.rightMargin = dp(4);
        tv.setLayoutParams(lp);
        return tv;
    }

    private String typeLabelOf(int[] d) {
        if (mode == MODE_SINGLE) return I18n.t("单选");
        int uniq = 1;
        if (d[0] != d[1] && d[1] != d[2] && d[0] != d[2]) uniq = 3;
        else if (d[0] != d[1] || d[1] != d[2]) uniq = 2;
        if (uniq == 3) return I18n.t("组选6");
        if (uniq == 2) return I18n.t("组选3");
        return I18n.t("组选（不支持三个相同）");
    }

    private void refreshAll() {
        refreshTabs();
        selectedBox.removeAllViews();
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(3), 0, 0);
        String[] names = {I18n.t("百 "), I18n.t("十 "), I18n.t("个 ")};
        for (int i = 0; i < 3; i++) {
            TextView lab = new TextView(this);
            lab.setText(names[i]);
            lab.setTextColor(0xFF9FC4FF);
            lab.setTextSize(11);
            row.addView(lab);
            if (sel[i] >= 0) {
                row.addView(plainBall(sel[i], 26, 12));
            } else {
                TextView none = new TextView(this);
                none.setText("—  ");
                none.setTextColor(0xFF5D6F8C);
                none.setTextSize(12);
                row.addView(none);
            }
        }
        selectedBox.addView(row);
        if (sel[0] >= 0 && sel[1] >= 0 && sel[2] >= 0) {
            typeHint = new TextView(this);
            typeHint.setText(typeLabelOf(sel));
            typeHint.setTextColor(0xFF8FD18F);
            typeHint.setTextSize(12);
            typeHint.setPadding(0, dp(3), 0, 0);
            selectedBox.addView(typeHint);
        }
        statsTv.setText(I18n.t("注数 ") + multiple + "  ·  " + I18n.t("单价 ") + 2 + I18n.t(" 积分")
                + "  ·  " + I18n.t("应付积分 ") + (multiple * 2));
    }

    private void toast(String t) { Toast.makeText(this, t, Toast.LENGTH_SHORT).show(); }

    private void loadState() {
        new Thread(() -> {
            try {
                String js = Python.getInstance().getModule("ent").callAttr("lottery3d_state").toString();
                JSONObject st = new JSONObject(js);
                runOnUiThread(() -> applyState(st));
            } catch (Throwable t) {
                runOnUiThread(() -> subTv.setText(I18n.t("读取失败: ") + t));
            }
        }).start();
    }

    private void applyState(JSONObject st) {
        if (st == null) return;
        if (!st.optBoolean("ok", false)) {
            subTv.setText(I18n.t("读取失败: ") + st.optString("msg", ""));
            return;
        }
        period = st.optString("period", "");
        phase = st.optString("phase", "open");
        closeTs = st.optLong("close_ts", 0);
        drawTs = st.optLong("draw_ts", 0);
        pointsTv.setText(I18n.t("积分 ") + st.optInt("points", 0));
        updateSub();
        renderResult(st);
        renderBets(st);
    }

    private String timeStr(long ts) {
        if (ts <= 0) return "—";
        SimpleDateFormat f = new SimpleDateFormat("MM-dd HH:mm", Locale.getDefault());
        f.setTimeZone(TimeZone.getDefault());
        return f.format(new Date(ts * 1000L));
    }

    private void updateSub() {
        if (subTv == null) return;
        String tz = " (" + Tz.deviceLabel() + ")";
        String head = I18n.t("第 ") + period + I18n.t(" 期") + " · ";
        if ("drawn".equals(phase)) subTv.setText(head + I18n.t("已开奖"));
        else if ("closed".equals(phase)) {
            long left = drawTs - System.currentTimeMillis() / 1000L;
            if (left < 0) left = 0;
            subTv.setText(head + I18n.t("已停售 · 开奖 ") + timeStr(drawTs) + tz
                    + "  (" + (left / 60) + ":" + String.format(Locale.US, "%02d", left % 60) + ")");
        } else {
            long left = closeTs - System.currentTimeMillis() / 1000L;
            if (left < 0) left = 0;
            subTv.setText(head + I18n.t("销售中 · 停售 ") + timeStr(closeTs) + tz
                    + " · " + I18n.t("开奖 ") + timeStr(drawTs) + tz
                    + "  (" + (left / 60) + ":" + String.format(Locale.US, "%02d", left % 60) + ")");
        }
    }

    private void addResultBlock(String label, JSONObject r, boolean current) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(0, dp(6), 0, dp(2));
        TextView lab = new TextView(this);
        lab.setText(label + (r.optString("period", "").isEmpty() ? "" : " (" + r.optString("period") + ")"));
        lab.setTextColor(0xFF9FC4FF);
        lab.setTextSize(12);
        box.addView(lab);
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(4), 0, 0);
        JSONArray da = r.optJSONArray("digits");
        if (da != null) for (int i = 0; i < da.length(); i++) row.addView(plainBall(da.optInt(i, 0), 28, 12));
        box.addView(row);
        if (current || r.optInt("bets_total", 0) > 0 || r.optInt("win", 0) > 0) {
            TextView info = new TextView(this);
            info.setTextColor(0xFF8FD18F);
            info.setTextSize(12);
            info.setPadding(0, dp(4), 0, 0);
            info.setText(I18n.t("投注 ") + r.optInt("bets_total", 0) + I18n.t(" 注 · 中奖 ")
                    + r.optInt("win", 0) + I18n.t(" 积分 · Dev ") + r.optInt("dev", 0));
            box.addView(info);
        }
        resBox.addView(box);
    }

    private void renderResult(JSONObject st) {
        resBox.removeAllViews();
        JSONObject cur = st.optJSONObject("result");
        JSONObject last = st.optJSONObject("last");
        if (cur != null) addResultBlock(I18n.t("本期开奖"), cur, true);
        if (last != null) addResultBlock(I18n.t("上期开奖"), last, false);
    }

    private void renderBets(JSONObject st) {
        betsBox.removeAllViews();
        JSONArray bets = st.optJSONArray("bets");
        TextView head = new TextView(this);
        head.setText(I18n.t("当期已投注") + "（" + st.optInt("bets_total", 0) + I18n.t(" 注") + "）");
        head.setTextColor(0xFF9FC4FF);
        head.setTextSize(12);
        betsBox.addView(head);
        if (bets == null || bets.length() == 0) {
            TextView none = new TextView(this);
            none.setText(I18n.t("本期还没有投注～"));
            none.setTextColor(0xFF8A95A8);
            none.setTextSize(12);
            none.setPadding(0, dp(4), 0, 0);
            betsBox.addView(none);
            return;
        }
        for (int i = 0; i < bets.length(); i++) {
            JSONObject t = bets.optJSONObject(i);
            if (t == null) continue;
            StringBuilder sb = new StringBuilder();
            sb.append(I18n.t(t.optString("label", "")));
            JSONArray da = t.optJSONArray("digits");
            if (da != null) for (int k = 0; k < da.length(); k++) sb.append(" ").append(da.optInt(k, 0));
            if (t.optInt("multiple", 1) > 1) sb.append(" ×").append(t.optInt("multiple", 1));
            sb.append(" · ").append(t.optInt("cost", 0)).append(I18n.t(" 积分"));
            TextView tv = new TextView(this);
            tv.setText(sb.toString());
            tv.setTextColor(0xFFCFDCF5);
            tv.setTextSize(12);
            tv.setPadding(0, dp(5), 0, 0);
            betsBox.addView(tv);
        }
    }

    private void doBuy() {
        if (busyBuy) return;
        if ("drawn".equals(phase)) { toast(I18n.t("本期已开奖，请等下期")); return; }
        if ("closed".equals(phase)) { toast(I18n.t("本期已停售，等待开奖")); return; }
        if (sel[0] < 0 || sel[1] < 0 || sel[2] < 0) { toast(I18n.t("请选择百位、十位、个位")); return; }
        if (mode == MODE_GROUP && sel[0] == sel[1] && sel[1] == sel[2]) {
            toast(I18n.t("组选不支持三个相同数字，请用单选"));
            return;
        }
        try {
            JSONObject p = new JSONObject();
            p.put("kind", mode == MODE_SINGLE ? "single" : "group");
            JSONArray da = new JSONArray();
            da.put(sel[0]); da.put(sel[1]); da.put(sel[2]);
            p.put("digits", da);
            p.put("multiple", multiple);
            final String payload = p.toString();
            busyBuy = true;
            new Thread(() -> {
                try {
                    String js = Python.getInstance().getModule("ent").callAttr("lottery3d_buy", payload).toString();
                    JSONObject res = new JSONObject(js);
                    runOnUiThread(() -> {
                        busyBuy = false;
                        if (res.optBoolean("ok", false)) {
                            toast(I18n.t("购买成功"));
                            sel[0] = sel[1] = sel[2] = -1;
                            rebuildPos();
                            refreshAll();
                            applyState(res);
                        } else {
                            String why = res.optString("reason", "");
                            if ("closed".equals(why)) toast(I18n.t("本期已停售，等待开奖"));
                            else if ("drawn".equals(why)) toast(I18n.t("本期已开奖，请等下期"));
                            else if ("points".equals(why)) toast(I18n.t("积分不足"));
                            else if ("group_same".equals(why)) toast(I18n.t("组选不支持三个相同数字，请用单选"));
                            else toast(I18n.t("号码不合法") + " (" + why + ")");
                        }
                    });
                } catch (Throwable t) {
                    runOnUiThread(() -> { busyBuy = false; toast(I18n.t("购买失败: ") + t); });
                }
            }).start();
        } catch (Throwable t) {
            busyBuy = false;
            toast(I18n.t("购买失败: ") + t);
        }
    }

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            updateSub();
            h.postDelayed(this, 1000);
        }
    };

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
        loadState();
        h.postDelayed(tick, 1000);
    }

    @Override protected void onPause() {
        super.onPause();
        h.removeCallbacks(tick);
    }
}
