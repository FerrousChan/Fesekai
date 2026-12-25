package com.minori.pjskborder;

import android.app.Activity;
import android.content.res.ColorStateList;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.Locale;
import java.util.TreeSet;

/** JUMP!双色球（本地版；规则同 bot；定时开奖 + 错过补开） */
public class LotteryActivity extends Activity {
    private String myLang;
    private static final int MODE_SINGLE = 0, MODE_COMPLEX = 1, MODE_DAN = 2;
    private int mode = MODE_SINGLE;
    private final TreeSet<Integer> reds = new TreeSet<>(), blues = new TreeSet<>(),
            dan = new TreeSet<>(), tuo = new TreeSet<>();
    private int multiple = 1;

    private LinearLayout root, redBox, blueBox, resBox, betsBox;
    private TextView pointsTv, subTv, statsTv, tab0, tab1, tab2, randomBtn, clearBtn, buyBtn;
    private LinearLayout selectedBox;
    private EditText multEt;
    private final Handler h = new Handler(Looper.getMainLooper());
    private JSONObject state;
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
        ScrollView sv = new ScrollView(this);
        sv.setFillViewport(true);
        sv.setLayoutParams(new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(12), 0, dp(12), dp(12));
        sv.addView(root);
        outer.addView(sv);

        // 标题行
        LinearLayout tr = new LinearLayout(this);
        tr.setOrientation(LinearLayout.HORIZONTAL);
        tr.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = new TextView(this);
        title.setText(I18n.t("双色球"));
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

        // 玩法 tab
        LinearLayout tabs = new LinearLayout(this);
        tabs.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams tl = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tl.topMargin = dp(8);
        tabs.setLayoutParams(tl);
        tab0 = makeTab(I18n.t("单式"), 0);
        tab1 = makeTab(I18n.t("复式"), 1);
        tab2 = makeTab(I18n.t("胆拖"), 2);
        tabs.addView(tab0); tabs.addView(tab1); tabs.addView(tab2);
        root.addView(tabs);

        selectedBox = new LinearLayout(this);
        selectedBox.setOrientation(LinearLayout.VERTICAL);
        selectedBox.setPadding(0, dp(8), 0, dp(2));
        root.addView(selectedBox);

        // 中下方：红区 → 蓝区 → 倍数区（上下排列，避免横向超界）
        LinearLayout areas = new LinearLayout(this);
        areas.setOrientation(LinearLayout.VERTICAL);
        redBox = new LinearLayout(this);
        redBox.setOrientation(LinearLayout.VERTICAL);
        redBox.setPadding(0, dp(4), 0, dp(6));
        blueBox = new LinearLayout(this);
        blueBox.setOrientation(LinearLayout.VERTICAL);
        blueBox.setPadding(0, 0, 0, dp(6));
        areas.addView(redBox);
        areas.addView(blueBox);
        areas.addView(buildMultiArea());
        root.addView(areas);

        statsTv = new TextView(this);
        statsTv.setTextColor(0xFFDFE6F2);
        statsTv.setTextSize(13);
        statsTv.setPadding(0, dp(8), 0, dp(4));
        root.addView(statsTv);

        // 按钮行
        LinearLayout btns = new LinearLayout(this);
        btns.setOrientation(LinearLayout.HORIZONTAL);
        btns.setGravity(Gravity.CENTER_VERTICAL);
        randomBtn = smallBtn(I18n.t("机选"), 0xFF9FC4FF);
        randomBtn.setOnClickListener(v -> doRandom());
        clearBtn = smallBtn(I18n.t("清空"), 0xFF9FB0C8);
        clearBtn.setOnClickListener(v -> { reds.clear(); blues.clear(); dan.clear(); tuo.clear(); rebuildGrids(); refreshAll(); });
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
        btns.addView(randomBtn);
        btns.addView(clearBtn);
        btns.addView(buyBtn);
        root.addView(btns);

        betsBox = new LinearLayout(this);
        betsBox.setOrientation(LinearLayout.VERTICAL);
        betsBox.setPadding(0, dp(10), 0, 0);
        root.addView(betsBox);

        rebuildGrids();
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
            reds.clear(); blues.clear(); dan.clear(); tuo.clear();
            refreshTabs();
            rebuildGrids();
            refreshAll();
        });
        return tv;
    }

    private void refreshTabs() {
        int onFill = 0xFF1D3557, offFill = 0xFF141D2E;
        int onStroke = 0xFF6F9BFF, offStroke = 0xFF26364F;
        int onTxt = 0xFFEEF3FF, offTxt = 0xFF8A95A8;
        TextView[] ts = {tab0, tab1, tab2};
        for (int i = 0; i < 3; i++) {
            boolean on = (i == mode);
            ts[i].setBackground(bg(on ? onFill : offFill, on ? onStroke : offStroke, 12));
            ts[i].setTextColor(on ? onTxt : offTxt);
        }
        randomBtn.setVisibility(mode == MODE_SINGLE ? View.VISIBLE : View.GONE);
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

    private View buildMultiArea() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        TextView lab = new TextView(this);
        lab.setText(I18n.t("倍数"));
        lab.setTextColor(0xFF9FC4FF);
        lab.setTextSize(12);
        box.addView(lab);
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(8), 0, 0);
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
        minus.setOnClickListener(v -> { setMultiple(multiple - 1); });
        plus.setOnClickListener(v -> { setMultiple(multiple + 1); });
        multEt.setOnFocusChangeListener((v, has) -> { if (!has) parseMult(); });
        multEt.addTextChangedListener(new android.text.TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void afterTextChanged(android.text.Editable s) {
                if (!multEt.hasFocus()) return;
                parseMult();
            }
        });
        return box;
    }

    private void parseMult() {
        try {
            int v = Integer.parseInt(multEt.getText().toString().replaceAll("[^0-9]", ""));
            setMultiple(v);
        } catch (Throwable ignored) { }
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

    private void doRandom() {
        if (mode != MODE_SINGLE) return;
        reds.clear(); blues.clear();
        ArrayList<Integer> pool = new ArrayList<>();
        for (int i = 1; i <= 33; i++) pool.add(i);
        java.util.Collections.shuffle(pool);
        for (int i = 0; i < 6; i++) reds.add(pool.get(i));
        blues.add(1 + new java.util.Random().nextInt(16));
        rebuildGrids();
        refreshAll();
    }

    private void clearSelection() {
        reds.clear(); blues.clear(); dan.clear(); tuo.clear();
        rebuildGrids();
        refreshAll();
    }

    // ==================== 球网格 ====================
    /** 按屏幕宽度算每行能放几个球（球 34dp + 间距 5dp = 39dp） */
    private int colsForBalls() {
        float dpW = getResources().getDisplayMetrics().widthPixels
                / getResources().getDisplayMetrics().density;
        int avail = (int) (dpW - 24 - 4);
        int cols = avail / 39;
        return Math.max(4, Math.min(12, cols));
    }

    private TextView makeBall(final int n, final boolean isRed, boolean selected, View.OnClickListener l) {
        TextView tv = new TextView(this);
        tv.setText(String.format(Locale.US, "%02d", n));
        tv.setTextSize(11);
        tv.setGravity(Gravity.CENTER);
        int col = isRed ? 0xFFE5484D : 0xFF3F7BFF;
        if (selected) {
            tv.setBackground(oval(col, 0));
            tv.setTextColor(0xFFFFFFFF);
        } else {
            tv.setBackground(oval(0xFF1A2233, col));
            tv.setTextColor(col);
        }
        int sz = dp(34);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(sz, sz);
        lp.rightMargin = dp(5);
        lp.bottomMargin = dp(5);
        tv.setLayoutParams(lp);
        tv.setOnClickListener(l);
        return tv;
    }

    private LinearLayout gridOf(int from, int to, int cols, boolean isRed,
                                java.util.function.Function<Integer, Boolean> isSel,
                                java.util.function.Consumer<Integer> onClick,
                                java.util.function.Function<Integer, Boolean> enabled) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        LinearLayout row = null;
        int cnt = 0;
        for (int n = from; n <= to; n++) {
            if (cnt % cols == 0) {
                row = new LinearLayout(this);
                row.setOrientation(LinearLayout.HORIZONTAL);
                box.addView(row);
            }
            final int num = n;
            boolean en = enabled == null || enabled.apply(num);
            TextView tv = makeBall(num, isRed, isSel.apply(num), v -> {
                if (enabled != null && !enabled.apply(num)) return;
                onClick.accept(num);
            });
            if (!en) tv.setAlpha(0.25f);
            row.addView(tv);
            cnt++;
        }
        return box;
    }

    private void rebuildGrids() {
        if (redBox == null) return;
        redBox.removeAllViews();
        blueBox.removeAllViews();

        if (mode == MODE_DAN) {
            redBox.addView(sectionLabel(I18n.t("胆码") + " (1~6)"));
            redBox.addView(gridOf(1, 33, colsForBalls(), true,
                    dan::contains,
                    n -> {
                        if (dan.contains(n)) dan.remove(n);
                        else {
                            if (dan.size() >= 6) { toast(I18n.t("胆码最多 6 个")); return; }
                            if (tuo.contains(n)) { toast(I18n.t("胆码和拖码不能重复")); return; }
                            dan.add(n);
                        }
                        rebuildGrids(); refreshAll();
                    },
                    n -> !tuo.contains(n)));
            redBox.addView(sectionLabel(I18n.t("拖码")));
            redBox.addView(gridOf(1, 33, colsForBalls(), true,
                    tuo::contains,
                    n -> {
                        if (tuo.contains(n)) tuo.remove(n);
                        else {
                            if (dan.contains(n)) { toast(I18n.t("胆码和拖码不能重复")); return; }
                            if (dan.size() + tuo.size() >= 20) { toast(I18n.t("胆码+拖码最多 20 个")); return; }
                            tuo.add(n);
                        }
                        rebuildGrids(); refreshAll();
                    },
                    n -> !dan.contains(n)));
        } else {
            redBox.addView(sectionLabel(I18n.t("红球") + " 01~33" + (mode == MODE_SINGLE ? " (选 6)" : " (6~20)")));
            redBox.addView(gridOf(1, 33, colsForBalls(), true, reds::contains, n -> {
                if (reds.contains(n)) reds.remove(n);
                else {
                    if (mode == MODE_SINGLE && reds.size() >= 6) { toast(I18n.t("单式红球只能选 6 个")); return; }
                    if (mode == MODE_COMPLEX && reds.size() >= 20) { toast(I18n.t("红球最多 20 个")); return; }
                    reds.add(n);
                }
                rebuildGrids(); refreshAll();
            }, null));
        }
        blueBox.addView(sectionLabel(I18n.t("蓝球") + " 01~16" + (mode == MODE_SINGLE ? " (选 1)" : " (1~16)")));
        blueBox.addView(gridOf(1, 16, colsForBalls(), false, blues::contains, n -> {
            if (blues.contains(n)) blues.remove(n);
            else {
                if (mode == MODE_SINGLE && blues.size() >= 1) { toast(I18n.t("单式蓝球只能选 1 个")); return; }
                blues.add(n);
            }
            rebuildGrids(); refreshAll();
        }, null));
    }

    private TextView sectionLabel(String t) {
        TextView tv = new TextView(this);
        tv.setText(t);
        tv.setTextColor(0xFF9FC4FF);
        tv.setTextSize(12);
        tv.setPadding(0, 0, 0, dp(5));
        return tv;
    }

    private static String pad2(int n) { return String.format(Locale.US, "%02d", n); }

    private static String joinNums(java.util.Set<Integer> s) {
        StringBuilder sb = new StringBuilder();
        for (int n : s) {
            if (sb.length() > 0) sb.append(" ");
            sb.append(pad2(n));
        }
        return sb.length() == 0 ? "—" : sb.toString();
    }

    private void refreshAll() {
        refreshTabs();
        refreshSelectedBalls();
        int cnt = calcCount();
        if (statsTv != null) {
            statsTv.setText(I18n.t("注数 ") + cnt + "  ·  " + I18n.t("单价 ") + 2 + I18n.t(" 积分")
                    + "  ·  " + I18n.t("应付积分 ") + (cnt * 2));
        }
    }

    /** 已选号码直接铺开成球（红在前蓝在后；胆拖分 胆/拖/蓝 三行） */
    private void refreshSelectedBalls() {
        if (selectedBox == null) return;
        selectedBox.removeAllViews();
        if (mode == MODE_DAN) {
            addSelRow(I18n.t("胆 "), dan, true);
            addSelRow(I18n.t("拖 "), tuo, true);
            addSelRow(I18n.t("蓝 "), blues, false);
            return;
        }
        java.util.List<int[]> all = new ArrayList<>();
        for (int n : reds) all.add(new int[]{n, 1});
        for (int n : blues) all.add(new int[]{n, 0});
        if (all.isEmpty()) {
            TextView none = new TextView(this);
            none.setText(I18n.t("未选择"));
            none.setTextColor(0xFF5D6F8C);
            none.setTextSize(12);
            none.setPadding(0, dp(4), 0, dp(2));
            selectedBox.addView(none);
            return;
        }
        addBallsFlow(all);
    }

    private void addBallsFlow(java.util.List<int[]> all) {
        int per = colsForBalls();
        LinearLayout row = null;
        for (int idx = 0; idx < all.size(); idx++) {
            if (idx % per == 0) {
                row = new LinearLayout(this);
                row.setOrientation(LinearLayout.HORIZONTAL);
                row.setPadding(0, dp(2), 0, 0);
                selectedBox.addView(row);
            }
            int[] it = all.get(idx);
            row.addView(plainBall(it[0], it[1] == 1, 24, 10));
        }
    }

    private void addSelRow(String label, java.util.Set<Integer> nums, boolean isRed) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(3), 0, 0);
        TextView lab = new TextView(this);
        lab.setText(label);
        lab.setTextColor(0xFF9FC4FF);
        lab.setTextSize(11);
        lab.setPadding(0, 0, dp(4), 0);
        row.addView(lab);
        if (nums == null || nums.isEmpty()) {
            TextView none = new TextView(this);
            none.setText("—");
            none.setTextColor(0xFF5D6F8C);
            none.setTextSize(12);
            row.addView(none);
        } else {
            int cnt = 0;
            for (int n : nums) {
                if (cnt >= 12) break;
                row.addView(plainBall(n, isRed, 24, 10));
                cnt++;
            }
            if (nums.size() > 12) {
                TextView more = new TextView(this);
                more.setText("+" + (nums.size() - 12));
                more.setTextColor(0xFF8A95A8);
                more.setTextSize(10);
                row.addView(more);
            }
        }
        selectedBox.addView(row);
    }

    private static long combInt(int n, int k) {
        if (k < 0 || k > n) return 0;
        long r = 1;
        for (int i = 1; i <= k; i++) r = r * (n - k + i) / i;
        return r;
    }

    private int calcCount() {
        long count = 0;
        if (mode == MODE_SINGLE) {
            if (reds.size() == 6 && blues.size() == 1) count = multiple;
        } else if (mode == MODE_COMPLEX) {
            if (reds.size() >= 6 && reds.size() <= 20 && blues.size() >= 1)
                count = combInt(reds.size(), 6) * blues.size() * multiple;
        } else {
            if (dan.size() >= 1 && dan.size() <= 6) {
                int need = 6 - dan.size();
                if (tuo.size() >= need && dan.size() + tuo.size() <= 20 && blues.size() >= 1)
                    count = combInt(tuo.size(), need) * blues.size() * multiple;
            }
        }
        if (count > 10000) count = 10000; // 仅显示上限内
        return (int) count;
    }

    private void toast(String t) {
        Toast.makeText(this, t, Toast.LENGTH_SHORT).show();
    }

    // ==================== 与 Python 通信 ====================
    private void loadState() {
        new Thread(() -> {
            try {
                String js = Python.getInstance().getModule("ent").callAttr("lottery_state").toString();
                JSONObject st = new JSONObject(js);
                runOnUiThread(() -> applyState(st));
            } catch (Throwable t) {
                runOnUiThread(() -> subTv.setText(I18n.t("读取失败: ") + t));
            }
        }).start();
    }

    private void applyState(JSONObject st) {
        if (st == null) return;
        state = st;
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
        f.setTimeZone(java.util.TimeZone.getDefault());
        return f.format(new Date(ts * 1000L));
    }

    private void updateSub() {
        if (subTv == null) return;
        String tz = " (" + Tz.deviceLabel() + ")";
        String head = I18n.t("第 ") + period + I18n.t(" 期") + " · ";
        if ("drawn".equals(phase)) {
            subTv.setText(head + I18n.t("已开奖"));
        } else if ("closed".equals(phase)) {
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

    private LinearLayout ballsRow(JSONArray redsA, int blue, int szDp, int txtSp) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        for (int i = 0; redsA != null && i < redsA.length(); i++) {
            row.addView(plainBall(redsA.optInt(i, 0), true, szDp, txtSp));
        }
        if (blue > 0) {
            TextView plus = new TextView(this);
            plus.setText(" + ");
            plus.setTextColor(0xFF8A95A8);
            plus.setTextSize(12);
            row.addView(plus);
            row.addView(plainBall(blue, false, szDp, txtSp));
        }
        return row;
    }

    private TextView plainBall(int n, boolean isRed, int szDp, int txtSp) {
        TextView tv = new TextView(this);
        tv.setText(pad2(n));
        tv.setTextSize(txtSp);
        tv.setGravity(Gravity.CENTER);
        int col = isRed ? 0xFFE5484D : 0xFF3F7BFF;
        tv.setBackground(oval(col, 0));
        tv.setTextColor(0xFFFFFFFF);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(szDp), dp(szDp));
        lp.rightMargin = dp(4);
        tv.setLayoutParams(lp);
        return tv;
    }

    private void renderResult(JSONObject st) {
        resBox.removeAllViews();
        JSONObject cur = st.optJSONObject("result");
        JSONObject last = st.optJSONObject("last");
        if (cur != null) addResultBlock(I18n.t("本期开奖"), cur, true);
        if (last != null) addResultBlock(I18n.t("上期开奖"), last, false);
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
        LinearLayout rowWrap = new LinearLayout(this);
        rowWrap.setOrientation(LinearLayout.HORIZONTAL);
        rowWrap.setGravity(Gravity.CENTER_VERTICAL);
        rowWrap.setPadding(0, dp(4), 0, 0);
        rowWrap.addView(ballsRow(r.optJSONArray("reds"), r.optInt("blue", 0), 28, 11));
        box.addView(rowWrap);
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
            TextView tv = new TextView(this);
            tv.setTextColor(0xFFCFDCF5);
            tv.setTextSize(12);
            tv.setPadding(0, dp(5), 0, 0);
            String m = t.optString("mode", "single");
            StringBuilder sb = new StringBuilder();
            if ("dantuo".equals(m)) sb.append(I18n.t("胆拖"));
            else if ("complex".equals(m)) sb.append(I18n.t("复式"));
            else sb.append(I18n.t("单式"));
            sb.append(" · ");
            if ("dantuo".equals(m)) {
                sb.append(I18n.t("胆 ")).append(intArrStr(t.optJSONArray("dan")))
                        .append(" ").append(I18n.t("拖 ")).append(intArrStr(t.optJSONArray("tuo")));
            } else {
                sb.append(I18n.t("红 ")).append(intArrStr(t.optJSONArray("reds")));
            }
            sb.append(" + ").append(I18n.t("蓝 ")).append(intArrStr(t.optJSONArray("blues")));
            if (t.optInt("multiple", 1) > 1) sb.append(" ×").append(t.optInt("multiple", 1));
            sb.append(" · ").append(t.optInt("count", 0)).append(I18n.t(" 注 · "))
                    .append(t.optInt("cost", 0)).append(I18n.t(" 积分"));
            tv.setText(sb.toString());
            betsBox.addView(tv);
        }
    }

    private static String intArrStr(JSONArray a) {
        if (a == null || a.length() == 0) return "—";
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < a.length(); i++) {
            if (i > 0) sb.append(" ");
            sb.append(pad2(a.optInt(i, 0)));
        }
        return sb.toString();
    }

    private void doBuy() {
        if (busyBuy) return;
        if ("drawn".equals(phase)) { toast(I18n.t("本期已开奖，请等下期")); return; }
        if ("closed".equals(phase)) { toast(I18n.t("本期已停售，等待开奖")); return; }
        int cnt = calcCount();
        if (cnt <= 0) {
            if (mode == MODE_SINGLE) toast(I18n.t("请选择 6 红 + 1 蓝"));
            else if (mode == MODE_COMPLEX) toast(I18n.t("请选择至少 6 红 + 1 蓝"));
            else toast(I18n.t("胆码 1~6 个，拖码足够且胆+拖 ≤20，蓝球至少 1 个"));
            return;
        }
        if (cnt * 2 > 20000) { toast(I18n.t("单票超过 20000 积分上限")); return; }
        try {
            JSONObject p = new JSONObject();
            p.put("mode", mode == MODE_SINGLE ? "single" : (mode == MODE_COMPLEX ? "complex" : "dantuo"));
            p.put("reds", toArr(reds));
            p.put("dan", toArr(dan));
            p.put("tuo", toArr(tuo));
            p.put("blues", toArr(blues));
            p.put("multiple", multiple);
            final String payload = p.toString();
            busyBuy = true;
            new Thread(() -> {
                try {
                    String js = Python.getInstance().getModule("ent").callAttr("lottery_buy", payload).toString();
                    JSONObject res = new JSONObject(js);
                    runOnUiThread(() -> {
                        busyBuy = false;
                        if (res.optBoolean("ok", false)) {
                            toast(I18n.t("购买成功"));
                            clearSelection();
                            applyState(res);
                        } else {
                            String why = res.optString("reason", "");
                            if ("closed".equals(why)) toast(I18n.t("本期已停售，等待开奖"));
                            else if ("drawn".equals(why)) toast(I18n.t("本期已开奖，请等下期"));
                            else if ("points".equals(why)) toast(I18n.t("积分不足"));
                            else if ("max".equals(why)) toast(I18n.t("单票超限（10000 注 / 20000 积分）"));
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

    private static JSONArray toArr(TreeSet<Integer> s) {
        JSONArray a = new JSONArray();
        for (int n : s) a.put(n);
        return a;
    }

    // 每秒刷新倒计时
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
