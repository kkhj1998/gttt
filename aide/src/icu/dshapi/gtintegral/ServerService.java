package icu.dshapi.gtintegral;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;

public class ServerService extends Service {
    private static final String CHANNEL = "gt_server";
    private static final long TICK_MS = 60_000L;
    private MiniHttpd httpd;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private Store store;

    private final Runnable loop = new Runnable() {
        @Override
        public void run() {
            new Thread(() -> Engine.tick(store), "gt-tick").start();
            handler.postDelayed(this, TICK_MS);
        }
    };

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

        store = new Store(this);
        if (httpd == null) {
            httpd = new MiniHttpd(this, store);
            httpd.start();
            handler.postDelayed(loop, 3000);
        }
        return START_STICKY;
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

    @Override
    public void onDestroy() {
        handler.removeCallbacks(loop);
        super.onDestroy();
    }
}