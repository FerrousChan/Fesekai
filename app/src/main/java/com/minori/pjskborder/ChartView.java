package com.minori.pjskborder;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Shader;
import android.util.AttributeSet;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

public class ChartView extends View {
    /** 一条曲线 */
    public static class Line {
        public float[] xs = new float[0], ys = new float[0];
        public long[] ts = new long[0];
        public int color = 0xFF6F9BFF;
        public String label;

        public Line() { }

        public Line(float[] x, float[] y, long[] t, int c, String l) {
            xs = x == null ? new float[0] : x;
            ys = y == null ? new float[0] : y;
            ts = t == null ? new long[0] : t;
            color = c;
            label = l;
        }
    }

    private final List<Line> lines = new ArrayList<>();
    private int highlight = -1;
    private String emptyText = null;
    public Runnable onEmptyClick = null;

    private float yMin = 0, yMax = 1;
    private float viewL = 0, viewR = 1;
    private float fitL = 0, fitR = 1;
    private boolean timeMode = false;
    private TimeZone tz = null;
    private String tzSuffix = "";
    private float animT = 1f;
    private float touchP = -1;
    private float lastX = 0;
    private long lastTap = 0;
    private boolean singleMode = true;

    private float pl = 18f;                 // 左边距（按 Y 轴刻度文字宽度动态算）
    private static final float PR = 18, PT = 20, PB = 34;

    private final Paint pGrid = new Paint(), pLine = new Paint(), pFill = new Paint(),
            pDot = new Paint(), pText = new Paint(), pTipBg = new Paint(), pAxis = new Paint(),
            pEmpty = new Paint();
    private ScaleGestureDetector sgd;

    public ChartView(Context c) { super(c); init(); }

    public ChartView(Context c, AttributeSet a) { super(c, a); init(); }

    private void init() {
        pGrid.setColor(0xFF263042); pGrid.setStrokeWidth(2f);
        pLine.setStyle(Paint.Style.STROKE);
        pLine.setStrokeCap(Paint.Cap.ROUND);
        pLine.setStrokeJoin(Paint.Join.ROUND);
        pDot.setStyle(Paint.Style.FILL);
        pText.setColor(0xFFDFE6F2); pText.setTextSize(42f); pText.setAntiAlias(true);
        pTipBg.setColor(0xE60E1420);
        pFill.setStyle(Paint.Style.FILL);
        pAxis.setColor(0xFF8A95A8); pAxis.setTextSize(28f); pAxis.setAntiAlias(true);
        pEmpty.setColor(0xFF8A95A8); pEmpty.setTextSize(34f);
        pEmpty.setAntiAlias(true); pEmpty.setTextAlign(Paint.Align.CENTER);
        sgd = new ScaleGestureDetector(getContext(), new ScaleGestureDetector.SimpleOnScaleGestureListener() {
            @Override public boolean onScale(ScaleGestureDetector d) {
                float f = d.getScaleFactor();
                float w = Math.max(1f, getWidth() - pl - PR);
                float fx = Math.min(1f, Math.max(0f, (d.getFocusX() - pl) / w));
                float fspan = Math.max(1e-5f, fitR - fitL);
                float span = viewR - viewL;
                float nspan = Math.min(Math.max(span / f, fspan * 0.01f), fspan);
                float xf = viewL + fx * span;
                viewL = xf - fx * nspan;
                viewR = viewL + nspan;
                clampView();
                invalidate();
                return true;
            }
        });
    }

    public void resetZoom() { viewL = fitL; viewR = fitR; invalidate(); }

    /** 设置该页面区服的时区（X 轴时间标签末尾加 (UTC±n)） */
    public void setRegionTz(String region) {
        tz = Tz.tzFor(region);
        tzSuffix = " (" + Tz.labelFor(region) + ")";
        invalidate();
    }

    public void setEmptyText(String s) { emptyText = s; invalidate(); }

    public void setHighlight(int idx) { highlight = idx; invalidate(); }

    /** 单条（兼容旧用法） */
    public void setData(float[] x, float[] y) { setData(x, y, null); }

    public void setData(float[] x, float[] y, long[] t) {
        lines.clear();
        singleMode = true;
        highlight = -1;
        lines.add(new Line(x, y, t, 0xFF6F9BFF, null));
        recalc(true);
    }

    /** 多条对比：每条的 xs 为 0~1 的进度，ys 为分数 */
    public void setLines(List<Line> ls) { setLines(ls, true); }

    public void setLines(List<Line> ls, boolean animate) {
        lines.clear();
        singleMode = false;
        if (ls != null) lines.addAll(ls);
        recalc(animate);
    }

    /** 只改某条线的颜色（不重算范围、不触发动画） */
    public void setLineColor(int idx, int color) {
        if (idx >= 0 && idx < lines.size()) {
            lines.get(idx).color = color;
            invalidate();
        }
    }

    public void clearLines() {
        lines.clear();
        singleMode = false;
        touchP = -1;
        animT = 1f;
        invalidate();
    }

    private void recalc(boolean animate) {
        touchP = -1;
        boolean any = false;
        float mn = 0, mx = 1, lo = 0, hi = 1;
        float y0 = 0, y1 = 0;
        for (Line l : lines) {
            if (l.xs.length == 0) continue;
            for (int i = 0; i < l.xs.length; i++) {
                float x = l.xs[i], y = l.ys[Math.min(i, l.ys.length - 1)];
                if (!any) { lo = hi = x; y0 = y1 = y; any = true; }
                else {
                    if (x < lo) lo = x;
                    if (x > hi) hi = x;
                    if (y < y0) y0 = y;
                    if (y > y1) y1 = y;
                }
            }
        }
        if (!any) {
            yMin = 0; yMax = 1; fitL = 0; fitR = 1; viewL = 0; viewR = 1;
            invalidate();
            return;
        }
        float pad = (y1 - y0) * 0.08f;
        if (y1 == y0) pad = 1f;
        yMin = y0 - pad; yMax = y1 + pad;
        mn = lo; mx = hi;
        if (mx - mn < 1e-4f) { mn = 0; mx = 1; }
        else { float p = (mx - mn) * 0.03f; mn -= p; mx += p; }
        fitL = Math.max(0f, mn); fitR = Math.min(1f, mx);
        if (fitR - fitL < 1e-4f) { fitL = 0f; fitR = 1f; }
        viewL = fitL; viewR = fitR;
        if (!animate) {
            animT = 1f;
            invalidate();
            return;
        }
        animT = 0f;
        android.animation.ValueAnimator va = android.animation.ValueAnimator.ofFloat(0f, 1f);
        va.setDuration(450);
        va.addUpdateListener(a -> { animT = (float) a.getAnimatedValue(); invalidate(); });
        va.start();
    }

    private void clampView() {
        float fspan = Math.max(1e-5f, fitR - fitL);
        float span = viewR - viewL;
        if (span >= fspan) { viewL = fitL; viewR = fitR; return; }
        if (viewL < fitL) { viewL = fitL; viewR = viewL + span; }
        if (viewR > fitR) { viewR = fitR; viewL = viewR - span; }
    }

    private long tsAt(Line l, int idx) {
        if (l.ts == null || idx < 0 || idx >= l.ts.length) return 0;
        return l.ts[idx];
    }

    private String timeLabel(long t) {
        if (t <= 0) return "";
        long ms = t < 100000000000L ? t * 1000L : t;
        SimpleDateFormat f = new SimpleDateFormat("MM-dd HH:mm", Locale.getDefault());
        if (tz != null) f.setTimeZone(tz);
        return f.format(new Date(ms)) + tzSuffix;
    }

    /** 该曲线上离 p 最近的样本下标（仅视图范围内） */
    private int nearest(Line l, float p) {
        int best = -1;
        float bd = Float.MAX_VALUE;
        for (int i = 0; i < l.xs.length; i++) {
            if (l.xs[i] < viewL || l.xs[i] > viewR) continue;
            float d = Math.abs(l.xs[i] - p);
            if (d < bd) { bd = d; best = i; }
        }
        return best;
    }

    private void drawLine(Canvas cv, Line l, float canvasW, float gh, int alpha) {
        float span = Math.max(1e-6f, viewR - viewL);
        int lim = Math.min(l.xs.length, Math.max(2, (int) Math.ceil(l.xs.length * animT)));
        int i0 = -1, i1 = -1;
        for (int i = 0; i < lim; i++) {
            float x = l.xs[i];
            if (x >= viewL && x <= viewR) { if (i0 < 0) i0 = i; i1 = i; }
        }
        int a, b;
        if (i0 >= 0) {
            a = Math.max(0, i0 - 1);
            b = Math.min(lim - 1, i1 + 1);
        } else {
            int k = -1;
            for (int i = 0; i < lim; i++) if (l.xs[i] > viewR) { k = i; break; }
            if (k <= 0) return;
            a = k - 1; b = k;
        }
        Path path = new Path();
        boolean started = false;
        for (int i = a; i <= b; i++) {
            float px = pl + (l.xs[i] - viewL) / span * (canvasW - pl - PR);
            float py = PT + (1f - (l.ys[i] - yMin) / (yMax - yMin)) * gh;
            if (!started) { path.moveTo(px, py); started = true; } else path.lineTo(px, py);
        }
        if (!started) return;
        pLine.setColor(l.color);
        pLine.setAlpha(alpha);
        pLine.setStrokeWidth(singleMode ? 5f : 4.2f);
        cv.drawPath(path, pLine);
        if (singleMode) {
            Path fill = new Path(path);
            float lastXp = pl + (l.xs[Math.min(b, l.xs.length - 1)] - viewL) / span * (canvasW - pl - PR);
            float firstXp = pl + (l.xs[Math.max(a, 0)] - viewL) / span * (canvasW - pl - PR);
            fill.lineTo(Math.min(lastXp, canvasW - PR), PT + gh);
            fill.lineTo(Math.max(Math.min(firstXp, canvasW - PR), pl), PT + gh);
            fill.close();
            pFill.setShader(new LinearGradient(0, PT, 0, PT + gh, 0x556F9BFF, 0x006F9BFF, Shader.TileMode.CLAMP));
            cv.drawPath(fill, pFill);
        }
    }

    /** 当前可见 X 区间 [viewL, viewR] 内的 y 范围（含边界外相邻点） */
    private float[] visibleYRange() {
        boolean any = false;
        float lo = 0, hi = 0;
        for (Line l : lines) {
            int n = l.xs.length;
            if (n == 0) continue;
            int i0 = -1, i1 = -1;
            for (int i = 0; i < n; i++) {
                float x = l.xs[i];
                if (x >= viewL && x <= viewR) { if (i0 < 0) i0 = i; i1 = i; }
            }
            int a, b;
            if (i0 >= 0) {
                a = Math.max(0, i0 - 1);
                b = Math.min(n - 1, i1 + 1);
            } else {
                // 窗口内没有点：找跨过窗口的那一段（前一个点 → 后一个点）
                int k = -1;
                for (int t = 0; t < n; t++) if (l.xs[t] > viewR) { k = t; break; }
                if (k <= 0) continue;
                a = k - 1; b = k;
            }
            for (int t = a; t <= b; t++) {
                float y = l.ys[Math.min(t, l.ys.length - 1)];
                if (!any) { lo = hi = y; any = true; }
                else { if (y < lo) lo = y; if (y > hi) hi = y; }
            }
        }
        if (!any) return null;
        float range = hi - lo;
        if (range <= 0f) {
            float pad = Math.max(1f, Math.abs(hi) * 0.01f);
            return new float[]{lo - pad, hi + pad};
        }
        float pad = range * 0.06f;
        return new float[]{lo - pad, hi + pad};
    }

    /** Y 轴刻度文字（按步长自适应小数位） */
    private String fmtTick(float v, float step) {
        double a = Math.abs(v);
        double scale = 1, div = 1;
        String suf = "";
        if (a >= 1e8) { div = 1e8; suf = "亿"; }
        else if (a >= 1e4) { div = 1e4; suf = "万"; }
        double st = Math.abs(step) / div;
        int dec;
        if (st >= 100) dec = 0;
        else if (st >= 10) dec = 1;
        else if (st >= 1) dec = 2;
        else if (st >= 0.1) dec = 3;
        else dec = 4;
        String str = String.format(Locale.US, "%." + dec + "f", v / div);
        return str + suf;
    }

    @Override protected void onDraw(Canvas cv) {
        float W = getWidth(), H = getHeight();
        boolean any = false;
        int totalPts = 0;
        for (Line l : lines) { if (l.xs.length > 0) any = true; totalPts += l.xs.length; }
        if (!any || totalPts < 2) {
            float gw0 = W - pl - PR, gh0 = H - PT - PB;
            for (int i = 0; i <= 4; i++) {
                float y = PT + gh0 * i / 4f;
                cv.drawLine(pl, y, W - PR, y, pGrid);
            }
            String msg = emptyText != null ? emptyText : I18n.t("暂无数据");
            cv.drawText(msg, W / 2, H / 2, pEmpty);
            return;
        }
        // Y 轴按可见 X 区间自适应
        float[] yr = visibleYRange();
        if (yr != null) { yMin = yr[0]; yMax = yr[1]; }
        float step = (yMax - yMin) / 4f;
        if (step <= 0f) step = 1f;
        String[] yl = new String[5];
        float maxW = 0f;
        for (int i = 0; i < 5; i++) {
            float v = yMax - i * step;
            yl[i] = fmtTick(v, step);
            float tw = pAxis.measureText(yl[i]);
            if (tw > maxW) maxW = tw;
        }
        pl = Math.max(18f, maxW + 16f);

        float gw = W - pl - PR, gh = H - PT - PB;
        pAxis.setTextAlign(Paint.Align.RIGHT);
        for (int i = 0; i <= 4; i++) {
            float y = PT + gh * i / 4f;
            cv.drawLine(pl, y, W - PR, y, pGrid);
            cv.drawText(yl[i], pl - 8f, y + 10f, pAxis);
        }
        float span = Math.max(1e-6f, viewR - viewL);

        // 非高亮的先画（半透明），高亮的最后画（实心）
        if (singleMode) {
            drawLine(cv, lines.get(0), W, gh, 255);
        } else {
            for (int i = 0; i < lines.size(); i++) {
                if (i == highlight) continue;
                drawLine(cv, lines.get(i), W, gh, highlight >= 0 ? 80 : 255);
            }
            if (highlight >= 0 && highlight < lines.size())
                drawLine(cv, lines.get(highlight), W, gh, 255);
        }

        pAxis.setTextAlign(Paint.Align.LEFT);
        cv.drawText(String.format(Locale.US, "%.1f%%", viewL * 100f), pl, H - 8, pAxis);
        pAxis.setTextAlign(Paint.Align.RIGHT);
        cv.drawText(String.format(Locale.US, "%.1f%%", viewR * 100f), W - PR, H - 8, pAxis);
        if (timeMode) {
            long mid = 0;
            for (Line l : lines) {
                int idx = nearest(l, (viewL + viewR) / 2f);
                if (idx >= 0) { mid = tsAt(l, idx); if (mid > 0) break; }
            }
            if (mid > 0) {
                pAxis.setTextAlign(Paint.Align.CENTER);
                cv.drawText(timeLabel(mid), W / 2, H - 8, pAxis);
            }
        }

        if (touchP >= viewL && touchP <= viewR) {
            StringBuilder tip = new StringBuilder();
            float tx = 0, ty = -1, bestDist = Float.MAX_VALUE;
            long tstamp = 0;
            for (int i = 0; i < lines.size(); i++) {
                Line l = lines.get(i);
                int idx = nearest(l, touchP);
                if (idx < 0) continue;
                float px = pl + (l.xs[idx] - viewL) / span * gw;
                float py = PT + (1f - (l.ys[idx] - yMin) / (yMax - yMin)) * gh;
                pDot.setColor(l.color);
                pDot.setAlpha(highlight < 0 || i == highlight ? 255 : 120);
                cv.drawCircle(px, py, 9f, pDot);
                if (tx == 0) tx = px;
                float d = Math.abs(px - (pl + (touchP - viewL) / span * gw));
                if (d < bestDist) { bestDist = d; tx = px; ty = py; }
                if (tstamp == 0) tstamp = tsAt(l, idx);
                if (tip.length() > 0) tip.append("\n");
                tip.append(l.label == null ? "" : l.label + "  ").append(fmt(l.ys[idx]));
            }
            if (tip.length() > 0) {
                String head = timeMode && tstamp > 0 ? timeLabel(tstamp) : "";
                String text = head.isEmpty() ? tip.toString() : (head + "\n" + tip.toString());
                String[] rows = text.split("\n");
                pText.setTextAlign(Paint.Align.LEFT);
                float tw = 0;
                for (String r : rows) tw = Math.max(tw, pText.measureText(r));
                float rowH = 54f;
                float bh = rows.length * rowH + 20f;
                float bw = tw + 30f;
                float bx = Math.min(Math.max(tx - bw / 2f, 6), W - bw - 6);
                float by = Math.max(ty - bh - 20f, 6);
                if (by + bh > H - PB) by = H - PB - bh;
                cv.drawRoundRect(bx, by, bx + bw, by + bh, 14, 14, pTipBg);
                for (int r = 0; r < rows.length; r++)
                    cv.drawText(rows[r], bx + 15, by + 46 + r * rowH, pText);
            }
        }
    }

    public static String fmt(double v) {
        if (v >= 10000) {
            if ("en".equals(I18n.lang)) {
                if (v >= 1000000) return String.format(Locale.US, "%.2fM", v / 1000000.0);
                return String.format(Locale.US, "%.1fk", v / 1000.0);
            }
            return String.format(Locale.US, "%.2f万", v / 10000.0);
        }
        return String.format(Locale.US, "%.0f", v);
    }

    private void setTouchByX(float touchX) {
        boolean any = false;
        for (Line l : lines) if (l.xs.length > 0) any = true;
        if (!any) return;
        float w = Math.max(1f, getWidth() - pl - PR);
        float p = viewL + (touchX - pl) / w * (viewR - viewL);
        if (p < viewL) p = viewL;
        if (p > viewR) p = viewR;
        if (p != touchP) { touchP = p; invalidate(); }
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        boolean any = false;
        int total = 0;
        for (Line l : lines) { if (l.xs.length > 0) any = true; total += l.xs.length; }
        if (!any || total < 2) {
            if (e.getActionMasked() == MotionEvent.ACTION_DOWN && onEmptyClick != null) onEmptyClick.run();
            return true;
        }
        sgd.onTouchEvent(e);
        int a = e.getActionMasked();
        if (a == MotionEvent.ACTION_DOWN) {
            long now = System.currentTimeMillis();
            if (now - lastTap < 260 && e.getPointerCount() == 1) {
                timeMode = !timeMode;
                lastTap = 0; invalidate();
                return true;
            }
            lastTap = now;
            lastX = e.getX();
            setTouchByX(e.getX());
            return true;
        }
        if (a == MotionEvent.ACTION_POINTER_DOWN) {
            lastX = (e.getX(0) + e.getX(1)) / 2f;
            return true;
        }
        if (a == MotionEvent.ACTION_MOVE) {
            if (e.getPointerCount() >= 2) {
                float mx = (e.getX(0) + e.getX(1)) / 2f;
                if (!sgd.isInProgress()) {
                    float w = Math.max(1f, getWidth() - pl - PR);
                    float shift = -(mx - lastX) / w * (viewR - viewL);
                    viewL += shift; viewR += shift;
                    clampView(); invalidate();
                }
                lastX = mx;
            } else if (!sgd.isInProgress()) {
                setTouchByX(e.getX());
            }
        }
        return true;
    }
}
