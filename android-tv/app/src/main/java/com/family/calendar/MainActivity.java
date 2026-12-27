package com.family.calendar;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.io.UnsupportedEncodingException;
import java.net.URLEncoder;

/**
 * Fullscreen WebView for the Family Calendar dashboard.
 *
 * The server address and access key are entered once on the setup screen
 * and stored on the device only -- never in the source code or the APK --
 * so the same build works against a home server (http://192.168.x.x:8080)
 * or the online Render deployment (https://family-calendar.onrender.com).
 * Press the remote's MENU button while the calendar is showing to reopen
 * setup and change either value.
 */
public class MainActivity extends Activity {
    private static final String PREFS = "family_calendar";
    private static final String PREF_URL = "server_url";
    private static final String PREF_KEY = "access_key";
    private static final String DEFAULT_URL = "https://family-calendar.onrender.com";

    private WebView mWebView;
    private boolean mShowingCalendar = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        // Keep the screen on 24/7 while the calendar is open
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String url = prefs.getString(PREF_URL, "");
        if (url == null || url.trim().isEmpty()) {
            showSetup();
        } else {
            showCalendar();
        }
    }

    // -- calendar -----------------------------------------------------------

    @SuppressLint("SetJavaScriptEnabled")
    private void showCalendar() {
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String url = prefs.getString(PREF_URL, DEFAULT_URL);
        String key = prefs.getString(PREF_KEY, "");
        if (url == null || url.trim().isEmpty()) {
            url = DEFAULT_URL;
        }

        mWebView = new WebView(this);
        mShowingCalendar = true;
        setContentView(mWebView);

        CookieManager.getInstance().setAcceptCookie(true);

        WebSettings webSettings = mWebView.getSettings();
        webSettings.setJavaScriptEnabled(true);
        webSettings.setDomStorageEnabled(true);
        webSettings.setUserAgentString("FamilyCalendarTV/1.1 (Android TV)");

        mWebView.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request,
                                        WebResourceError error) {
                if (request.isForMainFrame()) {
                    showError(String.valueOf(error.getDescription()));
                }
            }
        });

        String target = url.trim();
        if (key != null && !key.trim().isEmpty()) {
            try {
                target += (target.contains("?") ? "&key=" : "?key=")
                        + URLEncoder.encode(key.trim(), "UTF-8");
            } catch (UnsupportedEncodingException ignored) {
                // UTF-8 is always available on Android.
            }
        }
        mWebView.loadUrl(target);
        mWebView.requestFocus();
    }

    private void sendKeyToPage(String jsKey) {
        if (mWebView != null) {
            mWebView.evaluateJavascript(
                    "window.dispatchEvent(new KeyboardEvent('keydown',{key:'" + jsKey + "'}));",
                    null);
        }
    }

    // -- setup / error screens ------------------------------------------------

    private LinearLayout darkColumn() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER);
        layout.setBackgroundColor(Color.parseColor("#0F172A"));
        int pad = (int) (48 * getResources().getDisplayMetrics().density);
        layout.setPadding(pad, pad, pad, pad);
        return layout;
    }

    private TextView label(String text, float sizeSp, String color) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(sizeSp);
        view.setTextColor(Color.parseColor(color));
        return view;
    }

    private EditText field(String hint, String value, boolean password) {
        EditText input = new EditText(this);
        input.setHint(hint);
        input.setText(value);
        input.setTextSize(20);
        input.setTextColor(Color.WHITE);
        input.setHintTextColor(Color.parseColor("#94A3B8"));
        input.setSingleLine(true);
        input.setInputType(InputType.TYPE_CLASS_TEXT
                | (password ? InputType.TYPE_TEXT_VARIATION_PASSWORD
                            : InputType.TYPE_TEXT_VARIATION_URI));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        params.topMargin = (int) (12 * getResources().getDisplayMetrics().density);
        params.bottomMargin = (int) (24 * getResources().getDisplayMetrics().density);
        input.setLayoutParams(params);
        return input;
    }

    private Button actionButton(String text, View.OnClickListener listener) {
        Button button = new Button(this);
        button.setText(text);
        button.setTextSize(20);
        button.setOnClickListener(listener);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        params.topMargin = (int) (12 * getResources().getDisplayMetrics().density);
        button.setLayoutParams(params);
        return button;
    }

    private void showSetup() {
        mShowingCalendar = false;
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String savedUrl = prefs.getString(PREF_URL, DEFAULT_URL);
        String savedKey = prefs.getString(PREF_KEY, "");

        LinearLayout layout = darkColumn();
        layout.addView(label("Family Calendar setup", 32, "#E2E8F0"));
        layout.addView(label(
                "Enter the calendar server address and the access key you set "
                        + "when deploying it. Both are stored only on this device. "
                        + "Leave the key blank for a home-network server with no key.",
                18, "#94A3B8"));

        final EditText urlInput = field("Server address", savedUrl, false);
        final EditText keyInput = field("Access key", savedKey, true);
        layout.addView(label("Server address", 18, "#E2E8F0"));
        layout.addView(urlInput);
        layout.addView(label("Access key", 18, "#E2E8F0"));
        layout.addView(keyInput);
        layout.addView(actionButton("Save and open calendar", new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                String url = urlInput.getText().toString().trim();
                if (url.isEmpty()) {
                    Toast.makeText(MainActivity.this,
                            "Enter the server address first", Toast.LENGTH_LONG).show();
                    return;
                }
                if (!url.startsWith("http://") && !url.startsWith("https://")) {
                    url = "https://" + url;
                }
                while (url.endsWith("/")) {
                    url = url.substring(0, url.length() - 1);
                }
                getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                        .putString(PREF_URL, url)
                        .putString(PREF_KEY, keyInput.getText().toString().trim())
                        .apply();
                showCalendar();
            }
        }));
        layout.addView(label(
                "Tip: press MENU on the remote while the calendar is showing "
                        + "to come back to this screen.",
                16, "#64748B"));

        setContentView(layout);
        urlInput.requestFocus();
    }

    private void showError(String detail) {
        mShowingCalendar = false;
        LinearLayout layout = darkColumn();
        layout.addView(label("Couldn't reach the calendar server", 30, "#E2E8F0"));
        layout.addView(label(
                "Check that the server address is right and the server is up. "
                        + "A free Render service can take about a minute to wake "
                        + "after being idle, so a retry often fixes it.\n\n" + detail,
                18, "#94A3B8"));
        layout.addView(actionButton("Retry", new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                showCalendar();
            }
        }));
        layout.addView(actionButton("Change server / access key", new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                showSetup();
            }
        }));
        setContentView(layout);
    }

    // -- remote keys ----------------------------------------------------------

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (mShowingCalendar) {
            switch (keyCode) {
                case KeyEvent.KEYCODE_DPAD_LEFT:
                    sendKeyToPage("ArrowLeft");
                    return true;
                case KeyEvent.KEYCODE_DPAD_RIGHT:
                    sendKeyToPage("ArrowRight");
                    return true;
                case KeyEvent.KEYCODE_DPAD_CENTER:
                case KeyEvent.KEYCODE_ENTER:
                    sendKeyToPage("t");  // jump back to this week
                    return true;
                case KeyEvent.KEYCODE_MENU:
                case KeyEvent.KEYCODE_SETTINGS:
                    showSetup();
                    return true;
                case KeyEvent.KEYCODE_BACK:
                    if (mWebView != null && mWebView.canGoBack()) {
                        mWebView.goBack();
                        return true;
                    }
                    break;
                default:
                    break;
            }
        }
        return super.onKeyDown(keyCode, event);
    }
}
