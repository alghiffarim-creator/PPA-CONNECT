package id.ppa.radar

import java.net.URL
import javax.net.ssl.HttpsURLConnection
import org.json.JSONObject

const val RADIUS="/api/field/me/radius"
class Refused(val status:Int):Exception()

// Never persist bearer credentials, fixes, or a retry queue.
class Api(val token:String="") {
    fun request(path:String, body:JSONObject?=null):JSONObject {
        val c=URL(BuildConfig.ORIGIN+path).openConnection() as HttpsURLConnection
        try {
            c.instanceFollowRedirects=false
            c.useCaches=false
            c.connectTimeout=5000
            c.readTimeout=6000
            if(token.isNotEmpty()) c.setRequestProperty("Authorization","Bearer $token")
            if(body!=null){
                c.requestMethod="POST"
                c.doOutput=true
                c.setRequestProperty("Content-Type","application/json")
                c.outputStream.use{it.write(body.toString().toByteArray())}
            }
            if(c.responseCode !in 200..299) throw Refused(c.responseCode)
            return JSONObject(c.inputStream.bufferedReader().use{it.readText()})
        } finally { c.disconnect() }
    }
}

object Session {
    @Volatile var api:Api?=null
    @Volatile var service:RadarService?=null
    @Volatile var message="Belum berbagi"
    @Volatile var gps="—"
    @Volatile var network="—"
    @Volatile var last=0L
    @Volatile var prompt:JSONObject?=null
}
