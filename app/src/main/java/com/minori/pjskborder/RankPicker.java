package com.minori.pjskborder;

import android.app.Activity;
import android.app.AlertDialog;
import android.view.Gravity;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

public class RankPicker {
    public interface Cb { void on(int rank); }

    private static LinearLayout grid(Activity act, List<Integer> ranks,
                                     final AlertDialog[] dlg, final Cb cb) {
        LinearLayout box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        LinearLayout row = null;
        for (int i = 0; i < ranks.size(); i++) {
            if (i % 5 == 0) {
                row = new LinearLayout(act);
                row.setOrientation(LinearLayout.HORIZONTAL);
                box.addView(row);
            }
            final int rk = ranks.get(i);
            TextView tv = new TextView(act);
            tv.setText(String.valueOf(rk));
            tv.setTextColor(0xFFDFE6F2);
            tv.setTextSize(14);
            tv.setGravity(Gravity.CENTER);
            tv.setPadding(0, 22, 0, 22);
            tv.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
            tv.setOnClickListener(v -> { if (dlg[0] != null) dlg[0].dismiss(); cb.on(rk); });
            row.addView(tv);
        }
        return box;
    }

    /** ranks: 可选的档位；customCb 非 null 时底部追加「自定义…」 */
    public static AlertDialog show(Activity act, List<Integer> allRanks, Cb cb, Cb customCb) {
        List<Integer> ranks = new ArrayList<>(allRanks);
        Collections.sort(ranks);
        LinearLayout box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(36, 20, 36, 20);
        ScrollView sv = new ScrollView(act);
        sv.addView(box);
        final AlertDialog[] dlg = new AlertDialog[1];

        int[][] groups = {{1, 10}, {11, 20}, {21, 30}, {31, 40}, {41, 50}, {51, 100}};
        List<Integer> rest = new ArrayList<>();
        for (int r : ranks) if (r > 100) rest.add(r);

        for (int[] g : groups) {
            List<Integer> sub = new ArrayList<>();
            for (int r : ranks) if (r >= g[0] && r <= g[1]) sub.add(r);
            if (sub.isEmpty()) continue;
            final LinearLayout children = grid(act, sub, dlg, cb);
            children.setVisibility(android.view.View.GONE);
            final TextView head = new TextView(act);
            final String base = g[0] + " ~ " + g[1];
            head.setText(base + "   ▸");
            head.setTextColor(0xFF9FC4FF);
            head.setTextSize(15);
            head.setPadding(0, 26, 0, 26);
            final boolean[] open = {false};
            head.setOnClickListener(v -> {
                open[0] = !open[0];
                children.setVisibility(open[0] ? android.view.View.VISIBLE : android.view.View.GONE);
                head.setText(base + (open[0] ? "   ▾" : "   ▸"));
            });
            box.addView(head);
            box.addView(children);
        }
        if (!rest.isEmpty()) box.addView(grid(act, rest, dlg, cb));

        if (customCb != null) {
            TextView custom = new TextView(act);
            custom.setText(I18n.t("自定义…"));
            custom.setTextColor(0xFF8FD18F);
            custom.setTextSize(15);
            custom.setPadding(0, 26, 0, 12);
            custom.setOnClickListener(v -> {
                if (dlg[0] != null) dlg[0].dismiss();
                customCb.on(0);
            });
            box.addView(custom);
        }

        dlg[0] = new AlertDialog.Builder(act).setTitle(I18n.t("选择档位"))
                .setView(sv).setNegativeButton(I18n.t("取消"), null).show();
        return dlg[0];
    }
}
