package com.madai.diagnostics;

import android.Manifest;
import android.app.Activity;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.view.Gravity;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ProgressBar;
import android.widget.Toast;
import androidx.core.content.FileProvider;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * The app's window. The screens come from the MAD AI server (static/), so a change there needs no
 * new app; this class adds what only an installed app can do: the phone's speech to text and read
 * aloud, camera, printing, and a help page with the emergency steps when the server is not reachable.
 */
public class MainActivity extends Activity {
    private static final String START = "file:///android_asset/start.html";
    private static final int MICROPHONE = 1, PHOTOS = 2;

    SharedPreferences settings;
    Voice voice;
    Speaker speaker;
    private WebView web;
    private ProgressBar progress;
    private ValueCallback<Uri[]> photosWanted;
    private Uri cameraPhoto;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        settings = getSharedPreferences("madai", MODE_PRIVATE);
        speaker = new Speaker(this);
        voice = new Voice(this, (kind, value) -> js("window.madaiVoice&&madaiVoice(" + JSONObject.quote(kind) + "," + JSONObject.quote(value) + ")"));
        web = Web.create(this);
        web.addJavascriptInterface(new AppBridge(this), "MadAiApp");
        web.setWebViewClient(new Pages());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener((url, agent, disposition, type, length) -> download(url, agent, disposition, type));
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setLayoutParams(new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                Math.round(6 * getResources().getDisplayMetrics().density), Gravity.TOP));
        setContentView(Web.frame(this, web, progress));
        if (!openLink(getIntent())) openServer();
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        openLink(intent);
    }

    /** A link from an email (confirm the address, new password, admin page): only of our own server. */
    private boolean openLink(Intent intent) {
        Uri uri = intent.getData();
        if (uri == null || !uri.isHierarchical() || (intent.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return false;
        intent.setData(null);  // used once, also when Android starts this window again
        if ("madai".equals(uri.getScheme())) uri = Uri.parse(String.valueOf(uri.getQueryParameter("link")));
        if (server().isEmpty() || !ours(uri)) {
            Toast.makeText(this, R.string.other_server, Toast.LENGTH_LONG).show();
            return false;
        }
        String path = String.valueOf(uri.getPath());
        if (path.equals("/admin") || path.startsWith("/admin/")) web.loadUrl(uri.toString());
        // The number makes it a new page: with only another #... the open page would not notice.
        else web.loadUrl(server() + "/?link=" + System.currentTimeMillis()
                + (uri.getEncodedFragment() == null ? "" : "#" + uri.getEncodedFragment()));
        return true;
    }

    private void js(String code) { runOnUiThread(() -> web.evaluateJavascript(code, null)); }

    // ---------- Which computer the app talks to ----------

    private String server() { return settings.getString("server", BuildConfig.SERVER); }

    void openServer() {
        if (server().isEmpty()) showStart("first"); else web.loadUrl(server() + "/");
    }

    /** The page inside the app: enter the address, or "no connection" with the emergency steps. */
    void showStart(String why) { web.loadUrl(START + "#" + why); }

    /** Check that MAD AI really answers there before keeping the address. */
    void setServer(String typed) {
        String text = typed.trim();
        Uri uri = Uri.parse(text.contains("://") ? text : "https://" + text);
        boolean https = "https".equals(uri.getScheme()) || (BuildConfig.DEBUG && "http".equals(uri.getScheme()));
        if (!https || uri.getEncodedAuthority() == null || !uri.getEncodedAuthority().matches("[A-Za-z0-9.-]+(:\\d+)?")) {
            js("madaiServer('address')");
            return;
        }
        String base = uri.getScheme() + "://" + uri.getEncodedAuthority().toLowerCase(java.util.Locale.ROOT);
        new Thread(() -> {
            String problem = "";
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(base + "/api/config").openConnection();
                c.setConnectTimeout(15000);
                c.setReadTimeout(15000);
                try (InputStream in = c.getInputStream()) {
                    ByteArrayOutputStream out = new ByteArrayOutputStream();
                    byte[] part = new byte[4096];
                    for (int n; (n = in.read(part)) > 0 && out.size() < 100000; ) out.write(part, 0, n);
                    new JSONObject(out.toString("UTF-8")).getString("emergency_number");
                } finally { c.disconnect(); }
            } catch (JSONException | FileNotFoundException e) {
                problem = "other";       // something answers there, but not MAD AI
            } catch (IOException e) {
                problem = "connection";
            }
            if (!problem.isEmpty()) { js("madaiServer('" + problem + "')"); return; }
            settings.edit().putString("server", base).apply();
            runOnUiThread(this::openServer);
        }).start();
    }

    private boolean ours(Uri uri) {
        Uri s = Uri.parse(server());
        return s.getScheme() != null && s.getScheme().equals(uri.getScheme())
                && String.valueOf(s.getEncodedAuthority()).equals(uri.getEncodedAuthority());
    }

    private class Pages extends WebViewClient {
        // Only MAD AI's own pages open in this window (they may use the microphone and so on).
        @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            if (ours(request.getUrl())) return false;
            Web.openOutside(MainActivity.this, request.getUrl());
            return true;
        }

        @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) view.post(() -> showStart("offline"));
        }

        // 502-504: the link works, but MAD AI is not running on the computer
        @Override public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
            if (request.isForMainFrame() && response.getStatusCode() >= 502 && response.getStatusCode() <= 504) {
                view.post(() -> showStart("offline"));
            }
        }

        @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            recreate();  // the phone was short of memory: start the window again, the case continues
            return true;
        }
    }

    // ---------- Photos: 📷 opens the camera, 🖼️ the gallery ----------

    private class Chrome extends WebChromeClient {
        @Override public void onProgressChanged(WebView view, int percent) {
            progress.setProgress(percent);
            progress.setVisibility(percent < 100 ? View.VISIBLE : View.GONE);
        }

        @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> wanted, FileChooserParams params) {
            if (photosWanted != null) photosWanted.onReceiveValue(null);
            photosWanted = wanted;
            cameraPhoto = null;
            Intent intent;
            if (params.isCaptureEnabled()) {
                File folder = new File(getCacheDir(), "photos");
                File[] old = folder.listFiles();
                if (old != null) for (File f : old) if (f.lastModified() < System.currentTimeMillis() - 86400000L) f.delete();
                folder.mkdirs();
                cameraPhoto = FileProvider.getUriForFile(MainActivity.this, "com.madai.diagnostics.files",
                        new File(folder, System.currentTimeMillis() + ".jpg"));
                intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, cameraPhoto)
                        .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                intent.setClipData(ClipData.newRawUri("", cameraPhoto));
            } else {
                intent = params.createIntent()
                        .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE);
            }
            try {
                startActivityForResult(intent, PHOTOS);
            } catch (ActivityNotFoundException e) {
                photosWanted = null;
                return false;
            }
            return true;
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != PHOTOS || photosWanted == null) return;
        Uri[] chosen = null;
        if (result == RESULT_OK && cameraPhoto != null) {
            chosen = new Uri[] {cameraPhoto};
        } else if (result == RESULT_OK && data != null && data.getClipData() != null) {
            chosen = new Uri[data.getClipData().getItemCount()];
            for (int i = 0; i < chosen.length; i++) chosen[i] = data.getClipData().getItemAt(i).getUri();
        } else if (result == RESULT_OK && data != null && data.getData() != null) {
            chosen = new Uri[] {data.getData()};
        }
        photosWanted.onReceiveValue(chosen);
        photosWanted = null;
    }

    // ---------- Microphone permission ----------

    void askMicrophone() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            js("madaiMic(true)");
        } else {
            requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, MICROPHONE);
        }
    }

    @Override public void onRequestPermissionsResult(int request, String[] names, int[] answers) {
        if (request == MICROPHONE) {
            js("window.madaiMic&&madaiMic(" + (answers.length > 0 && answers[0] == PackageManager.PERMISSION_GRANTED) + ")");
        }
    }

    // ---------- Report window, sharing, downloads (admin: export, CSV) ----------

    void openPage(String url) {
        Uri uri = Uri.parse(url);
        if (ours(uri)) startActivity(new Intent(this, PageActivity.class).setData(uri));
        else Web.openOutside(this, uri);
    }

    void share(String title, String text) {
        startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_SUBJECT, title).putExtra(Intent.EXTRA_TEXT, text), null));
    }

    private void download(String url, String agent, String disposition, String type) {
        if (!URLUtil.isNetworkUrl(url) || !ours(Uri.parse(url))) return;
        String name = URLUtil.guessFileName(url, disposition, type);
        DownloadManager.Request r = new DownloadManager.Request(Uri.parse(url)).setTitle(name).setMimeType(type)
                .addRequestHeader("Cookie", String.valueOf(CookieManager.getInstance().getCookie(url)))
                .addRequestHeader("User-Agent", agent)
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
        if (Build.VERSION.SDK_INT >= 29) r.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
        else r.setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, name);
        getSystemService(DownloadManager.class).enqueue(r);
    }

    // ---------- Back button and leaving the app ----------

    @Override public void onBackPressed() {
        String url = String.valueOf(web.getUrl());
        if (url.startsWith(START)) {
            if (url.endsWith("#change")) openServer(); else moveTaskToBack(true);
            return;
        }
        // The pages close what is open or go one level up (static/android.js, static/admin.js).
        web.evaluateJavascript("window.madaiBack?madaiBack():(location.href='/',true)",
                done -> { if (!"true".equals(done)) moveTaskToBack(true); });
    }

    @Override protected void onPause() {
        voice.cancel();
        speaker.stop();
        CookieManager.getInstance().flush();  // stay logged in even if Android ends the app
        super.onPause();
    }

    @Override protected void onDestroy() {
        voice.destroy();
        speaker.destroy();
        web.destroy();
        super.onDestroy();
    }
}
