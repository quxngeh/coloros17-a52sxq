package android.os;

/**
 * Compile-time stub for the hidden PowerManager#wakeUp(long, int, String)
 * overload. Never installed; only shadows the public android.jar class so
 * javac accepts the system_server-only API surface.
 */
public final class PowerManager {
    public boolean isInteractive() {
        return false;
    }

    public void wakeUp(long time, int reason, String details) {
    }
}
