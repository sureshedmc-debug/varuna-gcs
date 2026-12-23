package com.emberpass.game;

import android.app.Activity;
import android.content.ContentValues;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.View;
import android.view.WindowManager;
import android.webkit.*;
import android.widget.Toast;
import java.io.*;
import java.util.*;

/** Ember Pass for Android. Shows the unmodified game files from the app's assets. Works offline. */
public class Main extends Activity {
  /** Address reserved by Android for pages that live inside an app. Gives the page a real origin, so records are kept. */
  static final String HOST = "appassets.androidplatform.net", HOME = "https://" + HOST + "/index.html";
  static final Map<String, String> MIME = new HashMap<String, String>();
  static { MIME.put("html", "text/html"); MIME.put("js", "text/javascript"); MIME.put("css", "text/css"); MIME.put("webp", "image/webp"); MIME.put("txt", "text/plain"); }
  WebView web;
  long lastBack;

  @Override protected void onCreate(Bundle b) {
    super.onCreate(b);
    WindowManager.LayoutParams a = getWindow().getAttributes();
    try { a.getClass().getField("layoutInDisplayCutoutMode").setInt(a, 1); getWindow().setAttributes(a); } catch (Exception e) { /* no cutout support */ }
    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    web = new WebView(this);
    web.setBackgroundColor(0xff0b0b0c);
    web.setOverScrollMode(View.OVER_SCROLL_NEVER);
    web.setVerticalScrollBarEnabled(false); web.setHorizontalScrollBarEnabled(false);
    WebSettings s = web.getSettings();
    s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setTextZoom(100); s.setUseWideViewPort(true);
    s.setAllowFileAccess(false); s.setAllowContentAccess(false); s.setSupportZoom(false);
    web.setWebViewClient(new Client());
    web.addJavascriptInterface(this, "EmberApp");
    // The photo screen says "press and hold the picture to save", which a browser does by itself and an app must provide.
    web.setOnLongClickListener(new View.OnLongClickListener() { @Override public boolean onLongClick(View v) {
      WebView.HitTestResult h = web.getHitTestResult();
      if (h.getType() == WebView.HitTestResult.IMAGE_TYPE)
        web.evaluateJavascript("fetch(document.querySelector('#shot img').src).then(r=>r.blob()).then(b=>{const f=new FileReader();f.onload=()=>EmberApp.save(f.result.split(',')[1]);f.readAsDataURL(b);})", null);
      return true;
    } });
    setContentView(web); web.requestFocus(); hideBars();
    web.loadUrl(HOME);
  }

  class Client extends WebViewClient {
    @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
      Uri u = r.getUrl(); String scheme = u.getScheme();
      if (!"https".equals(scheme) && !"http".equals(scheme)) return null;
      String p = u.getPath();
      if (HOST.equals(u.getHost()) && p != null && p.length() > 1) try {
        String t = MIME.get(p.substring(p.lastIndexOf('.') + 1));
        return answer(t == null ? "application/octet-stream" : t, 200, "OK", getAssets().open("game" + p));
      } catch (IOException e) { /* not a game file */ }
      return answer("text/plain", 404, "Not Found", new ByteArrayInputStream(new byte[0]));
    }
    WebResourceResponse answer(String type, int code, String reason, InputStream in) {
      return new WebResourceResponse(type, type.startsWith("text/") ? "utf-8" : null, code, reason, new HashMap<String, String>(), in);
    }
    // Newer than the build SDK, so there is no @Override on these two.
    public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return !HOST.equals(r.getUrl().getHost()); }
    public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) { recreate(); return true; }
  }

  @JavascriptInterface public void save(String png) {
    String msg = "Photo saved";
    try {
      ContentValues c = new ContentValues();
      c.put("_display_name", "ember-pass-" + System.currentTimeMillis() + ".png"); c.put("mime_type", "image/png"); c.put("relative_path", "Pictures/Ember Pass");
      Uri u = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, c);
      OutputStream o = getContentResolver().openOutputStream(u);
      try { o.write(Base64.decode(png, Base64.DEFAULT)); } finally { o.close(); }
    } catch (Exception e) { msg = "The photo could not be saved"; }
    final String m = msg;
    runOnUiThread(new Runnable() { @Override public void run() { Toast.makeText(Main.this, m, Toast.LENGTH_SHORT).show(); } });
  }

  /** Back pauses a drive. Anywhere else, a second press within two seconds leaves the game. */
  @Override public void onBackPressed() {
    web.evaluateJavascript("(()=>{const g=window.summit;if(g&&g.state==='drive'){g.action('pause');return 1;}return 0;})()", new ValueCallback<String>() { @Override public void onReceiveValue(String v) {
      if ("1".equals(v)) return;
      long t = System.currentTimeMillis();
      if (t - lastBack < 2000) finish(); else { lastBack = t; Toast.makeText(Main.this, "Press back again to leave", Toast.LENGTH_SHORT).show(); }
    } });
  }

  void hideBars() {
    getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
  }
  @Override public void onWindowFocusChanged(boolean on) { super.onWindowFocusChanged(on); if (on) hideBars(); }
  @Override protected void onPause() { web.onPause(); super.onPause(); }
  @Override protected void onResume() { super.onResume(); web.onResume(); }
  @Override protected void onDestroy() { web.destroy(); super.onDestroy(); }
}
