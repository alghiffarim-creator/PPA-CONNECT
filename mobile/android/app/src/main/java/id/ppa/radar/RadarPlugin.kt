package id.ppa.radar

import android.Manifest.permission.*
import android.content.Intent
import android.os.Build
import androidx.lifecycle.Lifecycle
import com.getcapacitor.*
import com.getcapacitor.annotation.*
import org.json.JSONObject
import java.util.concurrent.Executors

@CapacitorPlugin(name="Radar",permissions=[
    Permission(alias="gps",strings=[ACCESS_COARSE_LOCATION,ACCESS_FINE_LOCATION]),
    Permission(alias="notice",strings=[POST_NOTIFICATIONS])
])
class RadarPlugin:Plugin(){
    private val worker=Executors.newSingleThreadExecutor()

    @PluginMethod fun login(call:PluginCall){
        worker.execute {
            try {
                check(Session.api==null)
                val body=JSONObject().put("email",call.getString("email")).put("password",call.getString("password"))
                    .put("otp",call.getString("otp",""))
                val result=Api().request("/api/auth/login",body)
                Session.api=Api(result.getString("access_token"))
                Session.message="Silakan mulai saat shift aktif."
                call.resolve()
            } catch(e:Exception){call.reject("Login gagal. Periksa akun, OTP dan koneksi internet.")}
        }
    }

    @PluginMethod fun status(call:PluginCall){
        val state=JSObject()
        state.put("server",BuildConfig.ORIGIN)
        state.put("login",Session.api!=null)
        state.put("active",Session.service!=null)
        state.put("gps",Session.gps)
        state.put("network",Session.network)
        state.put("last",Session.last)
        state.put("message",Session.message)
        state.put("prompt",Session.prompt)
        call.resolve(state)
    }

    @PluginMethod fun start(call:PluginCall){
        if(call.getBoolean("consent")!=true || Session.api==null) return call.reject("Login dan persetujuan diperlukan.")
        val aliases=if(Build.VERSION.SDK_INT>=33) arrayOf("gps","notice") else arrayOf("gps")
        if(aliases.any{getPermissionState(it)!=PermissionState.GRANTED})
            requestPermissionForAliases(aliases,call,"granted")
        else granted(call)
    }

    @PermissionCallback private fun granted(call:PluginCall){
        activity.window.decorView.post {
            try {
                check(activity.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED) && Session.api!=null)
                check(allowed(context))
                context.startForegroundService(Intent(context,RadarService::class.java)
                    .putExtra("autoResume",call.getBoolean("autoResume",false)==true)
                    .putExtra("stationary",call.getBoolean("stationary",false)==true))
                call.resolve()
            } catch(e:Exception){call.reject("Buka aplikasi, izinkan lokasi presisi dan notifikasi, lalu coba lagi.")}
        }
    }

    @PluginMethod fun stop(call:PluginCall){
        activity.runOnUiThread { Session.service?.finish("Berbagi dihentikan."); call.resolve() }
    }

    @PluginMethod fun reply(call:PluginCall){
        Session.service?.answer(call.getString("answer")?:"")
        call.resolve()
    }

    @PluginMethod fun logout(call:PluginCall){
        activity.runOnUiThread {
            val api=Session.api
            Session.api=null
            Session.service?.finish("Keluar")
            Session.last=0
            Session.gps="—"
            Session.network="—"
            worker.execute {
                try {api?.request("/api/auth/logout",JSONObject());call.resolve()}
                catch(e:Exception){call.reject("Keluar lokal. Pencabutan sesi server belum terkonfirmasi.")}
            }
        }
    }
}
