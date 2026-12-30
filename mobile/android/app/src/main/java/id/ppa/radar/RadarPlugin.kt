package id.ppa.radar

import android.Manifest.permission.*
import android.content.Intent
import android.os.Build
import android.location.LocationManager
import android.provider.Settings
import android.net.Uri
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
                if(Session.api!=null) return@execute call.reject("Sudah masuk.")
                if(!ReleaseIntegrity.verified(context)) return@execute call.reject("Keaslian aplikasi tidak dapat diverifikasi. Hubungi IT.")
                val body=JSONObject().put("email",call.getString("email")).put("password",call.getString("password"))
                call.getString("otp")?.trim()?.takeIf { it.isNotEmpty() }?.let { body.put("otp",it) }
                val result=Api().request("/api/auth/login",body)
                Session.api=Api(result.getString("access_token"))
                Session.network="Terhubung"
                Session.message="Silakan mulai saat shift aktif."
                call.resolve()
            } catch(e:Refused){
                if(e.status==428) return@execute call.reject("Masukkan kode Authenticator atau kode pemulihan.", "MFA_REQUIRED")
                call.reject(when(e.status){
                    429 -> "Terlalu banyak percobaan. Tunggu sebelum masuk kembali."
                    401 -> if(call.getString("otp").isNullOrBlank()) "Email atau kata sandi salah."
                           else "Verifikasi gagal. Periksa akun dan gunakan kode baru."
                    409 -> "Silakan ulangi login."
                    else -> "Login gagal (HTTP ${e.status}). Coba lagi nanti."
                }, "HTTP_${e.status}")
            } catch(e:java.net.SocketTimeoutException){call.reject("Waktu koneksi habis. Periksa jaringan lalu coba lagi.")}
              catch(e:javax.net.ssl.SSLException){call.reject("Koneksi aman gagal. Periksa tanggal dan jam HP.")}
              catch(e:java.io.IOException){call.reject("Tidak dapat terhubung. Periksa koneksi internet.")}
              catch(e:Exception){call.reject("Respons login tidak dapat diproses. Hubungi IT.")}
        }
    }

    @PluginMethod fun status(call:PluginCall){
        val state=JSObject()
        state.put("server",BuildConfig.ORIGIN)
        state.put("version",BuildConfig.VERSION_NAME)
        state.put("ready",allowed(context))
        state.put("restricted",Build.VERSION.SDK_INT>=28 &&
            context.getSystemService(android.app.ActivityManager::class.java).isBackgroundRestricted)
        state.put("saving",context.getSystemService(android.os.PowerManager::class.java).isPowerSaveMode)
        state.put("deviceGps",context.getSystemService(LocationManager::class.java).isProviderEnabled(LocationManager.GPS_PROVIDER))
        state.put("login",Session.api!=null)
        state.put("active",Session.service!=null)
        state.put("gps",Session.gps)
        state.put("network",Session.network)
        state.put("last",Session.last)
        state.put("message",Session.message)
        state.put("prompt",Session.prompt)
        call.resolve(state)
    }

    @PluginMethod fun schedule(call:PluginCall){
        val api=Session.api ?: return call.reject("Masuk kembali.")
        worker.execute {
            try {
                val info=api.request(RADIUS)
                if(Session.api!==api) return@execute call.reject("Sesi berubah.")
                val state=JSObject()
                state.put("status",info.optString("status","Belum ada shift hari ini"))
                state.put("end",info.optString("end",""))
                state.put("available",info.optDouble("seconds",0.0)>0 && info.optJSONObject("plan")!=null)
                call.resolve(state)
            } catch(e:Exception){
                call.reject(if(e is Refused && e.status==401) "Sesi berakhir. Masuk kembali." else "Jadwal belum tersedia. Periksa jaringan.")
            }
        }
    }

    @PluginMethod fun settings(call:PluginCall){
        val intent=if(call.getBoolean("gps")==true) Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)
            else Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:"+context.packageName))
        activity.runOnUiThread {
            try {activity.startActivity(intent); call.resolve()}
            catch(e:Exception){call.reject("Buka Pengaturan HP untuk memeriksa izin aplikasi.")}
        }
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
                    .putExtra("includeMusala",call.getBoolean("includeMusala",false)==true)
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
                finally {api?.invalidate()}
            }
        }
    }
}
