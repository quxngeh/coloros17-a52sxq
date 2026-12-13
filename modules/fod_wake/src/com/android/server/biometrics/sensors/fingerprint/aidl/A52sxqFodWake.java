package com.android.server.biometrics.sensors.fingerprint.aidl;

import android.app.KeyguardManager;
import android.content.Context;
import android.hardware.display.DisplayManager;
import android.os.Handler;
import android.os.PowerManager;
import android.os.SystemClock;
import android.provider.Settings;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import android.system.StructPollfd;
import android.util.Log;
import android.view.Display;

import java.io.FileInputStream;

/**
 * Wakes the keyguard when Samsung's TSP driver reports a fingerprint press
 * while the panel is in DOZE_SUSPEND. The input pipeline never delivers a
 * MotionEvent in that state, so the pointer listener in A52sxqUdfpsHelper
 * cannot see the press; the driver however still sysfs-notifies
 * /sys/class/sec/tsp/input/fod_pressed. POLLPRI on a dedicated fd blocks
 * with no timer while idle. The keyguard is woken normally - authentication
 * itself is unchanged.
 */
final class A52sxqFodWake extends Thread {
    private static final String TAG = "A52sxqFodWake";
    private static final int WAKE_REASON_BIOMETRIC = 17;
    private final A52sxqUdfpsHelper bridge;
    private final Context context;
    private final Handler handler;
    private volatile int generation;
    private Object client;
    private boolean dispatched;
    private long started;

    A52sxqFodWake(A52sxqUdfpsHelper helper, Context ctx, Handler h) {
        super(TAG);
        bridge = helper;
        context = ctx;
        handler = h;
    }

    @Override
    public void run() {
        try (FileInputStream in =
                new FileInputStream("/sys/class/sec/tsp/input/fod_pressed")) {
            StructPollfd event = new StructPollfd();
            event.fd = in.getFD();
            event.events = (short) OsConstants.POLLPRI;
            StructPollfd[] events = {event};
            // consume initial state, never wake from a stale press
            byte[] state = new byte[16];
            int previous = in.read(state) > 0 ? state[0] : -1;
            while (true) {
                pollOnce(events);
                if ((event.revents & OsConstants.POLLPRI) == 0) {
                    break;
                }
                Os.lseek(event.fd, 0, OsConstants.SEEK_SET);
                int value = in.read(state) > 0 ? state[0] : -1;
                if (value != '1' && value != '0') {
                    break;
                }
                // A level-triggered notify repeats the same value; only a real
                // edge may start a new generation, otherwise the settle
                // timeout would be invalidated by duplicates.
                if (value == previous) {
                    continue;
                }
                previous = value;
                int seq = ++generation;
                long at = SystemClock.elapsedRealtime();
                handler.post(() -> handle(seq, value == '1', at));
            }
        } catch (Exception e) {
            Log.w(TAG, "FOD gesture source unavailable", e);
        }
        handler.post(() -> handle(generation, false, 0));
    }

    private static void pollOnce(StructPollfd[] events) throws ErrnoException {
        while (true) {
            try {
                Os.poll(events, -1);
                return;
            } catch (ErrnoException e) {
                if (e.errno != OsConstants.EINTR) {
                    throw e;
                }
            }
        }
    }

    private boolean claim(boolean down) {
        synchronized (bridge) {
            return bridge.claimFodTouch(down);
        }
    }

    private void abortTouch() {
        if (dispatched && claim(false)) {
            if (client == bridge.keyguardClient()) {
                A52sxqUdfpsHelper.forceCleanup();
            } else {
                bridge.cleanupLostFodClient();
            }
        }
        client = null;
        dispatched = false;
    }

    private void finish() {
        Object old = client;
        client = null;
        if (dispatched) {
            dispatched = false;
            // claim even when the client is gone so its flags are cleared,
            // but never dispatch a release to a different client
            if (!claim(false)) return;
            if (old == bridge.keyguardClient()) {
                bridge.dispatchFodTouch(false);
            } else {
                // No UP into a replacement client, and no stale light after retirement.
                bridge.cleanupLostFodClient();
            }
        }
    }

    private void handle(int seq, boolean down, long at) {
        try {
            if (!down) {
                finish();
                return;
            }
            if (seq != generation || SystemClock.elapsedRealtime() - at > 250
                    || client != null) {
                return;
            }
            PowerManager pm = context.getSystemService(PowerManager.class);
            if (pm.isInteractive()
                    || !context.getSystemService(KeyguardManager.class).isKeyguardLocked()) {
                return;
            }
            Object current = bridge.keyguardClient();
            if (current == null || Settings.Secure.getInt(context.getContentResolver(),
                    "oplus_customize_fingerprint_unlock_switch", 0) != 1) {
                return;
            }
            client = current;
            started = at;
            Log.i(TAG, "Samsung FOD press: wake keyguard");
            pm.wakeUp(SystemClock.uptimeMillis(), WAKE_REASON_BIOMETRIC, "a52sxq:fod");
            handler.postDelayed(() -> settle(seq), 30);
        } catch (RuntimeException e) {
            abortTouch();
            Log.w(TAG, "FOD wake failed", e);
        }
    }

    private void settle(int seq) {
        try {
            if (seq != generation || client == null) {
                return;
            }
            long age = SystemClock.elapsedRealtime() - started;
            if (client != bridge.keyguardClient() || age >= 650) {
                finish();
                return;
            }
            Display panel = context.getSystemService(DisplayManager.class)
                    .getDisplay(Display.DEFAULT_DISPLAY);
            if (panel != null && panel.getState() == Display.STATE_ON
                    && context.getSystemService(PowerManager.class).isInteractive()) {
                if (context.getSystemService(KeyguardManager.class).isKeyguardLocked()) {
                    if (!claim(true)) {
                        client = null;
                        return;
                    }
                    dispatched = true;
                    bridge.dispatchFodTouch(true);
                    handler.postDelayed(() -> {
                        if (seq == generation) {
                            handle(seq, false, 0);
                        }
                    }, 1200);
                } else {
                    finish();
                }
            } else {
                handler.postDelayed(() -> settle(seq), 20);
            }
        } catch (RuntimeException e) {
            abortTouch();
            Log.w(TAG, "FOD dispatch failed", e);
        }
    }
}
