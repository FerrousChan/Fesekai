package com.minori.pjskborder;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import org.json.JSONObject;

public class ProfileActivity extends Activity {
    private String myLang;
    private TextView title, points, sub, pfDev, pfBond, pfTier;
    private LinearLayout list;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_profile);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        title = findViewById(R.id.pf_title);
        points = findViewById(R.id.pf_points);
        sub = findViewById(R.id.pf_sub);
        pfDev = findViewById(R.id.pf_dev);
        pfBond = findViewById(R.id.pf_bond);
        pfTier = findViewById(R.id.pf_tier);
        list = findViewById(R.id.pf_list);
        load();
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private void load() {
        list.removeAllViews();
        try {
            String js = Python.getInstance().getModule("ent").callAttr("profile").toString();
            JSONObject j = new JSONObject(js);
            points.setText(I18n.t("积分 ") + j.optInt("points"));
            sub.setText(I18n.t("娱乐积分"));
            pfDev.setText(String.valueOf(j.optInt("ep")));
            pfBond.setText(String.valueOf(j.optDouble("bond", 0.0)));
            pfTier.setText(j.optString("tier") + " " + j.optInt("sub"));
            LinearLayout box = new LinearLayout(this);
            box.setOrientation(LinearLayout.VERTICAL);
            box.setPadding(dp(16), dp(8), dp(16), dp(8));
            GradientDrawable g = new GradientDrawable();
            g.setCornerRadius(dp(14));
            g.setColor(0xFF141D2E);
            box.setBackground(g);
            row(box, I18n.t("连续签到 "), j.optInt("consecutive") + I18n.t(" 天"));
            row(box, I18n.t("本月签到 "), j.optInt("month_signs") + I18n.t(" 天"));
            row(box, I18n.t("24点答对 "), j.optInt("h24_total") + I18n.t(" 次"));
            row(box, I18n.t("扭蛋次数 "), j.optInt("gacha_total") + I18n.t(" 次"));
            row(box, I18n.t("刮刮乐次数 "), j.optInt("scratch_total") + I18n.t(" 次"));
            row(box, I18n.t("应援物品 "), j.optInt("support_total") + I18n.t(" 个"));
            row(box, I18n.t("已兑换码 "), j.optInt("redeem_used") + I18n.t(" 个"));
            addMineRow(box, j);
            list.addView(box);
            LinearLayout btns = new LinearLayout(this);
            btns.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(-1, -2);
            blp.topMargin = dp(14);
            btns.setLayoutParams(blp);
            TextView be = btnView(I18n.t("导出引继码"), 0xFF3F7BFF);
            be.setOnClickListener(v -> exportCode());
            TextView bi = btnView(I18n.t("导入引继码"), 0xFF1D3557);
            bi.setOnClickListener(v -> importCode());
            LinearLayout.LayoutParams l1 = new LinearLayout.LayoutParams(0, -2, 1);
            l1.rightMargin = dp(6);
            btns.addView(be, l1);
            LinearLayout.LayoutParams l2 = new LinearLayout.LayoutParams(0, -2, 1);
            l2.leftMargin = dp(6);
            btns.addView(bi, l2);
            list.addView(btns);
        } catch (Throwable t) {
            sub.setText(I18n.t("读取失败: ") + t);
        }
    }

    private TextView btnView(String text, int fill) {
        TextView t = new TextView(this);
        t.setText(text);
        t.setTextColor(0xFFFFFFFF);
        t.setTextSize(14);
        t.setGravity(android.view.Gravity.CENTER);
        t.setPadding(0, dp(12), 0, dp(12));
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(10));
        g.setColor(fill);
        t.setBackground(g);
        Fx.press(t);
        return t;
    }

    private void exportCode() {
        final EditText et = new EditText(this);
        et.setHint(I18n.t("4~8 位字母/数字"));
        et.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
                | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        new AlertDialog.Builder(this)
                .setTitle(I18n.t("设置引继码密码"))
                .setMessage(I18n.t("密码 4~8 位字母/数字；导入时必须输入，请自行记好（丢失无法导入）"))
                .setView(et)
                .setPositiveButton(I18n.t("下一步"), (d, w) -> {
                    String pwd = et.getText().toString().trim();
                    if (!(pwd.length() >= 4 && pwd.length() <= 8 && isAlnum(pwd))) {
                        Toast.makeText(this, I18n.t("密码需为 4~8 位字母/数字"), Toast.LENGTH_LONG).show();
                        return;
                    }
                    confirmReset(pwd);
                })
                .setNegativeButton(I18n.t("取消"), null).show();
    }

    private boolean isAlnum(String s) {
        if (s == null || s.isEmpty()) return false;
        for (char c : s.toCharArray())
            if (!Character.isLetterOrDigit(c)) return false;
        return true;
    }

    private void confirmReset(final String pwd) {
        new AlertDialog.Builder(this)
                .setTitle(I18n.t("导出引继码"))
                .setMessage(I18n.t("导出后会立即重置当前账号的娱乐数据（积分/签到/记录…），请务必先保存好引继码。继续？"))
                .setPositiveButton(I18n.t("继续"), (d, w) -> doExport(pwd))
                .setNegativeButton(I18n.t("取消"), null).show();
    }

    private void doExport(String pwd) {
        try {
            String js = Python.getInstance().getModule("ent").callAttr("build_transfer", pwd).toString();
            JSONObject r = new JSONObject(js);
            if (!r.optBoolean("ok")) {
                Toast.makeText(this, I18n.t("读取失败: ") + r.optString("reason"), Toast.LENGTH_LONG).show();
                return;
            }
            final String id = r.optString("id"), chk = r.optString("chk");
            Python.getInstance().getModule("ent").callAttr("reset_account");
            load();
            final String all = "引继码 ID：" + id + "\n校验码：" + chk + "\n密码：" + pwd;
            TextView tv = new TextView(this);
            tv.setText(all);
            tv.setTextSize(13);
            tv.setTextColor(0xFFEEF3FF);
            tv.setTextIsSelectable(true);
            tv.setPadding(dp(12), dp(10), dp(12), dp(10));
            GradientDrawable g = new GradientDrawable();
            g.setCornerRadius(dp(10));
            g.setColor(0xFF141D2E);
            tv.setBackground(g);
            android.widget.ScrollView sc = new android.widget.ScrollView(this);
            sc.addView(tv);
            LinearLayout wrap = new LinearLayout(this);
            wrap.setOrientation(LinearLayout.VERTICAL);
            wrap.setPadding(dp(16), dp(6), dp(16), dp(2));
            wrap.addView(sc, new LinearLayout.LayoutParams(-1, dp(130)));
            new AlertDialog.Builder(this).setTitle(I18n.t("引继码（导出）"))
                    .setMessage(I18n.t("请妥善保存这三项（ID / 校验码 / 密码）；导入时三格都要填。当前账号数据已重置。"))
                    .setView(wrap)
                    .setPositiveButton(I18n.t("复制"), (d, w) -> {
                        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                        cm.setPrimaryClip(ClipData.newPlainText("fesekai_code", all));
                        Toast.makeText(this, I18n.t("已复制到剪贴板"), Toast.LENGTH_SHORT).show();
                    })
                    .setNegativeButton(I18n.t("关闭"), null).show();
        } catch (Throwable t) {
            Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_LONG).show();
        }
    }

    private void importCode() {
        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        wrap.setPadding(dp(18), dp(8), dp(18), dp(2));
        TextView src = new TextView(this);
        src.setText(I18n.t("来源：在含有 亚铁酱(1271880)的Minori Bot 的群里发送 /getcode → 引用提示消息回复 4~8 位密码 → bot 回复你「ID + 校验码」；也可来自 App 导出。"));
        src.setTextSize(11);
        src.setTextColor(0xFF8A95A8);
        wrap.addView(src);
        final EditText eId = icField(wrap, I18n.t("引继码 ID"));
        final EditText eChk = icField(wrap, I18n.t("校验码（5 位）"));
        final EditText ePwd = icField(wrap, I18n.t("密码（4~8 位）"));
        new AlertDialog.Builder(this).setTitle(I18n.t("引继码（导入）")).setView(wrap)
                .setPositiveButton(I18n.t("导入"), (d, w) -> {
                    try {
                        String js = Python.getInstance().getModule("ent")
                                .callAttr("import_transfer", eId.getText().toString(),
                                        eChk.getText().toString(), ePwd.getText().toString()).toString();
                        JSONObject r = new JSONObject(js);
                        if (r.optBoolean("ok")) {
                            Toast.makeText(this, I18n.t("导入成功"), Toast.LENGTH_SHORT).show();
                            load();
                        } else if ("wrong".equals(r.optString("reason"))) {
                            Toast.makeText(this, I18n.t("引继码或密码错误"), Toast.LENGTH_LONG).show();
                        } else {
                            Toast.makeText(this, I18n.t("引继码无效"), Toast.LENGTH_SHORT).show();
                        }
                    } catch (Throwable t) {
                        Toast.makeText(this, I18n.t("读取失败: ") + t, Toast.LENGTH_SHORT).show();
                    }
                })
                .setNegativeButton(I18n.t("取消"), null).show();
    }

    private EditText icField(LinearLayout parent, String hint) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setSingleLine(true);
        e.setTextSize(14);
        e.setTextColor(0xFFEEF3FF);
        e.setHintTextColor(0xFF6C788C);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(8);
        e.setLayoutParams(lp);
        parent.addView(e);
        return e;
    }

    private void addMineRow(LinearLayout parent, JSONObject j) {
        LinearLayout r = new LinearLayout(this);
        r.setOrientation(LinearLayout.HORIZONTAL);
        r.setPadding(0, dp(8), 0, dp(8));
        TextView tk = new TextView(this);
        tk.setText(I18n.t("扫雷 ▸"));
        tk.setTextColor(0xFF8A95A8);
        tk.setTextSize(13);
        tk.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        r.addView(tk);
        r.setOnClickListener(v -> showMineDialog(j));
        parent.addView(r);
    }

    private void showMineDialog(JSONObject j) {
        JSONObject win = j.optJSONObject("mine_win");
        JSONObject best = j.optJSONObject("mine_best");
        String[] keys = {"beg", "mid", "adv"};
        String[] names = {I18n.t("初级"), I18n.t("中级"), I18n.t("高级")};
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < 3; i++) {
            int w = win != null ? win.optInt(keys[i], 0) : 0;
            double b = best != null ? best.optDouble(keys[i], 0) : 0;
            if (i > 0) sb.append("\n");
            sb.append(names[i]).append("    ").append(I18n.t("胜场 ")).append(w > 0 ? String.valueOf(w) : "—")
                    .append("    ").append(I18n.t("最佳时间 ")).append(b > 0 ? String.format(java.util.Locale.US, "%.2f", b) + "s" : "—");
        }
        new AlertDialog.Builder(this).setTitle(I18n.t("扫雷")).setMessage(sb.toString())
                .setPositiveButton(I18n.t("关闭"), null).show();
    }

    private void row(LinearLayout parent, String k, String v) {
        LinearLayout r = new LinearLayout(this);
        r.setOrientation(LinearLayout.HORIZONTAL);
        r.setPadding(0, dp(8), 0, dp(8));
        TextView tk = new TextView(this);
        tk.setText(k);
        tk.setTextColor(0xFF8A95A8);
        tk.setTextSize(13);
        tk.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        r.addView(tk);
        TextView tv = new TextView(this);
        tv.setText(v);
        tv.setTextColor(0xFFDFE6F2);
        tv.setTextSize(13);
        r.addView(tv);
        parent.addView(r);
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
