package com.bsmai.phone

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.bsmai.phone.core.Backoff
import com.bsmai.phone.core.PhoneError
import com.bsmai.phone.core.PhoneTools
import com.bsmai.phone.core.Protocol
import com.bsmai.phone.core.ScreenTools
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * Keeps this phone connected to the server (the same WebSocket the PC connector uses) and runs the AI's calls.
 * A foreground service with a permanent notification, so Android keeps it running.
 */
class PhoneService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private val calls = Executors.newSingleThreadExecutor()
    private val updates = Executors.newSingleThreadScheduledExecutor()
    private val client: OkHttpClient = Api.http.newBuilder()
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .pingInterval(30, TimeUnit.SECONDS)
        .build()

    @Volatile private var socket: WebSocket? = null
    private var socketKey: String? = null
    private var attempt = 0
    private var stopping = false
    private val pinger = object : Runnable {
        override fun run() {
            socket?.send(Protocol.ping())
            main.postDelayed(this, 25_000)
        }
    }
    private val reconnect = Runnable { connect() }

    /** Accessibility turned on or off: a new hello, so the server's tool list follows. */
    private val rehello: () -> Unit = {
        val name = Vault(this)[Vault.DEVICE_NAME] ?: "Phone"
        socket?.send(hello(name))
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        Channels.create(this)
        ScreenService.listeners += rehello
        // A new app version: ask at start, then hourly whether a day has passed since the last answer.
        updates.schedule(Runnable { runCatching { Updater.check(this) } }, 10, TimeUnit.SECONDS)
        updates.scheduleWithFixedDelay(Runnable { runCatching { Updater.checkIfDue(this) } }, 1, 1, TimeUnit.HOURS)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val type = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        ServiceCompat.startForeground(this, NOTE_ID, notification("Connecting…"), type)
        if (intent?.action == ACTION_DISCONNECT) {
            disconnect()
            return START_NOT_STICKY
        }
        if (intent?.action == ACTION_RECONNECT) {  // a new key after connecting again
            main.removeCallbacks(reconnect)
            socket?.close(1000, "new key")
            socket = null
            attempt = 0
        }
        if (!Vault(this).paired) {
            stopEverything()
            return START_NOT_STICKY
        }
        if (socket == null) connect()
        return START_STICKY
    }

    override fun onDestroy() {
        stopping = true
        ScreenService.listeners -= rehello
        main.removeCallbacksAndMessages(null)
        socket?.close(1000, "bye")
        socket = null
        calls.shutdownNow()
        updates.shutdownNow()
        super.onDestroy()
    }

    private fun connect() {
        if (stopping) return
        val vault = Vault(this)
        val key = vault[Vault.DEVICE_KEY] ?: return stopEverything()
        val name = vault[Vault.DEVICE_NAME] ?: "Phone"
        val request = Request.Builder().url(BuildConfig.WS_URL).header("Authorization", "Bearer $key").build()
        socketKey = key
        socket = client.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                attempt = 0
                webSocket.send(hello(name))
                main.post {
                    main.removeCallbacks(pinger)
                    main.postDelayed(pinger, 25_000)
                    update("BSM AI is connected", "BSM AI can open apps on this phone when you ask. Tap for settings.")
                }
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val message = Protocol.parse(text)
                if (message is Protocol.Incoming.Call) calls.execute { answer(webSocket, message) }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(code, null)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                main.post { closed(webSocket, code) }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                Log.i(TAG, "connection failed: ${t.message}")
                main.post { closed(webSocket, if (response?.code == 403) Protocol.REVOKED else 0) }
            }
        })
    }

    /** The screen tools are listed only while the Accessibility service is on. */
    private fun hello(name: String): String =
        Protocol.hello(name, BuildConfig.VERSION_NAME, if (ScreenService.on(this)) ScreenService.shotSize(this) else null)

    private fun closed(webSocket: WebSocket, code: Int) {
        if (socket !== webSocket) return  // an old connection (replaced by a new key) ending
        socket = null
        main.removeCallbacks(pinger)
        when {
            stopping -> Unit
            code == Protocol.REVOKED -> removed()
            code == Protocol.REPLACED -> {
                tell("BSM AI connected again elsewhere", "This phone's key was used by another connection. Open BSM AI to connect again.")
                stopEverything()
            }
            else -> {
                attempt += 1
                val wait = Backoff.delaySeconds(attempt)
                update("BSM AI is reconnecting", "No connection to BSM AI. Trying again in $wait seconds.")
                main.postDelayed(reconnect, wait * 1000L)
            }
        }
    }

    private fun answer(webSocket: WebSocket, call: Protocol.Incoming.Call) {
        val reply = try {
            val result = if (call.tool in ScreenTools.NAMES) {
                val screen = ScreenService.instance ?: throw PhoneError(ScreenService.OFF)
                screen.handle(ScreenTools.plan(call.tool, call.args))
            } else {
                Opener.run(this, PhoneTools.plan(call.tool, call.args) { Opener.installedApps(this) })
            }
            Protocol.result(call.id, result)
        } catch (e: PhoneError) {
            Protocol.error(call.id, e.message ?: "The phone could not do that.")
        } catch (e: Exception) {
            Log.w(TAG, "call ${call.tool} failed", e)
            Protocol.error(call.id, "Something went wrong on the phone (${e.javaClass.simpleName}).")
        }
        webSocket.send(reply)
    }

    /** The server no longer knows this phone's key (removed on the Connectors page). */
    private fun removed() {
        val vault = Vault(this)
        if (vault[Vault.DEVICE_KEY] != socketKey) {  // the phone was connected again meanwhile: use the new key
            connect()
            return
        }
        vault.clear()
        tell("This phone was removed", "Open BSM AI and tap Connect this phone to connect it again.")
        stopEverything()
    }

    private fun disconnect() {
        stopping = true
        socket?.close(1000, "disconnect")
        socket = null
        val vault = Vault(this)
        val id = vault[Vault.DEVICE_ID]
        val token = vault[Vault.TOKEN]
        vault.clear()
        Thread {
            if (id != null && token != null) runCatching { Api.removeDevice(id, token) }
        }.start()
        stopEverything()
    }

    private fun stopEverything() {
        stopping = true
        main.removeCallbacksAndMessages(null)
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    /** A note that stays after the service stops (no Disconnect button: there is nothing left to disconnect). */
    private fun tell(title: String, text: String) {
        val open = PendingIntent.getActivity(
            this, 3, Intent(this, SetupActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val note = NotificationCompat.Builder(this, Channels.LINK)
            .setSmallIcon(R.drawable.ic_stat_bsm)
            .setContentTitle(title)
            .setContentText(text)
            .setAutoCancel(true)
            .setContentIntent(open)
            .build()
        getSystemService(NotificationManager::class.java).notify(INFO_ID, note)
    }

    private fun update(title: String, text: String) {
        getSystemService(NotificationManager::class.java).notify(NOTE_ID, notification(title, text))
    }

    private fun notification(title: String, text: String = ""): Notification {
        val settings = PendingIntent.getActivity(
            this, 1, Intent(this, SetupActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val off = PendingIntent.getService(
            this, 2, Intent(this, PhoneService::class.java).setAction(ACTION_DISCONNECT),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        return NotificationCompat.Builder(this, Channels.LINK)
            .setSmallIcon(R.drawable.ic_stat_bsm)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setContentIntent(settings)
            .addAction(0, "Disconnect", off)
            .build()
    }

    companion object {
        private const val TAG = "PhoneService"
        private const val NOTE_ID = 1
        private const val INFO_ID = 2
        const val ACTION_DISCONNECT = "com.bsmai.phone.DISCONNECT"
        const val ACTION_RECONNECT = "com.bsmai.phone.RECONNECT"

        fun start(context: Context) {
            if (Vault(context).paired) {
                ContextCompat.startForegroundService(context, Intent(context, PhoneService::class.java))
            }
        }

        /** Connect with the key just saved (after connecting this phone again). */
        fun reconnect(context: Context) {
            ContextCompat.startForegroundService(context, Intent(context, PhoneService::class.java).setAction(ACTION_RECONNECT))
        }
    }
}
