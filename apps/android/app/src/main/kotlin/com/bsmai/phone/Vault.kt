package com.bsmai.phone

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * The phone's secrets: device key, login token, who is signed in. AES-GCM with a key that never leaves the Android
 * Keystore, in a file only this app can read. Not backed up (allowBackup=false).
 */
class Vault(context: Context) {
    private val file = File(context.filesDir, "vault.bin")

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return gen.generateKey()
    }

    @Synchronized
    private fun read(): Map<String, String> {
        if (!file.exists()) return emptyMap()
        return runCatching {
            val bytes = file.readBytes()
            val cipher = Cipher.getInstance(TRANSFORM)
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes.copyOfRange(0, 12)))
            val text = String(cipher.doFinal(bytes.copyOfRange(12, bytes.size)), Charsets.UTF_8)
            Json.parseToJsonElement(text).jsonObject.mapValues { it.value.jsonPrimitive.contentOrNull ?: "" }
        }.getOrDefault(emptyMap())
    }

    @Synchronized
    private fun write(values: Map<String, String>) {
        val cipher = Cipher.getInstance(TRANSFORM)
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val text = JsonObject(values.mapValues { JsonPrimitive(it.value) }).toString()
        val tmp = File(file.parentFile, file.name + ".tmp")
        tmp.writeBytes(cipher.iv + cipher.doFinal(text.toByteArray(Charsets.UTF_8)))
        tmp.renameTo(file)
    }

    operator fun get(name: String): String? = read()[name]?.takeIf { it.isNotEmpty() }

    @Synchronized
    fun put(vararg values: Pair<String, String?>) {
        val now = read().toMutableMap()
        for ((k, v) in values) if (v == null) now.remove(k) else now[k] = v
        write(now)
    }

    @Synchronized
    fun clear() {
        file.delete()
    }

    /** This phone has a device key (it was connected and not removed here). */
    val paired: Boolean get() = get(DEVICE_KEY) != null

    companion object {
        private const val ALIAS = "bsm-ai-vault"
        private const val TRANSFORM = "AES/GCM/NoPadding"
        const val DEVICE_ID = "device_id"
        const val DEVICE_KEY = "device_key"
        const val DEVICE_NAME = "device_name"
        const val TOKEN = "token"
        const val EMAIL = "email"
        const val USER_NAME = "user_name"
        const val VERIFIER = "verifier"
    }
}
