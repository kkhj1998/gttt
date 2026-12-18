package icu.dshapi.gtintegral;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;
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
        logBoot(this, "service onStartCommand");
        Schedule.cancel(this);

        if (!Python.isStarted()) {
            Thread t = new Thread(this::bootPython, "gt-python");
            t.start();
        }
        return START_STICKY;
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
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}