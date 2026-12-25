package com.minori.pjskborder;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

public class AboutActivity extends Activity {
    private String myLang;
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_about);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        final String projUrl = "https://github.com/FerrousChan/Fesekai";
        final String email = "1271880@qq.com";
        String body = I18n.t("版本号   ") + UpdateChecker.localVersion(this) + "\n\n" +
                I18n.t("开发者   亚铁酱 & Minori & Yuki\n\n") +
                I18n.t("数据源   rk.exmeaning.com\n") +
                "         api.sekai.best\n" +
                "         pjsk.moe\n\n" +
                I18n.t("测试与反馈（不分先后）\n晚晚、Covalent bond、kitten_ff、唐晓\n\n") +
                I18n.t("项目地址   ") + projUrl + "\n" +
                I18n.t("建议和反馈 ") + email + "\n\n";
        final android.text.SpannableString ss = new android.text.SpannableString(body);
        int u0 = body.indexOf(projUrl);
        if (u0 >= 0) {
            ss.setSpan(new android.text.style.ClickableSpan() {
                @Override public void onClick(android.view.View w) {
                    try {
                        android.content.Intent it = new android.content.Intent(AboutActivity.this, WebActivity.class);
                        it.putExtra("url", projUrl);
                        startActivity(it);
                        overridePendingTransition(R.anim.act_in, R.anim.act_out);
                    } catch (Throwable ignored) { }
                }
                @Override public void updateDrawState(android.text.TextPaint ds) {
                    ds.setColor(0xFF6F9BFF);
                    ds.setUnderlineText(false);
                }
            }, u0, u0 + projUrl.length(), android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
        int e0 = body.indexOf(email);
        if (e0 >= 0) {
            ss.setSpan(new android.text.style.ClickableSpan() {
                @Override public void onClick(android.view.View w) {
                    try {
                        android.content.ClipboardManager cm = (android.content.ClipboardManager)
                                getSystemService(CLIPBOARD_SERVICE);
                        if (cm != null) {
                            cm.setPrimaryClip(android.content.ClipData.newPlainText("email", email));
                            android.widget.Toast.makeText(AboutActivity.this, I18n.t("已复制邮箱"),
                                    android.widget.Toast.LENGTH_SHORT).show();
                        }
                    } catch (Throwable ignored) { }
                }
                @Override public void updateDrawState(android.text.TextPaint ds) {
                    ds.setColor(0xFFB9C4D6);
                    ds.setUnderlineText(false);
                }
            }, e0, e0 + email.length(), android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
        TextView bodyTv = findViewById(R.id.about_body);
        bodyTv.setText(ss);
        bodyTv.setMovementMethod(android.text.method.LinkMovementMethod.getInstance());
        bodyTv.setHighlightColor(0x00000000);

        TextView clog = findViewById(R.id.about_changelog);
        clog.setText(I18n.t("更新日志 ▸"));
        clog.setOnClickListener(v -> Changelog.showAll(this));
        ((TextView) findViewById(R.id.about_foot)).setText(
                I18n.t("本应用为个人自用工具，数据来自公开接口。"));
        TextView chk = findViewById(R.id.about_check);
        chk.setText(I18n.t("检查更新"));
        chk.setOnClickListener(v -> {
            android.widget.Toast.makeText(this, I18n.t("正在检查更新…"), android.widget.Toast.LENGTH_SHORT).show();
            UpdateChecker.check(this, (latest, size, time, err) -> {
                if (isFinishing() || isDestroyed()) return;
                if (latest == null) {
                    UpdateChecker.showFailDialog(this, err);
                } else if (UpdateChecker.cmp(latest, UpdateChecker.localVersion(this)) > 0) {
                    UpdateChecker.showUpdateDialog(this, latest, size, time);
                } else {
                    android.widget.Toast.makeText(this, I18n.t("已是最新版本：v") + UpdateChecker.localVersion(this), android.widget.Toast.LENGTH_SHORT).show();
                }
            });
        });
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
