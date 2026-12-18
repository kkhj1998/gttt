package icu.dshapi.gtintegral;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.net.InetSocketAddress;
import java.net.Socket;

public class MainActivity extends Activity {
    private static final String URL = "http://127.0.0.1:8787/";
    private WebView web;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        startServer();

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        s.setMediaPlaybackRequiresUserGesture(false);
        web.setWebViewClient(new WebViewClient());
        setContentView(web);

        waitAndLoad(0);
    }

    private void startServer() {
        Intent i = new Intent(this, ServerService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(i);
        else startService(i);
    }

    private void waitAndLoad(int attempt) {
        if (web == null) return;
        web.postDelayed(() -> {
            if (portOpen()) {
                web.loadUrl(URL);
                return;
            }
            if (attempt > 80) {
                web.loadData(
                        "<!doctype html><meta name=viewport content='width=device-width'><body style='font:16px/1.7 -apple-system;padding:28px;color:#2C2A22;background:#F7F3E6'>"
                                + "<h3>本地服务还没起来</h3><p>再等几秒，或退出重开。若长期失败，检查是否禁用了后台运行。</p>",
                        "text/html", "utf-8");
                return;
            }
            waitAndLoad(attempt + 1);
        }, attempt == 0 ? 500 : 400);
    }

    private boolean portOpen() {
        try (Socket sk = new Socket()) {
            sk.connect(new InetSocketAddress("127.0.0.1", 8787), 300);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) {
            web.goBack();
            return;
        }
        moveTaskToBack(true);
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}