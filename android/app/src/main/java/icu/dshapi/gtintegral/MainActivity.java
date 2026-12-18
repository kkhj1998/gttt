package icu.dshapi.gtintegral;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.graphics.Color;
import android.os.Build;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.JavascriptInterface;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.net.InetSocketAddress;
import java.net.Socket;

public class MainActivity extends Activity {
    private static final int PORT = 8765;
    private static final String URL = "http://127.0.0.1:" + PORT + "/";
    private WebView web;
    private String lastClip = "";
    private boolean fellBack = false;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Intent svc = new Intent(this, ServerService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(svc);
        else startService(svc);

        web = new WebView(this);
        WebSettings ws = web.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setCacheMode(WebSettings.LOAD_NO_CACHE);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        ws.setAllowFileAccess(true);
        ws.setAllowContentAccess(true);
        // 回退页面来自 file://，只有放开这项才能访问本机接口
        ws.setAllowFileAccessFromFileURLs(true);
        ws.setAllowUniversalAccessFromFileURLs(true);
        web.setBackgroundColor(Color.parseColor("#F7F3E6"));
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedHttpError(WebView v, WebResourceRequest req, WebResourceResponse er) {
                if (req.getUrl() != null && req.getUrl().toString().startsWith(URL)) {
                    if (!fellBack) {
                        fellBack = true;
                        loadFromAssets();
                    } else {
                        showPage("页面加载失败", "HTTP " + er.getStatusCode());
                    }
                }
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError er) {
                if (req.isForMainFrame()) {
                    showPage("连接本地服务失败", String.valueOf(er.getDescription()));
                }
            }
        });
        web.addJavascriptInterface(new Object() {
            @JavascriptInterface
            public boolean openWework(String url) {
                try {
                    ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
                    if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("授权链接", url));
                } catch (Exception ignored) { }
                try {
                    Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
                    i.setPackage("com.tencent.wework");
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(i);
                    return true;
                } catch (Exception e) {
                    return false;
                }
            }

            @JavascriptInterface
            public void pauseEngine() {
                // 只撤前台通知并排 8 点闹钟，HTTP 服务保留，避免再次进入卡在“正在启动”
                Intent i = new Intent(MainActivity.this, ServerService.class);
                i.putExtra("cmd", "shutdown");
                try { startForegroundService(i); } catch (Exception e) { startService(i); }
                Schedule.startAt8(MainActivity.this);
            }

            @JavascriptInterface
            public void resumeEngine() {
                Schedule.cancel(MainActivity.this);
                Intent i = new Intent(MainActivity.this, ServerService.class);
                i.putExtra("cmd", "resume");
                try { startForegroundService(i); } catch (Exception e) { startService(i); }
            }

            @JavascriptInterface
            public String clip() {
                try {
                    ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
                    if (cm == null || !cm.hasPrimaryClip()) return "";
                    ClipData cd = cm.getPrimaryClip();
                    if (cd == null || cd.getItemCount() == 0) return "";
                    return cd.getItemAt(0).coerceToText(MainActivity.this).toString();
                } catch (Exception e) {
                    return "";
                }
            }

            @JavascriptInterface
            public void copy(String text) {
                try {
                    ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
                    if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("授权链接", text));
                } catch (Exception ignored) { }
            }
        }, "GTNative");
        setContentView(web);
        showPage("正在启动", "首次启动要解压运行环境，请稍等…");
        waitAndLoad(0);
    }

    @Override
    protected void onResume() {
        super.onResume();
        injectClipboard();
    }

    /** 从微信授权回到 App 时，把剪贴板里的授权链接直接交给页面自动绑定 */
    private void injectClipboard() {
        if (web == null) return;
        try {
            ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (cm == null || !cm.hasPrimaryClip()) return;
            ClipData cd = cm.getPrimaryClip();
            if (cd == null || cd.getItemCount() == 0) return;
            String text = cd.getItemAt(0).coerceToText(this).toString();
            if (text == null || !text.matches("(?s).*[?&]code=[A-Za-z0-9_\\-]{20,}.*")) return;
            if (text.equals(lastClip)) return;
            lastClip = text;
            web.evaluateJavascript("window.__gtClip&&window.__gtClip(" + JSONObject.quote(text) + ")", null);
        } catch (Exception ignored) { }
    }

    private void showPage(String title, String detail) {
        if (web == null) return;
        String html = "<meta name=viewport content='width=device-width'>"
                + "<body style='margin:0;padding:34px 24px;background:#F7F3E6;color:#2C2A22;"
                + "font:15px/1.75 -apple-system,BlinkMacSystemFont,sans-serif'>"
                + "<div style='font-size:11px;letter-spacing:.24em;color:#8A8371'>积分手账</div>"
                + "<h2 style='margin:12px 0 8px;font-size:19px'>" + title + "</h2>"
                + "<p style='color:#6C6553;margin:0'>" + detail + "</p>"
                + "<p style='color:#8A8371;font-size:12px;margin-top:20px'>持续失败时：确认已允许后台运行，再退出重开一次。</p>"
                + "</body>";
        web.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
    }

    private void waitAndLoad(final int attempt) {
        if (web == null) return;
        // 网络探测必须在后台线程，主线程会抛 NetworkOnMainThreadException
        new Thread(() -> {
            final boolean open = portOpen();
            runOnUiThread(() -> {
                if (web == null) return;
                if (open) {
                    web.loadUrl(URL);
                    return;
                }
                if (attempt > 240) {
                    String err = ServerService.PY_ERROR;
                    String boot = readBootLog();
                    String detail = (err == null || err.isEmpty() ? "初始化超时" : err)
                            + (boot.isEmpty() ? "" : "<br><br><span style='font-size:12px;color:#8A8371'>" + boot + "</span>");
                    showPage("本地服务没起来", detail);
                    return;
                }
                web.postDelayed(() -> waitAndLoad(attempt + 1), 600);
            });
        }, "gt-probe").start();
    }

    /** 接口页出错时回退到打包在 assets 里的同一份前端 */
    private void loadFromAssets() {
        try {
            java.io.InputStream in = getAssets().open("web/index.html");
            java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
            in.close();
            web.loadDataWithBaseURL("file:///android_asset/web/", bos.toString("UTF-8"),
                    "text/html", "utf-8", null);
        } catch (Exception e) {
            showPage("页面加载失败", String.valueOf(e));
        }
    }

    private String readBootLog() {
        try {
            java.io.File f = new java.io.File(getFilesDir(), "boot.log");
            if (!f.exists()) return "";
            byte[] b = new byte[(int) Math.min(f.length(), 4000)];
            java.io.FileInputStream in = new java.io.FileInputStream(f);
            int n = in.read(b);
            in.close();
            String s = new String(b, 0, Math.max(0, n), "UTF-8");
            String[] lines = s.split("\n");
            int from = Math.max(0, lines.length - 8);
            StringBuilder sb = new StringBuilder();
            for (int i = from; i < lines.length; i++) {
                if (sb.length() > 0) sb.append("<br>");
                sb.append(lines[i].replace("<", "&lt;"));
            }
            return sb.toString();
        } catch (Exception e) {
            return "";
        }
    }

    private boolean portOpen() {
        try (Socket sk = new Socket()) {
            sk.connect(new InetSocketAddress("127.0.0.1", PORT), 300);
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