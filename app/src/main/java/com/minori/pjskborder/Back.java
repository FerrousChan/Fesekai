package com.minori.pjskborder;

import android.app.Activity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;

public class Back {
    /** 给页面左上角加「‹ 返回」按钮（小窗/无系统返回键时也能返回） */
    public static void attach(Activity a) {
        try {
            ViewGroup content = a.findViewById(android.R.id.content);
            if (content == null || content.getChildCount() == 0) return;
            View root = content.getChildAt(0);
            ViewGroup target = null;
            if (root instanceof LinearLayout) {
                target = (ViewGroup) root;
            } else if (root instanceof ViewGroup) {
                ViewGroup g = (ViewGroup) root;
                for (int i = 0; i < g.getChildCount(); i++) {
                    View ch = g.getChildAt(i);
                    if (ch instanceof LinearLayout) { target = (ViewGroup) ch; break; }
                }
            }
            if (target != null) addTo(a, target);
        } catch (Throwable ignored) { }
    }

    public static TextView addTo(final Activity a, ViewGroup container) {
        TextView tv = new TextView(a);
        tv.setText("‹ " + I18n.t("返回"));
        tv.setTextColor(0xFF9FB0C8);
        tv.setTextSize(14);
        int p = Math.round(6 * a.getResources().getDisplayMetrics().density);
        tv.setPadding(p, p, p, p);
        tv.setOnClickListener(v -> { a.finish(); a.overridePendingTransition(R.anim.back_in, R.anim.back_out); });
        Fx.press(tv);
        container.addView(tv, 0);
        return tv;
    }
}
