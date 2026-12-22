package id.ppa.radar;

import com.getcapacitor.BridgeActivity;
import android.view.WindowManager;

public class MainActivity extends BridgeActivity {
    @Override public void onCreate(android.os.Bundle state) {
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        super.onCreate(state);
    }

    @Override protected void load() {
        // Verify the installed package before creating the WebView bridge or showing login.
        if (!ReleaseIntegrity.verified(this)) {
            android.widget.TextView warning = new android.widget.TextView(this);
            warning.setPadding(48, 96, 48, 48);
            warning.setText("Keaslian PPA Radar tidak dapat diverifikasi. Unduh kembali APK dari Beranda PPA Connect.");
            setContentView(warning);
            return;
        }
        registerPlugin(RadarPlugin.class);
        super.load();
        getBridge().getWebView().getSettings().setAllowFileAccess(false);
        getBridge().getWebView().getSettings().setAllowContentAccess(false);
    }
}
