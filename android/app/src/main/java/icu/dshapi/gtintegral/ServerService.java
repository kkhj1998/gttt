package icu.dshapi.gtintegral;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.Log;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.FileWriter;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

public class ServerService extends Service {
    public static volatile String PY_ERROR = "";
    private static final String CHANNEL = "gt_server";
    private final Handler handler = new Handler(Looper.getMainLooper());

    static void logBoot(Service s, String msg) {
        Log.i("gt-integral", msg);
        try {
            File f = new File(s.getFilesDir(), "boot.log");
            FileWriter w = new FileWriter(f, true);
            w.write(new SimpleDateFormat("HH:mm:ss", Locale.US).format(new Date()) + "  " + msg + "\n");
            w.close();
        } catch (Throwable ignored) { }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        createChannel();
        Notification.Builder nb = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CHANNEL)
                : new Notification.Builder(this);
        Notification n = nb.setContentTitle("积分手账")
                .setContentText("积分任务在后台运行")
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setOngoing(true).build();
        startForeground(1, n);
        String cmd = intent == null ? "" : intent.getStringExtra("cmd");
        logBoot(this, "service onStartCommand cmd=" + cmd);
        if ("pause".equals(cmd) || "shutdown".equals(cmd)) {
            Schedule.startAt8(this);
            stopForeground(true);
            stopSelf();
            if ("shutdown".equals(cmd)) {
                handler.postDelayed(() -> android.os.Process.killProcess(android.os.Process.myPid()), 800);
            }
        } else if ("resume".equals(cmd) || "auto".equals(cmd)) {
            Schedule.cancel(this);
            if ("auto".equals(cmd)) setEngine(true);
        }
        Schedule.cancel(this);

        handler.postDelayed(new Runnable() {
            @Override
            public void run() {
                checkAuth();
                handler.postDelayed(this, 240_000L);
            }
        }, 20_000L);

        if (!Python.isStarted()) {
            Thread t = new Thread(this::bootPython, "gt-python");
            t.start();
        }
        return START_STICKY;
    }

    private void setEngine(final boolean on) {
        new Thread(() -> {
            try {
                Python py = Python.getInstance();
                PyObject main = py.getModule("app.main");
                main.callAttr("set_engine", on);
                logBoot(this, "set_engine " + on);
            } catch (Throwable e) {
                logBoot(this, "set_engine failed " + e.getMessage());
            }
        }, "gt-engine-switch").start();
    }

    private void bootPython() {
        try {
            logBoot(this, "Python.start begin");
            Python.start(new AndroidPlatform(getApplicationContext()));
            logBoot(this, "Python.start done");
            Python py = Python.getInstance();
            PyObject main = py.getModule("app.main");
            logBoot(this, "app.main imported");
            PyObject info = main.callAttr("configure",
                    getFilesDir().getAbsolutePath() + "/gt.db", 8765, "0.0.0.0");
            logBoot(this, "configure ok: " + info);
            logBoot(this, "calling main()");
            main.callAttr("main");
            logBoot(this, "main() returned");
        } catch (Throwable e) {
            PY_ERROR = e.getClass().getSimpleName() + ": " + e.getMessage();
            logBoot(this, "EXCEPTION " + Log.getStackTraceString(e));
        }
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm == null) return;
        NotificationChannel ch = new NotificationChannel(CHANNEL, "积分手账运行中", NotificationManager.IMPORTANCE_LOW);
        ch.setShowBadge(false);
        nm.createNotificationChannel(ch);
        NotificationChannel alert = new NotificationChannel("gt_alert", "授权与异常提醒", NotificationManager.IMPORTANCE_HIGH);
        nm.createNotificationChannel(alert);
    }

    /** 授权失效时发一条可点击的通知 */
    private void checkAuth() {
        try {
            java.io.File f = new java.io.File(getFilesDir(), "need_auth.flag");
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm == null) return;
            if (f.exists()) {
                Intent open = new Intent(this, MainActivity.class);
                open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                int flags = PendingIntent.FLAG_UPDATE_CURRENT;
                if (Build.VERSION.SDK_INT >= 23) flags |= PendingIntent.FLAG_IMMUTABLE;
                PendingIntent pi = PendingIntent.getActivity(this, 2, open, flags);
                Notification.Builder b = Build.VERSION.SDK_INT >= 26
                        ? new Notification.Builder(this, "gt_alert") : new Notification.Builder(this);
                b.setContentTitle("授权已失效")
                        .setContentText("点开积分手账，重新授权后继续挂机")
                        .setSmallIcon(android.R.drawable.stat_sys_warning)
                        .setContentIntent(pi)
                        .setAutoCancel(true);
                nm.notify(2, b.build());
            } else {
                nm.cancel(2);
            }
        } catch (Throwable ignored) { }
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}