.class public Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;
.super Ljava/lang/Object;
.source "SenseProvider.java"

# interfaces
.implements Landroid/content/ServiceConnection;


# instance fields
.field public mUserId:I

.field public final synthetic this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;


# direct methods
.method public static synthetic $r8$lambda$9k5wBPwTs8dDu9O1OFaP5IZSTr4(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;)V
    .locals 0

    .line 0
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->lambda$onServiceConnected$0()V

    return-void
.end method

.method public static synthetic $r8$lambda$nC6ZcO_u0KntQpm1Re-movqxORg(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;)V
    .locals 0

    .line 0
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->lambda$onServiceDisconnected$1()V

    return-void
.end method

.method public constructor <init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)V
    .locals 0

    .line 1016
    iput-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    .line 1017
    iput p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->mUserId:I

    return-void
.end method


# virtual methods
.method public final synthetic lambda$onServiceConnected$0()V
    .locals 0

    .line 1030
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->updateSchedule()V

    return-void
.end method

.method public final synthetic lambda$onServiceDisconnected$1()V
    .locals 0

    .line 1052
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->updateResetSchedule()V

    return-void
.end method

.method public onServiceConnected(Landroid/content/ComponentName;Landroid/os/IBinder;)V
    .locals 2

    .line 1022
    const-string p1, "SenseProvider"

    new-instance v0, Ljava/lang/StringBuilder;

    const-string v1, "Service connected : "

    invoke-direct {v0, v1}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->mUserId:I

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v0

    invoke-static {p1, v0}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    .line 1023
    invoke-static {p2}, Lvendor/aospa/biometrics/face/ISenseService$Stub;->asInterface(Landroid/os/IBinder;)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object p1

    if-eqz p1, :cond_0

    .line 1025
    iget-object p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iget-object p2, p2, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mServices:Landroid/util/SparseArray;

    monitor-enter p2

    .line 1027
    :try_start_0
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmHalResultController(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;

    move-result-object v0

    invoke-interface {p1, v0}, Lvendor/aospa/biometrics/face/ISenseService;->setCallback(Lvendor/aospa/biometrics/face/ISenseServiceReceiver;)V

    .line 1028
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iget-object v0, v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mServices:Landroid/util/SparseArray;

    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->mUserId:I

    invoke-virtual {v0, v1, p1}, Landroid/util/SparseArray;->put(ILjava/lang/Object;)V

    .line 1029
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmHandler(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Landroid/os/Handler;

    move-result-object p1

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection$$ExternalSyntheticLambda1;

    invoke-direct {v0, p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection$$ExternalSyntheticLambda1;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;)V

    invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z
    :try_end_0
    .catch Landroid/os/RemoteException; {:try_start_0 .. :try_end_0} :catch_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    goto :goto_0

    :catchall_0
    move-exception p0

    goto :goto_1

    :catch_0
    move-exception p1

    .line 1033
    :try_start_1
    invoke-virtual {p1}, Landroid/os/RemoteException;->printStackTrace()V

    .line 1035
    :goto_0
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    const/4 p1, 0x0

    invoke-static {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fputmIsBinding(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Z)V

    .line 1036
    monitor-exit p2

    goto :goto_2

    :goto_1
    monitor-exit p2
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    throw p0

    :cond_0
    :goto_2
    return-void
.end method

.method public onServiceDisconnected(Landroid/content/ComponentName;)V
    .locals 1

    .line 1047
    new-instance p1, Ljava/lang/StringBuilder;

    const-string v0, "Service disconnected : "

    invoke-direct {p1, v0}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    iget v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->mUserId:I

    invoke-virtual {p1, v0}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {p1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p1

    const-string v0, "SenseProvider"

    invoke-static {v0, p1}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    .line 1048
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iget-object p1, p1, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mServices:Landroid/util/SparseArray;

    iget v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->mUserId:I

    invoke-virtual {p1, v0}, Landroid/util/SparseArray;->remove(I)V

    .line 1049
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    const/4 v0, 0x0

    invoke-static {p1, v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fputmIsBinding(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;Z)V

    .line 1050
    iget p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->mUserId:I

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmCurrentUserId(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)I

    move-result v0

    if-ne p1, v0, :cond_0

    .line 1051
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmHandler(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Landroid/os/Handler;

    move-result-object p1

    new-instance v0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection$$ExternalSyntheticLambda0;

    invoke-direct {v0, p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection$$ExternalSyntheticLambda0;-><init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;)V

    invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    .line 1055
    :cond_0
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmContext(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Landroid/content/Context;

    move-result-object p1

    invoke-virtual {p1, p0}, Landroid/content/Context;->unbindService(Landroid/content/ServiceConnection;)V

    return-void
.end method

.method public updateResetSchedule()V
    .locals 3

    .line 1059
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmScheduler(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Lcom/android/server/biometrics/sensors/BiometricScheduler;

    move-result-object v0

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->getCurrentClient()Lcom/android/server/biometrics/sensors/BaseClientMonitor;

    move-result-object v0

    if-eqz v0, :cond_0

    .line 1060
    instance-of v1, v0, Lcom/android/server/biometrics/sensors/ErrorConsumer;

    if-eqz v1, :cond_0

    .line 1061
    check-cast v0, Lcom/android/server/biometrics/sensors/ErrorConsumer;

    const/4 v1, 0x5

    const/4 v2, 0x0

    .line 1062
    invoke-interface {v0, v1, v2}, Lcom/android/server/biometrics/sensors/ErrorConsumer;->onError(II)V

    .line 1064
    :cond_0
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->mUserId:I

    invoke-virtual {v0, v1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    .line 1065
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmScheduler(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Lcom/android/server/biometrics/sensors/BiometricScheduler;

    move-result-object v0

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->recordCrashState()V

    .line 1066
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmScheduler(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Lcom/android/server/biometrics/sensors/BiometricScheduler;

    move-result-object p0

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->reset()V

    return-void
.end method

.method public updateSchedule()V
    .locals 10

    .line 1041
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->mUserId:I

    const/4 v2, 0x0

    invoke-static {v0, v1, v2}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$mscheduleInternalCleanup(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILcom/android/server/biometrics/sensors/ClientMonitorCallback;)V

    .line 1042
    iget-object v3, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {v3}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmSensorId(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)I

    move-result v4

    new-instance v5, Landroid/os/Binder;

    invoke-direct {v5}, Landroid/os/Binder;-><init>()V

    iget v6, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->mUserId:I

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$SenseServiceConnection;->this$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    invoke-static {p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->-$$Nest$fgetmContext(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;)Landroid/content/Context;

    move-result-object p0

    invoke-virtual {p0}, Landroid/content/Context;->getOpPackageName()Ljava/lang/String;

    move-result-object v9

    const/4 v7, 0x1

    const/4 v8, 0x0

    invoke-virtual/range {v3 .. v9}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->scheduleGetFeature(ILandroid/os/IBinder;IILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;Ljava/lang/String;)V

    return-void
.end method
