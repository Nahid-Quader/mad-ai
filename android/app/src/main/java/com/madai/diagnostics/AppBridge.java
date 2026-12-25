package com.madai.diagnostics;

import android.webkit.JavascriptInterface;

/** What the pages may ask of the app: window.MadAiApp in static/android.js and assets/start.html. */
class AppBridge {
    private final MainActivity app;

    AppBridge(MainActivity app) { this.app = app; }

    // Speech to text
    @JavascriptInterface public void askMicrophone() { app.runOnUiThread(app::askMicrophone); }
    @JavascriptInterface public void listen(String language) { app.runOnUiThread(() -> app.voice.start(language)); }
    @JavascriptInterface public void stopListening() { app.runOnUiThread(() -> app.voice.stop()); }
    @JavascriptInterface public void cancelListening() { app.runOnUiThread(() -> app.voice.cancel()); }

    // Read aloud
    @JavascriptInterface public String voices() { return app.speaker.languages(); }
    @JavascriptInterface public void speak(String text, String language) { app.speaker.speak(text, language); }
    @JavascriptInterface public void stopSpeaking() { app.speaker.stop(); }
    @JavascriptInterface public boolean speaking() { return app.speaker.speaking(); }

    // Report window and sharing
    @JavascriptInterface public void openPage(String url) { app.runOnUiThread(() -> app.openPage(url)); }
    @JavascriptInterface public void share(String title, String text) { app.runOnUiThread(() -> app.share(title, text)); }

    // The computer MAD AI runs on, and what the offline page shows
    @JavascriptInterface public String server() { return app.settings.getString("server", BuildConfig.SERVER); }
    @JavascriptInterface public void setServer(String address) { app.setServer(address); }
    @JavascriptInterface public void changeServer() { app.runOnUiThread(() -> app.showStart("change")); }
    @JavascriptInterface public void retry() { app.runOnUiThread(app::openServer); }
    @JavascriptInterface public void keep(String json) { app.settings.edit().putString("kept", json).apply(); }
    @JavascriptInterface public String kept() { return app.settings.getString("kept", "{}"); }
    @JavascriptInterface public String version() { return BuildConfig.VERSION_NAME; }
}
