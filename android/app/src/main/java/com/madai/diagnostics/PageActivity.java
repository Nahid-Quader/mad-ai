package com.madai.diagnostics;

import android.app.Activity;
import android.net.Uri;
import android.os.Bundle;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** A second window: the case report, with the phone's own print / "Save as PDF" screen. */
public class PageActivity extends Activity {
    private WebView web;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = Web.create(this);
        web.addJavascriptInterface(this, "MadAiPage");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Web.openOutside(PageActivity.this, request.getUrl());
                return true;
            }
            @Override public void onPageFinished(WebView view, String url) {
                view.evaluateJavascript("window.print=()=>MadAiPage.print();window.close=()=>MadAiPage.close()", null);
            }
        });
        setContentView(Web.frame(this, web));
        Uri page = getIntent().getData();
        if (page == null) finish(); else web.loadUrl(page.toString());
    }

    @JavascriptInterface public void print() {
        runOnUiThread(() -> getSystemService(PrintManager.class).print("MAD AI",
                web.createPrintDocumentAdapter("MAD AI"),
                new PrintAttributes.Builder().setMediaSize(PrintAttributes.MediaSize.ISO_A4).build()));
    }

    @JavascriptInterface public void close() { runOnUiThread(this::finish); }

    @Override protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }
}
