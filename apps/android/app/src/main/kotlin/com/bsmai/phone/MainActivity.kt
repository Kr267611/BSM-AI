package com.bsmai.phone

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.addCallback
import androidx.activity.result.contract.ActivityResultContracts
import com.bsmai.phone.core.LinkUrls

/** The chat: the BSM AI website in a WebView. Only the website stays inside; every other link opens in the browser. */
class MainActivity : ComponentActivity() {
    private lateinit var web: WebView
    private val origin = Origin.of(Uri.parse(BuildConfig.WEB_URL))
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var pendingMic: PermissionRequest? = null

    private val pickFiles = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        fileCallback?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(r.resultCode, r.data))
        fileCallback = null
    }

    private val askMic = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        pendingMic?.let { if (granted) it.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)) else it.deny() }
        pendingMic = null
    }

    private lateinit var vault: Vault

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        vault = Vault(this)
        if (!vault.paired || vault[Vault.TOKEN] == null) {
            startActivity(Intent(this, SetupActivity::class.java))
            finish()
            return
        }
        PhoneService.start(this)
        web = WebView(this)
        setContentView(web)
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.settings.mediaPlaybackRequiresUserGesture = false
        Bridge.install(web, origin, onToken = ::tokenSaved, onSignedOut = ::signedOut)

        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (request.url.toString().startsWith(BuildConfig.API_URL + "/api/auth/google")) {
                    signedOut()  // Google sign-in cannot work inside an app: connect again through Chrome
                    return true
                }
                if (Origin.of(request.url) == origin) return false
                openOutside(request.url)
                return true
            }

            override fun onPageFinished(view: WebView, url: String) {
                Bridge.inject(view, Uri.parse(url), origin)
            }
        }

        web.webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) {
                runOnUiThread { allowMic(request) }
            }

            override fun onShowFileChooser(
                view: WebView,
                callback: ValueCallback<Array<Uri>>,
                params: FileChooserParams,
            ): Boolean {
                fileCallback?.onReceiveValue(null)
                fileCallback = callback
                return try {
                    pickFiles.launch(params.createIntent())
                    true
                } catch (e: ActivityNotFoundException) {
                    fileCallback = null
                    false
                }
            }
        }

        onBackPressedDispatcher.addCallback(this) {
            if (web.canGoBack()) {
                web.goBack()
            } else {
                isEnabled = false
                onBackPressedDispatcher.onBackPressed()
            }
        }

        if (savedInstanceState == null || web.restoreState(savedInstanceState) == null) web.loadUrl(startUrl())
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (::web.isInitialized) web.saveState(outState)
    }

    override fun onDestroy() {
        pendingMic?.deny()
        pendingMic = null
        if (::web.isInitialized) web.destroy()
        super.onDestroy()
    }

    /** The chat opens signed in: the login page takes the saved token from the #fragment, as in the desktop app. */
    private fun startUrl(): String =
        LinkUrls.login(BuildConfig.WEB_URL, vault[Vault.TOKEN] ?: "", vault[Vault.USER_NAME] ?: "", vault[Vault.EMAIL] ?: "")

    /** The microphone, only for the website and only after Android's own permission. */
    private fun allowMic(request: PermissionRequest) {
        val audioOnly = request.resources.all { it == PermissionRequest.RESOURCE_AUDIO_CAPTURE }
        if (Origin.of(request.origin) != origin || !audioOnly) {
            request.deny()
            return
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            request.grant(request.resources)
        } else {
            pendingMic?.deny()
            pendingMic = request
            askMic.launch(Manifest.permission.RECORD_AUDIO)
        }
    }

    private fun openOutside(url: Uri) {
        if (url.scheme?.lowercase() !in setOf("http", "https", "mailto", "tel")) return
        try {
            startActivity(Intent(Intent.ACTION_VIEW, url))
        } catch (e: ActivityNotFoundException) {
            // nothing on this phone opens it
        }
    }

    /** The website renews the login now and then; keep the newest for the next start. */
    private fun tokenSaved(token: String) {
        vault.put(Vault.TOKEN to token)
    }

    /** Log out in the chat, or the login ran out (the website calls window.bsmPhone.signed_out on a 401). */
    private fun signedOut() {
        if (isFinishing) return
        vault.put(Vault.TOKEN to null)
        startActivity(Intent(this, SetupActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP))
        finish()
    }
}
