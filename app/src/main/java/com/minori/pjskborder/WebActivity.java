package com.minori.pjskborder;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;
import android.webkit.WebSettings;
import android.webkit.WebView;

public class WebActivity extends Activity {
    private String myLang;
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        I18n.init(this);
        myLang = I18n.lang;
        setContentView(R.layout.activity_web);
        I18n.localize(findViewById(android.R.id.content));
        Insets.apply(this);
        Back.attach(this);
        TextView wb = findViewById(R.id.web_back);
        wb.setText("‹ " + I18n.t("返回"));
        wb.setOnClickListener(v -> finish());
        WebView wv = findViewById(R.id.web);
        WebSettings ws = wv.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        String html = getIntent().getStringExtra("html");
        String url = getIntent().getStringExtra("url");
        if (html != null) wv.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
        else if (url != null) wv.loadUrl(url);
    }

    @Override protected void onResume() {
        super.onResume();
        I18n.init(this);
        if (myLang != null && !myLang.equals(I18n.lang)) { myLang = I18n.lang; recreate(); return; }
    }
}
