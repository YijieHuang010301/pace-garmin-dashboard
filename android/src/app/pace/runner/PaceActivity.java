package app.pace.runner;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.HttpAuthHandler;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebViewDatabase;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.TextView;
import android.widget.Toast;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.Locale;

public final class PaceActivity extends Activity {
    private static final String DEMO_ORIGIN = "https://appassets.androidplatform.net";
    private static final String PREVIEW_SUFFIX = ".preview.chatgpt.site";
    private static final int PAPER = Color.rgb(245, 245, 247);
    private SharedPreferences preferences;
    private LinearLayout screen;
    private TextView state;
    private WebView web;
    private String server = "";

    @Override
    public void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        preferences = getSharedPreferences("pace_settings", MODE_PRIVATE);
        screen = new LinearLayout(this);
        screen.setOrientation(LinearLayout.VERTICAL);
        screen.setBackgroundColor(PAPER);
        getWindow().setStatusBarColor(PAPER);
        getWindow().setNavigationBarColor(PAPER);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        if (Build.VERSION.SDK_INT >= 30) {
            screen.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets safe = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout());
                view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
                return insets;
            });
            getWindow().setDecorFitsSystemWindows(false);
        }
        makeToolbar();
        setContentView(screen);
        String saved = validOrigin(preferences.getString("server", ""));
        showDashboard(saved == null ? "" : saved);
    }

    private void makeToolbar() {
        LinearLayout toolbar = new LinearLayout(this);
        toolbar.setGravity(Gravity.CENTER_VERTICAL);
        toolbar.setPadding(dp(18), 0, dp(8), 0);
        toolbar.setBackgroundColor(PAPER);
        screen.addView(toolbar, new LinearLayout.LayoutParams(-1, dp(54)));

        TextView title = new TextView(this);
        title.setText("Pace");
        title.setTextColor(Color.rgb(20, 32, 100));
        title.setTextSize(22);
        title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        toolbar.addView(title);

        state = new TextView(this);
        state.setTextColor(Color.rgb(92, 96, 112));
        state.setTextSize(12);
        state.setPadding(dp(12), 0, 0, 0);
        toolbar.addView(state, new LinearLayout.LayoutParams(0, -2, 1));

        Button connection = new Button(this, null, android.R.attr.borderlessButtonStyle);
        connection.setText("连接");
        connection.setTextColor(Color.rgb(20, 62, 143));
        connection.setOnClickListener(this::openMenu);
        toolbar.addView(connection, new LinearLayout.LayoutParams(-2, -1));
    }

    private void openMenu(android.view.View anchor) {
        PopupMenu menu = new PopupMenu(this, anchor);
        menu.getMenu().add("离线示例");
        menu.getMenu().add("连接 Garmin 看板服务器");
        if (!BuildConfig.PREVIEW_URL.isEmpty()) menu.getMenu().add("用浏览器打开私有预览");
        if (!server.isEmpty()) menu.getMenu().add("重新加载");
        menu.setOnMenuItemClickListener(item -> {
            String choice = item.getTitle().toString();
            switch (choice) {
                case "离线示例":
                    preferences.edit().remove("server").apply();
                    showDashboard("");
                    break;
                case "连接 Garmin 看板服务器":
                    askServer();
                    break;
                case "用浏览器打开私有预览":
                    openExternal(Uri.parse(BuildConfig.PREVIEW_URL));
                    break;
                default:
                    web.reload();
                    break;
            }
            return true;
        });
        menu.show();
    }

    private void askServer() {
        EditText field = new EditText(this);
        field.setSingleLine(true);
        field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        field.setHint("https://pace.example.com");
        field.setText(server);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("连接 Pace 服务器")
                .setMessage("输入你的 Pace HTTPS 网址。登录信息在连接时输入。")
                .setView(field).setNegativeButton("取消", null).setPositiveButton("连接", null).create();
        dialog.setOnShowListener(unused -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
            String origin = validOrigin(field.getText().toString());
            if (origin == null) {
                field.setError("请输入有效的 HTTPS 网址");
                return;
            }
            if (Uri.parse(origin).getHost().endsWith(PREVIEW_SUFFIX)) {
                dialog.dismiss();
                openExternal(Uri.parse(origin));
                return;
            }
            if (origin.equals(DEMO_ORIGIN)) {
                field.setError("请输入你自己的服务器地址");
                return;
            }
            preferences.edit().putString("server", origin).apply();
            dialog.dismiss();
            showDashboard(origin);
        }));
        dialog.show();
    }

    private static String validOrigin(String input) {
        try {
            URI url = new URI(input.trim());
            if (!"https".equalsIgnoreCase(url.getScheme()) || url.getHost() == null
                    || url.getUserInfo() != null || url.getQuery() != null || url.getFragment() != null
                    || (url.getPath() != null && !url.getPath().isEmpty() && !url.getPath().equals("/"))
                    || url.getPort() == 0 || url.getPort() > 65535) return null;
            return new URI("https", null, url.getHost().toLowerCase(Locale.ROOT),
                    url.getPort() == 443 ? -1 : url.getPort(), null, null, null).toString();
        } catch (URISyntaxException error) {
            return null;
        }
    }

    private void showDashboard(String newServer) {
        if (web != null) {
            screen.removeView(web);
            web.destroy();
            WebViewDatabase.getInstance(this).clearHttpAuthUsernamePassword();
        }
        server = newServer;
        boolean demo = server.isEmpty();
        String origin = demo ? DEMO_ORIGIN : server;
        state.setText(demo ? "离线示例" : Uri.parse(origin).getHost());

        web = new WebView(this);
        web.setBackgroundColor(PAPER);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.getSettings().setMixedContentMode(android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new DashboardClient(origin, demo));
        screen.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        web.loadUrl(origin + "/");
    }

    private final class DashboardClient extends WebViewClient {
        private final String origin;
        private final boolean demo;

        DashboardClient(String origin, boolean demo) {
            this.origin = origin;
            this.demo = demo;
        }

        private boolean sameOrigin(Uri uri) {
            if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null
                    || uri.getUserInfo() != null) return false;
            int port = uri.getPort();
            String requestOrigin = "https://" + uri.getHost().toLowerCase(Locale.ROOT)
                    + (port == -1 || port == 443 ? "" : ":" + port);
            return origin.equals(requestOrigin);
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            if (sameOrigin(request.getUrl())) return false;
            if (request.isForMainFrame()) openExternal(request.getUrl());
            return true;
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            if (!demo) {
                return sameOrigin(request.getUrl()) ? null : message(403, "Forbidden", "请求地址不匹配。");
            }
            Uri url = request.getUrl();
            if (!sameOrigin(url)) return message(403, "Forbidden", "此示例在离线模式运行。");
            if ("POST".equals(request.getMethod()) && url.getPath() != null && url.getPath().startsWith("/api/")) {
                return file("api/readonly.json", "application/json", 409, "Conflict");
            }
            if (!"GET".equals(request.getMethod())) return message(405, "Method Not Allowed", "请求方式不受支持。");
            return demoFile(url);
        }

        @Override
        public void onReceivedHttpAuthRequest(WebView view, HttpAuthHandler handler, String host, String realm) {
            if (demo || host == null || !host.equalsIgnoreCase(Uri.parse(origin).getHost()) || view != web) {
                handler.cancel();
                return;
            }
            EditText password = new EditText(PaceActivity.this);
            password.setSingleLine(true);
            password.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
            new AlertDialog.Builder(PaceActivity.this).setTitle("登录 Pace")
                    .setMessage("输入这台 Pace 服务器的看板密码。")
                    .setView(password).setNegativeButton("取消", (dialog, which) -> handler.cancel())
                    .setPositiveButton("登录", (dialog, which) -> handler.proceed("pace", password.getText().toString()))
                    .setOnCancelListener(dialog -> handler.cancel()).show();
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) state.setText("连接失败，请重试");
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (view != web) return;
            if (demo) state.setText("离线示例");
        }
    }

    private WebResourceResponse demoFile(Uri url) {
        String path = url.getPath();
        if (path == null) return message(404, "Not Found", "页面不存在。");
        if (path.equals("/")) return file("index.html", "text/html", 200, "OK");
        if (path.matches("/static/[a-zA-Z0-9._-]+")) {
            String extension = path.substring(path.lastIndexOf('.') + 1);
            String mime;
            switch (extension) {
                case "js": mime = "text/javascript"; break;
                case "css": mime = "text/css"; break;
                case "webp": mime = "image/webp"; break;
                case "png": mime = "image/png"; break;
                case "webmanifest": mime = "application/manifest+json"; break;
                default: mime = "application/octet-stream";
            }
            return file(path.substring(1), mime, 200, "OK");
        }
        String asset;
        switch (path) {
            case "/api/dashboard":
                asset = "dashboard";
                break;
            case "/api/trends":
                asset = "trend-" + numericParam(url, "period", "7");
                break;
            case "/api/runs":
                asset = "runs-" + numericParam(url, "offset", "0");
                break;
            case "/api/race-plan":
                asset = "plan-" + numericParam(url, "week", "current");
                break;
            default:
                if (!path.matches("/api/runs/[0-9]{1,19}")) return message(404, "Not Found", "页面不存在。");
                asset = "run-" + path.substring("/api/runs/".length());
                break;
        }
        return file("api/" + asset + ".json", "application/json", 200, "OK");
    }

    private static String numericParam(Uri url, String key, String fallback) {
        String value = url.getQueryParameter(key);
        return value != null && value.matches("[0-9]{1,6}") ? value : fallback;
    }

    private WebResourceResponse file(String path, String mime, int code, String reason) {
        try {
            InputStream contents = getAssets().open(path);
            return response(mime, code, reason, contents);
        } catch (IOException missing) {
            return message(404, "Not Found", "未找到这项示例数据。");
        }
    }

    private static WebResourceResponse message(int code, String reason, String content) {
        return response("text/plain", code, reason, new ByteArrayInputStream(content.getBytes(StandardCharsets.UTF_8)));
    }

    private static WebResourceResponse response(String mime, int code, String reason, InputStream stream) {
        return new WebResourceResponse(mime, "UTF-8", code, reason, Collections.singletonMap("Cache-Control", "no-store"), stream);
    }

    private void openExternal(Uri uri) {
        if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null) return;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE));
        } catch (ActivityNotFoundException error) {
            Toast.makeText(this, "手机没有可用的浏览器", Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            screen.removeView(web);
            web.destroy();
        }
        super.onDestroy();
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
