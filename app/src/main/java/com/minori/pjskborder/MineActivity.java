package com.minori.pjskborder;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.pm.ActivityInfo;
import android.content.res.Configuration;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.DisplayMetrics;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import org.json.JSONObject;

import java.util.Locale;

public class MineActivity extends Activity implements MineView.Listener {
    private String myLang;
    private MineView board;
    private TextView info, btnFlag, btnReveal, btnChord;
    private final TextView[] diffBtns = new TextView[3];
    private final int[][] DIM = {{9, 9, 10}, {12, 12, 22}, {16, 20, 60}};
    private final String[] KEYS = {"beg", "mid", "adv"};
    private int diff = 0;
    private float baseCell = 90f, zoom = 1f;
    private long startAt = 0, endAt = 0;
    private boolean timing = false;
    private final Handler h = new Handler(Looper.getMainLooper());
    private AlertDialog resultDlg;
    private JSONObject mineWin = new JSONObject(), mineBest = new JSONObject();

    private final Runnable ticker = new Runnable() {
        @Override public void run() {
            if (timing) {
                updateInfo();
                h.postDelayed(this, 100);
            }
        }
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_mine);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);

        board = findViewById(R.id.mn_board);
        info = findViewById(R.id.mn_info);
        btnFlag = findViewById(R.id.mn_flag);
        btnReveal = findViewById(R.id.mn_reveal);
        btnChord = findViewById(R.id.mn_chord);
        diffBtns[0] = findViewById(R.id.mn_diff_beg);
        diffBtns[1] = findViewById(R.id.mn_diff_mid);
        diffBtns[2] = findViewById(R.id.mn_diff_adv);

        for (int i = 0; i < 3; i++) {
            final int k = i;
            diffBtns[i].setOnClickListener(v -> {
                if (k == diff) { confirmReset(); return; }
                confirmSwitch(k);
            });
        }
        btnFlag.setOnClickListener(v -> board.doFlag());
        btnReveal.setOnClickListener(v -> board.doReveal());
        btnChord.setOnClickListener(v -> board.doChord());
        findViewById(R.id.mn_reset).setOnClickListener(v -> confirmReset());
        findViewById(R.id.mn_zoom_in).setOnClickListener(v -> setZoom(zoom + 0.15f));
        findViewById(R.id.mn_zoom_out).setOnClickListener(v -> setZoom(zoom - 0.15f));
        findViewById(R.id.mn_fs).setOnClickListener(v -> toggleLandscape());

        board.setListener(this);
        loadStatus();
        newGame();
    }

    private int dp(float v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private GradientDrawable bg(int fill, int stroke, int rDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        if (stroke != 0) g.setStroke(dp(1), stroke);
        g.setCornerRadius(dp(rDp));
        return g;
    }

    private void loadStatus() {
        new Thread(() -> {
            try {
                String js = Python.getInstance().getModule("ent").callAttr("mine_status").toString();
                JSONObject j = new JSONObject(js);
                final JSONObject w = j.optJSONObject("win");
                final JSONObject bs = j.optJSONObject("best");
                runOnUiThread(() -> {
                    mineWin = w != null ? w : new JSONObject();
                    mineBest = bs != null ? bs : new JSONObject();
                    updateInfo();
                });
            } catch (Throwable ignored) { }
        }).start();
    }

    private void confirmSwitch(final int k) {
        if (board.isOver() || !board.isStarted()) { diff = k; newGame(); return; }
        new AlertDialog.Builder(this)
                .setTitle(I18n.t("切换难度"))
                .setMessage(I18n.t("确定要切换难度吗？当前进度会丢失。"))
                .setPositiveButton(I18n.t("确定"), (d, w) -> { diff = k; newGame(); })
                .setNegativeButton(I18n.t("取消"), null)
                .show();
    }

    private void confirmReset() {
        if (!board.isStarted() || board.isOver()) { newGame(); return; }
        new AlertDialog.Builder(this)
                .setTitle(I18n.t("重新开始"))
                .setMessage(I18n.t("确定要重新开始本局吗？当前进度会丢失。"))
                .setPositiveButton(I18n.t("确定"), (d, w) -> newGame())
                .setNegativeButton(I18n.t("取消"), null)
                .show();
    }

    private void setZoom(float z) {
        zoom = Math.max(0.7f, Math.min(2.0f, z));
        applyCell();
    }

    private void applyCell() {
        int cols = DIM[diff][1];
        DisplayMetrics dm = getResources().getDisplayMetrics();
        int avail = dm.widthPixels - dp(34);
        baseCell = Math.max(dp(24), Math.min(dp(42), (int) ((float) avail / cols)));
        board.setCellSize(baseCell * zoom);
    }

    private void newGame() {
        if (resultDlg != null) { try { resultDlg.dismiss(); } catch (Throwable ig) {} resultDlg = null; }
        stopTimer();
        startAt = 0; endAt = 0;
        applyCell();
        board.newGame(DIM[diff][0], DIM[diff][1], DIM[diff][2]);
        for (int i = 0; i < 3; i++) {
            boolean sel = (i == diff);
            diffBtns[i].setBackground(bg(sel ? 0xFF2E4E8F : 0xFF16202F, sel ? 0xFF6F9BFF : 0xFF26364F, 12));
            diffBtns[i].setTextColor(sel ? 0xFFEEF3FF : 0xFF9FB0C8);
        }
        updateActions();
        updateInfo();
    }

    private void startTimer() {
        startAt = System.currentTimeMillis();
        endAt = 0;
        timing = true;
        h.removeCallbacks(ticker);
        h.post(ticker);
    }

    private void stopTimer() {
        if (timing) {
            timing = false;
            endAt = System.currentTimeMillis();
        }
        h.removeCallbacks(ticker);
    }

    private double elapsedSec() {
        long ms = (timing ? System.currentTimeMillis() : (endAt > 0 ? endAt : System.currentTimeMillis())) - startAt;
        if (startAt == 0) ms = 0;
        return Math.max(0, ms) / 1000.0;
    }

    private void updateInfo() {
        double sec = elapsedSec();
        String t = String.format(Locale.US, "%.2f", sec) + "s";
        int left = board.getMines() - board.getFlagCount();
        String s = I18n.t("剩余雷 ") + left + "  ·  " + I18n.t("用时 ") + t;
        double best = mineBest.optDouble(KEYS[diff], 0);
        if (best > 0) s += "  ·  " + I18n.t("最佳 ") + String.format(Locale.US, "%.2f", best) + "s";
        info.setText(s);
    }

    private void updateActions() {
        boolean hid = !board.isOver() && board.selHidden();
        boolean num = !board.isOver() && board.selNumber();
        btnFlag.setVisibility(hid ? android.view.View.VISIBLE : android.view.View.GONE);
        btnReveal.setVisibility(hid ? android.view.View.VISIBLE : android.view.View.GONE);
        btnChord.setVisibility(num ? android.view.View.VISIBLE : android.view.View.GONE);
        if (btnFlag.getVisibility() == android.view.View.VISIBLE) {
            btnFlag.setBackground(bg(0xFF5B4A1F, 0xFFD9A93A, 12));
            btnReveal.setBackground(bg(0xFF1D3557, 0xFF4F7BD1, 12));
            Fx.press(btnFlag);
            Fx.press(btnReveal);
        }
        if (btnChord.getVisibility() == android.view.View.VISIBLE) {
            btnChord.setBackground(bg(0xFF1E4B3A, 0xFF4FA987, 12));
            Fx.press(btnChord);
        }
    }

    // ===== MineView.Listener =====
    @Override public void onChanged() { updateActions(); }

    @Override public void onFirstReveal() { startTimer(); }

    @Override public void onWin() {
        stopTimer();
        finishGame(true, elapsedSec());
    }

    @Override public void onLose() {
        stopTimer();
        finishGame(false, elapsedSec());
    }

    @Override public void onBadChord() {
        Toast.makeText(this, I18n.t("数字与标记数不符"), Toast.LENGTH_SHORT).show();
    }

    private void finishGame(final boolean win, final double sec) {
        updateActions();
        updateInfo();
        final String key = KEYS[diff];
        new Thread(() -> {
            int reward = 0, ep = 0;
            try {
                String js = Python.getInstance().getModule("ent")
                        .callAttr("mine_finish", key, win, sec).toString();
                JSONObject r = new JSONObject(js);
                reward = r.optInt("reward", 0);
                ep = r.optInt("ep_gain", 0);
                final JSONObject w = r.optJSONObject("win");
                final JSONObject bs = r.optJSONObject("best");
                if (w != null) mineWin = w;
                if (bs != null) mineBest = bs;
            } catch (Throwable ignored) { }
            final int fr = reward, fe = ep;
            runOnUiThread(() -> {
                updateInfo();
                showResult(win, sec, fr, fe);
            });
        }).start();
    }

    private void showResult(boolean win, double sec, int reward, int ep) {
        String t = String.format(Locale.US, "%.2f", sec) + "s";
        String msg = I18n.t("用时 ") + t;
        if (win) {
            msg += "\n" + I18n.t("积分 +") + reward + "    Dev +" + ep;
        }
        if (resultDlg != null) { try { resultDlg.dismiss(); } catch (Throwable ig) {} }
        resultDlg = new AlertDialog.Builder(this)
                .setTitle(I18n.t(win ? "排雷成功！" : "踩雷了"))
                .setMessage(msg)
                .setPositiveButton(I18n.t("再来一局"), (d, w) -> newGame())
                .setNegativeButton(I18n.t("返回"), (d, w) -> finish())
                .setCancelable(false)
                .show();
    }

    private void toggleLandscape() {
        boolean land = getResources().getConfiguration().orientation == Configuration.ORIENTATION_LANDSCAPE;
        setRequestedOrientation(land ? ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
                : ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
    }

    @Override protected void onDestroy() {
        stopTimer();
        super.onDestroy();
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
