package id.ppa.radar

import android.Manifest.permission.ACCESS_FINE_LOCATION
import android.annotation.SuppressLint
import android.app.*
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.*
import com.google.android.gms.location.*
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit.SECONDS
import kotlin.math.ceil

fun intervalSeconds(still:Boolean,low:Boolean):Long = if(low) 35 else if(still) 30 else 12

private const val CHANNEL="live-radar"
private const val TITLE="PPA Connect — Live Radar Aktif"
private fun now()=SystemClock.elapsedRealtime()
fun allowed(c:Context):Boolean {
    val manager=c.getSystemService(NotificationManager::class.java)
    return c.checkSelfPermission(ACCESS_FINE_LOCATION)==PackageManager.PERMISSION_GRANTED &&
        manager.areNotificationsEnabled() && manager.getNotificationChannel(CHANNEL)?.importance!=NotificationManager.IMPORTANCE_NONE
}

class RadarService:Service(){
    private val main=Handler(Looper.getMainLooper())
    private val io=Executors.newSingleThreadScheduledExecutor()
    private val fused by lazy {LocationServices.getFusedLocationProviderClient(this)}
    private val notifications by lazy {getSystemService(NotificationManager::class.java)}
    private val connectivity by lazy {getSystemService(ConnectivityManager::class.java)}
    private lateinit var api:Api
    private lateinit var fence:Fence
    private lateinit var projection:JSONObject
    private var lastMotion:MotionFix?=null
    private var shift=0
    private var key=""
    private var sequence=0L
    @Volatile private var ended=false
    @Volatile private var deadline=Long.MAX_VALUE
    private var resumeAt=0L
    private var finalEnd=0L
    @Volatile private var onBreak=false
    private val retry=RetryWindow()
    private val noticeCheck=NoticeCheck()
    private val lunchWake by lazy { ShiftWake(this) }

    // A wake hint may recheck an existing session only. It cannot start a new share.
    fun wakeForLunch(){
        if(ended) return
        val lease=briefWake(this)
        runCatching {
            io.execute {
                try {
                    if(!ended && resumeAt>0L && now()>=resumeAt) guarded { tick() }
                } finally { lease?.releaseSafely() }
            }
        }.onFailure { lease?.releaseSafely() }
    }

    override fun onTaskRemoved(rootIntent:Intent?){
        super.onTaskRemoved(rootIntent)
        // Keep this user-started foreground service and its single GPS subscription.
        if(!ended) runCatching { io.execute { if(key.isNotEmpty()) guarded { tick() } } }
    }
    private val providerRetry=RetryWindow()
    private var reconnect=false
    private var refreshed=false
    private var waitingForNetwork=false
    private var watching=false
    private val networkEvents=object:ConnectivityManager.NetworkCallback(){
        override fun onCapabilitiesChanged(network:android.net.Network,caps:NetworkCapabilities){
            if(ended || !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) return
            runCatching {
                io.execute {
                    if(!ended && retryOnNetwork(reconnect,network==connectivity.activeNetwork,waitingForNetwork)){
                        waitingForNetwork=false
                        retry.clear()
                        guarded { tick() }
                    }
                }
            }
        }
    }
    private var freshAfter=0L
    private var gpsOff=false
    private var interval=0L
    private var lastSignal=0L
    private var lastProviderContact=0L
    private var previous:Location?=null
    @Volatile private var callback:LocationCallback?=null

    override fun onBind(intent:Intent?)=null

    private fun notification():Notification {
        val flags=PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        val stop=PendingIntent.getService(this,1,Intent(this,javaClass).setAction("stop"),flags)
        val open=PendingIntent.getActivity(this,2,Intent(this,MainActivity::class.java),flags)
        val body=if(onBreak) "GPS mati selama istirahat. Lanjut setelah 13.00 WITA." else "Lokasi Anda sedang dibagikan selama jam kerja."
        val detail=when {
            onBreak -> body
            reconnect -> "Koneksi terputus. Menunggu jaringan dan GPS baru."
            gpsOff -> "GPS mati. Aktifkan lokasi untuk melanjutkan."
            Session.prompt!=null -> "Konfirmasi admin · buka aplikasi untuk menjawab"
            else -> body
        }
        return Notification.Builder(this,CHANNEL).setContentTitle(if(onBreak) "PPA Connect — Istirahat" else TITLE).setContentText(detail)
            .setSmallIcon(android.R.drawable.ic_menu_mylocation).setOnlyAlertOnce(Session.prompt==null).setOngoing(true).setContentIntent(open).setDeleteIntent(stop)
            .apply { if(Build.VERSION.SDK_INT>=31) setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE) }
            .addAction(Notification.Action.Builder(null,"Hentikan Berbagi",stop).build()).build()
    }

    override fun onStartCommand(intent:Intent?,flags:Int,startId:Int):Int {
        if(intent==null || intent.action=="stop" || Session.api==null){
            finish("Berbagi dihentikan.")
            return START_NOT_STICKY
        }
        if(Session.service!=null || ended) return START_NOT_STICKY
        try {
            notifications.createNotificationChannel(NotificationChannel(CHANNEL,"Live Radar",NotificationManager.IMPORTANCE_DEFAULT))
            check(ReleaseIntegrity.verified(this))
            check(allowed(this))
            api=Session.api!!
            Session.service=this
            Session.last=0
            Session.gps="Menunggu"
            Session.network="Memeriksa"
            Session.message="Memeriksa shift…"
            if(Build.VERSION.SDK_INT>=29)
                startForeground(10,notification(),android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
            else startForeground(10,notification())
            watching=runCatching { connectivity.registerDefaultNetworkCallback(networkEvents) }.isSuccess
            io.execute {begin(intent.getBooleanExtra("stationary",false),intent.getBooleanExtra("autoResume",false),intent.getBooleanExtra("includeMusala",false))}
        } catch(e:Exception){finish("Izin lokasi atau notifikasi tidak tersedia.")}
        return START_NOT_STICKY
    }

    private fun begin(stationary:Boolean,autoResume:Boolean,includeMusala:Boolean){
        try {
            val info=api.request(RADIUS)
            if(info.optDouble("seconds",0.0)<=0.0) return finish(info.optString("status","Belum ada shift hari ini"))
            check(info.getInt("protocol")==10)
            val plan=info.getJSONObject("plan")
            val policy=if(includeMusala) {
                if(info.optString("musala_policy")!="wara-k6-include-musala-v1")
                    return finish("Pilihan area musala belum tersedia. Mulai ulang tanpa pilihan ini.")
                info.getString("musala_policy")
            } else plan.getString("policy")
            fence=Fence(plan,includeMusala)
            projection=plan.getJSONObject("projection")
            shift=info.getInt("shift")
            if(ended) return
            val sent=now()
            val start=api.request("$RADIUS/start",JSONObject().put("shift",shift).put("precise",true)
                .put("stationary",stationary).put("auto_resume",autoResume).put("scope",plan.getString("scope"))
                .put("version",plan.getString("version")).put("accepted_policy",policy))
            key=start.getString("key")
            if(ended) return
            if(autoResume && start.has("resume_in")){
                // Count from receipt for resumption, from request for stopping.
                resumeAt=now()+(start.getDouble("resume_in")*1000).toLong()+1000
                finalEnd=sent+(start.getDouble("end_in")*1000).toLong()
                if(!ended && resumeAt < finalEnd) lunchWake.schedule(resumeAt)
            }
            limit(sent,start)
            Session.network="Terhubung"
            Session.message="Menunggu dua bacaan aman"
            lastSignal=now()
            freshAfter=now()
            if(gps()) subscribe(12) else guarded { }
            if(ended) return
            io.scheduleWithFixedDelay({guarded{tick()}},1,1,SECONDS)
        } catch(e:Refused){refused(e)}
        catch(e:Exception){finish("Periksa koneksi dan ketersediaan peta Wara.")}
    }

    private fun refused(e:Refused){
        if(e.status==401 && Session.api===api) Session.api=null
        finish(when(e.status){
            401 -> "Sesi berakhir. Silakan masuk kembali."
            409 -> "Sesi diganti atau server dimulai ulang. Mulai lagi saat shift aktif."
            else -> "Sesi berakhir. Periksa login dan shift."
        })
    }

    @Synchronized private fun releaseGps(){
        val old=callback
        callback=null
        old?.let{runCatching {fused.removeLocationUpdates(it)}}
        interval=0
        previous=null
        lastMotion=null
    }

    private fun disableGps(){
        gpsOff=true
        releaseGps()
        Session.gps="Nonaktif"
        send(null,true)
        if(!ended && !onBreak){
            Session.message="GPS mati · aktifkan Lokasi di HP"
            notifications.notify(10,notification())
        }
    }

    private fun limit(sent:Long,result:JSONObject){
        deadline=minOf(deadline,sent+(result.getDouble("seconds")*1000).toLong())
        main.removeCallbacks(endShift)
        main.postDelayed(endShift,maxOf(0,deadline-now()))
    }
    private val endShift=Runnable{
        if(!ended) io.execute {guarded { }}
    }
    // Serialized with location callbacks. The fused request itself expires at noon.
    private fun pauseForLunch():Boolean {
        val state=phase(now(),deadline,resumeAt,finalEnd)
        if(state==ShiftPhase.WORK) return false
        if(state==ShiftPhase.END){
            finish("Jeda atau akhir shift. Berbagi berhenti.")
            return true
        }
        if(!onBreak){
            onBreak=true
            releaseGps()
            Session.last=0
            Session.prompt=null
            Session.gps="Nonaktif"
            Session.message="Istirahat · GPS dijeda sampai 13.00 WITA"
            notifications.notify(10,notification())
        }
        if(state==ShiftPhase.PAUSE) return true
        deadline=finalEnd
        resumeAt=0
        lunchWake.cancel()
        reconnect=true
        retry.clear()
        Session.message="Memeriksa kembali shift dan sesi…"
        return false
    }
    private fun active():Boolean {
        if(ended) return false
        if(!allowed(this) || Session.api!==api){
            finish("Izin atau sesi berakhir.")
            return false
        }
        return !pauseForLunch()
    }

    @SuppressLint("MissingPermission")
    @Synchronized private fun subscribe(seconds:Long,force:Boolean=false){
        if(!active() || (!force && interval==seconds)) return
        interval=seconds
        callback?.let{fused.removeLocationUpdates(it)}
        val listener=object:LocationCallback(){
            override fun onLocationResult(result:LocationResult){
                val fix=result.lastLocation ?: return
                if(!ended && callback===this) {
                    // Hold only for this asynchronous handoff and upload, never between fixes.
                    val lease=briefWake(this@RadarService)
                    runCatching {
                        io.execute {
                            try { if(callback===this) guarded {sample(fix)} }
                            finally { lease?.releaseSafely() }
                        }
                    }.onFailure { lease?.releaseSafely() }
                }
            }
        }
        callback=listener
        lastProviderContact=now()
        val req=LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY,seconds*1000)
            .setMaxUpdateAgeMillis(0).setMinUpdateIntervalMillis(seconds*1000)
            .setWaitForAccurateLocation(false).setMaxUpdateDelayMillis(0)
            .setDurationMillis(maxOf(1,deadline-now())).build()
        fused.requestLocationUpdates(req,listener,main.looper)
            .addOnFailureListener { error ->
                if (!ended && callback===listener) runCatching {
                    io.execute {
                        if (callback!==listener || ended) return@execute
                        if (error is SecurityException || !allowed(this)) {
                            finish("Izin lokasi dicabut.")
                        } else {
                            // Play Services can disconnect while the screen is off.
                            releaseGps()
                            providerRetry.failed(now())
                            Session.gps="Mencoba GPS kembali"
                            guarded { send(null,true) }
                        }
                    }
                }
            }
    }

    private fun online()=connectivity.getNetworkCapabilities(connectivity.activeNetwork)
        ?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)==true
    private fun gps()=getSystemService(LocationManager::class.java).isProviderEnabled(LocationManager.GPS_PROVIDER)
    private fun guarded(block:()->Unit){
        try {
            if(!active()) return
            if(now()-lastSignal>5000){
                // A transient empty system list is not proof of dismissal.
                // The explicit stop/delete intent and revoked permissions still stop immediately.
                when(noticeCheck.check(now(),notifications.activeNotifications.any{it.id==10})){
                    NoticeState.STOP -> return finish("Notifikasi tidak tersedia. Berbagi dihentikan.")
                    NoticeState.WAIT -> return
                    NoticeState.OK -> Unit
                }
            }
            if(now()<retry.next) return
            if(BuildConfig.ORIGIN!="https://localhost:8443" && !online()){
                waitingForNetwork=true
                return disconnected()
            }
            waitingForNetwork=false
            val enabled=gps()
            if(!enabled && !gpsOff && !onBreak && !reconnect) return disableGps()
            if(reconnect || (gpsOff && enabled) || now()-lastSignal>=44000){
                releaseGps()
                send(null,true)
                if(!active() || resumeAt!=0L && onBreak) return
                onBreak=false
                reconnect=false
                gpsOff=!enabled
                freshAfter=now()
                Session.gps=if(enabled) "Mencari sinyal" else "Nonaktif"
                Session.message=if(enabled) "Menunggu GPS baru" else "GPS mati · aktifkan Lokasi di HP"
                notifications.notify(10,notification())
                if(enabled) subscribe(12,true)
                return
            }
            if(!enabled) return
            if(callback==null && now()>=providerRetry.next){
                freshAfter=now()
                subscribe(12,true)
                return
            }
            block()
        } catch(e:Refused){
            if(resumeAt>0 && now()>=deadline && e.status==403) active()
            else if(e.status>=500 || e.status==429 || e.status==408) disconnected()
            else refused(e)
        } catch(e:java.io.IOException){disconnected()}
        catch(e:Exception){finish("GPS dihentikan. Periksa izin atau konfigurasi.")}
    }
    private fun disconnected(){
        if(ended) return
        releaseGps()
        val changed=!reconnect
        reconnect=true
        Session.gps="Dijeda"
        Session.network="Koneksi terputus"
        Session.message="Menunggu koneksi dan GPS baru"
        retry.failed(now())
        prompt(null)
        if(changed) runCatching {notifications.notify(10,notification())}
    }
    private fun tick(){
        val silence=now()-lastSignal
        if(callback!=null && refreshDue(interval,silence,refreshed)){
            refreshed=true
            freshAfter=now()
            subscribe(interval,true)
        }
        if(silence>missingFixMs(interval)){
            Session.gps="Belum tersedia"
            previous=null
            lastMotion=null
            send(null,true)
            // A lost provider may stop delivering callbacks without a failure.
            if(callback!=null && !ended && !onBreak && !reconnect && now()-lastProviderContact>=60000){
                freshAfter=now()
                subscribe(12,true)
            }
        }
    }
    private fun checkedFix(fix:Location,stamp:Long):Reading {
        val raw=fence.check(fix.latitude,fix.longitude,fix.accuracy.toDouble())
        val position=raw.position
        if(position==null || !fix.hasSpeed() || !fix.hasBearing() ||
            !fix.hasSpeedAccuracy() || !fix.hasBearingAccuracy()){
            lastMotion=null
            return raw
        }
        val current=MotionFix(position.getDouble("north"),position.getDouble("east"),
            fix.accuracy.toDouble(),stamp,fix.speed.toDouble(),fix.bearing.toDouble(),
            fix.speedAccuracyMetersPerSecond.toDouble(),fix.bearingAccuracyDegrees.toDouble())
        val corrected=adaptGps(lastMotion,current)
        lastMotion=current.takeIf{it.reliable()}
        if(corrected===current) return raw
        val origin=projection.getJSONArray("referenceLatLon")
        val scale=projection.getJSONArray("metresPerDegreeLatLon")
        val checked=fence.check(origin.getDouble(0)+corrected.north/scale.getDouble(0),
            origin.getDouble(1)+corrected.east/scale.getDouble(1),corrected.accuracy)
        return if(checked.position!=null) checked else raw
    }

    private fun sample(fix:Location){
        val stamp=fix.elapsedRealtimeNanos/1000000
        if(!gps() || !fix.hasAccuracy() ||
            !freshFix(now(),stamp,freshAfter,System.currentTimeMillis()-fix.time,fix.accuracy)) return
        lastProviderContact=now()
        refreshed=false
        providerRetry.clear()
        freshAfter=stamp
        Session.gps="±${ceil(fix.accuracy.toDouble()).toInt()} m"
        val reading=checkedFix(fix,stamp)
        if(reading.outside){
            previous=null
            lastMotion=null
            send(null,false)
            if(!ended && !onBreak && !reconnect) Session.message="Di luar pagar · posisi tidak dikirim"
            return
        }
        val still=previous?.let{it.distanceTo(fix)<5 && (!fix.hasSpeed() || fix.speed<0.6)}==true
        previous=if(reading.position==null) null else fix
        send(reading.position?.put("sampled",fix.time),false)
        if(ended || reconnect || onBreak) return
        val low=getSystemService(PowerManager::class.java).isPowerSaveMode ||
            getSystemService(BatteryManager::class.java).getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) in 0..20
        subscribe(requestSeconds(still,low))
    }
    private fun fields()=JSONObject().put("shift",shift).put("key",key)
    private fun send(position:JSONObject?,unavailable:Boolean){
        if(!active() || (onBreak && position!=null)) return
        val sent=now()
        val data=fields().put("sequence",++sequence).put("unavailable",unavailable)
        if(position!=null) {
            if(ended || !gps() || !allowed(this)) return
            data.put("position",position)
        }
        val result=try {
            api.request("$RADIUS/inside",data)
        } catch(e:Refused){
            // Late packet: only a coordinate-free reset can reopen the same share.
            // A revoked/replaced key will fail that reset and terminate the service.
            if(e.status!=409 || position==null) throw e
            disconnected()
            return
        }
        if(!active() || (onBreak && position!=null)) return
        limit(sent,result)
        lastSignal=sent
        retry.clear()
        Session.network="Terhubung"
        if(position!=null) Session.last=position.getLong("sampled")
        Session.message=when {
            position==null -> "Pin disembunyikan · menunggu GPS aman"
            result.getBoolean("visible") -> "Posisi dibagikan"
            else -> "Menunggu bacaan kedua"
        }
        prompt(result.optJSONObject("prompt"))
    }
    private fun prompt(value:JSONObject?){
        if(Session.prompt?.optString("id")==value?.optString("id")) return
        Session.prompt=value
        main.post {
            if(!ended) runCatching {notifications.notify(10,notification())}
                .onFailure {finish("Notifikasi tidak tersedia.")}
        }
    }
    fun answer(answer:String){
        val id=Session.prompt?.optString("id") ?: return
        if(!ended) io.execute {
            try {
                if(active()){
                    api.request("$RADIUS/reply",fields().put("episode",id).put("answer",answer))
                    prompt(null)
                }
            } catch(e:Exception){Session.message="Jawaban belum terkirim"}
            finally {if(answer=="Istirahat") finish("Istirahat")}
        }
    }
    @Synchronized fun finish(reason:String){
        if(ended) return
        ended=true
        main.post {
            main.removeCallbacks(endShift)
            if(watching) runCatching { connectivity.unregisterNetworkCallback(networkEvents) }
            lunchWake.cancel()
            releaseGps()
            Session.service=null
            Session.prompt=null
            Session.message=reason
            Session.network="Berbagi berhenti"
            Session.gps="—"
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            io.execute {if(key.isNotEmpty()) runCatching{api.request("$RADIUS/stop",fields())}}
            io.shutdown()
        }
    }
    override fun onDestroy(){
        finish("Layanan dihentikan.")
        super.onDestroy()
    }
}
