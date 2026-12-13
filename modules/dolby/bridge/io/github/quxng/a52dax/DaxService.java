package io.github.quxng.a52dax;

import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioDeviceCallback;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.media.AudioPlaybackConfiguration;
import android.media.audiofx.AudioEffect;
import android.media.audiofx.DynamicsProcessing;
import android.os.Binder;
import android.os.IBinder;
import android.os.Parcel;
import android.os.Process;
import android.os.RemoteCallbackList;
import android.os.RemoteException;
import android.util.Log;
import com.oplus.audio.effectcenter.IEffectServiceCallback;
import com.oplus.audio.effectcenter.IOplusEffectService;
import java.io.FileDescriptor;
import java.io.PrintWriter;
import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

public final class DaxService extends Service {
    private static final String TAG = "A52sDax";
    private static final int[] PROFILES = {0, 2, 1, 4};
    private static final UUID TYPE = UUID.fromString("46d279d9-9be7-453d-9d7c-ef937f675587");
    private static final UUID IMPL = UUID.fromString("6ab06da4-c516-4611-8166-452799218539");
    private AudioEffect effect;
    private final Map<Integer, SessionSlot> sessionSlots = new HashMap<>();
    private int mode;
    private boolean active;
    private String status = "Off";
    private final RemoteCallbackList<IEffectServiceCallback> callbacks = new RemoteCallbackList<>();

    // Per-session effect instances keyed by audio session id: session-0
    // effects stay bound to the primary output in standby while the music
    // session's own effects follow it to BT/USB/wired outputs.
    private static final class SessionSlot {
        AudioEffect dax;
        DynamicsProcessing eq;
    }

    private static int profileFor(int next) {
        return (next >= 0 && next < PROFILES.length)
                ? PROFILES[next]
                : (next >= 6 && next <= 10 ? 0 : -1);
    }

    public static final class Boot extends BroadcastReceiver {
        public void onReceive(Context c, Intent i) {
            if (Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())
                    && c.getSharedPreferences("dax", 0).getBoolean("on", false)) {
                try {
                    c.startService(new Intent(c, DaxService.class));
                } catch (IllegalStateException e) {
                    Log.w(TAG, "Background start blocked", e);
                }
            }
        }
    }

    public void onCreate() {
        super.onCreate();
        SharedPreferences p = getSharedPreferences("dax", 0);
        mode = p.getInt("mode", 0);
        if (mode < 0 || mode >= PROFILES.length) mode = 0;
        AudioManager am = getSystemService(AudioManager.class);
        am.registerAudioDeviceCallback(deviceCallback, null);
        am.registerAudioPlaybackCallback(playbackCallback, null);
        custom = p.getBoolean("custom", false);
        preset = p.getInt("preset", 0);
        ieqPreset = p.getInt("ieq", 0);
        for (int i = 0; i < 10; i++) gains[i] = p.getInt("band" + i, 0);
        Log.i(TAG, "Service created");
        if (p.getBoolean("on", false)) apply(true, mode);
        syncSessions();
    }

    private final AudioDeviceCallback deviceCallback = new AudioDeviceCallback() {
        public void onAudioDevicesAdded(AudioDeviceInfo[] added) {
            notifyDevice();
        }

        public void onAudioDevicesRemoved(AudioDeviceInfo[] removed) {
            notifyDevice();
        }
    };

    private final AudioManager.AudioPlaybackCallback playbackCallback =
            new AudioManager.AudioPlaybackCallback() {
        public void onPlaybackConfigChanged(List<AudioPlaybackConfiguration> configs) {
            syncSessions();
        }
    };

    private void notifyDevice() {
        // Runs on the main thread only (null handler uses the main looper).
        int n = callbacks.beginBroadcast();
        try {
            for (int i = 0; i < n; i++) {
                try {
                    callbacks.getBroadcastItem(i).EffectServiceConnectDeviceStatusChangeCallback(device());
                } catch (RemoteException ignored) {
                }
            }
        } finally {
            callbacks.finishBroadcast();
        }
    }

    private void release() {
        releaseAllSlots();
        releaseEq();
        if (effect != null) {
            try {
                effect.release();
            } catch (RuntimeException e) {
                Log.w(TAG, "Release", e);
            }
            effect = null;
        }
        active = false;
    }

    private synchronized void apply(boolean on, int next) {
        int profile = profileFor(next);
        if (profile < 0) {
            Log.w(TAG, "Unsupported mode " + next);
            return;
        }
        try {
            if (!on) {
                release();
                status = "Off";
            } else {
                if (effect == null) {
                    effect = AudioEffect.class.getConstructor(UUID.class, UUID.class, int.class, int.class)
                            .newInstance(TYPE, IMPL, 0, 0);
                }
                if (!effect.hasControl() || !IMPL.equals(effect.getDescriptor().uuid)) {
                    throw new IllegalStateException("No Samsung DAX control");
                }
                Method set = AudioEffect.class.getMethod("setParameter", int.class, int.class);
                if ((Integer) set.invoke(effect, 19, 1) < 0
                        || (Integer) set.invoke(effect, 0, profile) < 0
                        || effect.setEnabled(true) != AudioEffect.SUCCESS
                        || !effect.getEnabled()) {
                    throw new IllegalStateException("DAX rejected profile");
                }
                active = true;
                status = "Enabled, Samsung profile " + profile;
            }
            mode = next;
            Log.i(TAG, status);
            syncSessions();
            syncEq();
        } catch (ReflectiveOperationException | RuntimeException e) {
            release();
            status = "DAX error: " + e;
            Log.e(TAG, status, e);
        }
        getSharedPreferences("dax", 0).edit().putBoolean("on", active).putInt("mode", mode).apply();
    }

    private synchronized boolean enabled() {
        try {
            return active && (!sessionSlots.isEmpty()
                    || (effect != null && effect.hasControl() && effect.getEnabled()));
        } catch (RuntimeException e) {
            return false;
        }
    }

    // Custom Music EQ through Android DynamicsProcessing on global session 0.
    // ColorOS Settings provides ten +/-6 dB sliders; undocumented DAX EQ
    // commands are not used. Cutoff frequencies sit at geometric midpoints.
    private final int[] gains = new int[10];
    private boolean custom;
    private int preset;
    private int ieqPreset;
    private static final int[][] IEQ_CURVES = {
        {0, 0, 0, 0, 0, 0, 0, 0, 0, 0},
        {0, 0, 0, 1, 2, 3, 4, 4, 3, 2},
        {2, 1, 0, 0, 0, 0, 1, 1, 2, 1},
        {4, 3, 2, 1, 0, -1, -1, -2, -2, -2},
    };
    private DynamicsProcessing eq;
    private String eqStatus = "Off";
    private static final float[] CUTOFF = {44, 88, 177, 354, 707, 1414, 2828, 5657, 11314, 20000};

    private void releaseEq() {
        if (eq != null) {
            try {
                eq.release();
            } catch (RuntimeException e) {
                Log.w(TAG, "EQ release", e);
            }
            eq = null;
        }
        eqStatus = "Off";
    }

    private static void releaseEffect(AudioEffect fx, String what) {
        if (fx != null) {
            try {
                fx.release();
            } catch (RuntimeException e) {
                Log.w(TAG, what + " release", e);
            }
        }
    }

    private void releaseSlot(SessionSlot slot) {
        releaseEffect(slot.dax, "Session DAX");
        slot.dax = null;
        releaseEffect(slot.eq, "Session EQ");
        slot.eq = null;
    }

    private void releaseAllSlots() {
        for (SessionSlot slot : sessionSlots.values()) releaseSlot(slot);
        sessionSlots.clear();
    }

    // Session ids > 0 that currently play media-like audio. getPlayerState()
    // and getSessionId() are @SystemApi, so they are reached reflectively.
    private Set<Integer> activeMediaSessions() {
        Set<Integer> ids = new HashSet<>();
        try {
            AudioManager am = getSystemService(AudioManager.class);
            for (AudioPlaybackConfiguration c : am.getActivePlaybackConfigurations()) {
                try {
                    int state = (Integer) AudioPlaybackConfiguration.class
                            .getMethod("getPlayerState").invoke(c);
                    if (state != 2) continue; // PLAYER_STATE_STARTED
                    int usage = c.getAudioAttributes().getUsage();
                    if (usage != AudioAttributes.USAGE_MEDIA
                            && usage != AudioAttributes.USAGE_GAME
                            && usage != AudioAttributes.USAGE_UNKNOWN
                            && usage != AudioAttributes.USAGE_ASSISTANT) {
                        continue;
                    }
                    int id = (Integer) AudioPlaybackConfiguration.class
                            .getMethod("getSessionId").invoke(c);
                    if (id > 0) ids.add(id);
                } catch (ReflectiveOperationException | RuntimeException e) {
                    Log.w(TAG, "Session probe failed", e);
                }
            }
        } catch (RuntimeException e) {
            Log.w(TAG, "Playback config query failed", e);
        }
        return ids;
    }

    private synchronized void syncSessions() {
        Set<Integer> want = activeMediaSessions();
        Iterator<Map.Entry<Integer, SessionSlot>> it = sessionSlots.entrySet().iterator();
        while (it.hasNext()) {
            Map.Entry<Integer, SessionSlot> entry = it.next();
            if (!want.contains(entry.getKey())) {
                releaseSlot(entry.getValue());
                it.remove();
            }
        }
        if (active) {
            for (int id : want) {
                SessionSlot slot = sessionSlots.computeIfAbsent(id, k -> new SessionSlot());
                syncSlot(id, slot);
            }
        }
        // Never run session-0 copies alongside per-session copies.
        if (!sessionSlots.isEmpty()) {
            releaseEffect(effect, "Global DAX");
            effect = null;
            releaseEq();
        } else if (active && effect == null) {
            ensureGlobal();
        }
    }

    private void ensureGlobal() {
        try {
            effect = AudioEffect.class.getConstructor(UUID.class, UUID.class, int.class, int.class)
                    .newInstance(TYPE, IMPL, 0, 0);
            Method set = AudioEffect.class.getMethod("setParameter", int.class, int.class);
            int profile = profileFor(mode);
            if ((Integer) set.invoke(effect, 19, 1) < 0
                    || (Integer) set.invoke(effect, 0, profile) < 0
                    || effect.setEnabled(true) != AudioEffect.SUCCESS
                    || !effect.getEnabled()) {
                throw new IllegalStateException("DAX rejected profile");
            }
        } catch (ReflectiveOperationException | RuntimeException e) {
            releaseEffect(effect, "Global DAX");
            effect = null;
            Log.w(TAG, "Session-0 DAX unavailable", e);
        }
    }

    private void syncSlot(int sessionId, SessionSlot slot) {
        try {
            if (slot.dax == null) {
                slot.dax = AudioEffect.class.getConstructor(UUID.class, UUID.class, int.class, int.class)
                        .newInstance(TYPE, IMPL, 0, sessionId);
            }
            if (!slot.dax.hasControl() || !IMPL.equals(slot.dax.getDescriptor().uuid)) {
                throw new IllegalStateException("No Samsung DAX control");
            }
            Method set = AudioEffect.class.getMethod("setParameter", int.class, int.class);
            int profile = profileFor(mode);
            if ((Integer) set.invoke(slot.dax, 19, 1) < 0
                    || (Integer) set.invoke(slot.dax, 0, profile) < 0
                    || slot.dax.setEnabled(true) != AudioEffect.SUCCESS
                    || !slot.dax.getEnabled()) {
                throw new IllegalStateException("DAX rejected profile");
            }
            int[] curve = currentCurve();
            if (curve != null) {
                if (slot.eq == null) {
                    slot.eq = new DynamicsProcessing(0, sessionId, newEqConfig());
                }
                configureEq(slot.eq, curve);
            } else {
                releaseEffect(slot.eq, "Session EQ");
                slot.eq = null;
            }
        } catch (ReflectiveOperationException | RuntimeException e) {
            Log.w(TAG, "Session " + sessionId + " effects failed: " + e);
            releaseSlot(slot);
        }
    }

    private static DynamicsProcessing.Config newEqConfig() {
        return new DynamicsProcessing.Config.Builder(
                DynamicsProcessing.VARIANT_FAVOR_FREQUENCY_RESOLUTION, 2,
                true, 10, false, 0, false, 0, true).build();
    }

    private static void configureEq(DynamicsProcessing target, int[] curve) {
        if (!target.hasControl()) throw new IllegalStateException("EQ control unavailable");
        int peak = 0;
        for (int gain : curve) peak = Math.max(peak, gain);
        DynamicsProcessing.Eq stage = new DynamicsProcessing.Eq(true, true, 10);
        for (int i = 0; i < 10; i++) {
            stage.setBand(i, new DynamicsProcessing.EqBand(true, CUTOFF[i], curve[i]));
        }
        target.setPreEqAllChannelsTo(stage);
        target.setLimiterAllChannelsTo(new DynamicsProcessing.Limiter(
                true, true, 0, 1f, 50f, 10f, -0.5f, 0f));
        target.setInputGainAllChannelsTo(-Math.max(0, peak) * 0.35f);
        if (target.setEnabled(true) != AudioEffect.SUCCESS || !target.getEnabled()) {
            throw new IllegalStateException("EQ rejected");
        }
    }

    private int[] currentCurve() {
        int[] curve;
        if (custom) {
            curve = gains;
        } else if (ieqPreset > 0 && ieqPreset < IEQ_CURVES.length) {
            curve = IEQ_CURVES[ieqPreset];
        } else {
            return null;
        }
        for (int gain : curve) {
            if (gain != 0) return curve;
        }
        return null; // flat: nothing to process
    }

    private void syncEq() {
        int[] curve = currentCurve();
        if (!enabled() || curve == null) {
            if (curve == null && enabled()) {
                for (SessionSlot slot : sessionSlots.values()) {
                    releaseEffect(slot.eq, "Session EQ");
                    slot.eq = null;
                }
                releaseEq();
                eqStatus = "Flat";
            } else {
                for (SessionSlot slot : sessionSlots.values()) {
                    releaseEffect(slot.eq, "Session EQ");
                    slot.eq = null;
                }
                releaseEq();
            }
            return;
        }
        try {
            if (sessionSlots.isEmpty()) {
                if (eq == null) eq = new DynamicsProcessing(0, 0, newEqConfig());
                configureEq(eq, curve);
            } else {
                for (Map.Entry<Integer, SessionSlot> entry : sessionSlots.entrySet()) {
                    SessionSlot slot = entry.getValue();
                    if (slot.eq == null) {
                        slot.eq = new DynamicsProcessing(0, entry.getKey(), newEqConfig());
                    }
                    configureEq(slot.eq, curve);
                }
            }
            eqStatus = (custom ? "Custom " : "IEQ " + ieqPreset + " ")
                    + Arrays.toString(curve);
            Log.i(TAG, eqStatus);
        } catch (RuntimeException e) {
            releaseEq();
            eqStatus = "EQ error: " + e;
            Log.w(TAG, eqStatus, e);
        }
    }

    private synchronized void saveEq(boolean selected, int[] values, int selectedPreset) {
        if (values != null && values.length != 10) return;
        if (values != null) {
            for (int i = 0; i < 10; i++) {
                gains[i] = Math.max(-6, Math.min(6, values[i]));
            }
        }
        custom = selected;
        preset = selectedPreset;
        SharedPreferences.Editor edit = getSharedPreferences("dax", 0).edit()
                .putBoolean("custom", custom).putInt("preset", preset);
        for (int i = 0; i < 10; i++) edit.putInt("band" + i, gains[i]);
        edit.apply();
        syncEq();
    }

    private int device() {
        AudioManager am = getSystemService(AudioManager.class);
        return am.isBluetoothA2dpOn() ? 2 : am.isWiredHeadsetOn() ? 4 : 1;
    }

    private final IOplusEffectService.Stub api = new IOplusEffectService.Stub() {
        public boolean onTransact(int code, Parcel data, Parcel reply, int flags) throws RemoteException {
            if (code >= IBinder.FIRST_CALL_TRANSACTION && code <= IBinder.LAST_CALL_TRANSACTION
                    && Binder.getCallingUid() != Process.SYSTEM_UID) {
                throw new SecurityException("Settings only");
            }
            return super.onTransact(code, data, reply, flags);
        }

        public void setEnabled(boolean on) {
            synchronized (DaxService.this) {
                apply(on, mode);
            }
        }

        public boolean getEnabled() {
            return enabled();
        }

        public void setEffectCategory(int next) {
            synchronized (DaxService.this) {
                apply(enabled(), next);
            }
        }

        public int getEffectCategory() {
            synchronized (DaxService.this) {
                return mode;
            }
        }

        public String getParameters(String key) {
            if (key == null) return "";
            switch (key) {
                case "dolby_get_device_status":
                    return Integer.toString(device());
                case "dolby_get_dolby_state":
                    return "dolby_state_" + (enabled() ? 1 : 0);
                case "dolby_get_dolby_profile":
                    return "dolby_profile_" + getEffectCategory();
                case "dolby_geq_on_off":
                    return Boolean.toString(custom);
                default:
                    return "";
            }
        }

        public void registerCallback(IEffectServiceCallback cb) {
            if (cb != null) callbacks.register(cb);
        }

        public void unRegisterCallback(IEffectServiceCallback cb) {
            if (cb != null) callbacks.unregister(cb);
        }

        public boolean isBtDeviceSupported(String name) {
            return true;
        }

        // One shared ten-band custom EQ through Android DynamicsProcessing.
        public int[] getMusicGeqBandGains() {
            synchronized (DaxService.this) {
                return gains.clone();
            }
        }

        public int[] getCustomGeqBandGains(boolean h) {
            synchronized (DaxService.this) {
                return gains.clone();
            }
        }

        public int getCustomPresetEQType(boolean h) {
            synchronized (DaxService.this) {
                return preset;
            }
        }

        public int getMusicIeqPreset() {
            synchronized (DaxService.this) {
                return ieqPreset;
            }
        }

        public void setMusicIeqPreset(int value) {
            synchronized (DaxService.this) {
                ieqPreset = Math.max(0, Math.min(IEQ_CURVES.length - 1, value));
                // Picking a named preset replaces the custom curve.
                if (value > 0) custom = false;
                SharedPreferences.Editor edit = getSharedPreferences("dax", 0).edit()
                        .putInt("ieq", ieqPreset).putBoolean("custom", custom);
                edit.apply();
                syncEq();
            }
        }

        public void setMusicGeqBandGains(int[] values) {
            saveEq(true, values, 0);
        }

        public void setCustomGeqBandGains(int[] values, boolean h, int selectedPreset) {
            saveEq(true, values, selectedPreset);
        }

        public void setParameter(String key, String value) {
            if ("dolby_geq_on_off".equals(key)) {
                saveEq(Boolean.parseBoolean(value), null, preset);
            }
        }
    };

    public IBinder onBind(Intent intent) {
        return api;
    }

    public int onStartCommand(Intent i, int flags, int id) {
        return START_STICKY;
    }

    protected synchronized void dump(FileDescriptor fd, PrintWriter w, String[] args) {
        w.println("A52sDax: " + status + " enabled=" + enabled() + " ColorOS mode=" + mode);
        w.println("EQ: " + eqStatus + " custom=" + custom + " ieq=" + ieqPreset);
        w.println("Sessions: " + sessionSlots.keySet());
    }

    public synchronized void onDestroy() {
        callbacks.kill();
        AudioManager am = getSystemService(AudioManager.class);
        am.unregisterAudioDeviceCallback(deviceCallback);
        am.unregisterAudioPlaybackCallback(playbackCallback);
        release();
        super.onDestroy();
    }
}
