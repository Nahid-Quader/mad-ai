package com.madai.diagnostics;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.widget.FrameLayout;
import android.widget.Toast;

/** What both screens (the app and the report) need for their web window. */
class Web {
    @SuppressLint("SetJavaScriptEnabled")
    static WebView create(Activity activity) {
        WebView web = new WebView(activity);
        web.setBackgroundColor(0xFFF3F5F7);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);  // photos from the gallery
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setUserAgentString(s.getUserAgentString() + " MadAiApp/" + BuildConfig.VERSION_NAME);
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        return web;
    }

    /** Fill the screen, but stay clear of the status bar, the buttons at the bottom and the keyboard. */
    static FrameLayout frame(Activity activity, View... views) {
        FrameLayout frame = new FrameLayout(activity);
        frame.setBackgroundColor(activity.getColor(R.color.header));
        for (View v : views) frame.addView(v);
        if (Build.VERSION.SDK_INT >= 30) {
            activity.getWindow().setDecorFitsSystemWindows(false);
            frame.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        return frame;
    }

    /** Phone calls, emails and other websites open in the phone's own apps. */
    static void openOutside(Activity activity, Uri uri) {
        String scheme = String.valueOf(uri.getScheme());
        if (!scheme.matches("https?|tel|mailto|sms|geo")) return;
        try {
            activity.startActivity(new Intent(scheme.equals("tel") ? Intent.ACTION_DIAL : Intent.ACTION_VIEW, uri));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(activity, uri.toString(), Toast.LENGTH_LONG).show();
        }
    }
}
