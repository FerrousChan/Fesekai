package com.minori.pjskborder;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;

import java.util.Random;

/** 背景漂浮气泡（低透明度白圈，慢速上升；覆盖层，不拦截触摸） */
public class BubbleView extends View {
    private static class B { float x, y, r, v, a; }
    private final B[] bs = new B[16];
    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
    private boolean inited = false;
    private long last;

    public BubbleView(Context c) {
        super(c);
        setClickable(false);
        setFocusable(false);
        p.setStyle(Paint.Style.FILL);
    }

    /** 尺寸档：极小 / 小 / 中 / 大 / 超大（原为 5~27 连续，现多两档） */
    private static final float[][] SIZE_BANDS = {
            {2.5f, 5f}, {5f, 12f}, {12f, 20f}, {20f, 27f}, {27f, 40f}
    };

    private void init(int w, int h) {
        Random rnd = new Random();
        for (int i = 0; i < bs.length; i++) {
            B b = new B();
            float[] band = SIZE_BANDS[i % SIZE_BANDS.length];
            b.r = band[0] + rnd.nextFloat() * (band[1] - band[0]);
            b.x = rnd.nextFloat() * w;
            b.y = rnd.nextFloat() * h;
            b.v = 0.12f + rnd.nextFloat() * 0.35f;   // px / frame(16ms)
            b.a = 0.04f + rnd.nextFloat() * 0.07f;
            if (b.r > 27f) b.a *= 0.75f;
            bs[i] = b;
        }
        inited = true;
        last = System.currentTimeMillis();
    }

    @Override protected void onDraw(Canvas cv) {
        int w = getWidth(), h = getHeight();
        if (w <= 0 || h <= 0) return;
        if (!inited) init(w, h);
        long now = System.currentTimeMillis();
        float dt = Math.min(60f, now - last) / 16f;
        last = now;
        for (B b : bs) {
            b.y -= b.v * dt;
            b.x += (float) Math.sin(now / 2600.0 + b.r) * 0.10f * dt;
            if (b.y + b.r < 0) { b.y = h + b.r; b.x = (float) Math.random() * w; }
            p.setColor(0xFFFFFFFF);
            p.setAlpha((int) (b.a * 255));
            cv.drawCircle(b.x, b.y, b.r, p);
        }
        postInvalidateDelayed(50);
    }
}
