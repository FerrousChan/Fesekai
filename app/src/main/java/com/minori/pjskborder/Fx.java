package com.minori.pjskborder;

import android.view.MotionEvent;
import android.view.View;

public class Fx {
    /** 按压缩放反馈（不改点击行为） */
    public static void press(View v) {
        if (v == null) return;
        v.setOnTouchListener((vw, e) -> {
            int a = e.getActionMasked();
            if (a == MotionEvent.ACTION_DOWN) vw.animate().scaleX(0.97f).scaleY(0.97f).setDuration(70).start();
            else if (a == MotionEvent.ACTION_UP || a == MotionEvent.ACTION_CANCEL)
                vw.animate().scaleX(1f).scaleY(1f).setDuration(90).start();
            return false;
        });
    }
}
