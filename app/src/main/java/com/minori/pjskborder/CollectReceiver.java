package com.minori.pjskborder;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class CollectReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        SLog.log(context, "alarm fired");
        try {
            Intent i = new Intent(context, CollectService.class);
            i.setAction(CollectService.ACTION_TICK);
            if (android.os.Build.VERSION.SDK_INT >= 26) context.startForegroundService(i);
            else context.startService(i);
        } catch (Throwable t) {
            SLog.log(context, "startFGS failed: " + t);
            try {
                Intent i = new Intent(context, CollectService.class);
                i.setAction(CollectService.ACTION_TICK);
                context.startService(i);
            } catch (Throwable ignored) { }
        }
    }
}
