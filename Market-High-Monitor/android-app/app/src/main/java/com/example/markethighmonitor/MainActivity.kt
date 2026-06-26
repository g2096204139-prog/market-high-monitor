package com.example.markethighmonitor

import android.annotation.SuppressLint
import android.app.Activity
import android.net.Uri
import android.os.Bundle
import android.view.ViewGroup
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.LinearLayout
import android.widget.TextView
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File

class MainActivity : Activity() {
    private lateinit var statusText: TextView
    private lateinit var webView: WebView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        statusText = TextView(this).apply {
            text = "啟動市場監控中..."
            textSize = 14f
            setPadding(24, 18, 24, 18)
        }
        webView = WebView(this)
        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(
                statusText,
                LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                ),
            )
            addView(
                webView,
                LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    0,
                    1f,
                ),
            )
        }
        setContentView(layout)
        configureWebView()
        startPythonServer()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = false
        webView.settings.allowFileAccess = false
        webView.settings.allowContentAccess = false
        webView.settings.setSupportMultipleWindows(false)
        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                return !isAllowedLocalUrl(request.url)
            }

            override fun onPageFinished(view: WebView, url: String) {
                statusText.text = "本機資料已載入"
            }
        }
    }

    private fun startPythonServer() {
        try {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(this))
            }
            val dataRoot = File(filesDir, "market-monitor-data")
            val url = Python.getInstance()
                .getModule("scripts.market_monitor_web_gui")
                .callAttr("start_android_server", dataRoot.absolutePath, "127.0.0.1", 8791, true)
                .toString()
            if (isAllowedLocalUrl(Uri.parse(url))) {
                statusText.text = "本機服務已啟動"
                webView.loadUrl(url)
            } else {
                statusText.text = "拒絕非本機網址：$url"
            }
        } catch (exc: Exception) {
            statusText.text = "啟動失敗：${exc.javaClass.simpleName}: ${exc.message}"
        }
    }

    private fun isAllowedLocalUrl(uri: Uri): Boolean {
        if (uri.scheme != "http") return false
        val host = uri.host ?: return false
        return host == "127.0.0.1" || host == "localhost"
    }

    override fun onDestroy() {
        try {
            if (Python.isStarted()) {
                Python.getInstance().getModule("scripts.market_monitor_web_gui").callAttr("stop_android_server")
            }
        } catch (_: Exception) {
        }
        webView.destroy()
        super.onDestroy()
    }
}
