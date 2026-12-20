package com.bsmai.phone

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** The few server calls the app makes itself (the chat makes the rest). Blocking: call off the main thread. */
object Api {
    val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .build()

    private val JSON_TYPE = "application/json".toMediaType()

    private fun call(request: Request): JsonObject {
        http.newCall(request).execute().use { r ->
            val text = r.body?.string() ?: ""
            val body = runCatching { Json.parseToJsonElement(text).jsonObject }.getOrNull()
            if (!r.isSuccessful) {
                val detail = body?.get("detail")?.let { runCatching { it.jsonPrimitive.contentOrNull }.getOrNull() }
                throw IOException(detail ?: "The server answered ${r.code}. Please try again.")
            }
            return body ?: JsonObject(emptyMap())
        }
    }

    /** Trade the one-time code from the /link page for this phone's device key and a login. */
    fun exchange(code: String, verifier: String): JsonObject = call(
        Request.Builder()
            .url(BuildConfig.API_URL + "/api/pc/link/exchange")
            .post(buildJsonObject { put("code", code); put("verifier", verifier) }.toString().toRequestBody(JSON_TYPE))
            .build(),
    )

    /** Remove a device of this person (on Disconnect, or the old one after connecting again). */
    fun removeDevice(deviceId: String, token: String) {
        call(
            Request.Builder()
                .url(BuildConfig.API_URL + "/api/pc/devices/" + deviceId)
                .header("Authorization", "Bearer $token")
                .delete()
                .build(),
        )
    }

    fun phoneVersion(): JsonObject = call(Request.Builder().url(BuildConfig.API_URL + "/api/phone/version").build())
}
