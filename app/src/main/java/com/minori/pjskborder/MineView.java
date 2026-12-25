package com.minori.pjskborder;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.view.MotionEvent;
import android.view.View;

import java.util.ArrayDeque;

public class MineView extends View {
    public interface Listener {
        void onChanged();
        void onFirstReveal();
        void onWin();
        void onLose();
        void onBadChord();
    }

    private int rows = 9, cols = 9, mines = 10;
    private boolean[][] mine = new boolean[9][9];
    private boolean[][] rev = new boolean[9][9];
    private boolean[][] flag = new boolean[9][9];
    private int selR = -1, selC = -1;
    private boolean started = false, over = false, won = false;
    private int flagCount = 0;
    private float cell = 90f;
    private Listener listener;
    private float downX, downY;

    private final Paint pFill = new Paint(), pNum = new Paint(), pGrid = new Paint(),
            pSel = new Paint(), pFlag = new Paint(), pMine = new Paint(), pOpen = new Paint();

    private static final int[] NUM_COLORS = {
            0xFF4FC3F7, 0xFF81C784, 0xFFFF8A80, 0xFFB39DDB,
            0xFFFFB74D, 0xFF4DD0E1, 0xFFE0E0E0, 0xFFF48FB1};

    public MineView(Context c) {
        super(c);
        initPaints();
    }

    public MineView(Context c, android.util.AttributeSet attrs) {
        super(c, attrs);
        initPaints();
    }

    private void initPaints() {
        pNum.setAntiAlias(true);
        pNum.setTextAlign(Paint.Align.CENTER);
        pNum.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        pGrid.setStyle(Paint.Style.STROKE);
        pGrid.setStrokeWidth(2f);
        pGrid.setColor(0xFF263042);
        pSel.setStyle(Paint.Style.STROKE);
        pSel.setStrokeWidth(5f);
        pSel.setColor(0xFF9FC4FF);
        pFlag.setColor(0xFFFFD54F);
        pFlag.setAntiAlias(true);
        pFlag.setTextAlign(Paint.Align.CENTER);
        pMine.setColor(0xFFFF6B6B);
        pMine.setAntiAlias(true);
        pMine.setTextAlign(Paint.Align.CENTER);
        pOpen.setColor(0xFF16202F);
    }

    public void setListener(Listener l) { listener = l; }

    public void setCellSize(float px) {
        cell = px;
        requestLayout();
        invalidate();
    }

    public float getCellSize() { return cell; }

    public void newGame(int r, int c, int m) {
        rows = r; cols = c; mines = m;
        mine = new boolean[r][c];
        rev = new boolean[r][c];
        flag = new boolean[r][c];
        selR = selC = -1;
        started = false; over = false; won = false;
        flagCount = 0;
        requestLayout();
        invalidate();
        if (listener != null) listener.onChanged();
    }

    public int getMines() { return mines; }
    public int getFlagCount() { return flagCount; }
    public boolean isOver() { return over; }
    public boolean isStarted() { return started; }
    public int getSelR() { return selR; }
    public int getSelC() { return selC; }

    /** 选中的是未翻开的格子 */
    public boolean selHidden() {
        return selR >= 0 && selR < rows && selC >= 0 && selC < cols && !rev[selR][selC];
    }

    /** 选中的是已翻开的数字格（数字 > 0） */
    public boolean selNumber() {
        return selR >= 0 && selR < rows && selC >= 0 && selC < cols
                && rev[selR][selC] && around(selR, selC) > 0;
    }

    private void clearSel() { selR = selC = -1; }

    private void changed() {
        invalidate();
        if (listener != null) listener.onChanged();
    }

    private void placeMines(int safeR, int safeC) {
        java.util.Random rnd = new java.util.Random();
        int placed = 0;
        while (placed < mines) {
            int r = rnd.nextInt(rows), c = rnd.nextInt(cols);
            if (mine[r][c]) continue;
            if (r == safeR && c == safeC) continue;
            mine[r][c] = true;
            placed++;
        }
    }

    private int around(int r, int c) {
        int n = 0;
        for (int dr = -1; dr <= 1; dr++)
            for (int dc = -1; dc <= 1; dc++) {
                if (dr == 0 && dc == 0) continue;
                int rr = r + dr, cc = c + dc;
                if (rr < 0 || rr >= rows || cc < 0 || cc >= cols) continue;
                if (mine[rr][cc]) n++;
            }
        return n;
    }

    private void floodReveal(int r, int c) {
        ArrayDeque<int[]> q = new ArrayDeque<>();
        q.add(new int[]{r, c});
        while (!q.isEmpty()) {
            int[] p = q.poll();
            int rr = p[0], cc = p[1];
            if (rr < 0 || rr >= rows || cc < 0 || cc >= cols) continue;
            if (rev[rr][cc] || flag[rr][cc] || mine[rr][cc]) continue;
            rev[rr][cc] = true;
            if (around(rr, cc) == 0) {
                for (int dr = -1; dr <= 1; dr++)
                    for (int dc = -1; dc <= 1; dc++) {
                        if (dr == 0 && dc == 0) continue;
                        int nr = rr + dr, nc = cc + dc;
                        if (nr < 0 || nr >= rows || nc < 0 || nc >= cols) continue;
                        if (!rev[nr][nc]) q.add(new int[]{nr, nc});
                    }
            }
        }
    }

    private boolean checkWin() {
        int opened = 0;
        for (int r = 0; r < rows; r++)
            for (int c = 0; c < cols; c++)
                if (rev[r][c]) opened++;
        if (opened >= rows * cols - mines) {
            over = true; won = true;
            invalidate();
            if (listener != null) listener.onWin();
            return true;
        }
        return false;
    }

    /** [标记] */
    public void doFlag() {
        if (over || !selHidden()) return;
        int r = selR, c = selC;
        flag[r][c] = !flag[r][c];
        flagCount += flag[r][c] ? 1 : -1;
        clearSel();
        changed();
    }

    /** [清理]：翻开选中格 */
    public void doReveal() {
        if (over || !selHidden()) return;
        int r = selR, c = selC;
        clearSel();
        if (flag[r][c]) { changed(); return; }   // 有旗不直接翻
        if (!started) {
            placeMines(r, c);                     // 首点保护
            started = true;
            if (listener != null) listener.onFirstReveal();
        }
        if (mine[r][c]) {
            rev[r][c] = true;
            over = true;
            invalidate();
            if (listener != null) listener.onLose();
            return;
        }
        floodReveal(r, c);
        if (!checkWin()) changed();
    }

    /** [清开周围]：数字 == 周围旗数才有效 */
    public void doChord() {
        if (over || !selNumber()) return;
        int r = selR, c = selC;
        clearSel();
        int n = around(r, c);
        int f = 0;
        for (int dr = -1; dr <= 1; dr++)
            for (int dc = -1; dc <= 1; dc++) {
                if (dr == 0 && dc == 0) continue;
                int rr = r + dr, cc = c + dc;
                if (rr < 0 || rr >= rows || cc < 0 || cc >= cols) continue;
                if (flag[rr][cc]) f++;
            }
        if (f != n) {
            changed();
            if (listener != null) listener.onBadChord();
            return;
        }
        boolean boom = false;
        int br = -1, bc = -1;
        for (int dr = -1; dr <= 1; dr++)
            for (int dc = -1; dc <= 1; dc++) {
                if (dr == 0 && dc == 0) continue;
                int rr = r + dr, cc = c + dc;
                if (rr < 0 || rr >= rows || cc < 0 || cc >= cols) continue;
                if (rev[rr][cc] || flag[rr][cc]) continue;
                if (mine[rr][cc]) { boom = true; br = rr; bc = cc; }
                else floodReveal(rr, cc);
            }
        if (boom) {
            if (br >= 0) rev[br][bc] = true;
            over = true;
            invalidate();
            if (listener != null) listener.onLose();
            return;
        }
        if (!checkWin()) changed();
    }

    @Override protected void onMeasure(int wSpec, int hSpec) {
        setMeasuredDimension((int) Math.ceil(cols * cell), (int) Math.ceil(rows * cell));
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        int a = e.getActionMasked();
        if (a == MotionEvent.ACTION_DOWN) {
            downX = e.getX(); downY = e.getY();
            return true;
        }
        if (a == MotionEvent.ACTION_UP) {
            if (Math.abs(e.getX() - downX) < 20 && Math.abs(e.getY() - downY) < 20)
                tap(e.getX(), e.getY());
            return true;
        }
        return super.onTouchEvent(e);
    }

    private void tap(float x, float y) {
        if (over) return;
        int c = (int) (x / cell), r = (int) (y / cell);
        if (r < 0 || r >= rows || c < 0 || c >= cols) return;
        selR = r; selC = c;
        changed();
    }

    @Override protected void onDraw(Canvas cv) {
        float w = getWidth(), h = getHeight();
        cv.drawColor(0xFF101A2B);
        RectF rf = new RectF();
        float pad = Math.max(1.5f, cell * 0.04f);
        for (int r = 0; r < rows; r++) {
            for (int c = 0; c < cols; c++) {
                float x0 = c * cell, y0 = r * cell;
                rf.set(x0 + pad, y0 + pad, x0 + cell - pad, y0 + cell - pad);
                float rad = cell * 0.16f;
                boolean revealed = rev[r][c] || (over && mine[r][c]);
                if (revealed) {
                    pFill.setColor(pOpen.getColor());
                    cv.drawRoundRect(rf, rad, rad, pFill);
                    if (mine[r][c]) {
                        float cx = x0 + cell / 2f, cy = y0 + cell / 2f;
                        pMine.setStyle(Paint.Style.FILL);
                        pMine.setColor(0xFFE05555);
                        cv.drawCircle(cx, cy, cell * 0.22f, pMine);
                        pMine.setStyle(Paint.Style.STROKE);
                        pMine.setStrokeWidth(Math.max(2f, cell * 0.06f));
                        pMine.setColor(0xFFFFB4B4);
                        cv.drawLine(cx + cell * 0.14f, cy - cell * 0.14f, cx + cell * 0.30f, cy - cell * 0.30f, pMine);
                    } else {
                        int n = around(r, c);
                        if (n > 0) {
                            pNum.setColor(NUM_COLORS[(n - 1) % NUM_COLORS.length]);
                            pNum.setTextSize(cell * 0.56f);
                            cv.drawText(String.valueOf(n), x0 + cell / 2f,
                                    y0 + cell / 2f + cell * 0.20f, pNum);
                        }
                    }
                } else {
                    pFill.setColor(0xFF2B3E5C);
                    cv.drawRoundRect(rf, rad, rad, pFill);
                    if (flag[r][c]) {
                        float cx = x0 + cell / 2f, cy = y0 + cell / 2f;
                        pFlag.setStyle(Paint.Style.FILL);
                        pFlag.setColor(0xFFFFD54F);
                        android.graphics.Path tri = new android.graphics.Path();
                        tri.moveTo(cx - 0.10f * cell, cy - 0.30f * cell);
                        tri.lineTo(cx + 0.22f * cell, cy - 0.10f * cell);
                        tri.lineTo(cx - 0.10f * cell, cy + 0.10f * cell);
                        tri.close();
                        cv.drawPath(tri, pFlag);
                        pFlag.setStyle(Paint.Style.STROKE);
                        pFlag.setStrokeWidth(Math.max(2f, cell * 0.07f));
                        cv.drawLine(cx - 0.10f * cell, cy - 0.32f * cell, cx - 0.10f * cell, cy + 0.28f * cell, pFlag);
                    }
                }
                if (r == selR && c == selC) {
                    RectF rs = new RectF(x0 + pad + 2, y0 + pad + 2, x0 + cell - pad - 2, y0 + cell - pad - 2);
                    cv.drawRoundRect(rs, rad, rad, pSel);
                }
            }
        }
    }
}
