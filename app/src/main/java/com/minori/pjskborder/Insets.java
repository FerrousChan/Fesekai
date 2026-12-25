package com.minori.pjskborder;

import android.app.Activity;
import android.os.Build;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;

public class Insets {
    /** targetSdk 35+ 强制 edge-to-edge → 给内容根视图（首个子 View）加系统栏 padding（保留原 padding） */
    public static void apply(Activity a) {
        try {
            View content = a.findViewById(android.R.id.content);
            if (content == null || !(content instanceof ViewGroup)) return;
            ViewGroup g = (ViewGroup) content;
            if (g.getChildCount() == 0) return;
            final View child = g.getChildAt(0);
            final int bl = child.getPaddingLeft(), bt = child.getPaddingTop();
            final int br = child.getPaddingRight(), bb = child.getPaddingBottom();
            child.setOnApplyWindowInsetsListener((v, ins) -> {
                int l, t, r, b;
                if (Build.VERSION.SDK_INT >= 30) {
                    android.graphics.Insets i = ins.getInsets(
                            WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                    l = i.left; t = i.top; r = i.right; b = i.bottom;
                } else {
                    l = ins.getSystemWindowInsetLeft();
                    t = ins.getSystemWindowInsetTop();
                    r = ins.getSystemWindowInsetRight();
                    b = ins.getSystemWindowInsetBottom();
                }
                v.setPadding(bl + l, bt + t, br + r, bb + b);
                return ins;
            });
            child.requestApplyInsets();
        } catch (Throwable ignored) { }
    }
}
