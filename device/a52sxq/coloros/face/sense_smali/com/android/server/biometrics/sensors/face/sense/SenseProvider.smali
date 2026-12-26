.class public Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;
.super Ljava/lang/Object;
.implements Lcom/android/server/biometrics/sensors/face/IServiceProviderWrapper;
.source "SenseProvider.java"

# interfaces
.implements Lcom/android/server/biometrics/sensors/face/ServiceProvider;


# static fields
.field public static sSystemClock:Ljava/time/Clock;


# instance fields
.field public mAuthenticationStatsCollector:Lcom/android/server/biometrics/AuthenticationStatsCollector;

.field public final mAuthenticatorIds:Ljava/util/Map;

.field public final mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

.field public final mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

.field public final mContext:Landroid/content/Context;

.field public mCurrentUserId:I

.field public mDaemon:Landroid/hardware/biometrics/face/V1_0/IBiometricsFace;

.field public mGeneratedChallengeCache:Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;

.field public final mGeneratedChallengeCount:Ljava/util/List;

.field public final mHalResultController:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;

.field public final mHandler:Landroid/os/Handler;

.field public mIsBinding:Z

.field public final mLockoutTracker:Lcom/android/server/biometrics/sensors/face/LockoutHalImpl;

.field public final mRequestCounter:Ljava/util/concurrent/atomic/AtomicLong;

.field public final mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

.field public final mSensorId:I

.field public final mSensorProperties:Landroid/hardware/face/FaceSensorPropertiesInternal;

.field public mServices:Landroid/util/SparseArray;

.field public mTestHalEnabled:Z

.field public final mUsageStats:Lcom/android/server/biometrics/sensors/face/UsageStats;

.field public final mUserSwitchObserver:Landroid/app/UserSwitchObserver;


# direct methods
.method public static synthetic $r8$lambda$32bPXy9VmGqq0vDV9XorD7rcog0(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/hardware/face/IFaceServiceReceiver;ILandroid/os/IBinder;Ljava/lang/String;)V
    .locals 0

    .line 0
    invoke-virtual/range {p0 .. p5}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleGenerateChallenge$3(ILandroid/hardware/face/IFaceServiceReceiver;ILandroid/os/IBinder;Ljava/lang/String;)V

    return-void
.end method

.method public static synthetic $r8$lambda$4eqSy108-uYHCIwc--Eh7qAaIsU(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)V
    .locals 0

    .line 0
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$new$0()V

    return-void
.end method

.method public static synthetic $r8$lambda$4gDe2sUHWraHZNG248kmcu85my8(JLjava/lang/Long;)Z
    .locals 2

    .line 484
    invoke-virtual {p2}, Ljava/lang/Long;->longValue()J

    move-result-wide v0

    sub-long/2addr p0, v0

    const-wide/32 v0, 0x927c0

    cmp-long p0, p0, v0

    if-lez p0, :cond_0

    const/4 p0, 0x1

    return p0

    :cond_0
    const/4 p0, 0x0

    return p0
.end method

.method public static synthetic $r8$lambda$5sVnU0IbPbMEEGEyUsFqc1WqBsY(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)Lvendor/aospa/biometrics/face/ISenseService;
    .locals 0

    .line 0
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$getLazyDaemonForUser$17(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object p0

    return-object p0
.end method

.method public static synthetic $r8$lambda$931NNrfRgg7SD75LqSLNTTSh2xg(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$startPreparedClient$15(I)V

    return-void
.end method

.method public static synthetic $r8$lambda$CIBkMppVmhSqabDu5DRE-lyHBbo(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;Ljava/lang/String;)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1, p2, p3, p4}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleRemoveAll$10(ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;Ljava/lang/String;)V

    return-void
.end method

.method public static synthetic $r8$lambda$FMwCKq-EyMJ1EhbSafQkAzkXqQQ(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;II[B)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1, p2, p3}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleResetLockout$11(II[B)V

    return-void
.end method

.method public static synthetic $r8$lambda$L2oPTjfkuqbi8eKoWgpUFthclGA(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Lcom/android/server/biometrics/AuthenticationStatsCollector;)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$new$1(Lcom/android/server/biometrics/AuthenticationStatsCollector;)V

    return-void
.end method

.method public static synthetic $r8$lambda$WCZVGbab-4U3aw_2HlojbWDjq8w(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;ILandroid/os/IBinder;Ljava/lang/String;I)V
    .locals 0

    .line 0
    invoke-virtual/range {p0 .. p6}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleGetFeature$13(ILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;ILandroid/os/IBinder;Ljava/lang/String;I)V

    return-void
.end method

.method public static synthetic $r8$lambda$XXfbT8p5eNcqj5pvGgKbp0zoK6I(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Landroid/os/IBinder;J)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1, p2, p3}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$cancelAuthentication$8(Landroid/os/IBinder;J)V

    return-void
.end method

.method public static synthetic $r8$lambda$dBK3ev9Pgk53bX84fivFIbeL504(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Landroid/hardware/face/FaceAuthenticateOptions;Landroid/os/IBinder;JLcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;JZIIZ)V
    .locals 0

    .line 0
    invoke-virtual/range {p0 .. p11}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleAuthenticate$7(Landroid/hardware/face/FaceAuthenticateOptions;Landroid/os/IBinder;JLcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;JZIIZ)V

    return-void
.end method

.method public static synthetic $r8$lambda$kBSHHv26uKsKoPJSwixkv86f5Wo(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Landroid/os/IBinder;J)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1, p2, p3}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$cancelEnrollment$6(Landroid/os/IBinder;J)V

    return-void
.end method

.method public static synthetic $r8$lambda$nvIhbCJWidqjuCGN8RH7PWR1zys(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1, p2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleInternalCleanup$14(ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public static synthetic $r8$lambda$qkvX65hnp4TKh0aVZfD2gNK_De0(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/os/IBinder;Ljava/lang/String;)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1, p2, p3}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleRevokeChallenge$4(ILandroid/os/IBinder;Ljava/lang/String;)V

    return-void
.end method

.method public static synthetic $r8$lambda$s1OdY1uIYIMz9Y0B2jB3bjcJC6M(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;IILandroid/os/IBinder;Landroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;IZ[B)V
    .locals 0

    .line 0
    invoke-virtual/range {p0 .. p8}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleSetFeature$12(IILandroid/os/IBinder;Landroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;IZ[B)V

    return-void
.end method

.method public static synthetic $r8$lambda$sTXvPpRJetIpvLPMGLv6Hnr5XOA(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;[BLjava/lang/String;J[ILandroid/view/Surface;)V
    .locals 0

    .line 0
    invoke-virtual/range {p0 .. p9}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleEnroll$5(ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;[BLjava/lang/String;J[ILandroid/view/Surface;)V

    return-void
.end method

.method public static synthetic $r8$lambda$zJ8PHbOu3lfKmsza2zTfWCeFzuY(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;ILjava/lang/String;)V
    .locals 0

    .line 0
    invoke-virtual/range {p0 .. p5}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->lambda$scheduleRemove$9(ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;ILjava/lang/String;)V

    return-void
.end method

.method public static bridge synthetic -$$Nest$fgetmBiometricStateCallback(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Lcom/android/server/biometrics/sensors/BiometricStateCallback;
    .locals 0

    .line 0
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    return-object p0
.end method

.method public static bridge synthetic -$$Nest$fgetmContext(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Landroid/content/Context;
    .locals 0

    .line 0
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    return-object p0
.end method

.method public static bridge synthetic -$$Nest$fgetmCurrentUserId(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)I
    .locals 0

    .line 0
    iget p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mCurrentUserId:I

    return p0
.end method

.method public static bridge synthetic -$$Nest$fgetmHalResultController(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;
    .locals 0

    .line 0
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHalResultController:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;

    return-object p0
.end method

.method public static bridge synthetic -$$Nest$fgetmHandler(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Landroid/os/Handler;
    .locals 0

    .line 0
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    return-object p0
.end method

.method public static bridge synthetic -$$Nest$fgetmScheduler(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Lcom/android/server/biometrics/sensors/BiometricScheduler;
    .locals 0

    .line 0
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    return-object p0
.end method

.method public static bridge synthetic -$$Nest$fgetmSensorId(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)I
    .locals 0

    .line 0
    iget p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    return p0
.end method

.method public static bridge synthetic -$$Nest$fputmCurrentUserId(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)V
    .locals 0

    .line 0
    iput p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mCurrentUserId:I

    return-void
.end method

.method public static bridge synthetic -$$Nest$fputmIsBinding(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Z)V
    .locals 0

    .line 0
    iput-boolean p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mIsBinding:Z

    return-void
.end method

.method public static bridge synthetic -$$Nest$mgetDaemon(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Lvendor/aospa/biometrics/face/ISenseService;
    .locals 0

    .line 0
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon()Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object p0

    return-object p0
.end method

.method public static bridge synthetic -$$Nest$mscheduleInternalCleanup(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1, p2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleInternalCleanup(ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public static bridge synthetic -$$Nest$mscheduleUpdateActiveUserWithoutHandler(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)V
    .locals 0

    .line 0
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    return-void
.end method

.method static constructor <clinit>()V
    .locals 1

    .line 117
    invoke-static {}, Ljava/time/Clock;->systemUTC()Ljava/time/Clock;

    move-result-object v0

    sput-object v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->sSystemClock:Ljava/time/Clock;

    return-void
.end method

.method public constructor <init>(Landroid/content/Context;Lcom/android/server/biometrics/sensors/BiometricStateCallback;Landroid/hardware/face/FaceSensorPropertiesInternal;Lcom/android/server/biometrics/sensors/LockoutResetDispatcher;)V
    .locals 6

    .line 391
    new-instance v5, Lcom/android/server/biometrics/sensors/BiometricScheduler;

    const/4 v0, 0x0

    const/4 v1, 0x0

    invoke-direct {v5, v0, v1}, Lcom/android/server/biometrics/sensors/BiometricScheduler;-><init>(ILcom/android/server/biometrics/sensors/fingerprint/GestureAvailabilityDispatcher;)V

    move-object v0, p0

    move-object v1, p1

    move-object v2, p2

    move-object v3, p3

    move-object v4, p4

    invoke-direct/range {v0 .. v5}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;-><init>(Landroid/content/Context;Lcom/android/server/biometrics/sensors/BiometricStateCallback;Landroid/hardware/face/FaceSensorPropertiesInternal;Lcom/android/server/biometrics/sensors/LockoutResetDispatcher;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V

    return-void
.end method

.method public constructor <init>(Landroid/content/Context;Lcom/android/server/biometrics/sensors/BiometricStateCallback;Landroid/hardware/face/FaceSensorPropertiesInternal;Lcom/android/server/biometrics/sensors/LockoutResetDispatcher;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V
    .locals 9

    .line 353
    const-string v0, "SenseProvider"

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    .line 136
    new-instance v1, Ljava/util/concurrent/atomic/AtomicLong;

    const-wide/16 v2, 0x0

    invoke-direct {v1, v2, v3}, Ljava/util/concurrent/atomic/AtomicLong;-><init>(J)V

    iput-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mRequestCounter:Ljava/util/concurrent/atomic/AtomicLong;

    const/16 v1, -0x2710

    .line 137
    iput v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mCurrentUserId:I

    .line 139
    new-instance v1, Ljava/util/ArrayList;

    invoke-direct {v1}, Ljava/util/ArrayList;-><init>()V

    iput-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCount:Ljava/util/List;

    const/4 v1, 0x0

    .line 140
    iput-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCache:Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;

    .line 142
    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$1;

    invoke-direct {v1, p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$1;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)V

    iput-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mUserSwitchObserver:Landroid/app/UserSwitchObserver;

    .line 354
    new-instance v2, Landroid/util/SparseArray;

    invoke-direct {v2}, Landroid/util/SparseArray;-><init>()V

    iput-object v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mServices:Landroid/util/SparseArray;

    const/4 v2, 0x0

    .line 355
    iput-boolean v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mIsBinding:Z

    .line 356
    iput-object p3, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorProperties:Landroid/hardware/face/FaceSensorPropertiesInternal;

    .line 357
    iput-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 358
    iput-object p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    .line 359
    iget p2, p3, Landroid/hardware/face/FaceSensorPropertiesInternal;->sensorId:I

    iput p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    .line 360
    iput-object p5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    .line 361
    new-instance v5, Landroid/os/Handler;

    invoke-static {}, Landroid/os/Looper;->getMainLooper()Landroid/os/Looper;

    move-result-object p2

    invoke-direct {v5, p2}, Landroid/os/Handler;-><init>(Landroid/os/Looper;)V

    iput-object v5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    .line 362
    invoke-static {p1}, Lcom/android/server/biometrics/log/BiometricContext;->getInstance(Landroid/content/Context;)Lcom/android/server/biometrics/log/BiometricContext;

    move-result-object p2

    iput-object p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    .line 363
    new-instance p2, Lcom/android/server/biometrics/sensors/face/UsageStats;

    invoke-direct {p2, p1}, Lcom/android/server/biometrics/sensors/face/UsageStats;-><init>(Landroid/content/Context;)V

    iput-object p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mUsageStats:Lcom/android/server/biometrics/sensors/face/UsageStats;

    .line 364
    new-instance p2, Ljava/util/HashMap;

    invoke-direct {p2}, Ljava/util/HashMap;-><init>()V

    iput-object p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mAuthenticatorIds:Ljava/util/Map;

    .line 365
    new-instance v7, Lcom/android/server/biometrics/sensors/face/LockoutHalImpl;

    invoke-direct {v7}, Lcom/android/server/biometrics/sensors/face/LockoutHalImpl;-><init>()V

    iput-object v7, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mLockoutTracker:Lcom/android/server/biometrics/sensors/face/LockoutHalImpl;

    .line 366
    new-instance v2, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;

    iget v3, p3, Landroid/hardware/face/FaceSensorPropertiesInternal;->sensorId:I

    move-object v4, p1

    move-object v8, p4

    move-object v6, p5

    invoke-direct/range {v2 .. v8}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;-><init>(ILandroid/content/Context;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;Lcom/android/server/biometrics/sensors/face/LockoutHalImpl;Lcom/android/server/biometrics/sensors/LockoutResetDispatcher;)V

    iput-object v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHalResultController:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;

    .line 368
    new-instance p1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda11;

    invoke-direct {p1, p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda11;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)V

    invoke-virtual {v2, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;->setCallback(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController$Callback;)V

    .line 372
    invoke-static {}, Landroid/app/ActivityManager;->getCurrentUser()I

    move-result p1

    iput p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mCurrentUserId:I

    .line 374
    new-instance p1, Lcom/android/server/biometrics/AuthenticationStatsBroadcastReceiver;

    new-instance p2, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda12;

    invoke-direct {p2, p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda12;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)V

    const/4 p0, 0x4

    invoke-direct {p1, v4, p0, p2}, Lcom/android/server/biometrics/AuthenticationStatsBroadcastReceiver;-><init>(Landroid/content/Context;ILjava/util/function/Consumer;)V

    .line 384
    :try_start_0
    invoke-static {}, Landroid/app/ActivityManager;->getService()Landroid/app/IActivityManager;

    move-result-object p0

    invoke-interface {p0, v1, v0}, Landroid/app/IActivityManager;->registerUserSwitchObserver(Landroid/app/IUserSwitchObserver;Ljava/lang/String;)V
    :try_end_0
    .catch Landroid/os/RemoteException; {:try_start_0 .. :try_end_0} :catch_0

    return-void

    .line 386
    :catch_0
    const-string p0, "Unable to register user switch observer"

    invoke-static {v0, p0}, Landroid/util/Slog;->e(Ljava/lang/String;Ljava/lang/String;)I

    return-void
.end method


# virtual methods
.method public bindService(I)Z
    .locals 6

    .line 1101
    const-string/jumbo v0, "sense://user/"

    new-instance v1, Ljava/lang/StringBuilder;

    const-string v2, "bindService "

    invoke-direct {v1, v2}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {v1, p1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {v1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v1

    const-string v2, "SenseProvider"

    invoke-static {v2, v1}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    .line 1102
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->isServiceEnabled()Z

    move-result v1

    const/4 v3, 0x0

    if-nez v1, :cond_0

    .line 1103
    const-string p0, "Service disabled"

    invoke-static {v2, p0}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    return v3

    .line 1105
    :cond_0
    iget-boolean v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mIsBinding:Z

    const/4 v4, 0x1

    if-eqz v1, :cond_1

    .line 1106
    const-string p0, "Service is binding"

    invoke-static {v2, p0}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    return v4

    :cond_1
    const/16 v1, -0x2710

    if-eq p1, v1, :cond_3

    .line 1109
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getService(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v1

    if-nez v1, :cond_3

    .line 1111
    :try_start_0
    new-instance v1, Landroid/content/Intent;

    const-string v2, "co.aospa.sense.BIND"

    invoke-direct {v1, v2}, Landroid/content/Intent;-><init>(Ljava/lang/String;)V

    .line 1112
    const-string v2, "co.aospa.sense"

    const-string v5, "co.aospa.sense.SenseService"

    invoke-virtual {v1, v2, v5}, Landroid/content/Intent;->setClassName(Ljava/lang/String;Ljava/lang/String;)Landroid/content/Intent;

    .line 1113
    new-instance v2, Ljava/lang/StringBuilder;

    invoke-direct {v2, v0}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {v2, p1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {v2}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v0

    invoke-static {v0}, Landroid/net/Uri;->parse(Ljava/lang/String;)Landroid/net/Uri;

    move-result-object v0

    invoke-virtual {v1, v0}, Landroid/content/Intent;->setData(Landroid/net/Uri;)Landroid/content/Intent;

    .line 1114
    const-string v0, "android.intent.extra.USER_ID"

    invoke-virtual {v1, v0, p1}, Landroid/content/Intent;->putExtra(Ljava/lang/String;I)Landroid/content/Intent;

    .line 1115
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    new-instance v2, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;

    invoke-direct {v2, p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)V

    sget-object p1, Landroid/os/UserHandle;->SYSTEM:Landroid/os/UserHandle;

    invoke-virtual {v0, v1, v2, v4, p1}, Landroid/content/Context;->bindServiceAsUser(Landroid/content/Intent;Landroid/content/ServiceConnection;ILandroid/os/UserHandle;)Z

    move-result p1

    if-eqz p1, :cond_2

    .line 1118
    iput-boolean v4, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mIsBinding:Z
    :try_end_0
    .catch Ljava/lang/SecurityException; {:try_start_0 .. :try_end_0} :catch_0

    return p1

    :catch_0
    move-exception p0

    goto :goto_0

    :cond_2
    return p1

    .line 1122
    :goto_0
    invoke-virtual {p0}, Ljava/lang/SecurityException;->printStackTrace()V

    :cond_3
    return v3
.end method

.method public cancelAuthentication(ILandroid/os/IBinder;J)V
    .locals 1

    .line 702
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda9;

    invoke-direct {v0, p0, p2, p3, p4}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda9;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Landroid/os/IBinder;J)V

    invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public cancelEnrollment(ILandroid/os/IBinder;J)V
    .locals 1

    .line 646
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda5;

    invoke-direct {v0, p0, p2, p3, p4}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda5;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Landroid/os/IBinder;J)V

    invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public cancelFaceDetect(ILandroid/os/IBinder;J)V
    .locals 0

    .line 659
    new-instance p0, Ljava/lang/IllegalStateException;

    const-string p1, "Face detect not supported by IBiometricsFace@1.0. Did youforget to check the supportsFaceDetection flag?"

    invoke-direct {p0, p1}, Ljava/lang/IllegalStateException;-><init>(Ljava/lang/String;)V

    throw p0
.end method

.method public containsSensor(I)Z
    .locals 0

    .line 424
    iget p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    if-ne p0, p1, :cond_0

    const/4 p0, 0x1

    return p0

    :cond_0
    const/4 p0, 0x0

    return p0
.end method

.method public final createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;
    .locals 7

    .line 1130
    new-instance v0, Lcom/android/server/biometrics/log/BiometricLogger;

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    iget-object v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    const/4 v3, 0x4

    iget-object v6, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mAuthenticationStatsCollector:Lcom/android/server/biometrics/AuthenticationStatsCollector;

    move v4, p1

    move v5, p2

    invoke-direct/range {v0 .. v6}, Lcom/android/server/biometrics/log/BiometricLogger;-><init>(Landroid/content/Context;Landroid/os/Handler;IIILcom/android/server/biometrics/AuthenticationStatsCollector;)V

    return-object v0
.end method

.method public createTestSession(ILandroid/hardware/biometrics/ITestSessionCallback;Ljava/lang/String;)Landroid/hardware/biometrics/ITestSession;
    .locals 6

    .line 1153
    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/BiometricTestSessionImpl;

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    iget v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    iget-object v5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHalResultController:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;

    move-object v4, p0

    move-object v3, p2

    invoke-direct/range {v0 .. v5}, Lcom/android/server/biometrics/sensors/face/sense/BiometricTestSessionImpl;-><init>(Landroid/content/Context;ILandroid/hardware/biometrics/ITestSessionCallback;Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;)V

    return-object v0
.end method

.method public final decrementChallengeCount()I
    .locals 4

    .line 481
    sget-object v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->sSystemClock:Ljava/time/Clock;

    invoke-virtual {v0}, Ljava/time/Clock;->millis()J

    move-result-wide v0

    .line 484
    iget-object v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCount:Ljava/util/List;

    new-instance v3, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda15;

    invoke-direct {v3, v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda15;-><init>(J)V

    invoke-interface {v2, v3}, Ljava/util/List;->removeIf(Ljava/util/function/Predicate;)Z

    .line 485
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCount:Ljava/util/List;

    invoke-interface {v0}, Ljava/util/List;->isEmpty()Z

    move-result v0

    if-nez v0, :cond_0

    .line 486
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCount:Ljava/util/List;

    const/4 v1, 0x0

    invoke-interface {v0, v1}, Ljava/util/List;->remove(I)Ljava/lang/Object;

    .line 488
    :cond_0
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCount:Ljava/util/List;

    invoke-interface {p0}, Ljava/util/List;->size()I

    move-result p0

    return p0
.end method

.method public dumpHal(ILjava/io/FileDescriptor;[Ljava/lang/String;)V
    .locals 0

    return-void
.end method

.method public dumpInternal(ILjava/io/PrintWriter;)V
    .locals 8

    .line 928
    const-string p1, "SenseProvider"

    iget v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    .line 929
    invoke-static {v0}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getInstanceForSensorId(I)Lcom/android/server/biometrics/sensors/PerformanceTracker;

    move-result-object v0

    .line 931
    new-instance v1, Lorg/json/JSONObject;

    invoke-direct {v1}, Lorg/json/JSONObject;-><init>()V

    .line 933
    :try_start_0
    const-string/jumbo v2, "service"

    invoke-virtual {v1, v2, p1}, Lorg/json/JSONObject;->put(Ljava/lang/String;Ljava/lang/Object;)Lorg/json/JSONObject;

    .line 935
    new-instance v2, Lorg/json/JSONArray;

    invoke-direct {v2}, Lorg/json/JSONArray;-><init>()V

    .line 936
    iget-object v3, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    invoke-static {v3}, Landroid/os/UserManager;->get(Landroid/content/Context;)Landroid/os/UserManager;

    move-result-object v3

    invoke-virtual {v3}, Landroid/os/UserManager;->getUsers()Ljava/util/List;

    move-result-object v3

    invoke-interface {v3}, Ljava/util/List;->iterator()Ljava/util/Iterator;

    move-result-object v3

    :goto_0
    invoke-interface {v3}, Ljava/util/Iterator;->hasNext()Z

    move-result v4

    if-eqz v4, :cond_0

    invoke-interface {v3}, Ljava/util/Iterator;->next()Ljava/lang/Object;

    move-result-object v4

    check-cast v4, Landroid/content/pm/UserInfo;

    .line 937
    invoke-virtual {v4}, Landroid/content/pm/UserInfo;->getUserHandle()Landroid/os/UserHandle;

    move-result-object v4

    invoke-virtual {v4}, Landroid/os/UserHandle;->getIdentifier()I

    move-result v4

    .line 938
    iget v5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    invoke-static {v5}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;

    move-result-object v5

    iget-object v6, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 939
    invoke-virtual {v5, v6, v4}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getBiometricsForUser(Landroid/content/Context;I)Ljava/util/List;

    move-result-object v5

    invoke-interface {v5}, Ljava/util/List;->size()I

    move-result v5

    .line 940
    new-instance v6, Lorg/json/JSONObject;

    invoke-direct {v6}, Lorg/json/JSONObject;-><init>()V

    .line 941
    const-string v7, "id"

    invoke-virtual {v6, v7, v4}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 942
    const-string v7, "count"

    invoke-virtual {v6, v7, v5}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 943
    const-string v5, "accept"

    invoke-virtual {v0, v4}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getAcceptForUser(I)I

    move-result v7

    invoke-virtual {v6, v5, v7}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 944
    const-string/jumbo v5, "reject"

    invoke-virtual {v0, v4}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getRejectForUser(I)I

    move-result v7

    invoke-virtual {v6, v5, v7}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 945
    const-string v5, "acquire"

    invoke-virtual {v0, v4}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getAcquireForUser(I)I

    move-result v7

    invoke-virtual {v6, v5, v7}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 946
    const-string/jumbo v5, "lockout"

    invoke-virtual {v0, v4}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getTimedLockoutForUser(I)I

    move-result v7

    invoke-virtual {v6, v5, v7}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 947
    const-string/jumbo v5, "permanentLockout"

    invoke-virtual {v0, v4}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getPermanentLockoutForUser(I)I

    move-result v7

    invoke-virtual {v6, v5, v7}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 950
    const-string v5, "acceptCrypto"

    invoke-virtual {v0, v4}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getAcceptCryptoForUser(I)I

    move-result v7

    invoke-virtual {v6, v5, v7}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 951
    const-string/jumbo v5, "rejectCrypto"

    invoke-virtual {v0, v4}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getRejectCryptoForUser(I)I

    move-result v7

    invoke-virtual {v6, v5, v7}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 952
    const-string v5, "acquireCrypto"

    invoke-virtual {v0, v4}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getAcquireCryptoForUser(I)I

    move-result v4

    invoke-virtual {v6, v5, v4}, Lorg/json/JSONObject;->put(Ljava/lang/String;I)Lorg/json/JSONObject;

    .line 953
    invoke-virtual {v2, v6}, Lorg/json/JSONArray;->put(Ljava/lang/Object;)Lorg/json/JSONArray;

    goto/16 :goto_0

    :catch_0
    move-exception v2

    goto :goto_1

    .line 956
    :cond_0
    const-string/jumbo v3, "prints"

    invoke-virtual {v1, v3, v2}, Lorg/json/JSONObject;->put(Ljava/lang/String;Ljava/lang/Object;)Lorg/json/JSONObject;
    :try_end_0
    .catch Lorg/json/JSONException; {:try_start_0 .. :try_end_0} :catch_0

    goto :goto_2

    .line 958
    :goto_1
    const-string v3, "dump formatting failure"

    invoke-static {p1, v3, v2}, Landroid/util/Slog;->e(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 960
    :goto_2
    invoke-virtual {p2, v1}, Ljava/io/PrintWriter;->println(Ljava/lang/Object;)V

    .line 961
    new-instance p1, Ljava/lang/StringBuilder;

    const-string v1, "HAL deaths since last reboot: "

    invoke-direct {p1, v1}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/PerformanceTracker;->getHALDeathCount()I

    move-result v0

    invoke-virtual {p1, v0}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {p1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p1

    invoke-virtual {p2, p1}, Ljava/io/PrintWriter;->println(Ljava/lang/String;)V

    .line 963
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {p1, p2}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->dump(Ljava/io/PrintWriter;)V

    .line 964
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mUsageStats:Lcom/android/server/biometrics/sensors/face/UsageStats;

    invoke-virtual {p0, p2}, Lcom/android/server/biometrics/sensors/face/UsageStats;->print(Ljava/io/PrintWriter;)V

    return-void
.end method

.method public dumpProtoMetrics(ILjava/io/FileDescriptor;)V
    .locals 0

    return-void
.end method

.method public dumpProtoState(ILandroid/util/proto/ProtoOutputStream;Z)V
    .locals 8

    const-wide v0, 0x20b00000001L

    .line 896
    invoke-virtual {p2, v0, v1}, Landroid/util/proto/ProtoOutputStream;->start(J)J

    move-result-wide v0

    .line 898
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorProperties:Landroid/hardware/face/FaceSensorPropertiesInternal;

    iget p1, p1, Landroid/hardware/face/FaceSensorPropertiesInternal;->sensorId:I

    const-wide v2, 0x10500000001L

    invoke-virtual {p2, v2, v3, p1}, Landroid/util/proto/ProtoOutputStream;->write(JI)V

    const-wide v4, 0x10e00000002L

    const/4 p1, 0x2

    .line 899
    invoke-virtual {p2, v4, v5, p1}, Landroid/util/proto/ProtoOutputStream;->write(JI)V

    .line 900
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorProperties:Landroid/hardware/face/FaceSensorPropertiesInternal;

    iget p1, p1, Landroid/hardware/face/FaceSensorPropertiesInternal;->sensorId:I

    .line 901
    invoke-static {p1}, Lcom/android/server/biometrics/Utils;->getCurrentStrength(I)I

    move-result p1

    const-wide v4, 0x10500000003L

    .line 900
    invoke-virtual {p2, v4, v5, p1}, Landroid/util/proto/ProtoOutputStream;->write(JI)V

    .line 902
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {p1, p3}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->dumpProtoState(Z)[B

    move-result-object p1

    const-wide v4, 0x10b00000004L

    invoke-virtual {p2, v4, v5, p1}, Landroid/util/proto/ProtoOutputStream;->write(J[B)V

    .line 904
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    invoke-static {p1}, Landroid/os/UserManager;->get(Landroid/content/Context;)Landroid/os/UserManager;

    move-result-object p1

    invoke-virtual {p1}, Landroid/os/UserManager;->getUsers()Ljava/util/List;

    move-result-object p1

    invoke-interface {p1}, Ljava/util/List;->iterator()Ljava/util/Iterator;

    move-result-object p1

    :goto_0
    invoke-interface {p1}, Ljava/util/Iterator;->hasNext()Z

    move-result p3

    if-eqz p3, :cond_0

    invoke-interface {p1}, Ljava/util/Iterator;->next()Ljava/lang/Object;

    move-result-object p3

    check-cast p3, Landroid/content/pm/UserInfo;

    .line 905
    invoke-virtual {p3}, Landroid/content/pm/UserInfo;->getUserHandle()Landroid/os/UserHandle;

    move-result-object p3

    invoke-virtual {p3}, Landroid/os/UserHandle;->getIdentifier()I

    move-result p3

    const-wide v4, 0x20b00000005L

    .line 907
    invoke-virtual {p2, v4, v5}, Landroid/util/proto/ProtoOutputStream;->start(J)J

    move-result-wide v4

    .line 908
    invoke-virtual {p2, v2, v3, p3}, Landroid/util/proto/ProtoOutputStream;->write(JI)V

    .line 909
    iget v6, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    invoke-static {v6}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;

    move-result-object v6

    iget-object v7, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 910
    invoke-virtual {v6, v7, p3}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getBiometricsForUser(Landroid/content/Context;I)Ljava/util/List;

    move-result-object p3

    invoke-interface {p3}, Ljava/util/List;->size()I

    move-result p3

    const-wide v6, 0x10500000002L

    .line 909
    invoke-virtual {p2, v6, v7, p3}, Landroid/util/proto/ProtoOutputStream;->write(JI)V

    .line 911
    invoke-virtual {p2, v4, v5}, Landroid/util/proto/ProtoOutputStream;->end(J)V

    goto :goto_0

    .line 914
    :cond_0
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorProperties:Landroid/hardware/face/FaceSensorPropertiesInternal;

    iget-boolean p1, p1, Landroid/hardware/face/FaceSensorPropertiesInternal;->resetLockoutRequiresHardwareAuthToken:Z

    const-wide v2, 0x10800000006L

    invoke-virtual {p2, v2, v3, p1}, Landroid/util/proto/ProtoOutputStream;->write(JZ)V

    .line 916
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorProperties:Landroid/hardware/face/FaceSensorPropertiesInternal;

    iget-boolean p0, p0, Landroid/hardware/face/FaceSensorPropertiesInternal;->resetLockoutRequiresChallenge:Z

    const-wide v2, 0x10800000007L

    invoke-virtual {p2, v2, v3, p0}, Landroid/util/proto/ProtoOutputStream;->write(JZ)V

    .line 919
    invoke-virtual {p2, v0, v1}, Landroid/util/proto/ProtoOutputStream;->end(J)V

    return-void
.end method

.method public getAuthenticatorId(II)J
    .locals 2

    .line 460
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mAuthenticatorIds:Ljava/util/Map;

    invoke-static {p2}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object p1

    const-wide/16 v0, 0x0

    invoke-static {v0, v1}, Ljava/lang/Long;->valueOf(J)Ljava/lang/Long;

    move-result-object p2

    invoke-interface {p0, p1, p2}, Ljava/util/Map;->getOrDefault(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object p0

    check-cast p0, Ljava/lang/Long;

    invoke-virtual {p0}, Ljava/lang/Long;->longValue()J

    move-result-wide p0

    return-wide p0
.end method

.method public final declared-synchronized getDaemon()Lvendor/aospa/biometrics/face/ISenseService;
    .locals 3

    monitor-enter p0

    .line 395
    :try_start_0
    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mTestHalEnabled:Z

    if-eqz v0, :cond_0

    .line 396
    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/TestHal;

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    iget v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    invoke-direct {v0, v1, v2}, Lcom/android/server/biometrics/sensors/face/sense/TestHal;-><init>(Landroid/content/Context;I)V

    .line 397
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHalResultController:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;

    invoke-virtual {v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/TestHal;->setCallback(Lvendor/aospa/biometrics/face/ISenseServiceReceiver;)V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    .line 398
    monitor-exit p0

    return-object v0

    :catchall_0
    move-exception v0

    goto :goto_0

    .line 401
    :cond_0
    :try_start_1
    iget v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mCurrentUserId:I

    invoke-virtual {p0, v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getService(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    if-nez v0, :cond_1

    .line 403
    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mCurrentUserId:I

    invoke-virtual {p0, v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 405
    :cond_1
    monitor-exit p0

    return-object v0

    :goto_0
    :try_start_2
    monitor-exit p0
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    throw v0
.end method

.method public final declared-synchronized getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;
    .locals 2

    monitor-enter p0

    .line 409
    :try_start_0
    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mTestHalEnabled:Z

    if-eqz v0, :cond_0

    .line 410
    new-instance p1, Lcom/android/server/biometrics/sensors/face/sense/TestHal;

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    invoke-direct {p1, v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/TestHal;-><init>(Landroid/content/Context;I)V

    .line 411
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHalResultController:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;

    invoke-virtual {p1, v0}, Lcom/android/server/biometrics/sensors/face/sense/TestHal;->setCallback(Lvendor/aospa/biometrics/face/ISenseServiceReceiver;)V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    .line 412
    monitor-exit p0

    return-object p1

    :catchall_0
    move-exception p1

    goto :goto_0

    .line 415
    :cond_0
    :try_start_1
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getService(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    if-nez v0, :cond_1

    .line 417
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 419
    :cond_1
    monitor-exit p0

    return-object v0

    :goto_0
    :try_start_2
    monitor-exit p0
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    throw p1
.end method

.method public getEnrolledFaces(II)Ljava/util/List;
    .locals 0

    .line 444
    iget p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    invoke-static {p1}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;

    move-result-object p1

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    invoke-virtual {p1, p0, p2}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getBiometricsForUser(Landroid/content/Context;I)Ljava/util/List;

    move-result-object p0

    return-object p0
.end method

.method public final getLazyDaemonForUser(I)Ljava/util/function/Supplier;
    .locals 1

    .line 1091
    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda16;

    invoke-direct {v0, p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda16;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)V

    return-object v0
.end method

.method public getLockoutModeForUser(II)I
    .locals 0

    .line 455
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mLockoutTracker:Lcom/android/server/biometrics/sensors/face/LockoutHalImpl;

    invoke-virtual {p0, p2}, Lcom/android/server/biometrics/sensors/face/LockoutHalImpl;->getLockoutModeForUser(I)I

    move-result p0

    return p0
.end method

.method public bridge synthetic getSensorProperties(I)Landroid/hardware/biometrics/SensorPropertiesInternal;
    .locals 0

    .line 103
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getSensorProperties(I)Landroid/hardware/face/FaceSensorPropertiesInternal;

    move-result-object p0

    return-object p0
.end method

.method public getSensorProperties(I)Landroid/hardware/face/FaceSensorPropertiesInternal;
    .locals 0

    .line 438
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorProperties:Landroid/hardware/face/FaceSensorPropertiesInternal;

    return-object p0
.end method

.method public getSensorProperties()Ljava/util/List;
    .locals 1

    .line 430
    new-instance v0, Ljava/util/ArrayList;

    invoke-direct {v0}, Ljava/util/ArrayList;-><init>()V

    .line 431
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorProperties:Landroid/hardware/face/FaceSensorPropertiesInternal;

    invoke-interface {v0, p0}, Ljava/util/List;->add(Ljava/lang/Object;)Z

    return-object v0
.end method

.method public final getService(I)Lvendor/aospa/biometrics/face/ISenseService;
    .locals 0

    .line 1082
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mServices:Landroid/util/SparseArray;

    invoke-virtual {p0, p1}, Landroid/util/SparseArray;->get(I)Ljava/lang/Object;

    move-result-object p0

    check-cast p0, Lvendor/aospa/biometrics/face/ISenseService;

    return-object p0
.end method

.method public hasEnrollments(II)Z
    .locals 0

    .line 449
    invoke-virtual {p0, p1, p2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getEnrolledFaces(II)Ljava/util/List;

    move-result-object p0

    invoke-interface {p0}, Ljava/util/List;->isEmpty()Z

    move-result p0

    xor-int/lit8 p0, p0, 0x1

    return p0
.end method

.method public final incrementChallengeCount()V
    .locals 2

    .line 477
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCount:Ljava/util/List;

    sget-object v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->sSystemClock:Ljava/time/Clock;

    invoke-virtual {v0}, Ljava/time/Clock;->millis()J

    move-result-wide v0

    invoke-static {v0, v1}, Ljava/lang/Long;->valueOf(J)Ljava/lang/Long;

    move-result-object v0

    const/4 v1, 0x0

    invoke-interface {p0, v1, v0}, Ljava/util/List;->add(ILjava/lang/Object;)V

    return-void
.end method

.method public final isGeneratedChallengeCacheValid()Z
    .locals 4

    .line 471
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCache:Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;

    if-eqz v0, :cond_0

    sget-object v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->sSystemClock:Ljava/time/Clock;

    .line 472
    invoke-virtual {v0}, Ljava/time/Clock;->millis()J

    move-result-wide v0

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCache:Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;->getCreatedAt()J

    move-result-wide v2

    sub-long/2addr v0, v2

    const-wide/32 v2, 0xea60

    cmp-long p0, v0, v2

    if-gez p0, :cond_0

    const/4 p0, 0x1

    return p0

    :cond_0
    const/4 p0, 0x0

    return p0
.end method

.method public isHardwareDetected(I)Z
    .locals 0

    .line 467
    iget-boolean p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mTestHalEnabled:Z

    if-nez p1, :cond_1

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->isServiceEnabled()Z

    move-result p0

    if-eqz p0, :cond_0

    goto :goto_0

    :cond_0
    const/4 p0, 0x0

    return p0

    :cond_1
    :goto_0
    const/4 p0, 0x1

    return p0
.end method

.method public final isServiceEnabled()Z
    .locals 3

    .line 1071
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    invoke-virtual {p0}, Landroid/content/Context;->getPackageManager()Landroid/content/pm/PackageManager;

    move-result-object p0

    .line 1072
    new-instance v0, Landroid/content/Intent;

    const-string v1, "co.aospa.sense.BIND"

    invoke-direct {v0, v1}, Landroid/content/Intent;-><init>(Ljava/lang/String;)V

    .line 1073
    const-string v1, "co.aospa.sense"

    const-string v2, "co.aospa.sense.SenseService"

    invoke-virtual {v0, v1, v2}, Landroid/content/Intent;->setClassName(Ljava/lang/String;Ljava/lang/String;)Landroid/content/Intent;

    const/high16 v1, 0x20000

    .line 1074
    invoke-virtual {p0, v0, v1}, Landroid/content/pm/PackageManager;->resolveService(Landroid/content/Intent;I)Landroid/content/pm/ResolveInfo;

    move-result-object p0

    if-eqz p0, :cond_0

    .line 1075
    iget-object p0, p0, Landroid/content/pm/ResolveInfo;->serviceInfo:Landroid/content/pm/ServiceInfo;

    invoke-virtual {p0}, Landroid/content/pm/ServiceInfo;->isEnabled()Z

    move-result p0

    if-eqz p0, :cond_0

    const/4 p0, 0x1

    return p0

    :cond_0
    const/4 p0, 0x0

    return p0
.end method

.method public final synthetic lambda$cancelAuthentication$8(Landroid/os/IBinder;J)V
    .locals 0

    .line 702
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {p0, p1, p2, p3}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->cancelAuthenticationOrDetection(Landroid/os/IBinder;J)V

    return-void
.end method

.method public final synthetic lambda$cancelEnrollment$6(Landroid/os/IBinder;J)V
    .locals 0

    .line 646
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {p0, p1, p2, p3}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->cancelEnrollment(Landroid/os/IBinder;J)V

    return-void
.end method

.method public final synthetic lambda$getLazyDaemonForUser$17(I)Lvendor/aospa/biometrics/face/ISenseService;
    .locals 1

    .line 1092
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getService(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    if-nez v0, :cond_0

    .line 1094
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    :cond_0
    return-object v0
.end method

.method public final synthetic lambda$new$0()V
    .locals 1

    const/4 v0, 0x0

    .line 369
    iput-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mDaemon:Landroid/hardware/biometrics/face/V1_0/IBiometricsFace;

    const/16 v0, -0x2710

    .line 370
    iput v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mCurrentUserId:I

    return-void
.end method

.method public final synthetic lambda$new$1(Lcom/android/server/biometrics/AuthenticationStatsCollector;)V
    .locals 2

    .line 379
    const-string v0, "SenseProvider"

    const-string v1, "Initializing AuthenticationStatsCollector"

    invoke-static {v0, v1}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    .line 380
    iput-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mAuthenticationStatsCollector:Lcom/android/server/biometrics/AuthenticationStatsCollector;

    return-void
.end method

.method public final synthetic lambda$scheduleAuthenticate$7(Landroid/hardware/face/FaceAuthenticateOptions;Landroid/os/IBinder;JLcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;JZIIZ)V
    .locals 23

    move-object/from16 v0, p0

    .line 669
    invoke-virtual/range {p1 .. p1}, Landroid/hardware/face/FaceAuthenticateOptions;->getUserId()I

    move-result v1

    .line 670
    invoke-virtual {v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v2

    if-nez v2, :cond_0

    .line 671
    invoke-virtual {v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    .line 673
    :cond_0
    invoke-virtual {v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    .line 675
    iget v2, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    invoke-static {v2}, Lcom/android/server/biometrics/Utils;->isStrongBiometric(I)Z

    move-result v18

    .line 676
    new-instance v3, Lcom/android/server/biometrics/sensors/face/sense/FaceAuthenticationClient;

    iget-object v4, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 677
    invoke-virtual {v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v5

    const/4 v1, 0x2

    move/from16 v2, p10

    .line 679
    invoke-virtual {v0, v1, v2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v16

    iget-object v1, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    iget-object v2, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mLockoutTracker:Lcom/android/server/biometrics/sensors/face/LockoutHalImpl;

    iget-object v6, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mUsageStats:Lcom/android/server/biometrics/sensors/face/UsageStats;

    iget v7, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    .line 682
    invoke-static {v7}, Lcom/android/server/biometrics/Utils;->getCurrentStrength(I)I

    move-result v22

    const/4 v15, 0x0

    move-object/from16 v13, p1

    move-wide/from16 v7, p3

    move-object/from16 v9, p5

    move-wide/from16 v10, p6

    move/from16 v12, p8

    move/from16 v14, p9

    move/from16 v21, p11

    move-object/from16 v17, v1

    move-object/from16 v19, v2

    move-object/from16 v20, v6

    move-object/from16 v6, p2

    invoke-direct/range {v3 .. v22}, Lcom/android/server/biometrics/sensors/face/sense/FaceAuthenticationClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;Landroid/os/IBinder;JLcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;JZLandroid/hardware/face/FaceAuthenticateOptions;IZLcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;ZLcom/android/server/biometrics/sensors/LockoutTracker;Lcom/android/server/biometrics/sensors/face/UsageStats;ZI)V

    .line 683
    iget-object v0, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {v0, v3}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V

    return-void
.end method

.method public final synthetic lambda$scheduleEnroll$5(ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;[BLjava/lang/String;J[ILandroid/view/Surface;)V
    .locals 23

    move-object/from16 v1, p0

    move-object/from16 v2, p2

    .line 582
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    const/4 v3, 0x0

    if-nez v0, :cond_0

    .line 583
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    const/4 v0, 0x2

    .line 585
    :try_start_0
    invoke-interface {v2, v0, v3}, Landroid/hardware/face/IFaceServiceReceiver;->onError(II)V
    :try_end_0
    .catch Landroid/os/RemoteException; {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    .line 588
    invoke-virtual {v0}, Landroid/os/RemoteException;->printStackTrace()V

    return-void

    .line 592
    :cond_0
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    .line 594
    iget-object v0, v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/BiometricNotificationUtils;->cancelFaceReEnrollNotification(Landroid/content/Context;)V

    .line 599
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v0

    invoke-interface {v0}, Ljava/util/function/Supplier;->get()Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Lvendor/aospa/biometrics/face/ISenseService;

    if-eqz v0, :cond_2

    .line 600
    invoke-virtual {v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->isGeneratedChallengeCacheValid()Z

    move-result v4

    if-eqz v4, :cond_1

    iget-object v4, v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCache:Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;

    .line 601
    invoke-virtual {v4}, Lcom/android/server/biometrics/sensors/BaseClientMonitor;->getTargetUserId()I

    move-result v4

    move/from16 v10, p1

    if-eq v4, v10, :cond_3

    goto :goto_0

    :cond_1
    move/from16 v10, p1

    :goto_0
    const/16 v4, 0x4b

    .line 603
    :try_start_1
    invoke-interface {v0, v4}, Lvendor/aospa/biometrics/face/ISenseService;->generateChallenge(I)J
    :try_end_1
    .catch Landroid/os/RemoteException; {:try_start_1 .. :try_end_1} :catch_1

    goto :goto_1

    :catch_1
    move-exception v0

    .line 605
    const-string v4, "SenseProvider"

    const-string v5, "Failed to generate challenge for enroll"

    invoke-static {v4, v5, v0}, Landroid/util/Slog;->e(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    goto :goto_1

    :cond_2
    move/from16 v10, p1

    .line 609
    :cond_3
    :goto_1
    new-instance v5, Lcom/android/server/biometrics/sensors/face/sense/FaceEnrollClient;

    iget-object v6, v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v7

    new-instance v9, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;

    invoke-direct {v9, v2}, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;-><init>(Landroid/hardware/face/IFaceServiceReceiver;)V

    iget v0, v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    .line 611
    invoke-static {v0}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;

    move-result-object v15

    iget v0, v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    const/4 v2, 0x1

    .line 613
    invoke-virtual {v1, v2, v3}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v20

    iget-object v2, v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    iget-object v3, v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 616
    const/16 v22, 0x1

    const/16 v17, 0x4b

    move-object/from16 v8, p3

    move-object/from16 v11, p4

    move-object/from16 v12, p5

    move-wide/from16 v13, p6

    move-object/from16 v16, p8

    move-object/from16 v18, p9

    move/from16 v19, v0

    move-object/from16 v21, v2

    invoke-direct/range {v5 .. v22}, Lcom/android/server/biometrics/sensors/face/sense/FaceEnrollClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;Landroid/os/IBinder;Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;I[BLjava/lang/String;JLcom/android/server/biometrics/sensors/BiometricUtils;[IILandroid/view/Surface;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;I)V

    .line 619
    iget-object v0, v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    new-instance v2, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$4;

    invoke-direct {v2, v1, v5}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$4;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Lcom/android/server/biometrics/sensors/face/sense/FaceEnrollClient;)V

    invoke-virtual {v0, v5, v2}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public final synthetic lambda$scheduleGenerateChallenge$3(ILandroid/hardware/face/IFaceServiceReceiver;ILandroid/os/IBinder;Ljava/lang/String;)V
    .locals 16

    move-object/from16 v0, p0

    move-object/from16 v1, p2

    .line 499
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v2

    if-nez v2, :cond_0

    .line 500
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    const-wide/16 v2, 0x0

    move/from16 v9, p1

    move/from16 v0, p3

    .line 502
    :try_start_0
    invoke-interface {v1, v0, v9, v2, v3}, Landroid/hardware/face/IFaceServiceReceiver;->onChallengeGenerated(IIJ)V
    :try_end_0
    .catch Landroid/os/RemoteException; {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    .line 505
    invoke-virtual {v0}, Landroid/os/RemoteException;->printStackTrace()V

    return-void

    :cond_0
    move/from16 v9, p1

    .line 509
    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->incrementChallengeCount()V

    .line 511
    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->isGeneratedChallengeCacheValid()Z

    move-result v2

    if-eqz v2, :cond_1

    .line 512
    const-string v2, "SenseProvider"

    const-string v3, "Current challenge is cached and will be reused"

    invoke-static {v2, v3}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    .line 513
    iget-object v0, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCache:Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;

    invoke-virtual {v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;->reuseResult(Landroid/hardware/face/IFaceServiceReceiver;)V

    return-void

    .line 517
    :cond_1
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    .line 519
    new-instance v4, Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;

    iget-object v5, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 520
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v6

    new-instance v8, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;

    invoke-direct {v8, v1}, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;-><init>(Landroid/hardware/face/IFaceServiceReceiver;)V

    iget v11, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    const/4 v1, 0x0

    .line 522
    invoke-virtual {v0, v1, v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v12

    iget-object v13, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    sget-object v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->sSystemClock:Ljava/time/Clock;

    .line 524
    invoke-virtual {v1}, Ljava/time/Clock;->millis()J

    move-result-wide v14

    move-object/from16 v7, p4

    move-object/from16 v10, p5

    invoke-direct/range {v4 .. v15}, Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;Landroid/os/IBinder;Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;ILjava/lang/String;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;J)V

    .line 525
    iput-object v4, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCache:Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;

    .line 526
    iget-object v1, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    new-instance v2, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$2;

    invoke-direct {v2, v0, v4}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$2;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;)V

    invoke-virtual {v1, v4, v2}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public final synthetic lambda$scheduleGetFeature$13(ILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;ILandroid/os/IBinder;Ljava/lang/String;I)V
    .locals 13

    .line 814
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    const/4 v1, 0x0

    if-nez v0, :cond_1

    .line 815
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    if-eqz p2, :cond_0

    const/16 p0, 0x3f0

    const/4 p1, 0x1

    .line 818
    :try_start_0
    invoke-virtual {p2, p0, v1, p1, v1}, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;->onError(IIII)V
    :try_end_0
    .catch Landroid/os/RemoteException; {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    move-object p0, v0

    .line 821
    invoke-virtual {p0}, Landroid/os/RemoteException;->printStackTrace()V

    :cond_0
    return-void

    :cond_1
    move/from16 v0, p3

    .line 827
    invoke-virtual {p0, v0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getEnrolledFaces(II)Ljava/util/List;

    move-result-object v0

    .line 828
    invoke-interface {v0}, Ljava/util/List;->isEmpty()Z

    move-result v2

    if-eqz v2, :cond_2

    .line 829
    new-instance p0, Ljava/lang/StringBuilder;

    const-string p2, "Ignoring getFeature, no templates enrolled for user: "

    invoke-direct {p0, p2}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {p0, p1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {p0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p0

    const-string p1, "SenseProvider"

    invoke-static {p1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I

    return-void

    .line 833
    :cond_2
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    .line 835
    invoke-interface {v0, v1}, Ljava/util/List;->get(I)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/hardware/face/Face;

    invoke-virtual {v0}, Landroid/hardware/face/Face;->getBiometricId()I

    move-result v12

    .line 836
    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/FaceGetFeatureClient;

    iget-object v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 837
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v3

    iget v8, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    iget-object v4, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    .line 839
    invoke-static {v0, v4}, Lcom/android/server/biometrics/log/BiometricLogger;->ofUnknown(Landroid/content/Context;Landroid/os/Handler;)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v9

    iget-object v10, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    move v6, p1

    move-object v5, p2

    move-object/from16 v4, p4

    move-object/from16 v7, p5

    move/from16 v11, p6

    invoke-direct/range {v1 .. v12}, Lcom/android/server/biometrics/sensors/face/sense/FaceGetFeatureClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;Landroid/os/IBinder;Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;ILjava/lang/String;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;II)V

    .line 841
    iget-object p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$5;

    invoke-direct {v0, p0, v11, v1, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$5;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILcom/android/server/biometrics/sensors/face/sense/FaceGetFeatureClient;I)V

    invoke-virtual {p2, v1, v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public final synthetic lambda$scheduleInternalCleanup$14(ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V
    .locals 10

    .line 861
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    .line 863
    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/FaceInternalCleanupClient;

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 864
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v2

    iget-object v3, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    invoke-virtual {v3}, Landroid/content/Context;->getOpPackageName()Ljava/lang/String;

    move-result-object v4

    iget v5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    const/4 v3, 0x3

    const/4 v6, 0x0

    .line 865
    invoke-virtual {p0, v3, v6}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v6

    iget-object v7, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    iget v3, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    .line 868
    invoke-static {v3}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;

    move-result-object v8

    iget-object v9, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mAuthenticatorIds:Ljava/util/Map;

    move v3, p1

    invoke-direct/range {v0 .. v9}, Lcom/android/server/biometrics/sensors/face/sense/FaceInternalCleanupClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;ILjava/lang/String;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;Lcom/android/server/biometrics/sensors/BiometricUtils;Ljava/util/Map;)V

    .line 869
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    new-instance v1, Lcom/android/server/biometrics/sensors/ClientMonitorCompositeCallback;

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    filled-new-array {p2, p0}, [Lcom/android/server/biometrics/sensors/ClientMonitorCallback;

    move-result-object p0

    invoke-direct {v1, p0}, Lcom/android/server/biometrics/sensors/ClientMonitorCompositeCallback;-><init>([Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    invoke-virtual {p1, v0, v1}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public final synthetic lambda$scheduleRemove$9(ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;ILjava/lang/String;)V
    .locals 14

    move-object/from16 v0, p2

    .line 709
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v1

    const/4 v2, 0x0

    if-nez v1, :cond_0

    .line 710
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    const/4 p0, 0x1

    .line 712
    :try_start_0
    invoke-interface {v0, p0, v2}, Landroid/hardware/face/IFaceServiceReceiver;->onError(II)V
    :try_end_0
    .catch Landroid/os/RemoteException; {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    move-object p0, v0

    .line 715
    invoke-virtual {p0}, Landroid/os/RemoteException;->printStackTrace()V

    return-void

    .line 719
    :cond_0
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    .line 721
    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/FaceRemovalClient;

    move-object v3, v1

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 722
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v4

    move-object v5, v4

    new-instance v4, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;

    invoke-direct {v4, v0}, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;-><init>(Landroid/hardware/face/IFaceServiceReceiver;)V

    iget v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    .line 724
    invoke-static {v0}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;

    move-result-object v8

    iget v9, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    const/4 v0, 0x4

    .line 725
    invoke-virtual {p0, v0, v2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v10

    iget-object v11, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    iget-object v12, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mAuthenticatorIds:Ljava/util/Map;

    const/4 v13, 0x3

    move v6, p1

    move-object/from16 v7, p5

    move-object v0, v3

    move-object v2, v5

    move-object/from16 v3, p3

    move/from16 v5, p4

    invoke-direct/range {v0 .. v13}, Lcom/android/server/biometrics/sensors/face/sense/FaceRemovalClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;Landroid/os/IBinder;Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;IILjava/lang/String;Lcom/android/server/biometrics/sensors/BiometricUtils;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;Ljava/util/Map;I)V

    .line 728
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    invoke-virtual {v1, v0, p0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public final synthetic lambda$scheduleRemoveAll$10(ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;Ljava/lang/String;)V
    .locals 14

    move-object/from16 v0, p2

    .line 736
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v1

    const/4 v2, 0x0

    if-nez v1, :cond_0

    .line 737
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    const/4 p0, 0x1

    .line 739
    :try_start_0
    invoke-interface {v0, p0, v2}, Landroid/hardware/face/IFaceServiceReceiver;->onError(II)V
    :try_end_0
    .catch Landroid/os/RemoteException; {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    move-object p0, v0

    .line 742
    invoke-virtual {p0}, Landroid/os/RemoteException;->printStackTrace()V

    return-void

    .line 746
    :cond_0
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    .line 749
    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/FaceRemovalClient;

    move-object v3, v1

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 750
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v4

    move-object v5, v4

    new-instance v4, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;

    invoke-direct {v4, v0}, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;-><init>(Landroid/hardware/face/IFaceServiceReceiver;)V

    iget v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    .line 753
    invoke-static {v0}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;

    move-result-object v8

    iget v9, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    const/4 v0, 0x4

    .line 754
    invoke-virtual {p0, v0, v2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v10

    iget-object v11, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    iget-object v12, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mAuthenticatorIds:Ljava/util/Map;

    const/4 v13, 0x3

    move-object v2, v5

    const/4 v5, 0x0

    move v6, p1

    move-object/from16 v7, p4

    move-object v0, v3

    move-object/from16 v3, p3

    invoke-direct/range {v0 .. v13}, Lcom/android/server/biometrics/sensors/face/sense/FaceRemovalClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;Landroid/os/IBinder;Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;IILjava/lang/String;Lcom/android/server/biometrics/sensors/BiometricUtils;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;Ljava/util/Map;I)V

    .line 757
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    invoke-virtual {v1, v0, p0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public final synthetic lambda$scheduleResetLockout$11(II[B)V
    .locals 9

    .line 764
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    if-nez v0, :cond_0

    .line 765
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    .line 767
    :cond_0
    invoke-virtual {p0, p2, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getEnrolledFaces(II)Ljava/util/List;

    move-result-object p2

    invoke-interface {p2}, Ljava/util/List;->isEmpty()Z

    move-result p2

    if-eqz p2, :cond_1

    .line 768
    new-instance p0, Ljava/lang/StringBuilder;

    const-string p2, "Ignoring lockout reset, no templates enrolled for user: "

    invoke-direct {p0, p2}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {p0, p1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {p0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p0

    const-string p1, "SenseProvider"

    invoke-static {p1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I

    return-void

    .line 772
    :cond_1
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    .line 774
    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/FaceResetLockoutClient;

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 775
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v2

    iget-object p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    invoke-virtual {p2}, Landroid/content/Context;->getOpPackageName()Ljava/lang/String;

    move-result-object v4

    iget v5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    const/4 p2, 0x0

    .line 776
    invoke-virtual {p0, p2, p2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v6

    iget-object v7, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    move v3, p1

    move-object v8, p3

    invoke-direct/range {v0 .. v8}, Lcom/android/server/biometrics/sensors/face/sense/FaceResetLockoutClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;ILjava/lang/String;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;[B)V

    .line 779
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    invoke-virtual {p1, v0, p0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public final synthetic lambda$scheduleRevokeChallenge$4(ILandroid/os/IBinder;Ljava/lang/String;)V
    .locals 10

    .line 542
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    if-nez v0, :cond_0

    .line 543
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    return-void

    .line 546
    :cond_0
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->decrementChallengeCount()I

    move-result v0

    const-string v1, "SenseProvider"

    if-nez v0, :cond_1

    .line 553
    const-string/jumbo v0, "scheduleRevokeChallenge executing - no active clients"

    invoke-static {v1, v0}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    const/4 v0, 0x0

    .line 554
    iput-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCache:Lcom/android/server/biometrics/sensors/face/sense/FaceGenerateChallengeClient;

    .line 556
    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/FaceRevokeChallengeClient;

    iget-object v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 557
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v3

    iget v7, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    const/4 v0, 0x0

    .line 558
    invoke-virtual {p0, v0, v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v8

    iget-object v9, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    move v5, p1

    move-object v4, p2

    move-object v6, p3

    invoke-direct/range {v1 .. v9}, Lcom/android/server/biometrics/sensors/face/sense/FaceRevokeChallengeClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;Landroid/os/IBinder;ILjava/lang/String;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;)V

    .line 561
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    new-instance p2, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$3;

    invoke-direct {p2, p0, v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$3;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Lcom/android/server/biometrics/sensors/face/sense/FaceRevokeChallengeClient;)V

    invoke-virtual {p1, v1, p2}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void

    .line 548
    :cond_1
    new-instance p1, Ljava/lang/StringBuilder;

    const-string/jumbo p2, "scheduleRevokeChallenge skipped - challenge still in use: "

    invoke-direct {p1, p2}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mGeneratedChallengeCount:Ljava/util/List;

    invoke-virtual {p1, p0}, Ljava/lang/StringBuilder;->append(Ljava/lang/Object;)Ljava/lang/StringBuilder;

    invoke-virtual {p1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p0

    invoke-static {v1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I

    return-void
.end method

.method public final synthetic lambda$scheduleSetFeature$12(IILandroid/os/IBinder;Landroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;IZ[B)V
    .locals 14

    .line 788
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getDaemon(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    if-nez v0, :cond_0

    .line 789
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    return-void

    :cond_0
    move/from16 v0, p2

    .line 792
    invoke-virtual {p0, v0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getEnrolledFaces(II)Ljava/util/List;

    move-result-object v0

    .line 793
    invoke-interface {v0}, Ljava/util/List;->isEmpty()Z

    move-result v1

    if-eqz v1, :cond_1

    .line 794
    new-instance p0, Ljava/lang/StringBuilder;

    const-string v0, "Ignoring setFeature, no templates enrolled for user: "

    invoke-direct {p0, v0}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {p0, p1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {p0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p0

    const-string v0, "SenseProvider"

    invoke-static {v0, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I

    return-void

    .line 798
    :cond_1
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleUpdateActiveUserWithoutHandler(I)V

    const/4 v1, 0x0

    .line 800
    invoke-interface {v0, v1}, Ljava/util/List;->get(I)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/hardware/face/Face;

    invoke-virtual {v0}, Landroid/hardware/face/Face;->getBiometricId()I

    move-result v13

    .line 801
    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/FaceSetFeatureClient;

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 802
    invoke-virtual/range {p0 .. p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v2

    new-instance v4, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;

    move-object/from16 v3, p4

    invoke-direct {v4, v3}, Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;-><init>(Landroid/hardware/face/IFaceServiceReceiver;)V

    iget v7, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    iget-object v3, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    iget-object v6, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    .line 803
    invoke-static {v3, v6}, Lcom/android/server/biometrics/log/BiometricLogger;->ofUnknown(Landroid/content/Context;Landroid/os/Handler;)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v8

    iget-object v9, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    move v5, p1

    move-object/from16 v3, p3

    move-object/from16 v6, p5

    move/from16 v10, p6

    move/from16 v11, p7

    move-object/from16 v12, p8

    invoke-direct/range {v0 .. v13}, Lcom/android/server/biometrics/sensors/face/sense/FaceSetFeatureClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;Landroid/os/IBinder;Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;ILjava/lang/String;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;IZ[BI)V

    .line 806
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    invoke-virtual {v1, v0, p0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public final synthetic lambda$startPreparedClient$15(I)V
    .locals 0

    .line 889
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->startPreparedClient(I)V

    return-void
.end method

.method public scheduleAuthenticate(Landroid/os/IBinder;JILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;Landroid/hardware/face/FaceAuthenticateOptions;ZIZ)J
    .locals 12

    .line 692
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mRequestCounter:Ljava/util/concurrent/atomic/AtomicLong;

    invoke-virtual {v1}, Ljava/util/concurrent/atomic/AtomicLong;->incrementAndGet()J

    move-result-wide v7

    move-object v0, p0

    move-object v1, p1

    move-wide v2, p2

    move/from16 v4, p4

    move-object/from16 v5, p5

    move-object/from16 v6, p6

    move/from16 v9, p7

    move/from16 v10, p8

    move/from16 v11, p9

    .line 694
    invoke-virtual/range {v0 .. v11}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleAuthenticate(Landroid/os/IBinder;JILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;Landroid/hardware/face/FaceAuthenticateOptions;JZIZ)V

    return-wide v7
.end method

.method public scheduleAuthenticate(Landroid/os/IBinder;JILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;Landroid/hardware/face/FaceAuthenticateOptions;JZIZ)V
    .locals 14

    .line 668
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda6;

    move-object v2, p0

    move-object v4, p1

    move-wide/from16 v8, p2

    move/from16 v11, p4

    move-object/from16 v7, p5

    move-object/from16 v3, p6

    move-wide/from16 v5, p7

    move/from16 v10, p9

    move/from16 v12, p10

    move/from16 v13, p11

    invoke-direct/range {v1 .. v13}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda6;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Landroid/hardware/face/FaceAuthenticateOptions;Landroid/os/IBinder;JLcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;JZIIZ)V

    invoke-virtual {v0, v1}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public scheduleEnroll(ILandroid/os/IBinder;[BILandroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;[ILandroid/view/Surface;ZLandroid/hardware/face/FaceEnrollOptions;)J
    .locals 11

    .line 580
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mRequestCounter:Ljava/util/concurrent/atomic/AtomicLong;

    invoke-virtual {p1}, Ljava/util/concurrent/atomic/AtomicLong;->incrementAndGet()J

    move-result-wide v7

    .line 581
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda1;

    move-object v1, p0

    move-object v4, p2

    move-object v5, p3

    move v2, p4

    move-object/from16 v3, p5

    move-object/from16 v6, p6

    move-object/from16 v9, p7

    move-object/from16 v10, p8

    invoke-direct/range {v0 .. v10}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda1;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;[BLjava/lang/String;J[ILandroid/view/Surface;)V

    invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-wide v7
.end method

.method public scheduleFaceDetect(Landroid/os/IBinder;Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;Landroid/hardware/face/FaceAuthenticateOptions;I)J
    .locals 0

    .line 653
    new-instance p0, Ljava/lang/IllegalStateException;

    const-string p1, "Face detect not supported by IBiometricsFace@1.0. Did youforget to check the supportsFaceDetection flag?"

    invoke-direct {p0, p1}, Ljava/lang/IllegalStateException;-><init>(Ljava/lang/String;)V

    throw p0
.end method

.method public scheduleGenerateChallenge(IILandroid/os/IBinder;Landroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;)V
    .locals 8

    .line 498
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda8;

    move-object v2, p0

    move v5, p1

    move v3, p2

    move-object v6, p3

    move-object v4, p4

    move-object v7, p5

    invoke-direct/range {v1 .. v7}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda8;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/hardware/face/IFaceServiceReceiver;ILandroid/os/IBinder;Ljava/lang/String;)V

    invoke-virtual {v0, v1}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public scheduleGetFeature(ILandroid/os/IBinder;IILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;Ljava/lang/String;)V
    .locals 9

    .line 813
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;

    move-object v2, p0

    move v5, p1

    move-object v6, p2

    move v3, p3

    move v8, p4

    move-object v4, p5

    move-object v7, p6

    invoke-direct/range {v1 .. v8}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;ILandroid/os/IBinder;Ljava/lang/String;I)V

    invoke-virtual {v0, v1}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public scheduleInternalCleanup(IILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V
    .locals 0

    .line 877
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    invoke-virtual {p0, p2, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleInternalCleanup(ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public scheduleInternalCleanup(IILcom/android/server/biometrics/sensors/ClientMonitorCallback;Z)V
    .locals 0

    .line 883
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricStateCallback:Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    invoke-virtual {p0, p2, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleInternalCleanup(ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public final scheduleInternalCleanup(ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V
    .locals 2

    .line 860
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda7;

    invoke-direct {v1, p0, p1, p2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda7;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    invoke-virtual {v0, v1}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public scheduleRemove(ILandroid/os/IBinder;IILandroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;)V
    .locals 7

    .line 708
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda4;

    move-object v1, p0

    move-object v4, p2

    move v5, p3

    move v2, p4

    move-object v3, p5

    move-object v6, p6

    invoke-direct/range {v0 .. v6}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda4;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;ILjava/lang/String;)V

    invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public scheduleRemoveAll(ILandroid/os/IBinder;ILandroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;)V
    .locals 6

    .line 735
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda10;

    move-object v1, p0

    move-object v4, p2

    move v2, p3

    move-object v3, p4

    move-object v5, p5

    invoke-direct/range {v0 .. v5}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda10;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/hardware/face/IFaceServiceReceiver;Landroid/os/IBinder;Ljava/lang/String;)V

    invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public scheduleResetLockout(II[B)V
    .locals 2

    .line 763
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda14;

    invoke-direct {v1, p0, p2, p1, p3}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda14;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;II[B)V

    invoke-virtual {v0, v1}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public scheduleRevokeChallenge(IILandroid/os/IBinder;Ljava/lang/String;J)V
    .locals 0

    .line 541
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance p5, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda3;

    invoke-direct {p5, p0, p2, p3, p4}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda3;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILandroid/os/IBinder;Ljava/lang/String;)V

    invoke-virtual {p1, p5}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public scheduleSetFeature(ILandroid/os/IBinder;IIZ[BLandroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;)V
    .locals 11

    .line 787
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda0;

    move-object v2, p0

    move v4, p1

    move-object v5, p2

    move v3, p3

    move v8, p4

    move/from16 v9, p5

    move-object/from16 v10, p6

    move-object/from16 v6, p7

    move-object/from16 v7, p8

    invoke-direct/range {v1 .. v10}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda0;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;IILandroid/os/IBinder;Landroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;IZ[B)V

    invoke-virtual {v0, v1}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public final scheduleUpdateActiveUserWithoutHandler(I)V
    .locals 11

    .line 994
    iget v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    invoke-virtual {p0, v0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getEnrolledFaces(II)Ljava/util/List;

    move-result-object v0

    invoke-interface {v0}, Ljava/util/List;->isEmpty()Z

    move-result v0

    xor-int/lit8 v9, v0, 0x1

    .line 995
    new-instance v1, Lcom/android/server/biometrics/sensors/face/sense/FaceUpdateActiveUserClient;

    iget-object v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    .line 996
    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getLazyDaemonForUser(I)Ljava/util/function/Supplier;

    move-result-object v3

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;

    invoke-virtual {v0}, Landroid/content/Context;->getOpPackageName()Ljava/lang/String;

    move-result-object v5

    iget v6, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I

    const/4 v0, 0x0

    .line 997
    invoke-virtual {p0, v0, v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->createLogger(II)Lcom/android/server/biometrics/log/BiometricLogger;

    move-result-object v7

    iget-object v8, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mBiometricContext:Lcom/android/server/biometrics/log/BiometricContext;

    iget-object v10, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mAuthenticatorIds:Ljava/util/Map;

    move v4, p1

    invoke-direct/range {v1 .. v10}, Lcom/android/server/biometrics/sensors/face/sense/FaceUpdateActiveUserClient;-><init>(Landroid/content/Context;Ljava/util/function/Supplier;ILjava/lang/String;ILcom/android/server/biometrics/log/BiometricLogger;Lcom/android/server/biometrics/log/BiometricContext;ZLjava/util/Map;)V

    .line 1000
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$6;

    invoke-direct {v0, p0, v4}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$6;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)V

    invoke-virtual {p1, v1, v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->scheduleClientMonitor(Lcom/android/server/biometrics/sensors/BaseClientMonitor;Lcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    return-void
.end method

.method public setTestHalEnabled(Z)V
    .locals 0

    .line 1146
    iput-boolean p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mTestHalEnabled:Z

    return-void
.end method

.method public startPreparedClient(II)V
    .locals 1

    .line 888
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda13;

    invoke-direct {v0, p0, p2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda13;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)V

    invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

# virtual methods
.method public getServiceProviderWrapper()Lcom/android/server/biometrics/sensors/face/IServiceProviderWrapper;
    .locals 0

    return-object p0
.end method
