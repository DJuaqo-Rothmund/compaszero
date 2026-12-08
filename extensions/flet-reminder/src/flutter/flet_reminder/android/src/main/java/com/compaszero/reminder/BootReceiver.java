package com.compaszero.reminder;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Tras reiniciar el teléfono (o actualizar la app), vuelve a programar los avisos guardados. */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context ctx, Intent intent) {
        Store.arm(ctx);
    }
}
