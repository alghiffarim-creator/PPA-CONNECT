package id.ppa.radar

import java.net.URL
import javax.net.ssl.HttpsURLConnection
import org.json.JSONObject

const val RADIUS="/api/field/me/radius"
class Refused(val status:Int):Exception()

// Never persist bearer credentials, fixes, or a retry queue.
internal class Credential(token:String){
    private var value:CharArray?=token.toCharArray()
    @Synchronized fun header():String {
        val current=value ?: throw Refused(401)
        return "Bearer "+String(current)
    }
    @Synchronized fun clear(){
        value?.fill(0.toChar())
        value=null
    }
}

internal fun allowedEndpoint(path:String, signedIn:Boolean):Boolean =
    if(!signedIn) path=="/api/auth/login"
    else path in setOf(RADIUS,"$RADIUS/start","$RADIUS/inside","$RADIUS/reply","$RADIUS/stop","/api/auth/logout")

class Api(token:String?=null) {
    private val credential=token?.let { require(it.isNotBlank()); Credential(it) }
    fun invalidate(){ credential?.clear() }
    fun request(path:String, body:JSONObject?=null):JSONObject {
        require(allowedEndpoint(path,credential!=null))
        val c=URL(BuildConfig.ORIGIN+path).openConnection() as HttpsURLConnection
        try {
            c.instanceFollowRedirects=false
            c.useCaches=false
            // Allow time for TLS and password verification without delaying GPS requests.
            c.connectTimeout=if(credential==null) 15000 else 5000
            c.readTimeout=if(credential==null) 30000 else 6000
            c.setRequestProperty("Cache-Control","no-store")
            credential?.let { c.setRequestProperty("Authorization",it.header()) }
            if(body!=null){
                c.requestMethod="POST"
                c.doOutput=true
                c.setRequestProperty("Content-Type","application/json")
                c.outputStream.use{it.write(body.toString().toByteArray())}
            }
            val code=c.responseCode
            if(code==401 && credential!=null){
                invalidate()
                if(Session.api===this){
                    Session.api=null
                    Session.service?.finish("Sesi berakhir. Silakan masuk kembali.")
                }
            }
            if(code !in 200..299) throw Refused(code)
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
