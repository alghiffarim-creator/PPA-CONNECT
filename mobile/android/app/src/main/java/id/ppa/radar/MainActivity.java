package id.ppa.radar;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override public void onCreate(android.os.Bundle state) {
        registerPlugin(RadarPlugin.class);
        super.onCreate(state);
    }
}
