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

public class ServerService extends Service {
    public static volatile String PY_ERROR = "";
    private static final String CHANNEL = "gt_server";
    private static final int PORT = 8787;
    private static boolean started = false;

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        createChannel();
        Notification.Builder nb = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? new Notification.Builder(this, CHANNEL)
                : new Notification.Builder(this);
        Notification n = nb.setContentTitle("积分手账")
                .setContentText("积分任务在后台运行")
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setOngoing(true)
                .build();
        startForeground(1, n);

        if (!started) {
            started = true;
            Thread t = new Thread(this::boot, "gt-python");
            t.setDaemon(false);
            t.start();
        }
        return START_STICKY;
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return;
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm == null) return;
        NotificationChannel ch = new NotificationChannel(
                CHANNEL, "积分手账运行中", NotificationManager.IMPORTANCE_LOW);
        ch.setShowBadge(false);
        nm.createNotificationChannel(ch);
    }

    private void boot() {
        try {
            if (!Python.isStarted()) {
                Python.start(new AndroidPlatform(getApplicationContext()));
            }
            Python py = Python.getInstance();
            PyObject main = py.getModule("app.main");
            // 数据库放到应用私有目录，保证可写；页面资源随 Python 源一起打包
            main.callAttr("configure", getFilesDir().getAbsolutePath() + "/gt.db", PORT, "127.0.0.1");
            main.callAttr("main");
        } catch (Throwable e) {
            PY_ERROR = e.getClass().getSimpleName() + ": " + e.getMessage();
            Log.e("gt-integral", "python boot failed", e);
        }
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}