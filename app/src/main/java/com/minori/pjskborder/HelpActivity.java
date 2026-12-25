package com.minori.pjskborder;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;

public class HelpActivity extends Activity {
    private String myLang;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_help);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        TextView tv = findViewById(R.id.help_body);
        String faqFile = "zh".equals(I18n.lang) ? "help_faq.txt"
                : ("ja".equals(I18n.lang) ? "help_faq_ja.txt" : "help_faq_en.txt");
        try (InputStream in = getAssets().open(faqFile)) {
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
            tv.setText(new String(bo.toByteArray(), "UTF-8"));
        } catch (Throwable t) {
            tv.setText("读取失败: " + t);
        }
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
