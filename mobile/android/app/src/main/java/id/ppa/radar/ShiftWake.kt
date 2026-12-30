package id.ppa.radar

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.PowerManager

// The server expires a location at 45s. Reserve time for retries and a fresh fix.
internal fun requestSeconds(still:Boolean,low:Boolean)=intervalSeconds(still,low).coerceAtMost(20L)
internal fun missingFixMs(interval:Long)=(interval.coerceIn(12L,20L)*2+4).coerceAtMost(36L)*1000L

internal enum class NoticeState { OK, WAIT, STOP }
internal class NoticeCheck {
    private var absent:Long?=null
    fun check(t:Long,visible:Boolean):NoticeState {
        if(visible){ absent=null; return NoticeState.OK }
        val first=absent ?: t.also { absent=it }
        return if(t-first>=5000L) NoticeState.STOP else NoticeState.WAIT
    }
}

internal fun briefWake(context:Context):PowerManager.WakeLock? = runCatching {
    context.getSystemService(PowerManager::class.java)
        .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"PPA:RadarFix")
        .apply { setReferenceCounted(false); acquire(15000L) }
}.getOrNull()

internal fun PowerManager.WakeLock.releaseSafely(){ runCatching { if(isHeld) release() } }

internal class ShiftWake(private val context:Context){
    private val alarm=context.getSystemService(AlarmManager::class.java)
    private val signal=PendingIntent.getBroadcast(context,109,Intent(context,ShiftWakeReceiver::class.java),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    fun schedule(at:Long){
        // The normal service timer stays active if exact alarms are not available.
        runCatching {
            alarm.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP,at,signal)
        }
    }
    fun cancel(){ runCatching { alarm.cancel(signal) } }
}

class ShiftWakeReceiver:BroadcastReceiver(){
    override fun onReceive(context:Context,intent:Intent){
        Session.service?.wakeForLunch()
    }
}

// Try once before missingFixMs. A replacement request must not mask a stale fix.
internal fun refreshDue(interval:Long,silence:Long,alreadyRequested:Boolean):Boolean =
    !alreadyRequested && interval in 12L..20L &&
        silence >= interval*1000L+5000L && silence < missingFixMs(interval)

internal fun retryOnNetwork(reconnecting:Boolean,validated:Boolean,waitingForNetwork:Boolean) =
    reconnecting && validated && waitingForNetwork
