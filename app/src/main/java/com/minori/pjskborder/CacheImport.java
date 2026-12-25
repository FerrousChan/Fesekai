package com.minori.pjskborder;

import android.app.Activity;
import android.content.Intent;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;

/** 「导入缓存」共用：选 cache_*.json → 写入 files/pjsk/cache_xx.json */
public class CacheImport {
    public static final int REQ = 601;

    /** 和设置里一样的「导入缓存 · 用法」提示，确认后选文件 */
    public static void showDialog(final Activity a) {
        new android.app.AlertDialog.Builder(a)
                .setTitle(I18n.t("导入数据 · 用法"))
                .setMessage(I18n.t("1) 在含有 亚铁酱(1271880)的Minori Bot 的群里发送 /getjpcache（或 /getcncache、/getencache）\n")
                        + I18n.t("2) bot 会把 cache_jp.json 发到群里\n")
                        + I18n.t("3) 下载到手机后，回到这里 → 选择该文件 → 导入\n")
                        + I18n.t("（导入会覆盖本地该区服的数据；这三个指令只有该 bot 有）"))
                .setPositiveButton(I18n.t("选择文件"), (d, w) -> pick(a))
                .setNegativeButton(I18n.t("取消"), null).show();
    }

    public static void pick(Activity a) {
        try {
            Intent i = new Intent(Intent.ACTION_GET_CONTENT);
            i.setType("*/*");
            i.addCategory(Intent.CATEGORY_OPENABLE);
            a.startActivityForResult(Intent.createChooser(i, I18n.t("选择 cache_*.json")), REQ);
        } catch (Throwable t) {
            Toast.makeText(a, I18n.t("打不开文件选择器: ") + t, Toast.LENGTH_LONG).show();
        }
    }

    public static boolean handle(Activity a, int req, int res, Intent data) {
        if (req != REQ || res != Activity.RESULT_OK || data == null || data.getData() == null)
            return false;
        try {
            InputStream in = a.getContentResolver().openInputStream(data.getData());
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] b = new byte[65536]; int n;
            while ((n = in.read(b)) > 0) bo.write(b, 0, n);
            in.close();
            String txt = new String(bo.toByteArray(), "UTF-8");
            JSONObject j = new JSONObject(txt);
            String rg = j.optString("region", "").toLowerCase();
            if (!rg.equals("cn") && !rg.equals("jp") && !rg.equals("en")) {
                String nm = String.valueOf(data.getData().getLastPathSegment());
                if (nm.contains("jp")) rg = "jp";
                else if (nm.contains("en")) rg = "en";
                else rg = "cn";
            }
            File dir = new File(a.getFilesDir(), "pjsk");
            dir.mkdirs();
            File out = new File(dir, "cache_" + rg + ".json");
            FileOutputStream fo = new FileOutputStream(out);
            fo.write(txt.getBytes("UTF-8"));
            fo.close();
            int ns = j.optJSONArray("samples") == null ? 0 : j.optJSONArray("samples").length();
            Toast.makeText(a, I18n.t("已导入 cache_") + rg + ".json（samples=" + ns + "）",
                    Toast.LENGTH_LONG).show();
            return true;
        } catch (Throwable t) {
            Toast.makeText(a, I18n.t("导入失败: ") + t, Toast.LENGTH_LONG).show();
            return false;
        }
    }
}
