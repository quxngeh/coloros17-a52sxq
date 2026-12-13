.class final Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;
.super Ljava/lang/Thread;
.source "A52sxqFodWake.java"


# static fields
.field private static final TAG:Ljava/lang/String; = "A52sxqFodWake"

.field private static final WAKE_REASON_BIOMETRIC:I = 0x11


# instance fields
.field private final bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

.field private client:Ljava/lang/Object;

.field private final context:Landroid/content/Context;

.field private dispatched:Z

.field private volatile generation:I

.field private final handler:Landroid/os/Handler;

.field private started:J


# direct methods
.method constructor <init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;Landroid/content/Context;Landroid/os/Handler;)V
    .locals 1

    .line 40
    const-string v0, "A52sxqFodWake"

    invoke-direct {p0, v0}, Ljava/lang/Thread;-><init>(Ljava/lang/String;)V

    .line 41
    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    .line 42
    iput-object p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->context:Landroid/content/Context;

    .line 43
    iput-object p3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->handler:Landroid/os/Handler;

    .line 44
    return-void
.end method

.method private abortTouch()V
    .locals 3

    .line 104
    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->dispatched:Z

    const/4 v1, 0x0

    if-eqz v0, :cond_1

    invoke-direct {p0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->claim(Z)Z

    move-result v0

    if-eqz v0, :cond_1

    .line 105
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->client:Ljava/lang/Object;

    iget-object v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-virtual {v2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->keyguardClient()Ljava/lang/Object;

    move-result-object v2

    if-ne v0, v2, :cond_0

    .line 106
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->forceCleanup()V

    goto :goto_0

    .line 108
    :cond_0
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->cleanupLostFodClient()V

    .line 111
    :cond_1
    :goto_0
    const/4 v0, 0x0

    iput-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->client:Ljava/lang/Object;

    .line 112
    iput-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->dispatched:Z

    .line 113
    return-void
.end method

.method private claim(Z)Z
    .locals 2

    .line 98
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    monitor-enter v0

    .line 99
    :try_start_0
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-virtual {v1, p1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->claimFodTouch(Z)Z

    move-result p1

    monitor-exit v0

    return p1

    .line 100
    :catchall_0
    move-exception p1

    monitor-exit v0
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    throw p1
.end method

.method private finish()V
    .locals 4

    .line 116
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->client:Ljava/lang/Object;

    .line 117
    const/4 v1, 0x0

    iput-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->client:Ljava/lang/Object;

    .line 118
    iget-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->dispatched:Z

    if-eqz v1, :cond_2

    .line 119
    const/4 v1, 0x0

    iput-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->dispatched:Z

    .line 122
    invoke-direct {p0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->claim(Z)Z

    move-result v2

    if-nez v2, :cond_0

    return-void

    .line 123
    :cond_0
    iget-object v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-virtual {v2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->keyguardClient()Ljava/lang/Object;

    move-result-object v2

    .line 127
    iget-object v3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    .line 123
    if-ne v0, v2, :cond_1

    .line 124
    invoke-virtual {v3, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->dispatchFodTouch(Z)V

    goto :goto_0

    .line 127
    :cond_1
    invoke-virtual {v3}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->cleanupLostFodClient()V

    .line 130
    :cond_2
    :goto_0
    return-void
.end method

.method private handle(IZJ)V
    .locals 5

    .line 134
    const-string v0, "A52sxqFodWake"

    if-nez p2, :cond_0

    .line 135
    :try_start_0
    invoke-direct {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->finish()V

    .line 136
    return-void

    .line 138
    :cond_0
    iget p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->generation:I

    if-ne p1, p2, :cond_6

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v1

    sub-long/2addr v1, p3

    const-wide/16 v3, 0xfa

    cmp-long p2, v1, v3

    if-gtz p2, :cond_6

    iget-object p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->client:Ljava/lang/Object;

    if-eqz p2, :cond_1

    goto :goto_2

    .line 142
    :cond_1
    iget-object p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->context:Landroid/content/Context;

    const-class v1, Landroid/os/PowerManager;

    invoke-virtual {p2, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object p2

    check-cast p2, Landroid/os/PowerManager;

    .line 143
    invoke-virtual {p2}, Landroid/os/PowerManager;->isInteractive()Z

    move-result v1

    if-nez v1, :cond_5

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->context:Landroid/content/Context;

    const-class v2, Landroid/app/KeyguardManager;

    .line 144
    invoke-virtual {v1, v2}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v1

    check-cast v1, Landroid/app/KeyguardManager;

    invoke-virtual {v1}, Landroid/app/KeyguardManager;->isKeyguardLocked()Z

    move-result v1

    if-nez v1, :cond_2

    goto :goto_1

    .line 147
    :cond_2
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-virtual {v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->keyguardClient()Ljava/lang/Object;

    move-result-object v1

    .line 148
    if-eqz v1, :cond_4

    iget-object v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->context:Landroid/content/Context;

    invoke-virtual {v2}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v2

    const-string v3, "oplus_customize_fingerprint_unlock_switch"

    const/4 v4, 0x0

    invoke-static {v2, v3, v4}, Landroid/provider/Settings$Secure;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v2

    const/4 v3, 0x1

    if-eq v2, v3, :cond_3

    goto :goto_0

    .line 152
    :cond_3
    iput-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->client:Ljava/lang/Object;

    .line 153
    iput-wide p3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->started:J

    .line 154
    const-string p3, "Samsung FOD press: wake keyguard"

    invoke-static {v0, p3}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I

    .line 155
    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide p3

    const-string v1, "a52sxq:fod"

    const/16 v2, 0x11

    invoke-virtual {p2, p3, p4, v2, v1}, Landroid/os/PowerManager;->wakeUp(JILjava/lang/String;)V

    .line 156
    iget-object p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->handler:Landroid/os/Handler;

    new-instance p3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$0;

    invoke-direct {p3, p0, p1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$0;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;I)V

    const-wide/16 v1, 0x1e

    invoke-virtual {p2, p3, v1, v2}, Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z
    :try_end_0
    .catch Ljava/lang/RuntimeException; {:try_start_0 .. :try_end_0} :catch_0

    .line 160
    goto :goto_3

    .line 150
    :cond_4
    :goto_0
    return-void

    .line 145
    :cond_5
    :goto_1
    return-void

    .line 140
    :cond_6
    :goto_2
    return-void

    .line 157
    :catch_0
    move-exception p1

    .line 158
    invoke-direct {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->abortTouch()V

    .line 159
    const-string p2, "FOD wake failed"

    invoke-static {v0, p2, p1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 161
    :goto_3
    return-void
.end method

.method private static pollOnce([Landroid/system/StructPollfd;)V
    .locals 3
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Landroid/system/ErrnoException;
        }
    .end annotation

    .line 87
    nop

    :goto_0
    const/4 v0, -0x1

    :try_start_0
    invoke-static {p0, v0}, Landroid/system/Os;->poll([Landroid/system/StructPollfd;I)I
    :try_end_0
    .catch Landroid/system/ErrnoException; {:try_start_0 .. :try_end_0} :catch_0

    .line 88
    return-void

    .line 89
    :catch_0
    move-exception v0

    .line 90
    iget v1, v0, Landroid/system/ErrnoException;->errno:I

    sget v2, Landroid/system/OsConstants;->EINTR:I

    if-ne v1, v2, :cond_0

    .line 93
    goto :goto_0

    .line 91
    :cond_0
    throw v0
.end method

.method private settle(I)V
    .locals 4

    .line 165
    :try_start_0
    iget v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->generation:I

    if-ne p1, v0, :cond_6

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->client:Ljava/lang/Object;

    if-nez v0, :cond_0

    goto/16 :goto_2

    .line 168
    :cond_0
    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v0

    iget-wide v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->started:J

    sub-long/2addr v0, v2

    .line 169
    iget-object v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->client:Ljava/lang/Object;

    iget-object v3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-virtual {v3}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->keyguardClient()Ljava/lang/Object;

    move-result-object v3

    if-ne v2, v3, :cond_5

    const-wide/16 v2, 0x28a

    cmp-long v0, v0, v2

    if-ltz v0, :cond_1

    goto :goto_1

    .line 173
    :cond_1
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->context:Landroid/content/Context;

    const-class v1, Landroid/hardware/display/DisplayManager;

    invoke-virtual {v0, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/hardware/display/DisplayManager;

    .line 174
    const/4 v1, 0x0

    invoke-virtual {v0, v1}, Landroid/hardware/display/DisplayManager;->getDisplay(I)Landroid/view/Display;

    move-result-object v0

    .line 175
    if-eqz v0, :cond_4

    invoke-virtual {v0}, Landroid/view/Display;->getState()I

    move-result v0

    const/4 v1, 0x2

    if-ne v0, v1, :cond_4

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->context:Landroid/content/Context;

    const-class v1, Landroid/os/PowerManager;

    .line 176
    invoke-virtual {v0, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/os/PowerManager;

    invoke-virtual {v0}, Landroid/os/PowerManager;->isInteractive()Z

    move-result v0

    if-eqz v0, :cond_4

    .line 177
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->context:Landroid/content/Context;

    const-class v1, Landroid/app/KeyguardManager;

    invoke-virtual {v0, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/app/KeyguardManager;

    invoke-virtual {v0}, Landroid/app/KeyguardManager;->isKeyguardLocked()Z

    move-result v0

    if-eqz v0, :cond_3

    .line 178
    const/4 v0, 0x1

    invoke-direct {p0, v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->claim(Z)Z

    move-result v1

    if-nez v1, :cond_2

    .line 179
    const/4 p1, 0x0

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->client:Ljava/lang/Object;

    .line 180
    return-void

    .line 182
    :cond_2
    iput-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->dispatched:Z

    .line 183
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->bridge:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-virtual {v1, v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->dispatchFodTouch(Z)V

    .line 184
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->handler:Landroid/os/Handler;

    new-instance v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$1;

    invoke-direct {v1, p0, p1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$1;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;I)V

    const-wide/16 v2, 0x4b0

    invoke-virtual {v0, v1, v2, v3}, Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z

    goto :goto_0

    .line 190
    :cond_3
    invoke-direct {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->finish()V

    goto :goto_0

    .line 193
    :cond_4
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->handler:Landroid/os/Handler;

    new-instance v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$2;

    invoke-direct {v1, p0, p1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$2;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;I)V

    const-wide/16 v2, 0x14

    invoke-virtual {v0, v1, v2, v3}, Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z

    .line 198
    :goto_0
    goto :goto_3

    .line 170
    :cond_5
    :goto_1
    invoke-direct {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->finish()V
    :try_end_0
    .catch Ljava/lang/RuntimeException; {:try_start_0 .. :try_end_0} :catch_0

    .line 171
    return-void

    .line 166
    :cond_6
    :goto_2
    return-void

    .line 195
    :catch_0
    move-exception p1

    .line 196
    invoke-direct {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->abortTouch()V

    .line 197
    const-string v0, "A52sxqFodWake"

    const-string v1, "FOD dispatch failed"

    invoke-static {v0, v1, p1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 199
    :goto_3
    return-void
.end method


# virtual methods
.method synthetic lambda$handle$0$com-android-server-biometrics-sensors-fingerprint-aidl-A52sxqFodWake(I)V
    .locals 0

    .line 156
    invoke-direct {p0, p1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->settle(I)V

    return-void
.end method

.method synthetic lambda$run$0$com-android-server-biometrics-sensors-fingerprint-aidl-A52sxqFodWake(IIJ)V
    .locals 1

    .line 76
    const/16 v0, 0x31

    if-ne p2, v0, :cond_0

    const/4 p2, 0x1

    goto :goto_0

    :cond_0
    const/4 p2, 0x0

    :goto_0
    invoke-direct {p0, p1, p2, p3, p4}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->handle(IZJ)V

    return-void
.end method

.method synthetic lambda$run$1$com-android-server-biometrics-sensors-fingerprint-aidl-A52sxqFodWake()V
    .locals 4

    .line 81
    iget v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->generation:I

    const/4 v1, 0x0

    const-wide/16 v2, 0x0

    invoke-direct {p0, v0, v1, v2, v3}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->handle(IZJ)V

    return-void
.end method

.method synthetic lambda$settle$0$com-android-server-biometrics-sensors-fingerprint-aidl-A52sxqFodWake(I)V
    .locals 3

    .line 185
    iget v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->generation:I

    if-ne p1, v0, :cond_0

    .line 186
    const/4 v0, 0x0

    const-wide/16 v1, 0x0

    invoke-direct {p0, p1, v0, v1, v2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->handle(IZJ)V

    .line 188
    :cond_0
    return-void
.end method

.method synthetic lambda$settle$1$com-android-server-biometrics-sensors-fingerprint-aidl-A52sxqFodWake(I)V
    .locals 0

    .line 193
    invoke-direct {p0, p1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->settle(I)V

    return-void
.end method

.method public run()V
    .locals 14

    .line 48
    :try_start_0
    new-instance v1, Ljava/io/FileInputStream;

    const-string v0, "/sys/class/sec/tsp/input/fod_pressed"

    invoke-direct {v1, v0}, Ljava/io/FileInputStream;-><init>(Ljava/lang/String;)V
    :try_end_0
    .catch Ljava/lang/Exception; {:try_start_0 .. :try_end_0} :catch_0

    .line 50
    :try_start_1
    new-instance v0, Landroid/system/StructPollfd;

    invoke-direct {v0}, Landroid/system/StructPollfd;-><init>()V

    .line 51
    invoke-virtual {v1}, Ljava/io/FileInputStream;->getFD()Ljava/io/FileDescriptor;

    move-result-object v2

    iput-object v2, v0, Landroid/system/StructPollfd;->fd:Ljava/io/FileDescriptor;

    .line 52
    sget v2, Landroid/system/OsConstants;->POLLPRI:I

    int-to-short v2, v2

    iput-short v2, v0, Landroid/system/StructPollfd;->events:S

    .line 53
    const/4 v2, 0x1

    new-array v3, v2, [Landroid/system/StructPollfd;

    const/4 v4, 0x0

    aput-object v0, v3, v4

    .line 55
    const/16 v5, 0x10

    new-array v5, v5, [B

    .line 56
    invoke-virtual {v1, v5}, Ljava/io/FileInputStream;->read([B)I

    move-result v6

    const/4 v7, -0x1

    if-lez v6, :cond_0

    aget-byte v6, v5, v4

    goto :goto_0

    :cond_0
    move v6, v7

    .line 58
    :goto_0
    invoke-static {v3}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->pollOnce([Landroid/system/StructPollfd;)V

    .line 59
    iget-short v8, v0, Landroid/system/StructPollfd;->revents:S

    sget v9, Landroid/system/OsConstants;->POLLPRI:I

    and-int/2addr v8, v9

    if-nez v8, :cond_1

    .line 60
    goto :goto_2

    .line 62
    :cond_1
    iget-object v8, v0, Landroid/system/StructPollfd;->fd:Ljava/io/FileDescriptor;

    sget v9, Landroid/system/OsConstants;->SEEK_SET:I

    const-wide/16 v10, 0x0

    invoke-static {v8, v10, v11, v9}, Landroid/system/Os;->lseek(Ljava/io/FileDescriptor;JI)J

    .line 63
    invoke-virtual {v1, v5}, Ljava/io/FileInputStream;->read([B)I

    move-result v8

    if-lez v8, :cond_2

    aget-byte v8, v5, v4
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    move v11, v8

    goto :goto_1

    :cond_2
    move v11, v7

    .line 64
    :goto_1
    const/16 v8, 0x31

    if-eq v11, v8, :cond_3

    const/16 v8, 0x30

    if-eq v11, v8, :cond_3

    .line 65
    nop

    .line 78
    :goto_2
    :try_start_2
    invoke-virtual {v1}, Ljava/io/FileInputStream;->close()V
    :try_end_2
    .catch Ljava/lang/Exception; {:try_start_2 .. :try_end_2} :catch_0

    .line 80
    goto :goto_4

    .line 70
    :cond_3
    if-ne v11, v6, :cond_4

    .line 71
    goto :goto_0

    .line 73
    :cond_4
    nop

    .line 74
    :try_start_3
    iget v6, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->generation:I

    add-int/lit8 v10, v6, 0x1

    iput v10, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->generation:I

    .line 75
    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v12

    .line 76
    iget-object v6, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->handler:Landroid/os/Handler;

    new-instance v8, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$3;

    move-object v9, p0

    invoke-direct/range {v8 .. v13}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$3;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;IIJ)V

    invoke-virtual {v6, v8}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_0

    .line 77
    move v6, v11

    goto :goto_0

    .line 48
    :catchall_0
    move-exception v0

    move-object v2, v0

    :try_start_4
    invoke-virtual {v1}, Ljava/io/FileInputStream;->close()V
    :try_end_4
    .catchall {:try_start_4 .. :try_end_4} :catchall_1

    goto :goto_3

    :catchall_1
    move-exception v0

    :try_start_5
    invoke-virtual {v2, v0}, Ljava/lang/Throwable;->addSuppressed(Ljava/lang/Throwable;)V

    :goto_3
    throw v2
    :try_end_5
    .catch Ljava/lang/Exception; {:try_start_5 .. :try_end_5} :catch_0

    .line 78
    :catch_0
    move-exception v0

    .line 79
    const-string v1, "A52sxqFodWake"

    const-string v2, "FOD gesture source unavailable"

    invoke-static {v1, v2, v0}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 81
    :goto_4
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;->handler:Landroid/os/Handler;

    new-instance v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$4;

    invoke-direct {v1, p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake$4;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqFodWake;)V

    invoke-virtual {v0, v1}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    .line 82
    return-void
.end method
