package id.ppa.radar

import android.content.Context
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.os.Build
import java.security.MessageDigest

object ReleaseIntegrity {
    private const val PROD="id.ppa.radar.wara.pilot"
    private const val ORIGIN="https://ppa-connect-production.up.railway.app"
    // Public SHA-256 certificate fingerprint of the Wara standalone production signer.
    private const val SIGNER="425b1cf28d4343c1825d326d102a9a01fc6b754fdffdf1cfd268c19635fadd47"

    internal fun accepts(id:String, origin:String, debug:Boolean, fingerprints:List<String>) =
        id==PROD && origin==ORIGIN && !debug && fingerprints.singleOrNull()==SIGNER

    @JvmStatic
    @Suppress("DEPRECATION")
    fun verified(context:Context):Boolean {
        if(BuildConfig.APPLICATION_ID!=PROD && BuildConfig.ORIGIN!=ORIGIN && context.packageName!=PROD)
            return true
        return runCatching {
            val pm=context.packageManager
            val id=context.packageName
            val signers=if(Build.VERSION.SDK_INT>=28)
                pm.getPackageInfo(id,PackageManager.GET_SIGNING_CERTIFICATES).signingInfo!!.apkContentsSigners
            else pm.getPackageInfo(id,PackageManager.GET_SIGNATURES).signatures!!
            val digests=signers.map { signer ->
                MessageDigest.getInstance("SHA-256").digest(signer.toByteArray()).joinToString("") {
                    (it.toInt() and 255).toString(16).padStart(2,'0')
                }
            }
            accepts(id,BuildConfig.ORIGIN,context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE!=0,digests)
        }.getOrDefault(false)
    }
}
