package icu.dshapi.gtintegral;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

/** 接收次日 8 点闹钟与开机广播，拉起服务 */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent intent) {
        Intent svc = new Intent(c, ServerService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) c.startForegroundService(svc);
        else c.startService(svc);
    }
}
