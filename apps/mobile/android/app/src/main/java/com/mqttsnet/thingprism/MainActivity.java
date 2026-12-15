package com.mqttsnet.thingprism;

import android.content.Intent;
import android.net.Uri;
import android.webkit.WebView;
import com.getcapacitor.BridgeActivity;

/**
 * The shell's only activity. A pairing link (thingprism://pair?server=…&code=…) opened while the
 * app runs, from the system camera or another app, goes to the app's own connect page
 * (www/index.html?link=…), which checks that server and signs in there. When the link starts the
 * app, the connect page reads it with App.getLaunchUrl. Nothing else is changed.
 */
public class MainActivity extends BridgeActivity {

    /** Where Capacitor serves www/ on Android. */
    private static final String LOCAL_PAGES = "https://localhost";

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        Uri link = intent == null ? null : intent.getData();
        if (link == null || !"thingprism".equalsIgnoreCase(link.getScheme()) || getBridge() == null) {
            return;
        }
        WebView webView = getBridge().getWebView();
        String page = LOCAL_PAGES + "/index.html?link=" + Uri.encode(link.toString());
        webView.post(() -> webView.loadUrl(page));
    }
}
