package com.minori.pjskborder;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** 基于蓝奏云分享文件夹的「检查更新」 */
public class UpdateChecker {
    public static final String SHARE_URL = "https://wwbsw.lanzoub.com/b01jtnnbng";
    public static final String PWD = "mnr414";
    private static boolean running = false;

    public interface Cb {
        void onResult(String latest, String size, String time, String err);
    }

    public static String localVersion(Context c) {
        try {
            return c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName;
        } catch (Throwable t) { return "0"; }
    }

    /** 比较 a > b ? 1 : (a < b ? -1 : 0)，按点分段数字比较 */
    public static int cmp(String a, String b) {
        try {
            String[] x = String.valueOf(a).split("\\.");
            String[] y = String.valueOf(b).split("\\.");
            int n = Math.max(x.length, y.length);
            for (int i = 0; i < n; i++) {
                int xi = i < x.length ? Integer.parseInt(x[i]) : 0;
                int yi = i < y.length ? Integer.parseInt(y[i]) : 0;
                if (xi != yi) return xi > yi ? 1 : -1;
            }
            return 0;
        } catch (Throwable t) { return 0; }
    }

    public static void check(final Activity act, final Cb cb) {
        if (running) return;
        running = true;
        final Handler h = new Handler(Looper.getMainLooper());
        final WebView wv;
        try {
            wv = new WebView(act.getApplicationContext());
        } catch (Throwable t) {
            running = false;
            cb.onResult(null, null, null, String.valueOf(t));
            return;
        }
        final boolean[] finished = {false, false};   // [0]=params obtained, [1]=done
        final int[] tries = {0};

        final Runnable finish = () -> {
            if (!finished[1]) finished[1] = true;
            running = false;
            try { wv.stopLoading(); wv.loadUrl("about:blank"); wv.destroy(); } catch (Throwable ig) {}
        };
        final Runnable timeout = () -> {
            if (finished[0] || finished[1]) return;
            finished[1] = true;
            finish.run();
            cb.onResult(null, null, null, "timeout");
        };

        final String probe = "(function(){var h=document.documentElement?document.documentElement.outerHTML:'';"
                + "var mu=h.match(/'uid'\\s*:\\s*'([0-9]+)'/);"
                + "var mp=h.match(/'puid'\\s*:\\s*'([^']+)'/);"
                + "var mf=h.match(/ajaxfolder\\.php\\?file=([0-9]+)/);if(!mf)mf=h.match(/'fid'\\s*:\\s*([0-9]+)/);"
                + "var mt=h.match(/'t'\\s*:\\s*([A-Za-z_$][\\w$]*)/);"
                + "var mk=h.match(/'k'\\s*:\\s*([A-Za-z_$][\\w$]*)/);"
                + "var t='',k='';try{if(mt)t=String(window[mt[1]]||'');}catch(e){}"
                + "try{if(mk)k=String(window[mk[1]]||'');}catch(e){}"
                + "if(!(mu&&mp&&mf&&mt&&mk&&/^[0-9]+$/.test(t)&&/^[0-9a-fA-F]{32}$/.test(k)))return '';"
                + "return mf[1]+'|'+mu[1]+'|'+mp[1]+'|'+t+'|'+k;})()";

        final Runnable[] poll = new Runnable[1];
        poll[0] = () -> {
            if (finished[0] || finished[1]) return;
            if (++tries[0] > 16) {          // ~12 s
                timeout.run();
                return;
            }
            try {
                wv.evaluateJavascript(probe, value -> {
                    if (finished[0] || finished[1]) return;
                    String s = value == null ? "" : value;
                    if (s.startsWith("\"") && s.endsWith("\"") && s.length() >= 2)
                        s = s.substring(1, s.length() - 1);
                    if (s.contains("|")) {
                        finished[0] = true;
                        final String params = s;
                        new Thread(() -> {
                            String[] res;
                            try { res = fetchLatest(params); }
                            catch (Throwable t) { res = new String[]{null, null, null, String.valueOf(t)}; }
                            final String[] r = res;
                            h.post(() -> { finish.run(); cb.onResult(r[0], r[1], r[2], r[3]); });
                        }).start();
                    } else {
                        h.postDelayed(poll[0], 700);
                    }
                });
            } catch (Throwable t) {
                h.postDelayed(poll[0], 700);
            }
        };

        try {
            WebSettings ws = wv.getSettings();
            ws.setJavaScriptEnabled(true);
            ws.setDomStorageEnabled(true);
            ws.setUserAgentString("Mozilla/5.0 (Linux; Android 13; Pixel 6) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36");
            wv.setWebViewClient(new WebViewClient() {
                @Override public void onPageFinished(WebView view, String url) {
                    h.postDelayed(poll[0], 300);
                }
            });
            wv.loadUrl(SHARE_URL);
            h.postDelayed(timeout, 14000);
        } catch (Throwable t) {
            running = false;
            cb.onResult(null, null, null, String.valueOf(t));
            finish.run();
        }
    }

    /** params: fid|uid|puid|t|k */
    private static String[] fetchLatest(String params) throws Exception {
        String[] p = params.split("\\|");
        String fid = p[0], uid = p[1], puid = p[2], t = p[3], k = p[4];
        String api = "https://apifile2.woozooo.com/ajaxfolder.php?file=" + fid;
        StringBuilder body = new StringBuilder();
        body.append("lx=2").append("&fid=").append(fid)
            .append("&uid=").append(uid)
            .append("&puid=").append(URLEncoder.encode(puid, "UTF-8"))
            .append("&pg=1&rep=0")
            .append("&t=").append(t)
            .append("&k=").append(k)
            .append("&up=1&ls=1&pwd=").append(PWD);
        HttpURLConnection c = (HttpURLConnection) new URL(api).openConnection();
        c.setRequestMethod("POST");
        c.setConnectTimeout(8000);
        c.setReadTimeout(8000);
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
        c.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36");
        OutputStream os = c.getOutputStream();
        os.write(body.toString().getBytes("UTF-8"));
        os.flush(); os.close();
        StringBuilder sb = new StringBuilder();
        BufferedReader br = new BufferedReader(new InputStreamReader(c.getInputStream(), "UTF-8"));
        String ln;
        while ((ln = br.readLine()) != null) sb.append(ln);
        br.close();
        JSONObject j = new JSONObject(sb.toString());
        if (j.optInt("zt", 0) != 1)
            return new String[]{null, null, null, j.optString("info", "zt=" + j.optInt("zt"))};
        JSONArray arr = j.optJSONArray("text");
        Pattern pat = Pattern.compile("Fesekai_v(\\d+(?:\\.\\d+)*)-release\\.apk", Pattern.CASE_INSENSITIVE);
        String best = null, bsize = null, btime = null;
        for (int i = 0; arr != null && i < arr.length(); i++) {
            JSONObject it = arr.optJSONObject(i);
            if (it == null) continue;
            Matcher m = pat.matcher(it.optString("name_all", ""));
            if (!m.find()) continue;
            String v = m.group(1);
            if (best == null || cmp(v, best) > 0) {
                best = v; bsize = it.optString("size", ""); btime = it.optString("time", "");
            }
        }
        if (best == null) return new String[]{null, null, null, "no apk in folder"};
        return new String[]{best, bsize, btime, null};
    }

    public static void openShare(Activity a) {
        try {
            a.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(SHARE_URL)));
        } catch (Throwable t) {
            android.widget.Toast.makeText(a, I18n.t("打不开浏览器"), android.widget.Toast.LENGTH_SHORT).show();
        }
    }

    public static void showFailDialog(final Activity a, String err) {
        String msg = I18n.t("检查更新失败：") + (err == null ? "" : err)
                + "\n\n" + I18n.t("可直接打开分享页手动查看最新版本：")
                + "\n" + SHARE_URL
                + "\n" + I18n.t("提取码：") + PWD;
        new AlertDialog.Builder(a)
                .setTitle(I18n.t("检查更新失败"))
                .setMessage(msg)
                .setPositiveButton(I18n.t("打开分享页"), (d, w) -> openShare(a))
                .setNegativeButton(I18n.t("关闭"), null)
                .show();
    }

    public static void showUpdateDialog(final Activity a, final String latest, String size, String time) {
        String msg = I18n.t("新版本：v") + latest
                + "\n" + I18n.t("大小：") + (size == null ? "" : size)
                + "   " + I18n.t("上传：") + (time == null ? "" : time)
                + "\n" + I18n.t("提取码：") + PWD
                + "\n\n" + I18n.t("点击「去下载」打开分享页，输入提取码即可下载");
        new AlertDialog.Builder(a)
                .setTitle(I18n.t("发现新版本"))
                .setMessage(msg)
                .setPositiveButton(I18n.t("去下载"), (d, w) -> openShare(a))
                .setNegativeButton(I18n.t("暂不"), null)
                .show();
    }
}
